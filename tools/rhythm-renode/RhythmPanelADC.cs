// SPDX-License-Identifier: MPL-2.0
using System;
using Antmicro.Renode.Core;
using Antmicro.Renode.Core.Structure;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.DMA;

namespace Antmicro.Renode.Peripherals.Analog
{
    // Regular simultaneous triple conversions (RM0385), triggered by TIM3 CC4.
    public sealed class RhythmPanelADC : IDoubleWordPeripheral, IWordPeripheral, IKnownSize, IGPIOReceiver
    {
        public long Size => 0x400;
        public GPIO SampleRequest { get; } = new GPIO();
        public GPIO IRQ { get; } = new GPIO();
        public ulong Scans { get; private set; }

        public RhythmPanelADC()
        {
            Reset();
        }

        public void Reset()
        {
            Array.Clear(registers, 0, registers.Length);
            ClearLevels();
            Ranks = 0;
            Scans = 0;
            IRQ.Unset();
            SampleRequest.Unset();
        }

        public uint ReadDoubleWord(long offset)
        {
            uint v = registers[offset / 4];
            if(offset < 0x300 && (offset & 255) == 0x4c)
            {
                registers[(offset & 0x300) / 4] &= ~2u;
                UpdateIrq();
            }
            return v;
        }

        public ushort ReadWord(long offset) => (ushort)(ReadDoubleWord(offset & ~3L) >> (int)((offset & 2) * 8));
        public void WriteWord(long offset, ushort value)
        {
            int shift = (int)((offset & 2) * 8);
            WriteDoubleWord(offset & ~3L, (registers[offset / 4] & ~(0xffffu << shift)) | ((uint)value << shift));
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(offset == 0x308 || (offset < 0x300 && (offset & 255) == 0x4c)) return;
            if(offset < 0x300 && (offset & 255) == 0)
            {
                registers[offset / 4] &= value;
                UpdateIrq();
                return;
            }
            registers[offset / 4] = value;
        }

        public void OnGPIO(int number, bool level)
        {
            uint master = registers[2], common = registers[0x304 / 4];
            uint edges = (master >> 28) & 3;
            if((edges & (level ? 1u : 2u)) == 0 || ((master >> 24) & 15) != 6) return;
            if((common & 31) != 0x16 || ((common >> 14) & 3) != 1) return;
            for(int unit = 0; unit < 3; unit++)
            {
                if((registers[unit * 64 + 2] & 1) == 0) return;
            }
            int count = (int)((registers[0x2c / 4] >> 20) & 15) + 1;
            for(int rank = 0; rank < count; rank++)
            {
                for(int unit = 0; unit < 3; unit++)
                {
                    int baseIndex = unit * 64;
                    // Fixed midscale panel voltages unless SetLevel overrides this unit and rank (a 12-bit
                    // level); pack to the guest's resolution and alignment.
                    int bits = 12 - 2 * (int)((registers[baseIndex + 1] >> 24) & 3);
                    int key = unit * 16 + rank;
                    int inputLevel = levels[key];
                    // The 32 velocity pads: ADC3 (unit 2) ranks 0-3, eight pads each, one per scan of the eight-scan
                    // DMA block (the pad scanner reads pad 8g+k from scan k, rank 3-g, of that block); a held pad
                    // reads its level only in its own scan.
                    if(unit == 2 && rank < 4)
                    {
                        int pad = (3 - rank) * 8 + (int)((Scans + (ulong)PadScanOffset) % 8);
                        if(padLevels[pad] >= 0)
                        {
                            inputLevel = padLevels[pad];
                        }
                    }
                    uint result = inputLevel >= 0 ? (uint)inputLevel >> (12 - bits) : 1u << (bits - 1);
                    if((registers[baseIndex + 2] & (1u << 11)) != 0) result <<= 16 - bits;
                    registers[baseIndex + 0x4c / 4] = result;
                    registers[baseIndex] |= 2;
                    registers[0x308 / 4] = result;
                    SampleRequest.Blink();
                }
            }
            Ranks = count;
            Scans++;
            UpdateIrq();
        }

        // Hold one input at a 12-bit level (0-4095) in place of midscale; -1 means midscale.
        public void SetLevel(int unit, int rank, int level)
        {
            if(unit < 0 || unit > 2 || rank < 0 || rank > 15 || level < -1 || level > 4095)
            {
                throw new ArgumentException("Expected unit 0-2, rank 0-15 and a level of -1 or 0-4095.");
            }
            levels[unit * 16 + rank] = level;
        }

        // Hold one velocity pad (0-31) at a 12-bit level in its own scan; -1 releases it.
        public void SetPad(int pad, int level)
        {
            if(pad < 0 || pad > 31 || level < -1 || level > 4095)
            {
                throw new ArgumentException("Expected pad 0-31 and a level of -1 or 0-4095.");
            }
            padLevels[pad] = level;
        }

        // Which scan of the eight-scan block the first scan after reset is (if the guest's DMA block starts elsewhere).
        public int PadScanOffset { get; set; }

        // Back to the power-on panel: every input at midscale, except the pads (ADC3 ranks 0-3) at 0, ADC1's four ranks, which sample VREFINT (the
        // firmware divides each knob reading by them, 0x0802BEF4), and Master Volume (ADC2 rank 3) at about 192/255.
        public void ClearLevels()
        {
            for(int i = 0; i < levels.Length; i++)
            {
                levels[i] = -1;
            }
            for(int rank = 0; rank < 4; rank++)
            {
                levels[rank] = RhythmFactoryCal.VrefintCal;
            }
            levels[16 + MasterVolumeRank] = DefaultMasterVolume;
            for(int rank = 0; rank < 4; rank++)
            {
                levels[32 + rank] = 0;   // the velocity pads at rest (ADC3 ranks 0-3); at midscale they read as held
            }
            for(int i = 0; i < padLevels.Length; i++)
            {
                padLevels[i] = -1;
            }
        }

        public const int MasterVolumeRank = 3;
        public const int DefaultMasterVolume = 192 * 16;

        public int Ranks { get; private set; }

        private void UpdateIrq()
        {
            bool active = false;
            for(int unit = 0; unit < 3; unit++)
            {
                int b = unit * 64;
                active |= (registers[b] & 2) != 0 && (registers[b + 1] & 32) != 0;
            }
            IRQ.Set(active);
        }
        private readonly uint[] registers = new uint[0x400 / 4];
        private readonly int[] levels = new int[48];
        private readonly int[] padLevels = new int[32];
    }
}

namespace Antmicro.Renode.Peripherals.Analog
{
    // The STM32F7 factory calibration words in system memory (0x1FF0F44A..0x1FF0F44F, RM0385 / datasheet): VREFINT
    // measured at 3.3 V and the temperature sensor at 30 and 110 C. The panel's knob scaling reads VREFINT_CAL; left
    // unmapped it read 0 and every knob read 0. Map at 0x1FF0F440 (size 0x10).
    public sealed class RhythmFactoryCal : IBytePeripheral, IWordPeripheral, IDoubleWordPeripheral, IKnownSize
    {
        public const int VrefintCal = 1502;   // typical 1.21 V at VDDA 3.3 V, 12-bit
        public long Size => 0x10;
        public void Reset() { }
        public byte ReadByte(long offset) => (byte)(Word(offset & ~1L) >> (int)((offset & 1) * 8));
        public ushort ReadWord(long offset) => Word(offset);
        public uint ReadDoubleWord(long offset) => Word(offset) | ((uint)Word(offset + 2) << 16);
        public void WriteByte(long offset, byte value) { }
        public void WriteWord(long offset, ushort value) { }
        public void WriteDoubleWord(long offset, uint value) { }

        private static ushort Word(long offset)
        {
            switch(offset)
            {
            case 0xA: return VrefintCal;
            case 0xC: return 940;    // TS_CAL1, typical (30 C)
            case 0xE: return 1205;   // TS_CAL2, typical (110 C)
            default: return 0;
            }
        }
    }
}

namespace Antmicro.Renode.Peripherals.DMA
{
    // Add double-buffer mode for the panel's stream only. Stock DMA still
    // transfers each halfword over the system bus and raises its completion IRQ.
    public sealed class RhythmPanelDMA : NullRegistrationPointPeripheralContainer<STM32DMA>, IDoubleWordPeripheral, IKnownSize, IGPIOReceiver
    {
        public RhythmPanelDMA(IMachine machine, bool panelStream = true) : base(machine)
        {
            this.panelStream = panelStream;
        }
        public long Size => 0x400;
        public ulong Blocks { get; private set; }
        public override void Reset()
        {
            config = buffer0 = buffer1 = count = 0;
            spi4RxReload = spi4TxReload = 0;
            deferredQspiWrite = false;
            Blocks = 0;
        }
        public uint ReadDoubleWord(long offset)
        {
            if(panelStream && offset == 0xB8 && deferredQspiWrite)
            {
                if(RegisteredPeripheral.ReadDoubleWord(0xBC) == 0) deferredQspiWrite = false;
                else return RegisteredPeripheral.ReadDoubleWord(offset) | 1u;
            }
            switch(panelStream ? offset : -1)
            {
            case 0x10: return (RegisteredPeripheral.ReadDoubleWord(offset) & ~BankBits) | (config & BankBits);
            case 0x1c: return buffer0;
            case 0x20: return buffer1;
            default: return RegisteredPeripheral.ReadDoubleWord(offset);
            }
        }
        public void WriteDoubleWord(long offset, uint value)
        {
            if(panelStream)
            {
                // SPI4's panel scan programs NDTR once and then re-arms both
                // normal-mode streams. Renode uses the depleted live counter
                // on the next enable. Preserve the guest's last programmed N.
                if(offset == Spi4RxControl + 4) spi4RxReload = value & 0xffff;
                if(offset == Spi4TxControl + 4) spi4TxReload = value & 0xffff;
                if(offset == Spi4RxControl || offset == Spi4TxControl)
                {
                    bool rx = offset == Spi4RxControl;
                    uint mode = value & (DoubleBuffer | Circular | Direction | 1u);
                    if(mode == (rx ? 1u : 0x41u)
                        && RegisteredPeripheral.ReadDoubleWord(offset + 8) == Spi4Data
                        && (RegisteredPeripheral.ReadDoubleWord(offset) & 1u) == 0
                        && RegisteredPeripheral.ReadDoubleWord(offset + 4) == 0)
                    {
                        RegisteredPeripheral.WriteDoubleWord(offset + 4, rx ? spi4RxReload : spi4TxReload);
                    }
                }
            }
            if(panelStream && offset == 0xB8)
            {
                if((value & (DoubleBuffer | Circular | Direction | 1u)) == 0x41 &&
                   RegisteredPeripheral.ReadDoubleWord(0xC0) == 0xA0001020u &&
                   RegisteredPeripheral.ReadDoubleWord(0xBC) != 0)
                {
                    deferredQspiWrite = true;
                    RegisteredPeripheral.WriteDoubleWord(offset, value & ~1u);
                    return;
                }
                if((value & 1u) == 0) deferredQspiWrite = false;
            }
            switch(panelStream ? offset : -1)
            {
            case 0x10: config = value; value &= ~BankBits; break;
            case 0x14: count = value & 0xffff; break;
            case 0x1c: buffer0 = value; break;
            case 0x20: buffer1 = value; return;
            }
            RegisteredPeripheral.WriteDoubleWord(offset, value);
            // Stock DMA runs the normal memory-to-SPI stream immediately when armed.
            if(offset == 0x70 && (value & (DoubleBuffer | Circular | Direction | 1u)) == 0x41 && RegisteredPeripheral.ReadDoubleWord(0x74) == 0)
                RegisteredPeripheral.WriteDoubleWord(offset, value & ~1u);
        }
        public void OnGPIO(int number, bool value)
        {
            if(!value || (config & 1) == 0 || RegisteredPeripheral.ReadDoubleWord(0x14) == 0) return;
            if((config & DoubleBuffer) != 0)
                RegisteredPeripheral.WriteDoubleWord(0x1c, (config & Target) == 0 ? buffer0 : buffer1);
            RegisteredPeripheral.OnGPIO(0, true);
            if(RegisteredPeripheral.ReadDoubleWord(0x14) != 0) return;
            Blocks++;
            if((config & (DoubleBuffer | Circular)) != 0)
            {
                if((config & DoubleBuffer) != 0) config ^= Target;
                RegisteredPeripheral.WriteDoubleWord(0x14, count);
            }
            else
            {
                config &= ~1u;
                RegisteredPeripheral.WriteDoubleWord(0x10, config);
            }
        }
        private readonly bool panelStream;
        private const long Spi4RxControl = 0x58, Spi4TxControl = 0x70;
        private const uint Spi4Data = 0x4001340C;
        private uint spi4RxReload, spi4TxReload;
        private bool deferredQspiWrite;
        private const uint Circular = 1u << 8, Direction = 3u << 6;
        private const uint DoubleBuffer = 1u << 18, Target = 1u << 19, BankBits = DoubleBuffer | Target;
        private uint config, count, buffer0, buffer1;
    }
}

namespace Antmicro.Renode.Peripherals.SPI
{
    // Minimal SPI2 DSP status responder: observes MOSI and returns 0x01 on the final
    // byte of the 0x80802b + 0x400000 status query so guest init reaches USB bring-up.
    public sealed class RhythmDspBusObserver : ISPIPeripheral
    {
        public ulong BytesTransferred { get; private set; }
        public ulong StatusQueryMatches { get; private set; }

        public byte Transmit(byte value)
        {
            shiftRegister = ((shiftRegister << 8) | value) & 0xffffffffffffUL;
            BytesTransferred++;
            if(shiftRegister == 0x80802b400000UL)
            {
                StatusQueryMatches++;
                return 1;
            }
            return 0;
        }

        public void FinishTransmission() { }

        public void Reset()
        {
            BytesTransferred = StatusQueryMatches = shiftRegister = 0;
        }
        private ulong shiftRegister;
    }
}
