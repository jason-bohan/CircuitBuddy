"""Formant on the Rhythm's Track 8 from Buddy Grid on the test hub (no bridge),
firmware/hub-formant.h. The FM-1 asks the Rhythm's card which engine owns Track 8, as
web/formant-live.js does over the bridge. With the stock Formant engine there, Sample + 8
opens the FM-1's Formant page seeded from the project's Track 8, which the FM-1 reads
itself; its knobs and Buddy Grid's keyboard then play and shape Track 8 on its channel.
Without Formant, Sample + 8 opens Choose engine as before."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from test_hub_track8_ownership import text_hash

try:
    import unicorn
except ImportError:
    unicorn = None

SAMPLE = 8                          # Rhythm button
CB_SLOT, CB_FORMANT = 12, 17        # FM-1 pages: Choose engine, Formant
TRACK8 = 7                          # Track 8's MIDI channel (0-based) on the stand-in
ENGINE_STATUS = [0xF0, 0, 0x20, 0x29, 0, 0x60, 0x10, 0x0B, 0xF7]
CARD = {"name": "Voices", "slots": [0, 0, 0, 0, 0, 0, 0, 3], "volumes": [100] * 8,
        "tunes": [64] * 7 + [50], "starts": [0] * 7 + [20],
        "samples": [{"id": 0, "name": "Kick.wav", "pcm": [3000, -3000] * 40}]}


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubFormantChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def start(self, module):
        c = self.c = Chain(self.host, {}, card=CARD, hub=True, track8_module=module)
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])            # the Rhythm announces its project
        c.pump(100)
        return c

    def value(self, key):
        return self.c.fm1_value(key)

    def open_track8(self):
        c = self.c
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(7)                 # number 8
        c.pump(1500)

    def sent(self, since):
        return [m for m in self.c.to_rhythm[since:] if len(m) == 3 and m[0] & 15 == TRACK8 and m[0] < 0xF0]

    def test_the_fm1_asks_which_engine_owns_track_8(self):
        c = self.start("formant")
        self.assertIn(ENGINE_STATUS, c.to_rhythm, "the engine status question")
        self.assertEqual(self.value("hf_state"), 2, c.hub_log_text())

    def test_sample_8_opens_formant_from_the_project(self):
        self.start("formant")
        self.open_track8()
        self.assertEqual(self.value("cb_page"), CB_FORMANT, self.c.hub_log_text())
        self.assertEqual(self.value("formant_preset"), 3, "Track 8's sample slot")
        self.assertEqual(self.value("formant_morph"), 50, "Track 8's Tune")
        self.assertEqual(self.value("formant_attack"), 20, "Track 8's Start")

    def test_fm1_knobs_send_track_8_ccs(self):
        c = self.start("formant")
        self.open_track8()
        since = len(c.to_rhythm)
        c.fm1_turn("K1", 4)             # Vowel
        c.pump(200)
        self.assertEqual(self.value("formant_morph"), 54)
        self.assertIn([0xB0 | TRACK8, 21, 54], self.sent(since))

    def test_rhythm_knob_1_turns_the_vowel(self):
        c = self.start("formant")
        self.open_track8()
        since = len(c.to_rhythm)
        for msg in c.rhythm.knob(0, 5):     # Buddy Grid sends AF 96 (Tune) for knob 1
            c._hub_in(msg)
        c.pump(200)
        self.assertEqual(self.sent(since), [[0xB0 | TRACK8, 21, 55]])

    def test_unknown_macros_wait_for_the_rhythm(self):
        c = self.start("formant")
        self.open_track8()
        c.fm1_turn("SELECT", 2)         # Tail/Tone page: Sustain, Release
        c.pump(100)
        since = len(c.to_rhythm)
        c.fm1_turn("K1", 3)
        c.pump(100)
        self.assertEqual(self.sent(since), [], "Sustain's value is not known yet")
        c._hub_in([0xB0 | TRACK8, 24, 70])   # the Rhythm's own Sustain knob
        c.pump(100)
        c.fm1_turn("K1", 3)
        c.pump(100)
        self.assertIn([0xB0 | TRACK8, 24, 73], self.sent(since))

    def test_buddy_grid_keyboard_plays_track_8(self):
        c = self.start("formant")
        self.open_track8()
        since = len(c.to_rhythm)
        c.rhythm_pad(24)
        c.pump(100)
        c.rhythm_pad(24, 0)
        c.pump(100)
        notes = [m for m in self.sent(since) if m[0] & 0xE0 == 0x80]
        self.assertEqual([m[0] >> 4 for m in notes], [9, 8], self.c.hub_log_text())

    def room(self, packets):
        result = self.c.fm1_cmd(f"usbh room {packets}", lambda t: t.startswith(("ok", "fail")))
        self.assertEqual(result[-1], "ok")

    def test_formant_refused_fm1_vowel_does_not_advance_baseline(self):
        c = self.start("formant")
        self.open_track8()
        start = len(c.to_rhythm)
        self.assertEqual(self.value("formant_saved"), 1)
        self.room(0)
        c.fm1_turn("K1", 4)
        c.pump(100)
        self.assertEqual(self.value("formant_morph"), 50)
        self.assertEqual(self.value("formant_saved"), 1)
        self.assertEqual(self.value("cb_band_hash"), text_hash("USB busy - try again"))
        self.assertEqual(self.sent(start), [])
        self.room(-1)
        c.pump(300)
        self.assertEqual(self.sent(start), [])
        c.fm1_turn("K1", 1)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0xB7, 21, 51]])
        self.assertEqual(self.value("formant_morph"), 51)
        self.assertEqual(self.value("formant_saved"), 0)

    def test_formant_refused_rhythm_vowel_preserves_incoming_cc(self):
        c = self.start("formant")
        self.open_track8()
        start = len(c.to_rhythm)
        self.room(0)
        for msg in c.rhythm.knob(0, 5):
            c._hub_in(msg)
        c.pump(100)
        self.assertEqual(self.value("formant_morph"), 50)
        self.assertEqual(self.value("cb_band_hash"), text_hash("USB busy - try again"))
        self.assertEqual(self.sent(start), [])
        c._hub_in([0xB7, 21, 67])  # actual Rhythm-owned parameter update wins
        c.pump(50)
        self.assertEqual(self.value("formant_morph"), 67)
        self.room(-1)
        c.pump(200)
        self.assertEqual(self.sent(start), [])
        for msg in c.rhythm.knob(0, 1):
            c._hub_in(msg)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0xB7, 21, 68]])
        self.assertEqual(self.value("formant_morph"), 68)

    def test_formant_refused_preset_and_attack_keep_saved_values(self):
        c = self.start("formant")
        self.open_track8()
        start = len(c.to_rhythm)
        self.room(0)
        c.fm1_tap("SEL")
        c.pump(100)
        self.assertEqual(self.value("formant_preset"), 3)
        self.assertEqual(self.value("formant_saved"), 1)
        c.fm1_turn("SELECT", 1)  # Envelope page: Attack on K1
        c.pump(100)
        c.fm1_turn("K1", 4)
        c.pump(100)
        self.assertEqual(self.value("formant_attack"), 20)
        self.assertEqual(self.value("formant_saved"), 1)
        self.assertEqual(self.sent(start), [])
        self.room(-1)
        c.pump(200)
        self.assertEqual(self.sent(start), [])
        c.fm1_tap("SEL")
        c.pump(100)
        c.fm1_turn("K1", 1)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0xB7, 8, 4], [0xB7, 22, 21]])
        self.assertEqual(self.value("formant_preset"), 4)
        self.assertEqual(self.value("formant_attack"), 21)
        self.assertEqual(self.value("formant_saved"), 0)

    def test_formant_refused_known_extra_macro_keeps_last_observed_value(self):
        c = self.start("formant")
        self.open_track8()
        c._hub_in([0xB7, 26, 70])  # native Shift CC, Voice K2
        c.pump(50)
        self.assertEqual(self.value("formant_shift"), 70)
        start = len(c.to_rhythm)
        self.room(0)
        c.fm1_turn("K2", 5)
        c.pump(100)
        self.assertEqual(self.value("formant_shift"), 70)
        self.assertEqual(self.value("cb_band_hash"), text_hash("USB busy - try again"))
        self.assertEqual(self.sent(start), [])
        self.room(-1)
        c.pump(200)
        self.assertEqual(self.sent(start), [])
        c.fm1_turn("K2", 1)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0xB7, 26, 71]])
        self.assertEqual(self.value("formant_shift"), 71)

    def test_formant_one_packet_room_commits_only_first_control(self):
        c = self.start("formant")
        self.open_track8()
        c._hub_in([0xB7, 26, 70])
        c.pump(50)
        start = len(c.to_rhythm)
        self.room(1)
        c.fm1_turn("K1", 4)
        c.fm1_turn("K2", 5)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0xB7, 21, 54]])
        self.assertEqual(self.value("formant_morph"), 54)
        self.assertEqual(self.value("formant_saved"), 0)
        self.assertEqual(self.value("formant_shift"), 70)
        self.assertEqual(self.value("cb_band_hash"), text_hash("USB busy - try again"))
        self.room(-1)
        c.pump(200)
        self.assertEqual(self.sent(start), [[0xB7, 21, 54]])
        c.fm1_turn("K2", 1)
        c.pump(100)
        self.assertEqual(self.sent(start)[-1], [0xB7, 26, 71])
        self.assertEqual(self.value("formant_shift"), 71)

    def test_formant_refused_control_is_not_replayed_after_pack_switch(self):
        c = self.start("formant")
        self.open_track8()
        start = len(c.to_rhythm)
        self.room(0)
        c.fm1_turn("K1", 4)
        c.pump(100)
        self.assertEqual(self.value("formant_morph"), 50)
        self.pack_reply(8, "rings", 9)
        c.pump(100)
        self.room(-1)
        c.pump(700)
        self.assertEqual(self.track8_writes(start), [])
        self.assertEqual(self.value("hf_state"), 5)
        self.assertNotEqual(self.value("cb_page"), CB_FORMANT)

    def test_formant_releases_both_keyboards_after_usb_congestion(self):
        c = self.start("formant")
        self.open_track8()
        before = len(c.to_rhythm)
        pages = self.value("track_pages_used")
        self.assertEqual(self.value("hf_note_lease"), 0)
        c.fm1_key(5, 96)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(100)
        self.assertEqual(self.sent(before), [[0x97, 58, 96], [0x97, 29, 96]])
        self.assertEqual(self.value("hf_note_lease"), 1)
        self.assertEqual(self.value("track_pages_used"), pages + 1)
        start = len(c.to_rhythm)
        self.room(0)
        c.fm1_key(5, 0)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.sent(start), [])
        self.room(1)
        c.pump(50)
        self.assertEqual(len(self.sent(start)), 1)
        self.assertEqual(self.value("hf_note_lease"), 1)
        self.room(-1)
        c.pump(300)
        self.assertEqual(sorted(self.sent(start)), [[0x87, 29, 0], [0x87, 58, 0]])
        self.assertEqual(self.value("hf_note_lease"), 0)
        self.assertEqual(self.value("track_pages_used"), pages)
        c.pump(300)
        self.assertEqual(len(self.sent(start)), 2)
        start = len(c.to_rhythm)
        c.fm1_key(5, 96)
        c.pump(50)
        c.fm1_key(5, 0)
        c.pump(50)
        self.assertEqual(self.sent(start), [[0x97, 58, 96], [0x87, 58, 0]])

    def test_formant_dropped_attack_is_never_replayed_or_released(self):
        c = self.start("formant")
        self.open_track8()
        start = len(c.to_rhythm)
        self.room(0)
        c.fm1_key(5, 96)
        c.pump(100)
        self.room(-1)
        c.pump(100)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.sent(start), [])
        c.fm1_key(5, 96)
        c.pump(100)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0x97, 58, 96], [0x87, 58, 0]])

    def test_formant_reused_source_cannot_overwrite_pending_release(self):
        c = self.start("formant")
        self.open_track8()
        start = len(c.to_rhythm)
        c.fm1_key(5, 96)
        c.pump(100)
        self.room(0)
        c.fm1_key(5, 0)
        c.pump(100)
        c.fm1_key(5, 96)  # same physical source while old release is pending
        c.pump(100)
        self.room(-1)
        c.pump(100)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0x97, 58, 96], [0x87, 58, 0]])
        self.assertEqual(self.value("hf_note_lease"), 0)
        c.fm1_key(5, 96)
        c.pump(100)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.sent(start)[-2:], [[0x97, 58, 96], [0x87, 58, 0]])

    def test_formant_dropped_same_pitch_attack_does_not_release_other_source(self):
        c = self.start("formant")
        self.open_track8()
        start = len(c.to_rhythm)
        c.rhythm_pad(15)  # upper C, the same pitch as FM-1 key zero
        c.pump(100)
        self.assertEqual(self.sent(start), [[0x97, 53, 96]])
        self.room(0)
        c.fm1_key(0, 96)
        c.pump(100)
        self.room(-1)
        c.fm1_key(0, 0)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0x97, 53, 96]])
        c.rhythm_pad(15, 0)
        c.pump(100)
        self.assertEqual(self.sent(start), [[0x97, 53, 96], [0x87, 53, 0]])

    def test_formant_same_pitch_distinct_sources_keep_their_channels(self):
        c = self.start("formant")
        self.open_track8()
        start = len(c.to_rhythm)
        c.rhythm_pad(15)
        c.pump(100)
        self.pack_reply(7, "formant", 9)
        c.pump(100)
        c.fm1_key(0, 96)
        c.pump(100)
        self.assertEqual(self.track8_writes(start), [[0x97, 53, 96], [0x99, 53, 96]])
        self.room(0)
        c.fm1_key(0, 0)
        c.pump(100)
        self.room(-1)
        c.pump(100)
        self.assertEqual(self.track8_writes(start)[-1], [0x89, 53, 0])
        c.rhythm_pad(15, 0)
        c.pump(100)
        self.assertEqual(self.track8_writes(start)[-2:], [[0x89, 53, 0], [0x87, 53, 0]])

    def test_formant_pending_release_is_forgotten_on_unplug(self):
        c = self.start("formant")
        self.open_track8()
        c.fm1_key(5, 96)
        c.pump(100)
        start = len(c.to_rhythm)
        self.room(0)
        c.fm1_key(5, 0)
        c.pump(100)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(150)
        c.rhythm.pack = c.card.pack = 8
        c.rhythm.channels = (*range(7), 9)
        self.room(-1)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(400)
        c._hub_in([0xCF, 5])
        c.pump(200)
        self.open_track8()
        self.assertEqual(self.value("cb_page"), CB_FORMANT)
        self.assertEqual(self.track8_writes(start), [])
        self.assertEqual(self.value("hf_note_lease"), 0)
        c.fm1_key(5, 96)
        c.pump(100)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.track8_writes(start), [[0x99, 58, 96], [0x89, 58, 0]])

    def test_formant_pending_release_keeps_original_channel_on_pack_edge(self):
        c = self.start("formant")
        self.open_track8()
        c.fm1_key(5, 96)
        c.pump(100)
        before = len(c.to_rhythm)
        self.room(0)
        self.pack_reply(8, "rings", 9)
        c.pump(100)
        self.assertEqual(self.track8_writes(before), [])
        self.room(-1)
        c.pump(700)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.track8_writes(before), [[0x87, 58, 0]])

    def test_formant_release_survives_same_pack_channel_map_change(self):
        c = self.start("formant")
        self.open_track8()
        c.fm1_key(5, 96)
        c.pump(100)
        self.pack_reply(7, "formant", 9)
        c.pump(100)
        start = len(c.to_rhythm)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.track8_writes(start), [[0x87, 58, 0]])
        start = len(c.to_rhythm)
        c.fm1_key(5, 96)
        c.pump(100)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.track8_writes(start), [[0x99, 58, 96], [0x89, 58, 0]])

    def test_formant_sequencer_stop_releases_when_usb_room_returns(self):
        c = self.start("formant")
        self.open_track8()
        c.rhythm_tap(9)
        c.pump(400)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(100)
        start = len(c.to_rhythm)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertIn([0x97, 60, 96], self.sent(start))
        start = len(c.to_rhythm)
        self.room(0)
        c._hub_in([0xFC])
        c.pump(100)
        self.assertEqual(self.sent(start), [])
        self.room(-1)
        c.pump(300)
        self.assertEqual(self.sent(start), [[0x87, 60, 0]])

    def pack_reply(self, pack, module, channel=TRACK8):
        c = self.c
        c.rhythm.pack = c.card.pack = pack
        c.rhythm.track8_module = module
        c.rhythm.channels = (*range(7), channel)
        # Same settings reply as the real host protocol; do not pump yet.
        reply, = c.rhythm.receive([0xF0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xF7])
        c._hub_in(reply)

    def queued_formant_input(self):
        c = self.c
        for msg in c.rhythm.knob(0, 5) + c.rhythm.pad(24):
            c._hub_in(msg)

    def track8_writes(self, since):
        return [m for m in self.c.to_rhythm[since:]
                if len(m) == 3 and m[0] < 0xF0 and m[0] & 15 in (TRACK8, 9)]

    def test_pack_reply_retires_formant_before_queued_knob_and_pad(self):
        c = self.start("formant")
        self.open_track8()
        since = len(c.to_rhythm)
        self.pack_reply(8, "rings")
        self.queued_formant_input()  # actual module, same USB drain as settings
        c.pump(700)
        self.assertEqual(self.track8_writes(since), [])
        self.assertEqual(self.value("hf_state"), 5)
        self.assertNotEqual(self.value("cb_page"), CB_FORMANT)
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_same_pack_reply_preserves_formant_controls(self):
        c = self.start("formant")
        self.open_track8()
        since = len(c.to_rhythm)
        self.pack_reply(7, "formant")
        self.queued_formant_input()
        c.pump(200)
        self.assertEqual(self.sent(since), [[0xB7, 21, 55], [0x97, 29, 96]])
        self.assertEqual(self.value("cb_page"), CB_FORMANT)
        self.assertEqual(self.value("hf_state"), 2)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.sent(since)[-1], [0x87, 29, 0])

    def test_pack_reply_releases_both_held_keyboards_on_old_channel(self):
        c = self.start("formant")
        self.open_track8()
        before = len(c.to_rhythm)
        c.fm1_key(5, 96)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(100)
        self.assertEqual(self.sent(before), [[0x97, 58, 96], [0x97, 29, 96]])
        since = len(c.to_rhythm)
        self.pack_reply(8, "rings", 9)
        c.pump(700)
        self.assertEqual(sorted(self.track8_writes(since)), [[0x87, 29, 0], [0x87, 58, 0]])
        self.assertEqual(self.value("hf_state"), 5)
        # Later physical key-up must not be redirected to the new channel.
        since = len(c.to_rhythm)
        c.fm1_key(5, 0)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.track8_writes(since), [])

    def test_pack_reply_releases_playing_formant_part_and_closes_roll(self):
        c = self.start("formant")
        self.open_track8()
        c.rhythm_tap(9)  # actual Note grid
        c.pump(400)
        self.assertEqual(self.value("cb_page"), 10)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(100)
        since = len(c.to_rhythm)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertIn([0x97, 60, 96], self.sent(since))
        since = len(c.to_rhythm)
        self.pack_reply(8, "rings", 9)
        c._hub_in([0xF8])  # queued clock in the same drain
        c.pump(700)
        self.assertEqual(self.track8_writes(since), [[0x87, 60, 0]])
        self.assertNotEqual(self.value("cb_page"), 10)
        self.assertEqual(self.value("hf_state"), 5)
        since = len(c.to_rhythm)
        c._hub_in([0xFC])
        c.pump(100)
        self.assertEqual(self.track8_writes(since), [])

    def test_new_formant_owner_does_not_revive_old_project_part(self):
        c = self.start("formant")
        self.open_track8()
        c.rhythm_tap(9)
        c.pump(400)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(100)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertEqual(self.value("hub_part_plays"), 1)
        since = len(c.to_rhythm)
        self.pack_reply(8, "formant")
        c.pump(800)
        self.assertEqual(self.value("hf_state"), 2, "fresh engine status, not project confirmation")
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertEqual(self.sent(since), [[0x87, 60, 0]], "release old voice, no new note")
        self.assertEqual(self.value("hub_part_notes"), 1)
        self.assertEqual(self.value("hub_part_plays"), 1)
        self.assertNotEqual(self.value("cb_page"), 10)
        self.assertEqual(c.card.writes, [])

    def test_formant_reconnect_retires_old_page_and_held_routes(self):
        c = self.start("formant")
        self.open_track8()
        before = len(c.to_rhythm)
        c.fm1_key(5, 96)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(100)
        self.assertEqual(self.sent(before), [[0x97, 58, 96], [0x97, 29, 96]])
        since = len(c.to_rhythm)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(150)
        c.rhythm.pack = c.card.pack = 8
        c.rhythm.track8_module = "formant"
        c.rhythm.channels = (*range(7), 9)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(400)
        self.assertNotEqual(self.value("cb_page"), CB_FORMANT)
        c.fm1_key(5, 0)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(self.track8_writes(since), [], "no old notes retargeted to the new device")
        self.open_track8()
        self.assertEqual(self.value("hf_state"), 2, "new engine status is not applied project identity")
        self.assertNotEqual(self.value("cb_page"), CB_FORMANT)
        self.assertEqual(self.track8_writes(since), [])
        c._hub_in([0xCF, 5])
        c.pump(200)
        self.open_track8()
        self.assertEqual(self.value("cb_page"), CB_FORMANT)
        since = len(c.to_rhythm)
        c.fm1_key(5, 96)
        c.pump(100)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.track8_writes(since), [[0x99, 58, 96], [0x89, 58, 0]])
        self.assertEqual(c.card.writes, [])

    def test_queued_same_slot_formant_allows_old_releases_not_new_knob_or_notes(self):
        c = self.start("formant")
        self.open_track8()
        before = len(c.to_rhythm)
        c.fm1_key(5, 96)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(100)
        self.assertEqual(self.sent(before), [[0x97, 58, 96], [0x97, 29, 96]])
        since = len(c.to_rhythm)
        c._hub_in([0xCF, 69])  # same-slot request is not applied reload
        for msg in c.rhythm.knob(0, 5) + c.rhythm.pad(25):
            c._hub_in(msg)
        c.pump(100)
        c.fm1_key(6, 96)
        c.fm1_turn("K1", 3)
        c.pump(100)
        self.assertEqual(self.sent(since), [], "neither cut old notes nor start a new note/CC")
        c.fm1_key(5, 0)
        c.fm1_key(6, 0)
        c.rhythm_pad(24, 0)
        c.rhythm_pad(25, 0)
        c.pump(100)
        self.assertEqual(sorted(self.sent(since)), [[0x87, 29, 0], [0x87, 58, 0]])
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(100)
        self.assertNotEqual(self.value("cb_page"), CB_FORMANT)
        self.assertEqual(sorted(self.sent(since)), [[0x87, 29, 0], [0x87, 58, 0]])
        c._hub_in([0xFC])
        c.pump(30)
        c._hub_in([0xCF, 5])
        c.pump(200)
        self.open_track8()
        self.assertEqual(self.value("cb_page"), CB_FORMANT)
        since = len(c.to_rhythm)
        c.fm1_key(5, 96)
        c.pump(100)
        c.fm1_key(5, 0)
        c.pump(100)
        self.assertEqual(self.sent(since), [[0x97, 58, 96], [0x87, 58, 0]])
        self.assertEqual(c.card.writes, [])

    def test_queued_formant_part_releases_its_gate_without_repeating(self):
        c = self.start("formant")
        self.open_track8()
        c.rhythm_tap(9)
        c.pump(400)
        c.rhythm_pad(24)
        c.pump(60)
        c.rhythm_pad(24, 0)
        c.pump(100)
        c._hub_in([0xFA])
        c._hub_in([0xF8])
        c.pump(30)
        self.assertEqual(self.value("hub_part_plays"), 1)
        since = len(c.to_rhythm)
        c._hub_in([0xCF, 70])
        c.pump(100)
        self.assertEqual(self.sent(since), [])
        for _ in range(96):
            c._hub_in([0xF8])
            c.pump(12)
        self.assertEqual(self.sent(since), [[0x87, 60, 0]])
        self.assertEqual(self.value("hub_part_plays"), 1)
        self.assertEqual(self.value("hub_part_notes"), 1)
        self.assertEqual(c.card.writes, [])

    def test_applied_pc_releases_old_held_formant_without_transport_edge(self):
        c = self.start("formant")
        self.open_track8()
        c.fm1_key(5, 96)
        c.pump(100)
        c.rhythm_pad(24)
        c.pump(100)
        since = len(c.to_rhythm)
        c._hub_in([0xCF, 69])
        c.pump(100)
        self.assertEqual(self.sent(since), [])
        c._hub_in([0xCF, 5])  # same slot actually reloads, no Start or Stop
        c.pump(800)
        self.assertEqual(sorted(self.sent(since)), [[0x87, 29, 0], [0x87, 58, 0]])
        c.fm1_key(5, 0)
        c.rhythm_pad(24, 0)
        c.pump(100)
        self.assertEqual(sorted(self.sent(since)), [[0x87, 29, 0], [0x87, 58, 0]])
        self.assertEqual(c.card.writes, [])

    def test_without_formant_sample_8_opens_choose_engine(self):
        self.start(None)
        self.assertEqual(self.value("hf_state"), 3, "no answer: not Formant")
        self.open_track8()
        self.assertEqual(self.value("cb_page"), CB_SLOT)
        self.assertEqual(self.value("slot_number"), 7)


if __name__ == "__main__":
    unittest.main()
