// SPDX-License-Identifier: MPL-2.0
using System;
using System.Globalization;
using System.IO;
using System.Text;
using System.Net.Sockets;
using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.SPI
{
    // Live link from the emulated Rhythm's main chip to an emulated DSP56724 running in another process
    // (tools/rhythm-dsp-emu, `rhythm-dsp --serve PORT`), in place of RhythmDspStandIn on SPI2.
    // docs/RHYTHM_DSP_LINK.md, roadmap step 5: a recording against the stand-in cannot follow handshakes
    // that change with every answer (such as 00:802F), so the main chip has to talk to the real DSP program.
    //
    // Every SPI2 byte and every change of a wired pin goes to the server, stamped with the machine's virtual
    // time, and each byte waits for the DSP's byte back. The server runs the DSP up to that time first, so
    // both sides see the same order of events. Wire it like the stand-in: GPIO 0 is the command strobe
    // (PD0), 1 the select line of core 0 (PD9), 2 the select line of core 1 (PD8), 3 the DSP's reset (PD6, low
    // active: it is pulsed low before every bootstrap download in the traces). The Ready output follows
    // the pin level the server reports with each byte (the main chip's ready input, PA15, low = ready).
    //
    // Wire format, little endian. Client to server: one type byte, the virtual time in nanoseconds as a
    // 64-bit integer, then:
    //   'H' u32 version            hello; the server answers with its u32 version
    //   'P' u8 pin, u8 level       a pin changed; no answer
    //   'B' u8 byte                one SPI byte from the main chip; the server answers u8 byte, u8 flags
    //                              (flags bit 0: the ready pin's level)
    //   'T'                        a time tick, every TickMicroseconds of virtual time while connected (default
    //                              1000, 0 = off); no answer. It lets the DSP run on, and make audio, while SPI2 is quiet
    // Without a connection every byte answers 0, as an absent chip would. It also keeps the recorder's names
    // (StartTrace, Mark, StopTrace, Gpio), so dsp_trace_session.py drives it like the recorder, and the trace it
    // writes is in the recorder's format with the real DSP's answers: dsp_trace.py decode and extract read it.
    public sealed class RhythmDspLink : ISPIPeripheral, IGPIOReceiver
    {
        public RhythmDspLink(IMachine machine)
        {
            this.machine = machine;
            Ready = new GPIO();
            tick = new LimitTimer(machine.ClockSource, 1000000, this, "tick", 1000, Direction.Descending, false, WorkMode.Periodic, true);
            tick.LimitReached += SendTick;
        }

        // Virtual time between 'T' messages; 0 turns them off. Applies from the next Connect or at once if connected.
        public long TickMicroseconds
        {
            get => tickMicroseconds;
            set
            {
                tickMicroseconds = Math.Max(0, value);
                ArmTick();
            }
        }

        public ulong TicksSent { get; private set; }

        public GPIO Ready { get; }

        public const uint Version = 1;

        public void Connect(string host, long port)
        {
            Disconnect();
            client = new TcpClient();
            client.NoDelay = true;
            client.Connect(host, (int)port);
            stream = client.GetStream();
            writer = new BinaryWriter(stream);
            reader = new BinaryReader(stream);
            Send('H');
            writer.Write(Version);
            writer.Flush();
            ServerVersion = reader.ReadUInt32();
            // tell the server where every wired pin stands now
            for(var pin = 0; pin < pins.Length; ++pin)
            {
                SendPin(pin, pins[pin]);
            }
            writer.Flush();
            ArmTick();
        }

        public void Disconnect()
        {
            tick.Enabled = false;
            try { client?.Close(); } catch(Exception) { }
            client = null;
            stream = null;
            writer = null;
            reader = null;
        }

        public bool Connected => client != null;

        public void OnGPIO(int number, bool value)
        {
            if(number < 0 || number >= pins.Length || pins[number] == value)
            {
                return;
            }
            pins[number] = value;
            PinChanges++;
            if(writer != null)
            {
                SendPin(number, value);
                // sent with the next byte, unless nothing follows: a pin change alone must reach the server too
                writer.Flush();
            }
        }

        public byte Transmit(byte value)
        {
            BytesTransferred++;
            if(writer == null)
            {
                return 0;
            }
            Send('B');
            writer.Write(value);
            writer.Flush();
            var reply = reader.ReadByte();
            var flags = reader.ReadByte();
            TraceLine(string.Format(CultureInfo.InvariantCulture, "B {0} {1:x2} {2:x2}", Now(), value, reply));
            var ready = (flags & 1) != 0;
            if(ready != readyLevel)
            {
                readyLevel = ready;
                Ready.Set(ready);
            }
            return reply;
        }

        public void FinishTransmission() { }

        public void Reset()
        {
            BytesTransferred = PinChanges = 0;
        }

        // The recorder's names
        public void StartTrace(string path)
        {
            StopTrace();
            trace = new StreamWriter(path, false, new UTF8Encoding(false), 1 << 16);
            trace.Write("# RhythmDspLink v1 (RhythmDspRecorder format): B us mosi miso | G us port offset value | M us text\n");
        }

        public void StartRawTrace(string path) { StartTrace(path); }

        public void StopTrace()
        {
            trace?.Flush();
            trace?.Dispose();
            trace = null;
        }

        public void StopRawTrace() { StopTrace(); }

        public void Mark(string text)
        {
            TraceLine("M " + Now() + " " + text.Replace('\n', ' '));
        }

        public void Gpio(string port, long offset, long value)
        {
            TraceLine(string.Format(CultureInfo.InvariantCulture, "G {0} {1} {2:x} {3:x}", Now(), port, offset, value));
        }

        public ulong Recorded => BytesTransferred;
        public ulong StatusQueryMatches => 0;
        public ulong Transmissions => 0;

        public ulong BytesTransferred { get; private set; }
        public ulong PinChanges { get; private set; }
        public uint ServerVersion { get; private set; }

        private void Send(char type)
        {
            writer.Write((byte)type);
            writer.Write((ulong)machine.ElapsedVirtualTime.TimeElapsed.TotalNanoseconds);
        }

        private void ArmTick()
        {
            tick.Enabled = false;
            if(tickMicroseconds > 0 && writer != null)
            {
                tick.Limit = (ulong)tickMicroseconds;
                tick.Value = tick.Limit;
                tick.Enabled = true;
            }
        }

        private void SendTick()
        {
            if(writer == null)
            {
                return;
            }
            Send('T');
            writer.Flush();
            TicksSent++;
        }

        private string Now()
        {
            return machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds.ToString(CultureInfo.InvariantCulture);
        }

        private void TraceLine(string line)
        {
            if(trace == null)
            {
                return;
            }
            trace.Write(line);
            trace.Write('\n');
        }

        private void SendPin(int pin, bool level)
        {
            Send('P');
            writer.Write((byte)pin);
            writer.Write((byte)(level ? 1 : 0));
        }

        private readonly IMachine machine;
        // strobe low, both selects high (idle) and reset released until told otherwise
        private readonly bool[] pins = { false, true, true, true };
        private bool readyLevel;
        private readonly LimitTimer tick;
        private long tickMicroseconds = 1000;
        private StreamWriter trace;
        private TcpClient client;
        private NetworkStream stream;
        private BinaryWriter writer;
        private BinaryReader reader;
    }
}
