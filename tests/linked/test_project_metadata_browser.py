"""Both compiled FM-1 sample browsers use native slot numbers, not metadata rows."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CB_FILES, CB_PACKS
from test_hub_parts_format_compat import part_file

RESERVED = {
    0: "00_CB Parts 06-0001.wav",
    2: "CB Knobs 06-0002.WAV",
    4: "004_JQ6-mabc1234.wav",
    21: "21_cb parts 64-9999.wav",
}
VISIBLE = {i: f"Sound {i}.wav" for i in range(23) if i not in RESERVED}
VISIBLE[3] = "CB Parts 06-0000.wav"   # not a valid saved generation
VISIBLE[5] = "CB Knobs session.wav"  # ordinary name, not the reserved form
VISIBLE[6] = "JQ65-mabc1234.wav"     # outside native project range


def card(names):
    return {"name": "Metadata fixture", "slots": [1]*8,
            "samples": [{"id": i, "name": name, "pcm": [3000, -3000]*80}
                        for i, name in sorted(names.items())]}


class MetadataBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def open(self, hub, names):
        c = Chain(self.host, {}, card=card(names), hub=hub)
        self.addCleanup(c.close)
        c.pump(1500)
        c.fm1_tap("EDIT"); c.pump(1000)
        self.assertEqual(c.fm1_value("cb_page"), CB_PACKS)
        c.fm1_tap("SEL"); c.pump(1600)
        self.assertEqual(c.fm1_value("cb_page"), CB_FILES)
        return c

    def test_playable_pages_keep_native_slot_ids_on_both_routes(self):
        for hub in (True, False):
            with self.subTest(hub=hub):
                c = self.open(hub, {**VISIBLE, **RESERVED})
                self.assertEqual(c.fm1_value("cb_rows"), len(VISIBLE))
                for ordinal in (0, 16):
                    if ordinal:
                        c.fm1_turn("SELECT", ordinal); c.pump(1600)
                    n = len(c.card.reads)
                    c.fm1_tap("PLAY"); c.pump(1600)
                    self.assertIn((5, 7, sorted(VISIBLE)[ordinal]), c.card.reads[n:])
                self.assertEqual(c.card.writes, [])
                self.assertEqual(set(c.card.samples), set(VISIBLE) | set(RESERVED))

    def test_direct_page_shrink_counts_visible_rows_not_metadata(self):
        c = self.open(True, {**VISIBLE, **RESERVED})
        self.assertEqual(c.fm1_value("cb_rows"), len(VISIBLE))
        keep = sorted(VISIBLE)[:2]
        c.card.samples = {i: row for i, row in c.card.samples.items() if i in RESERVED or i in keep}
        c.fm1_turn("SELECT", 16); c.pump(1800)
        self.assertEqual(c.fm1_value("cb_rows"), 2)
        n = len(c.card.reads)
        c.fm1_tap("PLAY"); c.pump(1000)
        self.assertIn((5, 7, keep[-1]), c.card.reads[n:])
        self.assertEqual(c.card.writes, [])

    def test_hidden_parts_still_recall_and_occupy_native_save_slots(self):
        c = self.open(True, RESERVED)
        self.assertEqual(c.fm1_value("cb_rows"), 0)
        old = (RESERVED[0], part_file(2, 1))
        c.card.samples[0] = old
        c.card.accept_writes = True
        c.fm1_tap("HOME"); c.pump(100)
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(3500)
        self.assertIn((5, 7, 0), c.card.reads)
        c.fm1_turn("SELECT", 2); c.pump(100)
        c.fm1_tap("SEL"); c.pump(100)
        c.rhythm_tap(9); c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 60)
        before = dict(c.card.samples)
        native = dict(c.card.projects)
        self.assertNotIn(1, before)
        # card() assigns every native track to the missing PCM slot 1.
        # Hidden metadata still occupies 0/2/4/21; SAVE must skip both
        # those files and the missing native reference, not fill slot 1.
        start = len(c.card.reads)
        c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0002.wav", True)])
        headers = [m[16:19] for m in c.card.writes if len(m)>=20 and m[7]==1 and m[19]==1]
        self.assertEqual(headers, [[5,7,3]])
        self.assertIn((3,7,5), c.card.reads[start:])
        self.assertNotIn(1, c.card.samples)
        self.assertEqual(c.card.projects, native)
        self.assertEqual({i: c.card.samples[i] for i in before}, before)
        self.assertEqual(set(c.card.samples), set(RESERVED)|{3})
        self.assertEqual(c.card.samples[0], old)

    def test_metadata_only_is_an_empty_playable_directory(self):
        for hub in (True, False):
            with self.subTest(hub=hub):
                c = self.open(hub, RESERVED)
                self.assertEqual(c.fm1_value("cb_rows"), 0)
                n = len(c.card.reads)
                c.fm1_tap("PLAY"); c.fm1_tap("SEL"); c.pump(1200)
                self.assertEqual(c.card.reads[n:], [])
                self.assertEqual(c.card.writes, [])


if __name__ == "__main__":
    unittest.main()
