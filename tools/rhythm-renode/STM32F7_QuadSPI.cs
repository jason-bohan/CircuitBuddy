// SPDX-License-Identifier: MPL-2.0
// F7 read-side DMA adapter for Renode 1.17.1's STM32H7_QuadSPI.
// The controller performs the serial transfers and the stock STM32DMA moves
// data over the system bus. No access to guest RAM or to the flash contents.
using Antmicro.Renode.Core;
using Antmicro.Renode.Core.Structure;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.SPI
{
    public sealed class STM32F7_QuadSPI : NullRegistrationPointPeripheralContainer<STM32H7_QuadSPI>, IDoubleWordPeripheral, IWordPeripheral, IBytePeripheral, IKnownSize
    {
        public STM32F7_QuadSPI(IMachine machine) : base(machine)
        {
        }

        public long Size => 0x1000;
        public GPIO RxDMA { get; } = new GPIO();

        public override void Reset()
        {
            dmaEnabled = false;
            inRequest = false;
            latchedSmf = false;
            bytesRead = 0;
            bytesWritten = 0;
            ccr = 0;
            RxDMA.Unset();
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(offset == Control)
            {
                dmaEnabled = (value & DmaEnable) != 0;
                // DMAEN is an F7-only bit; the serial controller handles EN etc.
                value &= ~DmaEnable;
            }
            else if(offset == FlagClear && (value & StatusMatch) != 0)
            {
                latchedSmf = false;
            }
            else if(offset == Communication)
            {
                latchedSmf = false;
                ccr = value;
                // MX25L256 4READ4B at the guest's six SDR quad dummy clocks:
                // 24 wire bits at four lines. The H7 model counts in bytes
                // using single-wire clocks instead. Retain the real CCR for
                // software readback while sending three dummy bytes on SPI.
                if((value & 0x800000FFu) == 0xEC && ((value >> 24) & 3) == 3 &&
                    ((value >> 18) & 31) == 6)
                {
                    value = (value & ~(31u << 18)) | (24u << 18);
                }
            }
            else if(offset == Data)
            {
                bytesWritten += 4;
            }
            controller.WriteDoubleWord(offset, value);
            ServiceDma();
        }

        public uint ReadDoubleWord(long offset)
        {
            if(offset == Communication) return ccr;
            uint result = controller.ReadDoubleWord(offset);
            if(offset == Status)
            {
                // STM32H7_QuadSPI can drop SMF when FCR clears only CTCF; preserve SMF until CSMF.
                if((result & StatusMatch) != 0) latchedSmf = true;
                else if(latchedSmf) result |= StatusMatch;
            }
            if(offset == Data) bytesRead += 4;
            return offset == Control && dmaEnabled ? result | DmaEnable : result;
        }

        public ushort ReadWord(long offset)
        {
            ushort result = controller.ReadWord(offset);
            if(offset == Data) bytesRead += 2;
            return result;
        }

        public byte ReadByte(long offset)
        {
            byte result = controller.ReadByte(offset);
            if(offset == Data) bytesRead++;
            return result;
        }

        public void WriteWord(long offset, ushort value)
        {
            if(offset == Data) bytesWritten += 2;
            controller.WriteWord(offset, value);
        }

        public void WriteByte(long offset, byte value)
        {
            if(offset == Data) bytesWritten++;
            controller.WriteByte(offset, value);
        }

        private void ServiceDma()
        {
            if(!dmaEnabled || inRequest) return;
            uint fmode = (ccr >> 26) & 3;
            uint dmode = (ccr >> 24) & 3;
            if(dmode == 0 || (fmode != 0 && fmode != 1)) return;
            uint control = controller.ReadDoubleWord(Control);
            if((control & 1) == 0) return;
            uint threshold = ((control >> 8) & 31) + 1;
            inRequest = true;
            try
            {
                while(true)
                {
                    uint status = controller.ReadDoubleWord(Status);
                    if(fmode == 1)
                    {
                        uint available = (status >> 8) & 63;
                        if(available == 0 || (available < threshold && (status & TransferComplete) == 0)) break;
                        ulong before = bytesRead;
                        RxDMA.Blink();
                        // Renode STM32DMA services a request synchronously. An
                        // unarmed or exhausted stream cannot consume any bytes.
                        if(bytesRead == before) break;
                    }
                    else
                    {
                        if((status & TransferComplete) != 0) break;
                        ulong before = bytesWritten;
                        RxDMA.Blink();
                        if(bytesWritten == before) break;
                    }
                }
            }
            finally
            {
                inRequest = false;
            }
        }

        private STM32H7_QuadSPI controller => RegisteredPeripheral;
        private uint ccr;
        private bool dmaEnabled, inRequest, latchedSmf;
        private ulong bytesRead, bytesWritten;
        private const uint DmaEnable = 1u << 2, TransferComplete = 1u << 1, StatusMatch = 1u << 3;
        private const long Control = 0, Status = 8, FlagClear = 0x0C, Communication = 0x14, Data = 0x20;
    }
}

namespace Antmicro.Renode.Peripherals.DMA
{
    // RM0410 normal mode clears EN after a completed non-circular transfer.
    // Renode 1.17.1's STM32DMA sets TCIF and NDTR but retains EN. Complete
    // this last transition after the stock engine consumes an actual request.
    public sealed class STM32F7_NormalDmaRequest : IGPIOReceiver
    {
        public STM32F7_NormalDmaRequest(STM32DMA dma, int stream)
        {
            this.dma = dma;
            this.stream = stream;
            streamControl = 0x10 + 0x18 * stream;
        }

        public void Reset() { }

        public void OnGPIO(int number, bool value)
        {
            if(!value) return;
            uint control = dma.ReadDoubleWord(streamControl);
            long countRegister = streamControl + 4;
            if(dma.ReadDoubleWord(countRegister) == 0) return;
            if((control & 1) == 0)
            {
                // Release a deferred memory-to-QSPI stream once QSPI requests DMA.
                if(stream == 7 && (control & 0xC1u) == 0x40u && dma.ReadDoubleWord(streamControl + 8) == 0xA0001020u)
                {
                    dma.WriteDoubleWord(streamControl, control | 1u);
                    if(dma.ReadDoubleWord(countRegister) == 0)
                    {
                        dma.WriteDoubleWord(streamControl, control & ~1u);
                    }
                }
                return;
            }
            dma.OnGPIO(stream, true);
            const uint CircularOrDoubleBuffer = (1u << 8) | (1u << 18);
            if((control & CircularOrDoubleBuffer) == 0 && dma.ReadDoubleWord(countRegister) == 0)
            {
                dma.WriteDoubleWord(streamControl, control & ~1u);
            }
        }

        private readonly STM32DMA dma;
        private readonly int stream;
        private readonly long streamControl;
    }
}
