"""The second screen's page numbers and message ids match what the FM-1 sends (#1020 Rank 4)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def enum_values(body, prefix):
    """Values of a C enum body, following implicit increments and explicit `= n`."""
    values, nxt = {}, 0
    for item in (part.strip() for part in body.split(",")):
        item = re.sub(r"/\*.*?\*/", "", item).strip()
        if not item:
            continue
        name, _, value = (x.strip() for x in item.partition("="))
        if value:
            nxt = values[value] if value in values else int(value, 0)
        if name.startswith(prefix):
            values[name] = nxt
        nxt += 1
    return values


class DisplayPagesTest(unittest.TestCase):
    def test_pages_match_firmware(self):
        app = (ROOT / "firmware/app.c").read_text()
        firmware = enum_values(re.search(r"enum cb_page \{(.*?)\};", app, re.S).group(1), "CB_")
        header = (ROOT / "ios/CircuitBuddyDisplay/LogicalPages.h").read_text()
        display = enum_values(re.search(r"enum CBLogicalPage \{(.*?)\};", header, re.S).group(1), "CB_PAGE_")
        last = display.pop("CB_PAGE_MAX")
        self.assertEqual({"CB_" + k[len("CB_PAGE_"):]: v for k, v in display.items()}, firmware)
        self.assertEqual(last, max(firmware.values()))
        web = (ROOT / "web/second-screen.js").read_text()
        self.assertEqual(int(re.search(r"LAST_V1_PAGE = (\d+)", web).group(1)), last)
        pages = dict((k, int(v)) for k, v in re.findall(r"(\w+): (\d+)", re.search(r"const PAGES = \{(.*?)\}", web).group(1)))
        aliases = {"BUDDY": "BUDDY_PLAY"}
        for name, value in pages.items():
            self.assertEqual(firmware["CB_" + aliases.get(name, name)], value, name)

    def test_android_accepts_every_v1_page(self):
        jni = (ROOT / "android/app/src/main/cpp/display-jni.c").read_text()
        self.assertIn("p[5] > CB_PAGE_MAX", jni)
        self.assertNotIn("LIVE_V1_FORMANT_PAGE", jni)

    def test_message_ids_match_firmware(self):
        phone = (ROOT / "firmware/phone-display.h").read_text()
        sender = enum_values(re.search(r"enum \{ (PL_HELLO=.*?)\};", phone, re.S).group(1), "PL_")
        state = (ROOT / "ios/CircuitBuddyDisplay/LogicalState.h").read_text()
        receiver = enum_values(re.search(r"enum \{\s*CB_LOGICAL_REQUEST.*?,(.*?)\};", state, re.S).group(1), "CB_MSG_")
        self.assertEqual({"PL_" + k[len("CB_MSG_"):]: v for k, v in receiver.items()}, sender)


if __name__ == "__main__":
    unittest.main()
