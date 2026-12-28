"""#1231: ordinary named Songs SAVE without an extra rename gesture."""
import unittest
import zlib
from unittest.mock import patch

import test_buddy_play_knob_hub as knobs
import test_managed_parts_intent as intent
import test_managed_previous_open as previous
import test_managed_second_revision as second


def instrument_keep_name(folder):
    def replace(name, old, new):
        intent.replace_file(folder, name, old, new)

    replace("app.c", '#include "direct-rhythm.h"', """
struct sb_state;struct song_native_deps;
static unsigned ns_keep_active;
static int ns_keep_take(struct song_native_deps *d);
static void ns_keep_start_done(void);
static int ns_keep_publish(struct sb_state *,struct song_native_deps *);
#include "direct-rhythm.h" """)
    replace("hub-song-browser.h",
            '                s->joined=1;bs_native.valid=1;bs_native.crc=direct_le32(d->native_crc);\n'
            '                hpf_join_save(d->pack,d->project);app_redraw();',
            '                if(!ns_keep_take(d)){direct_status("Title unverified - SAVE refused");return 1;}\n'
            '                s->joined=1;bs_native.valid=1;bs_native.crc=direct_le32(d->native_crc);\n'
            '                hpf_join_save(d->pack,d->project);ns_keep_start_done();app_redraw();')
    replace("app.c", "if(e->intent!=SONG_NAME_RENAME || sb_unchanged_name(e,sb_title(d)))return 0;",
            "if(e->intent!=SONG_NAME_RENAME || "
            "(sb_unchanged_name(e,sb_title(d)) && !ns_keep_active))return 0;")
    # For a normal SAVE the existing title is the explicit name. Publish
    # the new *generation* through the guarded title writer without
    # manufacturing a button event or pretending the player renamed it.
    replace("app.c", "    s->joined=0;\n    for(unsigned i=0;i<4;i++)d->native_crc[i]",
            "    if(ns_keep_publish(s,d))return;\n"
            "    s->joined=0;\n    for(unsigned i=0;i<4;i++)d->native_crc[i]")
    anchor = "static int ns_r_enabled(void){return ns_r.enabled;}"
    replace("app.c", anchor, anchor + """

static int ns_keep_take(struct song_native_deps *d){
    if(ns_name.length)return 1;  /* explicit editor confirmation unchanged */
    struct sb_state *s=sb();struct sns_context live=ns_test_live();
    const struct st_observer *old=sb_title(d);
    if(!s || !d || !d->ready || !s->detail || s->joined || s->copy ||
       s->title_edit || s->phase!=SB_READY || d->scan_mode ||
       !live.stopped || !sb_save_binding(d,d->project) || !sb_title_writable(d) ||
       cb_song_recording_busy() || ns_keep_active || ns_test_gate.tx ||
       sb_title_ctx.history.count!=1 || !ns_r_history() || !old || !old->valid)return 0;
    struct song_name_editor e={0};
    unsigned n=old->record.body[7];
    if(!song_name_valid((const char *)old->record.body+12,n,1) ||
       song_name_begin(&e,1,SONG_NAME_RENAME,(const char *)old->record.body+12,n)!=SONG_NAME_OK)return 0;
    ns_keep_active=1;
    if(!ns_r_capture(d,&e)){ns_keep_active=0;return 0;}
    ns_name=e;
    return 1;  /* hpf_join_save now freezes the performance before preflight */
}
static void ns_keep_start_done(void){
    if(ns_keep_active && !ns_pf_phase){
        ns_keep_active=0;ns_name.length=0;memset(&ns_r,0,sizeof ns_r);
    }
}
static int ns_keep_publish(struct sb_state *s,struct song_native_deps *d){
    if(!ns_keep_active)return 0;
    struct st_observer *t=sb_title(d);
    if(!ns_r.enabled || !ns_r.pre_ok || !ns_r.post_ok || !t || !t->valid ||
       !ns_r_history() || ns_name.length!=ns_r.old_title.body[7] ||
       memcmp(ns_name.text,ns_r.old_title.body+12,ns_name.length)){
        ns_keep_active=0;ns_m_fail();bs_join_status(BS_PARTS_ONLY,"Managed SAVE incomplete");
        return 1;
    }
    s->joined=0;
    for(unsigned i=0;i<4;i++)d->native_crc[i]=(uint8_t)(ns_test_gate.crc>>(8*i));
    memcpy(t->title,ns_name.text,ns_name.length+1u);
    ns_name.length=0;ns_keep_active=0;
    sb_guard_begin(s);return 1;
}
""")


class ManagedKeepName(previous.ManagedPreviousOpen):
    @classmethod
    def setUpClass(cls):
        instrument = second.instrument_second

        def writer(folder):
            instrument(folder)
            instrument_keep_name(folder)

        with patch.object(second, "instrument_second", side_effect=writer):
            super().setUpClass()

    def test_normal_save_can_keep_title(self):
        writer = self.prepare_b(rename=False)
        def later_edit(c):
            self.assertEqual(c.fm1_value("ns_edit"), 1)
            self.assertEqual(c.fm1_value("bp_focus_value"), c.join_cutoff - 8)

        dispatch = self.execute_b(writer, post_change=later_edit, probe=False)
        self.assertEqual(len(dispatch), 1)
        self.assertEqual([m[8] for m in self.b_requests], [0, 2])
        self.assertEqual(writer.fm1_value("ns_managed"), 2)
        self.assertEqual([x[0] for x in writer.card.written], [5, 6, 7])
        self.assertEqual(writer.card.samples[7][1][56:58], b"AA")
        self.assertEqual(writer.card.samples[7][1][49], 7)  # title bound to actual pack
        self.assertEqual(writer.card.samples[7][1][48], 2)  # new title generation
        self.assertEqual(writer.card.samples[6][1][48], 4)
        self.assertEqual(writer.card.samples[6][1][knobs.CUTOFF_AT + 8] & 127,
                         writer.join_cutoff)
        self.assertNotEqual(writer.card.samples[5][1][52:], self.saved[2][1][52:])
        self.assertEqual(int.from_bytes(writer.card.samples[6][1][72:76], "little"),
                         zlib.crc32(writer.card.samples[7][1][44:120]))
        self.assertEqual(writer.fm1_value("ns_editor"), 0)
        self.assertTrue(all(writer.card.samples.get(k) == v for k, v in self.saved.items()))
        second_cutoff = writer.join_cutoff
        files = dict(writer.card.samples)
        writer.close()
        c = self.cold(files, expected_title="AA")
        start = len(c.hub_log)
        c.fm1_tap("SEL")
        c.pump(15000)
        self.assertEqual(c.fm1_value("ns_open"), 7)
        self.assertEqual(c.fm1_value("ns_applied_gen"), 2)
        self.assertEqual(self.last_cutoff(start), second_cutoff)
        self.assertFalse(c.card.writes)
        c.close()
        self.previous(files, "AA")
        for cut in (self.cut_b_parts, self.cut_b_knobs):
            with self.subTest(cut=sorted(cut)):
                self.previous(cut, "AA", after_refusal=True)

    def test_keep_name_needs_three_fresh_slots_without_rotation(self):
        c = self.prepare_b(rename=False)
        c.card.samples[7] = ("07_Occupied.wav", b"retain")
        before = dict(c.card.samples)
        self.assertEqual(self.execute_b(c, probe=False), [])
        self.assertEqual(self.b_requests, [])
        self.assertEqual(c.fm1_value("ns_refused"), 1)
        self.assertFalse(c.fm1_value("ns_held"))
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.card.projects, self.projects)


for _name in dir(previous.ManagedPreviousOpen):
    if _name.startswith("test_") and _name not in ManagedKeepName.__dict__:
        setattr(ManagedKeepName, _name, None)


if __name__ == "__main__":
    unittest.main()
