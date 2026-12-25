"""Read-only legacy Songs discovery through compiled FM-1 USB host."""
import shutil
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zlib import crc32

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_hub_rack_save
from chain import Chain, build_serve_host
from rhythm_card import project
from rhythm_project_format import pattern_offset
from test_kit_chain import CARD, title_hash

FILES = [240, 0, 32, 41, 1, 99, 3]


class HubSongBrowser(unittest.TestCase):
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
                needle = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle) == 1
                app.write_text(source.replace(needle, needle + r"""
    else if(!strcmp(what,"songs_test_pack_hash")){
        struct sb_state *s=sb();const struct sb_pack_label *l=s?sb_label(s):0;
        *got=-1;
        if(l && l->id==s->pack){
            uint32_t hash=0;for(const char *p=l->name;*p;p++)hash=31u*hash+(uint8_t)*p;
            *got=(int)(hash&0x7fffffffu);
        }
    }
    else if(!strcmp(what,"songs_test_row_pack")){
        struct sb_state *s=sb();*got=-1;
        if(s && s->phase==SB_READY && s->cursor<s->total)*got=sb_row_pack(s,s->cursor%4u);
    }
    else if(!strcmp(what,"songs_test_cursor"))*got=sb()?sb()->cursor:-1;
    else if(!strcmp(what,"songs_test_dep_ready")){struct song_native_deps *d=sb_deps(sb());*got=d && d->ready;}
    else if(!strcmp(what,"songs_test_dep_count")){struct song_native_deps *d=sb_deps(sb());*got=d && d->ready?snd_count(d):0;}
    else if(!strcmp(what,"songs_test_dep_hits")){struct song_native_deps *d=sb_deps(sb());*got=d && d->ready?d->flip_hits:0;}
    else if(!strcmp(what,"songs_test_dep_unknown")){struct song_native_deps *d=sb_deps(sb());*got=d && d->ready?d->unknown_flips:0;}
    else if(!strcmp(what,"songs_test_guide_page")){
        struct song_native_deps *d=sb_deps(sb());*got=sb_guide(d)?sb_guide_project_page(d->project):-1;
    }
    else if(!strcmp(what,"songs_test_title_state"))*got=sb_title_ctx.state;
    else if(!strcmp(what,"songs_test_title_edit"))*got=sb() && sb()->title_edit;
    else if(!strcmp(what,"songs_test_detail_title_hash")){
        struct sb_state *s=sb();*got=-1;
        if(s && s->detail && s->cursor<s->total){struct song_list_row r;sb_native_row(s,&r);
            uint32_t h=0;for(const char *p=r.name;*p;p++)h=31u*h+(uint8_t)*p;*got=h&0x7fffffffu;}
    }
    else if(!strcmp(what,"songs_test_copy_result"))*got=sc.stage==SC_DONE?1:sc.stage==SC_PARTIAL?2:sc.stage==SC_REFUSED?3:0;
    else if(!strcmp(what,"songs_test_guide_stage")){
        struct sb_manual_guide *g=sb_guide(sb_deps(sb()));*got=g?g->stage:0;
    }
    else if(!strcmp(what,"songs_test_save_target")){
        struct sb_manual_guide *g=sb_guide(sb_deps(sb()));*got=g?g->save.target:-1;
    }
    else if(!strcmp(what,"songs_test_guide_pack")){
        struct sb_manual_guide *g=sb_guide(sb_deps(sb()));*got=g?g->observed_pack:-1;
    }
    else if(!strcmp(what,"songs_test_guide_reported")){
        struct sb_manual_guide *g=sb_guide(sb_deps(sb()));*got=g?g->reported_slot:-1;
    }
    else if(!strcmp(what,"songs_test_guide_queued")){
        struct sb_manual_guide *g=sb_guide(sb_deps(sb()));*got=g?g->queued:0;
    }
    else if(!strcmp(what,"songs_test_scan_total")){
        struct song_pcm_scan *b=sb_scan(sb_deps(sb()));*got=b?b->total:-1;
    }
    else if(!strcmp(what,"songs_test_scan_done")){
        struct song_pcm_scan *b=sb_scan(sb_deps(sb()));*got=b?b->done:-1;
    }
    else if(!strcmp(what,"songs_test_scan_ok")){
        struct song_pcm_scan *b=sb_scan(sb_deps(sb()));*got=b && !b->active?b->ok:-1;
    }
    else if(!strcmp(what,"songs_test_archive_total")){
        struct song_pcm_scan *b=sb_scan(sb_deps(sb()));*got=b?b->archive_total:-1;
    }
    else if(!strcmp(what,"songs_test_archive_ok")){
        struct song_pcm_scan *b=sb_scan(sb_deps(sb()));*got=b && !b->active?b->archive_ok:-1;
    }
    else if(!strcmp(what,"songs_test_takes")){
        struct song_native_deps *d=sb_deps(sb());struct song_take_plan *t=sb_takes(d);
        struct song_pcm_scan *b=sb_scan(d);
        *got=b && !b->active && t ? (t->bad?65536u:0u)+256u*t->count+t->ok:-1;
    }
    else if(!strcmp(what,"songs_test_scan_skips")){
        struct song_pcm_scan *b=sb_scan(sb_deps(sb()));*got=b && !b->active?256u*b->missing+2u*b->reserved+b->unknown:-1;
    }
    else if(!strcmp(what,"songs_test_scan_crc7_high")||!strcmp(what,"songs_test_scan_crc7_low")){
        struct song_pcm_scan *b=sb_scan(sb_deps(sb()));*got=-1;
        if(b && !b->active && (sps_has(b->good,7)||sps_has(b->bad,7))){
            uint32_t crc=direct_le32(sps_crc(b,7));*got=!strcmp(what,"songs_test_scan_crc7_high")?crc>>16:crc&65535u;
        }
    }
    else if(!strcmp(what,"songs_test_scan_crc127_high")||!strcmp(what,"songs_test_scan_crc127_low")){
        struct song_pcm_scan *b=sb_scan(sb_deps(sb()));*got=-1;
        if(b && !b->active && sps_has(b->good,127)){
            uint32_t crc=direct_le32(sps_crc(b,127));*got=!strcmp(what,"songs_test_scan_crc127_high")?crc>>16:crc&65535u;
        }
    }
    else if(!strcmp(what,"songs_test_scan_error")){
        struct song_native_deps *d=sb_deps(sb());*got=d?d->scan_error:0;
    }
    else if(!strcmp(what,"songs_test_check_state")){
        struct song_native_deps *d=sb_deps(sb());*got=d?d->check_state:0;
    }
    else if(!strcmp(what,"songs_test_check_crc")){
        struct song_native_deps *d=sb_deps(sb());*got=d && d->check_state==2?(int)(direct_le32(d->check_crc)&0x7fffffffu):-1;
    }
    else if(!strcmp(what,"songs_test_check_focus")){
        struct song_native_deps *d=sb_deps(sb());*got=d?d->focus:-1;
    }
    else if(!strcmp(what,"songs_test_pcm_states")){
        struct song_native_deps *d=sb_deps(sb());*got=-1;
        if(d && d->ready){unsigned h=0;for(unsigned i=0;i<5;i++)h=4u*h+snd_pcm_state(d,snd_row_slot(d,d->scroll+i));*got=h;}
    }
    else if(!strcmp(what,"songs_test_pcm_names")){
        struct song_native_deps *d=sb_deps(sb());*got=-1;
        if(d && d->ready){uint32_t h=0;for(unsigned i=0;i<5;i++){for(const char *p=d->names[i];*p;p++)h=31u*h+(uint8_t)*p;h=31u*h+255u;}*got=h&0x7fffffffu;}
    }
    else if(!strcmp(what,"songs_test_dep_scroll")){struct song_native_deps *d=sb_deps(sb());*got=d && d->ready?d->scroll:0;}
    else if(!strcmp(what,"songs_test_dep_base_hash")){
        struct song_native_deps *d=sb_deps(sb());*got=-1;
        if(d && d->ready){uint32_t h=0;for(unsigned i=0;i<8;i++)h=31u*h+d->base[i];*got=h&0x7fffffffu;}
    }
    else if(!strcmp(what,"songs_test_dep_flip_hash")){
        struct song_native_deps *d=sb_deps(sb());*got=-1;
        if(d && d->ready){uint32_t h=0;for(unsigned i=0;i<16;i++)h=31u*h+d->flips[i];*got=h&0x7fffffffu;}
    }
    else if(!strcmp(what,"songs_test_native_map_ready"))*got=direct.have_map;
    else if(!strcmp(what,"songs_test_native_map_hash")){
        uint32_t h=direct.have_map;
        for(unsigned i=0;i<8;i++)h=31u*h+direct.slot[i];
        *got=h&0x7fffffffu;
    }
    else if(!strcmp(what,"songs_test_seed_take")){
        track_begin(track_focus,4);
        for(unsigned i=0;i<4;i++)*track_at(track_focus,i)=(int16_t)(123+i);
        cb_take_count=4;*got=cb_take_count;
    }
    else if(!strcmp(what,"songs_test_exhaust_pool")){
        unsigned n=0;while(hp_lease()!=HP_NONE)n++;*got=n;
    }
    else if(!strcmp(what,"songs_test_fill_pool")){
        unsigned count=0;uint16_t last=HP_NONE,p;
        while((p=hp_lease())!=HP_NONE){last=p;count++;}
        if(last!=HP_NONE)hp_give(last);
        *got=count;
    }"""))
            return result

        with patch("shutil.copytree", side_effect=with_probe):
            cls.host = build_serve_host(cls.folder.name, hub=True)

    def setUp(self):
        self.c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(self.c.close)
        c = self.c
        c.pump(1800)
        c._hub_in([0xfc])
        c.pump(100)
        c.card.packs = {7: "Pack A", 12: "Pack B"}
        original = c.card.entries
        projects = {7: [(0, "First"), (2, "Same"), (5, "Same"), (12, "Fourth"),
                        (20, "Fifth"), (63, "Sixty-four")],
                    12: [(1, "Same"), (9, "Other")]}

        def entries(kind, pack):
            if kind == 3:
                return projects.get(pack, [])
            return original(kind, pack)

        c.card.entries = entries

    def open_songs(self):
        c = self.c
        c.fm1_buttons("HOME")
        c.pump(40)
        c.fm1_buttons("HOME", "SEQ")
        c.pump(40)
        c.fm1_buttons()
        c.pump(1200)

    def requests(self, start):
        return [m for _, way, m in self.c.hub_log[start:] if way == "F->R"]

    def test_browse_actual_native_projects_and_never_load(self):
        c = self.c
        start = len(c.hub_log)
        pages = c.fm1_value("track_pages_used")
        self.open_songs()
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        self.assertIn(FILES + [11, 2, 247], self.requests(start))
        self.assertIn(FILES + [11, 3, 7, 2, 247], self.requests(start))
        self.assertEqual(c.fm1_value("songs_state"), 3)  # complete legacy page
        self.assertEqual(c.fm1_value("songs_pack"), 7)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertEqual(c.fm1_value("songs_project"), 0)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("First"))
        list_path = Path(self.folder.name) / "live-songs-list.png"
        c.fm1_cmd(f"shot {list_path}", lambda t: t.startswith("ok"))
        with Image.open(list_path) as picture:
            self.assertEqual(picture.size, (240, 240))
            list_frame = picture.tobytes()
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_project"), 5)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Same"))
        c.fm1_turn("SELECT", 2)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"), 20)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Fifth"))
        c.fm1_turn("SELECT", -1)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"), 12)
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertIn(FILES + [11, 3, 12, 2, 247], self.requests(start))
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertEqual(c.fm1_value("songs_project"), 1)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Same"))
        c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("songs_detail"), 1)
        detail_path = Path(self.folder.name) / "live-songs-detail.png"
        c.fm1_cmd(f"shot {detail_path}", lambda t: t.startswith("ok"))
        with Image.open(detail_path) as picture:
            self.assertEqual(picture.size, (240, 240))
            self.assertNotEqual(picture.tobytes(), list_frame)
        c.fm1_tap("SEL")  # Legacy records are deliberately not openable.
        self.assertEqual(c.fm1_value("songs_detail"), 1)
        c.fm1_tap("SEQ")
        c.fm1_tap("SEQ")
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes, [])
        self.assertEqual(c.card.reads, [])
        self.assertFalse(any(m and m[0] == 0xcf for m in self.requests(start)))

    def test_unconfirmed_stop_refuses_scan_and_retry_needs_fresh_stop(self):
        c = self.c
        c._hub_in([0xfa])
        c.pump(100)
        start = len(c.hub_log)
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.fm1_tap("SEL")
        c.pump(200)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        c._hub_in([0xfc])
        c.pump(100)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        c.fm1_tap("HOME")
        self.assertFalse(c.card.session)
        self.assertFalse(c.card.writes)

    def header_pixels(self, top=0, bottom=18):
        path = Path(self.folder.name) / "pack-header.png"
        self.c.fm1_cmd(f"shot {path}", lambda t: t.startswith("ok"))
        with Image.open(path) as picture:
            return sha256(picture.crop((0, top, 240, bottom)).tobytes()).digest()

    def test_actual_pack_title_refresh_and_sparse_switch(self):
        c = self.c
        self.open_songs()
        first = self.header_pixels()
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), title_hash("Pack A"))
        c.fm1_tap("HOME")
        c.card.packs[7] = "Renamed pack"
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_pack"), 7)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("First"))
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), title_hash("Renamed pack"))
        self.assertNotEqual(first, self.header_pixels())
        first = self.header_pixels()
        start = len(c.hub_log)
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertIn(FILES + [11, 2, 247], self.requests(start))
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), title_hash("Pack B"))
        self.assertNotEqual(first, self.header_pixels())
        c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("songs_detail"), 1)
        detail = self.header_pixels()
        c.fm1_tap("HOME")
        c.card.packs[12] = "Another long label " * 4
        self.open_songs()
        c.fm1_turn("K1", 1)
        c.pump(1200)
        c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), title_hash(c.card.packs[12]))
        self.assertNotEqual(detail, self.header_pixels())
        self.assertFalse(c.card.writes)

    def test_label_optional_when_only_directory_page_fits(self):
        c = self.c
        self.assertGreater(c.fm1_value("songs_test_fill_pool"), 1)
        pages = c.fm1_value("track_pages_used")
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertEqual(c.fm1_value("songs_pack"), 7)
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), -1)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertEqual(c.fm1_value("songs_total"), 2)
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), -1)
        c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.writes)

    def test_empty_pack_keeps_exact_label_and_can_navigate(self):
        c = self.c
        c.card.packs[9] = "Empty pack"
        self.open_songs()
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        self.assertEqual(c.fm1_value("songs_pack"), 9)
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), title_hash("Empty pack"))
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), title_hash("Pack B"))
        self.assertFalse(c.card.writes)

    def test_removed_pack_never_falls_through_to_another_pack(self):
        c = self.c
        self.open_songs()
        del c.card.packs[12]
        start = len(c.hub_log)
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        self.assertNotIn(FILES + [11, 3, 12, 2, 247], self.requests(start))
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_pack"), 7)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(c.card.writes)

    def test_cold_replug_stop_not_seen_is_not_known_playing(self):
        c = self.c
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(150)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(1800)
        start = len(c.hub_log)
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_error"), 5)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c._hub_in([0xfa])
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_error"), 1)
        c._hub_in([0xfc])
        c.pump(100)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(any(m and m[0] in (0xfa, 0xfb, 0xfc) for m in self.requests(start)))
        self.assertFalse(c.card.writes)

    def test_play_edge_during_directory_drains_old_rows_without_replay(self):
        c = self.c
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if msg[:10] == FILES + [11, 3, 7] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay
        self.open_songs()
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_state"), 2)
        self.assertTrue(c.card.session)
        c._hub_in([0xfa])
        c._hub_in([0xfc])
        for packet in held:
            c._hub_in(packet)
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        self.assertFalse(c.card.session)
        start = len(c.hub_log)
        c.pump(1200)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.card.answer = answer
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(c.card.writes)

    def test_malformed_or_incomplete_directory_never_publishes_rows(self):
        c = self.c
        answer = c.card.answer
        for mode in ("duplicate", "unsorted", "wrong count", "wrong pack"):
            with self.subTest(mode=mode):
                def break_list(msg, mode=mode):
                    replies = answer(msg)
                    if msg[:10] == FILES + [11, 3, 7]:
                        if mode == "duplicate":
                            replies = [replies[0], replies[1], replies[1], *replies[2:]]
                        elif mode == "unsorted":
                            replies = [replies[0], replies[2], replies[1], *replies[3:]]
                        elif mode == "wrong count":
                            replies = replies[:-1]
                        else:
                            replies = [p[:9] + [12] + p[10:] for p in replies]
                    return replies

                c.card.answer = break_list
                self.open_songs()
                c.pump(4400)
                self.assertEqual(c.fm1_value("songs_state"), 4)
                self.assertEqual(c.fm1_value("songs_total"), 0)
                self.assertFalse(c.card.session)
                c.fm1_tap("HOME")
                c.pump(300)
                self.assertEqual(c.fm1_value("songs_state"), 0)
        c.card.answer = answer
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(c.card.writes)

    def search_all(self, query_s=False, settle=2400):
        c = self.c
        c.fm1_tap("EDIT")
        c.fm1_turn("K3", 1)
        c.pump(30)
        if query_s:
            c.fm1_turn("SELECT", 18)  # S
            c.pump(30)
            c.fm1_tap("SEL")
        c.fm1_tap("SAVE")
        c.pump(settle)

    def test_all_packs_search_really_scans_both_directories(self):
        c = self.c
        self.open_songs()
        start = len(c.hub_log)
        self.search_all()
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 8)
        self.assertEqual(self.requests(start).count(FILES + [11, 2, 247]), 2)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 7)
        self.assertIn(FILES + [11, 3, 7, 2, 247], self.requests(start))
        self.assertIn(FILES + [11, 3, 12, 2, 247], self.requests(start))
        c.fm1_turn("SELECT", 6)
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_project"), 1)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Same"))
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 12)
        c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("songs_detail"), 1)
        c.fm1_tap("SEQ")
        c.fm1_tap("EDIT")
        c.fm1_turn("K3", -1)
        c.pump(30)
        c.fm1_tap("HOME")  # draft scope cancelled
        self.assertEqual(c.fm1_value("songs_total"), 8)
        c.fm1_tap("EDIT")
        c.fm1_turn("K3", -1)
        c.pump(30)
        c.fm1_tap("SAVE")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertEqual(c.fm1_value("songs_total"), 2)
        self.assertEqual(c.fm1_value("songs_test_pack_hash"), title_hash("Pack B"))
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.reads)

    def test_global_filter_includes_duplicates_and_empty_pack(self):
        c = self.c
        c.card.packs[9] = "Empty pack"
        pages = c.fm1_value("track_pages_used")
        self.open_songs()
        self.search_all()
        before = self.header_pixels(18, 48)
        self.search_all(query_s=True)
        self.assertEqual(c.fm1_value("songs_total"), 5)
        self.assertNotEqual(before, self.header_pixels(18, 48))
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        c.fm1_turn("SELECT", 4)
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 12)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Same"))
        c.fm1_tap("EDIT")
        c.fm1_tap("SEQ")
        c.fm1_turn("SELECT", 25)  # Z
        c.pump(30)
        c.fm1_tap("SEL")
        c.fm1_tap("SAVE")
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEQ")
        c.fm1_tap("SAVE")
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_total"), 8)
        c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.writes)

    def test_global_count_and_cursor_do_not_wrap_at_255(self):
        c = self.c
        c.card.packs = {p: f"Pack {p}" for p in (1, 2, 7, 12, 31)}
        original = c.card.entries

        def entries(kind, pack):
            if kind == 3:
                return [(i, f"P{pack} Song {i}") for i in range(64)]
            return original(kind, pack)

        c.card.entries = entries
        self.open_songs()
        self.search_all(settle=5000)
        self.assertEqual(c.fm1_value("songs_total"), 320)
        for _ in range(4):
            c.fm1_turn("SELECT", 64)
            c.pump(5000)
            self.assertEqual(c.fm1_value("songs_total"), 320)
        self.assertEqual(c.fm1_value("songs_test_cursor"), 256)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 31)
        self.assertEqual(c.fm1_value("songs_project"), 0)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("P31 Song 0"))
        self.assertFalse(c.card.writes)

    def test_global_full_native_capacity_2048_names(self):
        c = self.c
        c.card.packs = {p: f"Pack {p}" for p in range(32)}
        original = c.card.entries

        def entries(kind, pack):
            if kind == 3:
                return [(i, f"P{pack} Song {i}") for i in range(64)]
            return original(kind, pack)

        c.card.entries = entries
        self.open_songs()
        start = len(c.hub_log)
        self.search_all(settle=18000)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 2048)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 0)
        self.assertEqual(c.fm1_value("songs_project"), 0)
        requests = self.requests(start)
        self.assertEqual(requests.count(FILES + [11, 2, 247]), 2)
        for p in range(32):
            self.assertEqual(requests.count(FILES + [11, 3, p, 2, 247]), 1)
        self.assertFalse(c.card.session)
        self.assertFalse(c.card.reads)
        self.assertFalse(c.card.writes)

    def test_global_incomplete_later_directory_times_out_without_rows(self):
        c = self.c
        self.open_songs()
        answer = c.card.answer

        def truncate(msg):
            replies = answer(msg)
            if msg[:10] == FILES + [11, 3, 12]:
                return replies[:-1]
            return replies

        c.card.answer = truncate
        self.search_all(settle=7000)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        self.assertFalse(c.card.session)
        c.card.answer = answer
        c.fm1_tap("SEL")
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_total"), 8)
        self.assertFalse(c.card.writes)

    def test_global_scan_rechecks_pack_inventory_before_publish(self):
        c = self.c
        self.open_songs()
        answer = c.card.answer
        listings = 0

        def remove_pack(msg):
            nonlocal listings
            if msg[:9] == FILES + [11, 2]:
                listings += 1
                if listings == 2:
                    del c.card.packs[12]
            return answer(msg)

        c.card.answer = remove_pack
        self.search_all()
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        c.card.answer = answer
        c.fm1_tap("SEL")
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(c.card.writes)

    def test_global_scan_never_publishes_partial_results_or_replays(self):
        c = self.c
        pages = c.fm1_value("track_pages_used")
        self.open_songs()
        answer = c.card.answer
        held = []

        def delay_second(msg):
            replies = answer(msg)
            if msg[:10] == FILES + [11, 3, 12] and not held:
                held.extend(replies)
                return replies[:1]
            return replies

        c.card.answer = delay_second
        self.search_all()
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_state"), 2)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        c._hub_in([0xfa])
        c._hub_in([0xfc])
        for packet in held[1:]:
            c._hub_in(packet)
        c.pump(1000)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        self.assertFalse(c.card.session)
        start = len(c.hub_log)
        c.pump(1200)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.card.answer = answer
        c.fm1_tap("SEL")
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_total"), 8)
        c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.writes)

    def native_fixture(self, batch=False):
        c = self.c
        image = bytearray(project("Same", [7, 7, 3, 255, 200, 0, 1, 2]))
        image[8:12] = (1).to_bytes(4, "little")
        # Two actual Flip slots at the first and last stored cells; rests,
        # upper/non-hit bits, and FF inheritance must not become references.
        for track, pat, step, hits, slot in ((0, 0, 0, 1, 99),
                                               (7, 7, 31, 32, 127),
                                               (3, 2, 10, 0, 55),
                                               (4, 5, 3, 128, 56),
                                               (6, 6, 5, 1, 255),
                                               (1, 2, 4, 1, 200)):
            at = pattern_offset(track, pat) + step * 8
            image[at+2], image[at+5] = hits, slot
        if batch:
            at = pattern_offset(7, 7) + 30*8
            image[at+2], image[at+5] = 1, 7
        original_entries = c.card.entries
        c.card.entries = lambda kind, pack: [(0, "Kick.wav"), (3, "03_CB Parts 02-0001.wav"),
                                               (7, "Kit seven.wav"), (99, "Flip.wav")] if (kind, pack) == (5, 12) else original_entries(kind, pack)
        original = c.card.file
        c.card.file = lambda kind, pack, slot: bytes(image) if (kind, pack, slot) == (3, 12, 1) else original(kind, pack, slot)
        return image

    def select_global_native_row(self):
        c = self.c
        self.open_songs()
        self.search_all()
        c.fm1_turn("SELECT", 6)
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 12)
        self.assertEqual(c.fm1_value("songs_project"), 1)
        c.fm1_tap("SEL")

    def test_saved_dependency_inspection_reads_exact_other_pack(self):
        c = self.c
        self.native_fixture()
        # Establish the actual active project's native map before browsing a
        # different saved pack: its Track 2 must still be the Snare afterward.
        c.rhythm_tap(8)
        c.rhythm_tap(0)
        c.rhythm.pad(8)
        c.pump(60)
        c.rhythm.pad(8, 0)
        c.pump(1500)
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))
        c.fm1_tap("HOME")
        c.pump(300)
        self.select_global_native_row()
        active = c.fm1_value("direct_project")
        self.assertEqual(c.fm1_value("songs_test_native_map_ready"), 1)
        active_map = c.fm1_value("songs_test_native_map_hash")
        pages = c.fm1_value("track_pages_used")
        start = len(c.card.reads)
        wire_start = len(c.hub_log)
        c.fm1_tap("EDIT")
        c.pump(1600)
        self.assertEqual(c.card.reads[start:], [(3, 12, 1)])
        self.assertIn(FILES + [11, 5, 12, 2, 247], self.requests(wire_start))
        self.assertEqual(c.fm1_value("direct_project"), active)
        self.assertEqual(c.fm1_value("songs_test_native_map_hash"), active_map)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        self.assertEqual(c.fm1_value("songs_test_dep_count"), 11)
        self.assertEqual(c.fm1_value("songs_test_dep_hits"), 3)
        self.assertEqual(c.fm1_value("songs_test_dep_unknown"), 1)
        self.assertEqual(c.fm1_value("songs_test_pcm_states"), 2*256+2*64+3*16)

        def byte_hash(values):
            h = 0
            for v in values:
                h = (31*h+v) & 0x7fffffff
            return h

        self.assertEqual(c.fm1_value("songs_test_dep_base_hash"), byte_hash([7, 7, 3, 255, 200, 0, 1, 2]))
        bitmap = bytearray(16)
        bitmap[99//8] |= 1 << (99%8)
        bitmap[127//8] |= 1 << (127%8)
        self.assertEqual(c.fm1_value("songs_test_dep_flip_hash"), byte_hash(bitmap))
        self.assertEqual(c.fm1_value("songs_test_pcm_names"),
                         byte_hash(b"Kit seven.wav\xffKit seven.wav\xff03_CB Parts 02-0001.wav\xff\xff\xff"))
        before = self.header_pixels(88, 208)
        c.fm1_turn("SELECT", 6)
        c.pump(800)
        self.assertEqual(c.fm1_value("songs_test_dep_scroll"), 6)
        self.assertEqual(c.fm1_value("songs_test_pcm_states"), 1*256+1*64+2*16+1*4)
        self.assertEqual(c.fm1_value("songs_test_pcm_names"), byte_hash(b"\xff\xffFlip.wav\xff\xff\xff"))
        self.assertEqual(self.requests(wire_start).count(FILES + [11, 5, 12, 2, 247]), 2)
        self.assertNotEqual(before, self.header_pixels(88, 208))
        c.fm1_tap("SEL")  # does not open or load the native project
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        c.fm1_tap("SEQ")
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 12)
        self.assertFalse(any(m and m[0] in (0xcf, 0xfa, 0xfb, 0xfc) for m in self.requests(wire_start)))
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def pcm_fixture(self, batch=False):
        self.native_fixture(batch=batch)
        c = self.c
        # A silence-only PCM fixture: RIFF header and two zero frames.
        wave = bytearray.fromhex("524946462800000057415645666d7420100000000100010080bb00000077010002001000646174610400000000000000")
        original = c.card.file
        c.card.file = lambda kind, pack, slot: bytes(wave) if (kind, pack, slot) == (5, 12, 7) else original(kind, pack, slot)
        self.select_global_native_row()
        c.fm1_tap("EDIT")
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        return wave

    def test_selected_pcm_readcheck_reads_inactive_pack_not_live_wave(self):
        c = self.c
        c.rhythm_tap(8)
        c.rhythm_tap(0)
        c.rhythm.pad(8)
        c.pump(60)
        c.rhythm.pad(8, 0)
        c.pump(1500)
        self.assertEqual(c.fm1_value("direct_title"), title_hash("Snare.wav"))
        c.fm1_tap("HOME")
        c.pump(300)
        wave = self.pcm_fixture()
        self.assertEqual(c.fm1_value("songs_test_native_map_ready"), 1)
        self.assertEqual(c.fm1_value("songs_test_seed_take"), 4)
        take = c.fm1_value("take_frames"), c.fm1_value("take_pcm_hash")
        before = len(c.card.reads)
        active_map = c.fm1_value("songs_test_native_map_hash")
        pages = c.fm1_value("track_pages_used")
        c.fm1_tap("SEL")
        c.pump(1400)
        self.assertEqual(c.card.reads[before:], [(5, 12, 7)])
        self.assertEqual(c.fm1_value("songs_test_check_state"), 2)
        self.assertEqual(c.fm1_value("songs_test_check_crc"), crc32(wave)&0x7fffffff)
        self.assertEqual((c.fm1_value("take_frames"), c.fm1_value("take_pcm_hash")), take)
        self.assertEqual(c.fm1_value("songs_test_native_map_hash"), active_map)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def manual_fixture(self):
        c=self.c
        image=self.native_fixture()
        self.select_global_native_row()
        c.fm1_tap("EDIT")
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"),1)
        c.fm1_turn("K3",1)
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),1)
        return image

    def guide_pcm_fixture(self, archives=None):
        c = self.c
        native = bytearray(project("Same", [7]*8))
        native[8:12] = (1).to_bytes(4, "little")
        at = pattern_offset(7, 7)+31*8
        native[at+2], native[at+5] = 32, 99
        wave = bytearray.fromhex("524946462800000057415645666d7420100000000100010080bb00000077010002001000646174610400000000000000")
        samples = {7: bytearray(wave), 99: bytearray(wave)}
        entries, file = c.card.entries, c.card.file
        def rows(kind, pack):
            archive_rows = [] if archives is None else [(slot,name) for slot,(name,_) in archives.items()]
            return sorted([(7, "Kit.wav"), (99, "Flip.wav")]+archive_rows) if (kind, pack)==(5, 12) else entries(kind, pack)
        c.card.entries = rows
        def fetch(kind, pack, slot):
            if (kind, pack, slot)==(3, 12, 1):
                return bytes(native)
            if (kind, pack)==(5, 12):
                if archives and slot in archives:
                    return bytes(archives[slot][1])
                return bytes(samples[slot]) if slot in samples else None
            return file(kind, pack, slot)
        c.card.file = fetch
        self.select_global_native_row()
        c.fm1_tap("EDIT"); c.pump(1800)
        c.fm1_turn("K2", 1); c.pump(100)
        c.fm1_tap("SEL"); c.pump(6000 if archives else 2000)
        self.assertEqual(c.fm1_value("songs_test_scan_total"), 2)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), 2)
        self.assertEqual(c.fm1_value("songs_test_scan_skips"), 0)
        return native, samples

    def test_guide_rechecks_archive_bytes_without_applying_them(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                if changed:
                    self.c.close();self.setUp()
                c=self.c
                parts=bytearray(test_hub_rack_save.HubRackSave.pack_files(7)[2][1])
                backup=bytearray(parts);backup[50:52]=(9999).to_bytes(2,"little")
                # Canonical 48 kHz mono wrapper carrying one knob row.
                payload=bytearray(27);payload[:4]=b"CBK1";payload[4:6]=bytes([1,1]);payload[6:8]=(1).to_bytes(2,"little")
                knob=bytearray(parts[:36]+b"cbks"+len(payload).to_bytes(4,"little")+payload+b"\0"+b"data"+(4800).to_bytes(4,"little")+bytes(4800))
                knob[4:8]=(len(knob)-8).to_bytes(4,"little")
                archives={10:("10_CB Parts 02-0001.wav",parts),11:("11_CB Parts 02-9999.wav",backup),
                          12:("CB Knobs 02-0001.wav",knob),13:("CB Parts 03-0001.wav",parts)}
                self.guide_pcm_fixture(archives)
                expected=[(5,12,i) for i in (7,10,11,12,99)]
                self.assertEqual([x for x in c.card.reads if x[:2]==(5,12)],expected)
                c.fm1_turn("K3",1);c.pump(100)
                self.manual_pack(12)
                c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
                if changed:
                    parts[65]^=1
                    knob[54]^=1
                before=len(c.card.reads);wire=len(c.hub_log)
                c.fm1_tap("SEL");c.pump(7000)
                self.assertEqual(c.card.reads[before:],[(3,12,1)]+expected)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"),5)
                self.assertEqual(c.fm1_value("songs_test_scan_ok"),2)
                self.assertEqual(c.fm1_value("songs_test_archive_ok"),1 if changed else 3)
                self.assertEqual(c.fm1_value("songs_test_archive_total"),3)
                self.assertFalse(c.card.writes)
                self.assertFalse(any(m and m[0] in (0xcf,0xfa,0xfb,0xfc) for m in self.requests(wire)))
                c.fm1_tap("SEQ");c.pump(200)
                self.assertEqual(c.fm1_value("songs_test_archive_total"),-1)

    def test_guide_verifies_assigned_take_bytes(self):
        for variant in ("unchanged", "changed", "missing", "removed", "conflict", "wrong-generation"):
            with self.subTest(variant=variant):
                if variant!="unchanged":
                    self.c.close();self.setUp()
                c=self.c
                files=test_hub_rack_save.HubRackSave.pack_files(7)
                parts=bytearray(files[2][1]);take=bytearray(files[3][1])
                backup=bytearray(parts);backup[50:52]=(9999).to_bytes(2,"little")
                archives={10:("CB Parts 02-0001.wav",parts),11:("CB Parts 02-9999.wav",backup)}
                if variant!="missing":
                    archives[3]=("03_CB Take 01.wav",take)
                if variant=="conflict":
                    # Both archives structurally valid but expect different bytes.
                    end=44+int.from_bytes(backup[40:44],"little")
                    backup[end-44]^=1
                if variant=="wrong-generation":backup[50:52]=(2).to_bytes(2,"little")
                self.guide_pcm_fixture(archives)
                self.assertEqual(c.fm1_value("songs_test_takes"),
                                 65536+256 if variant=="missing" else 65536+257 if variant in ("conflict","wrong-generation") else 257)
                self.assertEqual(c.card.reads.count((5,12,3)),0 if variant=="missing" else 1)
                c.fm1_turn("K3",1);c.pump(100)
                self.manual_pack(12)
                c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
                if variant=="changed":take[-2]^=1
                if variant=="removed":del archives[3]
                start=len(c.card.reads);wire=len(c.hub_log)
                c.fm1_tap("SEL");c.pump(7000)
                self.assertEqual(c.card.reads[start:].count((5,12,3)),0 if variant in ("missing","removed") else 1)
                self.assertEqual(c.fm1_value("songs_test_takes"),
                                 256 if variant=="changed" else 65536+256 if variant in ("missing","removed") else 65536+257 if variant in ("conflict","wrong-generation") else 257)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"),5)
                self.assertFalse(c.card.writes)
                self.assertFalse(any(m and m[0] in (0xcf,0xfa,0xfb,0xfc) for m in self.requests(wire)))
                self.assertEqual(c.fm1_value("take_playing"),0)

    def test_guide_take_checksum_cancel_retires_partial_result(self):
        c=self.c
        files=test_hub_rack_save.HubRackSave.pack_files(7)
        self.guide_pcm_fixture({10:("CB Parts 02-0001.wav",files[2][1]),3:files[3]})
        self.assertEqual(c.fm1_value("songs_test_takes"),257)
        c.fm1_turn("K3",1);c.pump(100)
        self.manual_pack(12)
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
        answer=c.card.answer;held=[]
        def delay(msg):
            replies=answer(msg)
            if msg[:8]==FILES+[1] and msg[16:19]==[5,12,3]:
                held[:]=replies[-1:]
                return replies[:-1]
            return replies
        c.card.answer=delay
        c.fm1_tap("SEL")
        # Wait for the actual take request, not a guessed delay that can
        # let the missing footer's own deadline retire the guide first.
        for _ in range(70):
            if held:break
            c.pump(100)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),7)
        self.assertEqual(c.fm1_value("songs_test_takes"),-1)
        c.fm1_turn("K3",-1);c.pump(100)
        c._hub_in(held[0]);c.pump(500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),0)
        self.assertEqual(c.fm1_value("songs_test_takes"),-1)
        self.assertFalse(c.card.session)
        self.assertFalse(c.card.writes)

    def test_guide_archive_checksum_cancel_retires_partial_result(self):
        c=self.c
        parts=bytearray(test_hub_rack_save.HubRackSave.pack_files(7)[2][1])
        self.guide_pcm_fixture({10:("CB Parts 02-0001.wav",parts)})
        c.fm1_turn("K3",1);c.pump(100)
        self.manual_pack(12)
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
        answer=c.card.answer;held=[]
        def delay(msg):
            replies=answer(msg)
            if msg[:8]==FILES+[1] and msg[16:19]==[5,12,10]:
                held[:]=replies[-1:]
                return replies[:-1]
            return replies
        c.card.answer=delay
        c.fm1_tap("SEL");c.pump(4500)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),7)
        self.assertEqual(c.fm1_value("songs_test_archive_ok"),-1)
        c.fm1_turn("K3",-1);c.pump(100)
        c._hub_in(held[0]);c.pump(500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),0)
        self.assertEqual(c.fm1_value("songs_test_archive_total"),-1)
        self.assertFalse(c.card.session)
        self.assertFalse(c.card.writes)

    def test_guide_rechecks_complete_pcm_baseline_after_native_read(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                if changed:
                    self.c.close()
                    self.setUp()
                c = self.c
                _, samples = self.guide_pcm_fixture()
                pages = c.fm1_value("track_pages_used")
                c.fm1_turn("K3", 1); c.pump(100)
                self.manual_pack(12)
                c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1800)
                self.assertEqual(c.fm1_value("songs_test_guide_reported"), 1)
                if changed:
                    samples[99][-1] ^= 1   # same name/length, valid new PCM CRC
                before = len(c.card.reads)
                wire = len(c.hub_log)
                c.fm1_tap("SEL"); c.pump(3500)
                self.assertEqual(c.card.reads[before:], [(3,12,1),(5,12,7),(5,12,99)])
                self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
                self.assertEqual(c.fm1_value("songs_test_scan_ok"), 1 if changed else 2)
                self.assertEqual(c.fm1_value("songs_test_scan_done"), 2)
                self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
                self.assertFalse(c.card.writes)
                self.assertFalse(any(m and m[0] in (0xcf,0xfa,0xfb,0xfc) for m in self.requests(wire)))
                c.fm1_tap("SEQ"); c.pump(200)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
                self.assertEqual(c.fm1_value("songs_test_scan_total"), -1)
                self.assertFalse(c.card.session)

    def test_guide_rechecks_relevant_directory_before_pcm(self):
        for change in ("rename", "parts", "knobs", "unrelated"):
            with self.subTest(change=change):
                if change != "rename":
                    self.c.close()
                    self.setUp()
                c = self.c
                self.guide_pcm_fixture()
                c.fm1_turn("K3", 1); c.pump(100)
                self.manual_pack(12)
                c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1800)
                entries = c.card.entries
                new = [(7, "Kit renamed.wav" if change=="rename" else "Kit.wav"), (99,"Flip.wav")]
                if change=="parts":
                    new.insert(1,(10,"10_CB Parts 02-0002.wav"))
                if change=="knobs":
                    new.insert(1,(11,"CB Knobs 02-0001.wav"))
                if change=="unrelated":
                    new.insert(1,(11,"11_CB Parts 03-0001.wav"))
                c.card.entries=lambda kind,pack,new=new,entries=entries:new if (kind,pack)==(5,12) else entries(kind,pack)
                before=len(c.card.reads)
                c.fm1_tap("SEL"); c.pump(4200)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"),5 if change=="unrelated" else 9)
                self.assertEqual(c.card.reads[before:],[(3,12,1),(5,12,7),(5,12,99)] if change=="unrelated" else [(3,12,1)])
                self.assertFalse(c.card.writes)
                self.assertFalse(c.card.session)

    def test_guide_directory_cancel_does_not_accept_late_names(self):
        c=self.c
        self.guide_pcm_fixture()
        c.fm1_turn("K3",1); c.pump(100)
        self.manual_pack(12)
        c.rhythm.apply_project(1); c._hub_in([0xcf,1]); c.pump(1800)
        held=[];answer=c.card.answer
        def delay(msg):
            replies=answer(msg)
            if msg==FILES+[11,5,12,2,247]:
                held[:]=replies[-1:]
                return replies[:-1]
            return replies
        c.card.answer=delay
        before=len(c.card.reads)
        c.fm1_tap("SEL"); c.pump(2200)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),8)
        self.assertEqual(c.card.reads[before:],[(3,12,1)])
        c.fm1_turn("K3",-1);c.pump(100)
        c._hub_in(held[0]);c.pump(500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),0)
        self.assertEqual(c.fm1_value("songs_test_scan_total"),-1)
        self.assertEqual(c.card.reads[before:],[(3,12,1)])
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_guide_pcm_recheck_cancel_discards_partial_results(self):
        c = self.c
        self.guide_pcm_fixture()
        c.fm1_turn("K3", 1); c.pump(100)
        self.manual_pack(12)
        c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1800)
        held = []
        answer = c.card.answer
        def delay(msg):
            replies = answer(msg)
            if msg[:8]==FILES+[1] and msg[16:19]==[5,12,99]:
                held[:] = [replies[-1]]
                return replies[:-1]
            return replies
        c.card.answer = delay
        c.fm1_tap("SEL"); c.pump(2200)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 7)
        self.assertEqual(c.fm1_value("songs_test_scan_done"), 1)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), -1)
        c.fm1_turn("K3", -1); c.pump(100)
        c._hub_in(held[0]); c.pump(200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        self.assertEqual(c.fm1_value("songs_test_scan_total"), -1)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_guide_pcm_recheck_skips_if_native_changed_or_precheck_incomplete(self):
        for incomplete in (False, True):
            with self.subTest(incomplete=incomplete):
                if incomplete:
                    self.c.close()
                    self.setUp()
                    self.batch_fixture()
                    self.c.fm1_turn("K2", 1); self.c.pump(100)
                    self.c.fm1_tap("SEL"); self.c.pump(2500)
                    self.assertGreater(self.c.fm1_value("songs_test_scan_skips"),0)
                    native = None
                else:
                    native, _ = self.guide_pcm_fixture()
                c = self.c
                c.fm1_turn("K3", 1); c.pump(100)
                self.manual_pack(12)
                c.rhythm.apply_project(1); c._hub_in([0xcf, 1]); c.pump(1800)
                if native is not None:
                    native[20] ^= 1
                before = len(c.card.reads)
                c.fm1_tap("SEL"); c.pump(2500)
                self.assertEqual(c.card.reads[before:], [(3,12,1)])
                self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5 if incomplete else 6)
                self.assertEqual(c.fm1_value("songs_test_scan_total"), -1)
                self.assertFalse(c.card.writes)

    def manual_pack(self,pack):
        c=self.c
        c.rhythm.pack=c.card.pack=pack
        c.fm1_tap("SEL")
        c.pump(1200)

    def guide_locator(self, expected):
        path=Path(self.folder.name)/"guide-locator.png"
        self.c.fm1_cmd(f"shot {path}",lambda t:t.startswith("ok"))
        with Image.open(path) as picture:
            pads=[picture.getpixel((12+12*(i%8)+5,136+11*(i//8)+6)) for i in range(32)]
        other=[value for i,value in enumerate(pads) if i!=expected]
        self.assertEqual(len(set(other)),1)
        self.assertNotEqual(pads[expected],other[0],"target must be the unique highlighted pad")

    def save_guide_fixture(self, full=False, arm_only=False, old_mask=0):
        c=self.c
        c.rhythm.pack=c.card.pack=7
        c.rhythm.apply_project(5);c._hub_in([0xcf,5]);c.pump(1200)
        image=bytearray(project("Source",[0]*8))
        image[8:12]=(1).to_bytes(4,"little")
        image[pattern_offset(0,0)+3*8+2]=old_mask
        files={5:image}
        rows={i:f"Project {i+1}" for i in range(64)} if full else {0:"Other",5:"Source"}
        entries=c.card.entries
        original=c.card.file
        c.card.entries=lambda kind,pack: sorted(rows.items()) if (kind,pack)==(3,7) else entries(kind,pack)
        c.card.file=lambda kind,pack,slot: bytes(files[slot]) if (kind,pack)==(3,7) and slot in files else original(kind,pack,slot)
        self.open_songs()
        c.fm1_turn("SELECT",5 if full else 1);c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"),5)
        c.fm1_tap("SEL");c.fm1_tap("EDIT");c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"),1)
        c.fm1_turn("K4",1);c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),10)
        if not arm_only:
            c.fm1_tap("SEL");c.pump(3500)
            self.assertEqual(c.fm1_value("songs_test_guide_stage"),20 if full else 14)
        return rows,files

    def title_fixture(self, draft=False, saved_title=None):
        c = self.c
        c.card.accept_writes = True
        c.rhythm.apply_project(5); c._hub_in([0xcf, 5]); c.pump(1200)
        if draft:
            c.fm1_buttons("HOME"); c.pump(40)
            c.fm1_buttons("HOME", "SAVE"); c.pump(40)
            c.fm1_buttons(); c.pump(140)
            c.rhythm_press(14); c.rhythm_tap(25); c.rhythm_press(14, False); c.pump(140)
            self.assertEqual(c.fm1_value("song_grid"), 1)
            c.rhythm_pad(12); c.pump(40); c.rhythm_pad(12, 0); c.pump(40)
            c.rhythm_tap(25); c.pump(140)
            c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(140)
            self.assertEqual(c.fm1_value("song_draft_hash"), title_hash("GA"))
        native = bytearray(project("Native", [3]+[0]*7))
        native[8:12] = (1).to_bytes(4, "little")
        c.card.projects = {5: ("Native", bytes(native))}
        if saved_title:
            c.card.samples[110] = ("110_CB Title 06-0001.wav", self.title_wave(7, 5, saved_title, native))
        entries = c.card.entries
        c.card.entries = lambda kind, pack: [(5, "Native")] if (kind, pack) == (3, 7) else entries(kind, pack)
        self.open_songs()
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(3000 if saved_title else 1800)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        return bytes(native)

    def test_saved_title_list_search_and_exact_binding(self):
        c = self.c
        def native(name):
            result = bytearray(project(name, [0]*8))
            result[8:12] = (1).to_bytes(4, "little")
            return bytes(result)

        marker = self.title_wave
        projects = {(7, i): native(f"Native {i}") for i in range(6)}
        projects[12, 1] = native("Other native")
        samples = {
            (7, 0): ("CB Title 01-0001.wav", marker(7, 0, "Same saved", projects[7, 0])),
            (7, 1): ("CB Title 02-0001.wav", marker(7, 1, "Stale", projects[7, 0])),
            (7, 2): ("CB Title 03-0001.wav", marker(7, 2, "Duplicate marker", projects[7, 2])),
            (7, 3): ("CB Title 03-0001.wav", marker(7, 2, "Duplicate marker", projects[7, 2])),
            (7, 4): ("CB Title 04-0001.wav", marker(7, 3, "Corrupt", projects[7, 3])[:-1]+b"x"),
            (7, 5): ("CB Title 07-0001.wav", marker(7, 6, "Unlisted", projects[7, 0])),
            (7, 6): ("CB Title 05-0001.wav", marker(7, 4, "X"*49+"Second saved", projects[7, 4])),
            (12, 0): ("CB Title 02-0001.wav", marker(12, 1, "Same saved", projects[12, 1])),
        }

        def entries(kind, pack):
            if kind == 2: return sorted(c.card.packs.items())
            if kind == 3: return [(slot, f"Native {slot}") for p, slot in sorted(projects) if p == pack]
            if kind == 5: return [(slot, val[0]) for (p, slot), val in sorted(samples.items()) if p == pack]
            return []

        def file(kind, pack, slot):
            if kind == 3: return projects.get((pack, slot))
            if kind == 5: return samples.get((pack, slot), (None, None))[1]
            return None

        c.card.entries, c.card.file = entries, file
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_total"), 6)
        before = len(c.card.reads)
        c.fm1_turn("K2", 1); c.pump(9000)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 2, "only exact, unique saved titles")
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Same saved"))
        self.assertEqual(c.fm1_value("songs_project"), 0)
        self.assertEqual([x for x in c.card.reads[before:] if x[0] == 3], [(3,7,0), (3,7,1), (3,7,4)])
        c.fm1_turn("SELECT", 1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("X"*48))
        self.assertEqual(c.fm1_value("songs_project"), 4)
        self.search_all(query_s=True, settle=12000)
        self.assertEqual(c.fm1_value("songs_total"), 3)
        c.fm1_turn("SELECT", 2); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_row_pack"), 12)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("Same saved"))
        # A fresh inspection of a previously selected title must not
        # silently accept a different title with the same native bytes.
        samples[12, 0] = ("CB Title 02-0001.wav", marker(12, 1, "Replacement", projects[12, 1]))
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(5000)
        self.assertEqual(c.fm1_value("songs_test_title_state"), 3)
        self.assertEqual(c.fm1_value("songs_test_detail_title_hash"), title_hash("Title needs recheck"))
        c.fm1_turn("K3", 1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 0)
        c.fm1_tap("SEQ"); c.pump(10000)
        self.assertEqual(c.fm1_value("songs_total"), 2)
        c.fm1_turn("K2", -1); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_total"), 0, "native name search remains independent")
        self.assertFalse(c.card.writes)

        # Directory membership must not silently shift during the scan.
        c.fm1_tap("HOME"); c.pump(100)
        self.open_songs()
        answer = c.card.answer
        lists = []
        def changed_listing(msg):
            if msg == FILES + [11, 5, 7, 2, 247]:
                lists.append(True)
                if len(lists) == 2:
                    samples[7, 7] = ("CB Title 01-0001.wav", samples[7, 0][1])
            return answer(msg)
        c.card.answer = changed_listing
        c.fm1_turn("K2", 1); c.pump(9000)
        self.assertEqual(len(lists), 2)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def title_pack_neighbor(self, *, base=4, flip=5):
        c = self.c
        native = self.title_fixture()
        neighbor = bytearray(project("Neighbor", [base]+[0]*7))
        neighbor[8:12] = (1).to_bytes(4, "little")
        cell = pattern_offset(7, 7)+31*8
        neighbor[cell+2] = 1
        neighbor[cell+5] = flip
        c.card.projects[63] = ("Neighbor", bytes(neighbor))
        entries = c.card.entries
        c.card.entries = lambda kind,pack: sorted((i,v[0]) for i,v in c.card.projects.items()) if (kind,pack)==(3,7) else entries(kind,pack)
        return native, bytes(neighbor)

    def test_title_save_preserves_missing_neighbor_base_and_flip(self):
        c = self.c
        native, neighbor = self.title_pack_neighbor()
        original = dict(c.card.samples)
        before = len(c.card.reads)
        c.fm1_turn("K4", -1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 1)
        c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(9000)
        titles = [slot for slot,v in c.card.samples.items() if "CB Title 06-0001.wav" in v[0]]
        self.assertEqual(titles, [6], "exclude missing references in every saved native project")
        self.assertEqual(c.card.projects[5][1], native)
        self.assertEqual(c.card.projects[63][1], neighbor)
        self.assertTrue(all(c.card.samples[k] == v for k,v in original.items()))
        self.assertIn((3,7,63), c.card.reads[before:])
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
        self.assertFalse(c.card.session)

    def test_title_pack_guard_refuses_unusable_or_changed_evidence(self):
        for fault in ("no-safe-slot", "unknown-base", "unknown-flip", "missing", "bad-crc", "directory", "source"):
            with self.subTest(fault=fault):
                self.c.close(); self.setUp()
                c = self.c
                native, neighbor = self.title_pack_neighbor(base=128 if fault=="unknown-base" else 4,
                                                             flip=128 if fault=="unknown-flip" else 5)
                if fault == "no-safe-slot":
                    for slot in range(6,128):
                        c.card.samples[slot] = (f"{slot:03}_Occupied.wav", b"retain")
                if fault == "missing":
                    original_file = c.card.file
                    c.card.file = lambda kind,pack,slot,original_file=original_file: None if (kind,pack,slot)==(3,7,63) else original_file(kind,pack,slot)
                if fault == "bad-crc":
                    c.card.bad_crc.add((3,7,63))
                initial = dict(c.card.samples)
                initial_pages = c.fm1_value("track_pages_used")
                answer = c.card.answer
                dirs = []
                def change(msg, fault=fault, answer=answer, dirs=dirs, c=c, neighbor=neighbor, native=native):
                    if msg == FILES+[11,3,7,2,247]:
                        dirs.append(True)
                        if fault=="directory" and len(dirs)==2:
                            c.card.projects[63] = ("Renamed neighbor", neighbor)
                    replies = answer(msg)
                    if fault=="source" and msg[:8]==FILES+[1] and msg[16:20]==[3,7,63,2]:
                        changed = bytearray(native)
                        changed[pattern_offset(0,0)+3*8+2] ^= 1
                        c.card.projects[5] = ("Native", bytes(changed))
                    return replies
                c.card.answer = change
                c.fm1_turn("K4", -1); c.pump(100)
                c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(9500)
                self.assertFalse(c.card.writes, fault)
                self.assertEqual(c.card.samples, initial)
                self.assertEqual(c.card.projects[63][1], neighbor)
                if fault!="source":
                    self.assertEqual(c.card.projects[5][1], native)
                self.assertFalse(c.card.session)
                if fault=="no-safe-slot":
                    self.assertEqual(c.fm1_value("songs_test_copy_result"), 3)
                else:
                    self.assertEqual(c.fm1_value("songs_test_title_state"), 3)
                # The pack parser lease is gone; the editor/result may
                # retain its one title page until the owner leaves Songs.
                self.assertLessEqual(c.fm1_value("track_pages_used"), initial_pages+1)

    def test_title_pack_guard_cancel_and_remote_save_while_reading(self):
        c = self.c
        self.title_pack_neighbor()
        initial = dict(c.card.samples)
        answer = c.card.answer
        held = []
        def hold_neighbor(msg):
            replies = answer(msg)
            if msg[:8]==FILES+[1] and msg[16:20]==[3,7,63,2] and not held:
                held.extend(replies)
                return []
            return replies
        c.card.answer = hold_neighbor
        c.fm1_turn("K4", -1); c.pump(100); c.fm1_tap("SEL"); c.fm1_tap("SAVE")
        c.pump(2200)
        self.assertTrue(held, "pack guard must read neighbor before writing")
        c._hub_in([0xaf,75,1]); c.pump(100)
        self.assertFalse(c.card.writes, "remote Buddy SAVE cannot bypass the pack guard")
        c.fm1_tap("HOME"); c.pump(300)
        c.card.answer = answer
        for reply in held: c._hub_in(reply)
        c.pump(500)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, initial)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("songs_state"), 0)

    def test_title_import_is_explicit_editable_and_cancel_safe(self):
        c = self.c
        native = self.title_fixture(draft=True)
        c.fm1_turn("K4", -1); c.pump(100)
        c.fm1_tap("SAVE")  # empty editor cannot implicitly save the draft
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 1)
        c.fm1_tap("EDIT"); c.fm1_tap("SEQ"); c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("song_draft_hash"), title_hash("GA"))
        c.fm1_turn("K4", -1); c.pump(100)
        c.fm1_tap("EDIT"); c.fm1_tap("SEL"); c.fm1_tap("EDIT")
        self.assertFalse(c.card.writes)
        c.fm1_tap("SAVE"); c.pump(4000)
        titles = [data for name, data in c.card.samples.values() if "CB Title 06-0001.wav" in name]
        self.assertEqual(len(titles), 1)
        self.assertEqual(titles[0][51:52], bytes([3]))
        self.assertEqual(titles[0][56:59], b"GAA")
        self.assertEqual(c.card.projects[5][1], native)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)

    def test_title_rename_preserves_project_and_cold_search(self):
        c = self.c
        native = self.title_fixture(draft=True, saved_title="Old")
        before = dict(c.card.samples)
        self.assertEqual(c.fm1_value("songs_test_title_state"), 2)
        c.fm1_turn("K4", -1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 1)
        c.fm1_tap("EDIT")  # replace the untouched name with the confirmed GA draft
        c.fm1_tap("SEL"); c.fm1_tap("EDIT")  # protect edits from a second import
        self.assertFalse(c.card.writes)
        c.fm1_tap("SAVE"); c.pump(5500)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
        self.assertEqual(c.card.projects, {5: ("Native", native)})
        self.assertTrue(all(c.card.samples[k] == v for k,v in before.items()))
        [(name, raw)] = [v for k,v in c.card.samples.items() if k not in before]
        self.assertIn("CB Title 06-0002.wav", name)
        self.assertEqual(raw[52:56], crc32(native).to_bytes(4,"little"))
        self.assertEqual(raw[56:59], b"GAA")

        fresh = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(fresh.close)
        fresh.card.samples = dict(c.card.samples)
        fresh.card.projects = dict(c.card.projects)
        fresh.pump(1500); fresh.rhythm.apply_project(5); fresh._hub_in([0xcf,5]); fresh.pump(1200)
        fresh._hub_in([0xfc]); fresh.pump(100)
        self.c = fresh
        self.open_songs()
        fresh.fm1_turn("K2", 1); fresh.pump(4000)
        self.assertEqual(fresh.fm1_value("songs_total"), 1)
        self.assertEqual(fresh.fm1_value("songs_project"), 5)
        self.assertEqual(fresh.fm1_value("songs_name_hash"), title_hash("GAA"))
        self.assertFalse(fresh.card.writes)

    def stale_title_fixture(self):
        c = self.c
        native = self.title_fixture()
        c.fm1_turn("K4", -1); c.pump(100)
        c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(4500)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
        original = dict(c.card.samples)
        c.fm1_tap("HOME"); c.pump(100)
        changed = bytearray(native)
        changed[pattern_offset(0,0)+3*8+2] ^= 1
        c.card.projects[5] = ("Native", bytes(changed))
        c.rhythm.apply_project(5); c._hub_in([0xcf, 5]); c.pump(1200)
        c._hub_in([0xfc]); c.pump(100)
        self.open_songs()
        c.fm1_turn("K2", 1); c.pump(4000)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        c.fm1_turn("K2", -1); c.pump(1500)
        c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(3000)
        self.assertEqual(c.fm1_value("songs_test_detail_title_hash"), title_hash("Native"))
        c.fm1_turn("K4", -1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 1)
        return original, changed

    def test_title_rebind_refuses_changed_previous_record(self):
        c = self.c
        original, _ = self.stale_title_fixture()
        slot = next(k for k,v in original.items() if "CB Title 06-0001.wav" in v[0])
        name, raw = original[slot]
        changed = bytearray(raw)
        changed[56] ^= 1
        c.card.samples[slot] = (name, bytes(changed))
        before = list(c.card.writes)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 3)
        self.assertEqual(list(c.card.writes), before)
        self.assertEqual(set(c.card.samples), set(original))

    def test_title_rebind_after_pattern_save_requires_confirmation(self):
        c = self.c
        original, changed = self.stale_title_fixture()
        c.fm1_tap("HOME"); c.pump(100)
        self.assertEqual(c.card.samples, original)
        c.fm1_turn("K4", -1); c.pump(100)
        c.fm1_tap("SAVE"); c.pump(5000)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
        self.assertTrue(all(c.card.samples[k]==v for k,v in original.items()))
        [(name, raw)] = [v for k,v in c.card.samples.items() if k not in original]
        self.assertIn("CB Title 06-0002.wav", name)
        self.assertEqual(raw[52:56], crc32(changed).to_bytes(4,"little"))
        self.assertEqual(raw[56:57], b"A")
        fresh = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(fresh.close)
        fresh.card.samples = dict(c.card.samples)
        fresh.card.projects = dict(c.card.projects)
        fresh.pump(1500); fresh.rhythm.apply_project(5); fresh._hub_in([0xcf,5]); fresh.pump(1200)
        fresh._hub_in([0xfc]); fresh.pump(100)
        self.c = fresh
        self.open_songs()
        fresh.fm1_turn("K2", 1); fresh.pump(4000)
        self.assertEqual(fresh.fm1_value("songs_total"), 1)
        self.assertEqual(fresh.fm1_value("songs_name_hash"), title_hash("A"))
        fresh.fm1_tap("SEL"); fresh.fm1_tap("EDIT"); fresh.pump(3000)
        self.assertEqual(fresh.fm1_value("songs_test_title_state"), 2)
        self.assertFalse(fresh.card.writes)

    def test_native_title_saved_explicitly_and_cold_read(self):
        c = self.c
        native = self.title_fixture()
        original = dict(c.card.samples)
        c.fm1_turn("K4", -1); c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_title_edit"), 1)
        c._hub_in([0xaf,75,1]);c.pump(200)
        self.assertFalse(c.card.writes, "remote Buddy SAVE cannot bypass title editor")
        c.fm1_tap("SEL"); c.fm1_tap("SEL")
        self.assertFalse(c.card.writes)
        c.fm1_tap("SAVE"); c.pump(4000)
        titles = [v for v in c.card.samples.values() if "CB Title 06-0001.wav" in v[0]]
        self.assertEqual(len(titles), 1, "explicit title saved in free PCM slot")
        self.assertTrue(all(c.card.samples[k] == v for k,v in original.items()))
        self.assertEqual(c.card.projects[5][1], native)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
        slot = next(k for k,v in c.card.samples.items() if v == titles[0])
        self.assertNotEqual(slot, 3, "never fill a missing native sample reference")
        raw = titles[0][1]
        self.assertEqual(raw[36:44], b"cbnm" + (80).to_bytes(4, "little"))
        self.assertEqual(raw[44:52], b"CBN1" + bytes((1, 7, 5, 2)))
        self.assertEqual(raw[52:56], crc32(native).to_bytes(4, "little"))
        self.assertEqual(raw[56:58], b"AA")
        self.assertFalse(any(raw[58:120]))
        self.assertEqual(raw[120:124], crc32(raw[44:120]).to_bytes(4, "little"))
        self.assertEqual(raw[124:132], b"data" + (4800).to_bytes(4, "little"))
        self.assertFalse(any(raw[132:]))
        self.assertIn((5, 7, slot), c.card.reads)
        self.assertFalse(c.card.session)

        # Real cold host, not an in-RAM draft. The LCD detail row uses the
        # title only when the complete marker and native CRC verify.
        fresh = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(fresh.close)
        fresh.card.samples = dict(c.card.samples)
        fresh.card.projects = dict(c.card.projects)
        fresh.pump(1500); fresh.rhythm.apply_project(5); fresh._hub_in([0xcf, 5]); fresh.pump(1200)
        fresh._hub_in([0xfc]);fresh.pump(100)
        self.c = fresh
        self.open_songs()
        fresh.fm1_turn("K2", 1); fresh.pump(4000)
        self.assertEqual(fresh.fm1_value("songs_total"), 1)
        self.assertEqual(fresh.fm1_value("songs_name_hash"), title_hash("AA"))
        self.assertEqual(fresh.fm1_value("songs_project"), 5)
        fresh.fm1_tap("SEL"); fresh.fm1_tap("EDIT"); fresh.pump(2500)
        self.assertEqual(fresh.fm1_value("songs_test_title_state"), 2,
                         f"state={fresh.fm1_value('songs_state')} error={fresh.fm1_value('songs_error')} pack={fresh.fm1_value('songs_pack')} slot={fresh.fm1_value('songs_project')} reads={fresh.card.reads}")
        self.assertEqual(fresh.fm1_value("songs_test_detail_title_hash"), title_hash("AA"))
        self.assertFalse(fresh.card.writes)
        self.assertIn((5, 7, slot), fresh.card.reads)
        # Unchanged SAVE and cancelling an edit must not allocate another title.
        fresh.fm1_turn("K4", -1); fresh.pump(100)
        self.assertEqual(fresh.fm1_value("songs_test_title_edit"), 1)
        fresh.fm1_tap("SAVE"); fresh.pump(100)
        self.assertEqual(fresh.fm1_value("songs_test_title_edit"), 1)
        fresh.fm1_tap("SEL"); fresh.fm1_tap("HOME"); fresh.pump(100)
        self.assertEqual(fresh.fm1_value("songs_test_detail_title_hash"), title_hash("AA"))
        fresh.fm1_tap("HOME"); fresh.pump(100)
        self.assertFalse(fresh.card.writes)
        # Corrupt the title itself while the file service returns a correct
        # transport CRC. Embedded record CRC must refuse the altered title.
        corrupted = bytearray(raw); corrupted[56] = ord("B")
        fresh.card.samples[slot] = (titles[0][0], bytes(corrupted))
        self.open_songs()
        fresh.fm1_tap("SEL"); fresh.fm1_tap("EDIT"); fresh.pump(2500)
        self.assertEqual(fresh.fm1_value("songs_test_title_state"), 3)
        self.assertEqual(fresh.fm1_value("songs_test_detail_title_hash"), title_hash("Native"))
        fresh.fm1_tap("HOME");fresh.pump(100)
        fresh.card.samples[slot] = titles[0]
        fresh.card.samples[127] = ("127_CB Title 06-0001.wav", raw)
        self.open_songs()
        fresh.fm1_tap("SEL"); fresh.fm1_tap("EDIT"); fresh.pump(2800)
        self.assertEqual(fresh.fm1_value("songs_test_title_state"), 3)
        self.assertEqual(fresh.fm1_value("songs_test_detail_title_hash"), title_hash("Native"))
        fresh.fm1_tap("HOME"); fresh.pump(100)
        del fresh.card.samples[127]
        # Change the project *during* the marker read, after the first
        # native read passed. The second native read must refuse AA.
        changed = bytearray(native); changed[pattern_offset(0,0)+3*8+2] ^= 1
        answer = fresh.card.answer
        switched = []
        def change_during_title(msg):
            replies = answer(msg)
            if msg[:8] == FILES+[1] and msg[16:20] == [5,7,slot,2] and not switched:
                fresh.card.projects[5] = ("Native", bytes(changed))
                switched.append(True)
            return replies
        fresh.card.answer = change_during_title
        self.open_songs()
        fresh.fm1_tap("SEL"); fresh.fm1_tap("EDIT"); fresh.pump(4000)
        self.assertTrue(switched)
        self.assertEqual(fresh.fm1_value("songs_test_title_state"), 3)
        self.assertEqual(fresh.fm1_value("songs_test_detail_title_hash"), title_hash("Native"))
        self.assertFalse(fresh.card.writes)

    def test_native_title_refuses_stale_native_full_card_or_cancel(self):
        c = self.c
        for fault in ("native", "full", "cancel"):
            with self.subTest(fault=fault):
                native = self.title_fixture()
                initial = dict(c.card.samples)
                c.fm1_turn("K4", -1); c.pump(100); self.assertEqual(c.fm1_value("songs_test_title_edit"), 1); c.fm1_tap("SEL")
                if fault == "native":
                    changed = bytearray(native)
                    changed[pattern_offset(0,0)+3*8+2] ^= 1
                    c.card.projects[5] = ("Native", bytes(changed))
                elif fault == "full":
                    for slot in range(128):
                        c.card.samples.setdefault(slot, (f"{slot:02}_Other.wav", b"not overwritten"))
                if fault == "cancel":
                    c.fm1_tap("HOME"); c.pump(100)
                    self.assertFalse(c.card.writes)
                else:
                    c.fm1_tap("SAVE"); c.pump(4000)
                    self.assertFalse(c.card.writes)
                    self.assertEqual(c.fm1_value("songs_test_title_state") if fault=="native" else c.fm1_value("songs_test_copy_result"), 3)
                    self.assertTrue(all(c.card.samples[k] == v for k,v in initial.items()))
                c.fm1_tap("HOME"); c.pump(100)
                c.card.samples = initial

    def test_native_title_prewrite_rechecks_pack_and_free_slot(self):
        for fault in ("pack", "occupied"):
            with self.subTest(fault=fault):
                self.c.close(); self.setUp()
                c = self.c
                self.title_fixture()
                original = dict(c.card.samples)
                answer = c.card.answer
                lists = []
                def intervene(msg, c=c, answer=answer, lists=lists, fault=fault):
                    if msg == FILES + [11,5,7,2,247]:
                        lists.append(True)
                        if len(lists) == 2 and fault == "occupied":
                            c.card.samples[4] = ("04_New.wav", b"preserve")
                        replies = answer(msg)
                        if len(lists) == 2 and fault == "pack":
                            c.rhythm.pack = 12
                        return replies
                    return answer(msg)
                c.card.answer = intervene
                c.fm1_turn("K4", -1); c.pump(100); c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(4000)
                self.assertGreaterEqual(len(lists), 2)
                self.assertFalse(c.card.writes)
                self.assertTrue(all(c.card.samples[k] == v for k,v in original.items()))
                self.assertEqual(c.fm1_value("songs_test_copy_result"), 3)
                if fault == "occupied":
                    self.assertEqual(c.card.samples[4], ("04_New.wav", b"preserve"))
                self.assertFalse(c.card.session)

    def test_native_save_as_guide_skips_orphan_song_state_before_owner_gesture(self):
        c = self.c
        rows, files = self.save_guide_fixture(arm_only=True)
        old = bytearray(files[5]); old[pattern_offset(0,0)+3*8+2] = 1
        c.card.samples.update({
            100: ("100_CB Title 02-0001.wav", self.title_wave(7,1,"Old song",old)),
            101: ("101_CB Parts 03-0001.wav", b"retain"),
            102: ("102_cb knobs 04-malformed.wav", b"retain"),
            103: ("103_JQ5-old.wav", b"retain"),
        })
        before = dict(c.card.samples)
        c.fm1_tap("SEL"); c.pump(4500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),14)
        self.assertEqual(c.fm1_value("songs_test_save_target"),6)
        rows[6]="Saved B"; files[6]=old
        c.rhythm.apply_project(6); c._hub_in([0xcf,6]); c.pump(1200)
        c.fm1_tap("SEL"); c.pump(5000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),19)
        self.assertEqual(c.card.samples,before)
        self.assertFalse(c.card.writes); self.assertFalse(c.card.session)

    def test_native_save_as_guide_refuses_dirty_or_unverified_pcm_directory(self):
        for fault in ("full","duplicate"):
            with self.subTest(fault=fault):
                self.c.close(); self.setUp()
                c = self.c
                self.save_guide_fixture(arm_only=True)
                if fault=="full":
                    for p in range(1,65):
                        c.card.samples[p+32]=(f"{p+32:03}_CB Title {p:02}-0001.wav",b"retain")
                else:
                    entries=c.card.entries
                    c.card.entries=lambda kind,pack,entries=entries: [(2,"02_A.wav"),(2,"02_B.wav")] if (kind,pack)==(5,7) else entries(kind,pack)
                before=dict(c.card.samples)
                c.fm1_tap("SEL");c.pump(5000)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"),20)
                self.assertFalse(c.card.writes)
                self.assertEqual(c.card.samples,before)
                self.assertFalse(c.card.session)

    def test_native_save_as_guide_clock_retires_incomplete_orphan_listing(self):
        c=self.c
        self.save_guide_fixture(arm_only=True)
        held=[];answer=c.card.answer
        def delay(msg):
            replies=answer(msg)
            if msg==FILES+[11,5,7,2,247] and replies:
                held.extend(replies[-1:])
                return replies[:-1]
            return replies
        c.card.answer=delay
        c.fm1_tap("SEL");c.pump(1800)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),23)
        c._hub_in([0xfa]);c._hub_in([0xfc]);c.pump(50)
        for reply in held:c._hub_in(reply)
        c.pump(2000)
        self.assertNotEqual(c.fm1_value("songs_test_guide_stage"),14)
        self.assertFalse(c.card.writes);self.assertFalse(c.card.session)

    def test_native_save_as_guide_rechecks_orphan_after_native_readback(self):
        c = self.c
        rows, files = self.save_guide_fixture()
        old=bytearray(files[5]); old[pattern_offset(0,0)+3*8+2]=1
        rows[1]="Saved B"; files[1]=old
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]); c.pump(1200)
        c.card.samples[100]=("100_CB Title 02-0001.wav",self.title_wave(7,1,"Old song",old))
        before=dict(c.card.samples)
        c.fm1_tap("SEL");c.pump(5000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),20)
        self.assertFalse(c.card.writes);self.assertEqual(c.card.samples,before)
        self.assertFalse(c.card.session)

    def test_native_save_as_copy_refuses_orphan_title_or_bridge_after_guide(self):
        for name in ("100_CB Title 02-0001.wav","100_CB title 02-malformed.wav","100_JQ2-old.wav"):
            with self.subTest(name=name):
                self.c.close(); self.setUp()
                c=self.c
                _, files=self.copy_fixture()
                c.card.samples[100]=(name,self.title_wave(7,1,"Old song",files[1]))
                before=dict(c.card.samples)
                c.fm1_tap("SAVE");c.pump(200);c.fm1_tap("SEL");c.pump(8000)
                self.assertEqual(c.fm1_value("songs_test_copy_result"),3)
                self.assertFalse(c.card.writes);self.assertEqual(c.card.samples,before)
                self.assertFalse(c.card.session)

    def test_native_save_as_copy_refuses_orphan_title_after_first_write(self):
        c=self.c
        _, files=self.copy_fixture()
        marker=("100_CB Title 02-0001.wav",self.title_wave(7,1,"Old song",files[1]))
        before=dict(c.card.samples);answer=c.card.answer;changed=[]
        def insert(msg):
            if c.card.written and msg[:8]==FILES+[11] and not changed:
                c.card.samples[100]=marker;changed.append(True)
            return answer(msg)
        c.card.answer=insert
        c.fm1_tap("SAVE");c.pump(200);c.fm1_tap("SEL");c.pump(10000)
        self.assertTrue(changed)
        self.assertEqual(len(c.card.written),1)
        self.assertEqual(c.fm1_value("songs_test_copy_result"),2)
        self.assertEqual(c.card.samples[100],marker)
        self.assertTrue(all(c.card.samples[k]==v for k,v in before.items()))
        self.assertFalse(c.card.session)

    def test_native_save_as_guide_checks_actual_destination_bytes_without_writing(self):
        c=self.c
        start=len(c.hub_log)
        rows,files=self.save_guide_fixture()
        # A separate owner gesture saves into the discovered first free slot.
        # The harness represents its independent file service output, not proof
        # that a physical native SAVE command was issued.
        new=bytearray(files[5])
        new[pattern_offset(0,0)+3*8+2]=1
        rows[1]="Saved B";files[1]=new
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1200)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),1)
        c.fm1_tap("SEL");c.pump(4500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),19)
        self.assertIn((3,7,1),c.card.reads)
        self.assertFalse(c.card.writes)
        self.assertFalse(any(m and m[0] in (0xcf,0xfa,0xfb,0xfc) for m in self.requests(start)))
        self.assertFalse(c.card.session)

    def copy_fixture(self):
        from hub_walkthrough import BP_CARD
        from rhythm_card import wav
        from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row
        c = self.c
        c.card.accept_writes = True
        c.card.samples.update(test_hub_rack_save.HubRackSave.pack_files(7))
        knobs = DEFAULTS.copy(); knobs[0] = 55
        c.card.samples[4] = ("04_CB Knobs 06-0001.wav", knob_file([("Blunt", session_row(knobs))]))
        sample = next(s for s in BP_CARD["samples"] if s["id"] == 80)
        c.card.samples[80] = (sample["name"], wav(sample["pcm"], sample["rate"]))
        rows, files = self.save_guide_fixture()
        # Every listed project needs a complete v1 native file for allocation.
        other = bytearray(project("Other", [0]*8))
        other[8:12] = (1).to_bytes(4, "little")
        files[0] = other
        new = bytearray(files[5])
        new[pattern_offset(0, 0)+3*8+2] = 1
        rows[1] = "Saved B"; files[1] = new
        c.rhythm.apply_project(1); c._hub_in([0xcf,1]); c.pump(1200)
        c.fm1_tap("SEL"); c.pump(4500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"), 19)
        self.assertFalse(c.card.writes)
        return rows, files

    def test_native_save_as_copy_preserves_neighbor_missing_samples(self):
        c = self.c
        _, files = self.copy_fixture()
        neighbor = bytearray(project("Other", [5]+[0]*7))
        neighbor[8:12] = (1).to_bytes(4, "little")
        cell = pattern_offset(7, 7)+31*8
        neighbor[cell+2] = 1
        neighbor[cell+5] = 6
        files[0] = neighbor
        original = dict(c.card.samples)
        native = {k:bytes(v) for k,v in files.items()}
        c.fm1_tap("SAVE"); c.pump(200); c.fm1_tap("SEL"); c.pump(15000)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
        self.assertEqual([slot for slot,_,_ in c.card.written], [7,8])
        self.assertEqual({k:bytes(v) for k,v in files.items()}, native)
        self.assertTrue(all(c.card.samples[k] == v for k,v in original.items()))
        self.assertFalse(c.card.session)

    def test_native_save_as_copy_refuses_missing_or_changed_pack_evidence(self):
        for fault in ("missing", "bad-crc", "unknown-flip", "no-safe-pair", "source", "destination", "directory"):
            with self.subTest(fault=fault):
                self.c.close(); self.setUp()
                c = self.c
                rows, files = self.copy_fixture()
                neighbor = bytearray(project("Other", [5]+[0]*7))
                neighbor[8:12] = (1).to_bytes(4, "little")
                cell = pattern_offset(7,7)+31*8
                neighbor[cell+2] = 1
                neighbor[cell+5] = 128 if fault=="unknown-flip" else 6
                files[0] = neighbor
                if fault=="missing":
                    original_file = c.card.file
                    c.card.file = lambda kind,pack,slot,original_file=original_file: None if (kind,pack,slot)==(3,7,0) else original_file(kind,pack,slot)
                elif fault=="bad-crc":
                    c.card.bad_crc.add((3,7,0))
                elif fault=="no-safe-pair":
                    for slot in range(8,128):
                        c.card.samples[slot] = (f"{slot:03}_Occupied.wav", b"retain")
                elif fault in ("source","destination"):
                    slot = 5 if fault=="source" else 1
                    files[slot][pattern_offset(0,0)+7*8+2] ^= 1
                answer = c.card.answer
                dirs = []
                def changed(msg, fault=fault, dirs=dirs, rows=rows, answer=answer):
                    if msg == FILES+[11,3,7,2,247]:
                        dirs.append(True)
                        if fault=="directory" and len(dirs)==2:
                            rows[0] = "Changed other"
                    return answer(msg)
                c.card.answer = changed
                before = dict(c.card.samples)
                native = {k:bytes(v) for k,v in files.items()}
                c.fm1_tap("SAVE"); c.pump(100); c.fm1_tap("SEL"); c.pump(12000)
                self.assertEqual(c.fm1_value("songs_test_copy_result"), 3, fault)
                self.assertFalse(c.card.writes, fault)
                self.assertEqual(c.card.samples, before)
                self.assertEqual({k:bytes(v) for k,v in files.items()}, native)
                self.assertFalse(c.card.session)

    def test_native_save_as_copy_guard_remote_save_cancel(self):
        c = self.c
        self.copy_fixture()
        before = dict(c.card.samples)
        answer = c.card.answer
        held = []
        def hold_neighbor(msg):
            replies = answer(msg)
            if msg[:8]==FILES+[1] and msg[16:20]==[3,7,0,2] and not held:
                held.extend(replies)
                return []
            return replies
        c.card.answer = hold_neighbor
        c.fm1_tap("SAVE"); c.pump(100); c.fm1_tap("SEL"); c.pump(1500)
        self.assertTrue(held)
        c._hub_in([0xaf,75,1]); c.fm1_tap("SEL"); c.pump(100)
        self.assertFalse(c.card.writes)
        c.fm1_tap("HOME"); c.pump(300)
        c.card.answer = answer
        for reply in held: c._hub_in(reply)
        c.pump(500)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples, before)
        self.assertFalse(c.card.session)

    def test_native_save_as_sidecars_copy_explicitly_and_verify(self):
        c = self.c
        _, files = self.copy_fixture()
        original = dict(c.card.samples)
        native = {k: bytes(v) for k,v in files.items()}
        c.fm1_tap("SAVE"); c.pump(200)
        self.assertFalse(c.card.writes, "separate confirmation before copying")
        c._hub_in([0xaf,75,1]);c.pump(100)  # ordinary Grid SAVE cannot bypass confirmation
        self.assertFalse(c.card.writes)
        c.fm1_tap("SEL"); c.pump(8500)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
        self.assertEqual(len(c.card.written), 2, c.hub_log_text(40))
        slots = [slot for slot,name,ok in c.card.written]
        self.assertEqual([name for slot,name,ok in c.card.written],
                         [f"{slots[0]:02}_CB Parts 02-0001.wav", f"{slots[1]:02}_CB Knobs 02-0001.wav"])
        self.assertTrue(all(ok for _,_,ok in c.card.written))
        self.assertEqual(c.card.samples[slots[0]][1], original[2][1])
        self.assertEqual(c.card.samples[slots[1]][1], original[4][1])
        self.assertTrue(all(c.card.samples[k] == v for k,v in original.items()))
        self.assertEqual({k:bytes(v) for k,v in files.items()}, native)
        self.assertTrue(all((5,7,slot) in c.card.reads for slot in slots+[3]))
        self.assertFalse(c.card.session)
        # Actual B recall on a fresh FM-1: not simply a byte comparison.
        from hub_walkthrough import BLUNT
        from rhythm_standin import RhythmStandin
        fresh = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(fresh.close)
        fresh.card.samples = dict(c.card.samples)
        fresh.card.projects = {k: ("Saved B" if k == 1 else "Source",bytes(v)) for k,v in files.items()}
        fresh.pump(1500); fresh.rhythm.apply_project(1); fresh._hub_in([0xcf,1]); fresh.pump(100)
        test_hub_rack_save.HubRackSave.focus_resample(fresh)
        self.assertEqual(fresh.fm1_value("hub_part_notes"), 2)
        self.assertEqual(fresh.fm1_value("take_frames"), 221)
        self.assertIn((5,7,slots[0]),fresh.card.reads)
        self.assertIn((5,7,3),fresh.card.reads)
        fresh.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        for i in (3,4,5):
            fresh.rhythm_tap(i)
        fresh.pump(3000)
        self.assertEqual(fresh.fm1_value("bp_ready"), 2)
        self.assertEqual(fresh.fm1_value("bp_focus_value"), 55)
        self.assertIn((5,7,slots[1]),fresh.card.reads)
        self.assertFalse(fresh.card.writes)

    def test_native_save_as_sidecar_copy_refuses_before_writes(self):
        for fault in ("destination", "bad take", "ambiguous source", "full card", "ram"):
            with self.subTest(fault=fault):
                self.c.close(); self.setUp()
                c = self.c
                self.copy_fixture()
                if fault == "destination":
                    c.card.samples[5] = ("05_CB Parts 02-0001.wav", c.card.samples[2][1])
                elif fault == "bad take":
                    name, raw = c.card.samples[3]
                    c.card.samples[3] = name, raw[:-1] + bytes([raw[-1] ^ 1])
                elif fault == "ambiguous source":
                    c.card.samples[5] = ("05_CB Parts 06-0001.wav", c.card.samples[2][1])
                elif fault == "full card":
                    for slot in range(5,128):
                        c.card.samples[slot] = (f"{slot:02}_User.wav", c.card.samples[0][1])
                elif fault == "ram":
                    c.fm1_value("songs_test_fill_pool")
                before = dict(c.card.samples)
                c.fm1_tap("SAVE"); c.pump(200)
                c.fm1_tap("SEL"); c.pump(5000)
                self.assertEqual(c.card.writes, [], (fault,c.hub_log_text(25)))
                self.assertEqual(c.card.samples, before)
                self.assertFalse(c.card.session)

    def test_native_save_as_copy_rechecks_new_native_reference_before_each_write(self):
        for after_first in (False, True):
            with self.subTest(after_first=after_first):
                self.c.close(); self.setUp()
                c = self.c
                rows, files = self.copy_fixture()
                before = dict(c.card.samples)
                answer = c.card.answer
                changed = []

                def change(msg, changed=changed, after_first=after_first, c=c, rows=rows, files=files, answer=answer):
                    if not changed and ((after_first and c.card.written and msg[:8] == FILES+[11]) or
                                        (not after_first and (5,7,3) in c.card.reads
                                         and not c.card.written)):
                        slot = 6 if after_first else 5
                        native = bytearray(project("New native project", [slot]+[0]*7))
                        native[8:12] = (1).to_bytes(4, "little")
                        rows[10] = "New native project"; files[10] = native
                        changed.append(slot)
                    return answer(msg)

                c.card.answer = change
                c.fm1_tap("SAVE"); c.pump(100); c.fm1_tap("SEL"); c.pump(15000)
                self.assertTrue(changed)
                self.assertEqual(len(c.card.written), int(after_first))
                self.assertFalse(changed[0] in c.card.samples)
                self.assertEqual(c.fm1_value("songs_test_copy_result"), 2 if after_first else 3)
                self.assertTrue(all(c.card.samples[k] == v for k,v in before.items()))
                self.assertFalse(c.card.session)

    def test_native_save_as_copy_relist_refuses_same_count_change_or_clock(self):
        for fault in ("rename", "clock"):
            with self.subTest(fault=fault):
                self.c.close(); self.setUp()
                c = self.c
                rows, _ = self.copy_fixture()
                before = dict(c.card.samples)
                answer = c.card.answer
                dirs, held = [], []

                def intervene(msg, dirs=dirs, fault=fault, rows=rows, held=held, answer=answer):
                    if msg == FILES+[11,3,7,2,247]:
                        dirs.append(True)
                        if len(dirs) == 3:
                            if fault == "rename":
                                rows[0] = "Renamed other"
                            else:
                                held.extend(answer(msg))
                                return []
                    return answer(msg)

                c.card.answer = intervene
                c.fm1_tap("SAVE"); c.pump(100); c.fm1_tap("SEL")
                for _ in range(1000):
                    c.pump(20)
                    if len(dirs) >= 3:
                        break
                self.assertEqual(len(dirs), 3)
                if fault == "clock":
                    self.assertTrue(held)
                    c._hub_in([0xfa]); c._hub_in([0xfc]); c.pump(100)
                    for reply in held:
                        c._hub_in(reply)
                c.pump(1500)
                self.assertEqual(len(c.card.writes), 0)
                self.assertEqual(c.card.samples, before)
                self.assertEqual(c.fm1_value("songs_test_copy_result"), 3)
                self.assertFalse(c.card.session)

    def test_native_title_refuses_new_native_reference_after_initial_scan(self):
        c = self.c
        self.title_pack_neighbor()
        before = dict(c.card.samples)
        answer = c.card.answer
        changed = []

        def change(msg):
            if msg == FILES+[11,5,7,2,247] and not changed:
                native = bytearray(project("New native project", [6]+[0]*7))
                native[8:12] = (1).to_bytes(4, "little")
                c.card.projects[10] = ("New native project", bytes(native))
                changed.append(True)
            return answer(msg)

        c.card.answer = change
        c.fm1_turn("K4", -1); c.pump(100); c.fm1_tap("SEL"); c.fm1_tap("SAVE"); c.pump(10000)
        self.assertTrue(changed)
        self.assertEqual(len(c.card.writes), 0)
        self.assertEqual(c.card.samples, before)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 3)
        self.assertFalse(c.card.session)

    def test_native_save_as_refuses_ambiguous_knob_rows_before_writes(self):
        from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row
        for preset in ("Blunt", "Unknown preset"):
            with self.subTest(preset=preset):
                self.c.close(); self.setUp()
                c = self.c
                self.copy_fixture()
                a, b = DEFAULTS.copy(), DEFAULTS.copy()
                a[0], b[0] = 55, 91
                c.card.samples[4] = ("04_CB Knobs 06-0001.wav",
                                     knob_file([(preset, session_row(a)), (preset, session_row(b))]))
                before = dict(c.card.samples)
                c.fm1_tap("SAVE"); c.pump(100); c.fm1_tap("SEL"); c.pump(8500)
                self.assertEqual(len(c.card.writes), 0)
                self.assertEqual(c.fm1_value("songs_test_copy_result"), 3)
                self.assertEqual(c.card.samples, before)
                self.assertFalse(c.card.session)

    def test_native_save_as_copies_unique_or_empty_knob_rows(self):
        from test_buddy_play_knob_file import DEFAULTS, knob_file, session_row
        for names in ((), ("Blunt", "Unknown preset")):
            with self.subTest(names=names):
                self.c.close(); self.setUp()
                c = self.c
                self.copy_fixture()
                data = knob_file([(preset, session_row(DEFAULTS)) for preset in names])
                c.card.samples[4] = ("04_CB Knobs 06-0001.wav", data)
                before = dict(c.card.samples)
                c.fm1_tap("SAVE"); c.pump(100); c.fm1_tap("SEL"); c.pump(8500)
                self.assertEqual(c.fm1_value("songs_test_copy_result"), 1)
                self.assertEqual(len(c.card.written), 2)
                self.assertEqual(c.card.samples[c.card.written[1][0]][1], data)
                self.assertTrue(all(c.card.samples[k] == value for k,value in before.items()))
                self.assertFalse(c.card.session)

    def test_native_save_as_sidecar_copy_rechecks_first_file_after_second_write(self):
        c = self.c
        self.copy_fixture()
        before = dict(c.card.samples)
        answer = c.card.answer
        changed = []

        def corrupt(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [7] and len(c.card.written) == 2 and not changed:
                slot = c.card.written[0][0]
                name, raw = c.card.samples[slot]
                c.card.samples[slot] = name, raw[:-1] + bytes([raw[-1] ^ 1])
                changed.append(slot)
            return replies

        c.card.answer = corrupt
        c.fm1_tap("SAVE"); c.pump(200); c.fm1_tap("SEL")
        for _ in range(1000):
            c.pump(10)
            if changed and c.fm1_value("direct_job") == 0:
                break
        self.assertTrue(changed)
        self.assertEqual(len(c.card.written), 2)
        self.assertEqual(c.fm1_value("songs_test_copy_result"), 2)
        self.assertTrue(all(c.card.samples[k] == value for k,value in before.items()))
        self.assertFalse(c.card.session)

    def test_native_save_as_sidecar_copy_cancels_on_clock_or_silent_pack_switch(self):
        for fault in ("clock", "pack"):
            with self.subTest(fault=fault):
                self.c.close();self.setUp()
                c=self.c
                self.copy_fixture()
                before=dict(c.card.samples)
                answer=c.card.answer
                intercepted=[]

                def fault_at_read(msg, c=c, answer=answer, intercepted=intercepted, fault=fault):
                    replies=answer(msg)
                    if msg[:8]==FILES+[1] and msg[16:20]==[5,7,2,2] and not intercepted:
                        intercepted.append(True)
                        if fault=="clock":
                            return [[0xfa],[0xfc],*replies]
                        c.rhythm.pack=12
                    return replies

                c.card.answer=fault_at_read
                c.fm1_tap("SAVE");c.pump(100);c.fm1_tap("SEL");c.pump(5000)
                self.assertTrue(intercepted)
                self.assertFalse(c.card.writes)
                self.assertEqual(c.card.samples,before)
                self.assertFalse(c.card.session)

    def test_native_save_as_sidecar_copy_checks_pack_again_after_prewrite_list(self):
        c=self.c
        self.copy_fixture()
        before=dict(c.card.samples)
        answer=c.card.answer
        changed=[]

        def change(msg):
            replies=answer(msg)
            if msg[:8]==FILES+[11] and (5,7,3) in c.card.reads and not changed and not c.card.written:
                changed.append(True)
                c.rhythm.pack=12
            return replies

        c.card.answer=change
        c.fm1_tap("SAVE");c.pump(100);c.fm1_tap("SEL");c.pump(5000)
        self.assertTrue(changed)
        self.assertFalse(c.card.writes)
        self.assertEqual(c.card.samples,before)
        self.assertFalse(c.card.session)

    def test_native_save_as_sidecar_copy_retires_pending_second_after_clock(self):
        c=self.c
        self.copy_fixture()
        before=dict(c.card.samples)
        answer=c.card.answer
        held=[]
        readback=[]

        def defer(msg):
            replies=answer(msg)
            if c.card.written and msg[:8]==FILES+[1] and msg[16:20]==[5,7,c.card.written[0][0],2]:
                readback.append(True)
            if readback and msg==[240,0,32,41,1,99,73,247] and not held:
                held.extend(c.rhythm.receive(msg) if replies is None else replies)
                return []
            return replies

        c.card.answer=defer
        c.fm1_tap("SAVE");c.pump(100);c.fm1_tap("SEL")
        for _ in range(700):
            c.pump(10)
            if held:
                break
        self.assertTrue(held)
        self.assertEqual(len(c.card.written),1)
        c._hub_in([0xfa]);c._hub_in([0xfc]);c.pump(50)
        for reply in held:c._hub_in(reply)
        c.pump(1500)
        self.assertEqual(len(c.card.written),1)
        self.assertNotEqual(c.fm1_value("songs_test_copy_result"),1)
        self.assertTrue(all(c.card.samples[k]==v for k,v in before.items()))
        self.assertFalse(c.card.session)

    def test_native_save_as_guide_refuses_wrong_native_bytes_or_directory(self):
        for damage in ("no toggle","other mask","source","extra slot","missing destination","bad format"):
            with self.subTest(damage=damage):
                self.c.close();self.setUp()
                c=self.c
                rows,files=self.save_guide_fixture()
                new=bytearray(files[5])
                if damage!="no toggle":new[pattern_offset(0,0)+3*8+2]=1
                if damage=="other mask":new[pattern_offset(7,7)+31*8+2]=1
                if damage=="source":files[5][20]^=1
                if damage=="bad format":new[8]=2
                if damage!="missing destination":
                    rows[1]="Saved B";files[1]=new
                if damage=="extra slot":rows[3]="Other new file"
                c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1000)
                c.fm1_tap("SEL");c.pump(4500)
                self.assertNotEqual(c.fm1_value("songs_test_guide_stage"),19)
                self.assertFalse(c.card.writes)
                self.assertFalse(c.card.session)

    def test_native_save_as_guide_refuses_full_project_directory(self):
        self.save_guide_fixture(full=True)
        self.assertFalse(self.c.card.writes)
        self.assertFalse(self.c.card.session)

    def test_native_save_as_guide_waits_for_applied_destination_and_checks_hit_removal(self):
        c=self.c
        rows,files=self.save_guide_fixture(old_mask=4)
        new=bytearray(files[5]);new[pattern_offset(0,0)+3*8+2]=0
        rows[1]="Saved B";files[1]=new
        reads=len(c.card.reads)
        c.fm1_tap("SEL");c.pump(500)
        self.assertEqual(c.card.reads[reads:],[])
        c._hub_in([0xcf,65]);c.pump(100)
        c.fm1_tap("SEL");c.pump(500)
        self.assertEqual(c.fm1_value("songs_test_guide_queued"),1)
        self.assertEqual(c.card.reads[reads:],[])
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1000)
        c.fm1_tap("SEL");c.pump(4500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),19)
        self.assertFalse(c.card.writes)

    def test_native_save_as_guide_rechecks_pack_before_showing_empty_slot(self):
        c=self.c
        self.save_guide_fixture(arm_only=True)
        answer=c.card.answer
        changed=[]
        def switch(msg):
            replies=answer(msg)
            if msg[:8]==FILES+[1] and msg[16:20]==[3,7,5,2] and not changed:
                changed.append(True)
                c.rhythm.pack=12  # the old addressed file is still readable
            return replies
        c.card.answer=switch
        c.fm1_tap("SEL");c.pump(4500)
        self.assertTrue(changed)
        self.assertNotEqual(c.fm1_value("songs_test_guide_stage"),14)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_native_save_as_guide_clock_cancels_late_destination_read(self):
        c=self.c
        rows,files=self.save_guide_fixture()
        new=bytearray(files[5]);new[pattern_offset(0,0)+3*8+2]=1
        rows[1]="Saved B";files[1]=new
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1000)
        held=[]
        answer=c.card.answer
        def delay(msg):
            replies=answer(msg)
            if msg[:8]==FILES+[1] and msg[16:20]==[3,7,1,2] and not held:
                held.extend(r for r in replies or [] if r[:8]==FILES+[3])
                return [r for r in replies or [] if r[:8]!=FILES+[3]]
            return replies
        c.card.answer=delay
        c.fm1_tap("SEL")
        for _ in range(400):
            c.pump(20)
            if held:break
        self.assertTrue(held,c.hub_log_text(20))
        c._hub_in([0xfa]);c._hub_in([0xfc]);c.pump(100)
        c.card.answer=answer
        for packet in held:c._hub_in(packet)
        c.pump(1000)
        self.assertNotEqual(c.fm1_value("songs_test_guide_stage"),19)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_manual_guide_locator_boundaries(self):
        for pack,slot in ((0,31),(1,32),(31,63)):
            with self.subTest(pack=pack,slot=slot):
                if pack:
                    self.c.close()
                    self.setUp()
                c=self.c
                c.card.packs={pack:"Boundary pack"}
                c.rhythm.pack=c.card.pack=pack
                original=c.card.entries
                c.card.entries=lambda kind,p,slot=slot,pack=pack,original=original: [(slot,"Boundary")] if (kind,p)==(3,pack) else original(kind,p)
                native=bytearray(project("Boundary",[0]*8))
                native[8:12]=(1).to_bytes(4,"little")
                source=c.card.file
                c.card.file=lambda kind,p,s,slot=slot,pack=pack,native=native,source=source: bytes(native) if (kind,p,s)==(3,pack,slot) else source(kind,p,s)
                self.open_songs()
                c.fm1_tap("SEL");c.fm1_tap("EDIT");c.pump(1800)
                c.fm1_turn("K3",1);c.pump(100)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"),1)
                self.guide_locator(pack)
                c.fm1_tap("SEL");c.pump(1000)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"),2)
                self.assertEqual(c.fm1_value("songs_test_guide_page"),1+slot//32)
                self.guide_locator(slot%32)
                self.assertFalse(c.card.writes)

    def test_manual_guide_requests_fresh_pack_then_owner_confirmed_native_read(self):
        c=self.c
        self.manual_fixture()
        before=len(c.hub_log)
        pages=c.fm1_value("track_pages_used")
        self.manual_pack(7)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),1)
        self.assertEqual(c.fm1_value("songs_test_guide_pack"),7)
        self.manual_pack(12)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),2)
        self.assertEqual(c.fm1_value("songs_test_guide_pack"),12)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),255)
        # No fresh event: SEL must not issue another query or read.
        prior=len(c.hub_log)
        c.fm1_tap("SEL");c.pump(200)
        self.assertEqual(self.requests(prior),[])
        c._hub_in([0xcf,65]);c.pump(200)
        self.assertEqual(c.fm1_value("songs_test_guide_queued"),1)
        c.fm1_tap("SEL");c.pump(200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),2)
        c._hub_in([0xcf,9]);c.pump(1500)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),9)
        c.fm1_tap("SEL");c.pump(200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),2)
        # Owner switches exact native slot after pack observation. Let its
        # normal project-recall jobs finish; the guide itself sends no PC.
        c.rhythm.apply_project(1)
        c._hub_in([0xcf,1]);c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),1)
        self.assertEqual(c.fm1_value("songs_test_guide_queued"),0)
        reads=len(c.card.reads)
        c.fm1_tap("SEL")
        c.pump(2000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),5)
        self.assertEqual(c.card.reads[reads:],[(3,12,1)])
        self.assertIn([240,0,32,41,1,99,73,247],self.requests(before))
        self.assertEqual(c.fm1_value("direct_project"),2)
        self.assertFalse(any(m and m[0] in (0xcf,0xfa,0xfb,0xfc) for m in self.requests(before)))
        self.assertFalse(c.card.writes)
        c.fm1_tap("SEQ");c.pump(100)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),0)
        self.assertLess(c.fm1_value("track_pages_used"),pages)

    def test_manual_guide_final_pack_check_refuses_silent_switch(self):
        for full in (False, True):
            with self.subTest(full=full):
                if full:
                    self.c.close();self.setUp()
                c=self.c
                if full:
                    files=test_hub_rack_save.HubRackSave.pack_files(7)
                    archives={10:("CB Parts 02-0001.wav",bytearray(files[2][1])),
                              3:("03_CB Take 01.wav",bytearray(files[3][1]))}
                    self.guide_pcm_fixture(archives)
                    c.fm1_turn("K3",1);c.pump(100)
                else:
                    self.manual_fixture()
                self.manual_pack(12)
                c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
                self.assertEqual(c.fm1_value("songs_test_guide_reported"),1)
                changes=[]
                answer=c.card.answer
                def switch(msg, answer=answer, full=full, changes=changes, c=c):
                    replies=answer(msg)
                    last=(msg[:8]==FILES+[1] and msg[16:19]==[5,12,3]) if full else msg==FILES+[11,5,12,2,247]
                    if last and not changes:
                        changes.append(True)
                        c.rhythm.pack=7  # previous pack still readable via addressed file service
                    return replies
                c.card.answer=switch
                start=len(c.hub_log)
                c.fm1_tap("SEL");c.pump(7000)
                self.assertTrue(changes,c.hub_log_text(20))
                self.assertNotEqual(c.fm1_value("songs_test_guide_stage"),5)
                self.assertFalse(c.card.writes)
                self.assertFalse(c.card.session)
                self.assertFalse(any(m and m[0] in (0xcf,0xfa,0xfb,0xfc) for m in self.requests(start)))

    def test_manual_guide_final_settings_must_finish_before_match(self):
        for action in ("accept","clock","queued","timeout"):
            with self.subTest(action=action):
                if action!="accept":
                    self.c.close();self.setUp()
                c=self.c
                self.manual_fixture();self.manual_pack(12)
                c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
                held=[];queries=[]
                answer=c.card.answer
                settings=[240,0,32,41,1,99,73,247]
                def hold(msg, settings=settings, queries=queries, held=held, c=c, answer=answer):
                    if msg==settings:
                        queries.append(1)
                        if len(queries)==2:
                            held.extend(c.rhythm.receive(msg))
                            return []
                    return answer(msg)
                c.card.answer=hold
                c.fm1_tap("SEL");c.pump(2200)
                self.assertTrue(held,c.hub_log_text(20))
                self.assertEqual(len(queries),2)
                self.assertNotEqual(c.fm1_value("songs_test_guide_stage"),5)
                if action=="clock":
                    c._hub_in([0xfa]);c._hub_in([0xfc]);c.pump(100)
                elif action=="queued":
                    c._hub_in([0xcf,65]);c.pump(100)
                elif action=="timeout":
                    c.pump(5000)
                c.card.answer=answer
                for reply in held:c._hub_in(reply)
                c.pump(500)
                self.assertEqual(c.fm1_value("songs_test_guide_stage")==5,action=="accept")
                self.assertFalse(c.card.writes)
                self.assertFalse(c.card.session)

    def test_manual_guide_then_recall_same_named_project_in_other_pack(self):
        c = self.c
        c.card.packs = {7: "Pack A", 8: "Pack B"}
        files = {pack: test_hub_rack_save.HubRackSave.pack_files(pack) for pack in (7, 8)}
        native = bytearray(project("Same title", [0]*8))
        native[8:12] = (1).to_bytes(4, "little")
        projects = {pack: bytes(native) for pack in files}
        # The native bytes may be identical; rack and take files are not.
        def entries(kind, pack):
            if kind == 2: return sorted(c.card.packs.items())
            if kind == 3 and pack in projects: return [(5, "Same title")]
            if kind == 5 and pack in files:
                return [(slot, value[0]) for slot, value in files[pack].items()]
            return []

        def file(kind, pack, slot):
            if kind == 3 and slot == 5: return projects.get(pack)
            if kind == 5: return files.get(pack, {}).get(slot, (None, None))[1]
            return None

        c.card.entries, c.card.file = entries, file
        c.rhythm.apply_project(5)
        c._hub_in([0xcf, 5])
        c.pump(100)
        test_hub_rack_save.HubRackSave.focus_resample(c)
        self.assertEqual(c.fm1_value("hub_rack_35"), 40)
        self.assertEqual(c.fm1_value("take_frames"), 221)
        for pack, depth, notes, frames in ((8, 91, 8, 441), (7, 40, 2, 221)):
            with self.subTest(pack=pack):
                start = len(c.hub_log)
                before = len(c.card.reads)
                self.open_songs()
                self.search_all()
                if pack == 8:
                    c.fm1_turn("SELECT", 1)
                    c.pump(100)
                self.assertEqual(c.fm1_value("songs_test_row_pack"), pack)
                self.assertEqual(c.fm1_value("songs_project"), 5)
                c.fm1_tap("SEL"); c.fm1_tap("EDIT"); c.pump(1800)
                self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1,
                                 f"Songs error {c.fm1_value('songs_error')}")
                c.fm1_turn("K3", 1); c.pump(100)
                self.manual_pack(pack)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"), 2)
                c.rhythm.apply_project(5); c.pump(1500)
                c.rhythm.apply_project(5); c.pump(3000)
                self.assertEqual(c.fm1_value("songs_test_guide_reported"), 5)
                self.assertEqual(c.card.reads[before:], [(3, pack, 5)],
                                 "no background parts/take recall behind the guide")
                c.fm1_tap("SEL"); c.pump(2200)
                self.assertEqual(c.fm1_value("songs_test_guide_stage"), 5)
                self.assertEqual(c.card.reads[before:], [(3, pack, 5), (3, pack, 5)])
                c.fm1_tap("HOME"); c.pump(200)
                test_hub_rack_save.HubRackSave.focus_resample(c)
                self.assertEqual(c.card.reads[before:], [
                    (3, pack, 5), (3, pack, 5), (5, pack, 2), (5, pack, 3),
                ])
                self.assertEqual(c.fm1_value("track_kind3"), 3)
                self.assertEqual(c.fm1_value("track_kind4"), 6)
                self.assertEqual(c.fm1_value("hub_rack_35"), depth)
                self.assertEqual(c.fm1_value("hub_part_notes"), notes)
                self.assertEqual(c.fm1_value("take_frames"), frames)
                self.assertEqual(c.fm1_value("take_pcm_hash"), 0)
                self.assertEqual(c.fm1_value("take_playing"), 0)
                self.assertFalse(any(m and m[0] in (0xcf, 0xfa, 0xfb, 0xfc)
                                     for m in self.requests(start)))
                self.assertFalse(c.card.writes)

    def test_manual_guide_changed_native_file_not_a_match(self):
        c=self.c
        image=self.manual_fixture()
        self.manual_pack(12)
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),1)
        # Same native filename, size, slot, valid format and new transfer CRC.
        image[20]^=1
        c.fm1_tap("SEL");c.pump(2000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),6)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)
        c._hub_in([0xcf,1]);c.pump(200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),0)

    def test_manual_guide_pack_change_clears_fresh_slot_notice(self):
        c=self.c
        self.manual_fixture()
        self.manual_pack(12)
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),1)
        # Actual settings query response on a changed native pack; the
        # previous slot notice must not follow it across the pack edge.
        c.rhythm.pack=c.card.pack=7
        c._hub_in([240,0,32,41,1,99,9,*range(8),*([0]*10),7,247])
        c.pump(200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),1)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),255)
        self.manual_pack(12)
        c.fm1_tap("SEL");c.pump(300)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),2)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),255)
        self.assertFalse(c.card.writes)

    def test_manual_guide_fresh_module_parity_without_program_change(self):
        c=self.c
        self.manual_fixture()
        self.manual_pack(12)
        # The first repeating applied-slot beacon establishes baseline only.
        c.rhythm.apply_project(1);c.pump(1300)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),255)
        c.fm1_tap("SEL");c.pump(200)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),2)
        # A later same-slot actual load flips the shipped module's parity;
        # no native Program Change is injected.
        c.rhythm.apply_project(1);c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),1)
        c.fm1_tap("SEL");c.pump(2000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),5)
        self.assertFalse(c.card.writes)

    def test_manual_guide_start_discards_confirmation(self):
        c=self.c
        self.manual_fixture()
        self.manual_pack(12)
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),1)
        answer=c.card.answer
        held=[]
        def delay(msg):
            replies=answer(msg)
            if msg[:8]==FILES+[1] and msg[16:19]==[3,12,1]:
                held[:]=[replies[-1]]
                return replies[:-1]
            return replies
        c.card.answer=delay
        c.fm1_tap("SEL");c.pump(1000)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),4)
        c._hub_in([0xfa]);c._hub_in([0xfc]);c._hub_in(held[0]);c.pump(500)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),0)
        start=len(c.card.reads)
        c.pump(1200)
        self.assertEqual(c.card.reads[start:],[])
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_manual_guide_replug_does_not_keep_reported_slot(self):
        c=self.c
        self.manual_fixture()
        self.manual_pack(12)
        c.rhythm.apply_project(1);c._hub_in([0xcf,1]);c.pump(1800)
        self.assertEqual(c.fm1_value("songs_test_guide_reported"),1)
        c.fm1_cmd("usbh unplug",lambda t:t.startswith(("ok","fail")))
        c.fm1_run(100)
        c.fm1_cmd("usbh plug Circuit_Rhythm",lambda t:t.startswith(("ok","fail")))
        c.fm1_run(400)
        c._hub_in([0xcf,1]);c.pump(1000)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),0)
        self.assertFalse(c.card.writes)

    def test_manual_guide_refuses_when_no_scratch_page(self):
        c=self.c
        self.native_fixture()
        self.select_global_native_row()
        c.fm1_tap("EDIT");c.pump(1800)
        self.assertGreater(c.fm1_value("songs_test_exhaust_pool"),0)
        pages=c.fm1_value("track_pages_used")
        before=len(c.hub_log)
        c.fm1_turn("K3",1);c.pump(300)
        self.assertEqual(c.fm1_value("songs_test_guide_stage"),0)
        self.assertEqual(c.fm1_value("track_pages_used"),pages)
        self.assertEqual(self.requests(before),[])
        self.assertFalse(c.card.writes)

    @staticmethod
    def title_wave(pack, slot, title, data):
        name = title.encode()
        body = b"CBN1" + bytes((1, pack, slot, len(name))) + crc32(data).to_bytes(4, "little") + name.ljust(64, b"\0")
        body += crc32(body).to_bytes(4, "little")
        fmt = b"\x01\0\x01\0\x80\xbb\0\0\0\x77\x01\0\x02\0\x10\0"
        rest = b"WAVEfmt " + (16).to_bytes(4, "little") + fmt + b"cbnm" + len(body).to_bytes(4, "little") + body + b"data" + (4800).to_bytes(4, "little") + bytes(4800)
        return b"RIFF" + len(rest).to_bytes(4, "little") + rest

    def test_pcm_scan_rejects_renamed_title_in_base_and_flip(self):
        c = self.c
        self.batch_fixture()
        original = c.card.file
        title = self.title_wave(12, 1, "Song", original(3, 12, 1))
        # Leave the directory names Kit seven.wav and Flip.wav unchanged.
        def file(kind, pack, slot):
            if (kind, pack) == (5, 12) and slot in (7, 99):
                return title
            return original(kind, pack, slot)
        c.card.file = file
        before = len(c.card.reads)
        c.fm1_turn("K2", 1); c.pump(100)
        c.fm1_tap("SEL"); c.pump(4000)
        self.assertEqual(c.card.reads[before:], [(5,12,0),(5,12,7),(5,12,99)])
        self.assertEqual(c.fm1_value("songs_test_scan_done"), 3)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), 1, "only plain silence is audio")
        self.assertFalse(c.card.writes)

    def batch_fixture(self):
        wave = self.pcm_fixture(batch=True)
        c = self.c
        # Current pack's slot 7 is deliberately a different file; only
        # inactive pack 12 may be queried. Two base rows share 7, and
        # a late Flip shares 7 as well.
        original = c.card.file
        c.card.file = lambda kind, pack, slot: bytes(wave) if kind==5 and pack==12 and slot in (0,7,99) else original(kind,pack,slot)
        return wave

    def test_pcm_scan_deduplicates_the_inactive_pack_read_plan(self):
        c = self.c
        wave = self.batch_fixture()
        before = len(c.card.reads)
        pages = c.fm1_value("track_pages_used")
        active_map = c.fm1_value("songs_test_native_map_hash")
        self.assertEqual(c.fm1_value("songs_test_seed_take"), 4)
        pages = c.fm1_value("track_pages_used")
        take = c.fm1_value("take_frames"), c.fm1_value("take_pcm_hash")
        c.fm1_turn("K2", 1)
        c.pump(100)
        self.assertEqual(c.card.reads[before:], [])
        c.fm1_tap("SEL")
        c.pump(2500)
        self.assertEqual(c.card.reads[before:], [(5,12,0),(5,12,7),(5,12,99)])
        self.assertEqual(c.fm1_value("songs_test_scan_total"), 3)
        self.assertEqual(c.fm1_value("songs_test_scan_done"), 3)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), 3)
        self.assertEqual(c.fm1_value("songs_test_scan_skips"), 3*256+2+1)
        crc = crc32(wave)
        self.assertGreater(crc, 0x7fffffff)
        self.assertEqual(c.fm1_value("songs_test_scan_crc7_high"), crc>>16)
        self.assertEqual(c.fm1_value("songs_test_scan_crc7_low"), crc&65535)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+3)
        # Scroll through duplicate reference rows without rereading anything.
        c.fm1_turn("SELECT", 7)
        c.pump(400)
        self.assertEqual(c.card.reads[before:], [(5,12,0),(5,12,7),(5,12,99)])
        # Same slot, same filename, same byte length, changed bytes.
        wave[-1] ^= 1
        c.fm1_tap("SEL")
        c.pump(2500)
        self.assertEqual(c.card.reads[before:], [(5,12,0),(5,12,7),(5,12,99)]*2)
        self.assertNotEqual(crc32(wave),crc)
        self.assertEqual(c.fm1_value("songs_test_scan_crc7_high"), crc32(wave)>>16)
        self.assertEqual(c.fm1_value("songs_test_scan_crc7_low"), crc32(wave)&65535)
        c.fm1_turn("K2", -1)
        c.pump(50)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), -1)
        self.assertEqual(c.fm1_value("songs_test_native_map_hash"), active_map)
        self.assertEqual((c.fm1_value("take_frames"),c.fm1_value("take_pcm_hash")), take)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_pcm_scan_full_128_slots_and_last_crc(self):
        c=self.c
        image=self.native_fixture()
        # Every native PCM slot occurs in an active stored Flip; the eight
        # base rows remain independently displayed, not extra transfers.
        for slot in range(128):
            at=pattern_offset(0,slot//32)+(slot%32)*8
            image[at+2],image[at+5]=1,slot
        entries=c.card.entries
        c.card.entries=lambda kind,pack: [(slot,f"PCM {slot}.wav") for slot in range(128)] if (kind,pack)==(5,12) else entries(kind,pack)
        wave=bytes.fromhex("524946462800000057415645666d7420100000000100010080bb00000077010002001000646174610400000000000000")
        files=c.card.file
        c.card.file=lambda kind,pack,slot: wave if kind==5 and pack==12 else files(kind,pack,slot)
        self.select_global_native_row()
        c.fm1_tap("EDIT")
        c.pump(2400)
        before=len(c.card.reads)
        c.fm1_turn("K2",1)
        c.pump(50)
        c.fm1_tap("SEL")
        c.pump(55000,step=100)
        self.assertEqual(c.card.reads[before:],[(5,12,slot) for slot in range(128)])
        self.assertEqual(c.fm1_value("songs_test_scan_total"),128)
        self.assertEqual(c.fm1_value("songs_test_scan_done"),128)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"),128)
        self.assertEqual(c.fm1_value("songs_test_scan_crc127_high"),crc32(wave)>>16)
        self.assertEqual(c.fm1_value("songs_test_scan_crc127_low"),crc32(wave)&65535)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_pcm_scan_bad_wav_continues_and_partial_crc_never_publishes(self):
        c = self.c
        wave = self.batch_fixture()
        orig = c.card.file
        invalid = bytearray(wave);invalid[28] ^= 1
        c.card.file = lambda kind,pack,slot: bytes(invalid) if (kind,pack,slot)==(5,12,0) else orig(kind,pack,slot)
        c.fm1_turn("K2", 1)
        c.pump(50)
        c.fm1_tap("SEL")
        c.pump(2500)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), 2)
        self.assertEqual(c.fm1_value("songs_test_scan_done"), 3)
        c.card.bad_crc.add((5,12,7))
        c.fm1_tap("SEL")
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_test_scan_ok"), -1)
        start = len(c.card.reads)
        c.pump(1000)
        self.assertEqual(c.card.reads[start:], [])
        self.assertFalse(c.card.session)
        self.assertFalse(c.card.writes)

    def test_pcm_scan_start_or_cancel_retire_entire_partial_attempt(self):
        for button in ("SEQ","START"):
            with self.subTest(button=button):
                if button=="START":
                    self.c.close()
                    self.setUp()
                c=self.c
                self.batch_fixture()
                pages=c.fm1_value("track_pages_used")
                answer=c.card.answer
                held=[]
                def delay(msg, answer=answer, held=held):
                    replies=answer(msg)
                    if msg[:8]==FILES+[1] and msg[16:19]==[5,12,7]:
                        held[:]=[replies[-1]]
                        return replies[:-1]
                    return replies
                c.card.answer=delay
                c.fm1_turn("K2",1)
                c.pump(50)
                c.fm1_tap("SEL")
                c.pump(1800)
                self.assertTrue(held)
                self.assertEqual(c.fm1_value("songs_test_scan_done"),1)
                self.assertEqual(c.fm1_value("songs_test_scan_ok"),-1)
                if button=="SEQ":c.fm1_tap("SEQ")
                else:
                    c._hub_in([0xfa])
                    c._hub_in([0xfc])
                c.pump(400)
                c._hub_in(held[0])
                c.pump(300)
                before=len(c.card.reads)
                c.pump(1000)
                self.assertEqual(c.card.reads[before:],[])
                self.assertEqual(c.fm1_value("songs_test_scan_done"),-1)
                self.assertEqual(c.fm1_value("songs_test_scan_ok"),-1)
                self.assertLess(c.fm1_value("track_pages_used"),pages)
                self.assertFalse(c.card.writes)
                self.assertFalse(c.card.session)

    def test_pcm_scan_partial_pool_lease_rolls_back(self):
        c=self.c
        self.batch_fixture()
        self.assertGreater(c.fm1_value("songs_test_fill_pool"),1)
        pages=c.fm1_value("track_pages_used")
        before=len(c.card.reads)
        c.fm1_turn("K2",1)
        c.pump(50)
        c.fm1_tap("SEL")
        c.pump(900)
        self.assertEqual(c.fm1_value("songs_test_scan_error"),1)
        self.assertEqual(c.fm1_value("songs_test_scan_total"),-1)
        self.assertEqual(c.fm1_value("track_pages_used"),pages)
        self.assertEqual(c.card.reads[before:],[])
        self.assertFalse(c.card.writes)

    def test_pcm_check_reserved_and_missing_ref_refuse_no_read(self):
        c = self.c
        self.pcm_fixture()
        start = len(c.card.reads)
        c.fm1_turn("K1", 2)  # reserved state filename
        c.pump(80)
        self.assertEqual(c.fm1_value("songs_test_check_focus"), 2)
        c.fm1_tap("SEL")
        c.pump(500)
        c.fm1_turn("SELECT", 6)
        c.pump(800)
        c.fm1_tap("SEL")  # missing
        c.pump(500)
        self.assertEqual(c.card.reads[start:], [])
        self.assertEqual(c.fm1_value("songs_test_check_state"), 0)
        self.assertFalse(c.card.writes)

    def test_pcm_check_bad_format_and_sidecar_are_not_read_ok(self):
        c = self.c
        wave = self.pcm_fixture()
        original = bytes(wave)
        for bad in ("bad-rate","sidecar","trailing","duplicate-data","truncated"):
            wave[:] = original
            if bad == "bad-rate":
                wave[28] ^= 1
            elif bad == "sidecar":
                wave.extend(b"cbpt\x00\x00\x00\x00")
            elif bad == "trailing":
                wave.extend(b"X")
            elif bad == "duplicate-data":
                wave.extend(original[36:])
            else:
                wave[40] = 6
            wave[4:8] = (len(wave)-8).to_bytes(4,"little")
            c.fm1_tap("SEL")
            c.pump(1400)
            self.assertEqual(c.fm1_value("songs_test_check_state"), 3, bad)
            self.assertFalse(c.card.session)
        wave[:] = original[:36]+b"JUNK\x01\x00\x00\x00A\x00"+original[36:]
        wave[4:8] = b"\x00"*4
        c.fm1_tap("SEL")
        c.pump(1400)
        self.assertEqual(c.fm1_value("songs_test_check_state"), 2)
        self.assertFalse(c.card.writes)

    def test_pcm_check_crc_failure_and_cancel_never_publish(self):
        c = self.c
        self.pcm_fixture()
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []
        def delay(msg):
            replies = answer(msg)
            if msg[:8] == FILES+[1] and msg[16:19] == [5,12,7]:
                held[:] = [replies[-1]]
                return replies[:-1]
            return replies
        c.card.answer = delay
        c.fm1_tap("SEL")
        c.pump(700)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_test_check_state"), 1)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        c.fm1_tap("SEQ")
        c.pump(400)
        c._hub_in(held[0])
        c.pump(300)
        self.assertEqual(c.fm1_value("songs_test_check_state"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages-1)
        c.card.answer = answer
        c.fm1_tap("SEL")
        c.fm1_tap("EDIT")
        c.pump(1800)
        c.card.bad_crc.add((5,12,7))
        c.fm1_tap("SEL")
        c.pump(1000)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_test_check_state"), 0)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_pcm_check_pool_full_refuses_without_read(self):
        c = self.c
        self.pcm_fixture()
        self.assertGreater(c.fm1_value("songs_test_exhaust_pool"), 0)
        start = len(c.card.reads)
        c.fm1_tap("SEL")
        c.pump(800)
        self.assertEqual(c.fm1_value("songs_test_check_state"), 4)
        self.assertEqual(c.card.reads[start:], [])
        self.assertFalse(c.card.session)
        self.assertFalse(c.card.writes)

    def test_pcm_check_start_retires_late_crc_no_auto_retry(self):
        c = self.c
        self.pcm_fixture()
        answer = c.card.answer
        held = []
        def delay(msg):
            replies = answer(msg)
            if msg[:8] == FILES+[1] and msg[16:19] == [5,12,7]:
                held[:] = [replies[-1]]
                return replies[:-1]
            return replies
        c.card.answer = delay
        c.fm1_tap("SEL")
        c.pump(700)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_test_check_state"), 1)
        c._hub_in([0xfa])
        c._hub_in([0xfc])
        c._hub_in(held[0])
        c.pump(300)
        start = len(c.card.reads)
        c.pump(900)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_test_check_state"), 0)
        self.assertEqual(c.card.reads[start:], [])
        self.assertFalse(c.card.session)
        self.assertFalse(c.card.writes)

    def test_native_pcm_directory_handles_128_slots_and_empty_refresh(self):
        c = self.c
        self.native_fixture()
        entries = c.card.entries
        pcm = [(slot, f"Sample {slot:03}.wav") for slot in range(128)]
        c.card.entries = lambda kind, pack: pcm if (kind, pack) == (5, 12) else entries(kind, pack)
        self.select_global_native_row()
        c.fm1_tap("EDIT")
        c.pump(2400)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        self.assertEqual(c.fm1_value("songs_test_pcm_states"), 2*256+2*64+2*16)
        c.fm1_turn("SELECT", 6)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_test_pcm_states"), 2*256+2*64+2*16+2*4)
        pcm.clear()
        c.fm1_turn("SELECT", -6)
        c.pump(1000)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 1)
        self.assertEqual(c.fm1_value("songs_test_pcm_states"), 1*256+1*64+1*16)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_native_pcm_directory_refuses_duplicate_and_late_rows(self):
        c = self.c
        self.native_fixture()
        self.select_global_native_row()
        pages = c.fm1_value("track_pages_used")
        active_map = c.fm1_value("songs_test_native_map_hash")
        answer = c.card.answer
        held = []

        def duplicate(msg):
            replies = answer(msg)
            if msg == FILES + [11, 5, 12, 2, 247]:
                held[:] = replies[2:]
                return replies[:2] + replies[1:2]
            return replies

        c.card.answer = duplicate
        c.fm1_tap("EDIT")
        c.pump(1800)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        for row in held:
            c._hub_in(row)
        c.pump(500)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertLessEqual(c.fm1_value("track_pages_used"), pages)
        self.assertEqual(c.fm1_value("songs_test_native_map_hash"), active_map)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_native_pcm_directory_cancels_after_native_crc(self):
        c = self.c
        self.native_fixture()
        self.select_global_native_row()
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if msg == FILES + [11, 5, 12, 2, 247]:
                held[:] = replies[1:]
                return replies[:1]
            return replies

        c.card.answer = delay
        c.fm1_tap("EDIT")
        c.pump(1800)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_state"), 2)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        c.fm1_tap("SEQ")
        c.pump(400)
        for row in held:
            c._hub_in(row)
        c.pump(400)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.session)

    def test_native_dependency_inspection_refuses_when_no_scratch_page(self):
        c = self.c
        self.assertGreater(c.fm1_value("songs_test_fill_pool"), 1)
        pages = c.fm1_value("track_pages_used")
        self.open_songs()
        c.fm1_tap("SEL")
        reads = list(c.card.reads)
        c.fm1_tap("EDIT")
        c.pump(500)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_detail"), 1)
        self.assertEqual(c.fm1_value("songs_error"), 8)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertEqual(c.card.reads, reads)
        self.assertFalse(c.card.session)
        c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.writes)

    def test_native_dependency_inspection_refuses_bad_crc_and_version(self):
        c = self.c
        image = self.native_fixture()
        self.select_global_native_row()
        active_map = c.fm1_value("songs_test_native_map_hash")
        c.card.bad_crc.add((3, 12, 1))
        c.fm1_tap("EDIT")
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertEqual(c.fm1_value("songs_error"), 9)
        self.assertEqual(c.fm1_value("songs_test_native_map_hash"), active_map)
        self.assertFalse(c.card.session)
        c.card.bad_crc.clear()
        c.fm1_tap("SEL")
        c.pump(2400)
        c.fm1_turn("SELECT", 6)
        c.pump(2400)
        c.fm1_tap("SEL")
        image[8] = 2
        c.fm1_tap("EDIT")
        c.pump(1800)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertEqual(c.fm1_value("songs_test_native_map_hash"), active_map)
        self.assertFalse(c.card.writes)

    def test_native_dependency_inspection_cancels_late_footer(self):
        c = self.c
        self.native_fixture()
        self.select_global_native_row()
        active_map = c.fm1_value("songs_test_native_map_hash")
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if msg[:8] == FILES + [1] and replies:
                held[:] = [replies[-1]]
                return replies[:3]
            return replies

        c.card.answer = delay
        c.fm1_tap("EDIT")
        c.pump(200)
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_state"), 2)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        c.fm1_tap("SEQ")
        c.pump(300)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        c._hub_in(held[0])
        c.pump(400)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertEqual(c.fm1_value("songs_test_native_map_hash"), active_map)
        c.fm1_tap("SEL")
        c.fm1_tap("EDIT")
        c.pump(200)
        c._hub_in([0xfa])
        c._hub_in([0xfc])
        c._hub_in(held[0])
        c.pump(300)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_test_dep_ready"), 0)
        self.assertFalse(c.card.session)
        start = len(c.hub_log)
        c.pump(1200)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        self.assertFalse(c.card.writes)

    def test_filter_matches_complete_directory_not_just_visible_page(self):
        c = self.c
        original = c.card.entries

        def entries(kind, pack):
            if kind == 3 and pack == 7:
                return [(0, "Same A"), (1, "Dry"), (2, "same B"), (3, "SAME C"),
                        (4, "Same D"), (5, "same E"), (6, "Other"), (7, "Same F")]
            return original(kind, pack)

        c.card.entries = entries
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_total"), 8)
        c.fm1_tap("EDIT")
        c.fm1_turn("SELECT", 18)  # S
        c.pump(30)
        c.fm1_tap("SEL")
        c.fm1_tap("SAVE")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertEqual(c.fm1_value("songs_project"), 0)
        c.fm1_turn("SELECT", 4)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_project"), 5)
        self.assertEqual(c.fm1_value("songs_name_hash"), title_hash("same E"))
        c.fm1_turn("K1", 1)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertEqual(c.fm1_value("songs_total"), 1)
        self.assertEqual(c.fm1_value("songs_project"), 1)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEQ")
        c.fm1_turn("SELECT", 25)  # Z
        c.pump(30)
        c.fm1_tap("SEL")
        c.fm1_tap("SAVE")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 0)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEQ")
        c.fm1_tap("HOME")  # cancel only the draft query
        self.assertEqual(c.fm1_value("songs_total"), 0)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEQ")
        c.fm1_tap("SAVE")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 2)
        self.assertEqual(c.fm1_value("songs_pack"), 12)
        self.assertFalse(c.card.writes)
        self.assertFalse(c.card.reads)

    def test_filter_editor_releases_lease_on_cancel_and_play_or_context_change(self):
        c = self.c
        pages = c.fm1_value("track_pages_used")
        self.open_songs()
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        start = len(c.hub_log)
        c.fm1_tap("EDIT")
        self.assertEqual(c.fm1_value("songs_filter"), 1)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+3)
        c.fm1_tap("SEL")
        c.fm1_tap("HOME")
        self.assertEqual(c.fm1_value("songs_filter"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertNotIn(FILES + [64, 247], self.requests(start))
        c.fm1_tap("EDIT")
        c.fm1_tap("SEL")
        c._hub_in([0xfa])
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_filter"), 0)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_error"), 1)
        self.assertEqual(c.fm1_value("track_pages_used"), pages+1)
        c._hub_in([0xfc])
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("songs_error"), 7)  # ready for explicit retry
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        c.fm1_tap("EDIT")
        c.fm1_tap("SEL")
        c._hub_in([0xcf, 6])
        c.pump(200)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.assertEqual(c.fm1_value("songs_filter"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.writes)

    def test_cancel_mid_read_releases_pool_and_ignores_old_rows(self):
        c = self.c
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if msg[:10] == FILES + [11, 3, 7] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay
        self.open_songs()
        self.assertTrue(held)
        self.assertEqual(c.fm1_value("songs_state"), 2)
        c.fm1_tap("HOME")
        c.pump(300)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        self.assertFalse(c.card.session)
        for packet in held:
            c._hub_in(packet)
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        c.card.answer = answer
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertFalse(c.card.writes)

    def test_confirmed_save_keeps_its_lease_while_browser_refuses(self):
        c = self.c
        c.card.accept_writes = True
        # setUp advertises six project rows for list/search tests but only
        # stores the applied project's native file. A successful SAVE now
        # requires complete reference evidence for every advertised row.
        rows = c.card.entries(3, 7)
        for slot, name in rows:
            raw = c.card.projects[slot][1] if slot in c.card.projects else project(name, CARD["slots"])
            c.card.projects[slot] = (name, raw)
        native = dict(c.card.projects)
        samples = dict(c.card.samples)
        c._hub_in([0xcf, 5])
        c.pump(100)
        c.rhythm_tap(8)
        c.rhythm_tap(2)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(1500)
        self.assertEqual(c.fm1_value("track_kind3"), 4)
        answer = c.card.answer
        held = []

        def delay(msg):
            replies = answer(msg)
            if msg[:9] == FILES + [11, 5] and replies and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay
        before_reads = len(c.card.reads)
        c.fm1_tap("SAVE")
        c.pump(300)
        self.assertTrue(held)
        job = c.fm1_value("direct_job")
        start = len(c.hub_log)
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 4)
        self.assertEqual(c.fm1_value("direct_job"), job)
        self.assertTrue(c.card.session)
        self.assertNotIn(FILES + [11, 2, 247], self.requests(start))
        c.card.answer = answer
        for packet in held:
            c._hub_in(packet)
        # Six complete native reads precede the new archive. Wait for the
        # verified write and released SAVE lease, not the old 3-second timer.
        for _ in range(400):
            c.pump(100)
            if c.card.written and c.fm1_value("hub_part_file")<4 and c.fm1_value("direct_job")==0:
                break
        self.assertEqual(c.card.written, [(3, "03_CB Parts 06-0001.wav", True)], c.hub_log_text(40))
        self.assertEqual([r for r in c.card.reads[before_reads:] if r[0]==3],
                         [(3, 7, slot) for slot, _ in rows])
        self.assertEqual(c.card.projects, native)
        self.assertEqual({slot: c.card.samples[slot] for slot in samples}, samples)
        self.assertFalse(c.card.session)
        self.assertLess(c.fm1_value("hub_part_file"), 4)
        c.fm1_tap("SEL")
        c.pump(1200)
        self.assertEqual(c.fm1_value("songs_state"), 3)
        self.assertEqual(c.fm1_value("songs_total"), 6)
        self.assertEqual(len(c.card.written), 1)

    def test_project_change_and_replug_retire_the_legacy_page(self):
        c = self.c
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 3)
        c._hub_in([0xcf, 6])
        c.pump(200)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.open_songs()
        self.assertEqual(c.fm1_value("songs_state"), 3)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(100)
        self.assertEqual(c.fm1_value("songs_state"), 0)
        self.assertFalse(c.card.writes)


if __name__ == "__main__":
    unittest.main()
