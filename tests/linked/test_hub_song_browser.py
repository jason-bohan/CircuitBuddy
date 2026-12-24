"""Read-only legacy Songs discovery through compiled FM-1 USB host."""
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from test_kit_chain import CARD, title_hash

FILES = [240, 0, 32, 41, 1, 99, 3]


class HubSongBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        c = self.c
        c.pump(1800)
        c._hub_in([0xfc])
        c.pump(100)
        c.card.packs = {7: "Pack A", 12: "Pack B"}
        original = c.card.entries
        projects = {7: [(0, "First"), (2, "Same"), (5, "Same"), (12, "Fourth"),
                        (20, "Fifth"), (63, "Sixty-four")],
                    12: [(1, "Same"), (9, "Other")]}

        def entries(kind, pack):
            if kind == 3:
                return projects.get(pack, [])
            return original(kind, pack)

        c.card.entries = entries

    def open_songs(self):
        c = self.c
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SEQ")
        c.pump(40)
        c.fm1_buttons()
        c.pump(1200)

    def requests(self, start):
        return [m for _, way, m in self.c.hub_log[start:] if way == "F->R"]

    def test_browse_actual_native_projects_and_never_load(self):
        c = self.c
        start = len(c.hub_log)
        pages = c.fm1_value("track_pages_used")
        self.open_songs()
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        self.assertIn(FILES + [11, 2, 247], self.requests(start))
        self.assertIn(FILES + [11, 3, 7, 2, 247], self.requests(start))
        self.assertEqual(c.fm1_value("songs_state"), 3)  # complete legacy page
        self.assertEqual(c.fm1_value("songs_pack"), 7)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertEqual(c.fm1_value("songs_project"), 0)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("First"))
        list_path = Path(self.folder.name) / "live-songs-list.png"
        c.fm1_cmd(f"shot {list_path}", lambda t: t.startswith("ok"))
        with Image.open(list_path) as picture:
            self.assertEqual(picture.size, (240, 240))
            list_frame = picture.tobytes()
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_project"), 5)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Same"))
        c.fm1_turn("SELECT", 2)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"), 20)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Fifth"))
        c.fm1_turn("SELECT", -1)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"), 12)
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertIn(FILES + [11, 3, 12, 2, 247], self.requests(start))
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertEqual(c.fm1_value("songs_project"), 1)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Same"))
        c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("songs_detail"), 1)
        detail_path = Path(self.folder.name) / "live-songs-detail.png"
        c.fm1_cmd(f"shot {detail_path}", lambda t: t.startswith("ok"))
        with Image.open(detail_path) as picture:
            self.assertEqual(picture.size, (240, 240))
            self.assertNotEqual(picture.tobytes(), list_frame)
        c.fm1_tap("SEL")  # Legacy records are deliberately not openable.
        self.assertEqual(c.fm1_value("songs_detail"), 1)
        c.fm1_tap("SEQ")
        c.fm1_tap("SEQ")
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.card.reads, [])
        self.assertFalse(any(m and m[0] == 0xcf for m in self.requests(start)))

    def test_unconfirmed_stop_refuses_scan_and_retry_needs_fresh_stop(self):
        c = self.c
        c._hub_in([0xfa])
        c.pump(100)
        start = len(c.hub_log)
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.fm1_tap("SEL")
        c.pump(200)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        c._hub_in([0xfc])
        c.pump(100)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        c.fm1_tap("HOME")
        self.assertFalse(c.card.session)
        self.assertFalse(c.card.writes)

    def test_play_edge_during_directory_drains_old_rows_without_replay(self):
        c = self.c
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if msg[:10] == FILES + [11, 3, 7] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay
        self.open_songs()
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_state"), 2)
        self.assertTrue(c.card.session)
        c._hub_in([0xfa])
        c._hub_in([0xfc])
        for packet in held:
            c._hub_in(packet)
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        self.assertFalse(c.card.session)
        start = len(c.hub_log)
        c.pump(1200)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.card.answer = answer
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(c.card.writes)

    def test_malformed_or_incomplete_directory_never_publishes_rows(self):
        c = self.c
        answer = c.card.answer
        for mode in ("duplicate", "unsorted", "wrong count", "wrong pack"):
            with self.subTest(mode=mode):
                def break_list(msg, mode=mode):
                    replies = answer(msg)
                    if msg[:10] == FILES + [11, 3, 7]:
                        if mode == "duplicate":
                            replies = [replies[0], replies[1], replies[1], *replies[2:]]
                        elif mode == "unsorted":
                            replies = [replies[0], replies[2], replies[1], *replies[3:]]
                        elif mode == "wrong count":
                            replies = replies[:-1]
                        else:
                            replies = [p[:9] + [12] + p[10:] for p in replies]
                    return replies

                c.card.answer = break_list
                self.open_songs()
                c.pump(4400)
                self.assertEqual(c.fm1_value("songs_state"), 4)
                self.assertEqual(c.fm1_value("songs_total"), 0)
                self.assertFalse(c.card.session)
                c.fm1_tap("HOME")
                c.pump(300)
                self.assertEqual(c.fm1_value("songs_state"), 0)
        c.card.answer = answer
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(c.card.writes)

    def test_filter_matches_complete_directory_not_just_visible_page(self):
        c = self.c
        original = c.card.entries

        def entries(kind, pack):
            if kind == 3 and pack == 7:
                return [(0, "Same A"), (1, "Dry"), (2, "same B"), (3, "SAME C"),
                        (4, "Same D"), (5, "same E"), (6, "Other"), (7, "Same F")]
            return original(kind, pack)

        c.card.entries = entries
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_total"), 8)
        c.fm1_tap("EDIT")
        c.fm1_turn("SELECT", 18)  # S
        c.pump(30)
        c.fm1_tap("SEL")
        c.fm1_tap("SAVE")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertEqual(c.fm1_value("songs_project"), 0)
        c.fm1_turn("SELECT", 4)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"), 5)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("same E"))
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertEqual(c.fm1_value("songs_total"), 1)
        self.assertEqual(c.fm1_value("songs_project"), 1)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEQ")
        c.fm1_turn("SELECT", 25)  # Z
        c.pump(30)
        c.fm1_tap("SEL")
        c.fm1_tap("SAVE")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEQ")
        c.fm1_tap("HOME")  # cancel only the draft query
        self.assertEqual(c.fm1_value("songs_total"), 0)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEQ")
        c.fm1_tap("SAVE")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 2)
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.reads)

    def test_filter_editor_releases_lease_on_cancel_and_play_or_context_change(self):
        c = self.c
        pages = c.fm1_value("track_pages_used")
        self.open_songs()
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        start = len(c.hub_log)
        c.fm1_tap("EDIT")
        self.assertEqual(c.fm1_value("songs_filter"), 1)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        c.fm1_tap("SEL")
        c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("songs_filter"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.fm1_tap("EDIT")
        c.fm1_tap("SEL")
        c._hub_in([0xfa])
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_filter"), 0)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        c._hub_in([0xfc])
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEL")
        c._hub_in([0xcf, 6])
        c.pump(200)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.assertEqual(c.fm1_value("songs_filter"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.writes)

    def test_cancel_mid_read_releases_pool_and_ignores_old_rows(self):
        c = self.c
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if msg[:10] == FILES + [11, 3, 7] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay
        self.open_songs()
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_state"), 2)
        c.fm1_tap("HOME")
        c.pump(300)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.session)
        for packet in held:
            c._hub_in(packet)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        c.card.answer = answer
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(c.card.writes)

    def test_confirmed_save_keeps_its_lease_while_browser_refuses(self):
        c = self.c
        c.card.accept_writes = True
        c._hub_in([0xcf, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(1500)
        self.assertEqual(c.fm1_value("track_kind3"), 4)
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if msg[:9] == FILES + [11, 5] and replies and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay
        c.fm1_tap("SAVE")
        c.pump(300)
        self.assertTrue(held)
        job = c.fm1_value("direct_job")
        start = len(c.hub_log)
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("direct_job"), job)
        self.assertTrue(c.card.session)
        self.assertNotIn(FILES + [11, 2, 247], self.requests(start))
        c.card.answer = answer
        for packet in held:
            c._hub_in(packet)
        c.pump(3000)
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0001.wav", True)])
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertEqual(len(c.card.written), 1)

    def test_project_change_and_replug_retire_the_legacy_page(self):
        c = self.c
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 3)
        c._hub_in([0xcf, 6])
        c.pump(200)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 3)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.assertFalse(c.card.writes)


if __name__ == "__main__":
    unittest.main()
