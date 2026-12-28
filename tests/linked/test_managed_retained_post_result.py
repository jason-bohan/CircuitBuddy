"""#1231: changed-native B needs a verified retained A after native result."""
import unittest
import zlib
from unittest.mock import patch

import test_managed_native_retention_gate as retention


def instrument_post_result(folder):
    """Patch only the opt-in temporary retention host, preserving #1249."""
    def edit(old, new):
        retention.intent.replace_file(folder, "app.c", old, new)

    edit("static int ns_b_active(void),ns_b_poll(void),ns_b_start(void);",
         "static int ns_b_active(void),ns_b_poll(void),ns_b_start(void);\n"
         "static int ns_b_after_native(uint32_t),ns_b_post_ready(void);")
    edit("if(!ns_r.enabled || (ns_r.pre_ok && crc==ns_r.native))return 1;\n"
         "    ns_r_refuse(\"Native changed; previous revision not retained\");return 0;",
         "return ns_b_after_native(crc);")
    edit("    unsigned phase,block,pos,wire,wire_len,block_len,glen,gi;",
         "    unsigned phase,block,pos,wire,wire_len,block_len,glen,gi,post,post_verified;\n"
         "    uint32_t result_crc;")
    edit("NSB_AFTER, NSB_SOURCE, NSB_TARGET };", "NSB_AFTER, NSB_SOURCE, NSB_TARGET, NSB_POST_DRAIN };")
    edit("static int ns_b_active(void){return ns_b.active;}", """
static int ns_b_active(void){return ns_b.active;}
static int ns_b_post_ready(void){return ns_b.post_verified && ns_b.result_crc==ns_test_gate.crc;}
""")
    edit("    if(pos!=ns_b.n || pos>=sizeof ns_b.raw || b!=ns_b.raw[pos])ns_b.bad=1;",
         "    if(pos!=ns_b.n || pos>=sizeof ns_b.raw ||\n"
         "       (!(ns_b.post && ns_b.stage==NSB_SOURCE) && b!=ns_b.raw[pos]))ns_b.bad=1;")
    edit("    ns_b.active=1;ns_b.verified=0;ns_b_queue(NSB_LIST);return 1;",
         "    ns_b.active=1;ns_b.verified=ns_b.post=ns_b.post_verified=0;ns_b_queue(NSB_LIST);return 1;")
    edit("    ns_b_queue(after?NSB_SOURCE:NSB_WRITE);return 1;",
         "    ns_b_queue(after?(ns_b.post?NSB_TARGET:NSB_SOURCE):NSB_WRITE);return 1;")
    edit("    if(!ns_pf_match() || ns_b.bad || ns_b.n!=CB_RUSE_PROJECT_SIZE ||\n"
         "       direct.declared!=CB_RUSE_PROJECT_SIZE || ~direct.crc!=ns_r.native){",
         "    uint32_t expected=ns_b.post && ns_b.stage==NSB_SOURCE?ns_b.result_crc:ns_r.native;\n"
         "    if(!ns_pf_match() || ns_b.bad || ns_b.n!=CB_RUSE_PROJECT_SIZE ||\n"
         "       direct.declared!=CB_RUSE_PROJECT_SIZE || ~direct.crc!=expected){")
    edit("    if(ns_b.stage==NSB_SOURCE){ns_b_queue(NSB_TARGET);return 1;}", """
    if(ns_b.post){
        ns_b_queue(ns_b.stage==NSB_TARGET?NSB_SOURCE:NSB_POST_DRAIN);return 1;
    }
    if(ns_b.stage==NSB_SOURCE){ns_b_queue(NSB_TARGET);return 1;}
""")
    edit("static int ns_b_poll(void){", """
static int ns_b_after_native(uint32_t crc){
    if(!ns_r.enabled || (ns_r.pre_ok && crc==ns_r.native))return 1;
    if(!ns_r.pre_ok || !ns_b.verified || !ns_pf_match()){
        ns_b_fail("Retained native project unverified");return 0;
    }
    ns_b.post=1;ns_b.post_verified=0;ns_b.result_crc=crc;ns_b.active=1;
    ns_b_queue(NSB_AFTER);return 0;
}
static int ns_b_poll(void){
""")
    edit("    if(!ns_pf_match()){ns_b_fail(\"Native retention context changed\");return 1;}\n"
         "    enum direct_job job=", """
    if(!ns_pf_match()){ns_b_fail("Native retention context changed");return 1;}
    if(ns_b.stage==NSB_POST_DRAIN){
        if(direct.job!=DR_IDLE){ns_b_fail("Native retention transport busy");return 1;}
        if(direct.quiet || direct.close_pending)return 1;
        ns_b.active=ns_b.queued=0;ns_b.post_verified=1;
        bs_native.crc=ns_b.result_crc;bs_native.valid=1;ns_pf_start(1);return 1;
    }
    enum direct_job job=""")
    edit("        if(!st_finish(&ns_r.title,ns_r.n,d->pack,d->project,d->native_crc,1) ||",
         "        uint8_t prior_crc[4];\n"
         "        for(unsigned i=0;i<4;i++)prior_crc[i]=(uint8_t)(ns_r.native>>(8*i));\n"
         "        if(!st_finish(&ns_r.title,ns_r.n,d->pack,d->project,prior_crc,1) ||")
    edit("    if(final){\n        if(!ns_r.pre_ok || !ns_r.post_ok){",
         "    if(final){\n        if(!ns_r.pre_ok || !ns_r.post_ok ||\n"
         "           (ns_test_gate.crc!=ns_r.native && !ns_b_post_ready())){")
    edit('else if(!strcmp(what,"ns_retained"))*got=ns_b.verified;',
         'else if(!strcmp(what,"ns_retained"))*got=ns_b.verified;\n'
         '    else if(!strcmp(what,"ns_retained_post"))*got=ns_b.post_verified;')


class ManagedRetainedPostResult(retention.ManagedNativeRetentionGate):
    @classmethod
    def setUpClass(cls):
        instrument = retention.instrument_retention

        def writer(folder):
            instrument(folder)
            instrument_post_result(folder)

        with patch.object(retention, "instrument_retention", side_effect=writer):
            super().setUpClass()

    def test_changed_native_can_publish_only_after_retained_readback(self):
        c = self.prepare_b(rename=False)
        old = self.projects[5][1]
        self.assertEqual(len(self.execute_b(c, post_change=self.change_native, probe=False,
                                            allow_retention=True)), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual(c.fm1_value("ns_prior_post"), 1)
        self.assertEqual(c.fm1_value("ns_retained_post"), 1)
        self.assertGreaterEqual(c.card.reads.count((3, 7, 1)), 2)
        self.assertEqual(c.card.projects[1][0], "01_CB Retained 06-0001.ncs")
        self.assertEqual(c.card.projects[1][1], old)
        self.assertNotEqual(c.card.projects[5][1], old)
        self.assertEqual([w[0] for w in c.card.written], [5, 6, 7])
        self.assertTrue(all(c.card.samples.get(k) == v for k, v in self.saved.items()))
        native = zlib.crc32(c.card.projects[5][1])
        self.assertEqual(int.from_bytes(c.card.samples[6][1][64:68], "little"), native)
        self.assertEqual(c.card.samples[6][1][retention.knobs.CUTOFF_AT + 8] & 127, c.join_cutoff)
        self.assertEqual(int.from_bytes(c.card.samples[7][1][52:56], "little"), native)
        self.assertEqual(c.card.samples[7][1][56:58], b"AA")
        self.assertNotEqual(c.card.samples[5][1][52:], self.saved[2][1][52:])

    def assert_post_refusal(self, c):
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("ns_retained_post"), 0)
        self.assertFalse(c.fm1_value("ns_held"))
        self.assertFalse(c.card.written)
        self.assertTrue(c.card.samples == self.saved)
        self.assertEqual(c.card.native_writes, [1])

    def test_retained_native_changed_after_dispatch_refuses_buddy_write(self):
        c = self.prepare_b(rename=False)

        def mutate_backup(guest):
            self.change_native(guest)
            name, data = guest.card.projects[1]
            raw = bytearray(data)
            raw[0x28D30] ^= 1
            guest.card.projects[1] = name, bytes(raw)

        self.assertEqual(len(self.execute_b(c, post_change=mutate_backup, probe=False,
                                            allow_retention=True)), 1)
        self.assert_post_refusal(c)
        self.assertNotEqual(c.card.projects[1][1], self.projects[5][1])

    def test_retained_locator_renamed_after_dispatch_refuses(self):
        c = self.prepare_b(rename=False)

        def rename_backup(guest):
            self.change_native(guest)
            guest.card.projects[1] = "01_Not Retained.ncs", guest.card.projects[1][1]

        self.assertEqual(len(self.execute_b(c, post_change=rename_backup, probe=False,
                                            allow_retention=True)), 1)
        self.assert_post_refusal(c)
        self.assertEqual(c.card.projects[1][1], self.projects[5][1])

    def test_prior_buddy_archive_changed_after_native_refuses_publication(self):
        c = self.prepare_b(rename=False)

        def mutate_knobs(guest):
            self.change_native(guest)
            name, data = guest.card.samples[3]
            raw = bytearray(data)
            raw[retention.knobs.CUTOFF_AT] ^= 1
            guest.card.samples[3] = name, bytes(raw)

        self.assertEqual(len(self.execute_b(c, post_change=mutate_knobs, probe=False,
                                            allow_retention=True)), 1)
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertEqual(c.fm1_value("ns_retained_post"), 1)
        self.assertFalse(c.card.written)
        self.assertFalse(c.fm1_value("ns_held"))
        self.assertTrue(all(c.card.samples.get(k) == v for k, v in self.saved.items() if k != 3))
        self.assertEqual(c.card.projects[1][1], self.projects[5][1])

    def test_fresh_source_reread_disagrees_with_native_result(self):
        c = self.prepare_b(rename=False)
        substituted = []

        def mutate_source_during_post_read(guest):
            self.change_native(guest)
            answer = guest.card.answer

            def peer(msg):
                if (msg[:8] == retention.knobs.FILES + [1] and len(msg) >= 20
                        and msg[16:20] == [3, 7, 5, 2] and not substituted
                        and guest.fm1_value("ns_retention_stage") == 4):
                    name, data = guest.card.projects[5]
                    raw = bytearray(data)
                    raw[0x28D30] ^= 2
                    guest.card.projects[5] = name, bytes(raw)
                    substituted.append(True)
                return answer(msg)

            guest.card.answer = peer

        self.assertEqual(len(self.execute_b(c, post_change=mutate_source_during_post_read,
                                            probe=False, allow_retention=True)), 1)
        self.assertTrue(substituted)
        self.assert_post_refusal(c)
        self.assertEqual(c.card.projects[1][1], self.projects[5][1])


for _name in dir(retention.ManagedNativeRetentionGate):
    if _name.startswith("test_") and _name not in ManagedRetainedPostResult.__dict__:
        setattr(ManagedRetainedPostResult, _name, None)


if __name__ == "__main__":
    unittest.main()
