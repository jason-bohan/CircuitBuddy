// SPDX-License-Identifier: MPL-2.0
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using Antmicro.Renode.Core;

namespace Antmicro.Renode.Peripherals.SPI
{
    // Memory-backed stand-in for the Rhythm's DSP56724 on SPI2 (docs/RHYTHM_DSP_LINK.md, roadmap step 3).
    //
    // It follows the frame format seen on build 7474: each frame is one transfer between the select
    // line (PD9) going low and high again; a PD0 pulse before the transfer marks a command frame.
    //   read:  command frame with bit 23 set, then 40 00 00; the answer goes out during the second frame
    //   write: command frame without bit 23, then data words in later transfers, one address each
    // Writes are kept per address and reads return them. The note ring is consumed at once: when the
    // main chip writes the producer index the stand-in logs the new entries and moves the consumer
    // index to match, so the ring never fills. The boot status word answers 1 until written.
    //
    // GPIO 0 is the command strobe (PD0) and GPIO 1 the select line (PD9). Without them it falls back
    // to the recorder's behaviour: only the boot status query is answered.
    public sealed class RhythmDspStandIn : ISPIPeripheral, IGPIOReceiver
    {
        public RhythmDspStandIn(IMachine machine)
        {
            this.machine = machine;
            Reset();
        }

        public void OnGPIO(int number, bool value)
        {
            if(number == 0)
            {
                if(value && !strobeLevel)
                {
                    strobeSeen = true;
                }
                strobeLevel = value;
                wired = true;
            }
            else if(number == 1)
            {
                if(!value && selectLevel)
                {
                    BeginTransfer();
                }
                else if(value && !selectLevel)
                {
                    EndTransfer();
                }
                selectLevel = value;
                wired = true;
            }
        }

        public byte Transmit(byte value)
        {
            var reply = Answer(value);
            if(raw != null)
            {
                // The recorder's format, so dsp_trace.py decode and extract read a stand-in run too.
                raw.Write("B ");
                raw.Write(Now());
                raw.Write(' ');
                raw.Write(value.ToString("x2"));
                raw.Write(' ');
                raw.Write(reply.ToString("x2"));
                raw.Write('\n');
            }
            return reply;
        }

        private byte Answer(byte value)
        {
            BytesTransferred++;
            shiftRegister = ((shiftRegister << 8) | value) & 0xffffffffffffUL;
            if(!wired)
            {
                if(shiftRegister == StatusQuery)
                {
                    StatusQueryMatches++;
                    return 1;
                }
                return 0;
            }
            var index = transferBytes++;
            if(index == 0)
            {
                // The strobe may come just before or just after the select line falls: take any pulse since the last frame.
                command = strobeSeen;
                strobeSeen = false;
                if(!command && splitRead)
                {
                    // A read whose 40 00 00 frame came in its own transfer: answer in this one.
                    replyBase = 0;
                }
                else
                {
                    readCommand = -1;
                    replyBase = 3;
                }
                splitRead = false;
            }
            if(!command && scratchWrite >= 0 && scratchWrite < scratch.Length)
            {
                scratch[scratchWrite++] = value;
                BulkBytes++;
                return 0;
            }
            if(index < 3)
            {
                frame = (frame << 8) | value;
                if(index == 2 && command && (frame & 0x800000) != 0)
                {
                    pendingRead = Read(frame & 0x7fffff);
                    if((frame & 0x7fffff) == BootStatus && !booted)
                    {
                        StatusQueryMatches++;
                        booted = true;
                    }
                    readCommand = frame;
                }
                if(replyBase == 0 && readCommand >= 0)
                {
                    return Reply(index);
                }
                return 0;
            }
            if(index < 6 && readCommand >= 0 && replyBase == 3)
            {
                return Reply(index - 3);
            }
            // END holds select low across both command words and the data.
            if(command && index == 5 && (shiftRegister & 0xffffff) == BulkMode &&
               frame >= ScratchBase && frame < ScratchLimit)
            {
                scratchRead = (int)(frame - ScratchBase) << 9;
            }
            BulkBytes++;
            // The first two halfwords (40 00 40 00) are dummy clocks.
            // Each following DMA clock returns one byte.
            if(scratchRead >= 0 && index >= 10 && scratchRead < scratch.Length)
            {
                return scratch[scratchRead++];
            }
            return 0;
        }

        private byte Reply(int index)
        {
            var reply = (byte)(pendingRead >> (8 * (2 - index)));
            if(index == 2)
            {
                Reads++;
                Log("R {0:x2}:{1:x4} {2:x6}", (readCommand >> 16) & 0x7f, readCommand & 0xffff, pendingRead);
            }
            return reply;
        }

        public void FinishTransmission() { }

        public void Reset()
        {
            memory.Clear();
            Array.Clear(scratch, 0, scratch.Length);
            scratchWrite = scratchRead = -1;
            scratchArmed = false;
            BytesTransferred = Reads = Writes = BulkBytes = RingEntries = StatusQueryMatches = Downloads = SampleRequests = 0;
            sampleRequests = 0;
            shiftRegister = 0;
            writeAddress = -1;
            consumer = 0;
            strobeSeen = strobeLevel = false;
            selectLevel = true;
            transferBytes = 0;
            readCommand = -1;
            replyBase = 3;
            splitRead = booted = false;
        }

        public void StartLog(string path)
        {
            StopLog();
            log = new StreamWriter(path, false, new UTF8Encoding(false), 1 << 16);
            log.Write("# RhythmDspStandIn v1: R addr value | W addr value | RING index word0 word1 | D download | M text\n");
        }

        public void StopLog()
        {
            if(log != null)
            {
                log.Flush();
                log.Dispose();
                log = null;
            }
        }

        public void Mark(string text)
        {
            Log("M {0}", text.Replace('\n', ' '));
            RawLine("M " + Now() + " " + text.Replace('\n', ' '));
        }

        // Optional raw byte trace in RhythmDspRecorder's format (B us mosi miso | G us port offset value | M us text),
        // next to the stand-in's own log: a stand-in run with a card keeps the DSP booted, which the recorder can't.
        public void StartRawTrace(string path)
        {
            StopRawTrace();
            raw = new StreamWriter(path, false, new UTF8Encoding(false), 1 << 16);
            raw.Write("# RhythmDspStandIn raw v1 (RhythmDspRecorder format): B us mosi miso | G us port offset value | M us text\n");
        }

        public void StopRawTrace()
        {
            if(raw != null)
            {
                raw.Flush();
                raw.Dispose();
                raw = null;
            }
        }

        private void RawLine(string line)
        {
            if(raw == null)
            {
                return;
            }
            raw.Write(line);
            raw.Write('\n');
        }

        private string Now()
        {
            return machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds.ToString(CultureInfo.InvariantCulture);
        }

        // The recorder's names, so dsp_trace_session.py drives either peripheral.
        public void StartTrace(string path) { StartLog(path); }
        public void StopTrace() { StopLog(); StopRawTrace(); }
        public void Gpio(string port, long offset, long value)
        {
            RawLine(string.Format(CultureInfo.InvariantCulture, "G {0} {1} {2:x} {3:x}", Now(), port, offset, value));
        }
        public ulong Recorded => Reads + Writes;
        public ulong StatusQueryMatches { get; private set; }
        public ulong Transmissions => 0;

        // Monitor helpers: Peek 0x0b07b5 reads what the stand-in holds for a command-frame address.
        public long Peek(long key)
        {
            return Read(key & 0x7fffff);
        }

        public void Poke(long key, long value)
        {
            memory[key & 0x7fffff] = value & 0xffffff;
        }

        // Words core 0's last program owns once it runs (empty by default, so the live bridge and Paired Packs are
        // unchanged): after download CoreWordsFromDownload the stand-in answers these as the emulated cores do, instead
        // of with what the main chip wrote before that download or nothing.
        public void CoreWord(long key, long value)
        {
            coreWords[key & 0x7fffff] = value & 0xffffff;
        }

        public ulong CoreWordsFromDownload { get; set; } = 3;
        public ulong CoreWordAnswers { get; private set; }

        public ulong BytesTransferred { get; private set; }
        public ulong Reads { get; private set; }
        public ulong Writes { get; private set; }
        public ulong BulkBytes { get; private set; }
        public ulong RingEntries { get; private set; }
        public bool Wired => wired;
        // Off by default (the live bridge and Paired Packs keep one boot answer): answer the boot status with 1 again
        // after each later bootstrap download. Downloads counts the preambles seen while it is on.
        public bool ReadyAfterEveryDownload { get; set; }
        public ulong Downloads { get; private set; }
        // Off by default: answer the sample requests (0B:72F8) and the words around them (0B:71D0..71D3) the way
        // the emulated cores do, so the main chip sees the DSP take each sample. SampleRequests counts them.
        public bool AnswerSampleRequests { get; set; }
        public ulong SampleRequests { get; private set; }

        private void BeginTransfer()
        {
            transferBytes = 0;
            scratchRead = -1;
            frame = 0;
        }

        private void EndTransfer()
        {
            if(command)
            {
                scratchWrite = scratchArmed && transferBytes == 3 && frame == BulkMode ? 0 : -1;
                scratchArmed = transferBytes == 3 && frame == ScratchBase;
            }
            if(ReadyAfterEveryDownload && !command && transferBytes == BootPreambleBytes)
            {
                // Core 0's bootstrap preamble starts every download: one uncommanded transfer of 30 bytes (count, address and
                // 8 words), then the long program transfer. A card run has three downloads.
                // the DSP was reset and will report booted again once its program runs.
                booted = false;
                sampleRequests = 0;
                Downloads++;
                Log("D {0}", Downloads);
            }
            if(transferBytes != 3)
            {
                if(transferBytes > 6 || (transferBytes > 3 && readCommand < 0))
                {
                    writeAddress = -1;
                }
                return;
            }
            if(command)
            {
                writeAddress = (frame & 0x800000) != 0 ? -1 : frame;
                splitRead = (frame & 0x800000) != 0;
                return;
            }
            if(replyBase == 0)
            {
                return;                                 // the second half of a split read, not data
            }
            if(writeAddress < 0)
            {
                return;
            }
            Write(writeAddress, frame);
            writeAddress = (writeAddress & 0x7f0000) | ((writeAddress + 1) & 0xffff);
        }

        private long Read(long key)
        {
            long value;
            if(AnswerSampleRequests)
            {
                // As both emulated cores answer after the third download (docs/RHYTHM_DSP_LINK.md): per request to
                // 0B:72F8 core 0 clears the word, moves 0B:71D2 on by 0x1000 from 0x300000, counts 0B:71D0 up from
                // 0x036748 and 0B:71D1 down from 0xA87, and leaves 0B:71D3 at 0x400000 once idle.
                switch(key)
                {
                    case SampleNext: return SampleBase + SampleStride * sampleRequests;
                    case SampleCount: return (SampleCountBase + sampleRequests) & 0xffffff;
                    case SampleFree: return Math.Max(0L, SampleFreeBase - sampleRequests);
                    case SampleBusy: return 0x400000;
                    case SampleRequest: return 0;
                }
            }
            if(coreWords.Count != 0 && Downloads >= CoreWordsFromDownload && coreWords.TryGetValue(key, out value))
            {
                CoreWordAnswers++;
                return value;
            }
            if(DspOwned.Contains(key))
            {
                return key == BootStatus && !booted ? 1 : 0;
            }
            if(memory.TryGetValue(key, out value))
            {
                return value;
            }
            return key == RecordSlot ? RecordIdle : 0;
        }

        private void Write(long key, long value)
        {
            Writes++;
            memory[key] = value;
            if(key == SampleRequest && (value & 1) != 0)
            {
                sampleRequests++;
                SampleRequests++;
            }
            Log("W {0:x2}:{1:x4} {2:x6}", (key >> 16) & 0x7f, key & 0xffff, value);
            if(key == RingProducer && value < RingSize)
            {
                while(consumer != value)
                {
                    var at = RingBase + 2 * consumer;
                    RingEntries++;
                    Log("RING {0} {1:x6} {2:x6}", consumer, Read(at), Read(at + 1));
                    consumer = (consumer + 1) % RingSize;
                }
                memory[RingConsumer] = consumer;
            }
        }

        private StreamWriter raw;

        private void Log(string format, params object[] args)
        {
            if(log == null)
            {
                return;
            }
            log.Write(machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds.ToString(CultureInfo.InvariantCulture));
            log.Write(' ');
            log.Write(string.Format(CultureInfo.InvariantCulture, format, args));
            log.Write('\n');
        }

        // Command-frame keys (first byte without the read bit, then 16 address bits), build 7474.
        private const long BootStatus = 0x00802b;     // Y:0x002B, polled until nonzero after the download
        // Words the DSP answers itself: the main chip writes requests there and waits for the DSP to clear them,
        // so the stand-in logs the write but always reads 0 (the boot status reads 1 once). Y:0x002F is polled
        // about 6,600 times a second; it read 0 on the first capture and the firmware ran normally.
        private readonly Dictionary<long, long> coreWords = new Dictionary<long, long>();
        private static readonly HashSet<long> DspOwned = new HashSet<long> { BootStatus, 0x00802f, 0x0b72fb, 0x0b7300, 0x0b72fe };
        // 0B:71D5 is the slot the DSP is recording into, or RecordIdle (the live cores answer 0x80 throughout).
        // Read 0, the main chip saw slot 0 start recording at its first poll and rewrote slot 0 on the card.
        private const long RecordSlot = 0x0b71d5, RecordIdle = 0x000080;
        private const long RingBase = 0x0b0410;       // shared 0x30410, 16 entries of two words
        private const long RingProducer = 0x0b07b5;
        private const long RingConsumer = 0x0b07b6;
        private const long RingSize = 16;
        private const ulong StatusQuery = 0x80802b400000UL;
        private const int BootPreambleBytes = 30;
        private const long SampleRequest = 0x0b72f8, SampleCount = 0x0b71d0, SampleFree = 0x0b71d1, SampleNext = 0x0b71d2,
            SampleBusy = 0x0b71d3;
        private const long SampleBase = 0x300000, SampleStride = 0x1000, SampleCountBase = 0x036748, SampleFreeBase = 0xa87;
        private long sampleRequests;

        // Stock lends the first 0x25800 bytes of project RAM to the file
        // service. BEGIN saves them to DSP word address E80000 in wire order.
        // The 10:xxxx command omits the low eight bits of the word address.
        private const int ScratchBase = 0x10e800, ScratchLimit = 0x10e930, BulkMode = 0x200100;
        private readonly byte[] scratch = new byte[(ScratchLimit - ScratchBase) << 9];
        private bool scratchArmed;
        private int scratchWrite, scratchRead;

        private readonly IMachine machine;
        private readonly Dictionary<long, long> memory = new Dictionary<long, long>();
        private StreamWriter log;
        private ulong shiftRegister;
        private bool wired, strobeSeen, strobeLevel, selectLevel, command, splitRead, booted;
        private int transferBytes, replyBase;
        private long frame, readCommand, pendingRead, writeAddress, consumer;
    }
}
