# SPDX-License-Identifier: MPL-2.0
"""The FM-1 image links no C library. The host build does, so it hides these calls."""
import re
import unittest
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parents[2] / "firmware"
CALL = re.compile(r"\b(?:str(?:n?len|n?cmp|n?cpy|n?cat|r?chr|str)|s?n?printf)\s*\(")
COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)


class DeviceLibc(unittest.TestCase):
    def test_firmware_headers_call_no_c_library_string_functions(self):
        found = []
        for path in sorted(FIRMWARE.glob("*.h")):
            code = COMMENT.sub("", path.read_text(encoding="utf-8"))
            found += [f"{path.name}: {m[0]}" for m in CALL.finditer(code)]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
