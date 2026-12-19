"""Worst-case rehearsal scene, FM-1 side (ROADMAP "Next playable slices" item 4).

The native simulator holds a sample-editor waveform/trim edit while the MIDI clock runs. The phone's
Bluetooth link drops in the middle of a zoomed-peaks transfer and returns after the FM-1 has expired the
viewer. The phone's real decoder (ios/CircuitBuddyDisplay/LogicalState.c) must then hold exactly the
fresh snapshot, and that snapshot must match a run in which the link never dropped. The bridge side of
the scene (drum tails, Bass and FM lanes, note counts, work per clock) is tests/second_screen/worst-case-scene.mjs.
"""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_editor_zoom import MAX, msg, pair, peak_bytes, run_scene, scene, source_pcm
from test_fm1_mvp import HOST
from test_phone_logical import LOGICAL, ble_bytes

ROOT = Path(__file__).resolve().parents[2]
HELLO = bytes([0xF0, 0x7D, 0x46, 0x53, 0x10])
# A full logical snapshot of the editor page: header, title, knobs, markers, view, 100 peak bins
# (five 46-byte packets), transport, engine and status. test_phone_logical bounds a page at 2 KB.
SNAPSHOT_BYTES = 2000
# Fields that move with time, not with the edit: they are compared only between the two decoders
# of the same run, never across the dropped and undropped runs.
CLOCKED = {"applied", "cpu_pct", "xruns", "bar", "step", "tick", "cursor"}


def clocks(n, gap=20):
    out = []
    for _ in range(n):
        out += ["midi USB F8", f"wait {gap}"]
    return out


def worst_case(drop):
    """The editor scene with a fine trim edit under a running clock; the link drops mid-transfer."""
    base, short, fine, _ = scene()
    base = base[:base.index("wait 200") + 1]
    pcm = source_pcm()

    def reply(lo, hi):
        return msg(91, 1, 0, 3, 7, *pair(lo), *pair(hi), *peak_bytes(pcm, lo, hi))
    script = base + [reply(*short), "wait 160", "midi USB FA", *clocks(24),
                     "press PLAY", "spin K1 139", "wait 40", reply(*fine), "wait 4"]
    script += ["ble disconnect"] if drop else []
    script += clocks(48, 100)                   # ~5 s without the phone: past the FM-1's 4.5 s viewer expiry
    script += ["ble connect"] if drop else []
    script += [*clocks(4), *LOGICAL, "wait 1200"]
    return script


class WorstCaseScene(unittest.TestCase):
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

    def decode(self, data):
        return json.loads(subprocess.run([str(self.dump)], input=data, capture_output=True, check=True).stdout)

    def run_ble(self, script):
        """The phone's Bluetooth bytes and the simulator millisecond each byte left at."""
        with tempfile.TemporaryDirectory() as folder:
            log = run_scene(HOST, folder, script)
        times = []
        for line in log.splitlines():
            if line.endswith("-> BLE"):
                times += [int(line.split(":")[0].split()[0])] * len(bytes.fromhex(line.split(": ")[1].split(" ->")[0]))
        data = ble_bytes(log)
        self.assertEqual(len(data), len(times))
        return data, times

    @unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
    def test_screen_drop_mid_transfer_recovers_the_edit(self):
        dropped, times = self.run_ble(worst_case(drop=True))
        steady, steady_times = self.run_ble(worst_case(drop=False))
        self.assertGreaterEqual(dropped.count(HELLO), 2, "the phone's request after reconnect starts a new snapshot")
        before, snapshot = dropped[:dropped.rindex(HELLO)], dropped[dropped.rindex(HELLO):]
        # The link dies inside a message: keep the bytes up to the middle of the last one sent before it.
        cut = before[:before.rindex(bytes([0xF0])) + 6]
        live = self.decode(cut + snapshot)
        fresh = self.decode(snapshot)
        for key in set(fresh) - {"applied"}:
            self.assertEqual(live[key], fresh[key], f"after reconnect {key} equals a fresh snapshot")
        self.assertEqual(fresh["page"], 8)
        self.assertEqual(len(fresh["peaks"]), 100, "the snapshot resends every peak bin")
        for cmd in (0x11, 0x12, 0x13, 0x14, 0x15, 0x20, 0x24, 0x21):   # page .. status, markers, view, peaks
            self.assertIn(bytes([0xF0, 0x7D, 0x46, 0x53, cmd]), snapshot, f"the snapshot carries message {cmd:#x}")
        # Edit state: the drop changes nothing the musician set. Compare with a run that never dropped.
        reference = self.decode(steady[steady.rindex(HELLO):])
        for key in set(fresh) - CLOCKED:
            self.assertEqual(fresh[key], reference[key], f"{key} unchanged by the drop")
        self.assertNotEqual(fresh["trim"], [0, MAX], "the fine trim edit is in the snapshot")
        # Bounded work: nothing queues for the absent phone, and the return costs one page snapshot.
        self.assertLess(len(snapshot), SNAPSHOT_BYTES)
        # No catch-up replay: the return costs what an undropped request costs, give or take a STATUS packet or two.
        self.assertLessEqual(len(snapshot), len(steady[steady.rindex(HELLO):]) + 2 * 11)
        returned = times[dropped.rindex(HELLO)]
        self.assertLess(times[len(before) - 1], returned - 4500, "no Bluetooth output while the phone was gone")
        self.assertTrue(any(t < returned - 1000 and t > times[len(before) - 1] for t in steady_times),
                        "the undropped run kept sending in the same interval")


if __name__ == "__main__":
    unittest.main()
