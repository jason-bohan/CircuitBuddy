"""The walk-through on the test hub (tests/linked/hub_walkthrough.py): every step leaves an FM-1
screenshot, the Rhythm's pads and a log; no step finds something the roadmap doesn't list; a step
marked as a known gap that now passes fails here, so the gap list and the docs are kept current.
Also: the listen-only page's names match the simulation's, and its step list is up to date."""
import json
import shutil
import subprocess
import sys
import tempfile
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from chain import hub_label  # noqa: E402
import hub_walkthrough as hw  # noqa: E402

ROOT = HERE.parents[1]

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None


class Verdicts(unittest.TestCase):
    def test_verdicts_distinguish_missing_checks_from_failures(self):
        cases = [
            ({}, {}, -180, -180, [], "not checked"),
            ({"gap": 8}, {}, -180, -180, [], "not checked"),
            ({"expect": {"slot": 1}}, {"slot": 1}, -180, -180, [], "ok"),
            ({"expect": {"slot": 1}}, {"slot": 2}, -180, -180, [], "finding"),
            ({"gap": 8, "expect": {"slot": 1}}, {"slot": 2}, -180, -180, [], "known gap"),
            ({"gap": 8, "expect": {"slot": 1}}, {"slot": 1}, -180, -180, [], "ok (gap closed?)"),
            ({"gap": 8, "sound": True}, {}, -10, -180, [], "ok (gap closed?)"),
            ({"gap": 8, "rsound": False}, {}, -180, -180, [], "ok (gap closed?)"),
            ({"gap": 8, "rsound": True}, {}, -180, -180, [], "known gap"),
            ({"expect": {"kit_flags": ["mask", 4, 4]}}, {"kit_flags": 5}, -180, -180, [], "ok"),
            ({"expect": {"kit_flags": ["mask", 4, 0]}}, {"kit_flags": 5}, -180, -180, [], "finding"),
            ({"expect_sent": ["af 75 02"]}, {}, -180, -180, [(0, "F->R", [0xAF, 0x75, 0x02])], "ok"),
            ({"expect_sent": ["af 75 02"]}, {}, -180, -180, [(0, "F->R", [0xAF, 0x75, 0x01])], "finding"),
        ]
        for step, state, peak, rpeak, messages, want in cases:
            with self.subTest(step=step):
                verdict, missed = hw.evaluate(step, state, peak, rpeak, messages)
                self.assertEqual(verdict, want)
                self.assertEqual(bool(missed), want in ("known gap", "finding"))

    def test_replay_keeps_independent_checks_but_cannot_close_audio_gap(self):
        for peak in (-180, -12):
            for want in (False, True):
                step = {"rsound": want}
                self.assertEqual(hw.evaluate(step, {}, -180, peak, [], hw.RHYTHM_REFERENCE), ("not checked", {}))
                self.assertEqual(hw.evaluate(dict(step, gap=8), {}, -180, peak, [], hw.RHYTHM_REFERENCE),
                                 ("not checked", {}))
                step.update(gap=8, expect={"slot": 1})
                self.assertEqual(hw.evaluate(step, {"slot": 1}, -180, peak, [], hw.RHYTHM_REFERENCE), ("ok", {}))
                self.assertEqual(hw.evaluate(step, {"slot": 2}, -180, peak, [], hw.RHYTHM_REFERENCE)[0], "known gap")

    def test_every_step_asserts_an_outcome(self):
        """A step with screenshots only reports "not checked"; none is left that way."""
        bare = [s["id"] for s in hw.STEPS
                if not s.get("expect") and not any(k in s for k in ("sound", "rsound", "expect_cc123", "expect_sent"))]
        self.assertEqual(bare, [])

    def test_log_outcome_counts_only_outbound_panic_on_all_channels(self):
        step = {"gap": 5, "expect_cc123": True}
        messages = [(100, "F->R", [0xb0 + ch, 123, 0]) for ch in range(16)]
        self.assertEqual(hw.evaluate(step, {}, -180, -180, messages)[0], "ok (gap closed?)")
        wrong_way = messages[:-1] + [(100, "R->F", [0xbf, 123, 0])]
        self.assertEqual(hw.evaluate(step, {}, -180, -180, wrong_way)[0], "known gap")
        self.assertEqual(hw.evaluate({"expect_cc123": False}, {}, -180, -180, messages)[0], "finding")


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class ReplayEvidence(unittest.TestCase):
    def test_reference_recording_does_not_prove_current_note(self):
        # A deliberately loud synthetic reference, with no note actions in the rig.
        recording = hw.wav_bytes(b"\x00\x20" * (2 * 4 * int(hw.RATE)))
        step = {"id": "reference-only", "group": "Test", "do": "Touch nothing.",
                "act": [("wait", 200)], "rsound": True}
        with tempfile.TemporaryDirectory() as out:
            steps = hw.walk(out, steps=[step, dict(step, id="missing-midi", expect_sent=["90 3c 7f"]),
                                       dict(step, id="state-only", expect={"direct_connected": 1})],
                            recording=recording)
            for observed in steps:
                self.assertEqual(observed["rhythm_voices"], [])
                self.assertGreater(observed["rhythm_peak_db"], hw.SILENT_DB)
                self.assertTrue((Path(out) / observed["rhythm_sound"]).read_bytes().startswith(b"RIFF"))
            self.assertEqual([s["verdict"] for s in steps], ["not checked", "finding", "ok"])
            self.assertEqual([s["rhythm_audio_source"] for s in steps], ["reference recording"] * 3)
            self.assertEqual([s["unchecked"] for s in steps], [{"rsound": "reference recording"}] * 3)
            self.assertIn("sent", steps[1]["missed"])
            log = hw.log_text(steps)
            hw.write_page(out, steps)
            page = (Path(out) / "index.html").read_text()
            self.assertIn("Rhythm audio not verified in 3 step(s)", page)
            for text in (log, page):
                self.assertIn("reference recording", text)
                self.assertIn("rsound", text)


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class Walkthrough(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.out.cleanup)
        cls.steps = hw.walk(cls.out.name)
        cls.text = hw.log_text(cls.steps)
        hw.write_page(cls.out.name, cls.steps)

    def test_every_step_has_both_pictures_and_a_log(self):
        self.assertEqual([s["id"] for s in self.steps], [s["id"] for s in hw.STEPS])
        for s in self.steps:
            for shot in (s["fm1_shot"], s["rhythm_shot"]):
                data = (Path(self.out.name) / shot).read_bytes()
                self.assertTrue(data.startswith(b"\x89PNG"), shot)
            self.assertIn(f"## step {s['n']} {s['id']}:", self.text)
        self.assertIn("<img src='shots/01-grid-boot-fm1.png'", (Path(self.out.name) / "index.html").read_text())

    def test_nothing_new_is_broken(self):
        findings = {s["id"]: s["missed"] for s in self.steps if s["verdict"] == "finding"}
        self.assertEqual(findings, {}, "a step no longer does what it did: see its log\n"
                         + "\n".join(hw.log_text([s]) for s in self.steps if s["verdict"] == "finding"))

    def test_a_closed_gap_is_noticed(self):
        closed = [s["id"] for s in self.steps if s["verdict"] == "ok (gap closed?)"]
        self.assertEqual(closed, [], "these steps now work on the hub: drop their gap= in hub_walkthrough.py "
                         "and update the walk-through's list in docs/LINKED_ROUTE_TESTS.md")

    def test_record_modes_and_panic_are_checked_not_placeholders(self):
        by_id = {s["id"]: s for s in self.steps}
        for sid in ("grid-rec-replace", "grid-rec-overdub", "grid-panic"):
            self.assertEqual(by_id[sid]["verdict"], "ok")
            self.assertIsNone(by_id[sid]["gap"])
        self.assertEqual(by_id["grid-rec-replace"]["state"]["kit_flags"] & 4, 4)
        self.assertEqual(by_id["grid-rec-overdub"]["state"]["kit_flags"] & 4, 0)
        self.assertEqual(by_id["grid-cue-fill"]["verdict"], "ok")
        self.assertEqual(by_id["grid-cue-fill"]["state"]["hub_part_section"], 2)
        self.assertEqual(by_id["fm1-rec"]["verdict"], "ok")
        self.assertIsNone(by_id["fm1-rec"]["gap"])
        self.assertEqual(by_id["fm1-edit"]["verdict"], "ok")      # the Packs browser reads the card on the hub
        self.assertIsNone(by_id["fm1-edit"]["gap"])

    def test_the_hub_carries_buddy_grid_words(self):
        by_id = {s["id"]: s for s in self.steps}
        self.assertIn("Buddy Grid AF 116 kit pad", [c[3] for c in by_id["grid-finger-drums"]["crossed"]])
        self.assertEqual(by_id["grid-engine-pick"]["page"], "Bass")
        self.assertTrue(any(c[1] == "F->R" for s in self.steps for c in s["crossed"]), "the FM-1 answered")

    def test_the_fm1_is_heard(self):
        by_id = {s["id"]: s for s in self.steps}
        for sid in ("grid-engine-3-keys", "grid-organ-keys", "grid-play", "fm1-keys", "fm1-slice-keys"):
            self.assertGreater(by_id[sid]["peak_db"], hw.SILENT_DB, sid)
            wav = (Path(self.out.name) / by_id[sid]["sound"]).read_bytes()
            self.assertEqual(wav[:4], b"RIFF", sid)
            self.assertGreater(len(wav), 44 + 4 * 4410, f"{sid}: a tenth of a second at least")
        self.assertIsNone(by_id["fm1-home"]["sound"], "a silent step keeps no WAV")

    def test_the_rhythm_is_heard(self):
        by_id = {s["id"]: s for s in self.steps}
        self.assertTrue(all(s["rhythm_audio_source"] == hw.RHYTHM_SAMPLE_MODEL and not s["unchecked"]
                            for s in self.steps))
        # a kit pad plays its row's sample: the Snare (slot 1) on Track 2
        self.assertEqual(by_id["grid-kit-pad"]["rhythm_voices"], [[1, 1, 60, 96]])
        # Buddy Play: the FM-1 picks the Buddy take (CC 8 to slot 80) on tracks 4-6 and plays C, E and G
        self.assertEqual(by_id["bp-keys"]["rhythm_voices"], [[3, 80, 60, 100], [4, 80, 64, 100], [5, 80, 67, 100]])
        for sid in ("grid-kit-pad", "grid-finger-drums", "bp-keys", "bp-rhythm-keys"):
            wav = (Path(self.out.name) / by_id[sid]["rhythm_sound"]).read_bytes()
            self.assertEqual(wav[:4], b"RIFF", sid)
        self.assertIsNone(by_id["fm1-keys"]["rhythm_sound"], "FM-1 keys on its own channel stay off the Rhythm")

    def test_the_rhythms_sequencer_plays_the_project_pattern(self):
        play = [s for s in self.steps if s["id"] == "grid-play"][0]
        self.assertGreater(play["sequenced"], 4)
        played = [tuple(v[:3]) for v in play["rhythm_voices"]]
        self.assertEqual(played[0], (0, 0, 60), "the Kick on the first step")
        self.assertIn((1, 1, 60), played, "the Snare on beat 2")
        self.assertIsNotNone(play["rhythm_sound"])

    def test_buddy_play_knobs_survive_a_power_cycle(self):
        by_id = {s["id"]: s for s in self.steps}
        saved = by_id["bp-knob-save"]["card_files"]
        self.assertEqual(len(saved), 1)
        slot, name, ok = saved[0]
        self.assertTrue(ok, "the knob file reached the card whole")
        self.assertRegex(name, r"^\d\d_CB Knobs 06-\d{4}\.wav$")   # project 6: Program Change 5
        again = by_id["bp-saved-pick"]["state"]
        self.assertEqual((again["knob_slot0"], again["knob_gen0"]), (slot, 1), "a fresh rig read it back")

    def test_a_resample_take_reaches_the_card_whole(self):
        written = [s for s in self.steps if s["id"] == "fm1-resample-write"][0]
        self.assertEqual(written["state"]["card_writes"], 3)      # the parts file was written twice first
        self.assertEqual(len(written["card_files"]), 1)
        self.assertRegex(written["card_files"][0][1], r"^\d\d_CB Take \d\d\.wav$")
        self.assertIn("Novation file/settings SysEx", [c[3] for c in written["crossed"] if c[1] == "F->R"])

    def test_double_tap_stop_is_the_panic_on_the_hub(self):
        step = [s for s in self.steps if s["id"] == "grid-panic"][0]
        offs = {c[2] for c in step["crossed"] if c[1] == "F->R" and re.match(r"b[0-9a-f] 7b", c[2])}
        self.assertEqual(len(offs), 16, "All Notes Off on every Rhythm channel")

    def test_the_packs_browser_reads_the_card_and_writes_nothing(self):
        by_id = {s["id"]: s for s in self.steps}
        sent = lambda step: [c[2] for c in by_id[step]["crossed"] if c[1] == "F->R"]
        self.assertIn("f0 00 20 29 01 63 03 0b 02 f7", sent("fm1-edit"), "EDIT lists the packs (directory type 2)")
        self.assertIn("f0 00 20 29 01 63 03 0b 05 07 02 f7", sent("fm1-pack-open"), "SEL lists pack 8's samples")
        load = by_id["fm1-sample-load"]
        self.assertEqual(load["verdict"], "ok", "Kick.wav loads into the sampler, averaged down to 24 kHz")
        self.assertEqual(load["state"]["card_writes"], by_id["fm1-edit"]["state"]["card_writes"], "browsing writes nothing")

    def test_parts_survive_a_power_cycle(self):
        by_id = {s["id"]: s for s in self.steps}
        saved = by_id["grid-engine-3-save"]["card_files"]
        self.assertEqual(len(saved), 1)
        self.assertTrue(saved[0][2], "the parts file reached the card whole")
        self.assertRegex(saved[0][1], r"^\d\d_CB Parts 06-0001\.wav$")   # project 6, generation 1
        again = by_id["fm1-save"]["card_files"]                           # SAVE on Track 2: the next generation
        self.assertEqual(len(again), 1)
        self.assertRegex(again[0][1], r"^\d\d_CB Parts 06-0002\.wav$")
        self.assertEqual(by_id["parts-saved-load"]["state"].get("hub_part_notes"), 3)
        self.assertEqual(by_id["parts-saved-load"]["verdict"], "ok", "a fresh rig read Track 2's and Track 3's notes back")

    def test_buddy_play_plays_the_chosen_rhythm_tracks(self):
        by_id = {s["id"]: s for s in self.steps}
        self.assertEqual(by_id["bp-pick"]["page"], "Buddy Play")
        sent = [c[3] for c in by_id["bp-keys"]["crossed"] if c[1] == "F->R"]
        for channel in (4, 5, 6):                 # tracks 4-6, one voice each
            self.assertIn(f"note on ch {channel}", sent)
        self.assertNotIn("note on ch 3", sent)
        self.assertIn("note on ch 4", [c[3] for c in by_id["bp-rhythm-keys"]["crossed"] if c[1] == "F->R"])

    def test_a_real_log_sets_beside_the_simulation(self):
        real = ("# listen-only log\n## step 2 grid-sample-kit: x\n"
                "    100 ms R->F af 70 10  Buddy Grid AF 112 kit state\n"
                "    120 ms R->F af 5f 01  Buddy Grid AF 95 Mixer tap\n"
                "    130 ms F->PC b0 07 64  CC ch 1\n")
        notes = hw.compare_logs(self.text, real)
        self.assertIn("real only: Buddy Grid AF 95 Mixer tap", notes["grid-sample-kit"])
        self.assertIn("FM-1 to the computer: CC ch 1", notes["grid-sample-kit"])
        self.assertEqual(notes["grid-boot"], "not in the real log")


class ListenPage(unittest.TestCase):
    def test_the_step_list_is_current(self):
        written = json.loads((ROOT / "web/hub-walkthrough-steps.json").read_text())
        self.assertEqual(written, hw.steps_json(),
                         "run: python tests/linked/hub_walkthrough.py --steps-json web/hub-walkthrough-steps.json")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_page_names_messages_as_the_simulation_does(self):
        corpus = [[0xAF, k, 1] for k in range(40, 128)] + [
            [0xF0, 0, 32, 41, 1, 99, 73, 0xF7], [0xF0, 125, 67, 66, 107, 1, 0xF7], [0xF0, 1, 2, 3, 0xF7],
            [0xF8], [0xFA], [0xFB], [0xFC], [0xFE], [0xAD, 1, 2], [0x90, 60, 100], [0x8E, 60, 0], [0xB3, 7, 1],
            [0xC0, 5], [0xCF, 5], [0xD2, 9], [0xE0, 0, 64], [0xA5, 24, 100]]
        script = ("import {hubLabel, logLine} from %s;\n"
                  "const c = %s; console.log(JSON.stringify({labels: c.map(hubLabel), line: logLine(1234.4, 'R->F', c[55])}));"
                  % (json.dumps((ROOT / "web/hub-log.js").as_uri()), json.dumps(corpus)))
        out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertEqual(got["labels"], [hub_label(m) for m in corpus])
        self.assertEqual(got["line"], "   1234 ms R->F af 5f 01  Buddy Grid AF 95 Mixer tap")


if __name__ == "__main__":
    unittest.main()
