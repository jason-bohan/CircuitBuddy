"""The parts writer must keep the last verified-readable generation (#717)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_parts_save_target as target
from chain import Chain, build_serve_host
from hub_walkthrough import CARD
from test_hub_parts_format_compat import part_file
from test_hub_track8_ownership import text_hash


@unittest.skipIf(target.unicorn is None, "unicorn is not installed")
class PartsBackup(unittest.TestCase):
    rig = target.PartsSaveTarget.rig

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    @staticmethod
    def add_note(c, index):
        c.rhythm_pad(index)
        c.pump(80)
        c.rhythm_pad(index, 0)
        c.pump(200)

    def two_generations(self):
        c = self.rig()
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.add_note(c, 2)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True),
                                          (3, "03_CB Parts 06-0002.wav", True)])
        return c

    def load(self, samples, bad_crc=()):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.card.samples.update(samples)
        c.card.bad_crc.update(bad_crc)
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(3000)
        c.rhythm_tap(9)
        c.pump(300)
        return c

    def test_fallback_keeps_the_only_readable_generation(self):
        source = self.two_generations()
        samples = dict(source.card.samples)
        c = self.load(samples, [(5, 7, 3)])
        self.assertEqual(c.fm1_value("hub_part_notes"), 2, "loaded G1 after G2 CRC failure")
        self.add_note(c, 2)
        self.assertEqual(c.fm1_value("hub_part_notes"), 3)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0003.wav", True)])
        self.assertTrue(c.card.samples[2] == samples[2], "G1 is the verified backup")
        self.assertEqual(c.fm1_value("hub_part_notes"), 3, "verification is read-only")
        self.assertTrue(c.card.samples[3] != samples[3])
        again = self.load(c.card.samples)
        self.assertEqual(again.fm1_value("hub_part_notes"), 3, "G3 has the edited part")

    def test_legacy_v1_remains_the_backup_when_v2_is_corrupt(self):
        legacy = ("02_CB Parts 06-0001.wav", part_file(1, 1))
        current = ("03_CB Parts 06-0002.wav", part_file(2, 2))
        c = self.load({2: legacy, 3: current}, [(5, 7, 3)])
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.fm1_value("hub_part_pitch"), 60)
        self.add_note(c, 2)
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0003.wav", True)])
        self.assertEqual(c.card.samples[2], legacy)
        self.assertEqual(c.card.samples[3][1][48], 2, "new writes use version 2")
        again = self.load(c.card.samples)
        self.assertEqual(again.fm1_value("hub_part_notes"), 2)
        self.assertEqual(again.fm1_value("hub_part_pitch"), 60)

    def test_structural_corruption_with_valid_crc_is_not_a_backup(self):
        c = self.two_generations()
        older = c.card.samples[2]
        name, data = c.card.samples[3]
        # The stand-in will return a correct CRC for this malformed payload.
        c.card.samples[3] = name, data[:44] + b"X" + data[45:]
        self.add_note(c, 6)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(c.card.written[-1], (3, "03_CB Parts 06-0003.wav", True))
        self.assertTrue(c.card.samples[2] == older)
        self.assertEqual(c.fm1_value("hub_part_notes"), 4)

    def test_save_refuses_when_neither_backup_is_readable(self):
        c = self.two_generations()
        before = dict(c.card.samples)
        c.card.bad_crc.update([(5, 7, 2), (5, 7, 3)])
        self.add_note(c, 6)
        self.assertEqual(c.fm1_value("hub_part_notes"), 4)
        start = len(c.card.writes)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(c.card.writes[start:], [], "no write without a readable backup")
        self.assertTrue(c.card.samples == before)
        self.assertEqual(c.fm1_value("hub_part_notes"), 4)

    def test_applied_project_change_during_backup_read_cancels_save(self):
        c = self.two_generations()
        before = dict(c.card.samples)
        self.add_note(c, 6)
        start = len(c.card.writes)
        answer = c.card.answer
        switched = False

        def during_verify(msg):
            nonlocal switched
            replies = answer(msg)
            if not switched and len(msg) >= 20 and msg[7] == 1 and msg[19] == 2:
                switched = True
                return [[0xcf, 6], *replies]
            return replies

        c.card.answer = during_verify
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.assertTrue(switched, "the backup verification read was exercised")
        self.assertEqual(c.card.writes[start:], [])
        self.assertTrue(c.card.samples == before)
        self.assertEqual(c.fm1_value("direct_job"), 0)

    def test_new_generation_requires_exact_readback(self):
        for damage in ("none", "missing", "wrong name", "changed", "short", "bad crc", "duplicate"):
            with self.subTest(damage=damage):
                c = self.rig()
                c.fm1_tap("SAVE")
                c.pump(3200)
                self.assertEqual(len(c.card.written), 1)
                previous_slot, _, _ = c.card.written[0]
                before = c.card.samples[previous_slot]
                self.add_note(c, 2)
                start = len(c.hub_log)
                answer = c.card.answer
                changed = False

                def after_rename(msg, answer=answer, c=c, damage=damage):
                    nonlocal changed
                    replies = answer(msg)
                    if not changed and msg[7] == 7 and len(c.card.written) == 2:
                        # ACK remains successful, but the named on-card bytes
                        # can fail independently. The upload checksum alone
                        # cannot detect this.
                        changed = True
                        slot, name, _ = c.card.written[-1]
                        data = c.card.samples[slot][1]
                        if damage == "missing":
                            del c.card.samples[slot]
                        elif damage == "wrong name":
                            c.card.samples[slot] = name.replace("0002", "0004"), data
                        elif damage == "changed":
                            c.card.samples[slot] = name, data[:-1] + bytes([data[-1] ^ 1])
                        elif damage == "short":
                            c.card.samples[slot] = name, data[:-2]
                        elif damage == "bad crc":
                            c.card.bad_crc.add((5, 7, slot))
                        elif damage == "duplicate":
                            c.card.samples[127] = "127_CB Parts 06-0002.wav", data
                    return replies

                c.card.answer = after_rename
                c.fm1_tap("SAVE")
                for _ in range(450):
                    c.pump(10)
                    if changed and c.fm1_value("direct_job") == 0:
                        break
                self.assertTrue(changed)
                self.assertEqual(c.fm1_value("hub_part_notes"), 3)
                self.assertEqual(c.card.samples[previous_slot], before)
                self.assertEqual(len(c.card.written), 2)
                if damage == "none":
                    self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Parts saved to Rhythm"))
                    slot = c.card.written[-1][0]
                    self.assertTrue(any(m[7] == 1 and len(m) == 21 and m[18] == slot and
                                        m[19] == 2 for _, way, m in c.hub_log[start:]
                                        if way == "F->R" and len(m) > 19),
                                    "success requires the newly published slot to be read")
                else:
                    self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Parts SAVE not verified"))
                c.pump(1000)
                self.assertEqual(len(c.card.written), 2, "never retries an explicit save")

    def test_confirmation_interrupted_never_reports_success_or_retries(self):
        for interrupt in ("clock", "timeout", "unplug", "pack"):
            with self.subTest(interrupt=interrupt):
                c = self.rig()
                c.fm1_tap("SAVE")
                c.pump(3200)
                previous_slot, _, _ = c.card.written[0]
                previous = c.card.samples[previous_slot]
                self.add_note(c, 2)
                answer = c.card.answer
                interrupted = False

                def pause_confirmation(msg, answer=answer, c=c, interrupt=interrupt):
                    nonlocal interrupted
                    if (interrupt != "pack" and not interrupted and len(c.card.written) == 2 and
                            len(msg) == 21 and msg[7] == 1 and msg[19] == 2):
                        interrupted = True
                        if interrupt == "clock":
                            return [[0xf8], *answer(msg)]
                        if interrupt in ("timeout", "unplug"):
                            return []
                    if (not interrupted and interrupt == "pack" and len(c.card.written) == 2
                            and msg == [240, 0, 32, 41, 1, 99, 73, 247]):
                        interrupted = True
                        c.rhythm.pack = c.card.pack = 8
                    return answer(msg)

                c.card.answer = pause_confirmation
                c.fm1_tap("SAVE")
                for _ in range(500):
                    c.pump(10)
                    if interrupted:
                        break
                self.assertTrue(interrupted, "confirmation path reached")
                self.assertNotEqual(c.fm1_value("cb_band_hash"), text_hash("Parts saved to Rhythm"))
                if interrupt == "unplug":
                    c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
                    c.pump(100)
                elif interrupt == "timeout":
                    c.pump(4400)
                    self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Parts SAVE not verified"))
                else:
                    c.pump(100)
                    self.assertNotEqual(c.fm1_value("cb_band_hash"), text_hash("Parts saved to Rhythm"))
                self.assertEqual(c.fm1_value("direct_job"), 0)
                self.assertEqual(c.card.samples[previous_slot], previous)
                self.assertEqual(len(c.card.written), 2)
                if interrupt == "clock":
                    c._hub_in([0xfc])
                c.pump(900)
                self.assertEqual(len(c.card.written), 2)

    def test_readable_newest_is_preserved_on_normal_save(self):
        c = self.two_generations()
        newest = c.card.samples[3]
        self.add_note(c, 6)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(c.card.written[-1], (2, "02_CB Parts 06-0003.wav", True))
        self.assertTrue(c.card.samples[3] == newest)
        self.assertEqual(c.fm1_value("hub_part_notes"), 4)


if __name__ == "__main__":
    unittest.main()
