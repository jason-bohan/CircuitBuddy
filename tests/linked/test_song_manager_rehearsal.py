"""Join Song Manager contracts using compiled-hub Parts and WAV artifacts.

Native project bytes are explicit synthetic RUSE fixtures, not live native
SAVE acknowledgements. All file writes go to a temporary rehearsal folder.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_resample_sequence as hub_fixture
from chain import Chain, build_serve_host
from hub_walkthrough import CARD
from rhythm_card import project

SCRIPT = Path(__file__).with_name("song-manager-rehearsal-harness.mjs")


class SongManagerRehearsal(unittest.TestCase):
    rig = hub_fixture.HubResampleSequence.rig
    capture = hub_fixture.HubResampleSequence.capture
    ticks = staticmethod(hub_fixture.HubResampleSequence.ticks)
    save_bound_take = hub_fixture.HubResampleSequence.save_bound_take

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def stage(self, root, name, c, take_slot, native):
        pcm = root / "source" / name
        pcm.mkdir(parents=True)
        slot, filename, verified = c.card.written[-1]
        self.assertTrue(verified)
        self.assertIn("CB Parts", filename)
        self.assertEqual(c.card.samples[slot][0], filename)
        (pcm / filename).write_bytes(c.card.samples[slot][1])
        take_name, take_bytes = c.card.samples[take_slot]
        self.assertIn("CB Take", take_name)
        (pcm / take_name).write_bytes(take_bytes)
        for drum_slot in (0, 1):
            drum_name, drum_bytes = c.card.samples[drum_slot]
            (pcm / f"{drum_slot:02d}_{drum_name}").write_bytes(drum_bytes)
        # The stand-in's synthetic RUSE header omits the version word. Mark
        # only this disposable copied fixture as v1 for the strict byte observer;
        # this is NOT a native SAVE produced by physical Rhythm firmware.
        fixture = bytearray(native)
        fixture[8:12] = (1).to_bytes(4, "little")
        (pcm / "05_Rehearsal.ncs").write_bytes(fixture)

    def cold_recall_export(self, recovered):
        # A fresh compiled FM-1 / shipped Grid with no preloaded card files.
        # Supply only the recovered tree, then wait for the actual module
        # applied-project parity; no synthetic PC or live hardware access.
        # Wire pack zero is the internal pack, where Parts files are
        # intentionally refused. The independently expected fixture is SD 7.
        card = Chain(self.host, {}, pack=7, hub=True, hub_project=False)
        self.addCleanup(card.close)
        native, = (recovered / "Sessions").glob("*.ncs")
        slot = int(native.name.split("_", 1)[0])
        card.card.projects = {slot: ("Recovered", native.read_bytes())}
        card.card.samples = {int(f.name.split("_", 1)[0]): (f.name, f.read_bytes())
                             for f in (recovered / "PCM").glob("*.wav")}
        card.pump(1500)
        self.assertEqual(card.fm1_value("direct_project"), 0)
        card.rhythm.apply_project(slot)
        card.pump(1200)
        self.assertEqual(card.fm1_value("direct_project"), slot+1)
        card.rhythm_tap(8); card.rhythm_tap(2); card.pump(5000)
        self.assertEqual(card.fm1_value("track_kind3"), 3,
                         f"slot {slot} reads {card.card.reads} files {list(card.card.samples)} "
                         f"job {card.fm1_value('direct_job')} project {card.fm1_value('direct_project')} "
                         f"last messages {card.hub_log[-12:]}")
        self.assertEqual(card.fm1_value("hub_part_notes"), 1)
        self.assertGreater(card.fm1_value("take_pcm_peak"), 100)
        self.assertEqual(card.fm1_value("take_playing"), 0)
        for file in (recovered / "PCM").glob("*.wav"):
            if "CB Parts" in file.name or "CB Take" in file.name:
                self.assertIn((5, 7, int(file.name.split("_", 1)[0])), card.card.reads)
        self.assertEqual(card.card.writes, [])
        return card.fm1_value("take_frames"), card.fm1_value("take_pcm_hash")

    def name_on_hub(self):
        # Keep naming isolated from the rigs that opt in to simulated writes.
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.pump(1800)
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SAVE")
        c.pump(40)
        c.fm1_buttons()
        c.pump(100)
        self.assertEqual(c.fm1_value("song_open"), 1)
        c.fm1_turn("K3", 2)  # Save As
        c.rhythm_press(14)
        c.rhythm_tap(25)
        c.rhythm_press(14, False)
        c.pump(140)
        self.assertEqual(c.fm1_value("song_grid"), 1)

        def type_pad(pad):
            c.rhythm_pad(pad)
            c.pump(40)
            self.assertEqual(c.fm1_value("song_pad"), pad + 1)
            c.rhythm_pad(pad, 0)
            c.pump(40)
            self.assertEqual(c.fm1_value("song_pad"), 0)

        for pad in (9, 26, 24, 21, 12, 30, 26):  # S, Shift, o n g, Space, Shift
            type_pad(pad)
        c.fm1_turn("SELECT", -1)  # wrap A to Z
        c.fm1_tap("SEL")
        type_pad(27)  # 123
        type_pad(0)   # 1
        c.rhythm_tap(25)
        c.pump(100)
        self.assertEqual(c.fm1_value("song_grid"), 0)
        self.assertEqual(c.fm1_value("song_open"), 1)
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("song_open"), 0)
        self.assertEqual(c.fm1_value("song_intent"), 2)
        self.assertEqual(c.fm1_value("song_copy"), 1)
        self.assertEqual(c.card.writes, [])
        self.assertFalse(c.rhythm.notes)
        length = c.fm1_value("song_draft_length")
        return bytes(c.fm1_value(f"song_byte_{i}") for i in range(length)).decode("utf-8")

    def test_linked_song_contract_and_cold_rebuild(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            title = self.name_on_hub()
            self.assertEqual(title, "Song Z1")

            a, take_a, frames_a = self.save_bound_take()
            native_a = a.card.projects[5][1]
            self.stage(root, "a1", a, take_a, native_a)
            # Same song's second actual hub Parts generation, bound to a new take.
            a.rhythm_tap(8)
            self.capture(a, key=5, duration=190)
            a.fm1_tap("SAVE"); a.pump(700)
            a.fm1_tap("SAVE"); a.pump(5000)
            take_a2, _, verified = a.card.written[-1]
            self.assertTrue(verified)
            self.assertNotEqual(take_a2, take_a)
            a.rhythm_tap(9); a.pump(150)
            a.fm1_tap("SAVE"); a.pump(3500)
            self.stage(root, "a2", a, take_a2, project("Revised native fixture", CARD["slots"], volumes=[77]*8))

            b, take_b, _ = self.save_bound_take()
            self.stage(root, "b1", b, take_b, project("Second native fixture", [1, 0, 1, 0, 1, 0, 1, 0]))

            def run(mode):
                result = subprocess.run(["node", str(SCRIPT), mode, str(root), title],
                                        capture_output=True, text=True, timeout=30, check=False)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            self.assertIn("publication rehearsal passed", run("save"))
            catalog = root / "catalog"
            self.assertTrue((catalog / "a1.manifest.json").is_file())
            self.assertTrue((catalog / "a1.commit.json").is_file())
            self.assertTrue((catalog / "b1.commit.json").is_file())
            self.assertTrue((catalog / "a2.manifest.json").is_file())
            self.assertFalse((catalog / "a2.commit.json").exists())
            # New Node process, no in-memory gate/index from the writer remains.
            self.assertIn("cold publication, named browser and selection rehearsal passed", run("cold"))
            recovered = root / "recovered-a1"
            # The export contains all of A1's exact dependencies, not only
            # native bytes. No old working hub memory or fallback samples.
            exported = {f.name: f.read_bytes() for folder in ("Sessions", "PCM")
                        for f in (recovered / folder).iterdir()}
            original = {f.name: f.read_bytes() for f in (root / "source" / "a1").iterdir()}
            self.assertEqual(exported, original)
            self.assertNotEqual((root / "interrupted-a2" / "05_Rehearsal.ncs").read_bytes(),
                                exported["05_Rehearsal.ncs"])
            recalled_frames, recalled_hash = self.cold_recall_export(recovered)
            self.assertLessEqual(abs(recalled_frames-frames_a), 2)
            self.assertNotEqual(recalled_hash, 0)
            # A separate fresh control boots from the pre-overwrite source;
            # compare the actual converted FM-1 PCM, not only the WAV hash.
            self.assertEqual((recalled_frames, recalled_hash),
                             self.cold_recall_export(root / "retained-source"))


if __name__ == "__main__":
    unittest.main()
