"""#1231: append C while both prior managed revisions remain recoverable."""
import unittest
import zlib
from unittest.mock import patch

import test_buddy_play_knob_hub as knobs
import test_managed_retained_locator as locator
import test_song_native_save_handshake_hub as native_save
from chain import Chain


def instrument_third(folder):
    """Append C in the isolated writer; preserve every prior slot."""
    def replace(file, old, new):
        locator.post.retention.intent.replace_file(folder, file, old, new)

    def edit(old, new):
        replace("app.c", old, new)

    edit("unsigned enabled,active,post,which,rows[3],slot[3],old_slot[3],bad,n;",
         "unsigned enabled,active,post,which,rows[3],seen_gen[3],slot[3],old_slot[3],bad,n;")
    edit("return ns_r.enabled?2u:1u;", "return ns_r.enabled?1u+ns_r.old_title.body[4]:1u;")
    edit("return sb_title_ctx.history.count==1 && st_complete(&sb_title_ctx.history)",
         "return sb_title_ctx.history.count<=2 && st_complete(&sb_title_ctx.history)")
    edit("sb_title_ctx.history.count!=1 || !ns_r_history()", "sb_title_ctx.history.count>2 || !ns_r_history()")
    edit("memset(ns_r.rows,0,sizeof ns_r.rows);ns_r.bad=0;",
         "memset(ns_r.rows,0,sizeof ns_r.rows);memset(ns_r.seen_gen,0,sizeof ns_r.seen_gen);ns_r.bad=0;")
    edit("        if(gen!=1 || ns_r.rows[kind]++)ns_r.bad=1;\n        ns_r.slot[kind]=id;", """
        unsigned latest=ns_r_gen()-1u;
        if(!gen || gen>latest || (ns_r.seen_gen[kind]&(1u<<(gen-1u)))){ns_r.bad=1;return;}
        ns_r.seen_gen[kind]|=1u<<(gen-1u);ns_r.rows[kind]++;
        if(gen==latest)ns_r.slot[kind]=id;
""")
    edit("    if(safe<3 || !f || ns_r.bad || f->listed!=1 || bs_knob_files!=1 ||\n"
         "       ns_r.rows[0]!=1 || ns_r.rows[1]!=1 || ns_r.rows[2]!=1 ||",
         "    unsigned prior=ns_r_gen()-1u;\n"
         "    if(safe<3 || !f || ns_r.bad || f->listed!=prior || bs_knob_files!=prior ||\n"
         "       ns_r.rows[0]!=prior || ns_r.rows[1]!=prior || ns_r.rows[2]!=prior ||")
    edit("b[49]>BP_NAMES || b[50]!=1 || b[51] || !ns_r_wave", "b[49]>BP_NAMES || b[50]!=ns_r_gen()-1u || b[51] || !ns_r_wave")
    edit("ns_r.pair[2]==1 && !ns_r.pair[3]", "ns_r.pair[2]==ns_r_gen()-1u && !ns_r.pair[3]")
    edit("!hpf_archive_valid(&ns_r.parser,ns_r.n,1)", "!hpf_archive_valid(&ns_r.parser,ns_r.n,ns_r_gen()-1u)")
    edit("d->pack,d->project,prior_crc,1)", "d->pack,d->project,prior_crc,ns_r_gen()-1u)")
    # The ordinary writer rotates its two-file history. For the isolated C
    # experiment, only use a fresh unreferenced address and do not reclaim A.
    f = "hub-parts-file.h"
    replace(f, "bs_parts_rotates=f->slot[1]!=HPF_NONE;",
            "bs_parts_rotates=ns_r_gen()!=3 && f->slot[1]!=HPF_NONE;")
    replace(f, "(f->slot[1]!=HPF_NONE)!=rotate ||", "(ns_r_gen()!=3 && (f->slot[1]!=HPF_NONE)!=rotate) ||")
    f = "buddy-play-knob-file.h"
    replace(f, "static int bs_knobs_need_slot(void){return bs_knob_files<2;}",
            "static int bs_knobs_need_slot(void){return ns_r_gen()==3 || bs_knob_files<2;}")
    replace(f, "if(bp_ks.slot[1]!=KS_NONE || bp_ks.newgen!=", "if((ns_r_gen()!=3 && bp_ks.slot[1]!=KS_NONE) || bp_ks.newgen!=")
    replace(f, "    if(bp_ks.slot[1]!=KS_NONE){\n        bp_ks.verify=1;", "    if(ns_r_gen()!=3 && bp_ks.slot[1]!=KS_NONE){\n        bp_ks.verify=1;")


class ManagedThirdAppend(locator.ManagedRetainedLocator):
    @classmethod
    def setUpClass(cls):
        instrument = locator.instrument_locator

        def writer(folder):
            instrument(folder)
            instrument_third(folder)

        with patch.object(locator, "instrument_locator", side_effect=writer):
            super().setUpClass()

    def setUp(self):
        host = self.host
        try:
            self.host = self.writer_host
            a, requests, _ = native_save.ManagedTitleSaveHub.attempt(self, set(range(2, 11)))
            self.assertEqual(len(requests), 1)
            self.assertEqual(a.fm1_value("ns_managed"), 2)
            self.saved, self.projects = dict(a.card.samples), dict(a.card.projects)
            self.cutoff = a.join_cutoff
            a.close()
        finally:
            self.host = host
        self.a_samples, self.a_projects = dict(self.saved), dict(self.projects)
        b = self.prepare_b(rename=False)
        self.assertEqual(len(self.execute_b(b, post_change=self.change_native, probe=False,
                                            allow_retention=True)), 1)
        self.assertEqual(b.fm1_value("ns_managed"), 2)
        self.saved, self.projects = dict(b.card.samples), dict(b.card.projects)
        self.b_cutoff = b.join_cutoff
        b.close()

    def prepare_c(self):
        turn, pad = Chain.fm1_turn, Chain.rhythm_pad

        def third_turn(c, key, steps):
            return turn(c, key, -36 if key == "K1" and steps == -24 else steps)

        def third_pad(c, idx, *args, **kwargs):
            return pad(c, 12 if idx == 8 else idx, *args, **kwargs)

        with (patch.object(Chain, "fm1_turn", third_turn), patch.object(Chain, "rhythm_pad", third_pad)):
            c = self.prepare_b(rename=False)
        self.assertNotIn(c.join_cutoff, (self.cutoff, self.b_cutoff))
        return c

    def verify_prior_locations(self, projects, samples):
        self.assertEqual(self.cold_locator(projects, samples, gen=1, parts_slot=2), "VERIFIED 1")
        # The fresh verifier receives the actual B file bytes, with B's
        # real Parts slot recorded in its binding (not fake slot 2).
        prior_b = {2: samples[5], 3: samples[6], 4: samples[7]}
        self.assertEqual(self.cold_locator(projects, prior_b, gen=2, parts_slot=5), "VERIFIED 2")

    def execute_c(self, c, cancel=False):
        requests, self.cut_c_parts, self.cut_c_knobs = [], None, None
        answer = c.card.answer

        def peer(msg):
            if (msg[:8] == knobs.FILES + [1] and len(msg[8:-1]) >= 20
                    and msg[16:20] in ([5, 7, 9, 1], [5, 7, 10, 1])):
                if msg[18] == 9 and self.cut_c_parts is None:
                    self.cut_c_parts = dict(c.card.samples)
                elif msg[18] == 10 and self.cut_c_knobs is None:
                    self.cut_c_knobs = dict(c.card.samples)
            if msg[:8] != native_save.PREFIX:
                return answer(msg)
            requests.append(msg)
            if msg[8] == 0 and not cancel:
                return [native_save.PREFIX + [1] + msg[9:]]
            return []

        c.card.answer = peer
        c.fm1_tap("SAVE")
        c.pump(100)
        for _ in range(1500):
            c.pump(100)
            if c.fm1_value("ns_refused") or any(m[8] == (0 if cancel else 2) for m in requests):
                break
        dispatch = [m for m in requests if m[8] == 2]
        if cancel:
            c.fm1_tap("HOME")
            c.pump(12000)
        if dispatch:
            self.assertFalse(c.card.written)
            self.assertEqual(c.card.projects[1], self.projects[1])
            self.assertEqual(c.card.projects[2][1], self.projects[5][1])
            self.verify_prior_locations(c.card.projects, c.card.samples)
            name, data = c.card.projects[5]
            raw = bytearray(data)
            raw[0x28D30] ^= 2
            c.card.projects[5] = name, bytes(raw)
            crc = zlib.crc32(raw)
            result = native_save.PREFIX + [3] + dispatch[0][9:16] + [0] + [
                (crc >> i) & 127 for i in (28, 21, 14, 7, 0)
            ] + [247]
            c._hub_in(result)
            c.pump(45000)
        return requests, dispatch

    def test_third_append_keeps_both_prior_revisions(self):
        c = self.prepare_c()
        requests, dispatch = self.execute_c(c)
        self.assertEqual(len(dispatch), 1, "third SAVE must prepare B without rotating A")
        self.assertEqual([r[8] for r in requests], [0, 2])
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual([w[0] for w in c.card.written], [8, 9, 10])
        self.assertEqual(c.card.projects[1], self.projects[1])
        self.assertEqual(c.card.projects[2][1], self.projects[5][1])
        self.assertTrue(all(c.card.samples.get(k) == v for k, v in self.saved.items()))
        self.assertEqual(c.card.samples[8][1][50:52], b"\x03\x00")
        self.assertEqual(c.card.samples[9][1][50:52], b"\x03\x00")
        self.assertEqual(c.card.samples[10][1][48], 3)
        native = zlib.crc32(c.card.projects[5][1])
        self.assertEqual(int.from_bytes(c.card.samples[9][1][64:68], "little"), native)
        self.assertEqual(int.from_bytes(c.card.samples[10][1][52:56], "little"), native)
        self.assertEqual(c.card.samples[9][1][knobs.CUTOFF_AT + 8] & 127, c.join_cutoff)
        self.assertNotIn(c.card.samples[8][1][52:], (self.saved[2][1][52:], self.saved[5][1][52:]))
        self.assertEqual(c.card.samples[10][1][56:58], b"AA")
        for cut in (self.cut_c_parts, self.cut_c_knobs, c.card.samples):
            self.verify_prior_locations(c.card.projects, cut)
            self.assertTrue(all(cut.get(k) == v for k, v in self.saved.items()))
        self.assertNotIn(9, self.cut_c_parts)
        self.assertNotIn(10, self.cut_c_parts)
        self.assertNotIn(10, self.cut_c_knobs)

    def test_cancel_after_b_retained_before_native_keeps_a_and_b(self):
        c = self.prepare_c()
        requests, dispatch = self.execute_c(c, cancel=True)
        self.assertEqual([r[8] for r in requests], [0])
        self.assertFalse(dispatch)
        self.assertFalse(c.fm1_value("ns_held"))
        self.assertFalse(c.card.written)
        self.assertEqual(c.card.samples, self.saved)
        self.assertTrue(all(c.card.projects.get(k) == v for k, v in self.projects.items()))
        self.assertEqual(c.card.native_writes, [2])
        self.verify_prior_locations(c.card.projects, c.card.samples)

    def test_native_project_directory_full_never_reclaims_a(self):
        c = self.prepare_c()
        for slot in range(64):
            c.card.projects.setdefault(slot, (f"{slot:02}_Control.ncs", self.projects[5][1]))
        before = dict(c.card.projects)
        requests, dispatch = self.execute_c(c)
        self.assertFalse(requests or dispatch)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.card.native_writes or c.card.written)
        self.assertEqual(c.card.projects, before)
        self.assertEqual(c.card.samples, self.saved)

    def test_only_two_fresh_pcm_slots_refuses_without_retaining_or_rotating(self):
        c = self.prepare_c()
        c.card.samples[10] = ("10_Occupied.wav", b"preserve")
        before = dict(c.card.samples)
        requests, dispatch = self.execute_c(c)
        self.assertFalse(requests or dispatch)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.card.native_writes or c.card.written)
        self.assertEqual(c.card.projects, self.projects)
        self.assertEqual(c.card.samples, before)


for _name in dir(locator.ManagedRetainedLocator):
    if _name.startswith("test_") and _name not in ManagedThirdAppend.__dict__:
        setattr(ManagedThirdAppend, _name, None)


if __name__ == "__main__":
    unittest.main()
