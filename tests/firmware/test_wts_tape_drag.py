"""FM-1 WTS Tape Drag (#519, firmware/wts-tape-drag.h) on the compiled host.

On the WTS page, press LFO while an FM-1 key holds a WTS note: the focused lane's notes bend 300 cents
down and glide back when LFO is released, like web/jacquard.js setTapeDrag. That LFO press never opens the
Visualizer. With no WTS key held, and on every other page, LFO keeps its old meaning (hold 0.6 s opens the
Visualizer, tests/firmware/test_fm1_visualizer.py). Run with the Linux host build:
python platform/fm1-base/tools/build.py firmware --host."""
import unittest

from test_chord_engine import run, sysex, tone_energy
from test_fm1_mvp import HOST

WTS = ["wait 100", sysex(65, 1, 2), "wait 30", "expect cb_page 0"]   # primary WTS, track 2
KEY = 9                       # FM-1 key 9 at the default octave: MIDI 62
BASE = 440 * 2 ** ((62 - 69) / 12)
BENT = BASE * 2 ** (-300 / 1200)


def strength(pcm, freq):
    return tone_energy(pcm[:8820], 44100, freq)   # the first 0.2 s of a capture


@unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
class WtsTapeDrag(unittest.TestCase):
    def replay(self, script):
        result, wavs, _ = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("FAIL", result.stdout)
        return {name: pcm for name, (pcm, _) in wavs.items()}

    def assertPitch(self, pcm, freq, other, label):
        self.assertGreater(strength(pcm, freq), 10 * strength(pcm, other), label)

    def test_lfo_bends_a_held_wts_note_down_and_it_glides_back(self):
        wavs = self.replay(WTS + [
            f"key {KEY} down", "wait 100", "wav before.wav", "wait 250", "wavstop",
            "press LFO", "wait 20", "expect wts_drag_held 1", "expect wts_drag_lane 0",
            "wait 30", "expect wts_drag_milli <900",                  # gliding, not a jump
            "wait 250", "expect wts_drag_milli 841",                  # 2^(-300/1200)
            "wav held.wav", "wait 250", "wavstop",
            "wait 500", "expect vz_open 0",                           # held 1.05 s: still no Visualizer
            "release LFO", "wait 20", "expect wts_drag_held 0", "expect wts_drag_milli <1000",
            "wait 300", "expect wts_drag_milli 1000", "expect vz_open 0",
            "wav after.wav", "wait 250", "wavstop", f"key {KEY} up", "expect xruns 0"])
        self.assertPitch(wavs["before"], BASE, BENT, "the note should start at its own pitch")
        self.assertPitch(wavs["held"], BENT, BASE, "holding LFO should bend the note 300 cents down")
        self.assertPitch(wavs["after"], BASE, BENT, "releasing LFO should bring the note back")

    def test_without_a_held_key_lfo_still_opens_the_visualizer(self):
        self.replay(WTS + [
            "tap LFO", "wait 30", "expect vz_open 0", "expect wts_drag_held 0",
            "press LFO", "wait 700", "expect vz_open 1", "expect wts_drag_held 0", "release LFO", "wait 30",
            "expect wts_drag_milli 1000",
            # A key pressed while the Visualizer shows doesn't turn the LFO tap that closes it into a drag.
            f"key {KEY} down", "wait 50", "tap LFO", "wait 30", "expect vz_open 0", "expect wts_drag_held 0",
            f"key {KEY} up", "wait 50",
            # Pressing a key after LFO is already down doesn't start a drag either: the press decides.
            "press LFO", "wait 100", f"key {KEY} down", "wait 100", "expect wts_drag_held 0",
            f"key {KEY} up", "wait 600", "expect vz_open 1", "release LFO"])

    def test_the_drag_lasts_until_lfo_is_released_even_after_the_key(self):
        wavs = self.replay(WTS + [
            f"key {KEY} down", "wait 100", "press LFO", "wait 50", f"key {KEY} up", "wait 300",
            "expect wts_drag_held 1", "expect wts_drag_milli 841",
            f"key {KEY} down", "wait 30", "wav replay.wav", "wait 250", "wavstop",   # a new note starts bent
            f"key {KEY} up", "wait 600", "expect vz_open 0",
            "release LFO", "wait 300", "expect wts_drag_milli 1000", "expect vz_open 0"])
        self.assertPitch(wavs["replay"], BENT, BASE, "a note played during the drag should sound bent")

    def test_leaving_the_wts_page_lets_the_notes_glide_back(self):
        # The Rhythm focuses an Organ track while LFO is still held: the drag lets go, and the spent press
        # doesn't turn into a Visualizer hold on the new page.
        self.replay(WTS + [
            f"key {KEY} down", "wait 100", "press LFO", "wait 300", "expect wts_drag_milli 841",
            sysex(74, 3, 7), sysex(65, 3, 7), "wait 30", "expect cb_page 16", "expect wts_drag_held 0",
            "wait 300", "expect wts_drag_milli 1000", "wait 500", "expect vz_open 0",
            "release LFO", f"key {KEY} up"])

    def test_an_assigned_wts_track_drags_its_own_lane(self):
        wavs = self.replay(["wait 100", sysex(74, 3, 2), sysex(65, 3, 2), "wait 30", "expect cb_page 0",
                            f"key {KEY} down", "wait 100", "press LFO", "wait 300",
                            "expect wts_drag_held 1", "expect wts_drag_lane >0", "expect wts_drag_milli 841",
                            "wav lane.wav", "wait 250", "wavstop",
                            "release LFO", "wait 300", "expect wts_drag_milli 1000", f"key {KEY} up"])
        self.assertPitch(wavs["lane"], BENT, BASE, "the assigned WTS lane should bend")

    def test_other_pages_keep_the_visualizer_hold(self):
        organ = ["wait 100", sysex(74, 3, 7), sysex(65, 3, 7), "wait 30", "expect cb_page 16"]
        self.replay(organ + [f"key {KEY} down", "wait 100", "press LFO", "wait 700",
                             "expect wts_drag_held 0", "expect vz_open 1", "release LFO", f"key {KEY} up"])


if __name__ == "__main__":
    unittest.main()
