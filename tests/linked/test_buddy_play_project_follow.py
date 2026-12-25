"""Same-pack Buddy Play project recall on the compiled Blunt + hosted FM-1.

Applied and queued project notices are injected explicitly; the module's track
selection and heartbeat and card file transfer are real code in the test hub.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import project as native_project
from rhythm_standin import RhythmStandin
from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class BuddyPlayProjectFollow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self, lanes=(3, 4, 5), choose=True):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        for project, slot, cutoff in ((5, 2, 38), (6, 3, 91)):
            knobs = DEFAULTS.copy()
            knobs[0] = cutoff
            c.card.samples[slot] = (f"{slot:02d}_CB Knobs {project + 1:02d}-0001.wav",
                                    knob_file([("Blunt", session_row(knobs))]))
        c.to_bridge("rhythm", [0xCF, 5])
        if choose:
            for i in lanes:
                c.rhythm_tap(i)
            c.pump(3000)
            self.assertEqual(c.fm1_value("cb_page"), 18)
        return c

    def assert_cutoff(self, c, expected, start=0):
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(50))
        cutoffs = [m[2] for _, way, m in c.hub_log[start:]
                   if way == "F->R" and len(m) == 3 and m[0] & 0xF0 == 0xB0 and m[1] == 27]
        self.assertTrue(cutoffs, c.hub_log_text(50))
        self.assertEqual(cutoffs[-1], expected, c.hub_log_text(50))

    def follow(self, c, notice, expected, slot):
        start = len(c.hub_log)
        n = len(c.card.reads)
        c.to_bridge("rhythm", [0xCF, notice])
        c.pump(400)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        c.fm1_turn("PRESET", 1)
        c.pump(3000)
        self.assert_cutoff(c, expected, start)
        self.assertEqual(c.card.reads[n:], [] if slot is None else [(5, 7, slot)])
        self.assertEqual(c.card.writes, [])

    @staticmethod
    def route(c, channels):
        c.rhythm.channels = channels
        reply, = c.rhythm.receive([0xf0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xf7])
        c._hub_in(reply)

    @staticmethod
    def notes(c, start):
        return [m for m in c.to_rhythm[start:] if len(m)==3 and m[0]&0xe0==0x80]

    def test_unrelated_channel_refresh_preserves_held_voice(self):
        c = self.rig(lanes=(3,))
        c.fm1_key(7, 96)
        c.pump(100)
        start = len(c.to_rhythm)
        reads = list(c.card.reads)
        self.route(c, (9, 1, 2, 3, 4, 5, 6, 7))
        c.pump(200)
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        self.assertEqual(self.notes(c, start), [], "unrelated settings must not cut a held voice")
        c.fm1_key(7, 0)
        c.pump(1500)
        self.assertEqual(self.notes(c, start), [[0x83, 60, 0]])
        self.assertEqual(c.card.reads, reads)

    def test_selected_route_recovers_without_replaying_held_key_or_knobs(self):
        c = self.rig(lanes=(3,))
        self.assert_cutoff(c, 38)
        c.fm1_turn("K1", -4)
        c.pump(100)
        c.fm1_key(7, 96)
        c.pump(100)
        start = len(c.to_rhythm)
        reads = list(c.card.reads)
        c.fm1_cmd("usbh room 0", lambda t: t.startswith(("ok", "fail")))
        self.route(c, (0, 1, 2, 9, 4, 5, 6, 7))
        c.pump(200)
        self.assertEqual(self.notes(c, start), [])
        self.assertNotEqual(c.fm1_value("bp_ready"), 2)
        c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))
        c.pump(200)
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(30))
        self.assertEqual(self.notes(c, start), [[0x83, 60, 0]], "old release only")
        cc = [m for m in c.to_rhythm[start:] if m[:2]==[0xb9, 27]]
        self.assertEqual(cc[-1], [0xb9, 27, 34], "unsaved cutoff travels with the active preset")
        self.assertEqual(c.card.reads, reads)
        c.fm1_key(7, 0)
        c.pump(100)
        c.fm1_key(7, 96)
        c.pump(100)
        self.assertEqual(self.notes(c, start), [[0x83, 60, 0], [0x99, 60, 96]])
        c.fm1_key(7, 0)
        c.pump(1500)
        self.assertEqual(self.notes(c, start)[-1], [0x89, 60, 0])

    def test_unsafe_remap_parks_voice_and_fresh_unique_map_recovers(self):
        c = self.rig(lanes=(3,))
        c.fm1_key(7, 96)
        c.pump(100)
        start = len(c.to_rhythm)
        reads = list(c.card.reads)
        for mapping in ((3, 1, 2, 3, 4, 5, 6, 7), (0, 1, 2, 0, 4, 5, 6, 7),
                        (0, 1, 2, 15, 4, 5, 6, 7), (0, 1, 2, 127, 4, 5, 6, 7)):
            self.route(c, mapping)
            c.pump(100)
            self.assertEqual(c.fm1_value("bp_ready"), 0)
            c.fm1_key(7, 0)
            c.pump(50)
            c.fm1_key(7, 96)
            c.pump(50)
        self.assertEqual(self.notes(c, start), [[0x83, 60, 0]])
        self.assertEqual([m for m in c.to_rhythm[start:] if len(m)==3 and m[0]&0xf0==0xb0], [])
        c.fm1_turn("PRESET", 1)
        c.pump(500)
        self.assertEqual(c.fm1_value("bp_ready"), 0, "failed explicit retry remains parked")
        self.route(c, (0, 1, 2, 9, 4, 5, 6, 7))
        c.pump(200)
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        self.assertEqual(self.notes(c, start), [[0x83, 60, 0]], "held while parked must not replay")
        c.fm1_key(7, 0)
        c.pump(50)
        c.fm1_key(7, 96)
        c.pump(100)
        self.assertEqual(self.notes(c, start)[-1], [0x99, 60, 96])
        self.assertEqual(c.card.reads, reads)
        self.assertEqual(c.card.writes, [])

    def test_project_change_cancels_parked_route_recovery(self):
        c = self.rig(lanes=(3,))
        self.assert_cutoff(c, 38)
        self.route(c, (0, 1, 2, 0, 4, 5, 6, 7))
        c.pump(100)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        start = len(c.to_rhythm)
        c._hub_in([0xcf, 6])
        self.route(c, (0, 1, 2, 9, 4, 5, 6, 7))
        c.pump(200)
        self.assertEqual(c.fm1_value("bp_ready"), 0, "old project cannot auto-rearm")
        self.assertEqual([m for m in c.to_rhythm[start:] if len(m)==3 and m[0]&0xf0==0xb0], [])
        c.fm1_turn("PRESET", 1)
        c.pump(3000)
        self.assert_cutoff(c, 91)
        self.assertIn((5, 7, 3), c.card.reads)

    def test_remap_during_knob_recall_cannot_prepare_unsafe_route(self):
        c = self.rig(choose=False)
        answer = c.card.answer
        prefix = [0xf0, 0, 32, 41, 1, 99, 3]
        footer = []

        def pause(msg):
            replies = answer(msg)
            if len(msg)>=20 and msg[:8]==prefix+[1] and msg[19]==2 and msg[18]==2:
                footer.extend(r for r in replies if r[:8]==prefix+[3])
                return [r for r in replies if r[:8]!=prefix+[3]]
            return replies

        c.card.answer = pause
        c.rhythm_tap(3)
        for _ in range(25):
            c.pump(80)
            if footer:
                break
        self.assertTrue(footer, c.hub_log_text(30))
        start = len(c.to_rhythm)
        self.route(c, (0, 1, 2, 0, 4, 5, 6, 7))
        for packet in footer:
            c._hub_in(packet)
        c.pump(300)
        c.fm1_key(7, 96)
        c.pump(100)
        c.fm1_key(7, 0)
        c.pump(100)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        self.assertEqual([m for m in c.to_rhythm[start:] if len(m)==3 and m[0]&0xf0==0xb0], [])
        self.assertEqual(self.notes(c, start), [])
        reads = list(c.card.reads)
        self.route(c, (0, 1, 2, 9, 4, 5, 6, 7))
        c.pump(200)
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(30))
        self.assertEqual(c.card.reads, reads)
        self.assertEqual([m for m in c.to_rhythm[start:] if m[:2]==[0xb9, 27]][-1], [0xb9, 27, 38])

    def select_pack(self, c, pack, cutoff=None, corrupt=False):
        c.rhythm.pack = c.card.pack = pack
        c.card.projects = {5: ("Same title", native_project("Same title", [0]*8))}
        c.card.samples = {slot: entry for slot, entry in c.card.samples.items() if "CB Knobs" not in entry[0]}
        if cutoff is not None:
            knobs = DEFAULTS.copy(); knobs[0] = cutoff
            c.card.samples[2] = ("02_CB Knobs 06-0001.wav",
                                 b"invalid" if corrupt else knob_file([("Blunt", session_row(knobs))]))
        self.route(c, c.rhythm.channels)
        c.pump(250)

    def recall_pack(self, c, pack, cutoff, read=True):
        start = len(c.hub_log); n = len(c.card.reads)
        c._hub_in([0xcf, 5]); c.pump(400)
        c.fm1_turn("PRESET", 1); c.pump(3000)
        self.assert_cutoff(c, cutoff, start)
        self.assertEqual(c.card.reads[n:], [(5, pack, 2)] if read else [])
        self.assertEqual(c.card.writes, [])

    def test_same_slot_knob_file_recall_is_pack_specific(self):
        c = self.rig(lanes=(3,))
        self.assert_cutoff(c, 38)
        for pack, cutoff, corrupt in ((8, 91, False), (7, 38, False), (8, None, False),
                                      (7, 38, True), (8, 91, False)):
            with self.subTest(pack=pack, cutoff=cutoff, corrupt=corrupt):
                self.select_pack(c, pack, cutoff, corrupt)
                self.assertEqual(c.fm1_value("direct_project"), 0)
                self.recall_pack(c, pack, 127 if cutoff is None or corrupt else cutoff, cutoff is not None)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail"))); c.pump(400)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail"))); c.pump(3000)
        self.assertEqual(c.fm1_value("direct_project"), 0)
        self.recall_pack(c, 8, 91)

    def test_unbound_knob_edits_are_not_carried_to_a_new_pack(self):
        c = self.rig(lanes=(3,))
        # Queued project clears the previous saved binding, then the user is
        # allowed to work with defaults without claiming an applied project.
        self.follow(c, 0x40 | 6, 127, None)
        c.fm1_turn("K1", -10); c.pump(200)
        self.assert_cutoff(c, 117)
        # Same-pack settings refresh must not discard that local session edit.
        self.route(c, c.rhythm.channels); c.pump(200)
        self.assert_cutoff(c, 117)
        self.select_pack(c, 8, 91)
        self.assertEqual(c.fm1_value("direct_project"), 0)
        start = len(c.hub_log); n = len(c.card.reads)
        c.fm1_turn("PRESET", 1); c.pump(3000)
        self.assert_cutoff(c, 127, start)
        self.assertNotIn(117, [m[2] for _, way, m in c.hub_log[start:] if way == "F->R" and len(m)==3 and m[0]&0xf0==0xb0 and m[1]==27])
        self.assertEqual(c.card.reads[n:], [], "unknown project cannot load a saved knob file")
        self.recall_pack(c, 8, 91)

    def test_unbound_knob_edits_do_not_cross_a_new_link(self):
        c = self.rig(lanes=(3,))
        self.follow(c, 0x40 | 6, 127, None)
        c.fm1_turn("K1", -10); c.pump(200)
        self.assert_cutoff(c, 117)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail"))); c.pump(400)
        start = len(c.hub_log); n = len(c.card.reads)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail"))); c.pump(3000)
        if c.fm1_value("bp_ready") != 2:
            c.fm1_turn("PRESET", 1); c.pump(3000)
        self.assertEqual(c.fm1_value("direct_project"), 0)
        self.assert_cutoff(c, 127, start)
        self.assertNotIn(117, [m[2] for _, way, m in c.hub_log[start:] if way == "F->R" and len(m)==3 and m[0]&0xf0==0xb0 and m[1]==27])
        self.assertEqual(c.card.reads[n:], [])
        self.recall_pack(c, 7, 38)

    def test_late_knob_footer_from_other_pack_never_prepares_tracks(self):
        c = self.rig(choose=False)
        answer = c.card.answer; prefix = [0xf0, 0, 32, 41, 1, 99, 3]; footer = []
        def pause(msg):
            replies = answer(msg)
            if len(msg)>=20 and msg[:8]==prefix+[1] and msg[19]==2 and msg[18]==2:
                footer.extend(r for r in replies if r[:8]==prefix+[3])
                return [r for r in replies if r[:8]!=prefix+[3]]
            return replies
        c.card.answer = pause
        c.rhythm_tap(3)
        for _ in range(25):
            c.pump(80)
            if footer: break
        self.assertTrue(footer, c.hub_log_text(30))
        self.select_pack(c, 8, 91)
        c.card.answer = answer
        start = len(c.to_rhythm)
        for packet in footer: c._hub_in(packet)
        c.pump(500)
        self.assertEqual(c.fm1_value("bp_ready"), 0)
        self.assertEqual([m for m in c.to_rhythm[start:] if len(m)==3 and m[0]&0xf0==0xb0], [])
        self.recall_pack(c, 8, 91)

    def test_a_b_a_uses_each_projects_own_knob_file(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        self.assertEqual(c.card.reads, [(5, 7, 2)])
        self.follow(c, 6, 91, 3)
        self.follow(c, 5, 38, 2)

    def test_queued_project_cannot_reuse_the_old_saved_knobs(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        self.follow(c, 0x40 | 6, 127, None)
        self.follow(c, 6, 91, 3)

    def test_project_without_file_does_not_inherit_previous_knobs(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        self.follow(c, 7, 127, None)
        self.follow(c, 5, 38, 2)

    def test_reloading_same_project_reads_the_saved_values_again(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        knobs = DEFAULTS.copy()
        knobs[0] = 72
        name, _ = c.card.samples[2]
        c.card.samples[2] = name, knob_file([("Blunt", session_row(knobs))])
        self.follow(c, 5, 72, 2)

    def test_reconnect_without_project_notice_does_not_use_old_saved_rows(self):
        c = self.rig()
        self.assert_cutoff(c, 38)
        n = len(c.card.reads)
        start = len(c.hub_log)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(400)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(3000)
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        if c.fm1_value("bp_ready") != 2:
            c.fm1_turn("PRESET", 1)
            c.pump(3000)
        self.assert_cutoff(c, 127, start)
        self.assertEqual(c.card.reads[n:], [])
        self.assertEqual(c.card.writes, [])
        self.follow(c, 6, 91, 3)


if __name__ == "__main__":
    unittest.main()
