"""Selected-track recording and recorder feedback on the native FM-1 simulator."""
import unittest

from test_chord_engine import run, sysex


class TrackRecordPanel(unittest.TestCase):
    def replay(self, script):
        out, _, _ = run(["wait 80", *script])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return out.stdout

    def test_dashboard_and_mixer_send_record_play_and_first_input(self):
        script = []
        for kind in (5, 6, 7, 4, 2):
            script += [sysex(74, 3, kind), sysex(65, 3, kind), "out", "tap REC", "tap PLAY",
                       "expect_out USB AF 75 01", "expect_out USB AF 75 02"]
        rack = [0] * 24
        rack[9:12] = [8, 1, 2]
        script += [sysex(74, 3, 0), sysex(104, 3, 1), sysex(87, *rack), sysex(65, 3, 8),
                   sysex(104, 0, 9, 21, 64, 1), "expect cb_page 17", "out", "tap REC", "tap PLAY",
                   "expect_out USB AF 75 01", "expect_out USB AF 75 02",
                   "tap GLO", "expect mixer_open 1", "out", "press REC", "press PLAY", "wait 40",
                   "release REC", "release PLAY", "expect_out USB AF 75 03",
                   "expect_no_out USB AF 75 01", "expect_no_out USB AF 75 02"]
        self.replay(script)

    def test_kit_waveform_play_modifier_and_roll_take_modes(self):
        output = self.replay([sysex(52, 0, 0, 0, 127, 0, *([63, 65] * 100), 0),
                     "expect cb_page 8", "out", "tap REC", "tap PLAY",
                     "expect_out USB AF 75 0B", "expect_out USB AF 75 0C", "out",
                     "press PLAY", "spin K1 1", "release PLAY", "expect_no_out USB AF 75 0C",
                     sysex(74, 3, 4), sysex(65, 3, 4),
                     sysex(57, 4, 0, 0, 0, 0, 127, 0, 0, 1, *([0] * 32)), "expect cb_page 10",
                     "out", "sysex_out", "spin K3 1", "spin K3 -1", "expect_out USB AF 75 05",   # K3 in the roll (#795)
                     "expect_out USB AF 75 04", "sysex_out"])
        self.assertNotIn("sysex< F0 7D 43 42 49 ", output)  # K3 never also edits Bass cutoff.

    def test_assigned_resample_has_dedicated_capture_and_global_transport(self):
        self.replay([sysex(74, 4, 3), sysex(65, 4, 3), "expect cb_page 6", "out",
                     "tap REC", "tap PLAY", "expect_out USB AF 75 01", "expect_out USB AF 75 02",
                     "expect cb_take_count 0", "tap ENV", "key 7 down", "wait 80", "key 7 up",
                     "expect cb_record_lamp 2", "tap ENV", "expect cb_record_lamp 0",
                     "expect cb_take_count >100", "tap GLO", "expect mixer_open 1", "out",
                     "tap REC", "expect_out USB AF 75 01", "expect cb_record_lamp 0"])

    def test_lamp_tracks_confirmed_states_and_clears_old_bindings(self):
        self.replay([sysex(74, 3, 5), sysex(65, 3, 5), sysex(74, 4, 6),
                     sysex(110, 3, 5, 1), "expect cb_record_lamp 1", "tap GLO",
                     sysex(110, 3, 5, 2), "expect cb_record_lamp 1",
                     sysex(110, 4, 6, 3), "expect cb_record_lamp 1", sysex(110, 3, 5, 0),
                     "expect cb_record_lamp 0", sysex(65, 4, 6), "expect cb_record_lamp 2",
                     sysex(110, 4, 5, 0), sysex(110, 4, 6, 4), "expect cb_record_lamp 2",
                     sysex(74, 4, 7), sysex(110, 4, 6, 3), "expect cb_record_lamp 0",
                     sysex(110, 4, 7, 1), sysex(80, 0, 2, 0), "expect cb_record_lamp 0",
                     sysex(110, 4, 7, 3), "expect cb_record_lamp 0", sysex(74, 4, 7),
                     sysex(110, 4, 7, 3), "expect cb_record_lamp 2", "usb unplug", "wait 60",
                     "expect cb_record_lamp 0", "usb plug", "wait 60", sysex(110, 4, 7, 3),
                     "expect cb_record_lamp 0"])
