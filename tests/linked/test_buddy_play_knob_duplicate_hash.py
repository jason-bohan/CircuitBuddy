"""Reject ambiguous saved knob rows on the compiled hub, even for unknown presets."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_buddy_play_knob_hub as base
from chain import Chain
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_standin import RhythmStandin
from test_buddy_play_knob_file import DEFAULTS, knob_file, name_hash, session_row


def row(cutoff):
    knobs = DEFAULTS.copy()
    knobs[0] = cutoff
    return session_row(knobs)


class DuplicateKnobHash(base.BuddyPlayKnobHub):
    def recall(self, entries):
        c = Chain(self.host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        c.card.samples.update(entries)
        c.to_bridge("rhythm", [0xcf, 5])
        for i in (3, 4, 5):
            c.rhythm_tap(i)
        c.pump(4500)
        self.assertEqual(c.fm1_value("bp_ready"), 2, c.hub_log_text(40))
        self.assertFalse(c.card.writes)
        return c

    def test_duplicate_current_hash_never_applies_either_row(self):
        for a, b in ((55, 91), (91, 55), (55, 55)):
            with self.subTest(a=a, b=b):
                c = self.recall({2: ("02_CB Knobs 06-0001.wav",
                                  knob_file([("Blunt", row(a)), ("Blunt", row(b))]))})
                self.assertEqual(c.fm1_value("bp_focus_value"), DEFAULTS[0])
                c.close()

    def test_unknown_duplicate_invalidates_whole_archive(self):
        c = self.recall({2: ("02_CB Knobs 06-0001.wav",
                             knob_file([("Blunt", row(55)), ("Future preset", row(67)),
                                        ("Future preset", row(80))]))})
        self.assertEqual(c.fm1_value("bp_focus_value"), DEFAULTS[0])

    def test_distinct_known_and_unknown_hashes_preserve_valid_row(self):
        c = self.recall({2: ("02_CB Knobs 06-0001.wav",
                             knob_file([("Blunt", row(55)), ("Future preset", row(67))]))})
        self.assertEqual(c.fm1_value("bp_focus_value"), 55)

    def test_row_capacity_matches_archive_contract(self):
        rows = [("Blunt", row(55))]
        hashes = {name_hash("Blunt")}
        for i in range(200):
            name = f"Future preset {i}"
            h = name_hash(name)
            if h not in hashes:
                hashes.add(h)
                rows.append((name, row(67)))
            if len(rows) == 82:
                break
        for count, cutoff in ((81, 55), (82, DEFAULTS[0])):
            with self.subTest(count=count):
                c = self.recall({2: ("02_CB Knobs 06-0001.wav", knob_file(rows[:count]))})
                self.assertEqual(c.fm1_value("bp_focus_value"), cutoff)
                c.close()

    def test_ambiguous_newest_uses_only_verified_older(self):
        c = self.recall({
            2: ("02_CB Knobs 06-0001.wav", knob_file([("Blunt", row(38))], gen=1)),
            4: ("04_CB Knobs 06-0002.wav", knob_file([("Blunt", row(55)), ("Blunt", row(91))], gen=2)),
        })
        self.assertIn((5, 7, 4), c.card.reads)
        self.assertIn((5, 7, 2), c.card.reads)
        self.assertEqual(c.fm1_value("bp_focus_value"), 38)

    def test_save_backup_validation_preserves_only_unambiguous_copy(self):
        older = ("02_CB Knobs 06-0001.wav", knob_file([("Blunt", row(38))], gen=1))
        c = self.recall({
            2: older,
            4: ("04_CB Knobs 06-0002.wav", knob_file([("Blunt", row(55)), ("Blunt", row(91))], gen=2)),
        })
        c.card.accept_writes = True
        c.fm1_turn("K1", 5)
        c.pump(100)
        c.fm1_tap("SAVE")
        for _ in range(1500):
            c.pump(10)
            if c.card.written and c.fm1_value("direct_job") == 0:
                break
        self.assertEqual(c.card.samples[2], older)
        self.assertEqual([s for s, _, ok in c.card.written if ok], [4], c.hub_log_text(40))


for _name in dir(base.BuddyPlayKnobHub):
    if _name.startswith("test_") and _name not in DuplicateKnobHash.__dict__:
        setattr(DuplicateKnobHash, _name, None)


if __name__ == "__main__":
    unittest.main()
