"""#1231: gate the actual joined writer in a temporary host, never the release build.

The peer here is a deterministic test double for the proposed extension.
The real 7474 guest has a separate peer and a native SAVE trace.
"""
import shutil
import sys
import zlib
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_buddy_play_knob_hub as knobs
from rhythm_card import project

FIRMWARE = Path(__file__).resolve().parents[2] / "firmware"
PREFIX = [240, 0, 32, 41, 0, 96, 19, 1]


def instrument(folder, preflight=False, managed=False):
    def replace(name, old, new):
        path = folder / name
        text = path.read_text()
        assert text.count(old) == 1, old
        path.write_text(text.replace(old, new))

    # Tie the test-only callbacks to the firmware copy made by build_serve_host.
    replace("app.c", '#include "direct-rhythm.h"',
            f"#define NS_TEST_MANAGED {int(managed)}\n" + '''
#include "song-native-save-handshake.h"
static struct sns_gate ns_test_gate;
static void ns_test_frame(unsigned n);
static void ns_test_disconnect(void);
static void ns_test_confirm(void);
static int ns_test_take_title(void);
static int ns_test_poll(void);
static int ns_pf_list_done(void);
static void ns_pf_row(unsigned id,const uint8_t *name,unsigned len);
static int ns_test_read_done(void);
#if NS_TEST_MANAGED
static unsigned ns_m_version=3;
static int ns_m_prepare(void);
static int ns_m_confirm(void);
static void ns_m_title_done(unsigned *stage,const char **msg);
static void ns_m_fail(void);
#endif
#include "direct-rhythm.h"''')
    header = Path(__file__).with_name("native_save_handshake_hub.h")
    replace("app.c", '#include "hub-song-browser.h"',
            '#include "hub-song-browser.h"\n' + f"#define NS_TEST_PREFLIGHT {int(preflight)}\n" + header.read_text())
    probe = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
    replace("app.c", probe, probe + '''
    else if(!strcmp(what,"ns_phase"))*got=ns_test_gate.phase;
    else if(!strcmp(what,"ns_named_snap"))*got=ns_name.length;
    else if(!strcmp(what,"ns_locked"))*got=direct.status && !strcmp(direct.status,"Rhythm Save Lock");
    else if(!strcmp(what,"ns_result"))*got=sc.title && sc.stage==SC_DONE;
    else if(!strcmp(what,"ns_editor"))*got=sb() && sb()->title_edit;
    else if(!strcmp(what,"ns_probe"))*got=ns_test_probe();
    else if(!strcmp(what,"ns_lease"))*got=(int)ns_test_lease();
    else if(!strcmp(what,"ns_edit"))*got=bp_adjust_knob(direct.bp_choice,0,-8);
    else if(!strcmp(what,"ns_held"))*got=hpf_busy() || ks_snapshot_pages();
    else if(!strcmp(what,"ns_preflight"))*got=ns_pf_phase;
    else if(!strcmp(what,"ns_refused"))*got=ns_pf_refused;
    else if(!strcmp(what,"ns_managed"))*got=ns_m_state;
    else if(!strcmp(what,"ns_committed"))*got=ks_commit.valid;''')
    # Only the opt-in temporary firmware copy supports the candidate format.
    # Keep normal recall v1-3 only: a separate managed Open gate is required
    # before a v4 row may become playable.
    if managed:
        f = "buddy-play-knob-file.h"
        replace(f, "rpair[KS_PAIR3],prec[KS_PAIR3],wpair[KS_PAIR3]",
                "rpair[24],prec[24],wpair[24]")
        replace(f, "return version==3?8u+KS_PAIR3:", "return version==4?32u:version==3?8u+KS_PAIR3:")
        replace(f, "if(b<1 || b>3)bp_ks.bad=1;ks_pr.pver=b;memset(ks_pr.prec,0,KS_PAIR3);",
                "if(b<1 || b>4 || (b==4 && bp_ks.verify!=KS_CONFIRM))bp_ks.bad=1;"
                "ks_pr.pver=b;memset(ks_pr.prec,0,sizeof ks_pr.prec);")
        replace(f, "ks_pr.version=3;memcpy(ks_pr.rpair,ks_pr.wpair,KS_PAIR3);ks_pr.state=2;\n"
                   "        ks_commit_from(ks_pr.wpair,3);   /* this revision is now complete */",
                "if(!ns_m_confirm()){ks_unverified();return 1;}\n"
                "        ks_pr.version=ns_m_version;memcpy(ks_pr.rpair,ks_pr.wpair,sizeof ks_pr.wpair);"
                "ks_pr.state=ns_m_version==4?0:2;\n"
                "        if(ns_m_version==3)ks_commit_from(ks_pr.wpair,3);")
        replace(f, "return 8u+KS_PAIR3+KS_ROW*bp_ks.rows;", "return ks_head(ns_m_version)+KS_ROW*bp_ks.rows;")
        replace(f, "if(q==4)return 3;", "if(q==4)return ns_m_version;")
        replace(f, "if(q<8u+KS_PAIR3)return ks_pr.wpair[q-8];\n"
                   "        unsigned r=(q-8u-KS_PAIR3)/KS_ROW,o=(q-8u-KS_PAIR3)%KS_ROW,k=ks_nth_row(r);",
                "unsigned hd=ks_head(ns_m_version);\n"
                "        if(q<hd)return ks_pr.wpair[q-8];\n"
                "        unsigned r=(q-hd)/KS_ROW,o=(q-hd)%KS_ROW,k=ks_nth_row(r);")
        replace(f, "memset(ks_pr.wpair,0,KS_PAIR3);",
                "memset(ks_pr.wpair,0,sizeof ks_pr.wpair);ns_m_version=3;")
        anchor = "    /* Directory/backup reads may take time."
        replace(f, anchor, "    if(!ns_m_prepare()){ks_unverified();return;}\n" + anchor)
        replace(f, "static void ks_unverified(void){",
                "static void ks_unverified(void){\n    ns_m_fail();")
        replace("hub-song-browser.h", "static void sb_guard_refuse(struct sb_state *s,const char *why){",
                "static void sb_guard_refuse(struct sb_state *s,const char *why){\n    ns_m_fail();")
        replace("song-sidecar-copy.h", "static void sc_finish(unsigned stage,const char *msg){",
                "static void sc_finish(unsigned stage,const char *msg){\n    ns_m_title_done(&stage,&msg);")
    frame = "static void direct_finish_frame(unsigned n){"
    replace("direct-rhythm.h", frame, frame + "\n    ns_test_frame(n);")
    detached = "        if(was_rhythm){"
    replace("direct-rhythm.h", detached, detached + "\n            ns_test_disconnect();")
    poll = "static void hpf_poll(void){"
    replace("hub-parts-file.h", poll, poll + "\n    if(ns_test_poll())return;")
    listed = "static void hpf_list_done(void){"
    replace("hub-parts-file.h", listed, listed + "\n    if(ns_pf_list_done())return;")
    row = "static void hpf_name(unsigned id,const uint8_t *s,unsigned len){"
    replace("hub-parts-file.h", row, row + "\n    ns_pf_row(id,s,len);")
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
    preflight = False
    managed = False

    @classmethod
    def setUpClass(cls):
        copytree = shutil.copytree

        def with_gate(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src).resolve() == FIRMWARE:
                instrument(Path(dst), cls.preflight, cls.managed)
            return result

        with patch("shutil.copytree", side_effect=with_gate):
            super().setUpClass()

    def probe_ready(self, title=False, refusal=None):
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
                if refusal is not None:
                    return [PREFIX + [3] + msg[9:16] + [refusal] + [0]*5 + [247]]
                return [PREFIX + [1] + msg[9:]]
            return []

        c.card.answer = peer
        self.assertEqual(c.fm1_value("ns_probe"), 1)
        c.pump(100)
        return c, requests

    def delayed(self, title=False):
        c, requests = self.probe_ready(title)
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

    def test_probe_refusal_preserves_draft_and_ignores_late_ready(self):
        for status in (1, 2, 3):
            with self.subTest(status=status):
                c, requests = self.probe_ready(title=True, refusal=status)
                self.assertEqual(c.fm1_value("ns_locked"), int(status == 2))
                c._hub_in(PREFIX + [1] + requests[0][9:])
                c.pump(100)
                c.fm1_tap("SAVE")
                c.pump(300)
                self.assertEqual(c.fm1_value("ns_editor"), 1)
                self.assertEqual(c.fm1_value("ns_held"), 0)
                self.assertEqual(len(requests), 1)
                self.assertFalse(c.card.writes)

    def test_save_lock_releases_frozen_song_and_ignores_late_success(self):
        c, requests, result, _ = self.delayed(title=True)
        reads = len(c.card.reads)
        c._hub_in(result[:16] + [2] + [0]*5 + [247])
        c.pump(100)
        self.assertEqual(c.fm1_value("ns_locked"), 1)
        self.assertEqual(c.fm1_value("ns_held"), 0)
        self.assertEqual(c.fm1_value("ns_named_snap"), 0)
        c._hub_in(result)
        c.pump(1000)
        self.assertEqual(len(c.card.reads), reads)
        self.assertFalse(c.card.writes)
        self.assertEqual(len(requests), 2)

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


class PreflightNativeSaveHub(NativeSaveHub):
    """Successor test-only route; the real guest's earlier proof is unchanged."""
    preflight = True

    def attempt(self, free, post_ref=False, prior=False, corrupt=False,
                pre_ref=False, late_row=False, stale_ready=False, silence=False, start=False,
                substitute=None):
        c = self.joined_rig()
        c.card.projects[0] = ("Control", project("Probe", slots=(4 if pre_ref else 0,)))
        for slot in range(128):
            if slot not in free:
                c.card.samples.setdefault(slot, (f"{slot:02}_Occupied.wav", b"retain"))
        self.assertEqual(set(range(128)) - set(c.card.samples), set(free))
        if prior:
            c.card.samples[10] = (prior, b"retain even if unreadable")
        before_samples, before_projects = dict(c.card.samples), dict(c.card.projects)
        c.fm1_turn("K4", -1)
        c.pump(100)
        c.fm1_tap("SEL")
        c.fm1_tap("SEL")
        requests, events = [], []
        answer = c.card.answer

        def peer(msg):
            if msg[:8] == PREFIX:
                requests.append(msg)
                events.append(("op", msg[8]))
                if msg[8] == 0:
                    ready = requests[0] if stale_ready and len(requests) == 2 else msg
                    return [PREFIX + [1] + ready[9:]]
                return []
            if self.managed and msg[:8] == knobs.FILES + [1] and len(msg) >= 20:
                kind, pack, slot = msg[16:19]
                if kind == 5 and pack == 7 and slot in c.card.samples and msg[19] != 1:
                    name, raw = c.card.samples[slot]
                    if "CB Title 06-0001.wav" in name:
                        self.assertEqual(c.fm1_value("ns_managed"), 1)
                        self.assertEqual(c.fm1_value("ns_committed"), 0)
                        events.append(("pending-title", slot))
                    if substitute and f"CB {substitute} 06-0001.wav" in name and not any(
                        e[0] == "substitute" for e in events
                    ):
                        changed = bytearray(raw)
                        if substitute == "Title":
                            # A different fully valid title with identical
                            # whole WAV CRC. Existing byte proof must reject.
                            changed[56] = ord("B")
                            changed[120:124] = zlib.crc32(changed[44:120]).to_bytes(4, "little")
                            self.assertEqual(zlib.crc32(raw), zlib.crc32(changed))
                        else:
                            changed[72] ^= 1
                        c.card.samples[slot] = name, bytes(changed)
                        events.append(("substitute", slot))
            if msg == knobs.FILES + [11, 5, 7, 2, 247]:
                events.append(("pcm", len(requests)))
                if late_row and events.count(("pcm", 3)) == 3 and len(requests) == 3:
                    c.card.samples[4] = ("04_New.wav", b"preserve")
                replies = answer(msg)
                if corrupt:
                    rows = [row for row in replies if row[7] == 12]
                    return [replies[0], rows[0], rows[0], *rows[1:]]
                return replies
            return answer(msg)

        c.card.answer = peer
        self.assertEqual(c.fm1_value("ns_probe"), 1)
        c.pump(100)
        c.fm1_tap("SAVE")
        c.pump(100)
        self.assertGreater(c.fm1_value("ns_preflight"), 0)
        self.assertGreater(c.fm1_value("ns_lease"), 0)
        self.assertEqual(c.fm1_value("ns_edit"), 1)
        self.assertEqual(c.fm1_value("bp_focus_value"), c.join_cutoff - 8)
        if start:
            c._hub_in([0xfa])
        fresh_ready = False
        for _ in range(150):
            c.pump(100)
            if stale_ready and len(requests) == 2 and not fresh_ready:
                c.pump(100)
                self.assertEqual([m[8] for m in requests], [0, 0])
                self.assertFalse(c.card.writes)
                c._hub_in(PREFIX + [1] + requests[1][9:])
                fresh_ready = True
            if c.fm1_value("ns_refused") or any(m[8] == 2 for m in requests):
                break
        dispatch = [m for m in requests if m[8] == 2]
        if dispatch:
            self.assertEqual([m[8] for m in requests], [0, 0, 2])
            self.assertNotEqual(requests[0][9:14], requests[1][9:14])
            self.assertEqual(requests[1][9:], requests[2][9:])
            self.assertIn(("pcm", 1), events)
            self.assertLess(events.index(("pcm", 1)), events.index(("op", 2)))
            self.assertFalse(c.card.writes)
            name, raw = c.card.projects[5]
            raw = bytearray(raw)
            raw[0x28D30] = 83
            if post_ref:
                raw[0x28CEC] = 4
            c.card.projects[5] = (name, bytes(raw))
            crc = zlib.crc32(raw)
            result = PREFIX + [3] + dispatch[0][9:16] + [0] + [
                (crc >> i) & 127 for i in (28, 21, 14, 7, 0)] + [247]
            if silence:
                c.pump(6500)
                self.assertEqual(c.fm1_value("ns_held"), 0)
                c._hub_in(result)  # even a matching late success cannot restart
                c.pump(1000)
                self.assertEqual(len(requests), 3)
            else:
                c._hub_in(result)
                c.pump(30000)
        else:
            self.assertEqual(c.card.projects, before_projects)
        self.assertTrue(all(c.card.samples.get(k) == v for k, v in before_samples.items()))
        self.assertEqual(c.card.projects[0], before_projects[0])
        self.assertEqual(c.fm1_value("ns_held"), 0, c.hub_log_text(20))
        return c, dispatch, events

    def test_two_slots_must_refuse_before_native_dispatch(self):
        c, dispatch, _ = self.attempt({2, 3})
        self.assertFalse(dispatch, "native save dispatched without room for title")
        self.assertFalse(c.card.writes)
        self.assertEqual(c.fm1_value("ns_refused"), 1)

    def test_three_slots_publish_frozen_revision(self):
        c, dispatch, events = self.attempt({2, 3, 4})
        self.assertEqual(len(dispatch), 1)
        self.assertIn(("pcm", 3), events)
        self.assertEqual(len(c.card.written), 3, c.hub_log_text(25))
        self.assertEqual(c.fm1_value("ns_result"), 1)
        slot = c.card.written[1][0]
        self.assertEqual(c.card.samples[slot][1][knobs.CUTOFF_AT] & 127, c.join_cutoff)
        crc = zlib.crc32(c.card.projects[5][1])
        self.assertEqual(int.from_bytes(c.card.samples[slot][1][64:68], "little"), crc)
        raw = c.card.samples[c.card.written[-1][0]][1]
        self.assertEqual(raw[44:58], b"CBN1" + bytes([1, 7, 5, 2]) + crc.to_bytes(4, "little") + b"AA")
        self.assertEqual(int.from_bytes(raw[120:124], "little"), zlib.crc32(raw[44:120]))
        self.assertEqual(c.fm1_value("bp_focus_value"), c.join_cutoff - 8)

    def test_preflight_requires_fresh_ready_after_old_lease(self):
        c, dispatch, _ = self.attempt({2, 3, 4}, stale_ready=True)
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(c.fm1_value("ns_result"), 1)

    def test_silent_native_result_cannot_restart_after_preflight(self):
        c, dispatch, _ = self.attempt({2, 3, 4}, silence=True)
        self.assertEqual(len(dispatch), 1)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.fm1_value("ns_result"), 0)

    def test_post_save_reference_blocks_buddy_writes(self):
        c, dispatch, _ = self.attempt({2, 3, 4}, post_ref=True)
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(c.card.projects[5][1][0x28CEC], 4)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.fm1_value("ns_result"), 0)
        self.assertEqual(c.fm1_value("ns_refused"), 1)

    def test_transport_start_during_preflight_prevents_dispatch(self):
        c, dispatch, _ = self.attempt({2, 3, 4}, start=True)
        self.assertFalse(dispatch)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.fm1_value("ns_refused"), 1)

    def test_missing_but_referenced_slot_is_not_free(self):
        c, dispatch, _ = self.attempt({2, 3, 4}, pre_ref=True)
        self.assertFalse(dispatch)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.fm1_value("ns_refused"), 1)

    def test_late_pcm_row_blocks_first_buddy_write(self):
        c, dispatch, _ = self.attempt({2, 3, 4}, late_row=True)
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(c.card.samples[4], ("04_New.wav", b"preserve"))
        self.assertFalse(c.card.writes)
        self.assertEqual(c.fm1_value("ns_refused"), 1)

    def test_prior_or_malformed_archive_is_not_overwritten(self):
        for name in ("10_CB Title 06-0001.wav", "10_CB Parts 06-BAD.wav", "10_CB Knobs 06-0001.wav"):
            with self.subTest(name=name):
                c, dispatch, _ = self.attempt({2, 3, 4}, prior=name)
                self.assertFalse(dispatch)
                self.assertFalse(c.card.writes)
                self.assertEqual(c.fm1_value("ns_refused"), 1)

    def test_duplicate_pcm_row_refuses_before_native_dispatch(self):
        c, dispatch, _ = self.attempt({2, 3, 4}, corrupt=True)
        self.assertFalse(dispatch)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.fm1_value("ns_refused"), 1)


# The successor's first-revision cases are separate from the historical
# linked handshake cases (which intentionally reproduce #1237 unchanged).
for _name in dir(NativeSaveHub):
    if _name.startswith("test_") and _name not in PreflightNativeSaveHub.__dict__:
        setattr(PreflightNativeSaveHub, _name, None)


class ManagedTitleSaveHub(PreflightNativeSaveHub):
    """First managed revision, using the actual compiled writers."""

    managed = True

    def test_managed_knob_writer_binds_exact_title(self):
        c, dispatch, events = self.attempt({2, 3, 4})
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(len(c.card.written), 3)
        self.assertIn(("pending-title", 4), events)
        parts, knob, title = [c.card.samples[slot][1] for slot, _, _ in c.card.written]
        self.assertEqual(knob[48], 4, "managed writer must emit title binding")
        self.assertEqual(knob[52], 3)
        self.assertEqual(int.from_bytes(knob[56:60], "little"), len(parts))
        self.assertEqual(int.from_bytes(knob[60:64], "little"), zlib.crc32(parts))
        self.assertEqual(int.from_bytes(knob[64:68], "little"), zlib.crc32(c.card.projects[5][1]))
        self.assertEqual(int.from_bytes(knob[68:72], "little"), len(title))
        self.assertEqual(int.from_bytes(knob[72:76], "little"), zlib.crc32(title[44:120]))
        self.assertEqual(knob[knobs.CUTOFF_AT + 8] & 127, c.join_cutoff)
        self.assertEqual(c.fm1_value("bp_focus_value"), c.join_cutoff - 8)
        self.assertEqual(c.fm1_value("ns_result"), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual(c.fm1_value("ns_committed"), 1)

    def test_same_checksum_wrong_title_never_commits(self):
        c, dispatch, events = self.attempt({2, 3, 4}, substitute="Title")
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(len(c.card.written), 3)
        self.assertIn(("substitute", 4), events)
        self.assertEqual(c.fm1_value("ns_result"), 0)
        self.assertEqual(c.fm1_value("ns_managed"), 3)
        self.assertEqual(c.fm1_value("ns_committed"), 0)

    def test_changed_knob_binding_never_publishes_title(self):
        c, dispatch, events = self.attempt({2, 3, 4}, substitute="Knobs")
        self.assertEqual(len(dispatch), 1)
        self.assertEqual(len(c.card.written), 2)
        self.assertIn(("substitute", 3), events)
        self.assertEqual(c.fm1_value("ns_result"), 0)
        self.assertEqual(c.fm1_value("ns_managed"), 3)
        self.assertEqual(c.fm1_value("ns_committed"), 0)


for _name in dir(PreflightNativeSaveHub):
    if _name.startswith("test_") and _name not in ManagedTitleSaveHub.__dict__:
        setattr(ManagedTitleSaveHub, _name, None)
