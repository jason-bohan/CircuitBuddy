"""USB-MIDI 1.0 event packets on cable 0, as the Renode bridges carry them (8 hex digits each)."""

CIN_SYSEX_CONTINUES = 0x4            # three SysEx bytes, more to come
CIN_SYSEX_ENDS = (0x5, 0x6, 0x7)     # last one, two or three bytes of a SysEx (or a 1-byte system common)
CIN_SINGLE_BYTE = 0xF                # a real-time byte
CIN_TWO_BYTE = (0xC, 0xD)            # program change, channel pressure
CIN_THREE_BYTE = (0x8, 0x9, 0xA, 0xB, 0xE)
SYSEX_START, SYSEX_END = 0xF0, 0xF7
TRANSPORT_REALTIME = frozenset((0xFA, 0xFB, 0xFC))   # Start, Continue, Stop
CLOCK_AND_TRANSPORT = TRANSPORT_REALTIME | {0xF8}


def sysex_to_usb_packets(message):
    """One complete SysEx message (F0 ... F7) as cable-0 packets in hex: CIN 4 per full
    three-byte chunk, then CIN 5, 6 or 7 for the last one to three bytes."""
    data = bytes(message)
    packets = []
    for pos in range(0, len(data), 3):
        chunk = data[pos:pos + 3]
        cin = CIN_SYSEX_CONTINUES if pos + 3 < len(data) else CIN_SYSEX_CONTINUES + len(chunk)
        packets.append((bytes([cin]) + chunk.ljust(3, b"\0")).hex())
    return packets


class UsbMidiReader:
    """Turns cable-0 hex packets into whole MIDI messages.

    SysEx is joined across feed() calls; a new F0 drops an unfinished one, and a
    SysEx that ends without F7 or starts without F0 is dropped. Real-time bytes in
    `realtime` pass straight through; channel messages pass when `channel_messages`.
    Packets for other cables or of the wrong length are ignored.
    """

    def __init__(self, realtime=TRANSPORT_REALTIME, channel_messages=False):
        self.realtime = frozenset(realtime)
        self.channel_messages = channel_messages
        self.partial = bytearray()

    def feed(self, hex_packets):
        for hex_packet in hex_packets:
            packet = bytes.fromhex(hex_packet)
            if len(packet) != 4 or packet[0] >> 4:
                continue
            cin = packet[0] & 0x0F
            if cin == CIN_SINGLE_BYTE and packet[1] in self.realtime:
                yield [packet[1]]
            elif cin == CIN_SYSEX_CONTINUES or cin in CIN_SYSEX_ENDS:
                body = packet[1:4] if cin == CIN_SYSEX_CONTINUES else packet[1:cin - 3]
                starts = body[0] == SYSEX_START
                if starts:
                    self.partial.clear()
                if self.partial or starts:
                    self.partial.extend(body)
                    if cin != CIN_SYSEX_CONTINUES:
                        if self.partial[-1] == SYSEX_END:
                            yield list(self.partial)
                        self.partial.clear()
            elif self.channel_messages and cin in CIN_TWO_BYTE:
                yield [packet[1], packet[2]]
            elif self.channel_messages and cin in CIN_THREE_BYTE:
                yield [packet[1], packet[2], packet[3]]
