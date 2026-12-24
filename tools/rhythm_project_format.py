"""Native Circuit Rhythm project layout (RUSE v1), shared by the offline tools.

Offsets follow the pinned Arrhythmia reader (see docs/ARRHYTHMIA.md) and the
projects tools/afterglow_pack.py and tools/rhythm_card.py author.
"""
import struct

PROJECT_MAGIC = b"RUSE"
PROJECT_VERSION = 1
PROJECT_SIZE = 0x29484            # bytes in a complete .ncs project

# Note patterns: 8 tracks x 8 patterns, one block per (track, pattern).
PATTERN_START = 0x2E4             # first track's first pattern
PATTERN_TRACK_STRIDE = 0x5140     # bytes from one track's patterns to the next
PATTERN_STRIDE = 0xA28            # bytes from one pattern to the next
PATTERN_LOCKS_AT = 0x128          # parameter lock lanes inside a pattern block

# Per-track sample settings after the patterns.
SAMPLE_SLOTS_AT = 0x28CEC         # one sample-slot byte per track
SAMPLE_PARAMS_AT = 0x28D16        # first track's 41-byte parameter block
SAMPLE_PARAMS_STRIDE = 41


def pattern_offset(track, pattern):
    """Byte offset of a 0-based track's 0-based pattern block."""
    if not (0 <= track < 8 and 0 <= pattern < 8):
        raise ValueError("track and pattern are 0..7")
    return PATTERN_START + track * PATTERN_TRACK_STRIDE + pattern * PATTERN_STRIDE


def is_project(image):
    """A complete project image with the RUSE magic (version not checked)."""
    return len(image) == PROJECT_SIZE and bytes(image[:4]) == PROJECT_MAGIC


def is_project_v1(image):
    """A complete project whose header says RUSE, its own size, and version 1."""
    return len(image) == PROJECT_SIZE and struct.unpack_from("<4sII", image) == (
        PROJECT_MAGIC, PROJECT_SIZE, PROJECT_VERSION)


def blank_project():
    """A zeroed project-sized buffer carrying only the magic and size words."""
    data = bytearray(PROJECT_SIZE)
    struct.pack_into("<4sI", data, 0, PROJECT_MAGIC, PROJECT_SIZE)
    return data
