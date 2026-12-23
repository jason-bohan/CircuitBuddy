"""Drive the FM-1's hosted USB endpoint with Rhythm directory, NCS and WAV replies."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import struct
import re
import unittest
import zlib

from test_chord_engine import run


PREFIX = [240, 0, 32, 41, 1, 99, 3]
# The Rhythm names its loaded project only by the Program Change it sends when the project
# loads (#520): the FM-1 never infers it from the saved-project listing.
LOAD_A = ["usbh midi CF 04 00", "wait 20"]
HOST = ["press ENV", "wait 1300", "release ENV", "usbh plug Circuit_Rhythm",
        "wait 220", "expect direct_connected 1"]   # no project named since the link came up
LOADED = HOST + LOAD_A                              # the Rhythm has named project 4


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

    def test_dock_kit_switches_saved_projects_and_clears_held_pads(self):
        project_dir = (frame(PREFIX + [4]) + frame(PREFIX + [11, 3, 1, 2, 0]) +
                       frame(PREFIX + [12, 3, 1, 4, 65]) + frame(PREFIX + [12, 3, 1, 9, 66]))
        pad = ["usbh midi AF 74 01", "wait 50", "expect cb_page 11"]
        dock = ["expect dock_kit_ready 0", "expect dock_kit_name0 0"]
        a, b = "Backbeat Kick.wav", "Air Kick.wav"
        sent = self.replay(HOST + pad + dock +
                           ["expect direct_job 0", "usbh midi CF 04 00", "wait 20"] + pad +
                           ["expect direct_job 1", "usbh midi AF 72 01", "wait 40", "expect dock_kit_held 1"] +
                           settings() + project_dir + file_read(3, 4, native_project(37)) +
                           listing(5, 37, a) + ["expect direct_job 0", "expect dock_kit_ready 1",
                           f"expect dock_kit_name0 {title_checksum(a)}", "expect dock_kit_held 1",
                           "usbh midi AF 72 00", "wait 30", "expect dock_kit_held 0",
                           "usbh midi AF 74 08", "usbh midi AF 71 01", "wait 40",
                           "expect dock_kit_held 128", "expect dock_kit_hit 7", "expect direct_job 0",
                           "usbh midi CF 49 00", "wait 30", "expect dock_kit_held 0"] + dock +
                           pad + ["expect direct_job 0", "usbh midi CF 09 00", "wait 30"] + pad +
                           settings() + project_dir + file_read(3, 9, native_project(54)) +
                           listing(5, 54, b) + ["expect dock_kit_ready 1",
                           f"expect dock_kit_name0 {title_checksum(b)}",
                           "usbh midi AF 72 01", "wait 20", "usbh unplug", "wait 60",
                           "expect dock_kit_held 0", "expect cb_page 11"] + dock)
        commands = [msg[7:-1] for msg in sent if msg[:7] == PREFIX]
        expected = []
        for slot in (4, 9):
            for body in ([11, 3, 1, 2], [1] + nib(0) + [3, 1, slot, 2], [11, 5, 1, 2]):
                expected += [[64], body, [65]]
        self.assertEqual(commands, expected)  # No WAV, project selection, save, or playback command.

    def test_dock_kit_ignores_abandoned_directory_and_bad_project_crc(self):
        pad = ["usbh midi AF 74 01", "wait 40", "expect cb_page 11"]
        old = (LOADED + ["usbh midi CF 04 00", "wait 40"] + pad + settings() +
               listing(3, 4, "First.ncs") + file_read(3, 4, native_project(37)) +
               frame(PREFIX + [4]) + frame(PREFIX + [11, 5, 1, 1, 0]))
        sent = self.replay(old + ["usbh midi CF 09 00", "wait 30"] +
                           frame(PREFIX + [12, 5, 1, 37, *b"Stale.wav"]) +
                           ["expect dock_kit_ready 0", "expect dock_kit_name0 0", "wait 300"] +
                           pad + settings() + listing(3, 9, "Second.ncs") +
                           file_read(3, 9, native_project(54), True) +
                           ["expect direct_job 0", "expect dock_kit_ready 0", "expect dock_kit_name0 0"])
        self.assertEqual(sum(msg[7:-1] == [11, 5, 1, 2] for msg in sent), 1)

    @unittest.skipUnless(importlib.util.find_spec("unicorn"), "run the shipped Buddy Grid module")
    def test_real_buddy_grid_sample_view_pad_eight_reaches_fm1_lcd(self):
        from PIL import Image
        from test_fm1_mvp import HOST as executable
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
        try:
            from native_grid import NativeGrid
            from song_simulator import new_backbeat
        finally:
            sys.path.pop(0)
        grid = NativeGrid(new_backbeat(), 7)

        def event(group, index, value):
            snapshot = grid.apply(dict(kind="panel", group=group, index=index, value=value))
            return [[m & 255, m >> 8 & 127, m >> 16 & 127] for m in snapshot["midi"] if m & 255 == 0xaf]

        # With Buddy Grid already open: tap Sample, then bottom-right kit pad.
        event(2, 8, 1)
        event(2, 8, 0)
        down, up = event(1, 31, 400), event(1, 31, 0)
        self.assertIn([175, 116, 8], down)
        self.assertIn([175, 113, 1], down)
        self.assertIn([175, 113, 0], up)

        def wire(messages):
            return ["usbh midi " + bytes(m).hex(" ") for m in messages] + ["wait 60"]

        project = native_project()
        project[0x28cf3] = 54
        script = (["wait 60"] + LOADED + ["usbh midi CF 04 00", "wait 40"] + wire(down) +
                  ["expect cb_page 11", "expect dock_kit_hit 7", "expect dock_kit_held 128"] +
                  settings() + listing(3, 4, "First.ncs") + file_read(3, 4, project) +
                  listing(5, 54, "Air Kick.wav") + ["expect dock_kit_ready 1", "shot held.png"] +
                  wire(up) + ["expect dock_kit_held 0", "shot released.png"])
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            commands = folder / "pad.txt"
            commands.write_text("\n".join(script) + "\n")
            proc = subprocess.run([str(executable), str(commands), tmp], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with Image.open(folder / "held.png") as held, Image.open(folder / "released.png") as released:
                # The later lane lights on press and dims on release. Its
                # opposite tile must not flash as the held mask changes.
                self.assertNotEqual(held.getpixel((215, 115)), released.getpixel((215, 115)))
                self.assertEqual(held.crop((8, 50, 61, 96)).tobytes(), released.crop((8, 50, 61, 96)).tobytes())

    def test_same_name_and_size_replacement_reads_fresh_peaks(self):
        # No project, link, or assignment event between taps. Even the file
        # ACK and header match; only streaming bytes and their CRC expose the
        # replacement with the current file protocol.
        tap = ["usbh midi AF 77 01", "wait 50"]
        title = "Same Kick.wav"
        original = kick_wave()
        replacement = kick_wave((-16384, 16384))
        self.assertEqual(len(original), len(replacement))
        self.assertNotEqual(zlib.crc32(original), zlib.crc32(replacement))
        self.assertEqual(list(file_frames(5, 37, original))[:2],
                         list(file_frames(5, 37, replacement))[:2])
        names = listing(5, 37, title)
        sent = self.replay(
            LOADED + ["usbh midi CF 04 00", "wait 30"] + tap + settings() +
            listing(3, 4, "Backbeat.ncs") + file_read(3, 4, native_project()) +
            names + file_read(5, 37, original) +
            ["expect cb_page 8", "expect direct_peak 127", "expect direct_job 0"] +
            tap + settings() + names + file_read(5, 37, replacement) +
            ["expect cb_page 8", "expect direct_peak 4191", "expect direct_job 0",
             f"expect direct_title {title_checksum(title)}"])
        read_wav = [1] + nib(0) + [5, 1, 37, 2]
        self.assertEqual(sum(msg[:7] == PREFIX and msg[7:-1] == read_wav for msg in sent), 2)

    def test_home_or_fx_ignores_a_late_wave_and_new_tap_still_opens_it(self):
        tap = ["usbh midi AF 77 01", "wait 50"]
        a, h, data, footer = file_frames(5, 37, kick_wave())
        start = (LOADED + tap + settings() + listing(3, 4, "Backbeat.ncs") +
                 file_read(3, 4, native_project()) + listing(5, 37, "Old.wav") + a + h + data)
        for key, page in (("HOME", 0), ("FX", 1)):
            with self.subTest(key=key):
                sent = self.replay(start + [f"tap {key}", "wait 40", f"expect cb_page {page}",
                                            "expect direct_job 0", "expect cb_band 0"] +
                    footer + [f"expect cb_page {page}", "expect direct_title 0",
                              "expect direct_job 0", "expect cb_band 0", "wait 280"] + tap + settings() +
                    listing(5, 37, "Fresh.wav") + file_read(5, 37, kick_wave()) +
                    ["expect cb_page 8", f"expect direct_title {title_checksum('Fresh.wav')}"])
                # Close the abandoned read even though its valid footer arrives later.
                self.assertEqual(sum(msg[7:-1] == [65] for msg in sent), 6)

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
        sent = self.replay(LOADED + tap + settings() + listing(3, 4, "04_Backbeat.ncs") +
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

    def test_multiple_projects_require_selection_and_row_waits_for_stop(self):
        # A row is a deliberate request, but opening the SD session while the
        # Rhythm plays can stop its transport (#885). Silence is not Stop.
        tap = ["usbh midi FA 00 00", "usbh midi 90 3C 60", "wait 40",
               "expect direct_job 0", "usbh midi AF 77 01", "wait 40",
               "expect direct_job 0", "expect direct_view 2", "wait 2300",
               "expect direct_job 0"]
        stop = ["usbh midi FC 00 00", "wait 50", "expect direct_job 1"]
        directory = (frame(PREFIX + [4]) + frame(PREFIX + [11, 3, 1, 2, 0]) +
                     frame(PREFIX + [12, 3, 1, 4, 65]) + frame(PREFIX + [12, 3, 1, 9, 66]))
        sent = self.replay(HOST + tap + stop + settings() + directory + ["expect direct_job 0", "wait 300",
                           "usbh midi CF 09 00", "wait 20"] + tap + stop + settings() + directory +
                           frame(PREFIX + [4]) + ["expect direct_job 3", "wait 4200", "expect direct_job 0"])
        # One listing after each Stop; only the explicitly loaded nine is read.
        # No extra file sessions or guessed project four.
        self.assertEqual(sent.count(PREFIX + [64, 247]), 3)
        read_prefix = PREFIX + [1] + nib(0)
        self.assertEqual([m for m in sent if m[:len(read_prefix)] == read_prefix],
                         [read_prefix + [3, 1, 9, 2, 247]])

    def test_warm_unsaved_slot_never_borrows_the_only_saved_project(self):
        """One cable session and one directory entry throughout A → unsaved B → A."""
        tap = ["usbh midi AF 77 01", "wait 50", "expect direct_job 1"]
        directory = settings() + listing(3, 4, "A.ncs")
        read_a = (tap + settings() +
                  listing(5, 37, "A Kick.wav") + file_read(5, 37, kick_wave()) +
                  ["expect direct_view 1", "expect direct_slot 37",
                   f"expect direct_title {title_checksum('A Kick.wav')}"])
        hidden = ["expect direct_view 2", "expect direct_job 0"]
        kit = ["usbh midi AF 74 01", "wait 50", "expect cb_page 11"]
        no_kit = ["expect dock_kit_ready 0", "expect dock_kit_name0 0"]
        kit_a = (kit + directory + file_read(3, 4, native_project(37)) + listing(5, 37, "A Kick.wav") +
                 ["expect dock_kit_ready 1", f"expect dock_kit_name0 {title_checksum('A Kick.wav')}"])
        sent = self.replay(LOADED + kit_a + read_a +
                           ["usbh midi CF 49 00", "wait 30"] + hidden +
                           ["usbh midi CF 09 00", "wait 30"] + tap + directory + hidden +
                           ["wait 300"] + kit + directory + no_kit +
                           ["wait 300"] + LOAD_A + kit_a + read_a)
        # B can list projects for both views but cannot open A or write anything.
        projects = [11, 3, 1, 2]
        names = [11, 5, 1, 2]
        # Sample reuses the project map from Finger Drums but requests the current names again.
        visit_a = [projects, [1] + nib(0) + [3, 1, 4, 2], names, names,
                   [1] + nib(0) + [5, 1, 37, 2]]
        expected = []
        for body in visit_a + [projects, projects] + visit_a:
            expected += [[64], body, [65]]
        self.assertEqual([msg[7:-1] for msg in sent if msg[:7] == PREFIX], expected)

    def test_reconnect_never_guesses_the_project_from_the_saved_listing(self):
        """#520: A, unplug, plug back. Whatever the Rhythm now plays (A again, an unsaved B, or
        nothing told), the FM-1 shows no sample until the Rhythm names its project, even when
        the card lists only A. Then A or B reads as usual."""
        tap = ["usbh midi AF 77 01", "wait 50", "expect direct_job 1"]
        a_title = title_checksum("A Kick.wav")
        first = (LOADED + tap + settings() + listing(3, 4, "A.ncs") + file_read(3, 4, native_project(37)) +
                 listing(5, 37, "A Kick.wav") + file_read(5, 37, kick_wave()) +
                 ["expect direct_slot 37", f"expect direct_title {a_title}"])
        replug = ["usbh unplug", "wait 60", "usbh plug Circuit_Rhythm", "wait 220",
                  "expect direct_connected 1", "expect direct_view 2"]
        hidden = ["expect direct_job 0", "expect direct_view 2"]
        cases = {
            # Nothing heard since the link came back: the single saved A proves nothing.
            "unknown": (tap + settings() + listing(3, 4, "A.ncs") + hidden, 0),
            # The Rhythm loaded B, which isn't saved: A's file is not B.
            "unsaved B": (["usbh midi CF 09 00", "wait 20"] + tap + settings() + listing(3, 4, "A.ncs") +
                          hidden, 0),
            # The player reselects A on the Rhythm: A reads again (the manual resume).
            "A again": (["usbh midi CF 04 00", "wait 20"] + tap + settings() + listing(3, 4, "A.ncs") +
                        file_read(3, 4, native_project(37)) + listing(5, 37, "A Kick.wav") +
                        file_read(5, 37, kick_wave()) +
                        ["expect direct_slot 37", f"expect direct_title {a_title}", "expect direct_view 1"], 2),
        }
        read_prefix = PREFIX + [1] + nib(0)
        for name, (after, reads) in cases.items():
            with self.subTest(case=name):
                sent = self.replay(first + replug + after)
                count = sum(msg[:len(read_prefix)] == read_prefix for msg in sent)
                self.assertEqual(count, 2 + reads, "file reads after the replug")

    def test_unplug_during_wave_reads_new_project_before_publishing(self):
        tap = ["usbh midi AF 77 01", "wait 50", "expect direct_job 1"]
        published = ["expect direct_slot 37", "expect direct_peak 127",
                     f"expect direct_title {title_checksum('Kick.wav')}"]
        initial = (LOADED + tap + settings() + listing(3, 4, "First.ncs") +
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
                     payload[cut:] + eof + ["expect direct_job 0"] + published +
                     ["usbh midi CF 09 00", "wait 20"])   # the Rhythm loads project B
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

    def test_old_waveform_is_hidden_until_the_new_project_is_read(self):
        tap = ["usbh midi AF 77 01", "wait 50", "expect direct_job 1"]
        kick = ["expect cb_page 8", "expect direct_view 1", "expect direct_slot 37",
                f"expect direct_title {title_checksum('Kick.wav')}"]
        script = (LOADED + tap + settings() + listing(3, 4, "First.ncs") + file_read(3, 4, native_project()) +
                  listing(5, 37, "Kick.wav") + file_read(5, 37, kick_wave()) + kick)
        # Unplug, change project while away, reconnect: nothing on this link vouches for the old kick.
        script += ["usbh unplug", "wait 80", "expect direct_connected 0", "expect cb_page 8", "expect direct_view 2",
                   "usbh plug Circuit_Rhythm", "wait 220", "expect direct_connected 1", "expect direct_view 2",
                   "usbh midi CF 09 00", "wait 40", "expect direct_view 2"]
        script += (tap + settings() + listing(3, 9, "Second.ncs") + file_read(3, 9, native_project(52)) +
                   listing(5, 52, "Alternate.wav") + ["expect direct_view 2"] +
                   file_read(5, 52, kick_wave((32767, 32767))) +
                   ["expect direct_view 1", "expect direct_slot 52",
                    f"expect direct_title {title_checksum('Alternate.wav')}"])
        # A project change with the cable still in hides it too, and reading the same wave again shows it.
        script += ["wait 300", "usbh midi CF 09 00", "wait 40", "expect direct_view 2"]
        script += (tap + settings() + listing(3, 9, "Second.ncs") + file_read(3, 9, native_project(52)) +
                   listing(5, 52, "Alternate.wav") + file_read(5, 52, kick_wave((32767, 32767))) +
                   ["expect direct_view 1", "expect direct_slot 52"])
        self.replay(script)

    def test_live_sample_changes_follow_the_selected_row(self):
        tap = ["usbh midi AF 77 01", "wait 50"]
        wave = kick_wave()
        # Changing row 2 while row 1 is loading must leave the kick read open.
        first = (LOADED + tap + settings() + listing(3, 4, "04_Backbeat.ncs") +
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


def long_wave(first_pair, frames=300):
    """A valid mono WAV of another length, for a replacement under the same name."""
    fmt = struct.pack("<HHIIHH", 1, 1, 48000, 96000, 2, 16)
    pcm = struct.pack(f"<{frames}h", *first_pair, *([0] * (frames - 2)))
    chunks = b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks


class DirectPeakCache(unittest.TestCase):
    """Repeat previews paint cached peaks (never PCM) at once, then the full read checks them."""
    replay = DirectRhythm.replay
    TAP = ["usbh midi AF 77 01", "wait 50"]
    HOME = ["tap HOME", "wait 40", "expect cb_page 0"]

    def first_read(self, name="Kick.wav", wave=None):
        return (LOADED + self.TAP + settings() + listing(3, 4, "Backbeat.ncs") +
                file_read(3, 4, native_project()) + listing(5, 37, name) +
                file_read(5, 37, wave or kick_wave()) +
                ["expect cb_page 8", "expect direct_cached 0", "expect direct_peak 127"])

    def shown(self, name, peak, cached):
        return ["expect cb_page 8", "expect direct_slot 37", f"expect direct_peak {peak}",
                f"expect direct_title {title_checksum(name)}", f"expect direct_cached {cached}"]

    def reads(self, sent):
        read_prefix = PREFIX + [1] + nib(0)
        return [msg[len(read_prefix):-1] for msg in sent if msg[:len(read_prefix)] == read_prefix]

    def test_repeat_tap_paints_cached_peaks_then_checks_them(self):
        # Away and back: the tap paints the cached row before any Rhythm reply.
        sent = self.replay(self.first_read() + self.HOME + self.TAP + self.shown("Kick.wav", 127, 1) +
                           ["expect direct_job 1"] + settings() + listing(5, 37, "Kick.wav") +
                           ["expect direct_job 5", "expect direct_cached 1"] + file_read(5, 37, kick_wave()) +
                           self.shown("Kick.wav", 127, 0) + ["expect direct_job 0"])
        # The cache never skips the verifying read: two full WAV reads.
        self.assertEqual(self.reads(sent), [[3, 1, 4, 2], [5, 1, 37, 2], [5, 1, 37, 2]])

    def test_same_name_replacement_updates_the_cached_preview(self):
        # Same name and size, new audio: the check replaces the cached peaks.
        self.replay(self.first_read() + self.HOME + self.TAP + self.shown("Kick.wav", 127, 1) +
                    settings() + listing(5, 37, "Kick.wav") + file_read(5, 37, kick_wave((32767, 32767))) +
                    self.shown("Kick.wav", 16383, 0) +
                    # The replacement is now what a later repeat tap paints.
                    self.HOME + self.TAP + self.shown("Kick.wav", 16383, 1))

    def test_renamed_or_resized_file_is_never_painted_again(self):
        renamed = (self.HOME + self.TAP + self.shown("Kick.wav", 127, 1) + settings() +
                   listing(5, 37, "Snare.wav") + ["expect direct_cached 2"] +
                   file_read(5, 37, kick_wave(), bad_crc=True) +
                   # The failed check leaves the old peaks marked Unchecked, and drops them.
                   ["expect direct_job 0", "expect direct_cached 2"] + self.HOME + ["wait 260"] +
                   self.TAP + ["expect cb_page 0", "expect direct_job 1"] + settings() +
                   listing(5, 37, "Snare.wav") + file_read(5, 37, long_wave((32767, 32767))) +
                   self.shown("Snare.wav", 8319, 0))  # 3 frames per column: 0 and 32767
        # Same name, new size: the entry goes at the size header, before any PCM.
        ack, header, payload, eof = file_frames(5, 37, kick_wave((-32768, -32768)))
        resized = (self.HOME + self.TAP + self.shown("Snare.wav", 8319, 1) + settings() +
                   listing(5, 37, "Snare.wav") + ack + header + ["expect direct_cached 2"] +
                   ["usbh unplug", "wait 60", "usbh plug Circuit_Rhythm", "wait 220",
                    "expect direct_connected 1"])
        self.replay(self.first_read() + renamed + resized)

    def test_unplug_project_pack_and_slot_changes_drop_the_cache(self):
        not_cached = self.HOME + ["wait 260"] + self.TAP + ["expect cb_page 0", "expect direct_job 1"]
        cases = {
            "unplug": ["usbh unplug", "wait 60", "usbh plug Circuit_Rhythm", "wait 220",
                       "expect direct_connected 1"],
            "project": ["usbh midi CF 04 00", "wait 40"],
            "queued project": ["usbh midi CF 49 00", "wait 40"],
            "slot": ["usbh midi B0 08 26", "wait 40"],
        }
        for case, change in cases.items():
            with self.subTest(case=case):
                self.replay(self.first_read() + self.HOME + change + not_cached)
        with self.subTest(case="pack"):
            other_pack = frame(PREFIX[:6] + [9, *range(8), *([0] * 10), 2])
            sent = self.replay(self.first_read() + self.HOME + self.TAP + self.shown("Kick.wav", 127, 1) +
                               other_pack + ["expect direct_job 0", "expect direct_cached 2",
                                             "expect direct_view 2", "expect have_map 0"] + not_cached)
            # A changed pack invalidates the deferred request itself. Do not
            # even list the new pack's project directory on the old request.
            self.assertEqual(sent.count(PREFIX + [64, 247]), 4)
            self.assertEqual(self.reads(sent), [[3, 1, 4, 2], [5, 1, 37, 2]])

    def test_cached_tap_on_another_row_ignores_the_older_rows_late_reply(self):
        project = native_project()
        project[0x28ced] = 40
        tap2 = ["usbh midi AF 77 02", "wait 50"]
        ack, header, payload, eof = file_frames(5, 37, kick_wave((32767, 32767)))
        script = (LOADED + self.TAP + settings() + listing(3, 4, "Backbeat.ncs") + file_read(3, 4, project) +
                  listing(5, 37, "Kick.wav") + file_read(5, 37, kick_wave()) +
                  tap2 + ["wait 260"] + settings() + listing(5, 40, "Snare.wav") +
                  file_read(5, 40, kick_wave((-32768, -32768))) +
                  ["expect direct_slot 40", "expect direct_peak 0", "expect direct_cached 0", "wait 260"] +
                  # Row 1 again (cached), then row 2 (cached) before row 1's check ends.
                  self.TAP + self.shown("Kick.wav", 127, 1) + settings() + listing(5, 37, "Kick.wav") +
                  ack + header + payload + tap2 +
                  ["expect direct_slot 40", "expect direct_peak 0", "expect direct_cached 1"] + eof +
                  # Row 1's late reply is cached for row 1 but does not repaint row 2.
                  ["expect direct_slot 40", "expect direct_peak 0", "wait 300"] + self.HOME +
                  ["wait 260"] + self.TAP + self.shown("Kick.wav", 16383, 1))
        self.replay(script)
