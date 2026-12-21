"""The compiled FM-1 Buddy Play settings survive the host simulator's reboot."""

import re
import unittest

from test_chord_engine import run
from test_direct_rhythm import listing
from test_native_blunt import open_blunt, pack_listing

BEACON = "usbh pkt 0aab7e56"


def open_pack(rows):
    setup = open_blunt(BEACON, "unused")
    return setup[:-len(listing(5, 80, "unused"))] + pack_listing(rows) + ["wait 100"]


class BuddyPlayPresetStore(unittest.TestCase):
    def test_two_cutoffs_survive_reboot_even_at_new_sample_slots(self):
        rows = [(3, "03_Ember Bass.wav"), (5, "05_Gilt.wav")]
        swapped = [(5, "05_Ember Bass.wav"), (3, "03_Gilt.wav")]
        script = open_pack(rows)
        script += ["turn K1 -27 5", "wait 60", "turn PRESET 1", "wait 90", "turn K1 -72 5",
                   "expect store_writes 0", BEACON, "wait 1000", BEACON, "wait 1100", BEACON,
                   "expect store_writes 1", "tap HOME", "wait 60", "reboot", "wait 100"]
        script += open_pack(swapped) + ["turn PRESET 1", "wait 100", "expect store_writes 1"]
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        messages = re.findall(r"ms: BA (08|1B) ([0-9A-F]{2}) -> USBH", midi)
        self.assertEqual(messages[-4:], [("08", "05"), ("1B", "64"), ("08", "03"), ("1B", "37")],
                         "each preset recalls its own cutoff, not the cutoff formerly at that WAV slot")

    def test_no_saves_while_notes_sound_and_failed_saves_back_off(self):
        script = open_pack([(3, "03_Ember Bass.wav")])
        script += ["turn K1 -10 5", "key 7 down", *([BEACON, "wait 900"] * 3),
                   "expect store_tries 0", "flash_fail 1", "key 7 up", "wait 250",
                   "expect store_tries 1", "expect store_writes 0",
                   "flash_fail 0", *([BEACON, "wait 1000"] * 6),
                   "expect store_tries 1", *([BEACON, "wait 1000"] * 5),
                   "expect store_tries 2", "expect store_writes 1",
                   *([BEACON, "wait 1000"] * 11), "expect store_writes 1"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_uncommitted_tweak_does_not_overwrite_the_saved_cutoff(self):
        rows = [(3, "03_Ember Bass.wav")]
        script = open_pack(rows)
        script += ["turn K1 -27 5", *([BEACON, "wait 900"] * 3), "expect store_writes 1",
                   "turn K1 -40 5", "flash_fail 1", *([BEACON, "wait 1000"] * 11),
                   "expect store_writes 1", "expect store_tries 2", "tap HOME",
                   "wait 60", "reboot", "wait 100", *open_pack(rows), "expect store_writes 1"]
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        cutoffs = re.findall(r"ms: BA 1B ([0-9A-F]{2}) -> USBH", midi)
        self.assertEqual(cutoffs[-2:], ["3C", "64"], "a failed save must not replace the old cutoff")

    def test_running_rhythm_transport_defers_the_save_until_stop(self):
        script = open_pack([(3, "03_Ember Bass.wav")])
        script += ["usbh pkt 0ffa0000", "turn K1 -27 5",
                   *([BEACON, "usbh pkt 0ff80000", "wait 900"] * 4),
                   "expect store_tries 0", "usbh pkt 0ffc0000", "wait 40",
                   "expect store_writes 1"]
        out, _, _ = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
