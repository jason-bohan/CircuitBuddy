// SPDX-License-Identifier: MPL-2.0
using System;
using System.Globalization;
using System.IO;
using System.Text;
using Antmicro.Renode.Core;

namespace Antmicro.Renode.Peripherals.SPI
{
    // SPI2 stand-in for the Rhythm's DSP56724 that records the bus.
    //
    // It answers exactly as RhythmDspBusObserver does: 0x01 on the last byte of the
    // boot status query 80 80 2B + 40 00 00, zero otherwise. In addition it writes
    // every byte to a text trace (docs/RHYTHM_DSP_LINK.md, roadmap step 1):
    //
    //   B <us> <mosi> <miso>        one byte on the bus, virtual time in microseconds
    //   F <us>                      the SPI peripheral ended a transmission
    //   G <us> <port> <offset> <v>  a GPIO register write (fed by the run script's hooks)
    //   M <us> <text>               a marker from the run script (for example "pad 1 down")
    //
    // The trace holds words of Novation's DSP program: keep it in the local build folder.
    public sealed class RhythmDspRecorder : ISPIPeripheral
    {
        public RhythmDspRecorder(IMachine machine)
        {
            this.machine = machine;
        }

        public byte Transmit(byte value)
        {
            shiftRegister = ((shiftRegister << 8) | value) & 0xffffffffffffUL;
            BytesTransferred++;
            byte reply = 0;
            if(shiftRegister == StatusQuery)
            {
                StatusQueryMatches++;
                reply = 1;
            }
            if(writer != null && recorded < MaxBytes)
            {
                recorded++;
                writer.Write("B ");
                writer.Write(Now());
                writer.Write(' ');
                writer.Write(value.ToString("x2"));
                writer.Write(' ');
                writer.Write(reply.ToString("x2"));
                writer.Write('\n');
            }
            return reply;
        }

        public void FinishTransmission()
        {
            Transmissions++;
            Line("F " + Now());
        }

        public void Reset()
        {
            BytesTransferred = StatusQueryMatches = Transmissions = shiftRegister = 0;
        }

        // Monitor: sysbus.spi2.spi2Idle StartTrace "/path/trace.txt"
        public void StartTrace(string path)
        {
            StopTrace();
            writer = new StreamWriter(path, false, new UTF8Encoding(false), 1 << 16);
            recorded = 0;
            writer.Write("# RhythmDspRecorder v1: B us mosi miso | F us | G us port offset value | M us text\n");
        }

        public void StopTrace()
        {
            if(writer != null)
            {
                writer.Flush();
                writer.Dispose();
                writer = null;
            }
        }

        public void Flush()
        {
            writer?.Flush();
        }

        public void Gpio(string port, long offset, long value)
        {
            Line(string.Format(CultureInfo.InvariantCulture, "G {0} {1} {2:x} {3:x}", Now(), port, offset, value));
        }

        public void Mark(string text)
        {
            Line("M " + Now() + " " + text.Replace('\n', ' '));
        }

        public ulong BytesTransferred { get; private set; }
        public ulong StatusQueryMatches { get; private set; }
        public ulong Transmissions { get; private set; }
        public ulong MaxBytes { get; set; } = 64UL << 20;
        public ulong Recorded => recorded;

        private void Line(string text)
        {
            if(writer != null)
            {
                writer.Write(text);
                writer.Write('\n');
            }
        }

        private string Now()
        {
            return machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds.ToString(CultureInfo.InvariantCulture);
        }

        private const ulong StatusQuery = 0x80802b400000UL;
        private readonly IMachine machine;
        private StreamWriter writer;
        private ulong recorded;
        private ulong shiftRegister;
    }
}
