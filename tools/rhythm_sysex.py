"""Shared Novation Circuit Rhythm file-SysEx framing, nibble, and 7-bit helpers."""

RHYTHM_FILE_SYSEX_ID = (0x00, 0x20, 0x29, 0x01, 0x63, 0x03)


def encode_u32_nibbles(value):
    """Encode an unsigned 32-bit integer as eight big-endian 4-bit nibbles."""
    value = int(value) & 0xFFFFFFFF
    return [(value >> shift) & 0x0F for shift in range(28, -1, -4)]


def decode_u32_nibbles(nibbles):
    """Decode big-endian 4-bit nibbles back into an unsigned integer."""
    value = 0
    for nibble in nibbles:
        value = (value << 4) | (int(nibble) & 0x0F)
    return value


def pack_7bit(data):
    """Pack raw bytes into 7-bit MIDI bytes (1 top-bits byte per up to 7 bytes)."""
    out = []
    for at in range(0, len(data), 7):
        group = data[at:at + 7]
        out.append(sum(((byte >> 7) & 1) << bit for bit, byte in enumerate(group)))
        out.extend(byte & 0x7F for byte in group)
    return out


def unpack_7bit(data):
    """Inverse of pack_7bit: restore raw bytes from 7-bit packed MIDI bytes."""
    out = bytearray()
    for at in range(0, len(data), 8):
        group = data[at:at + 8]
        top_bits = group[0]
        out.extend(
            (byte & 0x7F) | (((top_bits >> bit) & 1) << 7)
            for bit, byte in enumerate(group[1:])
        )
    return bytes(out)


def build_file_sysex(cmd, data=()):
    """Build a complete Novation Rhythm file-service SysEx message."""
    return [0xF0, *RHYTHM_FILE_SYSEX_ID, cmd, *data, 0xF7]
