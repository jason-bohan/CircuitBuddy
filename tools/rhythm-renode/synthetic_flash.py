"""Generate a deterministic, synthetic backing file for the Rhythm's 32 MiB NOR.

The offsets are physical NOR addresses. USB mass-storage offset zero corresponds
to NOR 0x94000, so USB offset 0x40000 is NOR 0xd4000. See Arrhythmia
tools/norbackup.py, revision 9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30.
The boot records, volume serials and text files are original test fixtures.
"""
import argparse
import hashlib
import struct
from pathlib import Path

NOR_BYTES = 0x2000000
WELCOME_BASE = 0x94000
CONTENT_BASE = 0xD4000
SECTOR = 4096
LABEL = b"RHYTHM     "


def _entry(name, attribute, cluster, length):
    result = bytearray(32)
    result[:11] = name
    result[11] = attribute
    # A reproducible DOS write date of 1980-01-01.
    struct.pack_into("<HHI", result, 24, 0x21, cluster, length)
    return result


def _volume(image, base, end, bits, marker, payload):
    total = (end - base) // SECTOR
    # One sector per cluster, one reserved sector, two FATs and one root
    # directory sector. A conservative FAT size also accounts for entries 0/1.
    fat_sectors = ((total + 2) * bits + SECTOR * 8 - 1) // (SECTOR * 8)
    root_sector = 1 + 2 * fat_sectors
    data_sector = root_sector + 1
    boot = bytearray(SECTOR)
    boot[:11] = b"\xeb\x3c\x90BUDDYSIM"
    struct.pack_into("<HBHBHHBHHHII", boot, 11,
                     SECTOR, 1, 1, 2, SECTOR // 32, total, 0xF8, fat_sectors,
                     1, 1, 0, 0)
    boot[36] = 0x80
    boot[38] = 0x29
    struct.pack_into("<I", boot, 39, 0x42504400 + bits)
    boot[43:54] = LABEL
    boot[54:62] = f"FAT{bits:<5}".encode("ascii")
    boot[510:512] = b"\x55\xaa"
    image[base:base + SECTOR] = boot

    fat = bytearray(fat_sectors * SECTOR)
    # FAT[0] is the media descriptor; FAT[1] and the file's cluster 2 are EOC.
    if bits == 12:
        fat[:5] = bytes.fromhex("f8 ff ff ff 0f")
    else:
        struct.pack_into("<HHH", fat, 0, 0xFFF8, 0xFFFF, 0xFFFF)
    start = base + SECTOR
    image[start:start + 2 * len(fat)] = fat * 2
    root = bytearray(SECTOR)
    root[:32] = _entry(LABEL, 0x08, 0, 0)
    root[32:64] = _entry(marker, 0x20, 2, len(payload))
    start = base + root_sector * SECTOR
    image[start:start + SECTOR] = root
    start = base + data_sector * SECTOR
    image[start:start + len(payload)] = payload


def make_image(mode="synthetic"):
    image = bytearray(b"\xff") * NOR_BYTES
    if mode == "erased":
        return image
    if mode != "synthetic":
        raise ValueError(f"Unknown flash mode: {mode}")
    _volume(image, WELCOME_BASE, CONTENT_BASE, 12, b"WELCOME TXT",
            b"CircuitBuddy synthetic welcome volume.\r\n")
    _volume(image, CONTENT_BASE, NOR_BYTES, 16, b"CONTENT TXT",
            b"CircuitBuddy synthetic content volume.\r\n")
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new local backing file")
    parser.add_argument("--mode", choices=("erased", "synthetic"), default="synthetic")
    args = parser.parse_args()
    image = make_image(args.mode)
    with args.output.open("xb") as stream:
        stream.write(image)
    print(f"{hashlib.sha256(image).hexdigest()}  {args.output}")


if __name__ == "__main__":
    main()
