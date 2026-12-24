"""Compiled Blunt + FM-1: replay actual outbound CCs into the Rhythm level model.

The sample voice model is not a physical gated-playback/tail measurement.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_standin import RhythmStandin
from rhythm_voice import RhythmVoices

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class BuddyPlayIdleLevelHub(unittest.TestCase):
    def test_actual_held_mixer_refuses_shared_channel_without_advancing_level(self):
        with tempfile.TemporaryDirectory() as folder:
            c = Chain(build_serve_host(folder, hub=True), {}, card=BP_CARD, hub=True)
            self.addCleanup(c.close)
            c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
            c.rhythm.channels = (0, 0, 2, 3, 4, 5, 6, 7)
            c.to_bridge("rhythm", [0xcf, 5])
            for pad in (3, 4, 5):
                c.rhythm_tap(pad)
            c.pump(3000)
            self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(30))

            def turn(track, delta):
                start = len(c.to_rhythm)
                c.rhythm_press(14)
                words = c.rhythm.knob(track, delta)
                self.assertEqual(words, [[0xaf, 48+track, 64+delta]])
                for msg in words:
                    c._hub_in(msg)
                c.rhythm_press(14, False)
                c.pump(100)
                return [m for m in c.to_rhythm[start:] if len(m)==3 and
                        m[0]&0xf0==0xb0 and m[1]==29]

            def channels(values):
                c.rhythm.channels = values
                reply, = c.rhythm.receive([0xf0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xf7])
                c._hub_in(reply)
                c.pump(100)

            self.assertEqual(turn(0, -10), [], "one channel cannot name two drum faders")
            self.assertEqual(turn(1, -15), [], "both ambiguous rows must be refused")
            self.assertEqual(turn(2, -4), [[0xb2, 29, 96]], "unrelated unique row still works")
            self.assertEqual(turn(3, -7), [], "selected voice knob is Output, not native drum trim")
            self.assertEqual(c.fm1_value("bp_focus_value"), 93)
            for ch in (15, 127):
                channels((ch, 1, 2, 3, 4, 5, 6, 7))
                self.assertEqual(turn(0, -8), [], "reserved or disabled channel")
            channels(tuple(range(8)))
            self.assertEqual(turn(0, -1), [[0xb0, 29, 99]], "refused detents never change baseline")
            self.assertEqual(turn(1, -1), [[0xb1, 29, 99]])
            self.assertEqual(turn(2, -1), [[0xb2, 29, 95]])
            c.fm1_cmd("usbh room 0", lambda t: t.startswith(("ok", "fail")))
            self.assertEqual(turn(0, -20), [])
            start = len(c.to_rhythm)
            c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))
            c.pump(100)
            self.assertEqual([m for m in c.to_rhythm[start:] if m[:2]==[0xb0, 29]], [])
            self.assertEqual(turn(0, -1), [[0xb0, 29, 98]], "busy detent not replayed")
            self.assertEqual(c.card.writes, [])

    def test_real_module_and_host_restore_only_the_used_track(self):
        with tempfile.TemporaryDirectory() as folder:
            host = build_serve_host(folder, hub=True)
            c = Chain(host, {}, card=BP_CARD, hub=True)
            self.addCleanup(c.close)
            c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
            c.to_bridge("rhythm", [0xcf, 5])
            for pad in (3, 4, 5):
                c.rhythm_tap(pad)
            c.pump(3000)
            self.assertEqual(c.fm1_value("bp_ready"), 2)
            c.fm1_turn("SELECT", 2)
            c.pump(80)
            c.fm1_turn("K4", -40)
            c.pump(80)
            initial = [40, 41, 42, 43, 44, 45, 46, 47]
            voices = RhythmVoices.from_card(c.card)
            for track, level in zip(voices.tracks, initial, strict=True):
                track.level = level
            start = len(c.hub_log)
            c.fm1_key(7, 96)
            c.pump(100)
            c.fm1_key(7, 0)
            c.pump(2000)
            msgs = [m for _, way, m in c.hub_log[start:] if way == "F->R" and len(m) == 3]
            on = next(m for m in msgs if m[0] & 0xf0 == 0x90)
            ch, note = on[0] & 15, on[1]
            lane = c.rhythm.channels.index(ch)
            off = msgs.index([0x80 + ch, note, 0])
            levels = [m[2] for m in msgs[:off] if m[:2] == [0xb0 + ch, 29]]
            self.assertLess(levels[-1], 60, c.hub_log_text(100))
            self.assertEqual([m[2] for m in msgs[off+1:] if m[:2] == [0xb0 + ch, 29]], [60])
            for m in msgs:
                voices.midi(m, c.rhythm.channels)
            initial[lane] = 60
            self.assertEqual([track.level for track in voices.tracks], initial)
            self.assertEqual(c.card.writes, [])
