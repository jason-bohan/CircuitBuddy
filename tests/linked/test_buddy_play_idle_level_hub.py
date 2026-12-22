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
