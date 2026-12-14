"""FM-1 Visualizer (firmware/visualizer-panel.h, Next playable slice 2) on the native simulator.
Hold LFO to open it, tap LFO or HOME to close it; beat and bar follow the incoming MIDI clock.
Run with the Linux host build: python platform/fm1-base/tools/build.py firmware --host."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_chord_engine import run, sysex
from test_fm1_mvp import HOST

CB_FM, CB_DRUM = 15, 8
OPEN = ["press LFO", "wait 700", "release LFO", "wait 30"]   # hold LFO for 0.6 s
FM_PAGE = ["wait 100", "tap HOME", "tap SEL", "spin SELECT 6", "tap SEL", "wait 30", f"expect cb_page {CB_FM}"]
START, STOP, CONTINUE = "midi USB FA 00 00", "midi USB FC 00 00", "midi USB FB 00 00"


def values(stdout, name):
    """Every value the simulator printed for "expect NAME ..." lines that passed, in order."""
    return [int(v) for v in re.findall(rf"^  ok {name} == (-?\d+)", stdout, re.M)]


def sample(name):
    return f"expect {name} >-1"   # always passes; its "ok" line carries the value


def host_blits(stdout):
    return int(re.search(r"host: \d+ ms simulated, (\d+) blits", stdout).group(1))


class Visualizer(unittest.TestCase):
    def check(self, script):
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotIn("FAIL", out.stdout)
        return out.stdout

    def test_open_close_and_exact_return_to_an_engine(self):
        script = FM_PAGE + [
            "spin K1 2", "spin K2 20", "wait 20", "expect fm_ratio 3", "expect fm_depth 84",
            "tap LFO", "wait 30", "expect vz_open 0",                      # a short LFO tap is not the gesture
            *OPEN, "expect vz_open 1", f"expect cb_page {CB_FM}",
            "spin K1 3", "spin K2 -30", "spin SELECT 2", "tap SEL", "tap ARP", "wait 30",
            "expect fm_ratio 3", "expect fm_depth 84", "expect fm_feedback 0", "expect cb_arp_open 0",
            "key 0 down", "wait 100", "expect fm_voices 1", "key 0 up",   # the keys still play the engine
            "tap GLO", "wait 30", "expect mixer_open 1", "tap GLO", "wait 30", "expect mixer_open 0",
            "expect vz_open 1",                                            # the Mixer returns to the Visualizer
            "tap LFO", "wait 30", "expect vz_open 0", f"expect cb_page {CB_FM}",
            "expect fm_ratio 3", "expect fm_depth 84",
            *OPEN, "expect vz_open 1", "tap HOME", "wait 30", "expect vz_open 0",
            f"expect cb_page {CB_FM}",                                     # HOME closes, not the synth page
            "spin K2 1", "wait 20", "expect fm_depth 85"]                  # and the page's knobs work again
        self.check(script)

    def test_exact_return_to_kick_trim(self):
        # The kick's editor (as test_fm1_mvp opens it), out marker moved; the Visualizer leaves it exactly there.
        peaks = []
        for x in range(100):
            a = 40 if x < 30 else 8
            peaks.extend([63 - a, 64 + a])
        kit = [59, 2]
        for name in ["00_KICK", "01_SNARE"]:
            kit.extend([len(name), *name.encode()])
        edit = [52, 0, 0, 0, 127, 7, *b"00_KICK", *peaks, 2]
        script = ["wait 120", sysex(5, 1, 1), sysex(*kit), sysex(*edit), "wait 60",
                  f"expect cb_page {CB_DRUM}", sample("cb_trim_out"), "spin K2 -18", "wait 30", sample("cb_trim_in"), sample("cb_trim_out"),
                  *OPEN, "expect vz_open 1", "spin K1 5", "spin K2 -9", "tap SAVE", "wait 30",
                  "tap LFO", "wait 30", "expect vz_open 0", f"expect cb_page {CB_DRUM}",
                  sample("cb_trim_in"), sample("cb_trim_out")]
        out = self.check(script)
        trim_in, trim_out = values(out, "cb_trim_in"), values(out, "cb_trim_out")
        self.assertEqual(len(trim_out), 3, out)
        self.assertLess(trim_out[1], trim_out[0], "K2 moved the out marker before the Visualizer opened")
        self.assertEqual(trim_in[0], trim_in[1])
        self.assertEqual(trim_out[1], trim_out[2])

    def test_beat_and_bar_follow_the_clock(self):
        # 24 clocks a beat, 6 a sixteenth; the first clock after Start is bar 1, beat 1, step 1.
        script = FM_PAGE + [*OPEN, "expect vz_status 0", "expect vz_beat 1", "expect vz_bar 1",
                            "clock 30", "expect vz_step 1",                 # no Start: the clock alone moves nothing
                            START, "expect vz_status 1", "clock 1", "expect vz_step 1",
                            "clock 6", "expect vz_step 2",
                            "clock 18", "expect vz_beat 2", "expect vz_step 5",
                            "clock 72", "expect vz_bar 2", "expect vz_beat 1", "expect vz_step 1",
                            STOP, "wait 5", "expect vz_status 0", "clock 48", "expect vz_bar 2", "expect vz_beat 1",
                            CONTINUE, "clock 24", "expect vz_status 1", "expect vz_beat 2", "expect vz_bar 2",
                            "wait 2100", "expect vz_status 2",              # started, then the clock went quiet
                            START, "clock 1", "expect vz_bar 1", "expect vz_beat 1"]
        self.check(script)

    def test_a_running_clock_repaints_only_what_moves(self):
        # Bar 2 of a running clock: 96 pulses, 16 sixteenths, 4 beats and the next bar line. Run A stops
        # before it and run B plays it, so the host's own blit count (every blit, from any page) gives
        # what that bar cost, to compare with the Visualizer's own count.
        first_bar = FM_PAGE + [*OPEN, START, "wait 30", "clock 97", "wait 10"]
        out_a = self.check(first_bar)
        out_b = self.check(first_bar + [sample("panel_full_clears"), sample("vz_blits"), sample("vz_pixels"),
                                        "clock 96", "wait 10", "expect vz_bar 3", "expect vz_beat 1",
                                        sample("panel_full_clears"), sample("vz_blits"), sample("vz_pixels")])
        clears, blits, pixels = (values(out_b, n) for n in ("panel_full_clears", "vz_blits", "vz_pixels"))
        self.assertEqual(clears[0], clears[1], "a running clock never clears the whole screen")
        per_bar, area = blits[1] - blits[0], pixels[1] - pixels[0]
        self.assertGreater(per_bar, 0)
        self.assertLessEqual(per_bar, 4 * 16, f"{per_bar} blits per bar")     # at most 16 per beat
        self.assertLessEqual(area / 4, 240 * 240 // 4, f"{area} px per bar")  # under a quarter screen per beat
        # Nothing else draws while the Visualizer is up: the host's blits grow by exactly ours.
        self.assertEqual(host_blits(out_b) - host_blits(out_a), per_bar)
        print(f"\nVisualizer, one bar of clock: {per_bar} blits, {area} px "
              f"({area / 4 / 576:.1f}% of a full screen per beat), 0 full clears")

    def test_partial_redraw_matches_a_full_redraw(self):
        from PIL import Image
        script = FM_PAGE + [*OPEN, START, "clock 140", "shot partial.png",
                            "tap LFO", "wait 30", *OPEN, "shot full.png"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.txt"
            path.write_text("\n".join(script))
            out = subprocess.run([str(HOST), str(path), tmp], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            a = Image.open(Path(tmp) / "partial.png").convert("RGB")
            b = Image.open(Path(tmp) / "full.png").convert("RGB")
            self.assertEqual(a.size, (240, 240))
            self.assertEqual(a.tobytes(), b.tobytes())


if __name__ == "__main__":
    unittest.main()
