"""Exercise Renode SD storage across process restarts, without Rhythm firmware."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from live_usb_bridge import sd_attachment

OFFSET = 4096
BLOCK = bytes(range(256)) * 2
SIZE = 8 << 20


def read_sector(renode, root, seed, output=None, *, write=False):
    # The small synthetic SDSC card uses byte addresses. Access only the
    # model, without a CPU, DMA, a mounted volume or a physical device.
    board = root / "card.repl"
    board.write_text("sdmmc: SD.STM32FSDMMC @ sysbus 0x40012c00\n" + sd_attachment(seed, output))
    commands = ["import System", "card=self.Machine['sysbus.sdmmc.sdCard']", "card.HandleCommand(16,512)"]
    if write:
        commands.extend([f"card.HandleCommand(24,{OFFSET})",
                         "card.WriteData(System.Array[System.Byte]([x%256 for x in range(512)]))"])
    commands.extend([f"card.HandleCommand(17,{OFFSET})",
                     "print('SD_READ=' + ''.join('%02x'%x for x in card.ReadData(512)))"])
    (root / "probe.resc").write_text(
        'mach create\nmachine LoadPlatformDescription @card.repl\npython "' + "; ".join(commands) + '"\nquit\n')
    proc = subprocess.run([renode, "--disable-xwt", "--plain", "--console", "probe.resc"],
                          cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=60, check=True)
    reads = [line[8:] for line in proc.stdout.splitlines() if line.startswith("SD_READ=")]
    if len(reads) != 1 or "Renode is quitting" not in proc.stdout:
        raise RuntimeError("Missing sector or incomplete shutdown: " + proc.stdout[-1200:])
    return bytes.fromhex(reads[0])


def probe(renode):
    with TemporaryDirectory(prefix="cb-sd-") as folder:
        root = Path(folder)
        seed, saved = root / "seed.img", root / "saved.img"
        original = bytes(SIZE)
        seed.write_bytes(original)
        expected = original[:OFFSET] + BLOCK + original[OFFSET + len(BLOCK):]
        if read_sector(renode, root, seed, write=True) != BLOCK or seed.read_bytes() != original:
            raise RuntimeError("Nonpersistent control failed")
        if read_sector(renode, root, seed, saved, write=True) != BLOCK or saved.read_bytes() != expected:
            raise RuntimeError("Warm or whole-image check failed")
        if read_sector(renode, root, saved) != BLOCK or saved.read_bytes() != expected:
            raise RuntimeError("Fresh process could not recover the sector")
        if seed.read_bytes() != original:
            raise RuntimeError("Seed changed")
        return {"scope": "Renode SD peripheral only", "native_save_verified": False,
                "seed_sha256": hashlib.sha256(original).hexdigest(),
                "output_sha256": hashlib.sha256(expected).hexdigest(),
                "offset": OFFSET, "bytes": len(BLOCK), "fresh_process_read": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renode", default="renode")
    args = parser.parse_args()
    print(json.dumps(probe(str(Path(args.renode).resolve()) if "/" in args.renode else args.renode), indent=2))
