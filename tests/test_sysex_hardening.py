"""Bridge SysEx must never corrupt FM-1 memory or crash it (ROADMAP "FM-1 SysEx input hardening").
Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_chord_engine import run, sysex
from test_fm1_mvp import HOST

CB_ROLL, CB_SLOT = 10, 12


def frame(script):
    """Run a script that ends with the screen dumped; return (process, raw 240x240 RGB565 frame)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.txt"
        path.write_text("\n".join(script + ["fbdump fb.raw"]))
        out = subprocess.run([str(HOST), str(path), tmp], cwd=tmp, capture_output=True, text=True)
        fb = Path(tmp) / "fb.raw"
        return out, fb.read_bytes() if fb.exists() else b""


class SlotFocus(unittest.TestCase):
    """Message 65 focuses a slot. Slots 0 and 1 (the local tracks) store the kind as given."""

    def slot_page_then_focus(self, kind):
        # Bridge opens the rack assignment page for track 4, then focuses local slot 0 with `kind`.
        # Message 81 (a WTS patch) marks the screen dirty, so the rack page is drawn again.
        return ["wait 100", sysex(67, 3, 2), "wait 30", f"expect cb_page {CB_SLOT}",
                sysex(65, 0, kind), "wait 30", sysex(81, 1, 32, 1, 70), "wait 60", f"expect cb_page {CB_SLOT}"]

    def test_empty_local_slot_while_assigning_does_not_crash(self):
        # engine-slots.js sends `65, selected, slot?.type||0`: an empty slot 0 is kind 0. The rack page
        # drew row cb_slot_kind-1 = UINT_MAX and indexed its name table far out of bounds.
        out, _, _ = run(self.slot_page_then_focus(0))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_out_of_range_kind_for_a_local_slot_is_ignored(self):
        # Kinds stop at 8 (Formant); a 7-bit kind of 100 reached the same name table unchecked.
        out, _, _ = run(self.slot_page_then_focus(100))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_valid_local_focus_still_works(self):
        out, _, _ = run(["wait 100", sysex(65, 1, 2), "wait 30", sysex(65, 0, 1), "wait 30",
                         sysex(65, 3, 6), "wait 30", "expect cb_page 15"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


class PolyRollChunks(unittest.TestCase):
    """Message 64 carries a bar's poly segments in chunks; a bar is committed at the last chunk."""

    LIVE = sysex(57, 1, 0, 0, 0, 0, 127, 0, 0, 1, *[0] * 32)   # playing, bar 1, no mono notes: poly view

    @staticmethod
    def chunk(serial, index, total, *segments):
        return sysex(64, serial, index, total, 127, 0, 0, 0, *[b for s in segments for b in s])

    def bar(self, middle):
        return ["wait 100", self.LIVE, "wait 30", f"expect cb_page {CB_ROLL}",
                self.chunk(5, 0, 2, (60, 0, 12, 1)), "wait 20",
                middle, "wait 20",
                self.chunk(5, 1, 2, (72, 48, 12, 1)), "wait 60"]

    def test_rejected_chunk_keeps_none_of_its_segments(self):
        # Chunk 1 arrives with a valid segment (pitch 40) and then an invalid one (pitch 20). The chunk
        # is rejected and resent clean, but the old handler had already kept pitch 40, so the bar
        # committed three segments instead of two and the roll's range stretched down to 40.
        bad = self.chunk(5, 1, 2, (40, 24, 12, 1), (20, 36, 12, 1))
        ignored = self.chunk(9, 1, 2, (40, 24, 12, 1))          # wrong serial: dropped untouched
        out_bad, with_reject = frame(self.bar(bad))
        out_ok, clean = frame(self.bar(ignored))
        self.assertEqual(out_bad.returncode, 0, out_bad.stdout + out_bad.stderr)
        self.assertEqual(out_ok.returncode, 0, out_ok.stdout + out_ok.stderr)
        self.assertEqual(len(clean), 240 * 240 * 2)
        self.assertEqual(with_reject, clean, "a rejected chunk left segments in the committed bar")

    def test_valid_segments_are_drawn(self):
        # Guard for the test above: the bar's segments do reach the screen.
        _, two = frame(self.bar(self.chunk(9, 1, 2)))
        _, one = frame(["wait 100", self.LIVE, "wait 30", self.chunk(5, 0, 1, (60, 0, 12, 1)), "wait 20",
                        "wait 20", "wait 60"])
        self.assertNotEqual(two, one)


if __name__ == "__main__":
    unittest.main()
