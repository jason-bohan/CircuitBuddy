"""Rehearse the native Packs entry, reply and controls on the real host app."""
import re
import unittest

from test_chord_engine import run, sysex
from test_fm1_mvp import HOST


def request(op, token, page=0):
    return "expect_sysex " + bytes([240,125,67,66,113,op,1,token,0,0,0,page,247]).hex(" ")


def reply(token, active, entries=None, page=0, notice=0):
    mask = [0] * 5
    rows = []
    for slot, _ in entries or []:
        mask[slot // 7] |= 1 << (slot % 7)
    for slot, name in (entries or [])[page * 4:page * 4 + 4]:
        rows.extend([slot,len(name),*name.encode("ascii")])
    return sysex(113,2,1,token,0,0,0,page,int(entries is not None) | notice,active,len(entries or []),*mask,*rows)


@unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
class RhythmPacksAppTest(unittest.TestCase):
    def replay(self, script):
        result, _wavs, _pics = run(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("FAIL", result.stdout)
        return int(re.search(r"(\d+) blits", result.stdout)[1])

    def test_read_only_overlay_does_not_replace_edit_browser(self):
        catalog = [(1,"Buddy Formant"),(2,"Buddy303"),(3,"Buddy Rings"),(4,"Buddy FM")]
        self.replay([
            "wait 100", "expect packs_overlay 0", "sysex_out",
            "press HOME", "tap EDIT", "release HOME", "wait 50",
            "expect packs_overlay 1", request(0,1), reply(1,3),
            "expect packs_active 3", "expect packs_count 0",
            "tap SEL", "wait 30", request(1,2), reply(2,3,catalog),
            "expect packs_count 4", "expect packs_highlight 1", "spin SELECT 1",
            "wait 30", "expect packs_highlight 2", "expect packs_active 3",
            "out", "tap PLAY", "wait 40", "expect_no_out USB AF 75 02",
            reply(2,1,catalog), "expect packs_active 3",  # duplicate cannot repaint
            "wait 2200", request(0,3), reply(3,4,catalog),
            "expect packs_active 4", "expect packs_highlight 2",
            "tap SEQ", "wait 20", "expect packs_overlay 0", "expect cb_page 0",
            "tap EDIT", "wait 30", "expect cb_page 2", "expect packs_overlay 0",
        ])

    def test_scrolls_during_cached_status_and_retains_page_crossing(self):
        catalog = [(1,"Buddy Formant"),(2,"Buddy303"),(3,"Buddy Rings"),
                   (4,"Buddy FM"),(12,"Breakbeat"),(30,"Afterglow")]
        self.replay([
            "wait 100", "press HOME", "tap EDIT", "release HOME", "wait 40",
            request(0,1), reply(1,3,catalog), "wait 2200", request(0,2),
            "spin SELECT 1", "expect packs_highlight 2",  # cached row, no wait
            "spin SELECT 1", "spin SELECT 1", "expect packs_highlight 4",
            "spin SELECT 1", "spin SELECT 1", "expect packs_highlight 4",
            reply(2,3,catalog), "wait 40", request(0,3,1),
            "expect packs_highlight 4", "expect packs_active 3",
            reply(3,3,catalog,page=1), "wait 40",
            "expect packs_highlight 30", "expect packs_active 3",
            "spin SELECT -1", "spin SELECT -1", "wait 40", request(0,4,0),
            reply(4,3,catalog), "wait 40", "expect packs_highlight 4",
            "expect packs_active 3",
        ])

    def test_refresh_keeps_later_page_on_success_and_stop_refusal(self):
        catalog = [(1,"Buddy Formant"),(2,"Buddy303"),(3,"Buddy Rings"),
                   (4,"Buddy FM"),(12,"Breakbeat"),(30,"Afterglow")]
        first = [
            "wait 100", "press HOME", "tap EDIT", "release HOME", "wait 40",
            request(0,1), reply(1,3,catalog),
            *(["spin SELECT 1"] * 4), "wait 40", request(0,2,1),
            reply(2,3,catalog,page=1), "spin SELECT 1", "expect packs_highlight 30",
        ]
        self.replay(first + [
            "tap SEL", "wait 40", request(1,3,1),
            reply(3,3,catalog,page=1,notice=2),
            "expect packs_highlight 30", "expect packs_active 3",
            "tap SEL", "wait 40", request(1,4,1),
            reply(4,12,catalog,page=1), "expect packs_highlight 30", "expect packs_active 12",
        ])

    def test_refresh_recovers_the_last_page_after_the_directory_shrinks(self):
        catalog = [(1,"Buddy Formant"),(2,"Buddy303"),(3,"Buddy Rings"),
                   (4,"Buddy FM"),(12,"Breakbeat"),(15,"Afterglow"),
                   (19,"Dust"),(25,"Gold"),(30,"Night")]
        smaller = catalog[:6]
        self.replay([
            "wait 100", "press HOME", "tap EDIT", "release HOME", "wait 40",
            request(0,1), reply(1,3,catalog),
            *(["spin SELECT 1"] * 4), "wait 40", request(0,2,1),
            reply(2,3,catalog,page=1),
            *(["spin SELECT 1"] * 4), "wait 40", request(0,3,2),
            reply(3,3,catalog,page=2), "expect packs_highlight 30",
            "tap SEL", "wait 40", request(1,4,2),
            reply(4,2,smaller,page=2), "wait 40", request(0,5,1),
            reply(5,2,smaller,page=1), "expect packs_count 6",
            "expect packs_highlight 15", "expect packs_active 2",
            "spin SELECT -1", "expect packs_highlight 12",
        ])

    def test_identical_status_reply_does_not_repaint_the_lcd(self):
        def check(catalog):
            first = ["wait 100", "press HOME", "tap EDIT", "release HOME",
                     "wait 40", reply(1, 3, catalog), "wait 2200", request(0, 2)]
            baseline = self.replay(first + ["wait 20"])
            self.assertEqual(self.replay(first + [reply(2, 3, catalog), "wait 20"]), baseline)
            self.assertGreater(self.replay(first + [reply(2, 4, catalog), "wait 20"]), baseline)
        check(None)
        check([(3, "Buddy Rings"), (4, "Buddy FM")])

    def test_refresh_pressed_during_initial_status_is_sent_once(self):
        self.replay([
            "wait 100", "press HOME", "tap EDIT", "release HOME", "wait 50",
            request(0, 1), "tap SEL", "tap SEL", reply(1, 3), "wait 40",
            request(1, 2), "tap SEL", reply(2, 3, [(3, "Buddy Rings")]),
            "expect packs_count 1", "wait 2200", request(0, 3),
        ])

    def test_usb_loss_retires_names_and_former_active_status(self):
        self.replay([
            "wait 100", "press HOME", "tap EDIT", "release HOME", "wait 30",
            reply(1,3,[(3,"Buddy Rings")]), "expect packs_count 1",
            "usb unplug", "wait 30", "expect packs_count 0", "expect packs_active -1",
            "usb plug", "wait 80", request(0,2), reply(1,3,[(3,"Buddy Rings")]),
            "expect packs_active -1", reply(2,4,[(4,"Buddy FM")]),
            "expect packs_active 4", "expect packs_count 1",
            "tap HOME", "wait 30", "expect packs_overlay 0",
        ])
