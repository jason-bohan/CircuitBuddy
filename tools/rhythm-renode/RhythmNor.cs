using Antmicro.Renode.Peripherals.Memory;
using Antmicro.Renode.Peripherals.SPI.NORFlash;

namespace Antmicro.Renode.Peripherals.SPI
{
    // MX25L25635F commands used by the 7474 boot sequence. The generic
    // peripheral owns the command address, ID and backing storage.
    public sealed class RhythmNor : GenericSpiFlash, ISPIPeripheral
    {
        public RhythmNor(MappedMemory underlyingMemory)
            : base(underlyingMemory, 0xc2, 0x20, 0x19)
        {
        }

        public bool QuadMode { get; private set; }

        public new void Reset()
        {
            QuadMode = false;
            base.Reset();
        }

        protected override void RecognizeOperation(byte firstByte)
        {
            var command = (Commands)firstByte;
            switch(command)
            {
            case Commands.EnterQuadInputOutputMode:
            case Commands.ResetQuadInputOutputMode:
                QuadMode = command == Commands.EnterQuadInputOutputMode;
                currentOperation.State = DecodedOperation.OperationState.HandleCommand;
                return;
            case Commands.MultipleIoReadID:
                // QPI RDID (AFh) only responds after EQIO (35h).
                if(!QuadMode)
                {
                    currentOperation.State = DecodedOperation.OperationState.HandleCommand;
                    return;
                }
                break;
            }
            base.RecognizeOperation(firstByte);
        }

        protected override int GetDummyBytes(Commands command)
        {
            // 7474 uses 4READ4B with six clocks on four lines. Renode's
            // byte-serial interface therefore clocks three bytes before data.
            if(command == Commands.QuadInputOutputFastRead4byte)
            {
                return 3;
            }
            return base.GetDummyBytes(command);
        }
    }
}
