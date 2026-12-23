"""Direct USB picker observation on the compiled FM-1 host."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_direct_rhythm as direct
from test_direct_rhythm import HOST, frame

VER = [240, 0, 32, 41, 0, 112]
PICK = [240, 0, 32, 41, 0, 96, 6]
OPEN = ["press HOME", "wait 30", "tap FX", "release HOME", "wait 60"]


def version(build):
    return frame(VER + [0]*7 + [build >> 14, build >> 7 & 127, build & 127, 64, 2])


def status(count, phase=2, mode=4, result=1):
    return frame(PICK + [phase, mode, 0, count, 0, result, 0])


def filename(index, name):
    return frame(PICK + [3, index, *name.encode().ljust(12, b"\0")])


class ModuleMap(unittest.TestCase):
    def run_host(self, steps):
        return direct.DirectRhythm().replay(HOST + steps)

    def test_7474_sparse_and_duplicate_names_only_observe(self):
        names = ["02RAIN.MOD", "08ALT.MOD", "08BLUNT.MOD", "32LAST.MOD", "STARS.MOD"]
        listing = [cmd for i, name in enumerate(names) for cmd in filename(i, name)]
        sent = self.run_host(OPEN + version(7474) + status(5) + listing + status(5) +
                             listing + status(5) + ["expect module_count 5",
                             "expect module_pad1 3", "expect module_pad2 1",
                             "expect module_pad8 2", "expect module_pad32 4",
                             "spin SELECT 7", "wait 30", "expect module_focus 7",
                             "wait 600"] + status(0, 0, 3, 0) +
                             ["expect module_count 0", "usbh unplug", "wait 80",
                              "expect module_count 0", "tap HOME", "expect module_overlay 0"])
        poll = PICK + [127, 247]
        read = [PICK + [3, i, 247] for i in range(5)]
        self.assertEqual(sent, [VER + [247], poll, *read, poll, *read, poll, poll])

    def test_lost_version_reply_retries_before_reading_picker(self):
        name = filename(0, "08BLUNT.MOD")
        poll = PICK + [127, 247]
        read = PICK + [3, 0, 247]
        # Miss the first 900 ms deadline, then allow the 500 ms retry delay.
        sent = self.run_host(OPEN + ["wait 1450", "expect module_count 0"] +
                             version(7474) + status(1) + name + status(1) +
                             name + status(1) + ["expect module_pad8 1"])
        self.assertEqual(sent, [VER + [247], VER + [247], poll, read, poll, read, poll])

    def test_old_firmware_is_not_mapped(self):
        sent = self.run_host(OPEN + version(7358) + ["expect module_count 0",
                             "wait 900", "expect module_count 0"])
        self.assertEqual(sent, [VER + [247]])

    def test_invalid_short_names_stop_listing_then_retry_with_alias(self):
        poll = PICK + [127, 247]
        read = PICK + [3, 0, 247]
        alias = filename(0, "08BASS~1.MOD")
        for bad in ("08/A.MOD", "08.A.MOD", "08*.MOD"):
            with self.subTest(name=bad):
                sent = self.run_host(OPEN + version(7474) + status(1) + filename(0, bad) +
                                     ["expect module_count 0", "wait 510"] + status(1) +
                                     alias + status(1) + alias + status(1) + ["expect module_pad8 1"])
                self.assertEqual(sent, [VER + [247], poll, read, poll, read, poll, read, poll])

    def test_closed_picker_discards_partial_names(self):
        sent = self.run_host(OPEN + version(7474) + status(2) +
                             filename(0, "02RAIN.MOD") + filename(1, "08BLUNT.MOD") +
                             status(0, 0, 3, 0) + ["expect module_count 0"] +
                             filename(1, "08BLUNT.MOD") + ["expect module_count 0"])
        self.assertEqual(sent, [VER + [247], PICK + [127, 247], PICK + [3, 0, 247],
                                PICK + [3, 1, 247], PICK + [127, 247]])

    def test_same_count_after_reopen_retires_old_names(self):
        a = filename(0, "08BLUNT.MOD")
        b = filename(0, "09PAINT.MOD")
        poll = PICK + [127, 247]
        name0 = PICK + [3, 0, 247]
        # A same-count reopen can happen entirely between two status polls.
        # The scheduled name comparison must invalidate the old pad map.
        status_passes = (["wait 510"] + status(1)) * 5
        sent = self.run_host(OPEN + version(7474) + status(1) + a + status(1) +
                             a + status(1) + ["expect module_pad8 1"] +
                             status_passes + b + ["expect module_count 0", "wait 510"] +
                             status(1) + b + status(1) + b + status(1) +
                             ["expect module_pad8 0", "expect module_pad9 1"])
        self.assertEqual(sent, [VER + [247], poll, name0, poll, name0, poll,
                                *([poll]*5), name0, poll, name0, poll, name0, poll])

    def test_blocked_status_poll_retires_map_until_fresh_listing(self):
        old = filename(0, "08BLUNT.MOD")
        new = filename(0, "09PAINT.MOD")
        poll = PICK + [127, 247]
        read = PICK + [3, 0, 247]
        # The link stays up, but two packets cannot fit a three-packet poll.
        steps = (OPEN + version(7474) + status(1) + old + status(1) +
                 old + status(1) + ["expect module_pad8 1", "usbh room 2",
                 "wait 600", "expect module_count 0", "expect module_pad8 0",
                 "usbh room -1", "wait 510"] + status(1) + new + status(1) +
                 ["expect module_count 0"] + new + status(1) +
                 ["expect module_pad8 0", "expect module_pad9 1"])
        # Only the patched hub host supports "usbh room". Keep the standard
        # host built by check_all untouched for the other replay tests.
        root = Path(__file__).resolve().parents[2]
        paths = [str(root / "tests/linked"), str(root / "tools"), *sys.path]
        with tempfile.TemporaryDirectory() as folder, patch.object(sys, "path", paths):
            from chain import build_serve_host

            host, _ = build_serve_host(folder, hub=True)
            with patch("test_chord_engine.HOST", host):
                sent = self.run_host(steps)
        self.assertEqual(sent, [VER + [247]] + [poll, read, poll, read, poll] * 2)

    def test_disconnect_clears_and_rechecks_version(self):
        a = filename(0, "08BLUNT.MOD")
        sent = self.run_host(OPEN + version(7474) + status(1) + a + status(1) +
                             a + status(1) + ["expect module_count 1",
                             "usbh unplug", "wait 80", "expect module_count 0",
                             "usbh plug Circuit_Rhythm", "wait 220"] + version(7358) +
                             ["expect module_count 0"])
        self.assertEqual(sent.count(VER + [247]), 2)

    def test_missing_card_and_folder_never_request_names(self):
        poll = PICK + [127, 247]
        sent = self.run_host(OPEN + version(7474) + status(0, result=2) +
                             ["expect module_count 0", "wait 510"] + status(0, result=3) +
                             ["expect module_count 0", "wait 510"] + status(0) +
                             ["expect module_count 0"])
        self.assertEqual(sent, [VER + [247], poll, poll, poll])
