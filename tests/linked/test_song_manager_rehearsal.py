"""Join Song Manager contracts using compiled-hub Parts and WAV artifacts.

Native project bytes are explicit synthetic RUSE fixtures, not live native
SAVE acknowledgements. All file writes go to a temporary rehearsal folder.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_resample_sequence as hub_fixture
from chain import build_serve_host
from hub_walkthrough import CARD
from rhythm_card import project

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).with_name("song-manager-rehearsal-harness.mjs")
TITLE = r'''
#include <stdio.h>
#include <assert.h>
#include "song-name-editor.h"
int main(void) {
    struct song_name_editor edit={0};
    struct song_name_proposal out;
    assert(song_name_begin(&edit,1,SONG_NAME_SAVE_AS,"Song ",5)==SONG_NAME_OK);
    assert(song_name_browse(&edit,1,-1)==SONG_NAME_OK);
    assert(song_name_insert_selected(&edit,1)==SONG_NAME_OK);
    assert(song_name_insert(&edit,1,'1')==SONG_NAME_OK);
    assert(song_name_confirm(&edit,1)==SONG_NAME_OK);
    assert(song_name_take(&edit,1,&out)==SONG_NAME_OK && out.new_id);
    puts(out.text);
    return 0;
}
'''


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

    def test_linked_song_contract_and_cold_rebuild(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            name_c = root / "title.c"
            name_binary = root / "title"
            name_c.write_text(TITLE)
            build = subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                                    "-I", str(ROOT / "firmware"), str(name_c), "-o", str(name_binary)],
                                   capture_output=True, text=True, check=False)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            title = subprocess.check_output([str(name_binary)], text=True).strip()
            self.assertEqual(title, "Song Z1")

            a, take_a, _ = self.save_bound_take()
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


if __name__ == "__main__":
    unittest.main()
