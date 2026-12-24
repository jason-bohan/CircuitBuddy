"""Drive the real FM-1 dispatcher through the host panel controls."""
import unittest

from test_chord_engine import run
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
