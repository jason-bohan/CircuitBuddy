"""Buddy Grid's controls on the test hub (no bridge), firmware/hub-controls.h. The Mixer: Buddy Grid's Mixer button opens the FM-1 mixer,
its knobs set the levels, and the kit's fader trims every native Rhythm track from its own
saved Level, which the FM-1 read from the project itself. Double-tap Stop is the panic."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, node_ok
from test_hub_track8_ownership import text_hash
from test_kit_layout_chain import CB_KIT, DEFAULT, PATTERN_SETTINGS, THREE_THREE_TWO
from test_kit_modes_chain import OVERDUB_KEY, REC, REPLACE, REPLACE_KEY
from test_mixer_chain import CARD, kit_trim

try:
    import unicorn
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubMixerChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.c._hub_in([0xCF, 5])       # the Rhythm announces its project
        self.c.pump(50)

    def value(self, key):
        return self.c.fm1_value(key)

    def tap_drum_row(self):
        """A drum row tapped in Sample view: the FM-1 reads the project, and with it the saved Levels."""
        c = self.c
        c.rhythm_tap(8)
        c.rhythm_tap(0)
        c.rhythm.pad(0)
        c.pump(60)
        c.rhythm.pad(0, 0)
        c.pump(1500)
        self.assertIn((3, 7, 5), c.card.reads)

    def open_mixer(self):
        c = self.c
        c.rhythm_tap(14)                # Rhythm Mixer: opens on release
        c.pump(300)
        self.assertEqual(self.value("mixer_open"), 1, c.hub_log_text())

    def trims(self, since):
        return [m for m in self.c.to_rhythm[since:] if m[0] & 0xF0 == 0xB0 and m[1] == 29]

    def test_the_rhythm_mixer_button_opens_and_closes_the_fm1_mixer(self):
        c = self.c
        self.assertEqual(self.value("mixer_open"), 0)
        self.open_mixer()
        c.rhythm_tap(14)
        c.pump(300)
        self.assertEqual(self.value("mixer_open"), 0)

    def mixer_type(self):
        c = self.c
        start = len(c.fm1_out)
        c._fm1_sysex([240, 125, 67, 66, 107, 7, 247])
        c.pump(100)
        snapshots = [m for m in c.fm1_out[start:] if m[:6] == [240, 125, 67, 66, 107, 7]]
        self.assertTrue(snapshots, c.hub_log_text())
        return snapshots[-1][8]

    def test_fm1_glo_opens_working_kit_fader_on_cold_hub(self):
        c = self.c
        self.tap_drum_row()
        c.fm1_tap("GLO")
        c.pump(100)
        c.fm1_turn("SELECT", -7)
        c.pump(100)
        start = len(c.to_rhythm)
        c.fm1_turn("K1", -10)
        c.pump(300)
        self.assertEqual(self.trims(start), kit_trim(90, range(8)))
        self.assertEqual(self.value("mixer_level"), 90)

    @unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
    def test_bridge_to_hub_rebuilds_mixer_and_accepts_fresh_bridge_rack_on_return(self):
        self.c.close()
        c = self.c = Chain(self.host, {"circuitbuddy.rhythm.followProject":
            json.dumps({"pack": 7, "project": 5})}, card=CARD, hub=False)
        self.addCleanup(c.close)
        c.pump(1500)
        old = [m for m in c.to_fm1 if m[:5] == [240, 125, 67, 66, 87]]
        self.assertTrue(old, "real laptop bridge sent rack before transition")
        c.bridge.stdin.close()
        c.bridge.wait(timeout=5)
        c.bridge.stdout.close()
        c.bridge = None
        c.hub = True
        c.rhythm.ends = {2: 31}  # actual Buddy Grid reports a two-bar kit on this side
        c._hub_connect()
        c.pump(1000)
        c._hub_in([0xCF, 5])
        c.pump(100)
        self.open_kit_fader()
        start = len(c.to_rhythm)
        c.fm1_turn("K1", -10)
        c.pump(300)
        self.assertEqual(self.trims(start), kit_trim(90, range(8)))
        self.assertEqual(self.mixer_type(), 1)
        self.assertIn([0xAF, 110, 2], [m for _, way, m in c.hub_log if way == "R->F"])
        self.assertEqual(self.value("rack_kit_bars"), 2)
        # Switching back to DEVICE permits a new bridge rack; the old hub
        # data must not take ownership there.
        c.fm1_tap("GLO")
        c.pump(100)
        c.fm1_buttons("ENV")
        c.pump(1300)
        c.fm1_buttons()
        c.pump(100)
        self.assertEqual(self.value("direct_connected"), 0)
        new = old[-1][:]
        new[6] = 1
        new[8] = 4
        c._fm1_sysex(new)
        c.pump(100)
        self.assertEqual(self.value("rack_kit_bars"), 1)
        c.fm1_tap("GLO")
        c.pump(100)
        c.fm1_turn("SELECT", 1 - self.value("mixer_selected"))
        c.pump(100)
        self.assertEqual(self.mixer_type(), 4)

    def test_standalone_mixer_track_two_type_follows_bass_picker(self):
        c = self.c
        c.rhythm_tap(8)
        c.rhythm_tap(1)
        c.rhythm_press(1, True)
        c.pump(800)
        c.rhythm_press(1, False)
        c.pump(300)
        self.assertEqual(self.value("track_two_picker"), 1)
        c.fm1_turn("SELECT", 1)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(300)
        self.assertEqual(self.value("track_two_bass"), 1)
        self.open_mixer()
        c.fm1_turn("SELECT", 1 - self.value("mixer_selected"))
        c.pump(100)
        self.assertEqual(self.mixer_type(), 4)

    def test_standalone_mixer_formant_fader_only_trims_native_track_eight(self):
        self.c.close()
        c = self.c = Chain(self.host, {}, card=CARD, hub=True, track8_module="formant")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        self.tap_drum_row()
        self.assertEqual(self.value("hf_state"), 2)
        self.open_mixer()
        c.fm1_turn("SELECT", 7 - self.value("mixer_selected"))
        c.pump(100)
        self.assertEqual(self.mixer_type(), 8)
        start = len(c.to_rhythm)
        c.fm1_turn("K1", -10)
        c.pump(300)
        self.assertEqual(self.trims(start), kit_trim(90, [7]))

    def test_kit_fader_trims_every_native_track_from_its_saved_level(self):
        self.tap_drum_row()
        self.open_mixer()
        c = self.c
        c.fm1_turn("SELECT", -7)        # the kit's channel
        c.pump(100)
        self.assertEqual(self.value("mixer_selected"), 0)
        sent = len(c.to_rhythm)
        c.fm1_turn("K1", -10)
        c.pump(300)
        self.assertEqual(self.trims(sent), kit_trim(90, range(8)))
        self.assertEqual(self.value("mixer_level"), 90)
        sent = len(c.to_rhythm)
        c.fm1_turn("K1", 10)
        c.pump(300)
        self.assertEqual(self.trims(sent), kit_trim(100, range(8)), "back to each track's saved level")

    def test_a_rhythm_knob_turns_the_kit_fader_too(self):
        self.tap_drum_row()
        self.open_mixer()
        c = self.c
        sent = len(c.to_rhythm)
        for msg in [[0xAF, 80, 64 - 20]]:  # knob 1, 20 detents down: what Buddy Grid sends
            c._hub_in(msg)
        c.pump(300)
        self.assertEqual(self.trims(sent), kit_trim(80, range(8)))

    def test_no_trim_before_the_saved_levels_are_known(self):
        self.open_mixer()
        c = self.c
        c.fm1_turn("SELECT", -7)
        c.pump(100)
        sent = len(c.to_rhythm)
        c.fm1_turn("K1", -10)
        c.pump(300)
        self.assertEqual(self.trims(sent), [], "a guess would overwrite the project's mix")
        self.assertEqual(self.value("mixer_level"), 100)

    def open_kit_fader(self):
        self.tap_drum_row()
        self.open_mixer()
        self.c.fm1_turn("SELECT", -7)
        self.c.pump(100)
        self.assertEqual(self.value("mixer_selected"), 0)

    def assert_trim_refused(self, message):
        c = self.c
        start = len(c.to_rhythm)
        c.fm1_turn("K1", -10)
        c.pump(100)
        self.assertEqual(self.trims(start), [])
        self.assertEqual(self.value("mixer_level"), 100)
        self.assertEqual(self.value("cb_band_hash"), text_hash(message))
        # The physical Rhythm knob must obey the same complete-fanout guard.
        words = c.rhythm.knob(0, -10)
        self.assertIn([0xAF, 80, 54], words)
        for msg in words:
            c._hub_in(msg)
        c.pump(100)
        self.assertEqual(self.trims(start), [])
        self.assertEqual(self.value("mixer_level"), 100)

    def test_kit_trim_refuses_shared_channel_then_retries_after_remap(self):
        c = self.c
        c.rhythm.channels = (0, 0, 2, 3, 4, 5, 6, 7)
        self.open_kit_fader()
        self.assert_trim_refused("Channel shared by tracks")
        c.rhythm_tap(14)
        c.pump(100)
        c.rhythm.channels = tuple(range(8))
        self.open_kit_fader()
        start = len(c.to_rhythm)
        c.fm1_turn("K1", -10)
        c.pump(300)
        self.assertEqual(self.trims(start), kit_trim(90, range(8)))
        self.assertEqual(self.value("mixer_level"), 90)

    def test_kit_trim_refuses_reserved_project_channel(self):
        self.c.rhythm.channels = (*range(7), 15)
        self.open_kit_fader()
        self.assert_trim_refused("Check track MIDI channel")

    def test_kit_trim_refuses_disabled_channel_without_partial_fanout(self):
        self.c.rhythm.channels = (*range(7), 127)
        self.open_kit_fader()
        self.assert_trim_refused("Check track MIDI channel")

    def test_kit_trim_refuses_channel_shared_with_excluded_formant(self):
        self.c.close()
        c = self.c = Chain(self.host, {}, card=CARD, hub=True, track8_module="formant")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        c.rhythm.channels = (*range(7), 0)
        self.open_kit_fader()
        self.assertEqual(self.value("hf_state"), 2)
        self.assert_trim_refused("Channel shared by tracks")
        c.rhythm_tap(14)
        c.pump(100)
        c.rhythm.channels = tuple(range(8))
        self.open_kit_fader()
        start = len(c.to_rhythm)
        c.fm1_turn("K1", -10)
        c.pump(300)
        self.assertEqual(self.trims(start), kit_trim(90, range(7)))
        self.assertEqual(self.value("mixer_level"), 90)

    def mixer_footer(self):
        c = self.c
        frame = Path(c.out_dir.name) / "mixer-footer.rgb565"
        c.fm1_cmd("fbdump " + str(frame), lambda t: t.startswith("ok"))
        return frame.read_bytes()[206*240*2:236*240*2]

    def test_kit_trim_refusal_draws_in_mixer_and_restores_hints(self):
        c = self.c
        c.rhythm.channels = (0, 0, 2, 3, 4, 5, 6, 7)
        self.open_kit_fader()
        c.pump(3000)
        normal = self.mixer_footer()
        self.assertEqual(len(normal), 30*240*2)
        c.fm1_turn("K1", -10)
        c.pump(100)
        self.assertEqual(self.value("cb_band_hash"), text_hash("Channel shared by tracks"))
        self.assertNotEqual(self.mixer_footer(), normal, "refusal must be visible on actual Mixer LCD")
        c.pump(2800)
        self.assertEqual(self.mixer_footer(), normal, "hints return when refusal expires")
        self.assertEqual(self.value("mixer_open"), 1)

    def test_kit_trim_busy_usb_refuses_until_deliberate_retry(self):
        c = self.c
        self.open_kit_fader()
        c.pump(3000)
        hints = self.mixer_footer()
        start = len(c.to_rhythm)
        self.assertEqual(c.fm1_cmd("usbh room 7", lambda t: t.startswith(("ok", "fail")))[-1], "ok")
        self.assert_trim_refused("USB busy - turn again")
        self.assertEqual(c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))[-1], "ok")
        c.pump(200)
        self.assertEqual(self.trims(start), [])
        c.fm1_turn("K1", -10)
        c.pump(300)
        self.assertEqual(self.trims(start), kit_trim(90, range(8)))
        self.assertEqual(self.value("mixer_level"), 90)
        self.assertEqual(self.mixer_footer(), hints, "successful retry clears the refusal at once")

    def test_return_level_stays_on_the_fm1(self):
        self.tap_drum_row()
        self.open_mixer()
        c = self.c
        c.fm1_turn("SELECT", -7)
        c.pump(100)
        sent = len(c.to_rhythm)
        c.fm1_turn("K2", -6)
        c.pump(300)
        self.assertEqual(self.trims(sent), [])
        self.assertEqual(self.value("mixer_return"), 94)

    def test_held_mixer_turn_pans_a_wts_slot(self):
        c = self.c
        c.rhythm_tap(8)                 # Sample, then 3: Choose engine on Track 3
        c.rhythm_tap(2)
        c.pump(200)
        c.fm1_tap("SEL")                # WTS, the first engine offered
        c.pump(200)
        self.assertEqual(self.value("track_kind3"), 2, c.hub_log_text())
        self.open_mixer()
        c.rhythm_press(14)              # hold Mixer and turn knob 3 (AF 50)
        c.pump(30)
        for msg in c.rhythm.knob(2, 5):
            c._hub_in(msg)
        c.pump(200)
        c.rhythm_press(14, False)
        c.pump(300)
        self.assertEqual(self.value("mixer_open"), 1, "the mixer stays open")
        c.fm1_turn("SELECT", 2 - self.value("mixer_selected"))
        c.pump(100)
        self.assertEqual(self.value("mixer_selected"), 2)
        self.assertEqual(self.value("mixer_pan"), 5, "Track 3's WTS panned right")
        self.assertEqual(self.value("mixer_level"), 100, "its level unchanged")

    def test_start_on_the_fm1_organ_page_sets_its_rotor(self):
        c = self.c
        c.fm1_tap("SEL")                  # the FM-1's own engines
        c.pump(100)
        c.fm1_turn("SELECT", 5)           # Organ
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(100)
        self.assertEqual(self.value("cb_page"), CB_ORGAN)
        speed = self.value("organ_speed")
        c._hub_in([0xAF, 111, 64 + 10])  # Rhythm Start, 10 detents up
        c.pump(100)
        self.assertEqual(self.value("organ_speed"), min(127, speed + 10))
        c._hub_in([0xAF, 111, 64 - 3])
        c.pump(100)
        self.assertEqual(self.value("organ_speed"), min(127, speed + 10) - 3)


NOTE, MIXER = 9, 14


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubArpChain(unittest.TestCase):
    """Mixer held + Note opens the ARP of the synth in front, Track 3's hub Bass or Track 2's WTS."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def arp(self):
        return self.c.fm1_value("cb_arp_open"), self.c.fm1_value("cb_arp_mode")

    def mixer_note(self):
        c = self.c
        for button, down in ((MIXER, True), (NOTE, True), (NOTE, False), (MIXER, False)):
            c.rhythm_press(button, down)
            c.pump(30)
        c.pump(300)
        return [m for ms, way, m in c.hub_log if way == "R->F" and m[:2] == [0xAF, 92]]

    def test_mixer_note_opens_the_hub_bass_arp_and_wts_keeps_its_own(self):
        c = self.c
        c.rhythm_tap(8)                  # Sample
        c.rhythm_tap(2)                  # number 3: Choose engine on the FM-1
        c.pump(200)
        c.fm1_turn("SELECT", 2)          # WTS -> Resample -> Bass
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(200)
        self.assertEqual(c.fm1_value("track_kind3"), 4, "Track 3 is Bass on the hub")
        self.assertEqual(self.arp(), (0, 0))
        self.assertEqual(self.mixer_note()[-1], [0xAF, 92, 2])
        self.assertEqual(self.arp(), (1, 0), "Bass ARP open, mode unchanged")
        self.assertEqual(c.fm1_value("mixer_open"), 0, "not a plain Mixer tap")
        c.fm1_turn("SELECT", 1)
        c.pump(100)
        self.assertEqual(self.arp(), (1, 1), "SELECT sets Up")
        c.fm1_tap("HOME")
        c.pump(100)
        self.assertEqual(self.arp()[0], 0)
        c.rhythm_tap(1)                  # number 2: Track 2 WTS
        c.pump(200)
        self.assertEqual(self.mixer_note()[-1], [0xAF, 92, 1])
        self.assertEqual(self.arp(), (1, 0), "WTS opens its own ARP, still Off")


CB_ORGAN = 16
PLAY, SAMPLE, VELOCITY = 17, 8, 10      # Rhythm buttons
LOW_C, C1 = 24, 36                       # the 303 keyboard's lower C


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubPanicChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, track8_module="303", hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def taps(self, gap_ms):
        c = self.c
        c.rhythm_tap(PLAY)
        c.pump(gap_ms)
        c.rhythm_tap(PLAY)
        c.pump(300)

    def all_notes_off(self, since):
        return {m[0] & 15 for m in self.c.to_rhythm[since:] if len(m) == 3 and m[0] & 0xF0 == 0xB0 and m[1] == 123}

    def test_double_tap_stop_sends_all_notes_off_to_every_rhythm_channel(self):
        c = self.c
        since = len(c.to_rhythm)
        self.taps(800)
        self.assertEqual(self.all_notes_off(since), set(), "two taps far apart are only transport")
        since = len(c.to_rhythm)
        self.taps(100)
        self.assertEqual(self.all_notes_off(since), set(range(16)), c.hub_log_text())

    def test_the_panic_releases_the_303(self):
        c = self.c
        c.rhythm_tap(SAMPLE)
        c.pump(100)
        c.rhythm_tap(VELOCITY)            # the 303 keyboard
        c.pump(200)
        notes = len(c.rhythm.notes)
        c.rhythm_pad(LOW_C, 100)
        c.pump(100)
        self.assertEqual(c.rhythm.notes[notes:], [(7, C1, 100)])
        self.taps(100)
        self.assertEqual(c.rhythm.notes[-1], (7, C1, 0), "the 303 note released")


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubKitChain(unittest.TestCase):
    """The kit's layout, state and bar count on the hub: Buddy Grid's AF 56..66, AF 112 and
    AF 110 reach the FM-1 without the bridge's SysEx 63, 62 and rack."""
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def start(self, ends=None):
        c = self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.rhythm.ends = ends or {}
        c.pump(1500)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)                 # number 1: the drum kit
        c.pump(300)
        return c

    def value(self, key):
        return self.c.fm1_value(key)

    def rec_and(self, key):
        c = self.c
        c.rhythm_press(REC)
        c.pump(30)
        c.rhythm_tap(key)
        c.rhythm_press(REC, False)
        c.pump(300)

    def positions(self):
        return [self.value(f"kit_pos{k}") for k in range(8)]

    def test_the_layout_editor_shows_on_the_fm1(self):
        c = self.start()
        c.rhythm_tap(PATTERN_SETTINGS)
        c.pump(200)
        self.assertEqual(self.value("cb_page"), CB_KIT, c.hub_log_text())
        self.assertEqual(self.value("layout_edit"), 1)
        self.assertEqual(self.positions(), DEFAULT)
        c.rhythm_tap(1)                 # number 2: 3-3-2
        c.pump(200)
        self.assertEqual(self.value("layout_shape"), 1)
        self.assertEqual(self.positions(), THREE_THREE_TWO)
        c.rhythm_tap(PATTERN_SETTINGS)  # editing ends
        c.pump(200)
        self.assertEqual(self.value("layout_edit"), 0)
        self.assertEqual(self.positions(), THREE_THREE_TWO)
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_a_saved_layout_goes_back_into_buddy_grid_after_a_restart(self):
        # Roadmap item 9: over the bridge, web/jacquard-record.js kitControl stages the saved
        # layout and restarts the module. On the hub the FM-1 does it (firmware/hub-layout.h).
        c = self.start()
        c.card.accept_writes = True
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        c.rhythm_tap(PATTERN_SETTINGS)
        c.pump(200)
        c.rhythm_tap(1)                 # 3-3-2
        c.pump(200)
        c.rhythm_tap(PATTERN_SETTINGS)  # editing ends: Buddy Grid says the layout is saved
        c.pump(1000)
        self.assertEqual(self.positions(), THREE_THREE_TWO)
        # Retain the layout in the confirmed project's file, not an anonymous
        # previous-link cache. An unplug alone cannot prove which project loaded.
        self.assertEqual(self.value("cb_page"), CB_KIT)
        c.fm1_tap("SAVE")
        c.pump(4000)
        self.assertEqual(len(c.card.written), 1)
        baseline_writes = list(c.card.writes)
        # The Rhythm powers off and on (here: its USB link drops, and its module loads again from
        # the card): Buddy Grid boots with the default layout and doesn't announce it.
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(300)
        c.rhythm.cpu.mem_write(0x400, bytes(c.rhythm.image))
        c.rhythm.start()
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(1500)
        self.assertEqual(c.rhythm.restarts, 0)
        c.to_bridge("rhythm", [0xcf, 5])  # reselect the saved project after the link returns
        c.pump(100)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)                 # the idle kit comes to the front
        c.pump(4000)
        self.assertEqual(c.rhythm.restarts, 1, c.hub_log_text()[-4000:])
        self.assertEqual(self.positions(), THREE_THREE_TWO, "Buddy Grid announced the saved layout")
        self.assertEqual(self.value("layout_shape"), 1)
        # Only once: the kit in front again restarts nothing.
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)
        c.pump(1500)
        self.assertEqual(c.rhythm.restarts, 1)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.card.writes, baseline_writes)

    def test_save_on_finger_drums_keeps_the_layout_on_the_card(self):
        # The layout rides in the project's parts file (hub-parts-file.h, flags bit 1). After
        # both units power off and on (a fresh rig with the same card), the parts load reads it
        # and the kit in front puts the layout back into Buddy Grid.
        c = self.start()
        c.card.accept_writes = True     # this synthetic card, never a real one
        c._hub_in([0xCF, 5])            # the Rhythm announces its project, as it does on load
        c.pump(100)
        c.rhythm_tap(PATTERN_SETTINGS)
        c.pump(200)
        c.rhythm_tap(1)                 # 3-3-2
        c.pump(200)
        c.rhythm_tap(PATTERN_SETTINGS)  # editing ends; the FM-1 stays on Finger Drums
        # The kit page now reads project 5's parts file first (none yet) and checks the layout;
        # SAVE inside that card job's quiet window would answer "Rhythm busy - try again".
        c.pump(1000)
        self.assertEqual(self.value("cb_page"), CB_KIT)
        c.fm1_tap("SAVE")
        c.pump(3000)
        written = {slot: c.card.samples[slot] for slot, _, ok in c.card.written if ok and slot in c.card.samples}
        self.assertEqual(len(written), 1, c.hub_log_text()[-3000:])
        c.close()
        c = self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.samples.update(written)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(2)                 # Track 3 in front: the FM-1 reads the project's parts file
        c.pump(3000)
        self.assertEqual(self.value("layout_saved") & 1, 1, "the layout came back with the parts file")
        self.assertEqual(c.rhythm.restarts, 0)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)                 # the idle kit in front: the layout goes back
        c.pump(3000)
        self.assertEqual(c.rhythm.restarts, 1, c.hub_log_text()[-3000:])
        self.assertEqual(self.positions(), THREE_THREE_TWO)
        self.assertEqual(c.card.writes, [])

    def test_a_layout_saved_this_session_restarts_nothing(self):
        c = self.start()
        c.rhythm_tap(PATTERN_SETTINGS)
        c.rhythm_tap(1)
        c.rhythm_tap(PATTERN_SETTINGS)  # saved, and already in Buddy Grid
        c.pump(300)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(0)
        c.pump(1500)
        self.assertEqual(c.rhythm.restarts, 0)

    def test_k1_on_the_fm1_kit_page_picks_replace_and_overdub(self):
        # Roadmap item 5: over the bridge, K1 on the FM-1's kit page reaches the module through
        # web/jacquard-live.js kitGesture (AF 117 14/15). On the hub the FM-1 stages the capture
        # flags itself (hub-layout.h) and restarts Buddy Grid once per change.
        c = self.start()
        c.rhythm_pad(20)                # a kit pad: the FM-1 opens its kit page
        c.pump(60)
        c.rhythm_pad(20, 0)
        c.pump(600)
        self.assertEqual(self.value("cb_page"), CB_KIT, c.hub_log_text()[-2000:])
        c.fm1_turn("K1", 1)
        c.pump(1500)
        self.assertEqual(c.rhythm.restarts, 1, c.hub_log_text()[-3000:])
        self.assertTrue(c.rhythm.status()["capture"] & REPLACE, "the module records in Replace")
        self.assertTrue(self.value("kit_flags") & REPLACE, "the FM-1 shows Replace")
        c.fm1_turn("K1", 1)             # Replace again: nothing to change
        c.pump(1500)
        self.assertEqual(c.rhythm.restarts, 1)
        c.fm1_turn("K1", -1)
        c.pump(1500)
        self.assertEqual(c.rhythm.restarts, 2)
        self.assertFalse(c.rhythm.status()["capture"] & REPLACE, "back to Overdub")
        self.assertEqual(c.card.writes, [])

    def test_rec_and_8_shows_replace_on_the_fm1(self):
        c = self.start()
        self.assertFalse(self.value("kit_flags") & REPLACE)
        self.rec_and(REPLACE_KEY)
        self.assertTrue(self.value("kit_flags") & REPLACE, c.hub_log_text())
        self.rec_and(OVERDUB_KEY)
        self.assertFalse(self.value("kit_flags") & REPLACE)

    def test_the_kit_bar_count_reaches_the_mixer_rack(self):
        for ends, bars in (({}, 1), ({2: 31}, 2)):     # Track 3 running steps 1-32 makes two bars
            with self.subTest(bars=bars):
                c = self.start(ends)
                for _ in range(60):
                    c.pump(100)
                    if self.value("rack_kit_bars"):
                        break
                self.assertEqual(self.value("rack_kit_bars"), bars, c.hub_log_text())
                c.close()
