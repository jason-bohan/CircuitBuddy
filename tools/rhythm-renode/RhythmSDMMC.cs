using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.DMA;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Logging;

namespace Antmicro.Renode.Peripherals.SD
{
    // Renode 1.17.1's SDCard.HandleCommand(CMD8) returns 0x100 without echoing
    // the 0xAA check pattern in bits [7:0], causing 7474's SD init to abort.
    // Echo the CMD8 check pattern in Resp1 so 7474 proceeds to ACMD41/mount.
    public class RhythmSDMMC : STM32FSDMMC, IDoubleWordPeripheral
    {
        public RhythmSDMMC(IMachine machine) : base(machine)
        {
            this.machine = machine;
        }

        // Each data command with its argument (the block or byte address) and the virtual time, for lining card reads up
        // with dsp_trace.py's scenario marks: "SDCMD ms cmd arg" lines in renode.log
        private readonly IMachine machine;

        public new uint ReadDoubleWord(long offset)
        {
            uint val = base.ReadDoubleWord(offset);
            if(offset == 0x34 && prevCmd == 55 && lastCmd == 41)
            {
                // ACMD41 (R3) has no CRC7; STM32 SDMMC hardware raises CCRCFAIL (bit 0)
                // instead of CMDREND (bit 6).
                if((val & 0x40u) != 0)
                {
                    return (val & ~0xC0u) | 0x01u;
                }
            }
            if(offset == 0x14)
            {
                if(lastCmd == 8)
                {
                    return (val & ~0xFFu) | (lastArg & 0xFFu);
                }
                if(prevCmd == 55 && lastCmd == 41)
                {
                    // Renode's SDCard OCR can omit the ready bit (bit 31) and voltage window;
                    // mark power-up complete (SDSC, CCS=0 for <2 GiB) so 7474 advances to CMD2.
                    return val | 0x80FF8000u;
                }
            }
            return val;
        }

        public new void WriteDoubleWord(long offset, uint value)
        {
            if(offset == 0x8)
            {
                lastArg = value;
            }
            else if(offset == 0xC)
            {
                prevCmd = lastCmd;
                lastCmd = value & 0x3Fu;
                commandGeneration++;
                if(lastCmd == 17 || lastCmd == 18) DmaReadSeeded = false;
                if(lastCmd == 24 || lastCmd == 25) { writtenSectors.Add(lastArg); if(writeStacks++ < 6) LogCaller(); }
                if(lastCmd == 17 || lastCmd == 18 || lastCmd == 24 || lastCmd == 25)
                    this.Log(LogLevel.Info, "SDCMD {0:F3} {1} 0x{2:X}", machine.ElapsedVirtualTime.TimeElapsed.TotalMilliseconds, lastCmd, lastArg);
            }
            base.WriteDoubleWord(offset, value);
            if(offset == 0xC)
            {
                icrSinceCommand = false;
                drainPending = false;
            }
            else if(offset == 0x38)
            {
                icrSinceCommand = true;
                if(drainPending) StartDrain();
            }
            if(offset == 0x2C && (value & 0xBu) == 9u && (lastCmd == 24 || lastCmd == 25))
            {
                FixWriteLength(value);
                StartWrite(commandGeneration, 0);
            }
        }

        protected override void ReadCard(SDCard card, uint size)
        {
            if(!DmaReadActive)
            {
                base.ReadCard(card, size);
                Note(size, ReadDataBuffer.Count, -1);
                LogDirectory(System.Linq.Enumerable.ToArray(ReadDataBuffer), size);
                return;
            }
            // A DMA read: queue the block, as STM32SDMMC.ReadCard does, but hold the DMA until
            // the driver has cleared the command flags. The data phase is scheduled for the
            // nearest synced state, which can come before the driver's ICR write of 0x7FF after
            // CMDREND; that write then cleared DATAEND and the read never completed (7474,
            // 2026-12-23: the sample upload stopped at 3.137 s waiting on a read of 0x101400).
            // On the hardware a 512-byte block takes far longer than that poll.
            var data = card.ReadData(size);
            foreach(var b in data) ReadDataBuffer.Enqueue(b);
            LogDirectory(data, size);
            Note(size, ReadDataBuffer.Count, ReadDataBuffer.Count);
            if(icrSinceCommand) StartDrain(); else { drainPending = true; FallbackDrain(commandGeneration, 0); }
        }

        // A driver that never writes ICR after the command still gets its data, a few synced states later.
        private void FallbackDrain(uint generation, int step)
        {
            Machine.LocalTimeSource.ExecuteInNearestSyncedState(_ =>
            {
                if(!drainPending || generation != commandGeneration) return;
                if(step < FallbackSteps) { FallbackDrain(generation, step + 1); return; }
                FallbackDrains++;
                StartDrain();
            });
        }

        public ulong FallbackDrains { get; private set; }
        private const int FallbackSteps = 16;

        // A DMA write starts once the base class has set up the block for this command (WriteDataLeft
        // equal to the data length). Renode runs that setup at the nearest synced state, which can come
        // after the driver's DCTRL write; blinking first sent the words before the count existed, so it
        // never reached 0 and DATAEND never came (7474, 2026-12-23: a CMD24 at 10.85 s hung the main chip).
        private void StartWrite(uint generation, int attempt)
        {
            Machine.LocalTimeSource.ExecuteInNearestSyncedState(_ =>
            {
                if(generation != commandGeneration) return;
                if(DmaWriteActive && WriteDataLeft != 0 && WriteDataLeft <= DataLength) { DMAReceive.Blink(); return; }
                if(attempt < FallbackSteps) { LateWrites++; StartWrite(generation, attempt + 1); }
            });
        }

        public ulong LateWrites { get; private set; }

        // STM32SDMMC sizes a CMD24 block from DCTRL's DBLOCKSIZE when the command's data phase runs. The
        // driver writes DCTRL after the command, so when that phase ran first it took the old DCTRL (0x08:
        // block size 1). WriteDataLeft was 1, the 128 FIFO words took it past 0 to 0xFFFE01 (it is a ulong,
        // read back through FIFOCNT) and DATAEND never came (7474, 2026-12-23, CMD24 at 10.85 s). On the
        // hardware the block size is the one in DCTRL when DTEN starts the transfer, so set it again here.
        private void FixWriteLength(uint dctrl)
        {
            var want = lastCmd == 25 ? (ulong)DataLength : 1UL << (int)((dctrl >> 4) & 0xF);
            if(WriteDataLeft == want) return;
            var prop = typeof(Antmicro.Renode.Peripherals.SD.STM32SDMMC).GetProperty("WriteDataLeft",
                System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic);
            prop.SetValue(this, want);
            WriteLengthFixes++;
        }

        public ulong WriteLengthFixes { get; private set; }

        private void StartDrain()
        {
            drainPending = false;
            var generation = commandGeneration;
            Machine.LocalTimeSource.ExecuteInNearestSyncedState(_ =>
            {
                if(generation != commandGeneration || !DmaReadActive) return;
                Drain();
                if(ReadDataBuffer.Count != 0) ScheduleDrain(0);
            });
        }

        // The base loop compares its index to a queue length that shrinks
        // on each synchronous DMA burst. Drain any remaining real bytes.
        private void Drain()
        {
            int previous;
            do
            {
                previous = ReadDataBuffer.Count;
                if(previous == 0) break;
                DMAReceive.Blink();
            }
            while(ReadDataBuffer.Count < previous);
        }

        // If the stream was not ready, try again at later synced states until the FIFO drains,
        // the transfer is no longer a DMA read, or a new command replaces it.
        private void ScheduleDrain(int attempt)
        {
            var generation = commandGeneration;
            Machine.LocalTimeSource.ExecuteInNearestSyncedState(_ =>
            {
                if(generation != commandGeneration || !DmaReadActive || ReadDataBuffer.Count == 0) return;
                LateDrains++;
                Drain();
                if(ReadDataBuffer.Count != 0 && attempt < MaxDrainAttempts) ScheduleDrain(attempt + 1);
            });
        }

        private bool drainPending;
        private bool icrSinceCommand;
        public ulong LateDrains { get; private set; }

        // The last reads, for diagnosis: "cmd arg size queued left" (left -1: not a DMA read)
        public string RecentReads => string.Join("; ", recentReads);
        private void Note(uint size, int queued, int left)
        {
            recentReads.Enqueue(string.Format("{0} {1:x} {2} {3} {4}", lastCmd, lastArg, size, queued, left));
            while(recentReads.Count > 12) recentReads.Dequeue();
        }
        private readonly System.Collections.Generic.Queue<string> recentReads = new System.Collections.Generic.Queue<string>();
        private const int MaxDrainAttempts = 100000;
        private uint commandGeneration;

        public bool DmaWriteActive => (lastCmd == 24 || lastCmd == 25) && (base.ReadDoubleWord(0x2C) & 0xAu) == 8u && WriteDataLeft != 0;
        public bool DmaReadSeeded { get; set; }
        public bool DmaReadActive => (lastCmd == 17 || lastCmd == 18) && (base.ReadDoubleWord(0x2C) & 0xAu) == 0xAu;
        public uint DataLength => base.ReadDoubleWord(0x28);
        private uint prevCmd;
        // A sector the main chip wrote and later reads back is logged, when it holds FAT directory entries, as
        // "SDDIR ms sector name size cluster" lines: names and sizes only, never file data. This shows what a file
        // the firmware creates during a run is called (the image itself stays untouched: the card is not persistent).
        private readonly System.Collections.Generic.HashSet<uint> writtenSectors = new System.Collections.Generic.HashSet<uint>();
        private void LogDirectory(byte[] buf, uint size)
        {
            if(buf == null || !writtenSectors.Contains(lastArg)) return;
            var start = buf.Length >= size ? buf.Length - (int)size : 0;
            var lfn = "";
            for(var i = start; i + 32 <= buf.Length; i += 32)
            {
                var first = buf[i];
                var attr = buf[i + 11];
                if(first == 0) break;
                if(first == 0xE5) { lfn = ""; continue; }
                if(attr == 0x0F)
                {
                    var part = new System.Text.StringBuilder();
                    foreach(var o in new[] { 1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30 })
                    {
                        var c = (char)(buf[i + o] | (buf[i + o + 1] << 8));
                        if(c == 0 || c == 0xFFFF) break;
                        part.Append(c);
                    }
                    lfn = part.ToString() + lfn;
                    continue;
                }
                if((attr & 0xC0) != 0) return;   // not a directory sector
                for(var k = 0; k < 11; k++) if(buf[i + k] < 0x20 || buf[i + k] > 0x7E) return;
                var shortName = System.Text.Encoding.ASCII.GetString(buf, i, 11);
                var cluster = (uint)(buf[i + 26] | buf[i + 27] << 8 | buf[i + 20] << 16 | buf[i + 21] << 24);
                var length = System.BitConverter.ToUInt32(buf, i + 28);
                this.Log(LogLevel.Info, "SDDIR {0:F3} 0x{1:X} \"{2}\" {3} {4} attr 0x{5:X2}", machine.ElapsedVirtualTime.TimeElapsed.TotalMilliseconds,
                    lastArg, lfn.Length > 0 ? lfn : shortName, length, cluster, attr);
                lfn = "";
            }
        }

        // The main chip's PC, LR and the code addresses on its stack at the run's first few card writes, as
        // "SDSTACK ms pc lr addrs": which firmware path writes the card (addresses only).
        private int writeStacks;
        private void LogCaller()
        {
            foreach(var cpu in machine.SystemBus.GetCPUs())
            {
                var get = cpu.GetType().GetMethod("GetRegisterUnsafe", new[] { typeof(int) });
                if(get == null) continue;
                System.Func<int, ulong> reg = r =>
                {
                    var v = get.Invoke(cpu, new object[] { r });
                    return (ulong)v.GetType().GetProperty("RawValue").GetValue(v);
                };
                var sp = (ulong)reg(13);
                var sb = new System.Text.StringBuilder();
                for(var i = 0; i < 96; i++)
                {
                    var w = machine.SystemBus.ReadDoubleWord(sp + (ulong)(4 * i));
                    if(w >= 0x08010000 && w < 0x08200000 && (w & 1) != 0) sb.AppendFormat(" s{0:x8}", w);
                }
                this.Log(LogLevel.Info, "SDSTACK {0:F3} cmd {1} 0x{2:X} pc {3:x8} lr {4:x8}{5}", machine.ElapsedVirtualTime.TimeElapsed.TotalMilliseconds,
                    lastCmd, lastArg, (ulong)cpu.PC, reg(14), sb);
                return;
            }
        }

        private uint lastCmd;
        private uint lastArg;
    }

    // The Rhythm read driver uses the controller as DMA flow controller.
    // The stock DMA model needs an explicit count rather than PFCTRL.
    public sealed class RhythmSdDmaRequest : IGPIOReceiver
    {
        public RhythmSdDmaRequest(STM32DMA dma, RhythmSDMMC sd)
        {
            this.dma = dma;
            this.sd = sd;
        }
        public void Reset() { }
        public void OnGPIO(int number, bool value)
        {
            if(!value || (!sd.DmaReadActive && !sd.DmaWriteActive)) return;
            if(dma.ReadDoubleWord(0xA8) != 0x40012C80u) return;
            var control = dma.ReadDoubleWord(0xA0);
            if(sd.DmaWriteActive)
            {
                if((control & 0xC0u) != 0x40u) return;
                var width = 1u << (int)((control >> 11) & 3u);
                var bytes = sd.DataLength;
                if(bytes == 0 || bytes % width != 0 || bytes / width > 0xFFFF) return;
                dma.WriteDoubleWord(0xA0, control & ~1u);
                dma.WriteDoubleWord(0xA4, bytes / width);
                dma.WriteDoubleWord(0xA0, control | 1u);
                if(dma.ReadDoubleWord(0xA4) == 0) dma.WriteDoubleWord(0xA0, control & ~1u);
                return;
            }
            if((control & 0xC1u) != 1u) return;
            var count = dma.ReadDoubleWord(0xA4);
            if(!sd.DmaReadSeeded)
            {
                sd.DmaReadSeeded = true;
                var width = 1u << (int)((control >> 11) & 3u);
                var bytes = sd.DataLength;
                if(count == 0 && bytes != 0 && bytes % width == 0 && bytes / width <= 0xFFFF)
                {
                    count = bytes / width;
                    dma.WriteDoubleWord(0xA4, count);
                }
            }
            if(count == 0) return;
            dma.OnGPIO(6, true);
            if(dma.ReadDoubleWord(0xA4) == 0)
            {
                dma.WriteDoubleWord(0xA0, control & ~1u);
            }
        }

        private readonly STM32DMA dma;
        private readonly RhythmSDMMC sd;
    }
}
