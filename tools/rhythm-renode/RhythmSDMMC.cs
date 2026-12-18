using Antmicro.Renode.Core;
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
                    return (val & ~0x40u) | 0x01u;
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
            }
            base.WriteDoubleWord(offset, value);
        }

        private uint prevCmd;
        private uint lastCmd;
        private uint lastArg;
    }
}
