"""Hub item 2: Track 8 engine ownership guard on the computerless FM-1 picker (#816).

Drives the compiled FM-1 host and shipped Buddy Grid module on the two-way test hub
(no laptop bridge). Mirrors the bridge contract in tests/linked/test_engine_pick_chain.py
and web/rhythm-engine-status.js:
- A pack publishing Formant reserves Track 8 for Formant (Sample + 8 opens Formant,
  holding 8 stays locked to Formant, other tracks cannot take a duplicate Formant).
- A pack publishing Rings, 303, FM, or a custom engine reserves Track 8 by name and
  refuses FM-1 assignment from both faces while leaving Tracks 3-7 editable.
- Missing, delayed, wrong-pack, or in-flight replies keep Track 8 unverified/checking,
  refuse both faces, retry on a new attempt when unverified, and never apply a previously
  refused choice once verified.
- A verified sample-only pack reopens Track 8 for a fresh FM-1 or Rhythm assignment.
- Pack changes invalidate the previous Track 8 ownership and saved CB Parts racks never
  overwrite an owned or unverified Track 8."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from rhythm_standin import SDK, engine_status  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

SAMPLE = 8
CB_SLOT, CB_BASS, CB_ORGAN, CB_FORMANT = 12, 13, 16, 17
BASS, ORGAN, FORMANT = 4, 7, 8
HF_CHECKING, HF_FORMANT, HF_UNVERIFIED, HF_SAMPLES, HF_OWNED = 1, 2, 3, 4, 5
ENGINE_STATUS = [0xF0, *SDK, 0x10, 0x0B, 0xF7]
CARD = {"name": "Voices", "slots": [0, 0, 0, 0, 0, 0, 0, 3], "volumes": [100] * 8,
        "tunes": [64] * 7 + [50], "starts": [0] * 7 + [20],
        "samples": [{"id": 0, "name": "Kick.wav", "pcm": [3000, -3000] * 40}]}


def text_hash(text):
    h = 0
    for b in text.encode("ascii"):
        h = (h * 31 + b) & 0xFFFFFFFF
    return h & 0x7FFFFFFF


def custom_engine_status(pack, kind=9, crc=0xCAFEBABE, label=b"AcidLab"):
    reply = [0] * 253
    reply[:11] = [0xF0, *SDK, 0x10, 0x0B, 69, 5, 29]
    reply[151], reply[154], reply[241], reply[252] = kind, 3, 1, 0xF7
    b = bytearray(48)
    b[0:4] = b"EOP1"
    b[8], b[9], b[16], b[17] = 1, kind, pack, kind
    b[12:16] = b[20:24] = struct.pack("<I", crc)
    b[40:40 + len(label)] = label[:8]
    for i in range(12):
        w, = struct.unpack_from("<I", b, 4 * i)
        for j in range(5):
            reply[11 + 5 * i + j] = (w >> (28 - 7 * j)) & 127
    return reply


def settings_reply(pack, channels=tuple(range(8))):
    reply = [0xF0, 0x00, 0x20, 0x29, 0x01, 0x63, 0x09, *channels] + [0] * 10
    reply[25:] = [pack, 0xF7]
    return reply


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubTrack8Ownership(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def start(self, module, pack=7):
        c = Chain(self.host, {}, pack=pack, card=CARD, hub=True, track8_module=module)
        self.addCleanup(c.close)
        c.pump(1500)
        return c

    def hold(self, c, index):
        for msg in c.rhythm.button(index, True):
            c.to_bridge("rhythm", msg)
        c.pump(600)

    def browse(self, c, steps):
        for _ in range(abs(steps)):
            for msg in c.rhythm.knob(1, 4 if steps > 0 else -4):
                c.to_bridge("rhythm", msg)
            c.pump(120)

    def release(self, c, index):
        for msg in c.rhythm.button(index, False):
            c.to_bridge("rhythm", msg)
        c.pump(300)

    def attempt_track8_both_faces(self, c):
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(7)
        c.pump(150)
        self.assertEqual(c.fm1_value("cb_page"), CB_SLOT)
        self.assertEqual(c.fm1_value("slot_number"), 7)
        c.fm1_turn("SELECT", 2)         # WTS -> Resample -> Bass
        c.pump(60)
        c.fm1_tap("SEL")
        c.pump(120)
        self.assertEqual(c.fm1_value("track_kind8"), 0)
        self.assertEqual(c.fm1_value("cb_page"), CB_SLOT)
        before_kind = c.fm1_value("slot_kind")
        self.hold(c, 7)
        self.browse(c, 2)
        self.assertEqual(c.fm1_value("slot_kind"), before_kind, "refused hold must not step slot_kind")
        self.release(c, 7)
        self.assertEqual(c.fm1_value("track_kind8"), 0)
        self.assertEqual(c.fm1_value("cb_page"), CB_SLOT)

    def test_formant_pack_locks_track_8_picker_and_protects_other_tracks(self):
        c = self.start("formant")
        self.assertEqual(c.fm1_value("hf_state"), HF_FORMANT, c.hub_log_text())
        self.assertEqual(c.fm1_value("hf_owner_hash"), text_hash("Formant"))
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(7)
        c.pump(1500)
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT, c.hub_log_text())
        # Holding Track 8 on a Formant pack opens Choose engine locked to Formant only.
        self.hold(c, 7)
        self.assertEqual(c.fm1_value("cb_page"), CB_SLOT)
        self.assertEqual(c.fm1_value("slot_number"), 7)
        self.assertEqual(c.fm1_value("slot_kind"), FORMANT)
        self.browse(c, -2)
        self.assertEqual(c.fm1_value("slot_kind"), FORMANT, "Rhythm browse cannot leave Formant on Track 8")
        c.fm1_turn("SELECT", -3)
        c.pump(60)
        self.assertEqual(c.fm1_value("slot_kind"), FORMANT, "FM-1 SELECT cannot leave Formant on Track 8")
        self.release(c, 7)
        c.pump(200)
        self.assertEqual(c.fm1_value("cb_page"), CB_FORMANT)
        self.assertEqual(c.fm1_value("track_kind8"), 0)
        # Other tracks keep their normal FM-1 picker and stop at Organ (no second Formant).
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(2)
        c.pump(150)
        self.assertEqual(c.fm1_value("cb_page"), CB_SLOT)
        c.fm1_turn("SELECT", 8)
        c.pump(60)
        self.assertEqual(c.fm1_value("slot_kind"), ORGAN, "Tracks 3-7 must not offer a duplicate Formant")
        c.fm1_tap("SEL")
        c.pump(120)
        self.assertEqual(c.fm1_value("track_kind3"), ORGAN)
        self.assertEqual(c.fm1_value("cb_page"), CB_ORGAN)
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_non_formant_stock_engines_reserve_track_8_without_replacing_it(self):
        for module, label in (("rings", "Rings"), ("303", "303"), ("fm", "FM")):
            with self.subTest(module=module):
                c = self.start(module)
                self.assertEqual(c.fm1_value("hf_state"), HF_OWNED, c.hub_log_text())
                self.assertEqual(c.fm1_value("hf_owner_hash"), text_hash(label))
                self.attempt_track8_both_faces(c)
                self.assertEqual(
                    c.fm1_value("cb_band_hash"),
                    text_hash(f"Track 8 is reserved for {label}; no hub controls."),
                )
                # Track 3 remains editable while Track 8 stays protected.
                c.rhythm_tap(SAMPLE)
                c.rhythm_tap(2)
                c.pump(100)
                c.fm1_turn("SELECT", 2)
                c.pump(60)
                c.fm1_tap("SEL")
                c.pump(120)
                self.assertEqual((c.fm1_value("track_kind3"), c.fm1_value("track_kind8")), (BASS, 0))
                self.assertEqual(c.rhythm.pattern_writes, [])

    def test_custom_published_engine_reserves_track_8_by_label_or_fallback(self):
        for label, expected in ((b"AcidLab", "AcidLab"), (b" bad!", "published engine")):
            with self.subTest(expected=expected):
                c = self.start(None)
                self.assertEqual(c.fm1_value("hf_state"), HF_UNVERIFIED)
                c._hub_in(custom_engine_status(7, label=label))
                c.pump(120)
                self.assertEqual(c.fm1_value("hf_state"), HF_OWNED)
                self.assertEqual(c.fm1_value("hf_owner_hash"), text_hash(expected))
                self.attempt_track8_both_faces(c)
                self.assertEqual(
                    c.fm1_value("cb_band_hash"),
                    text_hash(f"Track 8 is reserved for {expected}; no hub controls."),
                )
                self.assertEqual(c.fm1_value("track_kind8"), 0)

    def test_delayed_wrong_pack_and_inflight_replies_refuse_both_faces_then_rings_locks(self):
        c = self.start(None)
        self.assertEqual(c.fm1_value("hf_state"), HF_UNVERIFIED)
        queries_before = c.to_rhythm.count(ENGINE_STATUS)
        self.attempt_track8_both_faces(c)
        self.assertGreater(c.to_rhythm.count(ENGINE_STATUS), queries_before, "unverified attempt retries status")
        # Previous pack's sample-only reply must be ignored.
        c._hub_in(engine_status("samples", 6))
        c.pump(120)
        self.assertIn(c.fm1_value("hf_state"), (HF_CHECKING, HF_UNVERIFIED))
        # In-flight / unstable Rings replies must also be ignored.
        rings = engine_status("rings", 7)
        for pos, val in ((152, 1), (153, 5), (155, 1), (221, 1), (241, 0)):
            bad = list(rings)
            bad[pos] = val
            c._hub_in(bad)
            c.pump(60)
            self.assertIn(c.fm1_value("hf_state"), (HF_CHECKING, HF_UNVERIFIED), f"accepted unstable byte {pos}={val}")
        self.attempt_track8_both_faces(c)
        # Valid active-pack Rings reply locks Track 8 without applying any refused choice.
        c._hub_in(rings)
        c.pump(150)
        self.assertEqual(c.fm1_value("hf_state"), HF_OWNED)
        self.assertEqual(c.fm1_value("hf_owner_hash"), text_hash("Rings"))
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Track 8: Rings."))
        self.assertEqual(c.fm1_value("track_kind8"), 0)
        self.attempt_track8_both_faces(c)
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_verified_sample_only_reopens_track_8_for_fresh_choice_only(self):
        c = self.start(None)
        self.attempt_track8_both_faces(c)
        self.assertEqual(c.fm1_value("track_kind8"), 0)
        # Active-pack sample-only confirmation must not apply the earlier refused Bass pick.
        c._hub_in(engine_status("samples", 7))
        c.pump(150)
        self.assertEqual(c.fm1_value("hf_state"), HF_SAMPLES)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Track 8: samples only."))
        self.assertEqual(c.fm1_value("track_kind8"), 0, "earlier refused choice must never be queued or applied")
        # A fresh choice from the FM-1 now succeeds (turn to Organ so it differs from the refused Bass).
        c.fm1_turn("SELECT", 3)         # Bass -> Chord -> FM -> Organ
        c.pump(60)
        c.fm1_tap("SEL")
        c.pump(150)
        self.assertEqual(c.fm1_value("track_kind8"), ORGAN)
        self.assertEqual(c.fm1_value("cb_page"), CB_ORGAN)
        # Rhythm hold/browse/release also works once verified sample-only.
        self.hold(c, 7)
        self.browse(c, -3)              # Organ -> FM -> Chord -> Bass
        self.release(c, 7)
        self.assertEqual(c.fm1_value("track_kind8"), BASS)
        self.assertEqual(c.fm1_value("cb_page"), CB_BASS)
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_pack_change_clears_previous_track_8_engine_when_new_pack_is_owned(self):
        c = self.start("samples", pack=7)
        self.assertEqual(c.fm1_value("hf_state"), HF_SAMPLES)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(7)
        c.pump(100)
        c.fm1_turn("SELECT", 2)
        c.pump(60)
        c.fm1_tap("SEL")
        c.pump(120)
        self.assertEqual(c.fm1_value("track_kind8"), BASS)
        # Switch Rhythm to pack 8 where Rings owns Track 8.
        c.rhythm.pack = c.card.pack = 8
        c.rhythm.track8_module = "rings"
        c._hub_in(settings_reply(8))
        c.pump(600)
        self.assertEqual(c.fm1_value("hf_state"), HF_OWNED, c.hub_log_text())
        self.assertEqual(c.fm1_value("hf_owner_hash"), text_hash("Rings"))
        self.assertEqual(c.fm1_value("track_kind8"), 0, "owned Track 8 on the new pack clears stale FM-1 engine")
        self.attempt_track8_both_faces(c)

    def test_saved_rack_does_not_overwrite_owned_track_8(self):
        # Build a valid v2 CB Parts file whose saved rack has Bass on Track 3 and Bass on Track 8.
        rack = bytearray(88)
        rack[11:15] = bytes([2, 32, 1, 70])        # Track 2 WTS
        rack[22:27] = bytes([BASS, 62, 38, 0, 0])  # Track 3 Bass
        rack[77:82] = bytes([BASS, 62, 38, 0, 0])  # Track 8 Bass
        chunk = bytearray(b"CBP1" + bytes([2, 8]) + struct.pack("<H", 1))
        for _ in range(14):                        # 7 tracks x 2 sections, 1 bar, 0 notes each
            chunk += struct.pack("<BH", 1, 0)
        chunk += rack
        wave = (b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16)
                + b"cbpt" + struct.pack("<I", len(chunk)) + chunk + bytes(len(chunk) & 1)
                + b"data" + struct.pack("<I", 4800) + bytes(4800))
        body = b"RIFF" + struct.pack("<I", len(wave)) + wave
        c = self.start("rings", pack=7)
        self.assertEqual(c.fm1_value("hf_state"), HF_OWNED)
        c.card.samples[2] = ("02_CB Parts 06-0001.wav", body)
        c._hub_in([0xCF, 5])
        c.pump(150)
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(2)
        c.pump(3000)
        self.assertEqual(c.fm1_value("track_kind3"), BASS, "Track 3 still restores from CB Parts")
        self.assertEqual(c.fm1_value("track_kind8"), 0, "saved rack must not overwrite Rings-owned Track 8")


if __name__ == "__main__":
    unittest.main()
