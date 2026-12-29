# SPDX-License-Identifier: MPL-2.0
"""Offline dock parser checks. The version example was captured in Renode."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import dock_usb_capture as capture


def phase(start, end, *rows):
    return {"start_ms": start, "end_ms": end, "usb": list(rows)}


def received(ms, data):
    return ["<", ms, 129, "DATA", data]


def sent(ms, data):
    return [">", ms, 1, "DATA", data]


class USBReader(unittest.TestCase):
    def test_recorded_guest_exchange_uses_usb_once_and_keeps_clock_order(self):
        source = ROOT / "docs/evidence/rhythm-7474/version-capture.json"
        document = json.loads(source.read_text(encoding="utf-8"))
        query, reply = document["frames"]
        self.assertEqual(capture.usb_messages(document), [
            (420, "R->F", [248]), (420, "F->R", list(bytes.fromhex(query[2]))),
            (425, "R->F", [248]), (430, "R->F", list(bytes.fromhex(reply[2]))),
        ])

    def test_independent_directions_join_across_phases(self):
        doc = {"phases": [
            phase(2, 5, sent(3, "04f00020"), received(4, "04f07d020ff80000")),
            phase(5, 6, sent(5, "042901630603f700"), received(6, "05f700000ccf0700")),
            phase(6, 9, received(9, "0ffa000009903c5f08803c000ffc0000")),
        ]}
        self.assertEqual(capture.usb_messages(doc), [
            (4, "R->F", [248]), (5, "F->R", [240, 0, 32, 41, 1, 99, 3, 247]),
            (6, "R->F", [240, 125, 2, 247]), (6, "R->F", [207, 7]),
            (9, "R->F", [250]), (9, "R->F", [144, 60, 95]),
            (9, "R->F", [128, 60, 0]), (9, "R->F", [252]),
        ])

    def test_incomplete_observations_do_not_release_an_earlier_valid_message(self):
        valid = received(2, "0ffc0000")
        for doc in [
            {"usb": [valid], "partial": True},
            {"usb": [valid], "status": "timeout"},
            {"usb": [valid], "dropped": 1},
            {"phases": [dict(phase(0, 3, valid), overflow=True)]},
            {"phases": [phase(0, 3, valid), phase(4, 5)]},
            {"phases": [phase(0, 3, valid), phase(2, 4)]},
            {"phases": [phase(0, 1, valid)]},
            {"usb": [valid], "phases": []},
            {"usb": [valid, received(3, "04f00020")]},
            {"usb": [valid, received(3, "04f0002009904000")]},
        ]:
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                capture.usb_messages(doc)

    def test_invalid_rows_and_private_bytes_never_appear_in_errors(self):
        for row in [
            received(2, "private-name"), received(2, "0900"), received(2, "09903cff"),
            received(2, "0ff00000"), received(2, "05f70000"), received(2, "04f0ff00"),
            received(2, "079000f7"), received(2, "0c900100"), sent(0, "0ffc0000"),
            received(True, "0ffa0000"), [">", 2, 129, "DATA", "0ffa0000"],
            ["<", 2, 129, "SETUP", "0ffa0000"], ["private-name"], None,
        ]:
            with self.subTest(row=row), self.assertRaises(ValueError) as context:
                capture.usb_messages({"usb": [received(1, "0ffa0000"), row]})
            self.assertNotIn("private-name", str(context.exception))

    def test_empty_and_over_budget_captures_are_rejected(self):
        for payload in ([], [received(0, "1ffa000000000000")], [received(0, "0ffa0000" * 1025)]):
            with self.assertRaises(ValueError):
                capture.usb_messages({"usb": payload})
        with patch.object(capture, "MAX_PACKETS", 1), self.assertRaises(ValueError):
            capture.usb_messages({"usb": [received(0, "0ffa00000ffc0000")]})
        with patch.object(capture, "MAX_ROWS", 1), self.assertRaises(ValueError):
            capture.usb_messages({"usb": [received(0, "0ffa0000"), sent(1, "0ffc0000")]})
