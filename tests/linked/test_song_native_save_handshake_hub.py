"""#1231: gate the actual joined writer in a temporary host, never the release build.

The peer here is a deterministic test double for the proposed extension.
The real 7474 guest has a separate peer and a native SAVE trace.
"""
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_buddy_play_knob_hub as knobs
from rhythm_card import project

FIRMWARE = Path(__file__).resolve().parents[2] / "firmware"
PREFIX = [240, 0, 32, 41, 0, 96, 19, 1]


def instrument(folder):
    def replace(name, old, new):
        path = folder / name
        text = path.read_text()
        assert text.count(old) == 1, old
        path.write_text(text.replace(old, new))

    # Tie the test-only callbacks to the firmware copy made by build_serve_host.
    replace("app.c", '#include "direct-rhythm.h"', '''
#include "song-native-save-handshake.h"
static struct sns_gate ns_test_gate;
static void ns_test_frame(unsigned n);
static void ns_test_confirm(void);
static int ns_test_take_title(void);
static void ns_test_poll(void);
static int ns_test_read_done(void);
#include "direct-rhythm.h"''')
    header = Path(__file__).with_name("native_save_handshake_hub.h")
    replace("app.c", '#include "hub-song-browser.h"',
            '#include "hub-song-browser.h"\n' + header.read_text())
    probe = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
    replace("app.c", probe, probe + '''
    else if(!strcmp(what,"ns_result"))*got=sc.title && sc.stage==SC_DONE;
    else if(!strcmp(what,"ns_editor"))*got=sb() && sb()->title_edit;
    else if(!strcmp(what,"ns_probe"))*got=ns_test_probe();
    else if(!strcmp(what,"ns_lease"))*got=(int)ns_test_lease();
    else if(!strcmp(what,"ns_edit"))*got=bp_adjust_knob(direct.bp_choice,0,-8);
    else if(!strcmp(what,"ns_held"))*got=hpf_busy() || ks_snapshot_pages();''')
    frame = "static void direct_finish_frame(unsigned n){"
    replace("direct-rhythm.h", frame, frame + "\n    ns_test_frame(n);")
    poll = "static void hpf_poll(void){"
    replace("hub-parts-file.h", poll, poll + "\n    ns_test_poll();")
    freeze = 'bs_join_status(BS_PARTS,"Saving frozen Buddy parts");'
    replace("hub-parts-file.h", freeze + "\n    if(direct.quiet)f->load_pending=3;else direct_begin(DR_PART_SETTINGS);",
            freeze + "\n    ns_test_confirm();")
    editor = "    if(s->filter_page!=HP_NONE){if(s->title_edit)sb_title_input"
    replace("hub-song-browser.h", editor, '''    if(s->title_edit && ns_test_gate.tx){
        if(push&(1u<<B_HOME))sns_cancel(&ns_test_gate);
        else if(push&(1u<<B_SAVE)){
            if(push!=(1u<<B_SAVE) || !ns_test_take_title())return 1;
        }
    }
''' + editor)
    done = 'static int sb_native_done(void){'
    replace("hub-song-browser.h", done, done + '\n    if(ns_test_gate.phase==SNS_READBACK)return ns_test_read_done();')


class NativeSaveHub(knobs.BuddyPlayKnobHub):
    @classmethod
    def setUpClass(cls):
        copytree = shutil.copytree

        def with_gate(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src).resolve() == FIRMWARE:
                instrument(Path(dst))
            return result

        with patch("shutil.copytree", side_effect=with_gate):
            super().setUpClass()

    def delayed(self, title=False):
        c = self.joined_rig()
        if title:
            c.fm1_turn("K4", -1)
            c.pump(100)
            c.fm1_tap("SEL")
        requests = []
        answer = c.card.answer

        def peer(msg):
            if msg[:8] != PREFIX:
                return answer(msg)
            requests.append(msg)
            if msg[8] == 0:
                return [PREFIX + [1] + msg[9:]]
            return []

        c.card.answer = peer
        self.assertEqual(c.fm1_value("ns_probe"), 1)
        c.pump(100)
        if title:
            self.assertEqual(c.fm1_value("ns_editor"), 1)
            c.fm1_tap("SEL")
        c.fm1_tap("SAVE")
        c.pump(300)
        address = [0, 0, 0, 0, 1, 7, 5]
        self.assertEqual(requests, [PREFIX + [op] + address + [247] for op in (0, 2)])
        self.assertGreater(c.fm1_value("ns_lease"), 0)
        self.assertEqual(c.fm1_value("ns_edit"), 1)
        self.assertEqual(c.fm1_value("bp_focus_value"), c.join_cutoff - 8)
        self.assertFalse(c.card.written)
        name, before = c.card.projects[5]
        raw = bytearray(before)
        raw[0x28D30] = 83
        c.card.projects[5] = (name, bytes(raw))
        crc = zlib.crc32(raw)
        result = PREFIX + [3] + address + [0] + [(crc >> i) & 127 for i in (28, 21, 14, 7, 0)] + [247]
        return c, requests, result, crc

    def test_probe_timeout_keeps_editor_and_stale_ready_cannot_authorize_retry(self):
        c = self.joined_rig()
        c.fm1_turn("K4", -1)
        c.pump(100)
        c.fm1_tap("SEL")
        c.fm1_tap("SEL")
        requests = []
        answer = c.card.answer

        def silent(msg):
            if msg[:8] != PREFIX:
                return answer(msg)
            requests.append(msg)
            return []

        c.card.answer = silent
        self.assertEqual(c.fm1_value("ns_probe"), 1)
        c.pump(2200)
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("ns_editor"), 1)
        self.assertEqual(len(requests), 1)
        self.assertEqual(c.fm1_value("ns_probe"), 1)
        c.pump(100)
        self.assertEqual(len(requests), 2)
        self.assertNotEqual(requests[0][9:14], requests[1][9:14])
        c._hub_in(PREFIX + [1] + requests[0][9:])
        c.pump(100)
        c.fm1_tap("SAVE")
        self.assertEqual(c.fm1_value("ns_editor"), 1)
        self.assertEqual(len(requests), 2)
        self.assertFalse(c.card.writes)
        c._hub_in(PREFIX + [1] + requests[1][9:])
        c.pump(100)
        c.fm1_tap("SAVE")
        c.pump(300)
        self.assertEqual(requests[2:], [PREFIX + [2] + requests[1][9:]])
        self.assertGreater(c.fm1_value("ns_lease"), 0)
        self.assertFalse(c.card.writes)

    def test_delay_retains_frozen_cutoff_and_binds_verified_native_bytes(self):
        c, requests, result, crc = self.delayed()
        start = len(c.card.reads)
        c._hub_in(result)
        c.pump(10000)
        self.assertEqual(c.card.reads[start], (3, 7, 5))
        self.assertEqual(len(c.card.written), 2, c.hub_log_text(20))
        slot, name, ok = c.card.written[1]
        self.assertTrue(ok)
        self.assertIn("CB Knobs 06-", name)
        data = c.card.samples[slot][1]
        self.assertEqual(data[knobs.CUTOFF_AT] & 127, c.join_cutoff)
        self.assertEqual(int.from_bytes(data[64:68], "little"), crc)
        self.assertEqual(c.fm1_value("bp_focus_value"), c.join_cutoff - 8)
        self.assertEqual(c.fm1_value("ns_held"), 0)
        self.assertEqual(len(requests), 2)

    def test_failed_knobs_prevents_publish(self):
        c, requests, result, _ = self.delayed(title=True)
        answer = c.card.answer
        damaged = []

        def corrupt(msg):
            replies = answer(msg)
            if msg[:8] == knobs.FILES + [7] and len(c.card.written) == 2 and not damaged:
                slot = c.card.written[-1][0]
                name, raw = c.card.samples[slot]
                c.card.samples[slot] = name, raw[:-1] + bytes([raw[-1] ^ 1])
                damaged.append(slot)
            return replies

        c.card.answer = corrupt
        c._hub_in(result)
        c.pump(18000)
        self.assertTrue(damaged)
        self.assertEqual(len(c.card.written), 2)
        self.assertEqual(c.fm1_value("ns_result"), 0)
        self.assertEqual(len(requests), 2)

    def test_title_last(self):
        c, requests, result, crc = self.delayed(title=True)
        c.card.projects[0] = ("Control", project("Probe", slots=(0,)))
        start = len(c.card.reads)
        c._hub_in(result)
        c.pump(18000)
        self.assertIn((3, 7, 0), c.card.reads[start:])
        self.assertEqual(len(c.card.written), 3, (c.card.written, c.hub_log_text(15)))
        self.assertEqual(c.fm1_value("ns_result"), 1)
        self.assertEqual([name.split("_", 1)[1] for slot, name, ok in c.card.written],
                         [f"CB {part} 06-0001.wav" for part in ("Parts", "Knobs", "Title")])
        raw = c.card.samples[c.card.written[-1][0]][1]
        self.assertEqual(raw[44:58], b"CBN1" + bytes([1, 7, 5, 2]) + crc.to_bytes(4, "little") + b"AA")
        self.assertEqual(int.from_bytes(raw[120:124], "little"), zlib.crc32(raw[44:120]))
        self.assertEqual(len(requests), 2)

    def test_silence_drops_lease_and_late_success_cannot_restart_save(self):
        c, requests, result, _ = self.delayed()
        c.pump(6200)
        self.assertEqual(c.fm1_value("ns_held"), 0)
        reads = len(c.card.reads)
        c._hub_in(result)
        c.pump(1000)
        self.assertEqual(len(c.card.reads), reads)
        self.assertEqual(len(c.card.writes), 0)
        self.assertEqual(len(requests), 2)

    def test_readback_transport_crc_error_aborts_before_buddy_writes(self):
        c, requests, result, _ = self.delayed()
        start = len(c.card.reads)
        c.card.bad_crc.add((3, 7, 5))
        c._hub_in(result)
        c.pump(7000)
        self.assertIn((3, 7, 5), c.card.reads[start:])
        self.assertEqual(c.fm1_value("ns_held"), 0)
        self.assertEqual(len(c.card.writes), 0)
        self.assertEqual(len(requests), 2)

    def test_project_change_cancels_pending_save(self):
        c, requests, result, _ = self.delayed()
        c._hub_in([0xcf, 4])
        c.pump(200)
        c._hub_in(result)
        c.pump(1000)
        self.assertEqual(c.fm1_value("ns_held"), 0)
        self.assertEqual(len(c.card.writes), 0)
        self.assertEqual(len(requests), 2)

    def test_wrong_reported_crc_drops_both_snapshots_without_writing(self):
        c, requests, result, _ = self.delayed()
        result[-2] ^= 1
        c._hub_in(result)
        c.pump(3000)
        self.assertFalse(c.card.written)
        self.assertEqual(c.fm1_value("ns_held"), 0)
        self.assertEqual(len(requests), 2)


for _name in dir(knobs.BuddyPlayKnobHub):
    if _name.startswith("test_") and _name not in NativeSaveHub.__dict__:
        setattr(NativeSaveHub, _name, None)
