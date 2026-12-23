"""Buddy Play's five pages on the actual sender/decoder and native drawing scene."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "ios/CircuitBuddyDisplay"


def frame(command, *payload):
    return bytes([240, 125, 70, 83, command, *payload, 247])


class BuddySecondScreen(unittest.TestCase):
    def test_sender_and_decoder(self):
        includes = ["platform/fm1-base/" + part for part in ("device", "include", "lib")]
        includes += ["firmware", "firmware/build/gen", str(APP)]
        with tempfile.TemporaryDirectory() as tmp:
            binary=Path(tmp)/"buddy-sender"
            subprocess.run(["cc","-std=c11","-DPLAT_HOST","-ffunction-sections","-fdata-sections",
                            "-Wl,--gc-sections", *["-I"+i for i in includes],
                            "tests/firmware/logical_buddy_screen.c",str(APP/"LogicalState.c"),"-lm","-o",str(binary)],
                           cwd=ROOT,check=True)
            subprocess.run([str(binary)],check=True)

    def test_host_mode_and_ble_presets_follow_real_panel_turns(self):
        from test_native_blunt import run, open_blunt, listing, pack_listing
        from test_phone_display import DISPLAY_TOGGLE
        from test_phone_logical import ble_bytes
        heartbeat="usbh pkt 0aab7c38"
        base=open_blunt(heartbeat,"unused")[:-len(listing(5,80,"unused"))]
        names=pack_listing([(80,"80_Blunt.wav"),(81,"81_Foam Glass.wav")])
        request=["midi BLE F0 7D 46","midi BLE 53 02 F7"]
        script=["wait 100",*DISPLAY_TOGGLE,"wait 1600","ble connect",*base,*names,
                "wait 60",heartbeat,*request,"wait 100","spin K1 -20","wait 100",heartbeat,
                "spin SELECT 3","wait 80","spin K1 2","wait 80","spin K2 7","wait 80",heartbeat,
                "key 7 down","wait 120",heartbeat,"key 7 up","wait 60",heartbeat,
                "spin PRESET 1","wait 160",heartbeat,"spin PRESET -1","wait 200",heartbeat,
                "expect direct_connected 1","expect cb_page 18"]
        out,_,midi=run(script)
        self.assertEqual(out.returncode,0,out.stdout+out.stderr)
        wire=ble_bytes(midi)
        frames=[x.split(bytes([247]),1)[0] for x in wire.split(bytes([240,125,70,83]))[1:]]
        packets=[x[1:] for x in frames if x and x[0]==0x35]
        self.assertTrue(packets,"Buddy Play state must reach BLE while Rhythm is USB hosted")
        self.assertTrue(any(p[2]==27 and p[12]==107 for p in packets),packets)
        self.assertTrue(any(p[2]==28 and p[12]==127 for p in packets),packets)
        self.assertEqual(packets[-1][2],27)
        self.assertEqual(packets[-1][12],107)
        self.assertEqual(packets[-1][24:26],bytes([66,7]))
        self.assertTrue(any(2 in p[32:40] and 60 in p[40:48] for p in packets),packets)
        self.assertTrue(any(x[0]==18 and b"Blunt" in x for x in frames))
        self.assertTrue(any(x[0]==18 and b"Foam Glass" in x for x in frames))

    def test_native_scene_and_revision(self):
        hello=frame(16,1,0)
        page=lambda revision: frame(17,18,0,9,revision,0)
        title=frame(18,0,*b"Blunt")
        knobs=[81,12,1,4,0,38,127,38,15,20,1,100,95,89,127,0,127,0,127,63]
        payload=[1,0,27,3,12,3,4,12,61,5,56,0,*knobs,0,0,0,2,3,1,0,0,0,0,0,60,64,0,0,0]
        with tempfile.TemporaryDirectory() as tmp:
            binary=Path(tmp)/"buddy-scene"
            subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-I",str(APP),
                            *map(str,APP.glob("*.c")), "tests/firmware/iphone_scene_dump.c","-lm","-o",str(binary)],
                           cwd=ROOT,check=True)
            def draw(data):
                return subprocess.check_output([binary],input=data).decode()
            stream=hello+page(1)+title+frame(0x35,*payload)
            scene=draw(stream)
            self.assertIn("Loop · Poly · Pad · Pack 5",scene)
            for label in ["BUDDY PLAY","Blunt","Cutoff","Resonance","Filter Env","Bloom","Attack","Decay","Sustain",
                          "Release","Reverb","Delay","Compressor","Output","Pitch","Mod","Stereo Pairs","Voices",
                          "Chorus","Cassette","Spinner","Freeze","C4","E4 · Tail","Free"]:
                self.assertIn(" "+label+"\n",scene)
            self.assertIn("Waiting for Buddy Play state",draw(stream+page(2)+frame(0x35,*payload)))
            self.assertEqual(scene,draw(stream+frame(0x35,*payload[:-1])))
            self.assertNotIn("Stereo Pairs",draw(stream+frame(17,0,2,2,2,0)))
            pending=payload.copy()
            pending[5]=0
            waiting=draw(stream+frame(0x35,*pending))
            self.assertIn("Finding preset on Rhythm",waiting)
            self.assertNotIn("Stereo Pairs",waiting)
            self.assertNotIn("One-shot",waiting)


class BuddyCategories(unittest.TestCase):
    """The receivers name a preset's Play category from its index (no FM-1 bytes)."""

    def table(self):
        import re
        source=(ROOT/"web/logical-state.js").read_text()
        rows=re.search(r"BUDDY_CATEGORIES = \[(.*?)\];",source).group(1)
        return [(name,int(first)) for name,first in re.findall(r'\["(\w+)", (\d+)\]',rows)]

    def test_categories_follow_the_alias_order(self):
        import sys
        sys.path.insert(0,str(ROOT/"tools"))
        import play_presets
        sources=list(play_presets.ALIASES)
        self.assertEqual(len(sources),81)
        # catalog() lists Play's presets category by category, each alphabetical, so a
        # category starts exactly where the source names stop rising.
        starts=[0]+[i for i in range(1,81) if sources[i].lower()<sources[i-1].lower()]
        table=self.table()
        self.assertEqual([first for _,first in table],starts)
        self.assertEqual([name for name,_ in table],["Lead","Bass","Pad","Keys","SFX","Kits"])
        names=list(play_presets.ALIASES.values())
        self.assertTrue(all(play_presets.VOICING.get(n) is None for n in names[71:]),"Kits have no voicing")
        self.assertTrue(all(n in play_presets.VOICING for n in names[:71]))

    def test_native_matches_browser(self):
        native=(APP/"LogicalState.c").read_text()
        for name,first in self.table():
            self.assertIn('{"%s",%d}'%(name,first),native)
