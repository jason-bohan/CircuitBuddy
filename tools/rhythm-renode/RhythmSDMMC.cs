using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.DMA;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.SD
{
    // Renode 1.17.1's SDCard.HandleCommand(CMD8) returns 0x100 without echoing
    // the 0xAA check pattern in bits [7:0], causing 7474's SD init to abort.
    // Echo the CMD8 check pattern in Resp1 so 7474 proceeds to ACMD41/mount.
    public class RhythmSDMMC : STM32FSDMMC, IDoubleWordPeripheral
    {
        public RhythmSDMMC(IMachine machine) : base(machine)
        {
        }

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
                if(lastCmd == 17 || lastCmd == 18) DmaReadSeeded = false;
            }
            base.WriteDoubleWord(offset, value);
            if(offset == 0x2C && (value & 0xBu) == 9u && (lastCmd == 24 || lastCmd == 25))
            {
                Machine.LocalTimeSource.ExecuteInNearestSyncedState(_ => { if(DmaWriteActive) DMAReceive.Blink(); });
            }
        }

        protected override void ReadCard(SDCard card, uint size)
        {
            base.ReadCard(card, size);
            if(!DmaReadActive) return;
            // The base loop compares its index to a queue length that shrinks
            // on each synchronous DMA burst. Drain any remaining real bytes.
            int previous;
            do
            {
                previous = ReadDataBuffer.Count;
                if(previous == 0) break;
                DMAReceive.Blink();
            }
            while(ReadDataBuffer.Count < previous);
        }

        public bool DmaWriteActive => (lastCmd == 24 || lastCmd == 25) && (base.ReadDoubleWord(0x2C) & 0xAu) == 8u && WriteDataLeft != 0;
        public bool DmaReadSeeded { get; set; }
        public bool DmaReadActive => (lastCmd == 17 || lastCmd == 18) && (base.ReadDoubleWord(0x2C) & 0xAu) == 0xAu;
        public uint DataLength => base.ReadDoubleWord(0x28);
        private uint prevCmd;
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
