"""Observe exact FM-1 BLE trace in the compiled host, with real Blunt lane beacons."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_direct_rhythm import HOST, PREFIX, frame, listing
from test_native_blunt import announcement
from test_phone_display import DISPLAY_TOGGLE

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.getenv("CB_DOCK_DIAG_TEST_HOST", str(ROOT / "firmware/build/host/circuitbuddy_host")))
REQ = ["midi BLE F0 7D 46", "midi BLE 53 03 F7"]
STOP = ["midi BLE F0 7D 46", "midi BLE 53 04 F7"]
LOGICAL = ["midi BLE F0 7D 46", "midi BLE 53 02 F7"]
SETTINGS = frame(PREFIX[:6] + [9, 0, 1, 2, 3, 4, 10, 6, 7, *([0]*10), 1])
BLE_SETUP = ["wait 100", *DISPLAY_TOGGLE, "wait 1600", "ble connect"]


def run(script):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "script.txt"
        p.write_text("\n".join(script)+"\n")
        result = subprocess.run([str(BIN), str(p), tmp], cwd=tmp, check=True, capture_output=True, text=True)
        return (Path(tmp) / "midi_out.txt").read_text(), result.stdout


def frames(log):
    data = b"".join(bytes.fromhex(line.split(": ")[1].split(" ->")[0])
                    for line in log.splitlines() if line.endswith("-> BLE"))
    return re.findall(b"\xf0\x7d\x46\x53\x36([\x00-\x7f]*)\xf7", data)


def events(log):
    result=[]
    for p in frames(log):
        count = p[6]
        assert count<=4 and len(p)==7+10*count
        for i in range(count):
            q=p[7+10*i:17+10*i]
            ms=sum(q[j]<<(7*j) for j in range(5))
            value=[q[7+j] + (128 if q[6] & (1<<j) else 0) for j in range(3)]
            result.append((ms,q[5],*value))
    return result


def outbound(log):
    return [line.split(": ")[1].split(" ->")[0] for line in log.splitlines() if line.endswith("-> USBH")]


class DockDiagnostics(unittest.TestCase):
    def test_real_lane_beacon_read_and_notes_without_writes(self):
        beacon, _, close = announcement((5, 7, 8))
        actions = [*HOST, beacon, "wait 85", *SETTINGS, *listing(5, 80, "80_Blunt.wav"),
                   "wait 350", beacon, "key 7 down", "wait 120", beacon,
                   "key 7 up", "wait 220", *REQ, "wait 250", close, "wait 120",
                   "usbh midi FA 00 00", "wait 30", "usbh midi FC 00 00", "wait 400"]
        log, _ = run([*BLE_SETUP,*REQ,"wait 100",*actions])
        items = events(log)
        self.assertTrue(items, "opt-in diagnostics must reach BLE")
        self.assertTrue(any(k==1 and a==0xab and b==125 and c==80 for _,k,a,b,c in items),items)
        self.assertTrue(any(k==10 and a==64 and b==1 for _,k,a,b,c in items),items)
        self.assertTrue(any(k==11 and a==4 for _,k,a,b,c in items),items)
        self.assertTrue(any(k==5 and a==208 and c&3==2 for _,k,a,b,c in items),items)
        self.assertTrue(any(k==2 and a&0xf0==0x90 for _,k,a,b,c in items),items)
        self.assertTrue(any(k==1 and a==0xfc for _,k,a,b,c in items),items)
        self.assertNotIn("03 02", " ".join(outbound(log))) # no project/sample write chunks in this fixture
        # The trace must never affect the USB host stream. Keep timing and
        # musical gestures identical, but use ordinary display keepalives.
        quiet=[line.replace("53 03 F7","53 02 F7") for line in actions]
        control,_=run([*BLE_SETUP,*LOGICAL,"wait 100",*quiet])
        self.assertFalse(frames(control))
        self.assertEqual(outbound(log),outbound(control))

    def test_refusal_and_lease_expiry(self):
        beacon,_,_=announcement((6,))
        # Native file service explicitly refuses BEGIN. Then expire the
        # diagnostic lease while regular logical display keepalive persists.
        actions=[*HOST,beacon,"wait 85",*SETTINGS,*frame(PREFIX+[5]+[0]*11+[3]),
                 "wait 350",*REQ,"wait 2300",*LOGICAL,"wait 2400",*LOGICAL,
                 "usbh midi FA 00 00","wait 100","usbh midi FC 00 00","wait 100"]
        log,_=run([*BLE_SETUP,*REQ,"wait 100",*actions])
        items=events(log)
        self.assertTrue(any(k==11 and a==5 and b==3 for _,k,a,b,c in items),items)
        self.assertTrue(any(k==9 and b==2 for _,k,a,b,c in items),items)
        self.assertFalse(any(k==1 and a==0xfa for _,k,a,b,c in items),items)
        self.assertFalse(any(k==1 and a==0xfc for _,k,a,b,c in items),items)

    def test_stop_and_new_session_discard_old_events(self):
        log,_=run([*BLE_SETUP,*REQ,"wait 100",*HOST,"wait 100",*STOP,
                   "usbh midi FA 00 00","wait 100","usbh midi FC 00 00","wait 100",
                   *REQ,"wait 200","usbh midi CF 05 00","wait 300"])
        bodies=frames(log)
        sessions={p[0]+128*p[1] for p in bodies}
        self.assertEqual(len(sessions),2)
        self.assertFalse(any(k==1 and a in (250,252) for _,k,a,b,c in events(log)))
        self.assertTrue(any(k==1 and a==207 and b==5 for _,k,a,b,c in events(log)))
