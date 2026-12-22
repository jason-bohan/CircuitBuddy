"""The Finger Drums kit layout through the whole route (#571): Buddy Grid's
layout editor (Pattern Settings, button 12) in the shipped module sends its
layout on AF 56..66. The real bridge shows each change on the compiled FM-1
host (SysEx 63, Finger Drums page, edit flag set), saves it only when editing
ends (CircuitBuddy.drumLayout), and never edits the focused kit sound. A saved
layout goes back to the module after a restart, and the kit pads then follow it.
The card is a fixture on a synthetic card (tools/rhythm_card.py) that
the bridge reads over the Rhythm's file SysEx."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok, hub_covered  # noqa: E402
from test_kit_chain import CARD  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
CB_KIT = 11                                   # the FM-1's Finger Drums page
PATTERN_SETTINGS = 12                         # Rhythm button: enter or leave the layout editor
DEFAULT = [20, 21, 22, 23, 28, 29, 30, 31]    # 4 x 2, Tracks 1-8
# 3-3-2 (number 2) anchored at the default block's first pad, 20: grid.c place_kit
# keeps three rows on the panel, so it starts a row higher.
THREE_THREE_TWO = [12, 13, 14, 20, 21, 22, 28, 29]
# 3-3-2 again, with a pad press moving its anchor to the top-left pad.
TOP_LEFT = [0, 1, 2, 8, 9, 10, 16, 17]
FOLLOW = {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5})}


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class KitLayoutChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def start(self, storage):
        self.c = Chain(self.host, storage, card=CARD)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.c.rhythm_tap(8)        # Sample
        self.c.rhythm_tap(0)        # number 1: the drum kit
        self.c.pump(300)
        return self.c

    def layouts(self, since=0):
        """The bridge's SysEx 63 frames to the FM-1, as (shape, edit, pads)."""
        return [(m[5], m[6], m[7:15]) for m in self.c.to_fm1[since:] if m[:5] == CB + [63]]

    def tap(self, button):
        since = len(self.c.to_fm1)
        self.c.rhythm_tap(button)
        self.c.pump(200)
        return since

    def saved(self):
        stored = self.c.bridge_storage().get("CircuitBuddy.drumLayout")
        return json.loads(stored) if stored else None

    def held_track(self, pad):
        """Hold and release a pad; the kit track the bridge names as the hit, or None."""
        c = self.c
        since = len(c.to_fm1)
        c.rhythm_pad(pad)
        c.pump(100)
        # cmd 61: hit track, then the held mask (Tracks 1-7, Track 8).
        held = [m[5] for m in c.to_fm1[since:] if m[:5] == CB + [61] and (m[6] or m[7])]
        c.rhythm_pad(pad, 0)
        c.pump(200)
        return held[-1] if held else None

    def assert_kit_sound_untouched(self, since):
        # No Kit DRIVE / CUTOFF readout (cmd 108, page 2) and no Mixer trim (107, 3).
        stray = [m for m in self.c.to_fm1[since:] if m[:4] == CB and (m[4], m[5]) in ((108, 2), (107, 3))]
        self.assertEqual(stray, [], "the layout edited a kit sound or trimmed the Mixer")

    @hub_covered('test_hub_controls_chain.HubKitChain (saving: roadmap item 9)')
    def test_a_shape_edit_shows_on_the_fm1_and_saves_when_editing_ends(self):
        c = self.start(FOLLOW)
        first = len(c.to_fm1)

        # Pattern Settings opens the editor: the FM-1 shows the current layout with
        # the edit flag set (1 + sound 0) on its Finger Drums page. Nothing is saved.
        since = self.tap(PATTERN_SETTINGS)
        self.assertEqual(self.layouts(since), [(0, 1, DEFAULT)])
        self.assertEqual(c.fm1_value("cb_page"), CB_KIT)
        self.assertIsNone(self.saved())

        # Number 2 picks 3-3-2; a pad press moves it. Each change reaches the FM-1.
        since = self.tap(1)
        self.assertEqual(self.layouts(since), [(1, 1, THREE_THREE_TWO)])
        since = len(c.to_fm1)
        c.rhythm_pad(0)
        c.pump(100)
        c.rhythm_pad(0, 0)
        c.pump(200)
        self.assertEqual(self.layouts(since), [(1, 1, TOP_LEFT)])
        self.assertIsNone(self.saved(), "an edit pass does not save")

        # Pattern Settings again ends editing: edit flag clear, layout saved.
        since = self.tap(PATTERN_SETTINGS)
        self.assertEqual(self.layouts(since), [(1, 0, TOP_LEFT)])
        self.assertEqual(self.saved(), {"pads": TOP_LEFT, "shape": 1})
        self.assertEqual(c.fm1_value("cb_page"), CB_KIT)
        self.assert_kit_sound_untouched(first)

        # Finger Drums follows the new positions: the top-left pad is Track 1 now,
        # and the old Track 1 pad is no longer a kit pad.
        self.assertEqual(self.held_track(TOP_LEFT[0]), 0)
        self.assertEqual(self.held_track(TOP_LEFT[7]), 7)
        self.assertIsNone(self.held_track(DEFAULT[3]))
        self.assertEqual(c.rhythm.pattern_writes, [])

    @hub_covered('test_hub_controls_chain.HubKitChain')
    def test_custom_placement_moves_one_sound(self):
        c = self.start(FOLLOW)
        first = len(c.to_fm1)
        self.tap(PATTERN_SETTINGS)
        # Number 5 is Custom (shape 4); number 3 picks sound 3 (edit = 1 + 2).
        since = self.tap(4)
        self.assertEqual(self.layouts(since)[-1], (4, 1, DEFAULT))
        since = self.tap(2)
        self.assertEqual(self.layouts(since)[-1], (4, 3, DEFAULT))
        # Pressing pad 5 puts sound 3 there.
        since = len(c.to_fm1)
        c.rhythm_pad(5)
        c.pump(100)
        c.rhythm_pad(5, 0)
        c.pump(200)
        custom = DEFAULT[:2] + [5] + DEFAULT[3:]
        self.assertEqual(self.layouts(since), [(4, 3, custom)])
        self.assertEqual(c.fm1_value("cb_page"), CB_KIT)

        since = self.tap(PATTERN_SETTINGS)
        self.assertEqual(self.layouts(since), [(4, 0, custom)])
        self.assertEqual(self.saved(), {"pads": custom, "shape": 4})
        self.assert_kit_sound_untouched(first)
        self.assertEqual(self.held_track(5), 2)
        self.assertIsNone(self.held_track(DEFAULT[2]))

    @hub_covered("test_hub_controls_chain.HubKitChain, a saved layout after a restart")
    def test_a_saved_layout_returns_to_the_module_after_a_restart(self):
        # The bridge remembers a layout from an earlier session; the module boots
        # with the default. Focusing the idle kit makes the bridge stage the saved
        # layout and restart the module once (jacquard-record.js kitControl).
        storage = {**FOLLOW, "CircuitBuddy.drumLayout": json.dumps({"pads": TOP_LEFT, "shape": 1})}
        c = self.start(storage)
        c.pump(600)
        self.assertEqual(c.rhythm.restarts, 1)
        # The restarted module announces the restored layout, not an edit.
        self.assertEqual(self.layouts()[-1], (1, 0, TOP_LEFT))
        self.assertEqual(self.saved(), {"pads": TOP_LEFT, "shape": 1})
        # Its pads follow it.
        self.assertEqual(self.held_track(TOP_LEFT[0]), 0)
        self.assertEqual(self.held_track(TOP_LEFT[4]), 4)
        self.assertIsNone(self.held_track(DEFAULT[0]))
        # Only once: later kit focus does not restart it again.
        c.rhythm_tap(8)
        c.rhythm_tap(0)
        c.pump(600)
        self.assertEqual(c.rhythm.restarts, 1)
        self.assertEqual(c.rhythm.pattern_writes, [])


if __name__ == "__main__":
    unittest.main()
