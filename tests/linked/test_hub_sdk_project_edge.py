"""Actual Buddy Grid / FM-1 SDK job retirement at a project edge, no bridge (#923)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CARD
from test_hub_track8_ownership import text_hash

try:
    import unicorn
except ImportError:
    unicorn = None

SDK = [240, 0, 32, 41, 0, 96]


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubSdkProjectEdge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"

        def with_probe(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                app = Path(dst) / "app.c"
                source = app.read_text()
                hook = '#include "direct-rhythm.h"'
                needle = 'else if(!strcmp(what,"direct_slot"))*got=cb_drum_slot;'
                transport_hook = '#include "hub-transport.h"'
                assert source.count(hook) == source.count(needle) == source.count(transport_hook) == 1
                # Only the temporary test host can constrain the send queue.
                source = source.replace(hook, """static unsigned test_sdk_room, test_start_cin;
static void test_sdk_send(uint32_t packet,uint32_t to){
    if(to==TO_USB && ((packet>>8)&255)==250)test_start_cin=packet&15;
    plat_midi_send(packet,to);
}
#define plat_midi_out_room(to) (test_sdk_room==255 ? 0 : test_sdk_room ? test_sdk_room : plat_midi_out_room(to))
#define plat_midi_send(packet,to) test_sdk_send(packet,to)
#include "direct-rhythm.h"
#undef plat_midi_out_room
#undef plat_midi_send""")
                source = source.replace(transport_hook, """#define plat_midi_out_room(to) (test_sdk_room==255 ? 0 : test_sdk_room ? test_sdk_room : plat_midi_out_room(to))
#define plat_midi_send(packet,to) test_sdk_send(packet,to)
#include "hub-transport.h"
#undef plat_midi_out_room
#undef plat_midi_send""")
                app.write_text(source.replace(needle, needle + """
    else if(!strcmp(what,"sdk_start_cin"))*got=test_start_cin;
    else if(!strcmp(what,"sdk_room0"))*got=test_sdk_room=255;
    else if(!strcmp(what,"sdk_room1"))*got=test_sdk_room=1;
    else if(!strcmp(what,"sdk_room3"))*got=test_sdk_room=3;
    else if(!strcmp(what,"sdk_room_default"))*got=test_sdk_room=0;"""))
            return result

        with patch("shutil.copytree", side_effect=with_probe):
            cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self, kind):
        c = Chain(self.host, {}, card=CARD, hub=True, track8_module="samples")
        self.addCleanup(c.close)
        c.pump(1500)
        c._hub_in([0xCF, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap({"wts": 1, "go": 2, "kit": 0}[kind])
        c.pump(500)
        if kind == "wts":
            c.fm1_tap("REC")
            c.pump(100)
            c._hub_in([0xFA])
            c._hub_in([0xF8])
            c.pump(100)
            c.fm1_key(0, 96)
            c.pump(100)
            c.fm1_key(0, 0)
            c.pump(30)
            self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        elif kind == "go":
            c.fm1_turn("SELECT", 2)
            c.pump(100)
            c.fm1_tap("SEL")
            c.pump(100)
            c.rhythm_tap(9)
            c.pump(100)
            c.rhythm_pad(24)
            c.pump(60)
            c.rhythm_pad(24, 0)
            c.pump(100)
            c.fm1_turn("K1", 1)
            c.pump(100)
            self.assertEqual(c.fm1_value("cb_detail_step"), 0)
        return c

    @staticmethod
    def trigger(c, kind):
        if kind == "wts":
            c._hub_in([0xFC])
        else:
            c.fm1_tap("SEL" if kind == "go" else "REC")
        c.pump(350)

    def held_status(self, c, kind):
        original = c.rhythm.receive
        held = []

        def pause(msg):
            replies = original(msg)
            if not held and msg[:7] == SDK + [0x7D] and msg[10:12] == [7, 64]:
                held.extend(replies or [])
                return []
            return replies

        c.rhythm.receive = pause
        self.trigger(c, kind)
        self.assertTrue(held, c.hub_log_text(30))
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.rhythm.pattern_writes, [])
        return original, held

    @staticmethod
    def mutations(c, since):
        return [m for m in c.to_rhythm[since:] if m[:6] == SDK and m[6] in (4, 5, 6)]

    def test_queued_request_retires_explicit_wts_go_cr_kit_rec_preflights(self):
        for kind in ("wts", "go", "kit"):
            with self.subTest(kind=kind):
                c = self.rig(kind)
                original, held = self.held_status(c, kind)
                start = len(c.to_rhythm)
                c._hub_in([0xCF, 70])
                c.rhythm.receive = original
                for msg in held:
                    c._hub_in(msg)
                c.pump(1800)
                self.assertEqual(self.mutations(c, start), [])
                self.assertEqual(c.rhythm.restarts, 0)
                self.assertEqual(c.rhythm.pattern_writes, [])
                self.assertEqual(c.card.writes, [])
                if kind == "kit":
                    c.fm1_tap("REC")
                    c.pump(600)
                    self.assertEqual(self.mutations(c, start), [], "no new kit mutation while the project is parked")
                c.close()

    def test_confirmed_pack_reply_retires_old_kit_rec_preflight(self):
        c = self.rig("kit")
        original, held = self.held_status(c, "kit")
        start = len(c.to_rhythm)
        c.rhythm.pack = c.card.pack = 8
        packet, = original([0xF0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xF7])
        c._hub_in(packet)
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)
        c.pump(1800)
        self.assertEqual(self.mutations(c, start), [])
        self.assertEqual(c.rhythm.restarts, 0)

    def test_applied_pc_does_not_turn_retired_read_into_recovery(self):
        c = self.rig("kit")
        original, held = self.held_status(c, "kit")
        start = len(c.to_rhythm)
        c._hub_in([0xCF, 70])
        c._hub_in([0xCF, 5])  # applied notice before the old answer
        c.pump(100)
        c.fm1_tap("REC")  # cannot start a new same-address read while old reply is draining
        c.pump(50)
        self.assertFalse(any(m[:7] == SDK + [0x7D] for m in c.to_rhythm[start:]))
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)
        c.pump(1700)
        self.assertEqual(self.mutations(c, start), [])
        self.assertEqual(c.rhythm.restarts, 0)
        # After the drain a fresh deliberate REC may use the current project.
        start = len(c.to_rhythm)
        c.rhythm_tap(8)
        c.rhythm_tap(0)
        c.pump(400)
        c.fm1_tap("REC")
        c.pump(1500)
        self.assertIn(5, [m[6] for m in self.mutations(c, start)])
        self.assertEqual(c.rhythm.restarts, 1)
        self.assertEqual(c.card.writes, [])

    def test_mid_wts_image_write_offers_picker_without_commit(self):
        c = self.rig("wts")
        original = c.rhythm.receive
        fired = []

        def race(msg):
            replies = original(msg)
            if not fired and msg[:7] == SDK + [4]:
                fired.append(len(c.to_rhythm))
                return list(replies or []) + [[0xCF, 70]]
            return replies

        c.rhythm.receive = race
        c._hub_in([0xFC])
        # The host may queue multiple SDK writes per 10ms pump. Single-cycle
        # delivery places the project notice between real firmware polls.
        for _ in range(500):
            c.fm1_run(1)
            if fired:
                break
        self.assertTrue(fired)
        c.fm1_run(1)  # direct_poll_link may already have queued one write before dispatch
        observed = len(c.to_rhythm)
        c.pump(2500)
        self.assertEqual([m[6] for m in self.mutations(c, observed)], [6])
        self.assertNotIn(5, [m[6] for m in self.mutations(c, fired[0])])
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertTrue(c.rhythm.picker)
        self.assertFalse(c.rhythm.running)
        # Simulated owner selects the pinned Buddy Grid module. The FM-1
        # must not guess the card's picker slot from phase/mode.
        c.rhythm.receive(SDK + [6, 1, 1, 247])
        self.assertTrue(c.rhythm.running)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(bytes(c.rhythm.cpu.mem_read(0x400, len(c.rhythm.image))), c.rhythm.image)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.card.writes, [])

    def test_dirty_readback_drains_and_recovers_without_old_restart(self):
        c = self.rig("kit")
        original = c.rhythm.receive
        held = []
        wrote = []

        def pause(msg):
            replies = original(msg)
            if msg[:7] == SDK + [4]:
                wrote.append(msg)
            if wrote and not held and msg[:7] == SDK + [0x7D] and msg[10:12] == [8, 32]:
                held.extend(replies or [])
                return []
            return replies

        c.rhythm.receive = pause
        self.trigger(c, "kit")
        self.assertTrue(held, c.hub_log_text())
        self.assertEqual(c.rhythm.restarts, 0)
        since = len(c.to_rhythm)
        c._hub_in([0xCF, 70])
        c.pump(100)
        self.assertEqual(self.mutations(c, since), [], "drain the pending read before recovery")
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)
        c.pump(1600)
        self.assertEqual([m[6] for m in self.mutations(c, since)], [6])
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertTrue(c.rhythm.picker)
        self.assertFalse(c.rhythm.running)
        # Simulated owner selects the pinned Buddy Grid module. The FM-1
        # must not guess the card's picker slot from phase/mode.
        c.rhythm.receive(SDK + [6, 1, 1, 247])
        self.assertTrue(c.rhythm.running)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(bytes(c.rhythm.cpu.mem_read(0x400, len(c.rhythm.image))), c.rhythm.image)
        self.assertEqual(c.card.writes, [])

    def test_recovery_does_not_load_when_picker_not_confirmed(self):
        c = self.rig("wts")
        original = c.rhythm.receive
        fired = []
        new_module = []

        def race(msg):
            if msg[:8] == SDK + [6, 0]:
                # A new module has already loaded before the recovery attempt.
                c.rhythm.cpu.mem_write(0x400, c.rhythm.image)
                c.rhythm.start()
                new_module.append(True)
            replies = original(msg)
            if not fired and msg[:7] == SDK + [4]:
                fired.append(len(c.to_rhythm))
                return list(replies or []) + [[0xCF, 70]]
            return replies

        c.rhythm.receive = race
        c._hub_in([0xFC])
        for _ in range(500):
            c.fm1_run(1)
            if fired:
                break
        self.assertTrue(fired)
        c.fm1_run(1)
        observed = len(c.to_rhythm)
        c.pump(2500)
        self.assertTrue(new_module)
        self.assertEqual(self.mutations(c, observed), [SDK + [6, 0, 247]])
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertTrue(c.rhythm.running)

    def test_failed_write_recovery_never_guesses_a_picker_pad(self):
        for mode in ("confirmed", "scanning", "scan_timeout", "no_card", "no_folder", "empty", "lost", "malformed", "refused", "restart_crc", "restart_ack_lost"):
            with self.subTest(mode=mode):
                self.check_failed_write_recovery(mode)

    def check_failed_write_recovery(self, mode):
        c = self.rig("kit")
        original = c.rhythm.receive
        writes, triggered, held = [], [], []

        def fail(msg):
            if mode == "restart_crc" and msg[:7] == SDK + [5]:
                # The linked stand-in checks the staged image CRC, not a fabricated refusal.
                b = c.rhythm.cpu.mem_read(0x420, 1)[0]
                c.rhythm.cpu.mem_write(0x420, bytes([b ^ 1]))
                triggered.append(True)
            if mode == "refused" and msg[:8] == SDK + [6, 0]:
                c.rhythm.cpu.mem_write(0x400, c.rhythm.image)
                c.rhythm.start()
            replies = original(msg)
            if msg[:7] == SDK + [4]:
                writes.append(msg)
            if (mode in ("confirmed", "scanning", "scan_timeout", "no_card", "no_folder", "empty", "lost", "malformed", "refused") and writes and not triggered
                    and msg[:7] == SDK + [0x7D] and msg[10:12] == [8, 32]):
                triggered.append(True)
                replies = [list(r) for r in replies]
                replies[0][13] ^= 1
            if ((mode in ("scanning", "scan_timeout") and msg[:8] == SDK + [6, 0])
                    or (mode == "scan_timeout" and msg[:8] == SDK + [6, 127])):
                return [SDK + [6, 1, 4, 0, 0, 0, 0, 0, 247]]
            if mode in ("no_card", "no_folder", "empty") and msg[:8] == SDK + [6, 0]:
                return [SDK + [6, 2, 4, 0, 0, 0, {"no_card": 2, "no_folder": 3, "empty": 1}[mode], 0, 247]]
            if mode == "malformed" and msg[:8] == SDK + [6, 0]:
                return [SDK + [6, 2, 4, 247]]  # header alone does not confirm the picker
            if ((mode == "lost" and msg[:8] == SDK + [6, 0])
                    or (mode == "restart_ack_lost" and msg[:7] == SDK + [5])):
                held.extend(replies or [])
                if mode == "restart_ack_lost":
                    triggered.append(True)
                return []
            return replies

        c.rhythm.receive = fail
        start = len(c.to_rhythm)
        if mode == "restart_ack_lost":
            c.fm1_buttons("REC", "PLAY")
            c.pump(100)
            c.fm1_buttons()
            c.pump(800)
        else:
            self.trigger(c, "kit")
        c.pump(1600)  # past reply deadline, before the confirmed guidance banner expires
        self.assertTrue(triggered)
        self.assertTrue(writes)
        picker = [m for m in self.mutations(c, start) if m[6] == 6]
        if mode == "scan_timeout":
            self.assertEqual(picker[:1], [SDK + [6, 0, 247]])
            self.assertGreater(len(picker), 2)
            self.assertLessEqual(len(picker), 16)
            self.assertTrue(all(m == SDK + [6, 127, 247] for m in picker[1:]))
            c.pump(400)
            self.assertEqual([m for m in self.mutations(c, start) if m[6] == 6], picker,
                             "continuous scanning cannot extend the recovery deadline")
        else:
            self.assertEqual(picker, [SDK + [6, 0, 247]] + ([SDK + [6, 127, 247]] if mode == "scanning" else []),
                             "only open and bounded read-only status; no unknown pad selection")
        self.assertNotIn([0xFA], c.to_rhythm[start:])
        self.assertEqual(c.rhythm.restarts, int(mode == "restart_ack_lost"))
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.card.writes, [])
        confirmed = mode in ("confirmed", "scanning", "restart_crc")
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash(
            "Select Buddy Grid to recover" if confirmed else "Module recovery not confirmed"))
        if confirmed:
            self.assertTrue(c.rhythm.picker)
            self.assertFalse(c.rhythm.running)
            # Simulated deliberate owner selection reloads the pinned card image.
            original(SDK + [6, 1, 6, 247])
            self.assertTrue(c.rhythm.running)
            self.assertEqual(bytes(c.rhythm.cpu.mem_read(0x400, len(c.rhythm.image))), c.rhythm.image)
        if held:
            for m in held:
                c._hub_in(m)
            c.pump(500)
            self.assertNotIn([0xFA], c.to_rhythm[start:])
            self.assertEqual([m for m in self.mutations(c, start) if m[6] == 6], picker)
        c.close()

    def test_first_write_without_usb_room_does_not_request_picker(self):
        c = self.rig("kit")
        original = c.rhythm.receive
        held = []

        def pause(msg):
            replies = original(msg)
            if not held and msg[:7] == SDK + [0x7D] and msg[10:12] == [8, 64]:
                held.extend(replies or [])
                return []
            return replies

        c.rhythm.receive = pause
        self.trigger(c, "kit")
        self.assertTrue(held)
        start = len(c.to_rhythm)
        c.fm1_value("sdk_room3")  # room for open picker, not a 32-byte write
        c.rhythm.receive = original
        for m in held:
            c._hub_in(m)
        c.pump(500)
        c.fm1_value("sdk_room_default")
        c.pump(1000)
        self.assertEqual(self.mutations(c, start), [])
        self.assertTrue(c.rhythm.running)
        self.assertEqual(c.rhythm.restarts, 0)

    def test_wts_unsent_stages_have_a_progress_deadline(self):
        for mode in ("before_first", "after_first", "unsent_preflight", "unsent_restart", "unsent_result", "short_stall", "fresh_reply"):
            with self.subTest(mode=mode):
                self.check_wts_send_room(mode)

    def check_wts_send_room(self, mode):
        c = self.rig("wts")
        original = c.rhythm.receive
        held, writes = [], []

        def pause(msg):
            replies = original(msg)
            if msg[:7] == SDK + [4]:
                writes.append(msg)
            if mode == "unsent_result" and not held and msg[:7] == SDK + [5]:
                held.extend(replies or [])
                return []
            if not held and msg[:7] == SDK + [0x7D]:
                at = msg[10:12]
                if ((mode == "before_first" and at == [9, 64])
                        or (mode == "unsent_restart" and writes and at == [8, 0])
                        or (mode == "fresh_reply" and at == [7, 64])):
                    held.extend(replies or [])
                    return []
            return replies

        start = len(c.to_rhythm)
        c.rhythm.receive = pause
        if mode == "unsent_preflight":
            c.fm1_value("sdk_room1")
        c._hub_in([0xFC])
        if mode != "unsent_preflight":
            # Hold an exact reply or stop between individual real host polls.
            for _ in range(800):
                c.fm1_run(1)
                if held or (writes and mode in ("after_first", "short_stall")):
                    break
            self.assertTrue(held or writes)
            if mode == "fresh_reply":
                # Time spent awaiting the old reply is not charged to the new
                # unsent command: a valid reply renews the progress deadline.
                c.pump(1000)
            c.fm1_value("sdk_room1" if mode in ("unsent_restart", "unsent_result", "fresh_reply") else "sdk_room3")
        c.rhythm.receive = original
        for packet in held:
            c._hub_in(packet)
        if mode in ("short_stall", "fresh_reply"):
            c.pump(350)
            c.fm1_value("sdk_room_default")
            c.pump(1800)
            self.assertEqual([m[6] for m in self.mutations(c, start)], [4]*7+[5])
            self.assertEqual(c.rhythm.restarts, 1)
            self.assertEqual(len(c.rhythm.pattern_writes), 1)
            self.assertEqual(c.fm1_value("hub_part_notes"), 1)
            return
        c.pump(1600)
        if mode == "unsent_result":
            # The acknowledged restart already applied its pattern. Unable to
            # send the result read, report uncertainty, not a second restart or
            # a misleading success after room returns.
            self.assertEqual(c.rhythm.restarts, 1)
            self.assertEqual(len(c.rhythm.pattern_writes), 1)
            self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("WTS write not confirmed"))
            since = len(c.to_rhythm)
            c.fm1_value("sdk_room_default")
            c.pump(500)
            self.assertFalse(any(m[:7] == SDK + [0x7D] for m in c.to_rhythm[since:]))
            self.assertEqual([m[6] for m in self.mutations(c, start)], [4]*7+[5])
            self.assertEqual(c.fm1_value("hub_part_notes"), 1)
            return
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        if mode in ("before_first", "unsent_preflight"):
            self.assertEqual(self.mutations(c, start), [])
            self.assertTrue(c.rhythm.running)
            self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Rhythm update not sent"))
        elif mode == "after_first":
            self.assertEqual([m[6] for m in self.mutations(c, start)], [4, 6])
            self.assertTrue(c.rhythm.picker)
            self.assertFalse(c.rhythm.running)
        else:
            self.assertEqual([m[6] for m in self.mutations(c, start)], [4]*7)
            self.assertFalse(c.rhythm.running)
        c.fm1_value("sdk_room_default")
        c.pump(500)
        actions = [m[6] for m in self.mutations(c, start)]
        if mode in ("after_first", "unsent_restart"):
            self.assertEqual(actions, [4]*(1 if mode == "after_first" else 7)+[6])
            self.assertTrue(c.rhythm.picker)
            self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("Select Buddy Grid to recover"))
            # Owner selection restores the card's pinned image, not the failed take.
            original(SDK + [6, 1, 6, 247])
            self.assertTrue(c.rhythm.running)
            self.assertEqual(bytes(c.rhythm.cpu.mem_read(0x400, len(c.rhythm.image))), c.rhythm.image)
        else:
            self.assertEqual(actions, [])
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        # The abandoned job released its page: a new deliberate kit REC can
        # configure the current module, without committing the old WTS pattern.
        c.rhythm_tap(8)
        c.rhythm_tap(0)
        c.pump(400)
        fresh = len(c.to_rhythm)
        c.fm1_tap("REC")
        c.pump(1500)
        self.assertEqual([m[6] for m in self.mutations(c, fresh)], [4, 4, 4, 5])
        self.assertEqual(c.rhythm.restarts, 1)
        self.assertEqual(c.rhythm.pattern_writes, [])
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)

    def held_kit_restart(self, c):
        original = c.rhythm.receive
        held = []

        def pause(msg):
            replies = original(msg)
            if not held and msg[:7] == SDK + [5]:
                held.extend(replies or [])
                return []
            return replies

        c.rhythm.receive = pause
        c.fm1_buttons("REC", "PLAY")
        c.pump(100)
        c.fm1_buttons()
        c.pump(800)
        self.assertTrue(held, c.hub_log_text(35))
        self.assertEqual(c.rhythm.restarts, 1)
        return original, held

    @staticmethod
    def release_kit_restart(c, original, held):
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)

    def test_kit_rec_play_leads_clock_then_normal_play_stops(self):
        c = self.rig("kit")
        original, held = self.held_kit_restart(c)
        start = len(c.to_rhythm)
        before = c.fm1_value("clocks_out")
        pulses = c.fm1_value("bass_clock_pulses")
        self.release_kit_restart(c, original, held)
        c.pump(1000)
        self.assertEqual(c.to_rhythm[start:].count([0xFA]), 1)
        self.assertEqual(c.fm1_value("sdk_start_cin"), 15)
        clocks = c.fm1_value("clocks_out") - before
        self.assertGreaterEqual(clocks, 44)
        self.assertLessEqual(clocks, 52)
        self.assertEqual(c.fm1_value("bass_clock_pulses") - pulses, clocks)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        start = len(c.to_rhythm)
        c.fm1_tap("PLAY")
        c.pump(300)
        self.assertEqual(c.to_rhythm[start:].count([0xFC]), 1)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)

    def test_kit_rec_play_ack_respects_new_transport_edges(self):
        for edge in (0xFC, 0xFA, 0xFB):
            with self.subTest(edge=edge):
                c = self.rig("kit")
                original, held = self.held_kit_restart(c)
                start = len(c.to_rhythm)
                c._hub_in([edge])
                c.pump(50)
                self.release_kit_restart(c, original, held)
                c.pump(300)
                self.assertNotIn([0xFA], c.to_rhythm[start:])
                self.assertEqual(c.fm1_value("hub_transport_lead"), 0)

    def test_kit_rec_play_does_not_take_over_running_rhythm(self):
        c = self.rig("kit")
        c.rhythm_start()
        c.pump(100)
        start = len(c.to_rhythm)
        before = c.fm1_value("clocks_out")
        original, held = self.held_kit_restart(c)
        self.release_kit_restart(c, original, held)
        c.pump(300)
        self.assertNotIn([0xFA], c.to_rhythm[start:])
        self.assertNotIn([0xFC], c.to_rhythm[start:])
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        self.assertEqual(c.fm1_value("clocks_out"), before)
        self.assertTrue(c.playing)

    def test_kit_rec_play_ack_leaves_new_fm1_leader_alone(self):
        c = self.rig("kit")
        original, held = self.held_kit_restart(c)
        start = len(c.to_rhythm)
        c.fm1_tap("PLAY")
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        self.assertEqual(c.to_rhythm[start:].count([0xFA]), 1)
        before = c.fm1_value("clocks_out")
        self.release_kit_restart(c, original, held)
        c.pump(200)
        self.assertEqual(c.to_rhythm[start:].count([0xFA]), 1)
        self.assertNotIn([0xFC], c.to_rhythm[start:])
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        self.assertGreater(c.fm1_value("clocks_out"), before)

    def test_kit_rec_play_ack_queue_refusal_never_retries(self):
        c = self.rig("kit")
        original, held = self.held_kit_restart(c)
        start = len(c.to_rhythm)
        c.fm1_value("sdk_room0")
        self.release_kit_restart(c, original, held)
        c.pump(100)
        self.assertEqual(c.fm1_value("cb_band_hash"), text_hash("USB busy - try again"))
        self.assertNotIn([0xFA], c.to_rhythm[start:])
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        c.fm1_value("sdk_room_default")
        c.pump(300)
        self.assertNotIn([0xFA], c.to_rhythm[start:])
        c.fm1_tap("PLAY")
        c.pump(100)
        self.assertEqual(c.to_rhythm[start:].count([0xFA]), 1)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)

    def test_retired_restart_ack_cannot_start_transport(self):
        c = self.rig("kit")
        original, held = self.held_kit_restart(c)
        start = len(c.to_rhythm)
        c._hub_in([0xCF, 70])
        c.rhythm.receive = original
        for msg in held:
            c._hub_in(msg)
        c.pump(1000)
        self.assertNotIn([0xFA], c.to_rhythm[start:])
        self.assertEqual(self.mutations(c, start), [])
        self.assertEqual(c.rhythm.restarts, 1)
        self.assertEqual(c.card.writes, [])


if __name__ == "__main__":
    unittest.main()
