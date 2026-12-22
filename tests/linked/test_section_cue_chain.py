"""Cueing a section through the whole route (#575, contract row BDY-05): while
the Rhythm plays, hold Patterns in the shipped Buddy Grid module and tap pad 2
(Fill). The module's cue (AF 120) reaches the real bridge's launcher, which the
bridge built at Start over the assigned synth tracks, and the compiled FM-1
shows the amber CUE band until the bar line. Tapping the cued pad again cancels
before the bar line; Stop drops a waiting cue; a plain Patterns tap cues nothing.

A lane cued into Fill for the first time starts it from a copy of its Verse.
FM-1 keys recorded while Fill plays change only the Fill, which is saved with
the project beside Verse and plays again after a restart.

SectionCueHubChain runs the cue, cancel and Stop checks on the test hub with no bridge
(#744): Track 3 Bass is picked on the FM-1, its Verse note is drawn on Buddy Grid's Note grid,
and the FM-1 keeps both sections (firmware/hub-parts.h) and shows the CUE and LIVE bands."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import HUB, Chain, build_serve_host, lane_storage, node_ok, hub_covered  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
PATTERNS = 13                               # Rhythm button
VERSE, FILL = 0, 1                          # pads 1 and 2
BAR = 96                                    # the chain's clock positions per bar
CUE = "Live: Verse / Next: Fill"
VERSE_NOTE, FILL_NOTE = 40, 45              # Track 3 Bass pitches
KEY, KEY_PITCH = 5, 58                      # FM-1 key 5 at the default octave
SLOTS = "CircuitBuddy.Slots.7.5"


def track3(chain):
    """Track 3's saved Verse and Fill pitches in the bridge's storage, by step."""
    slot = json.loads(chain.bridge_storage()[SLOTS])[2]
    pitches = lambda p: {int(k): n["pitch"] for k, n in p["notes"].items()} if p else None
    return pitches(slot["phrase"]), pitches(slot.get("fill"))


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class SectionCueChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        self.start()

    def start(self, storage=None):
        if storage is None:
            storage = lane_storage({0: {"pitch": VERSE_NOTE, "velocity": 100, "gate": 4}})
        self.c = Chain(self.host, storage, card=CARD)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.c.rhythm_tap(8)        # Sample
        self.c.rhythm_tap(2)        # Track 3
        self.c.rhythm_start()
        self.c.pump(200)
        self.cues = []                       # the module's AF 120 values, as the bridge got them
        send = self.c.to_bridge

        def watch(port, data):
            if port == "rhythm" and list(data[:2]) == [0xAF, 120]:
                self.cues.append(data[2])
            send(port, data)
        self.c.to_bridge = watch

    def bands(self, since=0):
        """The bridge's FM-1 bands (cmd 108, kind 0 CUE / 1 LIVE) as (kind, text)."""
        return [(m[5], bytes(m[6:-1]).decode()) for m in self.c.to_fm1[since:]
                if m[:5] == CB + [108] and m[5] in (0, 1)]

    def tap_pad_with_patterns_held(self, pad, release=True):
        c = self.c
        c.rhythm_press(PATTERNS)
        c.pump(40)
        c.rhythm_pad(pad)
        c.pump(40)
        c.rhythm_pad(pad, 0)
        if release:
            c.rhythm_press(PATTERNS, False)
        c.pump(40)

    def to_next_bar(self):
        c = self.c
        start = c.pos
        while c.pos >= start:
            c.pump(20)
        c.pump(100)

    @hub_covered("SectionCueHubChain")
    def test_a_fill_cue_waits_for_the_bar_line(self):
        c = self.c
        self.assertLess(c.pos, BAR // 2, "cue early in the bar")
        since = len(c.to_fm1)
        self.tap_pad_with_patterns_held(FILL, release=False)
        self.assertEqual(self.cues, [2])
        self.assertEqual(self.bands(since), [(0, CUE)])
        self.assertEqual(c.fm1_value("cb_band"), 1, "the amber CUE band is up")
        # While Patterns is held, Verse is solid white and Fill shows the pending cue in green.
        r, g, b = c.rhythm.led(VERSE)
        self.assertTrue(r > 150 and g > 150 and b > 150, (r, g, b))
        r, g, b = c.rhythm.led(FILL)
        self.assertTrue(g > r and g > b, (r, g, b))
        c.rhythm_press(PATTERNS, False)
        c.pump(100)
        self.assertEqual(self.bands(since), [(0, CUE)], "nothing lands before the bar line")

        # The bar line: Track 3 starts Fill from a copy of its Verse, saved beside it.
        self.to_next_bar()
        self.assertEqual(self.bands(since)[1:], [(1, "Live: Fill")])
        self.assertEqual(c.fm1_value("cb_band"), 2, "the mint LIVE band shows the launch")
        self.assertEqual(track3(c), ({0: VERSE_NOTE}, {0: VERSE_NOTE}))
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertTrue(c.rhythm.status()["running"], "the transport keeps running")

    def record_fm1_key(self):
        """Rec on the Rhythm, FM-1 key 5, Rec again: an overdub on the selected Track 3."""
        c = self.c
        c.rhythm_press(16); c.rhythm_press(16, False)
        c.pump(300)
        c.fm1_key(KEY, 100); c.pump(120); c.fm1_key(KEY, 0)
        c.pump(400)
        c.rhythm_press(16); c.rhythm_press(16, False)
        c.pump(400)
        self.assertEqual(c.reports[-1], "Track 3 (Bass) · IDLE · overdub")

    @hub_covered("tests/firmware/test_hub_parts.py section cue test")
    def test_recording_while_fill_plays_changes_only_the_fill(self):
        c = self.c
        self.tap_pad_with_patterns_held(FILL)
        self.to_next_bar()
        self.assertEqual(self.bands()[-1], (1, "Live: Fill"))
        self.record_fm1_key()
        verse, fill = track3(c)
        self.assertEqual(verse, {0: VERSE_NOTE}, "Verse is untouched")
        self.assertIn(KEY_PITCH, fill.values())
        self.assertEqual(fill[0], VERSE_NOTE, "the Fill kept the copied Verse note")

        # Back to Verse at the next bar line: it plays without the Fill's note.
        since = len(c.to_fm1)
        self.tap_pad_with_patterns_held(VERSE)
        self.to_next_bar()
        self.assertEqual(self.bands(since)[-1], (1, "Live: Verse"))
        self.assertEqual(track3(c), (verse, fill))
        self.to_next_bar()
        played = {m[1] for m in c.to_fm1[since:] if len(m) == 3 and m[0] & 0xF0 == 0x90 and m[2]}
        self.assertIn(VERSE_NOTE, played)
        self.assertNotIn(KEY_PITCH, played)

    @hub_covered("the walk-through's parts-saved-load step")
    def test_a_saved_fill_plays_after_a_restart(self):
        c = self.c
        c.close()
        verse = {"0": {"pitch": VERSE_NOTE, "velocity": 100, "gate": 4}}
        storage = lane_storage(verse)
        slots = json.loads(storage[SLOTS])
        slots[2]["fill"] = {**slots[2]["phrase"], "notes": {"4": {"pitch": FILL_NOTE, "velocity": 100, "gate": 4}}}
        storage[SLOTS] = json.dumps(slots)
        self.start(storage)
        c = self.c
        self.tap_pad_with_patterns_held(FILL)
        since = len(c.to_fm1)
        self.to_next_bar()
        self.assertEqual(self.bands(since)[0], (1, "Live: Fill"))
        self.to_next_bar()
        played = {m[1] for m in c.to_fm1[since:] if len(m) == 3 and m[0] & 0xF0 == 0x90 and m[2]}
        self.assertIn(FILL_NOTE, played, "the saved Fill plays")
        self.assertNotIn(VERSE_NOTE, played)
        self.assertEqual(track3(c), ({0: VERSE_NOTE}, {4: FILL_NOTE}), "nothing was re-seeded")

    @hub_covered("SectionCueHubChain")
    def test_tapping_the_cued_pad_again_cancels_before_the_bar_line(self):
        c = self.c
        since = len(c.to_fm1)
        self.tap_pad_with_patterns_held(FILL)
        self.tap_pad_with_patterns_held(FILL)
        self.assertEqual(self.cues, [2, 0])
        self.assertEqual(self.bands(since), [(0, CUE), (1, "Cancelled - Live: Verse")])
        self.to_next_bar()
        self.assertEqual(len(self.bands(since)), 2, "nothing lands at the bar line")

    @hub_covered("SectionCueHubChain")
    def test_stop_drops_a_waiting_cue_and_a_plain_patterns_tap_cues_nothing(self):
        c = self.c
        c.rhythm_tap(PATTERNS)
        c.pump(100)
        self.assertEqual(self.cues, [], "a plain tap toggles View Lock, not a cue")
        since = len(c.to_fm1)
        self.tap_pad_with_patterns_held(FILL)
        c.rhythm_stop()
        c.pump(200)
        self.assertEqual(self.cues, [2])
        self.assertEqual(self.bands(since)[0], (0, CUE))
        self.assertEqual(self.bands(since)[-1], (1, "Cancelled - Live: Verse"))
        # Start again: the pads show Verse live, and a new cue works.
        c.rhythm_start()
        c.pump(200)
        self.tap_pad_with_patterns_held(FILL)
        self.assertEqual(self.cues, [2, 2])


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class SectionCueHubChain(SectionCueChain):
    """The same cue on the test hub: no bridge, so the checks read the FM-1."""
    CUE_BAND, LIVE_BAND = 1, 2          # cb_band: the amber CUE band, the mint LIVE band

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def start(self, storage=None):
        c = self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.rhythm_tap(8)             # Sample, Track 3, then Bass on the FM-1's picker
        c.rhythm_tap(2)
        c.pump(200)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(200)
        c.rhythm_tap(9)             # Note: Track 3's Note grid; pad 25 draws C4 on step 1
        c.pump(300)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1, c.hub_log_text())
        c.rhythm_start()
        c.pump(200)
        self.cues = []
        hub_in = c._hub_in

        def watch(msg):
            if list(msg[:2]) == [0xAF, 120]:
                self.cues.append(msg[2])
            hub_in(msg)
        c._hub_in = watch

    def band(self):
        return self.c.fm1_value("cb_band")

    def test_a_fill_cue_waits_for_the_bar_line(self):
        c = self.c
        self.assertLess(c.pos, BAR // 2, "cue early in the bar")
        self.tap_pad_with_patterns_held(FILL)
        self.assertEqual(self.cues, [2])
        self.assertEqual(self.band(), self.CUE_BAND, "the amber CUE band is up")
        self.assertEqual(c.fm1_value("hub_part_cue"), 2)
        self.assertEqual(c.fm1_value("hub_part_section"), 1, "nothing lands before the bar line")
        self.to_next_bar()
        self.assertEqual(c.fm1_value("hub_part_section"), 2, "Fill plays from the bar line")
        self.assertEqual(self.band(), self.LIVE_BAND, "the mint LIVE band shows the launch")
        self.assertEqual(c.fm1_value("hub_part_pitch"), 60, "the Fill starts as a copy of the Verse")
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_tapping_the_cued_pad_again_cancels_before_the_bar_line(self):
        c = self.c
        self.tap_pad_with_patterns_held(FILL)
        self.tap_pad_with_patterns_held(FILL)
        self.assertEqual(self.cues, [2, 0])
        self.assertEqual(c.fm1_value("hub_part_cue"), 0)
        self.assertEqual(self.band(), self.LIVE_BAND, "Cancelled - Live: Verse")
        self.to_next_bar()
        self.assertEqual(c.fm1_value("hub_part_section"), 1, "nothing lands at the bar line")

    def test_stop_drops_a_waiting_cue_and_a_plain_patterns_tap_cues_nothing(self):
        c = self.c
        c.rhythm_tap(PATTERNS)
        c.pump(100)
        self.assertEqual(self.cues, [], "a plain tap toggles View Lock, not a cue")
        self.tap_pad_with_patterns_held(FILL)
        self.assertEqual(self.band(), self.CUE_BAND)
        c.rhythm_stop()
        c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_cue"), 0, "Stop drops the cue")
        self.assertEqual(self.band(), self.LIVE_BAND, "Cancelled - Live: Verse")
        c.rhythm_start()
        c.pump(200)
        self.tap_pad_with_patterns_held(FILL)
        self.assertEqual(self.cues, [2, 2])
        self.assertEqual(c.fm1_value("hub_part_cue"), 2, "a new cue works")

    @unittest.skip("on the hub: tests/firmware/test_hub_parts.py edits only the Fill (the section cue test)")
    def test_recording_while_fill_plays_changes_only_the_fill(self):
        pass

    @unittest.skip("on the hub: the walk-through's parts-saved-load step reads saved parts back")
    def test_a_saved_fill_plays_after_a_restart(self):
        pass


if __name__ == "__main__":
    unittest.main()
