"""The FM-1's logical second screen, end to end: the native simulator answers the
phone's F0 7D 46 53 02 F7, and its Bluetooth output goes through the iPhone app's
real decoder (ios/CircuitBuddyDisplay/LogicalState.c). docs/SECOND_SCREEN.md."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_fm1_mvp import HOST
from test_phone_display import DISPLAY_TOGGLE

ROOT = Path(__file__).resolve().parents[2]
CB_DRUM, CB_ROLL = 8, 10
LOGICAL = ["midi BLE F0 7D 46", "midi BLE 53 02 F7"]


def ble_bytes(log):
    out = bytearray()
    for line in log.splitlines():
        if line.endswith("-> BLE"):
            out += bytes.fromhex(line.split(": ")[1].split(" ->")[0])
    return bytes(out)


class PhoneLogical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dump = Path(cls.tmp.name) / "dump"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "ios/CircuitBuddyDisplay"),
                        str(ROOT / "ios/CircuitBuddyDisplay/LogicalState.c"), str(ROOT / "tests/firmware/logical_state_dump.c"),
                        "-o", str(cls.dump)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_host(self, script):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.txt"
            path.write_text("\n".join(script))
            subprocess.run([str(HOST), str(path), tmp], cwd=tmp, check=True, capture_output=True)
            data = ble_bytes((Path(tmp) / "midi_out.txt").read_text())
        state = json.loads(subprocess.run([str(self.dump)], input=data, capture_output=True, check=True).stdout)
        return data, state

    def test_usb_logical_session_and_independent_ble_keepalive(self):
        request="sysex f0 7d 46 53 02 f7"
        raw_usb=["midi USB F0 7D 46","midi USB 53 02 F7"]
        hello=bytes([240,125,70,83,16])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"usb.txt"
            path.write_text("\n".join(["wait 100",request,"wait 200",*raw_usb,"wait 100",
                *DISPLAY_TOGGLE,"wait 1600","ble connect",*LOGICAL,"wait 2100",*LOGICAL,"wait 2100",
                *LOGICAL,"wait 500",*raw_usb,"wait 200"]))
            subprocess.run([str(HOST),str(path),tmp],cwd=tmp,check=True,capture_output=True)
            lines=(Path(tmp)/"midi_out.txt").read_text().splitlines()
        def packets(port):
            return b"".join(bytes.fromhex(line.split(": ")[1].split(" ->")[0])
                            for line in lines if line.endswith("-> "+port))
        usb,ble=packets("USB"),packets("BLE")
        self.assertEqual(usb.count(hello),3)  # first open, quick reopen and resubscribe after expiry
        self.assertEqual(ble.count(hello),1)
        self.assertIn(hello,b"".join(bytes.fromhex(line.split(": ")[1].split(" ->")[0])
                                    for line in lines if line.endswith("-> USB") and int(line.split(" ")[0])<500))
        for stream in (usb,ble):
            state=json.loads(subprocess.run([str(self.dump)],input=stream,capture_output=True,check=True).stdout)
            self.assertTrue(state["logical"])
            self.assertEqual(state["page"],0)

    def test_rack_from_bridge_reaches_phone_decoder(self):
        rack=[1,2,1,2,8,2,0,0,0,4,4,1]+[0]*12
        packet="sysex "+bytes([240,125,67,66,87,*rack,247]).hex(" ")
        data,st=self.run_host(["wait 100",packet,*DISPLAY_TOGGLE,"wait 1600","ble connect",*LOGICAL,
                               "wait 200",packet,"wait 200"])
        self.assertEqual(st["rack"],[rack[i:i+3] for i in range(0,24,3)])
        self.assertEqual(data.count(bytes([240,125,70,83,49])),1)

    def test_drum_page_title_and_peaks_without_pixels(self):
        drum = [240, 125, 67, 66, 52, 0, 2, 0, 127, 4, *b"Kick", *([32, 96] * 100), 5, 247]
        data, st = self.run_host(["wait 100", "sysex " + bytes(drum).hex(" "), "wait 100",
                                  *DISPLAY_TOGGLE, "wait 1600", "ble connect", *LOGICAL, "wait 1200"])
        self.assertTrue(st["logical"])
        self.assertEqual(st["page"], CB_DRUM)
        self.assertEqual(st["title"], "Kick")
        self.assertEqual(len(st["peaks"]), 100)
        self.assertEqual(st["peaks"][0], [32, 96])
        self.assertNotIn(bytes([0xF0, 0x7D, 0x46, 0x53, 0x01]), data)  # no pixel rows once logical
        self.assertLess(len(data), 2000)  # a whole page in under 2 KB, against ~115 KB of pixels
        self.assertIn(bytes([0xF0, 0x7D, 0x46, 0x53, 0x15]), data)  # STATUS: load for the bench

    def test_independent_snapshots_with_packet_backpressure(self):
        inc = ["platform/fm1-base/" + d for d in ("device", "include", "lib")]
        binary = Path(self.tmp.name) / "pressure"
        subprocess.run(["cc", "-std=c11", "-DPLAT_HOST", "-ffunction-sections", "-fdata-sections",
                        "-Wl,--gc-sections", *["-I"+d for d in inc + ["firmware", "firmware/build/gen", "ios/CircuitBuddyDisplay"]],
                        "tests/firmware/logical_pressure.c", "ios/CircuitBuddyDisplay/LogicalState.c", "-lm", "-o", str(binary)], cwd=ROOT, check=True)
        subprocess.run([str(binary)], check=True)

    def test_all_eight_kit_pads_on_first_visit_and_after_remap(self):
        def wire(*p): return "sysex "+bytes([240,125,67,66,*p,247]).hex(" ")
        def kit(names):
            return wire(59,0,*(v for name in names for v in (len(name),*name.encode())))
        names=["Kick","Snare","Tom","Hat closed","Hat open","Clap","Rim","Crash"]
        script=["wait 100",wire(5,1,1,1,1,1,1),kit(names),wire(94,*b"Buddy Backbeat"),*DISPLAY_TOGGLE,"wait 1600","ble connect",*LOGICAL,"wait 100"]
        for pad in range(8):
            script += ["expect_sysex "+bytes([240,125,67,66,92,1,0,pad,247]).hex(" "),
                       wire(93,1,0,pad,*([pad,127-pad]*16)),"wait 80"]
        script += [wire(61,7,0,1),"wait 100",kit(["Other"]+names[1:]),"wait 80",
                   wire(93,1,0,0,*([0,127]*16)),wire(93,2,0,0,*([70,10]*16)),
                   wire(93,2,0,0,*([22,99]*16)),"wait 80",wire(63,4,3,*range(8)),
                   "wait 4600",LOGICAL[0],"wait 20",LOGICAL[1],"wait 160"]
        data,state=self.run_host(script)
        self.assertIn(bytes([240,125,70,83,18,0])+b"Buddy Backbeat"+bytes([247]),data)
        self.assertEqual(state["title"],"")  # replacement map without a project name
        self.assertEqual(state["kit_selected"],2)
        prefix=bytes([240,125,70,83])
        packets=[part.split(bytes([247]),1)[0] for part in data.split(prefix)[1:]]
        name_packets=[p for p in packets if p[0]==0x34]
        self.assertEqual([p[2:].decode() for p in name_packets],names+(["Other"]+names[1:])*2)
        waves=[p for p in packets if p[0]==0x33]
        self.assertEqual(waves,[bytes([0x33,i]+[i,127-i]*16) for i in range(8)]+[bytes([0x33,0]+[22,99]*16)]*2)

    def test_roll_notes_and_playhead(self):
        def event(k, v):
            return f"midi USB AD {k:02X} {v:02X}"
        notes = [(0, 0)] * 16
        notes[2], notes[10] = (60, 24), (72, 6)
        script = ["wait 100", event(100, 1)]
        for step, (pitch, gate) in enumerate(notes):
            script += [event(step * 2, pitch), event(step * 2 + 1, gate)]
        script += [event(101, 1), event(102, 0), *DISPLAY_TOGGLE, "wait 1600", "ble connect", *LOGICAL, "wait 1400",
                   event(102, 7), "wait 300"]
        data, st = self.run_host(script)
        self.assertTrue(st["logical"])
        self.assertEqual(st["page"], CB_ROLL)
        self.assertNotIn(bytes([240,125,70,83,1]), data)
        found = {(n[0] % 96, n[2]): n[1] for n in st["notes"]}
        self.assertEqual(found.get((12, 60)), 24)  # step 3: pitch 60, a four-step gate
        self.assertEqual(found.get((60, 72)), 6)   # step 11: pitch 72, one step
        self.assertEqual(st["step"], 7)
        self.assertIsNotNone(st["synth"])          # ENGINE: the WTS settings for the phone's own drawing
        self.assertLessEqual(st["synth"]["chorus"], 3)            # the playhead followed the move


if __name__ == "__main__":
    unittest.main()
