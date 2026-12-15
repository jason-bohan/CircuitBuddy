"""Drive the FM-1's hosted USB endpoint with Rhythm directory, NCS and WAV replies."""
import struct
import re
import unittest
import zlib

from test_chord_engine import run


PREFIX = [240, 0, 32, 41, 1, 99, 3]
HOST = ["press ENV", "wait 1300", "release ENV", "usbh plug Circuit_Rhythm",
        "wait 220", "expect direct_connected 1"]


def frame(data):
    wire = bytes([*data, 247])
    script = []
    for pos in range(0, len(wire), 3):
        tail = wire[pos:pos + 3]
        cin = 4 if pos + 3 < len(wire) else 4 + len(tail)
        script.append("usbh pkt " + bytes([cin]).hex() + tail.ljust(3, b"\0").hex())
        if pos % 120 == 117:
            script.append("wait 20")
    return script + ["wait 20"]


def nib(n):
    return [(n >> i) & 15 for i in range(28, -1, -4)]


def file_frames(kind, slot, data, bad_crc=False):
    handle = [kind, 1, slot]
    yield frame(PREFIX + [4])
    yield frame(PREFIX + [1] + nib(0) + handle + [1] + nib(len(data)))
    count = 1
    for pos in range(0, len(data), 8192):
        block = data[pos:pos + 8192]
        encoded = []
        for i in range(0, len(block), 7):
            group = block[i:i + 7]
            encoded.append(sum((b >> 7) << bit for bit, b in enumerate(group)))
            encoded.extend(b & 127 for b in group)
        yield frame(PREFIX + [2] + nib(count) + handle + encoded)
        count += 1
    yield frame(PREFIX + [3] + nib(count) + handle + nib(zlib.crc32(data) ^ int(bad_crc)))


def file_read(kind, slot, data, bad_crc=False):
    return [line for block in file_frames(kind, slot, data, bad_crc) for line in block]


def listing(kind, id_, name):
    return (frame(PREFIX + [4]) + frame(PREFIX + [11, kind, 1, 1, 0]) +
            frame(PREFIX + [12, kind, 1, id_, *name.encode()]))


def settings():
    return frame(PREFIX[:6] + [9, *range(8), *([0] * 10), 1])


def native_project(kick_slot=37):
    data = bytearray(0x29484)
    struct.pack_into("<4sI", data, 0, b"RUSE", len(data))
    data[0x28cec] = kick_slot
    data[0x28d22] = 127
    return data


def kick_wave(first_pair=(-32768, 32767)):
    fmt = struct.pack("<HHIIHH", 1, 1, 48000, 96000, 2, 16)
    pcm = struct.pack("<200h", *first_pair, *([0] * 198))
    chunks = b"fmt " + struct.pack("<I", 16) + fmt + b"JUNK\1\0\0\0X\0data" + struct.pack("<I", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks


def title_checksum(title):
    checksum = 0
    for b in title.encode():
        checksum = (31 * checksum + b) & 0x7fffffff
    return checksum


class DirectRhythm(unittest.TestCase):
    def replay(self, script):
        proc, _, midi = run(["wait 60", *script])
        self.assertEqual(proc.returncode, 0, (proc.stdout + proc.stderr)[-3500:])
        # Read the actual host OUT cable too. Drop the zero padding at each F7.
        messages, current = [], []
        for triple in re.findall(r"ms: ([0-9A-F]{2} [0-9A-F]{2} [0-9A-F]{2}) -> USBH", midi):
            for value in bytes.fromhex(triple):
                if value == 240:
                    current = [value]
                elif current:
                    current.append(value)
                    if value == 247:
                        messages.append(current)
                        current = []
        return messages

    def test_detection_requires_rhythm_and_survives_reconnect(self):
        self.replay(["press ENV", "wait 1300", "release ENV", "expect direct_connected 0",
                     "usbh plug Other_Keyboard", "wait 220", "expect direct_connected 0",
                     "usbh unplug", "wait 50", "usbh plug Circuit_Rhythm", "wait 220",
                     "expect direct_connected 1", "usbh midi AF 77 01", "wait 40",
                     "expect direct_job 1", "usbh unplug", "wait 60",
                     "expect direct_job 0", "expect direct_connected 0"])

    def test_row_reads_mapped_wave_and_rejects_incomplete_replacement(self):
        tap = ["usbh midi AF 77 01", "wait 50", "expect direct_job 1"]
        title = "37_Backbeat Kick.wav"
        checksum = title_checksum(title)
        wave = kick_wave()
        sent = self.replay(HOST + tap + settings() + listing(3, 4, "04_Backbeat.ncs") +
                    ["expect direct_job 3"] + file_read(3, 4, native_project()) +
                    listing(5, 37, title) + ["expect direct_job 5"] + file_read(5, 37, wave) +
                    ["expect cb_page 8", "expect direct_slot 37", "expect direct_peak 127",
                     f"expect direct_title {checksum}", "expect direct_job 0"] +
                    tap + settings() + listing(5, 37, "Wrong.wav") + file_read(5, 37, wave, True) +
                    [f"expect direct_title {checksum}", "expect direct_job 0"])
        self.assertEqual(sent[0], PREFIX[:6] + [73, 247])
        commands = [msg[len(PREFIX):-1] for msg in sent if msg[:7] == PREFIX]
        def session(body):
            return [[64], body, [65]]
        sample = session([1] + nib(0) + [5, 1, 37, 2])
        names = session([11, 5, 1, 2])
        self.assertEqual(commands, session([11, 3, 1, 2]) + session([1] + nib(0) + [3, 1, 4, 2]) +
                         names + sample + names + sample)

    def test_multiple_projects_require_selection_and_row_during_playback(self):
        tap = ["usbh midi FA 00 00", "usbh midi 90 3C 60", "wait 40",
               "expect direct_job 0", "usbh midi AF 77 01", "wait 40"]
        directory = (frame(PREFIX + [4]) + frame(PREFIX + [11, 3, 1, 2, 0]) +
                     frame(PREFIX + [12, 3, 1, 4, 65]) + frame(PREFIX + [12, 3, 1, 9, 66]))
        sent = self.replay(HOST + tap + settings() + directory + ["expect direct_job 0", "wait 300",
                           "usbh midi CF 09 00", "wait 20"] + tap + settings() + directory +
                           frame(PREFIX + [4]) + ["expect direct_job 3", "wait 4200", "expect direct_job 0"])
        self.assertIn(PREFIX + [1] + nib(0) + [3, 1, 9, 2, 247], sent)

    def test_unplug_during_wave_reads_new_project_before_publishing(self):
        tap = ["usbh midi AF 77 01", "wait 50", "expect direct_job 1"]
        published = ["expect direct_slot 37", "expect direct_peak 127",
                     f"expect direct_title {title_checksum('Kick.wav')}"]
        initial = (HOST + tap + settings() + listing(3, 4, "First.ncs") +
                   file_read(3, 4, native_project()) + listing(5, 37, "Kick.wav") +
                   file_read(5, 37, kick_wave()) + published)

        # Streaming has consumed PCM bytes, but the SysEx data frame is still open.
        ack, header, payload, eof = file_frames(5, 38, kick_wave((-32768, -32768)))
        cut = len(payload) // 2
        interrupted = (["usbh midi B0 08 26", "wait 40"] + tap + settings() +
                       listing(5, 38, "Interrupted.wav") + ack + header + payload[:cut] +
                       ["wait 40", "expect direct_job 5", "usbh unplug", "wait 60",
                        "expect direct_connected 0", "expect direct_job 0"] + published)

        # Late data and a valid old EOF cannot finish the abandoned transfer.
        reconnect = (["usbh plug Circuit_Rhythm", "wait 220", "expect direct_connected 1"] +
                     payload[cut:] + eof + ["expect direct_job 0"] + published)
        ack, header, payload, eof = file_frames(5, 52, kick_wave((32767, 32767)))
        replacement = (tap + settings() + listing(3, 9, "Second.ncs") +
                       file_read(3, 9, native_project(52)) + listing(5, 52, "New.wav") +
                       ack + header + payload + ["expect direct_job 5"] + published + eof +
                       ["expect direct_job 0", "expect direct_slot 52", "expect direct_peak 16383",
                        f"expect direct_title {title_checksum('New.wav')}"])
        sent = self.replay(initial + interrupted + reconnect + replacement)
        read_prefix = PREFIX + [1] + nib(0)
        reads = [msg[len(read_prefix):-1] for msg in sent if msg[:len(read_prefix)] == read_prefix]
        self.assertEqual(reads, [[3, 1, 4, 2], [5, 1, 37, 2], [5, 1, 38, 2],
                                 [3, 1, 9, 2], [5, 1, 52, 2]])

    def test_live_sample_changes_follow_the_selected_row(self):
        tap = ["usbh midi AF 77 01", "wait 50"]
        wave = kick_wave()
        # Changing row 2 while row 1 is loading must leave the kick read open.
        first = (HOST + tap + settings() + listing(3, 4, "04_Backbeat.ncs") +
                 file_read(3, 4, native_project()) + listing(5, 37, "Kick.wav") +
                 ["usbh midi B1 08 28", "wait 40", "expect direct_job 5"] +
                 file_read(5, 37, wave) + ["expect direct_slot 37"])
        # A new assignment on the selected row supersedes its in-flight file.
        restart = (tap + settings() + listing(5, 37, "Kick.wav") +
                   ["usbh midi B0 08 26", "wait 40", "expect direct_job 0"] +
                   file_read(5, 37, wave) + ["expect direct_slot 37", "wait 300", "expect direct_job 1"] +
                   settings() + listing(5, 38, "NewKick.wav") +
                   file_read(5, 38, wave) + ["expect direct_slot 38"])
        # A newer row tap wins even when the old row gets reassigned too.
        latest = (tap + settings() + listing(5, 38, "NewKick.wav") +
                  ["usbh midi AF 77 02", "usbh midi B0 08 29", "wait 320", "expect direct_job 1"] +
                  settings() + listing(5, 40, "Snare.wav") +
                  file_read(5, 40, wave) + ["expect direct_slot 40"])
        self.replay(first + restart + latest)
