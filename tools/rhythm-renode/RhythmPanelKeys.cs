// SPDX-License-Identifier: MPL-2.0

namespace Antmicro.Renode.Peripherals.SPI
{
    // The front panel clocks seven bytes per transfer and four switch banks
    // per scan. The 7474 switch table maps bank 3, byte 0, bit 6 to Play
    // (logical button 17). The first transfer after reset samples bank 3.
    //
    // Any switch can be held: Press(position, bit) sets bit `bit` of byte
    // `position` of the 28-byte scan (0-6 is bank 3, as above; the other
    // three transfers follow in scan order). PlayPressed is position 0, bit 6.
    // LastScan holds what the main chip clocked out during the last whole scan
    // (it may carry LED or column-select data), as hex.
    public sealed class RhythmPanelKeys : ISPIPeripheral
    {
        public byte Transmit(byte value)
        {
            var pos = byteInScan;
            var reply = pressed[pos];
            if(pos == 0 && PlayPressed)
            {
                reply |= 0x40;
            }
            current[pos] = value;
            byteInScan = (byteInScan + 1) % ScanBytes;
            if(byteInScan == 0)
            {
                System.Array.Copy(current, last, ScanBytes);
                Scans++;
            }
            BytesTransferred++;
            return reply;
        }

        public void FinishTransmission() { }

        public void Reset()
        {
            byteInScan = 0;
            PlayPressed = false;
            BytesTransferred = 0;
            Scans = 0;
            System.Array.Clear(pressed, 0, ScanBytes);
            System.Array.Clear(current, 0, ScanBytes);
            System.Array.Clear(last, 0, ScanBytes);
        }

        public void Press(int position, int bit)
        {
            pressed[Check(position, bit)] |= (byte)(1 << bit);
        }

        public void Release(int position, int bit)
        {
            pressed[Check(position, bit)] &= (byte)~(1 << bit);
        }

        public void ReleaseAll()
        {
            System.Array.Clear(pressed, 0, ScanBytes);
            PlayPressed = false;
        }

        public string LastScan
        {
            get
            {
                var sb = new System.Text.StringBuilder(ScanBytes * 2);
                foreach(var b in last)
                {
                    sb.Append(b.ToString("x2"));
                }
                return sb.ToString();
            }
        }

        public bool PlayPressed { get; set; }
        public ulong BytesTransferred { get; private set; }
        public ulong Scans { get; private set; }

        private static int Check(int position, int bit)
        {
            if(position < 0 || position >= ScanBytes || bit < 0 || bit > 7)
            {
                throw new System.ArgumentException("Expected scan position 0-27 and bit 0-7.");
            }
            return position;
        }

        private const int ScanBytes = 28;
        private readonly byte[] pressed = new byte[ScanBytes];
        private readonly byte[] current = new byte[ScanBytes];
        private readonly byte[] last = new byte[ScanBytes];
        private int byteInScan;
    }
}
