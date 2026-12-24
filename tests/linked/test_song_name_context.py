"""Actual compiled FM-1 naming editor on the no-bridge USB test hub."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import BLUNT, BP_CARD, CB_RESAMPLE
from rhythm_standin import RhythmStandin
from test_kit_chain import CARD


class SongNameContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1800)

    def open_name(self):
        c = self.c
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(40)
        self.assertEqual(c.fm1_value("song_open"), 1)

    def name_a(self):
        self.open_name()
        self.c.fm1_tap("SEL")
        self.c.fm1_tap("SAVE")
        self.assertEqual(self.c.fm1_value("song_draft_hash"), 65)

    def assert_retired(self):
        self.assertEqual(self.c.fm1_value("song_open"), 0)
        self.assertEqual(self.c.fm1_value("song_draft_hash"), 0)
        self.assertFalse(self.c.card.written, "naming and retirement must never save to the Rhythm")

    def bass(self):
        c = self.c
        c._hub_in([0xcf, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.pump(100)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(100)
        self.assertEqual(c.fm1_value("track_kind3"), 4)

    def test_armed_part_refuses_naming_without_stopping_recording(self):
        c = self.c
        self.bass()
        c.fm1_tap("REC")
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(40)
        self.assertEqual(c.fm1_value("song_open"), 0)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        c.fm1_tap("REC")
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.open_name()
        self.assertFalse(c.card.written)

    def test_input_wait_refuses_name_and_keeps_first_note_trigger(self):
        c = self.c
        self.bass()
        c.fm1_buttons("REC", "PLAY")
        c.pump(80)
        c.fm1_buttons()
        c.pump(80)
        self.assertEqual(c.fm1_value("hub_part_rec"), 2)
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(40)
        self.assertEqual(c.fm1_value("song_open"), 0)
        self.assertEqual(c.fm1_value("hub_part_rec"), 2)
        start = len(c.to_rhythm)
        c.rhythm_pad(24)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 3)
        self.assertIn([0xfa], c.to_rhythm[start:])
        c.rhythm_pad(24, 0)
        c.pump(100)
        c.rhythm_stop()
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 4)
        self.open_name()
        self.assertFalse(c.card.written)

    def test_rhythm_record_gesture_retires_open_name(self):
        c = self.c
        self.bass()
        self.name_a()
        self.open_name()
        c.fm1_tap("SEL")
        # The real Buddy Grid REC notice for the selected synth lane.
        c.rhythm_tap(16)
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        self.assertEqual(c.fm1_value("song_open"), 0)
        self.assertEqual(c.fm1_value("song_draft_hash"), 65)
        c.fm1_tap("REC")
        c.pump(100)
        self.open_name()
        self.assertEqual(c.fm1_value("song_cursor"), 1)
        self.assertFalse(c.card.written)

    def test_rhythm_save_during_naming_never_writes_or_replays(self):
        c = self.c
        c.card.accept_writes = True
        self.bass()
        c.pump(1500)
        self.name_a()
        self.open_name()
        c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("song_cursor"), 2)
        start = len(c.hub_log)
        c.rhythm_tap(25)  # shipped Buddy Grid Save/exit emits AF 75 1
        c.pump(4000)
        self.assertEqual([m for _, way, m in c.hub_log[start:]
                          if way == "R->F" and m == [0xaf, 75, 1]], [[0xaf, 75, 1]])
        self.assertEqual(c.fm1_value("song_open"), 1)
        self.assertEqual(c.fm1_value("song_cursor"), 2)
        self.assertEqual(c.card.writes, [])
        c.fm1_tap("HOME")
        c.pump(2000)
        self.assertEqual(c.fm1_value("song_draft_hash"), 65)
        self.assertEqual(c.card.writes, [], "cancel must not replay refused SAVE")
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0001.wav", True)])

    def test_confirmed_parts_save_blocks_naming_until_verified(self):
        c = self.c
        c.card.accept_writes = True
        self.bass()
        c.pump(1500)
        answer = c.card.answer
        held = []

        def delay_directory(msg):
            replies = answer(msg)
            if msg[7:9] == [0x0b, 5] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        c.fm1_tap("SAVE")
        c.pump(350)
        self.assertTrue(held, c.hub_log_text())
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(40)
        self.assertEqual(c.fm1_value("song_open"), 0)
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(4000)
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0001.wav", True)])
        self.open_name()
        c.fm1_tap("HOME")
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0001.wav", True)])

    def assert_name_waits_for_save(self, c, expected):
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if replies and msg[:8] == [240, 0, 32, 41, 1, 99, 3, 11] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay
        c.fm1_tap("SAVE")
        for _ in range(25):
            c.pump(80)
            if held:
                break
        self.assertTrue(held, c.hub_log_text(30))
        job = c.fm1_value("direct_job")
        self.assertTrue(c.card.session)
        c.fm1_tap("HOME")
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(40)
        self.assertEqual(c.fm1_value("song_open"), 0)
        self.assertEqual(c.fm1_value("direct_job"), job)
        self.assertTrue(c.card.session)
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(6000)
        self.assertEqual(c.card.written, [expected])
        # The underlying HOME is free to open the naming editor after SAVE.
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(40)
        self.assertEqual(c.fm1_value("song_open"), 1)
        c.fm1_tap("HOME")
        self.assertEqual(c.card.written, [expected])

    def test_confirmed_knob_save_blocks_naming_until_verified(self):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        c.card.accept_writes = True
        c.to_bridge("rhythm", [0xcf, 5])
        for i in (3, 4, 5):
            c.rhythm_tap(i)
        c.pump(3000)
        self.assertEqual(c.fm1_value("bp_ready"), 2)
        c.fm1_turn("K1", -12)
        c.pump(300)
        self.assert_name_waits_for_save(c, (2, "02_CB Knobs 06-0001.wav", True))

    def test_confirmed_take_save_blocks_naming_until_verified(self):
        c = Chain(self.host, {}, card={"name": "Disposable project", "slots": [0] * 8,
                  "samples": [{"id": 0, "name": "00_Kick.wav", "pcm": [1000, -1000] * 128}]}, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.pump(500)
        c.fm1_tap("HOME")
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("cb_page"), CB_RESAMPLE)
        c.fm1_tap("REC")
        c.fm1_key(7, 100)
        c.pump(180)
        c.fm1_key(7, 0)
        c.fm1_tap("REC")
        frames = c.fm1_value("take_frames")
        self.assertGreater(frames, 100)
        c.fm1_tap("SAVE")
        c.pump(600)
        self.assertEqual(c.fm1_value("take_phase"), 2)
        self.assert_name_waits_for_save(c, (1, "01_CB Take 01.wav", True))
        self.assertEqual(c.fm1_value("take_frames"), frames)

    def test_queued_project_and_same_slot_reload(self):
        c = self.c
        self.name_a()
        self.open_name()
        c.fm1_tap("SEL")
        c._hub_in([0xcf, 5+64])  # an observed project request, not applied
        c.pump(120)
        self.assert_retired()
        c._hub_in([0xcf, 5])
        c.pump(1200)
        self.name_a()
        self.open_name()
        c._hub_in([0xcf, 5])  # explicit same-slot reload
        c.pump(150)
        self.assert_retired()
        self.open_name()
        self.assertEqual(c.fm1_value("song_cursor"), 0)

    def test_repeated_beacon_keeps_draft_but_new_applied_edge_retires(self):
        c = self.c
        c.rhythm.apply_project(5)
        c.pump(1200)
        self.name_a()
        self.open_name()
        c.pump(1200)  # repeated same applied-project sample
        self.assertEqual(c.fm1_value("song_open"), 1)
        self.assertEqual(c.fm1_value("song_draft_hash"), 65)
        c.rhythm.apply_project(5)  # stand-in actual load, changes parity
        c.pump(1200)
        self.assert_retired()

    def test_observed_pack_change_and_unplug(self):
        c = self.c
        request = [240, 0, 32, 41, 1, 99, 73, 247]
        for reply in c.rhythm.receive(request):
            c._hub_in(reply)
        c.pump(150)
        self.name_a()
        self.open_name()
        for reply in c.rhythm.receive(request):
            c._hub_in(reply)
        c.pump(100)
        self.assertEqual(c.fm1_value("song_open"), 1)
        self.assertEqual(c.fm1_value("song_draft_hash"), 65)
        c.rhythm.pack = c.card.pack = 8
        for reply in c.rhythm.receive(request):
            c._hub_in(reply)
        c.pump(250)
        self.assert_retired()
        self.name_a()
        self.open_name()
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(150)
        self.assert_retired()
        self.assertEqual(c.fm1_value("direct_connected"), 0)
        self.open_name()
        self.assertEqual(c.fm1_value("song_cursor"), 0)


if __name__ == "__main__":
    unittest.main()
