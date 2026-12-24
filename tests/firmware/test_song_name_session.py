"""Drive the real FM-1 dispatcher through the host panel controls."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from test_chord_engine import run, sysex
from test_fm1_mvp import HOST

OPEN = ["press HOME", "tap SAVE", "release HOME", "expect song_open 1"]


def title_hash(text):
    value = 0
    for byte in text.encode():
        value = (31 * value + byte) & 0x7fffffff
    return f"expect song_draft_hash {value}"


@unittest.skipUnless(HOST.is_file(), "build the FM-1 host first")
class SongNameSession(unittest.TestCase):
    def drive(self, *steps):
        out, _, _ = run(["wait 120", *steps])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_modal_controls_and_cancel(self):
        self.drive(*OPEN, "tap SAVE", "expect song_open 1",
                   "spin SELECT -1", "tap SEL", "spin K2 1", "tap SEL",
                   "spin K1 -1", "spin K2 1", "tap SEL", "expect song_cursor 2",
                   "tap SEQ", "expect song_cursor 1", "expect cb_page 0",
                   "tap SAVE", "expect song_open 0", title_hash("Za"),
                   *OPEN, "expect song_cursor 2", "tap SEQ", "tap HOME",
                   "expect song_open 0", title_hash("Za"), "expect cb_page 0",
                   "tap FX", "expect cb_page 1")

    def test_copy_collisions_and_rename(self):
        self.drive(*OPEN, "tap SEL", "tap SAVE", title_hash("A"),
                   *OPEN, "spin K3 -1", "tap SAVE", "expect song_open 1",
                   "tap SEL", "tap SAVE", "expect song_intent 3",
                   "expect song_copy 1", title_hash("AA"),
                   *OPEN, "spin K3 1", "tap SEQ", "tap SAVE",
                   "expect song_intent 1", "expect song_copy 0", title_hash("A"),
                   *OPEN, "spin K3 2", "tap SAVE", "expect song_open 1",
                   "spin SELECT 1", "tap SEL", "tap SAVE",
                   "expect song_intent 2", "expect song_copy 1", title_hash("AB"))

    def test_full_draft_and_exit_with_save_held(self):
        self.drive(*OPEN, *(["tap SEL"] * 65), "expect song_cursor 64",
                   "press SAVE", "wait 100", "expect song_open 0",
                   "release SAVE", title_hash("A" * 64),
                   *OPEN, "expect song_cursor 64", "tap HOME", title_hash("A" * 64))

    def test_held_home_does_not_reset_the_synth_or_open_other_overlays(self):
        self.drive("spin K2 20", "expect cb_scan 52", *OPEN, "spin K2 -1",
                   "tap FX", "tap EDIT", "expect song_open 1",
                   "press HOME", "wait 800", "release HOME", "expect song_open 0",
                   "expect cb_scan 52", "expect cb_page 0", title_hash(""))

    def test_touch_press_during_naming_does_not_play_or_retrigger_on_exit(self):
        self.drive(*OPEN, "out", "key 7 down", "wait 40",
                   "expect_no_out USB 9E 3C 64", "tap SEL", "tap SAVE",
                   "expect song_open 0", title_hash("A"), "wait 80",
                   "expect_no_out USB 9E 3C 64", "out",
                   "key 7 up", "wait 30", "expect_no_out USB 8E 3C 00",
                   "key 7 down", "wait 40", "expect_out USB 9E 3C 64",
                   "key 7 up", "wait 30", "expect_out USB 8E 3C 00")

    def test_held_note_is_released_on_entry_and_quarantined_through_cancel(self):
        self.drive("key 7 down", "wait 40", "expect_out USB 9E 3C 64", "out",
                   *OPEN, "wait 40", "expect_out USB 8E 3C 00", "out",
                   "key 0 down", "wait 40", "expect_no_out USB 9E 35 64",
                   "tap HOME", "expect song_open 0", "wait 80",
                   "expect_no_out USB 9E 3C 64", "expect_no_out USB 9E 35 64",
                   "key 7 up", "key 0 up", "wait 30", "out",
                   "key 0 down", "wait 40", "expect_out USB 9E 35 64",
                   "key 0 up", "wait 30", "expect_out USB 8E 35 00")

    def test_bridge_project_change_retires_name_but_repeated_status_does_not(self):
        self.drive(sysex(80, 0, 1, 0), *OPEN, "tap SEL", "tap SAVE", title_hash("A"),
                   *OPEN, "tap SEL", sysex(80, 0, 1, 0), "expect song_open 1",
                   "expect song_cursor 2", sysex(80, 0, 1, 1), "expect song_open 0",
                   title_hash(""), *OPEN, "expect song_cursor 0",
                   "tap SEL", "tap SAVE", title_hash("A"),
                   sysex(80, 0, 2, 0), title_hash(""), *OPEN, "expect song_cursor 0")

    def test_pc_usb_session_change_retires_active_name_and_old_draft(self):
        self.drive(*OPEN, "tap SEL", "tap SAVE", title_hash("A"),
                   *OPEN, "tap SEL", "usb unplug", "wait 30",
                   "expect song_open 0", title_hash(""), "usb plug",
                   "wait 30", *OPEN, "expect song_cursor 0", "tap SEL", "tap SAVE", title_hash("A"))

    def test_load_while_save_held_does_not_leak_into_underlying_page(self):
        self.drive(sysex(80, 0, 1, 0), *OPEN, "press SAVE", "expect song_open 1",
                   sysex(80, 0, 2, 0), "expect song_open 0", "wait 100",
                   "release SAVE", "expect cb_page 0", title_hash(""),
                   *OPEN, "expect song_cursor 0")

    def test_reported_recording_on_another_track_blocks_naming(self):
        blocked = [*OPEN[:-1], "expect song_open 0"]
        self.drive(sysex(74, 3, 7), sysex(65, 3, 7), sysex(110, 3, 7, 1),
                   sysex(65, 0, 1), *blocked, title_hash(""),
                   sysex(110, 3, 7, 0), *OPEN, "tap HOME")

    def test_kit_recording_interrupts_edit_without_discarding_confirmed_draft(self):
        self.drive(*OPEN, "tap SEL", "tap SAVE", title_hash("A"), *OPEN,
                   "tap SEL", "expect song_cursor 2", sysex(62, 1),
                   "wait 80", "expect song_open 0", title_hash("A"),
                   *OPEN[:-1], "expect song_open 0", sysex(62, 0),
                   *OPEN, "expect song_cursor 1", "tap HOME")

    def test_kit_playback_and_replace_without_recording_do_not_block_naming(self):
        self.drive(sysex(62, 12), *OPEN, "tap SEL", sysex(62, 8),
                   "expect song_open 1", "tap SAVE", title_hash("A"))

    def test_wts_recording_blocks_entry_until_idle(self):
        roll = [0, 0, 0, 0, 0, 0, 1, *([0] * 32)]
        # command + state + replace mode + bar bytes + cursor + carry + flag
        self.drive(sysex(57, 1, 0, *roll), *OPEN[:-1], "expect song_open 0",
                   sysex(57, 4, 0, *roll), *OPEN, "tap HOME")

    def test_k4_switches_views_without_changing_the_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "views.txt"
            script.write_text("\n".join([
                "wait 120", *OPEN, "spin K2 1", "tap SEL",
                "wait 80", "shot map.png", "spin K4 -1", "wait 80", "shot strip.png",
                "spin K4 1", "wait 80", "shot back.png", "expect song_cursor 1",
                "tap SAVE", title_hash("a"),
            ]) + "\n")
            subprocess.run([str(HOST), str(script), tmp], cwd=tmp, check=True)
            def pixels(name):
                with Image.open(root / name) as frame:
                    return frame.convert("RGB")
            keyboard = pixels("map.png")
            strip = pixels("strip.png")
            self.assertEqual(keyboard.tobytes(), pixels("back.png").tobytes())
            self.assertEqual(keyboard.crop((0, 0, 240, 63)).tobytes(),
                             strip.crop((0, 0, 240, 63)).tobytes())
            # At row 1, col 1 the map has a lit tile above the strip.
            self.assertGreater(sum(keyboard.getpixel((10, 85))), 60)
            self.assertEqual(strip.getpixel((10, 85)), (0, 0, 0))
