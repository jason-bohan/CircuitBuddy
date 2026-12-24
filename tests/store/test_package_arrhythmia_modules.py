import hashlib
import io
import json
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import package_arrhythmia_modules as pack


def module(value, has_clock=False):
    header = 28 if has_clock else 24
    magic = b"CRM2" if has_clock else b"CRM1"
    data = bytearray(struct.pack("<4s5I", magic, header + 4, 0, 0, header + 1, 0))
    if has_clock:
        data += struct.pack("<I", header + 3)
    data += bytes([value, 0, value + 1, 0])
    struct.pack_into("<I", data, 8, zlib.crc32(data))
    return bytes(data)


class ModuleBundleTest(unittest.TestCase):
    def setUp(self):
        self.upstream = {
            f"web/modules/{name}": module(i, i % 2 == 1)
            for i, name in enumerate(pack.STOCK)
        }
        self.upstream["LICENSE"] = b"upstream MIT notice\n"
        self.buddy = {"LICENSE": b"Buddy MPL-2.0 notice\n", pack.BUDDY_SOURCE: module(41, True)}
        self.revision = "a" * 40
        self.rows = [
            {"file": name, "size": len(data), "crc": zlib.crc32(data),
             "sha256": hashlib.sha256(data).hexdigest()}
            for name in pack.STOCK
            for data in (self.upstream[f"web/modules/{name}"],)
        ]

    def build(self):
        self.upstream["web/module-assets.json"] = json.dumps(self.rows).encode()
        return pack.build_bundle(self.upstream.__getitem__, self.buddy.__getitem__, self.revision)

    def test_zip_is_deterministic_and_preserves_every_module(self):
        first = self.build()
        self.rows.reverse()
        self.assertEqual(first, self.build())
        with zipfile.ZipFile(io.BytesIO(first)) as archive:
            self.assertIsNone(archive.testzip())
            actual = {name for name in archive.namelist() if name.startswith("modules/")}
            expected = {f"modules/{name}" for name in pack.STOCK} | {"modules/06cbgrid.mod"}
            self.assertEqual(actual, expected)
            self.assertEqual(len({name[8:10] for name in actual}), 12)
            for name in pack.STOCK:
                self.assertEqual(archive.read(f"modules/{name}"), self.upstream[f"web/modules/{name}"])
            self.assertEqual(archive.read("modules/06cbgrid.mod"), self.buddy[pack.BUDDY_SOURCE])
            self.assertEqual(archive.read("licenses/Arrhythmia-MIT.txt"), self.upstream["LICENSE"])
            self.assertEqual(archive.read("licenses/CircuitBuddy-MPL-2.0.txt"), self.buddy["LICENSE"])
            self.assertIn(self.revision.encode(), archive.read("README.txt"))
            pairs = [
                line.split("  ", 1) for line in archive.read("SHA256SUMS.txt").decode().splitlines()
            ]
            self.assertEqual({name for _, name in pairs}, actual | {
                "licenses/Arrhythmia-MIT.txt", "licenses/CircuitBuddy-MPL-2.0.txt",
            })
            for sha, name in pairs:
                self.assertEqual(sha, hashlib.sha256(archive.read(name)).hexdigest())

    def test_current_buddy_backbeat_walkthrough_matches_bundle_picker(self):
        with zipfile.ZipFile(io.BytesIO(self.build())) as archive:
            names = [Path(name).name for name in archive.namelist() if name.startswith("modules/")]
        pads, omitted = pack.picker_layout(names)
        self.assertEqual(omitted, [])
        buddy_pad = pads.index(pack.BUDDY_NAME) + 1
        rain_pad = pads.index("02rain.mod") + 1
        manual = (pack.ROOT / "docs/USER_MANUAL.md").read_text(encoding="utf-8")
        intro = manual.split("## Editing Buddy Backbeat on the Rhythm (host 7474)", 1)[1].split(
            "\n1. Leave **Record** off.", 1
        )[0]
        self.assertIn("project slot **6**", intro)
        self.assertIn(f"Buddy Grid on module pad **{buddy_pad}** (`{pack.BUDDY_NAME}`)", intro)
        self.assertIn(f"Rain is on module pad **{rain_pad}**", intro)
        self.assertIn("legacy", intro.lower())
        self.assertIn("`02cbgrid.mod`", intro)
        self.assertIn("ARRHYTHMIA_MODULE_BUNDLE.md", intro)

    def test_incomplete_or_tampered_inputs_are_refused(self):
        self.rows[0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "pinned upstream manifest"):
            self.build()
        self.rows[0] = self.rows[1]
        with self.assertRaisesRegex(ValueError, "exactly the expected"):
            self.build()

    def test_buddy_header_crc_is_required(self):
        data = self.buddy[pack.BUDDY_SOURCE]
        self.buddy[pack.BUDDY_SOURCE] = data[:-1] + bytes([data[-1] ^ 1])
        with self.assertRaisesRegex(ValueError, "06cbgrid.mod: invalid module header CRC"):
            self.build()

    def test_card_backup_complete_and_conflicting_layouts_are_read_only(self):
        bundle = self.build()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "MODULES"
            folder.mkdir()
            with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
                for name in (*pack.STOCK, pack.BUDDY_NAME):
                    (folder / name.upper()).write_bytes(archive.read("modules/" + name))
            (folder / "07CUSTOM.MOD").write_bytes(module(3))
            ok, report = pack.check_card(root, bundle)
            self.assertTrue(ok)
            row = next(line.split() for line in report if line.startswith("01-08"))
            self.assertEqual(row[2], "02RAIN")
            self.assertEqual(row[6:8], ["06CBGRID", "07CUSTOM"])
            (folder / "06CBGRID.MOD").rename(folder / "02CBGRID.MOD")
            (folder / "01LIFE.MOD").write_bytes(module(33))
            snapshot = {p.name: p.read_bytes() for p in folder.iterdir()}
            ok, report = pack.check_card(root, bundle)
            self.assertFalse(ok)
            text = "\n".join(report)
            self.assertRegex(text, r"01life\.mod +contents differ")
            self.assertRegex(text, r"06cbgrid\.mod +missing")
            self.assertIn("Pad 02 also requested by 02CBGRID.MOD", text)
            self.assertIn("10/12 bundled files match", text)
            row = next(line.split() for line in report if line.startswith("01-08"))
            self.assertEqual((row[2], row[6]), ("02CBGRID", "02RAIN"))
            self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, snapshot)

    def test_card_backup_with_more_than_32_eligible_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "modules"
            folder.mkdir()
            for i in range(33):
                (folder / f"x{i}.mod").write_bytes(module(i))
            ok, report = pack.check_card(root, self.build())
            self.assertFalse(ok)
            self.assertIn("33 eligible files exceed the 32-pad picker", report)
            self.assertIn("Outside the picker: x9.mod", report)

    def test_picker_reserves_numbered_pads_before_filling_holes(self):
        names = ["32LAST.MOD", "02B.mod", "z.mod", "0.mod", "02a.mod", "01x.mod", "00Y.mod"]
        pads, omitted = pack.picker_layout(names)
        self.assertEqual(pads[:6], ["01x.mod", "02a.mod", "02B.mod", "0.mod", "00Y.mod", "z.mod"])
        self.assertEqual(pads[31], "32LAST.MOD")
        self.assertEqual(omitted, [])

    def test_ambiguous_short_name_suppresses_picker_preview(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "modules").mkdir()
            (root / "modules/02custom long.mod").write_bytes(module(3))
            ok, report = pack.check_card(root, self.build())
            self.assertFalse(ok)
            self.assertTrue(any(line.startswith("Picker layout unavailable") for line in report))
            self.assertFalse(any(line.startswith("01-08") for line in report))

    def test_cli_never_overwrites_output(self):
        self.upstream["web/module-assets.json"] = json.dumps(self.rows).encode()
        def read(repo, command, spec, *args):
            if command == "rev-parse":
                return self.revision.encode() + b"\n"
            rev, path = spec.split(":", 1)
            return (self.upstream if rev == pack.ARRHYTHMIA_REV else self.buddy)[path]

        with mock.patch.object(pack, "read_git", side_effect=read), mock.patch.object(
            Path, "open", side_effect=FileExistsError("keep me")
        ) as output:
            folder = "/local"
            path = Path(folder) / "modules.zip"
            with mock.patch.object(sys, "stderr", new_callable=io.StringIO), self.assertRaises(SystemExit) as error:
                pack.main(["--arrhythmia", folder, "--output", str(path)])
            self.assertEqual(error.exception.code, 1)
            output.assert_called_once_with("xb")


if __name__ == "__main__":
    unittest.main()
