"""Replay a shipped Thumb gesture through the bridge into compiled FM-1 code."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from native_grid import NativeGrid
from song_simulator import new_backbeat

HOST = ROOT / "firmware/build/host/circuitbuddy_host"
BRIDGE = """
import {readFileSync} from "node:fs";
import {engineSlots} from "./web/engine-slots.js";
import {blankPhrase} from "./web/jacquard-take.js";
const {focus, gesture} = JSON.parse(readFileSync(0,"utf8"));
const sent=[], store=new Map();
const rack=engineSlots({
  fm:{send:bytes=>sent.push(bytes)},
  kit:{binding:()=>({pack:0,project:0}),showKit:()=>{}},
  storage:{getItem:key=>store.get(key),setItem:(key,value)=>store.set(key,value)},
  report:()=>{}
});
rack.restore([null,null,{type:4,patch:[62,38,1,0],phrase:blankPhrase()},{type:2,phrase:blankPhrase()}]);
const receive=word=>rack.receiveCR([word&255,(word>>>8)&255,word>>>16]);
focus.forEach(receive);
sent.length=0;gesture.forEach(receive);
const active=sent.splice(0);
rack.receiveCR([175,119,11]); // a different engine is now focused
sent.length=0;gesture.forEach(receive);
console.log(JSON.stringify({active, stale:sent}));
"""


@unittest.skipUnless(HOST.is_file() and shutil.which("node") and importlib.util.find_spec("unicorn"),
                     "Build the FM-1 host and install Node and Unicorn")
class BuddyGridBassArp(unittest.TestCase):
    def test_thumb_chord_opens_focused_native_bass_without_changing_mode(self):
        grid = NativeGrid(new_backbeat(), 1)

        def edge(index, value):
            return grid.apply(dict(kind="panel", group=2, index=index, value=value))["midi"]

        edge(8, 1)  # Sample
        edge(8, 0)
        focus = edge(2, 1) + edge(2, 0)  # Buddy Track 3 / assigned Bass
        self.assertIn(0x0a77af, focus)
        gesture = edge(14, 1) + edge(9, 1) + edge(9, 0) + edge(14, 0)
        self.assertEqual([word for word in gesture if (word & 0xffff) in (0x5caf, 0x5faf)],
                         [0x025caf])

        replay = subprocess.run(
            ["node", "--input-type=module", "-e", BRIDGE], cwd=ROOT,
            input=json.dumps(dict(focus=focus, gesture=gesture)), text=True,
            capture_output=True, check=True, timeout=15,
        )
        result = json.loads(replay.stdout.splitlines()[-1])
        self.assertEqual(result["active"], [[240, 125, 67, 66, 109, 2, 247]])
        self.assertEqual(result["stale"], [])
        open_arp = "sysex " + bytes(result["active"][0]).hex(" ")
        commands = [
            "wait 100",
            "sysex f0 7d 43 42 4a 02 04 f7",
            "sysex f0 7d 43 42 41 02 04 f7",
            "expect cb_page 13",
            "expect cb_arp_mode 0",
            "expect cb_arp_open 0",
            open_arp,
            "expect cb_arp_open 1",
            "expect cb_arp_mode 0",
            open_arp,
            "expect cb_arp_open 1",
            "spin SELECT 1",
            "expect cb_arp_mode 1",
            "tap HOME",
            "expect cb_arp_open 0",
            "sysex f0 7d 43 42 41 03 02 f7",
            open_arp,
            "expect cb_arp_open 0",
            "expect cb_arp_mode 0",
            "sysex f0 7d 43 42 41 02 04 f7",
            "expect cb_arp_mode 1",
            "expect xruns 0",
        ]
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, "arp.txt")
            script.write_text("\n".join(commands) + "\n")
            output = subprocess.run([str(HOST), str(script), folder], cwd=folder,
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(output.returncode, 0, output.stdout + output.stderr)
