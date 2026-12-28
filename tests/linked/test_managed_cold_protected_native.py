"""#1231: cold protected source must not depend on an editable native pad."""
import os
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

import test_managed_protected_native_container as protection


class ManagedColdProtectedNative(protection.ManagedProtectedNativeContainer):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.protected_peer = Path(directory.name) / "protected-native-container-peer"
        root = Path(__file__).resolve().parents[2]
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-function", "-I", str(root / "firmware"), "-I", str(root / "tests/linked"),
                        str(root / "tests/linked/protected_native_container_peer.c"),
                        "-o", str(cls.protected_peer)], check=True)

    def cold_container(self, files, pack=7, source=5, gen=1, parts_slot=2):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            args = [str(self.protected_peer), str(pack), str(source), str(gen), str(parts_slot)]
            for slot in (2, 3, 4):
                path = folder / f"archive{slot}"
                if slot in files:
                    path.write_bytes(files[slot][1])
                args.append(str(path))
            for slot, (caption, raw) in sorted(files.items()):
                if "CB Native" not in caption:
                    continue
                path = folder / f"native{slot}"
                path.write_bytes(raw)
                args.extend((str(slot), caption, str(path)))
            return subprocess.check_output(args, text=True).strip()

    def test_cold_container_recovers_exact_A_despite_editable_native_changes(self):
        c = self.prepare_b(rename=False)
        _, dispatched = self.execute_protected(c)
        self.assertEqual(len(dispatched), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        files, projects = dict(c.card.samples), dict(c.card.projects)
        self.assertEqual(self.cold_locator(projects, files), "VERIFIED 1")
        # A normal native SAVE in the previously selected audition pad
        # destroys the locator's exact A, but not the independent container.
        caption, raw = projects[1]
        changed = bytearray(raw)
        changed[0x28D30] ^= 1
        projects[1] = caption, bytes(changed)
        self.assertEqual(self.cold_locator(projects, files), "REFUSED")
        self.assertEqual(self.cold_container(files), "VERIFIED 5")
        self.assertTrue(files[5] == self.container)
        del projects[1]
        self.assertEqual(self.cold_container(files), "VERIFIED 5")

        # A valid native payload alone cannot bind a malformed envelope.
        for offset in (0, 4, 20, 36, 40, 44, 48, 49, 50, 51, 52, 56, 60, 164, len(files[5][1])-1):
            with self.subTest(offset=offset):
                bad = dict(files)
                name, raw = bad[5]
                data = bytearray(raw)
                data[offset] ^= 1
                bad[5] = name, bytes(data)
                self.assertEqual(self.cold_container(bad), "REFUSED")
        for broken in (files[5][1][:-1], files[5][1]+b"\0"):
            bad = dict(files)
            bad[5] = files[5][0], broken
            self.assertEqual(self.cold_container(bad), "REFUSED")
        for slot in (2, 3, 4, 5):
            bad = dict(files)
            del bad[slot]
            self.assertEqual(self.cold_container(bad), "REFUSED")
        duplicate = dict(files)
        duplicate[9] = "09_CB Native 06-0001.wav", files[5][1]
        self.assertEqual(self.cold_container(duplicate), "REFUSED")
        wrong = dict(files)
        wrong[5] = "06_CB Native 06-0001.wav", files[5][1]
        self.assertEqual(self.cold_container(wrong), "REFUSED")
        for context in ({"pack": 6}, {"source": 4}, {"gen": 2}, {"parts_slot": 3}):
            self.assertEqual(self.cold_container(files, **context), "REFUSED")
        replaced = dict(files)
        title = bytearray(files[4][1])
        title[56] = ord("Z")
        title[120:124] = zlib.crc32(title[44:120]).to_bytes(4, "little")
        self.assertEqual(zlib.crc32(title), zlib.crc32(files[4][1]))
        replaced[4] = files[4][0], bytes(title)
        self.assertEqual(self.cold_container(replaced), "REFUSED")
        self.assertTrue(c.card.samples == files)


for _name in dir(protection.ManagedProtectedNativeContainer):
    if _name.startswith("test_") and _name not in ManagedColdProtectedNative.__dict__:
        setattr(ManagedColdProtectedNative, _name, None)


if __name__ == "__main__":
    unittest.main()
