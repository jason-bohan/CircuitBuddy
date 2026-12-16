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
            bytesRead = 0;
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
            else if(offset == Communication)
            {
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
            controller.WriteDoubleWord(offset, value);
            RequestRx();
        }

        public uint ReadDoubleWord(long offset)
        {
            if(offset == Communication) return ccr;
            uint result = controller.ReadDoubleWord(offset);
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

        public void WriteWord(long offset, ushort value) => controller.WriteWord(offset, value);
        public void WriteByte(long offset, byte value) => controller.WriteByte(offset, value);

        private void RequestRx()
        {
            if(!dmaEnabled || inRequest || ((ccr >> 26) & 3) != 1) return;
            uint control = controller.ReadDoubleWord(Control);
            if((control & 1) == 0) return;
            uint threshold = ((control >> 8) & 31) + 1;
            inRequest = true;
            try
            {
                while(true)
                {
                    uint status = controller.ReadDoubleWord(Status);
                    uint available = (status >> 8) & 63;
                    if(available == 0 || (available < threshold && (status & 2) == 0)) break;
                    ulong before = bytesRead;
                    RxDMA.Blink();
                    // Renode STM32DMA services a request synchronously. An
                    // unarmed or exhausted stream cannot consume any bytes.
                    if(bytesRead == before) break;
                }
            }
            finally
            {
                inRequest = false;
            }
        }

        private STM32H7_QuadSPI controller => RegisteredPeripheral;
        private uint ccr;
        private bool dmaEnabled, inRequest;
        private ulong bytesRead;
        private const uint DmaEnable = 1u << 2;
        private const long Control = 0, Status = 8, Communication = 0x14, Data = 0x20;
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
            if((control & 1) == 0 || dma.ReadDoubleWord(countRegister) == 0) return;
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
