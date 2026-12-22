"""Test-only reproduction of #736 against the compiled, bridge-free hub.

A synthetic card pauses after an acknowledged read/header; no physical sample
or card is accessed. The old file service must be closed before another job.
"""
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CB_FILES, CB_PACKS, CB_SYNTH
from rhythm_card import FILE

try:
    import unicorn
except ImportError:
    unicorn = None


PREFIX = [0xf0, *FILE]
# A 2-second loop first and an audibly distinct kick second; do not transmit
# the whole long WAV merely to prove that an abandoned session is still open.
LONG = [12000 if n % 20 < 10 else -12000 for n in range(96000)]
SHORT = [16000 if n % 16 < 8 else -16000 for n in range(600)]
CARD = {"name": "Disposable audit", "slots": [1] * 8,
        "samples": [{"id": 0, "name": "Long.wav", "pcm": LONG, "rate": 48000},
                    {"id": 1, "name": "Kick.wav", "pcm": SHORT, "rate": 44100}]}
DR_LIB_READ = 21


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubLibraryCancel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        # A read-only PLAT_HOST observation in the temporary build, never a
        # production source edit. Confirm the actual pool lease is released.
        original = shutil.copytree
        root_firmware = Path(__file__).resolve().parents[2] / "firmware"

        def with_lease_probe(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == root_firmware:
                app = Path(dst) / "app.c"
                text = app.read_text()
                needle = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert text.count(needle) == 1
                app.write_text(text.replace(needle, needle +
                    '\n    else if(!strcmp(what,"lib_page_leased"))*got=lib_page!=HP_NONE;'))
            return result

        with patch("shutil.copytree", side_effect=with_lease_probe):
            cls.host = build_serve_host(cls.folder.name, hub=True)

    def open_files(self, card=CARD, *, rhythm_kit=False):
        c = Chain(self.host, {}, card=card, hub=True)
        self.addCleanup(c.close)
        if rhythm_kit:
            c.to_bridge("rhythm", [0xcf, 5])
            c.pump(100)
            c.rhythm_tap(8)  # Sample
            c.rhythm_tap(0)  # actual Buddy Grid kit
            c.pump(1100)
            c.fm1_tap("HOME")
        c.fm1_tap("EDIT")
        c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"), CB_PACKS, c.hub_log_text(30))
        c.fm1_tap("SEL")
        c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"), CB_FILES, c.hub_log_text(30))
        self.assertEqual(c.fm1_value("cb_rows"), 2)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        return c

    def pause_preview(self, c):
        answer = c.card.answer
        held = []

        def pause(msg):
            replies = answer(msg)
            if msg[:8] == PREFIX + [1] and msg[16:19] == [5, 7, 0]:
                self.assertGreater(len(replies), 2)
                held.extend(replies[2:])
                c.card.answer = answer
                return replies[:2]  # size header and first data block only
            return replies

        c.card.answer = pause
        c.fm1_tap("PLAY")
        c.pump(100)
        self.assertTrue(held, c.hub_log_text(30))
        self.assertTrue(c.card.session)
        self.assertEqual(c.fm1_value("direct_job"), DR_LIB_READ)
        self.assertEqual(c.fm1_value("lib_page_leased"), 1)
        return held

    @staticmethod
    def closes(c, start):
        return sum(m == PREFIX + [0x41, 0xf7] for _, way, m in c.hub_log[start:] if way == "F->R")

    def check_cancel(self, gesture, page):
        c = self.open_files()
        held = self.pause_preview(c)
        start = len(c.hub_log)
        if gesture == "encoder":
            c.fm1_turn("SELECT", 1)
        else:
            c.fm1_tap(gesture)
        c.pump(150)  # well inside the four-second timeout
        self.assertEqual(c.fm1_value("cb_page"), page)
        job, close_count, session = c.fm1_value("direct_job"), self.closes(c, start), c.card.session
        # Inject one late data packet and the old CRC; this must not publish
        # an incomplete preview or enter the sampler.
        c._hub_in(held[0])
        c._hub_in(held[-1])
        c.pump(150)
        loaded = c.fm1_value("cb_count")
        self.assertEqual(c.card.writes, [])
        self.assertEqual((job, close_count, session, loaded), (0, 1, False, 0),
                         f"{gesture}: abandoned SD ownership (expected idle/one CLOSE/no session)\n" +
                         c.hub_log_text(40))
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        self.assertEqual(self.closes(c, start), 1, "late packets cannot issue a duplicate CLOSE")

    def test_home_closes_the_abandoned_file(self):
        self.check_cancel("HOME", CB_SYNTH)

    def test_back_closes_the_abandoned_file(self):
        self.check_cancel("SEQ", CB_FILES)

    def test_encoder_closes_the_abandoned_file(self):
        self.check_cancel("encoder", CB_FILES)

    def test_home_cancel_allows_the_next_real_rhythm_drum_row_read(self):
        c = self.open_files(rhythm_kit=True)
        self.pause_preview(c)
        c.fm1_tap("HOME")
        c.pump(150)
        reads_at = len(c.card.reads)
        log_at = len(c.hub_log)
        c.rhythm_pad(8, 96)
        c.pump(60)
        c.rhythm_pad(8, 0)
        c.pump(1100)
        # The compiled module must request the row, not a synthetic bridge.
        self.assertTrue(any(way == "R->F" and msg == [0xaf, 119, 2]
                            for _, way, msg in c.hub_log[log_at:]), c.hub_log_text(40))
        self.assertIn((5, 7, 1), c.card.reads[reads_at:], c.hub_log_text(40))
        self.assertEqual(c.card.writes, [])

    def test_new_preview_can_replace_a_paused_old_one(self):
        c = self.open_files()
        held = self.pause_preview(c)
        start = len(c.hub_log)
        c.fm1_turn("SELECT", 1)
        c.pump(80)
        c.fm1_cmd("peakreset", lambda t: t.startswith("ok"))
        c.fm1_tap("PLAY")
        c.pump(450)
        self.assertEqual(c.fm1_value("direct_job"), 0, c.hub_log_text(30))
        self.assertEqual(c.card.reads[-2:], [(5, 7, 0), (5, 7, 1)])
        self.assertEqual(self.closes(c, start), 2)  # old preview and completed kick
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes, [])
        peak = c.fm1_cmd("expect peak_db_max 100", lambda t: "peak" in t or t.startswith("FAIL"))
        match = re.search(r"peak (-?[\d.]+) dBFS", peak[-1])
        self.assertIsNotNone(match)
        self.assertGreater(float(match.group(1)), -70, "positive control: the replacement audition really sounds")
        # After the kick has finished, trailing old data does not start it again.
        c.fm1_cmd("peakreset", lambda t: t.startswith("ok"))
        c._hub_in(held[0])
        c._hub_in(held[-1])
        c.pump(250)
        self.assertEqual(c.fm1_value("cb_page"), CB_FILES)
        self.assertEqual(c.fm1_value("cb_count"), 0)
        self.assertFalse(c.card.session)
        peak = c.fm1_cmd("expect peak_db_max 100", lambda t: "peak" in t or t.startswith("FAIL"))
        match = re.search(r"peak (-?[\d.]+) dBFS", peak[-1])
        self.assertIsNotNone(match)
        self.assertLess(float(match.group(1)), -70, "late packets must not replay the abandoned preview")

    def test_same_slot_replacement_drains_old_complete_reply_before_read(self):
        card = {**CARD, "samples": [
            {"id": 0, "name": "Old.wav", "pcm": SHORT, "rate": 44100},
            {"id": 1, "name": "Kick.wav", "pcm": SHORT, "rate": 44100},
        ]}
        c = self.open_files(card)
        held = self.pause_preview(c)
        start = len(c.hub_log)
        c.fm1_tap("SEQ")
        c.pump(40)
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        c.fm1_tap("PLAY")
        # The intentionally queued request is for the same sample id;
        # obsolete bytes would otherwise be indistinguishable on the wire.
        self.assertEqual(c.card.reads, [(5, 7, 0)])
        c.fm1_cmd("peakreset", lambda t: t.startswith("ok"))
        for frame in held:
            c._hub_in(frame)
        c.pump(60)
        self.assertEqual(c.card.reads, [(5, 7, 0)])
        peak = c.fm1_cmd("expect peak_db_max 100", lambda t: "peak" in t or t.startswith("FAIL"))
        match = re.search(r"peak (-?[\d.]+) dBFS", peak[-1])
        self.assertIsNotNone(match)
        self.assertLess(float(match.group(1)), -70, "obsolete data cannot start an audition")
        c.pump(650)
        self.assertEqual(c.card.reads, [(5, 7, 0), (5, 7, 0)])
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        self.assertEqual(self.closes(c, start), 2)
        self.assertFalse(c.card.session)

    def test_start_during_read_closes_preview_and_releases_lease(self):
        c = self.open_files(rhythm_kit=True)
        held = self.pause_preview(c)
        start = len(c.hub_log)
        for m in c.rhythm.clock(1):
            c.to_bridge("rhythm", m)
        c.pump(120)
        self.assertEqual(c.fm1_value("kit_flags") & 8, 8)
        self.assertEqual(c.fm1_value("direct_job"), 0)
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        self.assertEqual(self.closes(c, start), 1)
        c._hub_in(held[0])
        c._hub_in(held[-1])
        c.pump(120)
        self.assertEqual(self.closes(c, start), 1)
        self.assertFalse(c.card.session)

    def test_kit_route_change_retires_orphaned_library_lease(self):
        c = self.open_files(rhythm_kit=True)
        self.pause_preview(c)
        start = len(c.hub_log)
        c.rhythm_tap(8)
        c.rhythm_tap(1)
        c.pump(250)
        self.assertEqual(c.fm1_value("lib_page_leased"), 0, c.hub_log_text(40))
        self.assertEqual(self.closes(c, start), 1)
        self.assertNotEqual(c.fm1_value("direct_job"), DR_LIB_READ)
        # Selecting a new engine may legitimately start a different card
        # job after closing the old one; never mistake that for a leaked
        # preview. Both sessions must eventually be closed.
        c.pump(1000)
        self.assertFalse(c.card.session, c.hub_log_text(60))
        self.assertEqual(c.card.writes, [])

    def test_unplug_during_pending_replacement_releases_lease_no_auto_read(self):
        c = self.open_files()
        self.pause_preview(c)
        c.fm1_tap("SEQ")
        c.pump(30)
        c.fm1_tap("PLAY")
        self.assertEqual(c.fm1_value("lib_page_leased"), 1)
        self.assertEqual(c.card.reads, [(5, 7, 0)])
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.fm1_run(300)
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(1000)
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        self.assertEqual(c.card.reads, [(5, 7, 0)], c.hub_log_text(50))
        self.assertEqual(c.card.writes, [])

    def check_kit_running(self, realtime):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(0)
        c.pump(1200)
        self.assertEqual(c.fm1_value("direct_job"), 0, c.hub_log_text(40))
        # Internal native host clock callback in the compiled Buddy Grid
        # module. Only its own emitted MIDI is forwarded; in the first
        # case no FA/F8 leaves the Rhythm. This models a possible Clock Tx
        # off route, not evidence of the physical Rhythm's settings.
        start = len(c.hub_log)
        for m in c.rhythm.clock(1):
            c.to_bridge("rhythm", m)
        for pulse in range(4):
            for m in c.rhythm.clock(2, pulse):
                c.to_bridge("rhythm", m)
            c.pump(20)
        if realtime:
            c.to_bridge("rhythm", [0xfa])
        c.pump(50)
        self.assertTrue(any(way == "R->F" and len(msg) == 3 and msg[:2] == [0xaf, 112]
                            and msg[2] & 8 for _, way, msg in c.hub_log[start:]), c.hub_log_text(40))
        self.assertEqual(c.fm1_value("kit_flags") & 8, 8)
        c.fm1_tap("HOME")
        c.pump(100)
        at = len(c.hub_log)
        c.fm1_tap("EDIT")
        c.pump(500)
        opens = [msg for _, way, msg in c.hub_log[at:] if way == "F->R" and msg == PREFIX + [0x40, 0xf7]]
        self.assertEqual(opens, [], c.hub_log_text(40))
        self.assertEqual(c.card.writes, [])
        # The actual module reports Stop even with no realtime FC. A fresh
        # attempt must succeed instead of keeping a latched "Stop first".
        for m in c.rhythm.clock(3):
            c.to_bridge("rhythm", m)
        if realtime:
            c.to_bridge("rhythm", [0xfc])
        c.pump(100)
        self.assertEqual(c.fm1_value("kit_flags") & 8, 0)
        at = len(c.hub_log)
        c.fm1_tap("EDIT")
        c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"), CB_PACKS)
        self.assertTrue(any(way == "F->R" and msg == PREFIX + [0x40, 0xf7]
                            for _, way, msg in c.hub_log[at:]), c.hub_log_text(50))
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)

    def test_known_running_kit_without_realtime_refuses_new_file_session(self):
        self.check_kit_running(realtime=False)

    def test_received_midi_start_refuses_new_file_session(self):
        self.check_kit_running(realtime=True)
