// SPDX-License-Identifier: MPL-2.0
namespace Antmicro.Renode.Peripherals.SPI
{
    // The front panel clocks seven bytes per transfer and four switch banks
    // per scan. The 7474 switch table maps bank 3, byte 0, bit 6 to Play
    // (logical button 17). The first transfer after reset samples bank 3.
    public sealed class RhythmPanelKeys : ISPIPeripheral
    {
        public byte Transmit(byte value)
        {
            var pressed = PlayPressed && byteInScan == 0;
            byteInScan = (byteInScan + 1) % 28;
            BytesTransferred++;
            return pressed ? (byte)0x40 : (byte)0;
        }

        public void FinishTransmission() { }

        public void Reset()
        {
            byteInScan = 0;
            PlayPressed = false;
            BytesTransferred = 0;
        }

        public bool PlayPressed { get; set; }
        public ulong BytesTransferred { get; private set; }
        private int byteInScan;
    }
}
