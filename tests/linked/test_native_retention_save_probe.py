"""Synthetic decision tests for the stock guest's independent cold audit."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))
from native_retention_save_probe import (
    LEVEL,
    PACK,
    PROJECT,
    SOURCE,
    SOURCE_NAME,
    STEP,
    TARGET,
    TARGET_NAME,
    WAV,
    cold_audit,
    native_project,
    panel_save,
    select,
    wav,
)


class FakeFiles:
    def __init__(self):
        old = native_project("Probe", slots=(0,))
        new = bytearray(old)
        new[STEP] = 1
        new[LEVEL] = 83
        self.projects = {SOURCE: SOURCE_NAME, TARGET: TARGET_NAME}
        self.files = {(PROJECT, SOURCE): bytes(new), (PROJECT, TARGET): old, (WAV, 0): wav(4800)}

    def directory(self, kind, pack):
        assert pack == PACK
        return True, self.projects if kind == PROJECT else {0: "00_Seed.wav"}

    def read(self, kind, pack, slot):
        assert pack == PACK
        return ("ack", None), self.files[(kind, slot)]


class RetentionSaveProbe(unittest.TestCase):
    def test_cold_file_checks_both_revisions_and_pcm(self):
        result = cold_audit(FakeFiles())
        self.assertTrue(result["retained_exact"] and result["pcm_exact"])
        self.assertNotEqual(result["old_sha256"], result["new_sha256"])
        self.assertEqual((result["step6"], result["level"]), (1, 83))

    def test_wrong_native_old_copy_or_pcm_refuses(self):
        for key in ((PROJECT, SOURCE), (PROJECT, TARGET), (WAV, 0)):
            with self.subTest(key=key):
                files = FakeFiles()
                files.files[key] = b"wrong"
                with self.assertRaises(RuntimeError):
                    cold_audit(files)
        files = FakeFiles()
        files.files[PROJECT, SOURCE] = files.files[PROJECT, TARGET]
        with self.assertRaisesRegex(RuntimeError, "Native edits missing"):
            cold_audit(files)

    def test_extra_or_wrong_name_refuses(self):
        for projects in ({SOURCE: SOURCE_NAME}, {SOURCE: SOURCE_NAME, TARGET: "Elsewhere.ncs"},
                         {SOURCE: SOURCE_NAME, TARGET: TARGET_NAME, 2: "Other.ncs"}):
            files = FakeFiles()
            files.projects = projects
            with self.assertRaisesRegex(RuntimeError, "Unexpected cold project directory"):
                cold_audit(files)

    def test_matching_data_with_wrong_slot_is_not_applied_identity(self):
        class Guest:
            def send_usb_midi(self, packets, **_):
                assert len(packets) == 1

            def request(self, req):
                assert req == {"cmd": "save_fixture_state"}
                return {"ok": True, "pack": PACK, "slot": TARGET, "running": 0,
                        "step6": 1, "level": 83}

        with self.assertRaisesRegex(RuntimeError, "Unexpected live guest state"):
            select(Guest(), SOURCE, 1, 83)

    def test_panel_only_order_and_live_edit_guard(self):
        class Guest:
            def __init__(self):
                self.step = 0
                self.level = 100
                self.events = []

            def request(self, req):
                cmd = req["cmd"]
                if cmd == "save_fixture_step6":
                    self.events.append("pad")
                    self.step = 1
                    return {"ok": True}
                self.assert_state(cmd)
                return {"ok": True, "pack": PACK, "slot": SOURCE, "running": 0,
                        "step6": self.step, "level": self.level}

            @staticmethod
            def assert_state(cmd):
                assert cmd == "save_fixture_state", cmd

            def send_usb_midi(self, packets, **_):
                assert len(packets) == 1
                self.events.append("level")
                self.level = 83

            def tick(self, *_):
                pass

        guest = Guest()

        def capture(g, **_):
            g.events.append("save")
            return {"native_save": "unverified"}

        with patch("native_retention_save_probe.capture", side_effect=capture):
            result = panel_save(guest)
        self.assertEqual(guest.events, ["pad", "level", "save", "save"])
        self.assertEqual(result["after_confirm"]["level"], 83)

        class DeferredGuest(Guest):
            def send_usb_midi(self, packets, **_):
                assert len(packets) == 1
                self.events.append("level")

        deferred = DeferredGuest()

        def commit_level(g, **_):
            g.events.append("save")
            if g.events.count("save") == 2:
                g.level = 83
            return {"native_save": "unverified"}

        with patch("native_retention_save_probe.capture", side_effect=commit_level):
            receipt = panel_save(deferred)
        self.assertEqual(receipt["before_save"]["level"], 100)
        self.assertEqual(receipt["after_confirm"]["level"], 83)
        with (patch("native_retention_save_probe.capture", side_effect=capture),
              self.assertRaisesRegex(RuntimeError, "Unexpected live guest state")):
            panel_save(DeferredGuest())

        guest = Guest()

        def erase(g, **_):
            g.step = 0
            return {"native_save": "unverified"}

        with (patch("native_retention_save_probe.capture", side_effect=erase),
              self.assertRaisesRegex(RuntimeError, "Unexpected live guest state")):
            panel_save(guest)


if __name__ == "__main__":
    unittest.main()
