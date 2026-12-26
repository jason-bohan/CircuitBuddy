/* SPDX-License-Identifier: MPL-2.0 */
/* Read-only song discovery. A directory or title record proves only an
 * observed name at a location, never an applied project, stable ID or verified
 * manifest. One leased pool page holds four names; a second can hold row
 * bindings/pack label, and named search leases one temporary candidate page. */
#include "song-browser-panel.h"
#include "song-native-deps.h"
#include "song-pcm-check.h"
#include "song-pcm-scan.h"
#include "song-take-check.h"
#include "song-native-save-guide.h"
enum { SB_WAIT=1, SB_READING, SB_READY, SB_FAILED, SB_CLOSING, SB_QUERY_MAX=24 };
struct sb_state {
    uint8_t phase,kind,pack,rows,expected,last,error;
    uint8_t detail:1,all:1,draft_all:1,verify:1,joined:1,copy:1,title_edit:1,named:1;
    uint8_t packs[4],seen[4],id[4];
    uint16_t page,cursor,total,wait_at,filter_page,label_page,deps_page;
    char name[4][49],query[SB_QUERY_MAX+1];
};
_Static_assert(sizeof(struct sb_state)<=TRACK_BLOCK*2,"song directory fits one pool page");
enum { ST_NONE,ST_READING,ST_VALID,ST_BAD,ST_RECHECK,ST_WRITE_WAIT,ST_VERIFY_NATIVE,ST_GUARD_LIST,ST_GUARD_NATIVE,ST_GUARD_RELIST };
enum { SG_PACK=1,SG_PROJECT,SG_RECHECK,SG_NATIVE,SG_MATCH,SG_CHANGED,SG_PCM,SG_DIRECTORY,SG_NAMES_CHANGED,SG_FINAL=SG_SAVE_POST_PCM+1 };
struct sb_manual_guide {
    uint8_t stage,observed_pack,reported_slot,queued,busy,directory_crc[4],directory_rows,final_stage,dest_crc[4];
    struct song_native_save_check save;
    /* A failed K2 scan cannot supply a CRC baseline, but its negative
       evidence belongs to this inspected project until leaving the guide. */
    uint8_t prior_scan_failed,prior_scan_bad[16],prior_scan_archives[16];
};
_Static_assert(sizeof(struct sb_manual_guide)<=TRACK_BLOCK*2,"manual guide fits one pool page");
struct sb_pack_label { uint8_t id; char name[103]; uint8_t row_pack[4],title_crc[4][4],generation[128]; };
_Static_assert(sizeof(struct sb_pack_label)<=TRACK_BLOCK*2,"pack label fits one pool page");
static uint16_t sb_page=HP_NONE;
/* One temporary page per pack, never a full library cache. 255=absent;
 * 254=ambiguous/malformed locator. A named result is an observed title,
 * not a current applied project or a verified whole-song revision. */
enum { SL_PCM=1,SL_PROJECTS,SL_MARKER,SL_NATIVE,SL_RECHECK,SL_PROJECT_RECHECK };
struct sb_title_list {
    /* During the PCM listing the observer page holds the owning project
       per slot. Collapse to one verified locator per project before reads. */
    union { struct st_observer observer; uint8_t owner[128]; };
    uint8_t slot[64],present[8],header[12],stage,project,dir_crc[4],again_crc[4],project_crc[4],project_again[4];
};
_Static_assert(sizeof(struct sb_title_list)<=TRACK_BLOCK*2,"title list fits one pool page");
static uint16_t sb_list_page=HP_NONE;
static struct sb_title_list *sb_list(void){return sb_list_page==HP_NONE?0:(struct sb_title_list *)track_pcm[sb_list_page];}
static void sb_list_release(void){if(sb_list_page!=HP_NONE){hp_give(sb_list_page);sb_list_page=HP_NONE;}}
static void sb_list_next(struct sb_state *s);
static void sb_start_projects(struct sb_state *s,unsigned pack);
static int sb_match(const char *query,const uint8_t *name,unsigned len);
static void sb_directory_row(uint8_t *crc,unsigned slot,const uint8_t *name,unsigned n);
/* One browser owns one temporary title observation. Keep the native reference
 * page's existing layout; the title bytes are separately leased. */
struct sb_title_guard {
    uint8_t refs[16],projects[8],again[8],dir_crc[4],again_crc[4];
    uint8_t expected,rows,last,project,checked,total,sealed,refused;
};
struct sb_title_work { struct st_observer title; struct sb_title_guard guard; };
_Static_assert(sizeof(struct sb_title_work)<=TRACK_BLOCK*2,"title and pack guard fit one page");
static struct { uint16_t page,scratch;uint8_t state; struct st_history history; } sb_title_ctx={.page=HP_NONE,.scratch=HP_NONE};
static int sb_guard_active(void){return sb_title_ctx.state>=ST_GUARD_LIST && sb_title_ctx.state<=ST_GUARD_RELIST;}
static struct sb_title_guard *sb_guard(void){
    return sb_title_ctx.page==HP_NONE?0:&((struct sb_title_work *)track_pcm[sb_title_ctx.page])->guard;
}
static struct song_native_deps *sb_guard_scratch(void){
    return sb_title_ctx.scratch==HP_NONE?0:(struct song_native_deps *)track_pcm[sb_title_ctx.scratch];
}
static void sb_guard_release(void){
    if(sb_title_ctx.scratch!=HP_NONE){hp_give(sb_title_ctx.scratch);sb_title_ctx.scratch=HP_NONE;}
}

static struct sb_state *sb(void){return sb_page==HP_NONE?0:(struct sb_state *)track_pcm[sb_page];}
static int sb_title_busy(void){
    struct sb_state *s=sb();
    return s && (s->title_edit || sb_guard_active() || sb_title_ctx.state==ST_RECHECK || sb_title_ctx.state==ST_WRITE_WAIT || (s->copy && sc.title));
}
static int sb_job(void){return direct.job==DR_SONG_PACKS || direct.job==DR_SONG_PROJECTS || direct.job==DR_SONG_PROJECT || direct.job==DR_SONG_PCM || direct.job==DR_SONG_PCM_READ || direct.job==DR_SONG_GUIDE_SETTINGS;}
static struct song_native_deps *sb_deps(const struct sb_state *s){
    return !s || s->deps_page==HP_NONE?0:(struct song_native_deps *)track_pcm[s->deps_page];
}
static struct sb_manual_guide *sb_guide(const struct song_native_deps *d);
static int sb_save_mode(const struct sb_manual_guide *g){return g && g->stage>=SG_SAVE_ARM && g->stage<=SG_SAVE_POST_PCM;}
static unsigned sb_pack(void){
    if(sc.stage==SC_PREWRITE_DIR)return sc.pack;
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    if(d && (sb_save_mode(sb_guide(d)) || sb_guard_active()))return d->pack;
    return (direct.job==DR_SONG_PROJECT || direct.job==DR_SONG_PCM || direct.job==DR_SONG_PCM_READ) && d?d->pack:s?s->pack:0;
}
/* While naming a completed Buddy copy, keep both inspected identities.
 * The source remains read-only and only the guide destination can be named. */
static int sb_copy_done(const struct sb_state *s){
    return s && s->copy && !sc.title && sc.stage==SC_DONE;
}
static int sb_copy_target(const struct sb_state *s){
    return s && s->copy && (sc_armed() || sb_copy_done(s));
}
static unsigned sb_slot(void){
    if(sb_title_ctx.state==ST_GUARD_NATIVE)return sb_guard()->project;
    struct sb_title_list *list=sb_list();
    if(list)return direct.job==DR_SONG_PCM_READ?list->slot[list->project]:list->project;
    struct song_native_deps *d=sb_deps(sb());struct sb_manual_guide *g=sb_guide(d);
    if(g && (g->stage==SG_SAVE_POST_DEST || (sb_copy_target(sb()) && sb_title_ctx.state==ST_RECHECK)))return g->save.target;
    return d?(direct.job==DR_SONG_PCM_READ?(sb_title_ctx.state==ST_READING?sb_title_ctx.history.slot:d->check_slot):d->project):255;
}
static void sb_check_release(struct song_native_deps *d){
    if(d && d->check_page!=HP_NONE){hp_give(d->check_page);d->check_page=HP_NONE;}
}
static struct song_pcm_scan *sb_scan(const struct song_native_deps *d){
    return !d || d->scan_page==HP_NONE?0:(struct song_pcm_scan *)track_pcm[d->scan_page];
}
static struct song_take_plan *sb_takes(const struct song_native_deps *d){
    return !d || d->take_page==HP_NONE?0:(struct song_take_plan *)track_pcm[d->take_page];
}
static void sb_take_release(struct song_native_deps *d){
    if(d && d->take_page!=HP_NONE){hp_give(d->take_page);d->take_page=HP_NONE;}
}
static void sb_parser_release(struct song_pcm_scan *scan){
    if(scan->parts_parser!=HP_NONE){hp_give(scan->parts_parser);scan->parts_parser=HP_NONE;}
}
static void sb_scan_release(struct song_native_deps *d){
    struct song_pcm_scan *scan=sb_scan(d);
    if(!scan)return;
    sb_parser_release(scan);hp_give(scan->crc_page[0]);hp_give(scan->crc_page[1]);hp_give(d->scan_page);d->scan_page=HP_NONE;
}
static struct sb_manual_guide *sb_guide(const struct song_native_deps *d){
    return !d || d->guide_page==HP_NONE?0:(struct sb_manual_guide *)track_pcm[d->guide_page];
}
static int sb_guide_active(void){return sb_guide(sb_deps(sb()))!=0;}
static void sb_guide_release(struct song_native_deps *d){
    if(d && d->guide_page!=HP_NONE){hp_give(d->guide_page);d->guide_page=HP_NONE;}
}
static struct st_observer *sb_title(const struct song_native_deps *d){
    return !d || sb_title_ctx.page==HP_NONE?0:(struct st_observer *)track_pcm[sb_title_ctx.page];
}
static void sb_title_release(struct song_native_deps *d){
    sb_guard_release();
    if(d && sb_title_ctx.page!=HP_NONE){hp_give(sb_title_ctx.page);sb_title_ctx.page=HP_NONE;}
    if(d)sb_title_ctx.state=ST_NONE;
}
static void sb_deps_release(struct sb_state *s){
    if(s && s->deps_page!=HP_NONE){sb_check_release(sb_deps(s));sb_scan_release(sb_deps(s));sb_guide_release(sb_deps(s));sb_take_release(sb_deps(s));sb_title_release(sb_deps(s));hp_give(s->deps_page);s->deps_page=HP_NONE;}
}
static int sb_has(const uint8_t *m,unsigned id){return !!(m[id/8]&(1u<<(id%8)));}
static void sb_end_read(void){
    if(sb_job()){direct_end();direct.quiet=plat_ms()+250;}
}
static void sb_filter_release(struct sb_state *s){
    if(s)s->title_edit=0;
    if(s && s->filter_page!=HP_NONE){hp_give(s->filter_page);s->filter_page=HP_NONE;}
}
static void sb_label_release(struct sb_state *s){
    if(s && s->label_page!=HP_NONE){hp_give(s->label_page);s->label_page=HP_NONE;}
}
static struct sb_pack_label *sb_label(const struct sb_state *s){
    return s->label_page==HP_NONE?0:(struct sb_pack_label *)track_pcm[s->label_page];
}
static unsigned sb_row_pack(const struct sb_state *s,unsigned row){
    const struct sb_pack_label *label=sb_label(s);
    return s->all && label?label->row_pack[row]:s->pack;
}
static void sb_release(void){sb_list_release();sb_filter_release(sb());sb_label_release(sb());sb_deps_release(sb());hp_give(sb_page);sb_page=HP_NONE;}
static void sb_guard_refuse(struct sb_state *s,const char *why);
static void sb_failed(unsigned error){
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING)return;
    if(sb_copy_target(s) && (sb_guard_active() || sb_title_ctx.state==ST_RECHECK || sb_title_ctx.state==ST_WRITE_WAIT)){sb_guard_refuse(s,"Copy reference check failed");return;}
    sb_list_release();sb_filter_release(s);sb_label_release(s);sb_deps_release(s);sb_end_read();s->phase=SB_FAILED;s->error=(uint8_t)error;
    s->rows=s->total=s->detail=0;
    app_redraw();
}
static void sb_guard_refuse(struct sb_state *s,const char *why){
    struct sb_title_guard *guard=sb_guard();
    if(s->copy && sc_armed()){
        sb_end_read();sb_title_release(sb_deps(s));s->phase=SB_READY;sc_status(SC_REFUSED,why);app_redraw();return;
    }
    if(guard)guard->refused=1;
    sb_end_read();sb_guard_release();sb_title_ctx.state=ST_BAD;s->phase=SB_READY;
    direct_status(why);app_redraw();
}
static void sb_direct_fail(void){
    if(sc.stage==SC_PREWRITE_DIR){sc_fail();return;}
    struct song_native_deps *d=sb_deps(sb());
    if(d && (sb_guard_active() || sb_title_ctx.state==ST_RECHECK)){sb_guard_refuse(sb(),direct.status?direct.status:"Pack references unverified");return;}
    if(d && (sb_title_ctx.state==ST_READING || sb_title_ctx.state==ST_VERIFY_NATIVE)){
        sb_end_read();sb_title_ctx.state=ST_BAD;sb()->phase=SB_READY;app_redraw();return;
    }
    sb_failed(d?(sb_guide(d)?11:d->check_state==1?10:9):0);}
static void so_open_forget(void);   /* song-open.h: What differs belongs to one guide */
static void so_load_poll(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g);   /* song-open.h: Load on Rhythm */
static int so_load_settings(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,unsigned pack);
static void sb_context_changed(void){
    struct sb_state *s=sb();
    so_open_forget();
    if(!s)return;
    if(s->joined)bs_join_stop_pending();
    if(s->copy)sc_cancel();
    sb_list_release();sb_filter_release(s);sb_label_release(s);sb_deps_release(s);sb_end_read();
    s->rows=s->total=s->detail=0;s->phase=SB_CLOSING;
    app_redraw();
}
/* Normal project/pack actions belong to the owner. Only the guide's
 * waiting phase can retain a display target across these observations;
 * any event after confirmation retires the whole attempt. */
static void sb_guide_pack_edge(void){
    struct sb_state *s=sb();struct sb_manual_guide *g=sb_guide(sb_deps(s));
    if(!g || (s->phase!=SB_READY && !(g->stage==SG_PACK && direct.job==DR_SONG_GUIDE_SETTINGS))){
        sb_context_changed();return;
    }
    if(g->stage!=SG_PACK && g->stage!=SG_PROJECT){sb_context_changed();return;}
    g->stage=SG_PACK;g->observed_pack=g->reported_slot=255;g->queued=g->busy=0;app_redraw();
}
static void sb_guide_project_edge(unsigned key,unsigned first_beacon){
    struct sb_state *s=sb();struct sb_manual_guide *g=sb_guide(sb_deps(s));
    if(g && g->stage==SG_SAVE_WAIT && s->phase==SB_READY){
        if(key<64 && !first_beacon && key!=sb_deps(s)->project && key!=g->save.target){
            g->save.reason=1;g->stage=SG_SAVE_REFUSED;app_redraw();return;
        }
        g->queued=key>=64;
        g->reported_slot=key>=64 || first_beacon?255:(uint8_t)key;
        g->busy=0;app_redraw();return;
    }
    if(!g || s->phase!=SB_READY || (g->stage!=SG_PACK && g->stage!=SG_PROJECT)){
        sb_context_changed();return;
    }
    if(g->stage==SG_PROJECT){
        /* After the pack boundary direct.beacon was reset. Its first
         * periodic slot/parity reply may still describe the old load.
         * Keep it as baseline only; require a later accepted parity edge
         * or physical low Program Change after this pack observation. */
        if(first_beacon){g->reported_slot=255;app_redraw();return;}
        g->queued=key>=64;g->reported_slot=key>=64?255:(uint8_t)key;g->busy=0;app_redraw();
    }
}
static int sb_stopped(void){return direct.connected && direct.explicit_stop && !lib_playing();}
/* Unknown clocks and a pending local Stop are not proof of playback or
 * of a stopped transport. Keep the strict gate, distinguish the guidance. */
static unsigned sb_stop_error(void){
    if(!direct.connected)return 2;
    if(hub_transport_lead()==HT_LEAD || cb_led_transport || (!direct.bp_mask && (cb_kit_flags&8u)))return 1;
    return 5;
}
static void sb_begin_dir(struct sb_state *s,unsigned kind,unsigned pack){
    s->phase=SB_WAIT;s->kind=(uint8_t)kind;s->pack=(uint8_t)pack;
    s->rows=0;s->expected=255;s->last=0;s->wait_at=(uint16_t)plat_ms();
    memset(s->seen,0,sizeof s->seen);
    app_redraw();
}
static void sb_start_projects(struct sb_state *s,unsigned pack){
    if(s->named){
        if(sb_list_page==HP_NONE)sb_list_page=hp_lease();
        if(s->label_page==HP_NONE){
            s->label_page=hp_lease();
            if(s->label_page!=HP_NONE){memset(sb_label(s),0,sizeof(struct sb_pack_label));sb_label(s)->id=255;}
        }
        struct sb_title_list *list=sb_list();
        if(!list || s->label_page==HP_NONE){sb_failed(8);return;}
        memset(list,0,sizeof *list);memset(list->slot,255,sizeof list->slot);
        memset(list->dir_crc,255,4);memset(list->again_crc,255,4);memset(list->project_crc,255,4);memset(list->project_again,255,4);list->stage=SL_PCM;
    }
    sb_begin_dir(s,3,pack);
}
static void sb_queue(struct sb_state *s,unsigned kind,unsigned pack,unsigned page,unsigned cursor){
    sb_list_release();
    s->detail=s->total=s->verify=0;s->page=(uint16_t)page;s->cursor=(uint16_t)cursor;
    if(s->all){
        /* One page for four exact cross-pack bindings, not a cached index. */
        if(s->label_page==HP_NONE)s->label_page=hp_lease();
        if(s->label_page==HP_NONE){sb_failed(8);return;}
        memset(sb_label(s),0,sizeof(struct sb_pack_label));
        kind=2;pack=255;
    }else if(kind==2)sb_label_release(s);
    if(kind==3)sb_start_projects(s,pack);else sb_begin_dir(s,kind,pack);
}
static unsigned sb_next_pack(const struct sb_state *s,unsigned first){
    while(first<32 && !sb_has(s->packs,first))first++;
    return first;
}
static void sb_ready(struct sb_state *s){
    sb_list_release();
    if(s->total && s->page*4u>=s->total){sb_failed(0);return;}
    if(!s->total)s->page=s->cursor=0;
    s->phase=SB_READY;
    if(s->total && s->cursor>=s->total)s->cursor=s->total-1u;
    app_redraw();
}
static void sb_projects_done(struct sb_state *s){
    sb_list_release();
    if(s->all){
        unsigned next=sb_next_pack(s,s->pack+1u);
        if(next<32){sb_start_projects(s,next);return;}
        s->verify=1;sb_begin_dir(s,2,255);return;
    }
    sb_ready(s);
}
static void sb_list_wait(struct sb_state *s,unsigned stage){
    sb_list()->stage=(uint8_t)stage;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();
}
static void sb_list_next(struct sb_state *s){
    struct sb_title_list *list=sb_list();
    while(list->project<64 && (list->slot[list->project]>=128 || !sb_has(list->present,list->project)))list->project++;
    if(list->project==64){
        list->stage=SL_RECHECK;sb_begin_dir(s,3,s->pack);return;
    }
    memset(&list->observer,0,sizeof list->observer);memset(list->header,0,sizeof list->header);
    sb_list_wait(s,SL_MARKER);
}
static void sb_save_stage(struct sb_state *s,struct sb_manual_guide *g,unsigned stage){
    g->stage=(uint8_t)stage;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();
}
static void sb_save_refuse(struct sb_state *s,struct sb_manual_guide *g,unsigned reason){
    sb_end_read();g->save.reason=(uint8_t)reason;g->stage=SG_SAVE_REFUSED;s->phase=SB_READY;app_redraw();
}
/* Addressed files remain readable even after a silent active-pack switch.
 * Do not publish the owner-confirmed result until a fresh settings reply
 * closes the readback lease. The final observation is not native RAM proof. */
static void sb_guide_finish(struct sb_state *s,struct sb_manual_guide *g,unsigned result){
    g->final_stage=(uint8_t)result;
    sb_save_stage(s,g,SG_FINAL);
}
static enum direct_job sb_save_job(struct sb_manual_guide *g){
    switch(g->stage){
    case SG_SAVE_BASE_DIR:case SG_SAVE_POST_DIR:nsg_dir_reset(&g->save);return DR_SONG_PROJECTS;
    case SG_SAVE_BASE_PCM:case SG_SAVE_POST_PCM:g->save.expected=255;g->save.rows=g->save.last=0;return DR_SONG_PCM;
    case SG_SAVE_BASE_SOURCE:case SG_SAVE_POST_SOURCE:case SG_SAVE_POST_DEST:nsg_mask_reset(&g->save);return DR_SONG_PROJECT;
    default:return DR_SONG_GUIDE_SETTINGS;
    }
}
static int sb_save_binding(const struct song_native_deps *d,unsigned project);
static unsigned sb_guard_current(const struct sb_state *s,const struct song_native_deps *d){
    return sb_copy_target(s)?sc.dest:d->project;
}
static const uint8_t *sb_guard_crc(const struct sb_state *s,const struct song_native_deps *d){
    return sb_guard_current(s,d)==d->project?d->native_crc:sb_guide(d)->dest_crc;
}
static void sb_poll(void){
    /* The realtime playing edge calls this before draining another USB
       message. The copy directory now uses a Songs job, so retire its
       read here too: a Start/Stop pulse must not revive the writer. */
    if(sc.stage==SC_PREWRITE_DIR && !sc_binding()){sc_cancel();return;}
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING)return;
    const int guarding=sb_guard_active() || sb_title_ctx.state==ST_RECHECK || sb_title_ctx.state==ST_WRITE_WAIT;
    if(s->joined || (s->copy && !(guarding && sb_copy_target(s))))return;
    struct song_native_deps *title_d=sb_deps(s);
    if(title_d && sb_guard_active() && (!sb_save_binding(title_d,sb_guard_current(s,title_d)) || cb_song_recording_busy())){
        sb_guard_refuse(s,"Project changed during reference check");return;
    }
    if(title_d && sb_title_ctx.state==ST_WRITE_WAIT){
        if(!sb_save_binding(title_d,sb_guard_current(s,title_d)) || cb_song_recording_busy()){
            sb_guard_refuse(s,"Project changed before write");return;
        }
        if((uint16_t)(plat_ms()-s->wait_at)>=4000u){
            sb_guard_refuse(s,"Writer busy");return;
        }
        if(direct.job!=DR_IDLE || direct.quiet || direct.close_pending || hpf_busy() || ks_saving() || rs_busy())return;
        struct st_observer *t=sb_title(title_d);
        struct sb_title_guard *guard=sb_guard();
        if(s->copy && sc_armed()){
            if(!guard || !guard->sealed){sb_guard_refuse(s,"Copy references unverified");return;}
            sc_begin(guard->refs,guard->dir_crc,guard->total);
            if(!sc_armed()){sb_title_release(title_d);s->phase=SB_READY;app_redraw();}
            return;
        }
        unsigned target=sb_guard_current(s,title_d);
        const uint8_t *crc=sb_guard_crc(s,title_d);
        if(!t || !guard || !guard->sealed || !sc_title_start(title_d->pack,target,crc,
                guard->refs,guard->dir_crc,guard->total,t,&sb_title_ctx.history)){
            sb_guard_refuse(s,"Title writer unavailable");return;
        }
        /* Let the writer's progress and final result replace Preparing writer. */
        sb_title_ctx.state=ST_NONE;s->copy=1;
        s->phase=SB_READY;app_redraw();return;
    }
    if(s->phase==SB_FAILED){
        /* The USB edge retires the read before the LED receives FA/FB.
         * Refresh only the refusal guidance as transport evidence settles;
         * a fresh Stop never reopens the retired file session. */
        if(s->error==1 || s->error==5 || s->error==7){
            unsigned error=sb_stopped()?7:sb_stop_error();
            if(s->error!=error){s->error=(uint8_t)error;app_redraw();}
        }
        return;
    }
    if(!sb_stopped()){sb_failed(sb_stop_error());return;}
    if(cb_song_recording_busy()){sb_failed(4);return;}
    if(title_d)so_load_poll(s,title_d,sb_guide(title_d));
    if(s->phase==SB_READING){
        if(!sb_job())sb_failed(3);
        return;
    }
    if(s->phase!=SB_WAIT)return;
    if((uint16_t)(plat_ms()-s->wait_at)>=4000u){sb_failed(3);return;}
    /* Never cut another client's read, recall or confirmed write. */
    if(direct.job!=DR_IDLE || direct.kit_pending || direct.wanted || hpf_busy() ||
       ks_saving() || rs_busy()){
        sb_failed(3);return;
    }
    if(direct.quiet || direct.close_pending)return;
    s->phase=SB_READING;
    struct sb_manual_guide *g=sb_guide(sb_deps(s));
    if(title_d && sb_guard_active()){
        direct_begin(sb_title_ctx.state==ST_GUARD_NATIVE?DR_SONG_PROJECT:DR_SONG_PROJECTS);return;
    }
    if(title_d && (sb_title_ctx.state==ST_RECHECK || sb_title_ctx.state==ST_VERIFY_NATIVE)){direct_begin(DR_SONG_PROJECT);return;}
    if(sb_save_mode(g)){direct_begin(sb_save_job(g));return;}
    struct sb_title_list *list=sb_list();
    if(list){
        direct_begin(list->stage==SL_PCM || list->stage==SL_RECHECK?DR_SONG_PCM:(list->stage==SL_PROJECTS || list->stage==SL_PROJECT_RECHECK)?DR_SONG_PROJECTS:list->stage==SL_MARKER?DR_SONG_PCM_READ:DR_SONG_PROJECT);return;
    }
    if(g){direct_begin(g->stage==SG_NATIVE?DR_SONG_PROJECT:g->stage==SG_PCM?DR_SONG_PCM_READ:g->stage==SG_DIRECTORY?DR_SONG_PCM:DR_SONG_GUIDE_SETTINGS);return;}
    if(title_d && sb_title_ctx.state==ST_READING){direct_begin(DR_SONG_PCM_READ);return;}
    direct_begin(s->detail && sb_deps(s)?(sb_deps(s)->check_state==1?DR_SONG_PCM_READ:sb_deps(s)->native_ready?DR_SONG_PCM:DR_SONG_PROJECT):s->kind==2?DR_SONG_PACKS:DR_SONG_PROJECTS);
}
static void sb_native_byte(unsigned pos,uint8_t b){
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    if(s && s->phase==SB_READING && sb_title_ctx.state==ST_GUARD_NATIVE){
        struct song_native_deps *scratch=sb_guard_scratch();
        if(scratch)snd_byte(scratch,pos,b);
        if(!(pos&16383u))app_redraw();return;
    }
    struct sb_title_list *list=sb_list();
    if(list && s && s->phase==SB_READING && list->stage==SL_NATIVE){
        if(pos<sizeof list->header)list->header[pos]=b;
        if(!(pos&16383u))app_redraw();return;
    }
    /* Staging only; USB transport edges retire the lease before any
     * late bytes can publish, and the footer rechecks Stop. */
    if(!s || !d || s->phase!=SB_READING || !s->detail)return;
    if(sb_guide(d)){
        if(pos<sizeof d->header)d->header[pos]=b;
        if(sb_save_mode(sb_guide(d)))nsg_mask_byte(&sb_guide(d)->save,pos,b);
    }
    else if(sb_title_ctx.state!=ST_RECHECK && sb_title_ctx.state!=ST_VERIFY_NATIVE)snd_byte(d,pos,b);
    if(!(pos&16383u))app_redraw();
}
static void sb_pcm_begin(struct sb_state *s,struct song_native_deps *d){
    sb_title_release(d);memset(&sb_title_ctx.history,0,sizeof sb_title_ctx.history);
    sb_check_release(d);sb_scan_release(d);sb_take_release(d);d->take_error=0;d->scan_mode=d->scan_error=0;d->check_state=0;d->focus=0;d->ready=0;d->pcm_count=255;d->pcm_rows=d->pcm_last=0;
    memset(d->listed,0,sizeof d->listed);memset(d->reserved,0,sizeof d->reserved);
    memset(d->names,0,sizeof d->names);
    memset(d->directory_crc,255,sizeof d->directory_crc);d->directory_rows=0;
    s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();
}
static void sb_scan_queue(struct sb_state *s,struct song_native_deps *d,struct song_pcm_scan *scan);
static int sb_save_binding(const struct song_native_deps *d,unsigned project){
    return direct.have_pack && direct.pack==d->pack && direct.known_project && direct.project==project &&
        !direct.parts_parked && sb_stopped();
}
/* Read only complete saved project bytes, not the active kit cache. Maintain
 * a pack-wide exclusion bitset; the existing writer separately rechecks
 * occupied PCM slots and the active pack. No assumption that an absent PCM
 * entry has no references in a different saved project. */
static void sb_guard_wait(struct sb_state *s,unsigned stage){
    sb_title_ctx.state=(uint8_t)stage;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();
}
static void sb_guard_next(struct sb_state *s){
    struct sb_title_guard *guard=sb_guard();
    while(guard->project<64 && !sb_has(guard->projects,guard->project))guard->project++;
    if(guard->project==64){
        sb_guard_release();guard->expected=255;guard->rows=guard->last=0;
        sb_guard_wait(s,ST_GUARD_RELIST);return;
    }
    struct song_native_deps *scratch=sb_guard_scratch();
    if(!scratch){sb_guard_refuse(s,"Track RAM full");return;}
    memset(scratch,0,sizeof *scratch);sb_guard_wait(s,ST_GUARD_NATIVE);
}
static int sb_guard_native_done(struct sb_state *s,struct song_native_deps *d){
    struct sb_title_guard *guard=sb_guard();
    struct song_native_deps *scratch=sb_guard_scratch();
    if(!scratch || !snd_valid(scratch) || scratch->unknown_flips || !sb_save_binding(d,sb_guard_current(s,d)) ||
       (guard->project==d->project && direct_le32(d->native_crc)!=~direct.crc) ||
       (guard->project==sb_guard_current(s,d) && direct_le32(sb_guard_crc(s,d))!=~direct.crc)){
        sb_guard_refuse(s,"Pack project references unverified");return 1;
    }
    for(unsigned i=0;i<8;i++){
        unsigned slot=scratch->base[i];
        if(slot>=128 && slot!=255){sb_guard_refuse(s,"Unsupported sample reference");return 1;}
        if(slot<128)guard->refs[slot/8]|=(uint8_t)(1u<<(slot%8));
    }
    for(unsigned i=0;i<16;i++)guard->refs[i]|=scratch->flips[i];
    guard->checked++;sb_end_read();guard->project++;sb_guard_next(s);return 1;
}
static int sb_save_native_done(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    struct song_native_save_check *v=&g->save;
    unsigned baseline=g->stage==SG_SAVE_BASE_SOURCE;
    if(!sb_save_binding(d,baseline?d->project:v->target) || v->masks!=64u*32u){
        sb_save_refuse(s,g,1);return 1;
    }
    if(baseline || g->stage==SG_SAVE_POST_SOURCE){
        if(direct_le32(d->native_crc)!=~direct.crc){sb_save_refuse(s,g,3);return 1;}
        sb_end_read();
        if(baseline){
            v->old_mask=v->mask;memcpy(v->baseline_masks,v->mask_crc,4);
            g->reported_slot=255;g->queued=0;
            sb_save_stage(s,g,SG_SAVE_READY_PACK);
        }else sb_save_stage(s,g,SG_SAVE_POST_DEST);
        return 1;
    }
    if(g->stage!=SG_SAVE_POST_DEST)return 0;
    if(v->duplicate){
        /* Duplicate: the whole destination file is the source's, byte for byte (CRC32 of all
           of it), and the source was just re-read unchanged. No step edit is asked for. */
        if(direct_le32(d->native_crc)!=~direct.crc || !!v->mask!=!!v->old_mask ||
           memcmp(v->mask_crc,v->baseline_masks,4)){sb_save_refuse(s,g,8);return 1;}
    }else if(!!v->mask==!!v->old_mask || memcmp(v->mask_crc,v->baseline_masks,4)){
        sb_save_refuse(s,g,4);return 1;
    }
    for(unsigned i=0;i<4;i++)g->dest_crc[i]=(uint8_t)(~direct.crc>>(8*i));
    sb_end_read();sb_save_stage(s,g,SG_SAVE_POST_PCM);return 1;
}
static int sb_native_done(void){
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_title_list *list=sb_list();
    if(list && s && s->phase==SB_READING && sb_stopped() && list->stage==SL_NATIVE){
        struct st_observer *o=&list->observer;
        uint8_t crc[4];for(unsigned i=0;i<4;i++)crc[i]=(uint8_t)(~direct.crc>>(8*i));
        if(!memcmp(list->header,"RUSE",4) && direct_le32(list->header+4)==CB_RUSE_PROJECT_SIZE &&
           direct_le32(list->header+8)==1 && st_finish(o,ST_SIZE,s->pack,list->project,crc,sb_label(s)->generation[list->project]) &&
           sb_match(s->query,(const uint8_t *)o->title,o->record.body[7])){
            unsigned rank=s->total++,first=s->page*4u;
            if(rank>=first && rank<first+4u){
                unsigned row=rank-first,len=o->record.body[7];s->id[row]=list->project;
                struct sb_pack_label *label=sb_label(s);
                label->row_pack[row]=s->pack;memcpy(label->title_crc[row],o->record.body+ST_CORE,4);
                /* Retain valid UTF-8 even when the display name exceeds a row.
                 * Filtering above used the complete title, not this prefix. */
                unsigned cut=0;
                while(cut<len){
                    uint32_t cp;unsigned n=song_name_scalar(o->title+cut,len-cut,&cp);
                    if(!n || cut+n>=sizeof s->name[row])break;
                    cut+=n;
                }
                memcpy(s->name[row],o->title,cut);s->name[row][cut]=0;
            }
        }
        sb_end_read();list->project++;sb_list_next(s);return 1;
    }
    if(!s || !d || s->phase!=SB_READING || !s->detail || !sb_stopped() || !snd_valid(d))return 0;
    if(sb_title_ctx.state==ST_GUARD_NATIVE)return sb_guard_native_done(s,d);
    struct sb_manual_guide *g=sb_guide(d);
    if(sb_title_ctx.state==ST_RECHECK || sb_title_ctx.state==ST_VERIFY_NATIVE){
        unsigned writing=sb_title_ctx.state==ST_RECHECK,same=direct_le32(writing?sb_guard_crc(s,d):d->native_crc)==~direct.crc;
        sb_end_read();
        if(writing && (!same || !sb_save_binding(d,sb_guard_current(s,d)))){
            sb_guard_refuse(s,"Saved current project changed");return 1;
        }
        sb_title_ctx.state=same?(writing?ST_WRITE_WAIT:ST_VALID):ST_BAD;
        s->phase=SB_READY;s->wait_at=(uint16_t)plat_ms();app_redraw();return 1;
    }
    if(sb_save_mode(g))return sb_save_native_done(s,d,g);
    if(g){
        if(g->stage!=SG_NATIVE)return 0;
        unsigned same=direct_le32(d->native_crc)==~direct.crc;
        sb_end_read();
        if(same){
            /* Slot CRCs alone miss renames and newly listed archive generations.
             * Preserve the original directory checksum and PCM baseline. */
            d->pcm_count=255;d->pcm_rows=d->pcm_last=0;
            memset(g->directory_crc,255,sizeof g->directory_crc);g->directory_rows=0;
            struct song_take_plan *t=sb_takes(d);if(t)t->present=0;
            g->stage=SG_DIRECTORY;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();return 1;
        }
        sb_scan_release(d);sb_guide_finish(s,g,SG_CHANGED);return 1;
    }
    for(unsigned i=0;i<4;i++)d->native_crc[i]=(uint8_t)(~direct.crc>>(8*i));
    sb_end_read();d->native_ready=1;sb_pcm_begin(s,d);return 1;
}
static void sb_native_begin(struct sb_state *s){
    if(s->cursor>=s->total)return;
    unsigned index=s->cursor%4u;
    if(s->deps_page==HP_NONE)s->deps_page=hp_lease();
    else {sb_check_release(sb_deps(s));sb_scan_release(sb_deps(s));sb_guide_release(sb_deps(s));sb_take_release(sb_deps(s));sb_title_release(sb_deps(s));}
    struct song_native_deps *d=sb_deps(s);
    if(!d){s->error=8;app_redraw();return;}
    s->error=0;memset(d,0,sizeof *d);d->check_page=d->scan_page=d->guide_page=d->take_page=HP_NONE;sb_title_ctx.page=HP_NONE;memset(&sb_title_ctx.history,0,sizeof sb_title_ctx.history);sb_title_ctx.state=ST_NONE;
    d->pack=(uint8_t)sb_row_pack(s,index);d->project=s->id[index];
    s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();sb_poll();
}
/* The observed pre-selection CRC is not a durable song revision.
 * Only guide the owner's switch and re-read the same file after a fresh
 * reported slot and an explicit SEL confirmation. Never send a PC or Save. */
static int sb_guide_settings_done(unsigned pack){
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);struct sb_manual_guide *g=sb_guide(d);
    if(!g || s->phase!=SB_READING || !sb_stopped())return 0;
    if(sb_save_mode(g)){
        unsigned initial=g->stage==SG_SAVE_PACK || g->stage==SG_SAVE_READY_PACK;
        unsigned project=initial?d->project:g->save.target;
        if((!initial && g->stage!=SG_SAVE_POST_PACK && g->stage!=SG_SAVE_FINISH_PACK) ||
           pack!=d->pack || !sb_save_binding(d,project) ||
           (!initial && (g->queued || g->reported_slot!=project))){
            sb_save_refuse(s,g,1);return 1;
        }
        sb_end_read();
        if(g->stage==SG_SAVE_READY_PACK || g->stage==SG_SAVE_FINISH_PACK){
            g->stage=initial?SG_SAVE_WAIT:SG_SAVE_MATCH;s->phase=SB_READY;app_redraw();
        }else sb_save_stage(s,g,initial?SG_SAVE_BASE_DIR:SG_SAVE_POST_DIR);
        return 1;
    }
    if(so_load_settings(s,d,g,pack))return 1;   /* Load on Rhythm: the pack check before the send */
    if(g->stage==SG_PACK){
        g->observed_pack=(uint8_t)pack;g->reported_slot=255;g->queued=g->busy=0;
        g->stage=pack==d->pack?SG_PROJECT:SG_PACK;
        sb_end_read();s->phase=SB_READY;app_redraw();return 1;
    }
    if((g->stage!=SG_RECHECK && g->stage!=SG_FINAL) || pack!=d->pack || g->queued || g->reported_slot!=d->project ||
       !direct.known_project || direct.project!=d->project || direct.parts_parked==PARTS_QUEUED)return 0;
    sb_end_read();
    if(g->stage==SG_FINAL){
        g->stage=g->final_stage;g->final_stage=0;s->phase=SB_READY;app_redraw();return 1;
    }
    g->stage=SG_NATIVE;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();return 1;
}
static void sb_guide_begin(struct song_native_deps *d){
    so_open_forget();
    struct song_pcm_scan *scan=sb_scan(d);
    struct sb_manual_guide initial={.stage=SG_PACK,.observed_pack=255,.reported_slot=255};
    /* Only a complete, all-valid, unskipped preselection scan is a
     * baseline. A partial scan must never look like whole PCM evidence.
     * Keep only its negative receipt before releasing the pooled CRC pages. */
    if(scan && (scan->active || !scan->total || scan->done!=scan->total || scan->ok!=scan->total ||
       scan->missing || scan->reserved || scan->unknown || scan->archive_done!=scan->archive_total ||
       scan->archive_ok!=scan->archive_total)){
        initial.prior_scan_failed=1;
        memcpy(initial.prior_scan_bad,scan->bad,sizeof initial.prior_scan_bad);
        memcpy(initial.prior_scan_archives,scan->archives,sizeof initial.prior_scan_archives);
        sb_scan_release(d);
    }else if(!scan && d->scan_error)initial.prior_scan_failed=1;
    sb_check_release(d);d->scan_mode=d->check_state=0;
    d->guide_page=hp_lease();
    struct sb_manual_guide *g=sb_guide(d);
    if(!g){sb_scan_release(d);d->guide_error=1;app_redraw();return;}
    d->guide_error=0;*g=initial;app_redraw();
}
static void sb_save_begin(struct sb_state *s,struct song_native_deps *d){
    sb_check_release(d);sb_scan_release(d);sb_take_release(d);d->scan_mode=d->check_state=0;
    d->guide_page=hp_lease();struct sb_manual_guide *g=sb_guide(d);
    if(!g){d->guide_error=1;app_redraw();return;}
    d->guide_error=0;memset(g,0,sizeof *g);g->stage=SG_SAVE_ARM;g->reported_slot=255;g->save.target=255;
    s->phase=SB_READY;app_redraw();
}
#include "song-open.h"   /* SEL Open on a clean guide result (#1016) */
static void sb_guide_input(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,uint32_t push,int k3){
    if(k3<0){sb_context_changed();return;}
    if((push&(1u<<B_SEL)) && so_open_from_guide(s,d,g))return;
    if(so_load_input(s,d,g,push))return;   /* SEL Load on Rhythm (#1016) */
    if(so_diff_input(d,g,push))return;
    if(g->stage==SG_SAVE_MATCH && (push&(1u<<B_SAVE))){
        s->copy=1;sc_arm(d->pack,d->project,g->save.target);app_redraw();return;
    }
    if((push&(1u<<B_EDIT)) && g->stage==SG_SAVE_ARM){g->save.duplicate=!g->save.duplicate;app_redraw();return;}
    if(!(push&(1u<<B_SEL)))return;
    if(sb_save_mode(g)){
        unsigned arm=g->stage==SG_SAVE_ARM;
        if(!arm && (g->stage!=SG_SAVE_WAIT || g->queued || g->reported_slot!=g->save.target ||
                    !sb_save_binding(d,g->save.target)))return;
        if(direct.job!=DR_IDLE || direct.kit_pending || direct.wanted || hpf_busy() || ks_saving() || rs_busy()){
            g->busy=1;app_redraw();return;
        }
        g->busy=0;sb_save_stage(s,g,arm?SG_SAVE_PACK:SG_SAVE_POST_PACK);sb_poll();return;
    }
    if(g->stage!=SG_PACK && g->stage!=SG_PROJECT)return;
    if(g->stage==SG_PROJECT && (g->queued || g->reported_slot!=d->project || !direct.known_project ||
       direct.project!=d->project || direct.parts_parked==PARTS_QUEUED))return;
    if(direct.job!=DR_IDLE || direct.kit_pending || direct.wanted || hpf_busy() || ks_saving() || rs_busy()){
        g->busy=1;app_redraw();return;
    }
    g->busy=0;
    if(g->stage==SG_PROJECT)g->stage=SG_RECHECK;
    s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();sb_poll();
}
/* One explicitly selected reference, not an audio load or persistent
 * identity receipt. Keep the directory while the scratch observer runs. */
static struct song_pcm_check *sb_pcm_checker(struct song_native_deps *d){
    struct song_pcm_scan *scan=sb_scan(d);
    if(scan && scan->active)return &scan->checker;
    return !d || d->check_page==HP_NONE?0:(struct song_pcm_check *)track_pcm[d->check_page];
}
static void sb_pcm_read_begin(struct sb_state *s,struct song_native_deps *d){
    unsigned slot=snd_row_slot(d,d->scroll+d->focus);
    if(snd_pcm_state(d,slot)!=2)return;
    sb_check_release(d);d->check_slot=(uint8_t)slot;
    d->check_page=hp_lease();
    struct song_pcm_check *w=sb_pcm_checker(d);
    if(!w){d->check_state=4;app_redraw();return;}
    memset(w,0,sizeof *w);d->check_state=1;
    s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();sb_poll();
}
static void sb_scan_queue(struct sb_state *s,struct song_native_deps *d,struct song_pcm_scan *scan){
    unsigned slot=sps_next(scan);
    struct song_take_plan *t=sb_takes(d);
    scan->take_mode=0;
    if(slot>=128){
        sb_parser_release(scan);
        if(t && !scan->missing && !scan->reserved && !scan->unknown){
            /* A reference may point below the archive slot. Finish the
             * native/archive pass first, then verify the exact bound takes. */
            while(t->next<t->count){
                unsigned candidate=t->refs[t->next][0]-1u;
                if(sb_guide(d)?!!(t->present&(1u<<t->next)):
                   (sps_has(d->listed,candidate) && !sps_has(d->reserved,candidate))){
                    slot=candidate;scan->take_mode=1;break;
                }
                t->next++;t->bad=1;
            }
        }
        if(slot>=128){
            scan->active=0;d->check_state=0;
            struct sb_manual_guide *g=sb_guide(d);
            if(g && g->stage==SG_PCM){sb_guide_finish(s,g,SG_MATCH);return;}
            s->phase=SB_READY;app_redraw();return;
        }
    }
    if(!scan->take_mode && stp_generation(t,slot) && !sb_guide(d)){
        if(scan->parts_parser==HP_NONE)scan->parts_parser=hp_lease();
        if(scan->parts_parser==HP_NONE)t->bad=1;
        else{
            struct hpf_state *f=(struct hpf_state *)track_pcm[scan->parts_parser];
            memset(f,0,sizeof *f);f->phase=HPF_VERIFY;
        }
    }
    d->check_slot=(uint8_t)slot;d->check_state=1;scan->active=1;
    memset(&scan->checker,0,sizeof scan->checker);
    s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();
}
static void sb_scan_begin(struct sb_state *s,struct song_native_deps *d){
    sb_scan_release(d);sb_check_release(d);d->check_state=0;d->scan_error=0;
    d->scan_page=hp_lease();
    struct song_pcm_scan *scan=sb_scan(d);
    if(!scan){d->scan_error=1;app_redraw();return;}
    memset(scan,0,sizeof *scan);scan->parts_parser=HP_NONE;
    struct song_take_plan *t=sb_takes(d);
    if(t){t->count=t->next=t->ok=0;t->bad=t->overflow;}
    scan->crc_page[0]=hp_lease();scan->crc_page[1]=HP_NONE;
    if(scan->crc_page[0]!=HP_NONE)scan->crc_page[1]=hp_lease();
    if(scan->crc_page[1]==HP_NONE){sb_scan_release(d);d->scan_error=1;app_redraw();return;}
    sps_plan(scan,d);
    sb_scan_queue(s,d,scan);sb_poll();
}
static void sb_pcm_read_byte(unsigned pos,uint8_t b){
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_title_list *list=sb_list();
    if(list && s && s->phase==SB_READING && list->stage==SL_MARKER){st_observe(&list->observer,pos,b);return;}
    if(s && d && sb_title_ctx.state==ST_READING && s->phase==SB_READING){
        struct st_observer *t=sb_title(d);if(t)st_observe(t,pos,b);return;
    }
    struct song_pcm_check *w=sb_pcm_checker(d);
    if(!s || !w || s->phase!=SB_READING || d->check_state!=1)return;
    const struct song_pcm_scan *scan=sb_scan(d);
    if(!scan || !scan->active || scan->take_mode || !sps_has(scan->archives,d->check_slot))
        spc_byte(w,pos,direct.declared,b);
    else if(scan->parts_parser!=HP_NONE && stp_generation(sb_takes(d),d->check_slot) && !sb_guide(d))
        hpf_parse_byte((struct hpf_state *)track_pcm[scan->parts_parser],pos,b);
    if(!(pos&16383u))app_redraw();
}
static int sb_pcm_read_done(void){
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_title_list *list=sb_list();
    if(list && s && s->phase==SB_READING && sb_stopped() && list->stage==SL_MARKER){
        /* First check structure/embedded CRC against its own claimed binding;
         * the subsequent complete native read is what verifies that binding. */
        struct st_observer *o=&list->observer;
        unsigned valid=st_finish(o,direct.declared,s->pack,list->project,o->record.body+8,sb_label(s)->generation[list->project]);
        sb_end_read();
        if(valid)sb_list_wait(s,SL_NATIVE);
        else{list->project++;sb_list_next(s);}
        return 1;
    }
    if(s && d && sb_title_ctx.state==ST_READING && s->phase==SB_READING && sb_stopped()){
        struct st_observer *t=sb_title(d);
        /* A structurally intact older title may be offered for explicit
           review. It is never a verified label for different native bytes. */
        unsigned intact=t && st_finish(t,direct.declared,d->pack,d->project,t->record.body+8,sb_title_ctx.history.latest);
        unsigned valid=intact && !memcmp(t->record.body+8,d->native_crc,4);
        if(valid && s->named && memcmp(sb_label(s)->title_crc[s->cursor%4u],t->record.body+ST_CORE,4))valid=0;
        sb_title_ctx.state=valid?ST_VERIFY_NATIVE:ST_BAD;
        sb_end_read();s->phase=sb_title_ctx.state==ST_VERIFY_NATIVE?SB_WAIT:SB_READY;
        s->wait_at=(uint16_t)plat_ms();app_redraw();return 1;
    }
    struct song_pcm_check *w=sb_pcm_checker(d);
    if(!s || !w || s->phase!=SB_READING || d->check_state!=1 || !sb_stopped())return 0;
    unsigned valid=spc_valid(w,direct.declared);
    struct song_pcm_scan *scan=sb_scan(d);
    if(scan && scan->active){
        struct song_take_plan *t=sb_takes(d);
        if(scan->take_mode){
            const uint8_t *r=t->refs[t->next++];
            if(valid && direct.declared==stp_size(r) && ~direct.crc==direct_le32(r+4))t->ok++;
            sb_end_read();sb_scan_queue(s,d,scan);return 1;
        }
        unsigned slot=d->check_slot,archive=sps_has(scan->archives,slot);
        uint8_t *crc=sps_crc(scan,slot);
        struct sb_manual_guide *g=sb_guide(d);
        /* direct-rhythm has already accepted full size/order/transport CRC.
         * Archive reads compare bytes only, not content or WAV validity. */
        if(archive){
            valid=direct.declared>0;
            unsigned gen=stp_generation(t,slot);
            if(gen && !g && scan->parts_parser!=HP_NONE)
                stp_refs(t,(const struct hpf_state *)track_pcm[scan->parts_parser],direct.declared,gen);
        }
        if(g && g->stage==SG_PCM)valid=valid && direct_le32(crc)==~direct.crc;
        else for(unsigned i=0;i<4;i++)crc[i]=(uint8_t)(~direct.crc>>(8*i));
        sps_add(valid?scan->good:scan->bad,slot);
        if(archive){scan->archive_done++;scan->archive_ok+=valid;}
        else{scan->done++;scan->ok+=valid;}
        sb_end_read();sb_scan_queue(s,d,scan);return 1;
    }
    d->check_state=valid?2:3;
    for(unsigned i=0;i<4;i++)d->check_crc[i]=(uint8_t)(~direct.crc>>(8*i));
    sb_check_release(d);sb_end_read();s->phase=SB_READY;app_redraw();return 1;
}
/* Native names have already passed the ASCII wire validator. Count matches
 * across the entire directory independently of the wire row count. */
static unsigned sb_fold(unsigned c){return c>='A' && c<='Z'?c+32u:c;}
static int sb_match(const char *query,const uint8_t *name,unsigned len){
    if(!query[0])return 1;
    for(unsigned i=0;i<len;i++){
        unsigned j=0;
        while(query[j] && i+j<len && sb_fold((uint8_t)query[j])==sb_fold(name[i+j]))j++;
        if(!query[j])return 1;
    }
    return 0;
}
/* Directory CRC is over validated ordered (slot, length, exact name) rows.
 * Include all native references and every recognized Parts/Knobs generation
 * for this project, not unrelated samples or another project's archives.
 * This is locator evidence only; optional K2 All checks archive bytes
 * separately and never interprets them as PCM. */
static int sb_native_ref(const struct song_native_deps *d,unsigned slot){
    if(sb_has(d->flips,slot))return 1;
    for(unsigned i=0;i<8;i++)if(d->base[i]==slot)return 1;
    return 0;
}
static int sb_project_archive(const struct song_native_deps *d,const uint8_t *name,unsigned n){
    if(!lib_state_name(name,n))return 0;
    unsigned skip=0;
    while(skip<n && lib_digit(name[skip]))skip++;
    if(skip && skip<n && name[skip]=='_'){name+=skip+1;n-=skip+1;}
    return n==20 && (lib_ci(name,"CB Parts ",9)||lib_ci(name,"CB Knobs ",9)) &&
        (name[9]-'0')*10u+name[10]-'0'==d->project+1u;
}
static unsigned sb_parts_generation(const uint8_t *name,unsigned n){
    unsigned skip=0;while(skip<n && lib_digit(name[skip]))skip++;
    if(skip && skip<n && name[skip]=='_'){name+=skip+1;n-=skip+1;}
    if(n!=20 || !lib_ci(name,"CB Parts ",9))return 0;
    unsigned gen=0;for(unsigned i=12;i<16;i++)gen=gen*10u+name[i]-'0';
    return gen;
}
static void sb_directory_row(uint8_t *crc,unsigned slot,const uint8_t *name,unsigned n){
    uint32_t value=cb_crc32_byte(direct_le32(crc),(uint8_t)slot);
    value=cb_crc32_byte(value,(uint8_t)n);
    for(unsigned i=0;i<n;i++)value=cb_crc32_byte(value,name[i]);
    for(unsigned i=0;i<4;i++)crc[i]=(uint8_t)(value>>(8*i));
}
static void sb_pcm_directory(struct sb_state *s,const uint8_t *h,unsigned n){
    struct song_native_deps *d=sb_deps(s);
    if(!d || !d->native_ready || !s->detail){sb_failed(9);return;}
    struct sb_manual_guide *g=sb_guide(d);
    if(g && g->stage!=SG_DIRECTORY){sb_failed(11);return;}
    if(n<10 || h[8]!=5 || h[9]!=d->pack)return;
    if(h[7]==11){
        if(n!=12 || d->pcm_count!=255){sb_failed(9);return;}
        unsigned count=h[10]+128u*h[11];
        if(count>128){sb_failed(9);return;}
        d->pcm_count=(uint8_t)count;
    }else if(h[7]==12){
        if(n<=11 || n>sizeof direct.header || d->pcm_count==255 || d->pcm_rows>=d->pcm_count){sb_failed(9);return;}
        unsigned slot=h[10],end=n;
        while(end>11 && !h[end-1])end--;
        if(slot>=128 || (d->pcm_rows && slot<=d->pcm_last) || end==11){sb_failed(9);return;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){sb_failed(9);return;}
        d->pcm_last=(uint8_t)slot;d->pcm_rows++;
        unsigned ref=sb_native_ref(d,slot),archive=sb_project_archive(d,h+11,end-11);
        struct song_take_plan *t=sb_takes(d);
        if(g && t && !lib_state_name(h+11,end-11))
            for(unsigned i=0;i<t->count;i++)if(t->refs[i][0]==slot+1u)t->present|=(uint16_t)(1u<<i);
        if(ref || archive){
            sb_directory_row(g?g->directory_crc:d->directory_crc,slot,h+11,end-11);
            if(g)g->directory_rows++;else d->directory_rows++;
        }
        if(!g){
            unsigned marker=st_locator(slot,h+11,end-11,d->project);
            if(marker)st_add(&sb_title_ctx.history,slot,marker);
            unsigned bit=1u<<(slot%8);
            d->listed[slot/8]|=(uint8_t)bit;
            if(archive || (ref && lib_state_name(h+11,end-11)))d->reserved[slot/8]|=(uint8_t)bit;
            unsigned gen=archive?sb_parts_generation(h+11,end-11):0;
            if(gen){
                if(d->take_page==HP_NONE && !d->take_error){
                    d->take_page=hp_lease();
                    if(d->take_page==HP_NONE)d->take_error=1;
                    else memset(sb_takes(d),0,sizeof(struct song_take_plan));
                }
                t=sb_takes(d);
                if(t)stp_add_parts(t,slot,gen);
            }
            for(unsigned i=0;i<5;i++)if(snd_row_slot(d,d->scroll+i)==slot)
                cb_copy(d->names[i],sizeof d->names[i],h+11,end-11);
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(d->pcm_rows!=d->pcm_count)return;
    sb_end_read();
    if(g){
        int same=g->directory_rows==d->directory_rows && !memcmp(g->directory_crc,d->directory_crc,4);
        struct song_pcm_scan *scan=sb_scan(d);
        if(same && scan){
            memset(scan->good,0,sizeof scan->good);memset(scan->bad,0,sizeof scan->bad);
            scan->done=scan->ok=scan->archive_done=scan->archive_ok=0;
            struct song_take_plan *t=sb_takes(d);if(t)t->next=t->ok=0;
            g->stage=SG_PCM;sb_scan_queue(s,d,scan);return;
        }
        sb_scan_release(d);sb_guide_finish(s,g,same?SG_MATCH:SG_NAMES_CHANGED);return;
    }else{
        d->ready=1;
        /* Incomplete native plans deliberately remain native-only. Do
         * not retain a take locator page that the batch cannot use. */
        unsigned complete=!d->unknown_flips;
        for(unsigned i=0;i<8;i++)if(snd_pcm_state(d,d->base[i])!=2)complete=0;
        for(unsigned slot=0;slot<128;slot++)
            if(sb_native_ref(d,slot) && snd_pcm_state(d,slot)!=2)complete=0;
        if(!complete){sb_take_release(d);d->take_error=0;}
        if(sb_title_ctx.history.count || sb_title_ctx.history.bad){
            if(st_complete(&sb_title_ctx.history) && (sb_title_ctx.page=hp_lease())!=HP_NONE){
                memset(sb_title(d),0,sizeof(struct sb_title_work));sb_title_ctx.state=ST_READING;
                s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();return;
            }
            sb_title_ctx.state=ST_BAD;
        }
    }
    s->phase=SB_READY;app_redraw();
}
static void sb_save_directory(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,const uint8_t *h,unsigned n){
    struct song_native_save_check *v=&g->save;
    unsigned post=g->stage==SG_SAVE_POST_DIR;
    if(n<10 || h[8]!=3 || h[9]!=d->pack)return;
    if(h[7]==11){
        if(n!=12 || v->expected!=255 || h[10]+128u*h[11]>64){sb_save_refuse(s,g,2);return;}
        v->expected=(uint8_t)(h[10]+128u*h[11]);
    }else if(h[7]==12){
        if(n<=11 || n>sizeof direct.header || v->expected==255 || v->rows>=v->expected){sb_save_refuse(s,g,2);return;}
        unsigned slot=h[10],end=n;while(end>11 && !h[end-1])end--;
        if(slot>=64 || (v->rows && slot<=v->last) || end==11 || end-11>48){sb_save_refuse(s,g,2);return;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){sb_save_refuse(s,g,2);return;}
        v->occupied[slot/8]|=(uint8_t)(1u<<(slot%8));v->last=(uint8_t)slot;v->rows++;
        if(!post || slot!=v->target)sb_directory_row(v->dir_crc,slot,h+11,end-11);
    }else return;
    direct.deadline=plat_ms()+4000;
    if(v->expected!=v->rows)return;
    if(!nsg_occupied(v,d->project)){sb_save_refuse(s,g,2);return;}
    if(post){
        if(!nsg_occupied(v,v->target) || v->rows!=v->baseline_rows+1u || memcmp(v->dir_crc,v->baseline_dir,4)){
            sb_save_refuse(s,g,2);return;
        }
    }else{
        unsigned target=0;while(target<64 && nsg_occupied(v,target))target++;
        if(target==64){sb_save_refuse(s,g,5);return;}
        v->target=(uint8_t)target;v->baseline_rows=v->rows;memcpy(v->baseline_dir,v->dir_crc,4);
    }
    sb_end_read();sb_save_stage(s,g,post?SG_SAVE_POST_SOURCE:SG_SAVE_BASE_PCM);
}
/* The first empty native slot is not necessarily a fresh song: a deleted
 * project's Buddy state may still be listed in PCM. Reserve all such slots
 * before showing an owner a pad, then check again after native readback. */
static void sb_save_pcm_directory(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,const uint8_t *h,unsigned n){
    struct song_native_save_check *v=&g->save;
    unsigned post=g->stage==SG_SAVE_POST_PCM;
    if(g->stage!=SG_SAVE_BASE_PCM && !post){sb_save_refuse(s,g,6);return;}
    if(!sb_save_binding(d,post?v->target:d->project)){sb_save_refuse(s,g,1);return;}
    if(n<10 || h[8]!=5 || h[9]!=d->pack)return;
    if(h[7]==11){
        if(n!=12 || v->expected!=255 || h[10]+128u*h[11]>128){sb_save_refuse(s,g,6);return;}
        v->expected=(uint8_t)(h[10]+128u*h[11]);
    }else if(h[7]==12){
        if(n<=11 || n>sizeof direct.header || v->expected==255 || v->rows>=v->expected){sb_save_refuse(s,g,6);return;}
        unsigned slot=h[10],end=n;while(end>11 && !h[end-1])end--;
        if(slot>=128 || (v->rows && slot<=v->last) || end==11){sb_save_refuse(s,g,6);return;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){sb_save_refuse(s,g,6);return;}
        v->last=(uint8_t)slot;v->rows++;
        unsigned p=sc_archive_project(h+11,end-11,1);
        if(p){
            p--;
            if(post && p==v->target){sb_save_refuse(s,g,7);return;}
            if(!post)v->occupied[p/8]|=(uint8_t)(1u<<(p%8));
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(v->expected!=v->rows)return;
    if(!post){
        unsigned target=0;while(target<64 && nsg_occupied(v,target))target++;
        if(target==64){sb_save_refuse(s,g,5);return;}
        v->target=(uint8_t)target;
    }
    sb_end_read();sb_save_stage(s,g,post?SG_SAVE_FINISH_PACK:SG_SAVE_BASE_SOURCE);
}
static void sb_list_pcm_directory(struct sb_state *s,struct sb_title_list *list,const uint8_t *h,unsigned n){
    if(n<10 || h[8]!=5 || h[9]!=s->pack)return;
    if(h[7]==11){
        if(n!=12 || s->expected!=255 || h[10]+128u*h[11]>128){sb_failed(0);return;}
        s->expected=(uint8_t)(h[10]+128u*h[11]);
    }else if(h[7]==12){
        if(n<=11 || n>sizeof direct.header || s->expected==255 || s->rows>=s->expected){sb_failed(0);return;}
        unsigned id=h[10],end=n;
        while(end>11 && !h[end-1])end--;
        if(id>=128 || (s->rows && id<=s->last) || end==11){sb_failed(0);return;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){sb_failed(0);return;}
        s->last=(uint8_t)id;s->rows++;
        sb_directory_row(list->stage==SL_PCM?list->dir_crc:list->again_crc,id,h+11,end-11);
        if(list->stage==SL_PCM)for(unsigned project=0;project<64;project++){
            unsigned match=st_locator(id,h+11,end-11,project);
            if(match){
                list->owner[id]=(uint8_t)(project+1);
                sb_label(s)->generation[id]=(uint8_t)match;
                break;
            }
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(s->rows!=s->expected)return;
    sb_end_read();
    if(list->stage==SL_RECHECK){
        if(memcmp(list->dir_crc,list->again_crc,4)){sb_failed(6);return;}
        list->stage=SL_PROJECT_RECHECK;sb_begin_dir(s,3,s->pack);return;
    }
    unsigned candidates=0;
    uint8_t latest[64]={0};
    for(unsigned project=0;project<64;project++){
        struct st_history history={0};
        for(unsigned slot=0;slot<128;slot++)
            if(list->owner[slot]==project+1)st_add(&history,slot,sb_label(s)->generation[slot]);
        if(history.count && st_complete(&history)){
            list->slot[project]=history.slot;
            latest[project]=history.latest;
            candidates++;
        }
    }
    memcpy(sb_label(s)->generation,latest,sizeof latest);
    if(!candidates){sb_projects_done(s);return;}
    list->stage=SL_PROJECTS;sb_begin_dir(s,3,s->pack);
}
static void sb_guard_directory(struct sb_state *s,struct song_native_deps *d,const uint8_t *h,unsigned n){
    struct sb_title_guard *guard=sb_guard();unsigned again=sb_title_ctx.state==ST_GUARD_RELIST;
    if(!guard || !sb_save_binding(d,sb_guard_current(s,d))){sb_guard_refuse(s,"Project changed during reference check");return;}
    if(n<10 || h[8]!=3 || h[9]!=d->pack)return;
    if(h[7]==11){
        if(n!=12 || guard->expected!=255 || h[10]+128u*h[11]>64){sb_guard_refuse(s,"Invalid project directory");return;}
        guard->expected=(uint8_t)(h[10]+128u*h[11]);
    }else if(h[7]==12){
        if(n<=11 || n>sizeof direct.header || guard->expected==255 || guard->rows>=guard->expected){sb_guard_refuse(s,"Invalid project directory");return;}
        unsigned slot=h[10],end=n;while(end>11 && !h[end-1])end--;
        if(slot>=64 || (guard->rows && slot<=guard->last) || end==11 || end-11>48){sb_guard_refuse(s,"Invalid project directory");return;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){sb_guard_refuse(s,"Invalid project directory");return;}
        uint8_t *map=again?guard->again:guard->projects;
        map[slot/8]|=(uint8_t)(1u<<(slot%8));guard->last=(uint8_t)slot;guard->rows++;
        sb_directory_row(again?guard->again_crc:guard->dir_crc,slot,h+11,end-11);
    }else return;
    direct.deadline=plat_ms()+4000;
    if(guard->expected!=guard->rows)return;
    if(!sb_has(guard->projects,d->project) || !sb_has(guard->projects,sb_guard_current(s,d))){sb_guard_refuse(s,"Required project unlisted");return;}
    sb_end_read();
    if(again){
        if(guard->checked!=guard->total || guard->rows!=guard->total || memcmp(guard->projects,guard->again,8) ||
           memcmp(guard->dir_crc,guard->again_crc,4)){
            sb_guard_refuse(s,"Project directory changed");return;
        }
        guard->sealed=1;sb_guard_wait(s,ST_RECHECK);return;
    }
    guard->total=guard->rows;guard->project=0;sb_guard_next(s);
}
static void sb_directory(const uint8_t *h,unsigned n){
    if(sc.stage==SC_PREWRITE_DIR && direct.job==DR_SONG_PROJECTS){sc_project_directory(h,n);return;}
    struct sb_state *s=sb();
    if(!s || s->phase!=SB_READING || !sb_job())return;
    if(!sb_stopped()){sb_failed(sb_stop_error());return;}
    struct song_native_deps *d=sb_deps(s);struct sb_manual_guide *g=sb_guide(d);
    if(d && sb_guard_active() && direct.job==DR_SONG_PROJECTS){sb_guard_directory(s,d,h,n);return;}
    if(sb_save_mode(g) && direct.job==DR_SONG_PROJECTS){sb_save_directory(s,d,g,h,n);return;}
    if(sb_save_mode(g) && direct.job==DR_SONG_PCM){sb_save_pcm_directory(s,d,g,h,n);return;}
    struct sb_title_list *list=sb_list();
    if(direct.job==DR_SONG_PCM){if(list)sb_list_pcm_directory(s,list,h,n);else sb_pcm_directory(s,h,n);return;}
    unsigned packs=s->kind==2,at=packs?9u:10u,limit=packs?32u:64u;
    if(n<9 || h[8]!=s->kind || (!packs && (n<10 || h[9]!=s->pack)))return;
    if(h[7]==11){
        if(n!=at+(packs?1u:2u) || s->expected!=255){sb_failed(0);return;}
        unsigned total=packs?h[9]:h[10]+128u*h[11];
        if(total>limit){sb_failed(0);return;}
        s->expected=(uint8_t)total;
    }else if(h[7]==12){
        if(n<=at+1 || n>sizeof direct.header || s->expected==255 || s->rows>=s->expected){sb_failed(0);return;}
        unsigned id=h[at],end=n;
        while(end>at+1 && !h[end-1])end--;
        unsigned len=end-at-1;
        if(id>=limit || (s->rows && id<=s->last) || !len || (!packs && len>48)){sb_failed(0);return;}
        for(unsigned i=at+1;i<end;i++)if(h[i]<32 || h[i]>=127){sb_failed(0);return;}
        s->last=(uint8_t)id;
        s->rows++;
        if(packs){
            s->seen[id/8]|=(uint8_t)(1u<<(id%8));
            if(!s->all){
                unsigned preferred=s->pack<32?s->pack:direct.have_pack?direct.pack:255u;
                /* First observed label is the fallback; replace it only with
                 * the exact requested/active slot. Retain no unbounded index. */
                if(s->rows==1 || id==preferred){
                    if(s->label_page==HP_NONE)s->label_page=hp_lease();
                    struct sb_pack_label *label=sb_label(s);
                    if(label){label->id=(uint8_t)id;cb_copy(label->name,sizeof label->name,h+at+1,len);}
                }
            }
        }else if(list){
            sb_directory_row(list->stage==SL_PROJECTS?list->project_crc:list->project_again,id,h+at+1,len);
            if(list->stage==SL_PROJECTS)list->present[id/8]|=(uint8_t)(1u<<(id%8));
        }
        else if(sb_match(s->query,h+at+1,len)){
            unsigned rank=s->total++,first=s->page*4u;
            if(rank>=first && rank<first+4u){
                unsigned index=rank-first;s->id[index]=(uint8_t)id;
                if(s->all)sb_label(s)->row_pack[index]=s->pack;
                cb_copy(s->name[index],sizeof s->name[index],h+at+1,len);
            }
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(s->rows!=s->expected)return;
    sb_end_read();
    if(packs){
        if(s->all && s->verify){
            /* A removed/added pack during the pass invalidates every result.
             * Same-slot media replacement cannot be proven by this protocol. */
            if(memcmp(s->packs,s->seen,sizeof s->packs)){sb_failed(6);return;}
            sb_ready(s);return;
        }
        memcpy(s->packs,s->seen,sizeof s->packs);
        if(s->all){
            if(!s->rows){sb_ready(s);return;}
            sb_start_projects(s,sb_next_pack(s,0));return;
        }
        if(s->pack<32 && !sb_has(s->packs,s->pack)){
            s->pack=255;sb_failed(6);return;
        }
        if(!s->rows){sb_ready(s);return;}
        unsigned pack=s->pack<32 && sb_has(s->packs,s->pack)?s->pack:direct.have_pack && sb_has(s->packs,direct.pack)?direct.pack:0;
        sb_start_projects(s,sb_next_pack(s,pack));
        return;
    }
    if(list){
        if(list->stage==SL_PROJECT_RECHECK){
            if(memcmp(list->project_crc,list->project_again,4)){sb_failed(6);return;}
            sb_projects_done(s);return;
        }
        list->project=0;sb_list_next(s);return;
    }
    sb_projects_done(s);
}
/* Borrow a second pool page only while typing. Pool alignment is two
 * bytes, so copy the existing shared editor through an aligned local value. */
static void sb_filter_begin(struct sb_state *s){
    if((s->filter_page=hp_lease())==HP_NONE){direct_status("Track RAM full");return;}
    struct song_name_editor e={0};unsigned len=0;
    while(s->query[len])len++;
    if(song_name_begin(&e,1,SONG_NAME_SAVE,s->query,len)!=SONG_NAME_OK){sb_filter_release(s);return;}
    s->draft_all=s->all;memcpy(track_pcm[s->filter_page],&e,sizeof e);app_redraw();
}
static int sb_rebind(const struct sb_state *s,const struct song_native_deps *d){
    const struct st_observer *t=sb_title(d);
    return !s->named && sb_title_ctx.state==ST_BAD && t && t->valid &&
        sb_title_ctx.history.latest<128 && memcmp(t->record.body+8,d->native_crc,4);
}
static int sb_title_writable(const struct song_native_deps *d){
    return d->pack && !d->unknown_flips && sb_save_binding(d,d->project) &&
        !cb_song_recording_busy() && sb_title_ctx.history.latest<128;
}
static int sb_can_rename(const struct song_native_deps *d){
    const struct st_observer *t=sb_title(d);
    return sb_title_ctx.state==ST_VALID && t && t->valid && sb_title_writable(d);
}
static int sb_unchanged_name(const struct song_name_editor *e,const struct st_observer *t){
    return e->intent==SONG_NAME_RENAME && t && e->length==t->record.body[7] &&
        !memcmp(e->text,t->record.body+12,e->length);
}
static int sb_can_name_copy(const struct sb_state *s,const struct song_native_deps *d){
    const struct sb_manual_guide *g=sb_guide(d);
    return sb_copy_done(s) && s->phase==SB_READY && sb_title_ctx.state==ST_NONE &&
        g && g->stage==SG_SAVE_MATCH && sc.pack==d->pack && sc.source==d->project &&
        sc.dest==g->save.target && sc.dest!=sc.source && sb_save_binding(d,sc.dest) &&
        !cb_song_recording_busy();
}
static void sb_title_begin(struct sb_state *s,struct song_native_deps *d){
    const int rename=!s->copy && sb_can_rename(d);
    const struct st_observer *old=(rename || (!s->copy && sb_rebind(s,d)))?sb_title(d):0;
    if(s->copy){
        if(!sb_can_name_copy(s,d))return;
        /* This is a first title in a different slot. The guarded writer
           refuses an intervening title even if its bytes are malformed. */
        memset(&sb_title_ctx.history,0,sizeof sb_title_ctx.history);
    }else if(!sb_title_writable(d) || (!old && (sb_title_ctx.history.count || sb_title_ctx.history.bad))){
        direct_status("Title unavailable - inspect active project");return;
    }
    if((s->filter_page=hp_lease())==HP_NONE){direct_status("Track RAM full");return;}
    struct song_name_editor e={0};
    const char *name=old?(const char *)old->record.body+12:"";
    if(song_name_begin(&e,1,rename?SONG_NAME_RENAME:SONG_NAME_SAVE,name,old?old->record.body[7]:0)!=SONG_NAME_OK){
        sb_filter_release(s);return;
    }
    s->title_edit=1;memcpy(track_pcm[s->filter_page],&e,sizeof e);app_redraw();
}
static void sb_guard_begin(struct sb_state *s){
    struct sb_title_guard *guard=sb_guard();
    if(!guard){sb_guard_refuse(s,"Track RAM full");return;}
    memset(guard,0,sizeof *guard);guard->expected=255;
    memset(guard->dir_crc,255,4);memset(guard->again_crc,255,4);
    sb_title_ctx.scratch=hp_lease();
    if(sb_title_ctx.scratch==HP_NONE){sb_guard_refuse(s,"Track RAM full");return;}
    sb_guard_wait(s,ST_GUARD_LIST);sb_poll();
}
static void sb_copy_guard_begin(struct sb_state *s){
    struct song_native_deps *d=sb_deps(s);
    if(!d || !sc_armed() || sb_guard_active() || sb_title_ctx.state==ST_RECHECK || sb_title_ctx.state==ST_WRITE_WAIT)return;
    if(!sc_binding()){sb_guard_refuse(s,"Rhythm project changed");return;}
    sb_title_release(d);sb_title_ctx.page=hp_lease();sb_guard_begin(s);
}
static void sb_title_input(struct sb_state *s,uint32_t push,int sel,int k1,int k2){
    struct song_native_deps *d=sb_deps(s);struct song_name_editor e;
    memcpy(&e,track_pcm[s->filter_page],sizeof e);
    if(!d || !sb_save_binding(d,sb_guard_current(s,d)) || cb_song_recording_busy() || (push&(1u<<B_HOME))){
        sb_filter_release(s);app_redraw();return;
    }
    if(k2)song_name_bank(&e,1,k2);
    if(k1)song_name_cursor(&e,1,k1);
    if(sel)song_name_browse(&e,1,sel);
    if(push&(1u<<B_SEQ))song_name_backspace(&e,1);
    else if(push&(1u<<B_SEL))song_name_insert_selected(&e,1);
    else if(push&(1u<<B_EDIT)){
        /* Copy text only. The RAM proposal carries no saved project binding. */
        if((!e.length || sb_unchanged_name(&e,sb_title(d))) && song_name_valid(song_draft.text,song_draft.length,1)){
            memcpy(e.text,song_draft.text,song_draft.length+1u);
            e.cursor=e.length=song_draft.length;
        }
    }else if((push&(1u<<B_SAVE)) && song_name_valid(e.text,e.length,1)){
        if(e.intent==SONG_NAME_RENAME && (!sb_can_rename(d) || sb_unchanged_name(&e,sb_title(d))))return;
        sb_filter_release(s);
        struct st_observer *t=sb_title(d);
        if(!sb_title_ctx.history.count){
            sb_title_release(d);sb_title_ctx.page=hp_lease();t=sb_title(d);
            if(t)memset(t,0,sizeof *t);
        }
        if(!t){sb_title_ctx.state=ST_BAD;app_redraw();return;}
        /* Keep the prior record intact for the pre-write byte comparison. */
        memcpy(t->title,e.text,e.length+1u);
        sb_guard_begin(s);return;
    }
    if(push || sel || k1 || k2){memcpy(track_pcm[s->filter_page],&e,sizeof e);app_redraw();}
}
static void sb_filter_input(struct sb_state *s,uint32_t push,int sel,int k1,int k2,int k3){
    struct song_name_editor e;memcpy(&e,track_pcm[s->filter_page],sizeof e);
    if(push&(1u<<B_HOME)){sb_filter_release(s);app_redraw();return;}
    if(k3)s->draft_all=(uint8_t)(k3>0);
    if(k2)song_name_bank(&e,1,k2);
    if(k1)song_name_cursor(&e,1,k1);
    if(sel)song_name_browse(&e,1,sel);
    if(push&(1u<<B_SEQ))song_name_backspace(&e,1);
    else if((push&(1u<<B_SEL)) && e.length<SB_QUERY_MAX)song_name_insert_selected(&e,1);
    else if(push&(1u<<B_SAVE)){
        unsigned was_all=s->all,pack=s->pack;
        if(was_all)pack=s->cursor<s->total?sb_row_pack(s,s->cursor%4u):255;
        memcpy(s->query,e.text,e.length+1u);
        s->all=s->draft_all;
        sb_filter_release(s);
        sb_queue(s,was_all || s->all?2:3,pack,0,0);sb_poll();return;
    }
    if(push || sel || k1 || k2 || k3){memcpy(track_pcm[s->filter_page],&e,sizeof e);app_redraw();}
}
/* The shared renderer owns the row/dependency layout. Paint only the
 * header with the bounded name from the completed type-2 directory.
 * Numeric slot/page identity stays in the filter line and each row. */
static void sb_named_header(const struct sb_state *s,const char *right,uint16_t ink){
    const struct sb_pack_label *label=sb_label(s);
    const char *name=s->all?"All packs":label && label->id==s->pack?label->name:0;
    if(!name)return;
    cv_begin(240,18,panel_mix(C_BLACK,ink,22));
    cv_rect(0,17,240,1,panel_mix(C_BLACK,ink,55));
    int x=cv_text(8,0,&FONT_XS,"SONGS",ink);
    cv_rect(x+5,8,2,2,P_TEXT);
    int edge=232-text_w(&FONT_XS,right);
    song_list_text(x+12,0,edge-x-18,&FONT_XS,name,P_TEXT);
    cv_text(edge,0,&FONT_XS,right,P_TEXT);cv_blit(0,0);
}
static void sb_filter_frame(const struct sb_state *s){
    struct song_name_editor e;memcpy(&e,track_pcm[s->filter_page],sizeof e);
    char left[24];panel_value(left,"",(s->title_edit?SONG_NAME_MAX_BYTES:SB_QUERY_MAX)-e.length," bytes left");
    const int rename=s->title_edit && e.intent==SONG_NAME_RENAME;
    const int rebind=s->title_edit && !rename && sb_title_ctx.history.count;
    const int unchanged=rename && sb_unchanged_name(&e,sb_title(sb_deps(s)));
    panel_header("SONGS",s->copy?"Name copy":rename?"Rename":rebind?"Rebind":s->title_edit?"Title":"Search",P_MINT,left);
    if(!s->title_edit)sb_named_header(s,left,P_MINT);
    cv_begin(240,7,C_BLACK);cv_blit(0,18);song_panel_title(&e);
    cv_begin(240,32,C_BLACK);
    cv_text(8,0,&FONT_XS,"K1 Cursor",P_GRAY);
    static const char *const banks[]={"ABC","abc","123","Symbols"};
    cv_text(232-text_w(&FONT_XS,banks[e.bank]),0,&FONT_XS,banks[e.bank],P_SKY);
    cv_text(130,0,&FONT_XS,"K2 Bank",P_GRAY);
    if(rebind || rename || s->copy){
        const struct song_native_deps *d=sb_deps(s);
        char location[36];
        panel_value(location,rebind?"Changed: pack ":"Pack ",d->pack+1u," / slot ");
        cb_number(sb_guard_current(s,d)+1u,location+panel_len(location));
        cv_text(8,16,&FONT_XS,location,rebind?P_WARN:P_MINT);
        if((rename || s->copy) && (unchanged || !e.length) && song_draft.length){
            const char *hint="EDIT Draft";
            cv_text(232-text_w(&FONT_XS,hint),16,&FONT_XS,hint,P_SKY);
        }
    }else if(s->title_edit)cv_text(8,16,&FONT_XS,
        !e.length && song_draft.length?"EDIT Use RAM draft":"Name saved native project",P_MINT);
    else{
        cv_text(8,16,&FONT_XS,"K3 Scope",P_GRAY);
        cv_text(78,16,&FONT_XS,s->draft_all?"All packs":"This pack",P_MINT);
    }
    cv_blit(0,63);
    cv_begin(240,42,C_BLACK);unsigned count=song_name_count(e.bank);
    for(int i=-3;i<=3;i++){
        int x=120+i*32;char glyph[]={song_name_chars(e.bank)[song_name_wrap(e.choice,i,count)],0};
        uint16_t ink=i?P_TEXT:C_BLACK;
        cv_rect(x-15,0,30,42,i?P_STAGE:P_MINT);
        if(*glyph==' ')cv_rect(x-7,26,14,2,ink);
        else cv_text(x-text_w(&FONT_M,glyph)/2,7,&FONT_M,glyph,ink);
    }
    cv_blit(0,95);cv_begin(240,34,C_BLACK);
    cv_text(8,8,&FONT_XS,"SELECT Browse",P_GRAY);cv_text(165,8,&FONT_XS,"SEL Insert",P_MINT);
    cv_blit(0,137);cv_begin(240,35,C_BLACK);cv_rect(8,2,224,1,P_RULE);
    cv_text(8,11,&FONT_XS,"SEQ Backspace",P_TEXT);cv_text(158,11,&FONT_XS,"HOME Cancel",P_TEXT);
    cv_blit(0,171);cv_begin(240,34,C_BLACK);
    unsigned valid=!s->title_edit || (!unchanged && song_name_valid(e.text,e.length,1));
    cv_rect(8,0,224,28,valid?P_MINT:P_STAGE);
    const char *save=e.length?"SAVE Apply filter":"SAVE All names";
    if(s->title_edit){
        if(unchanged)save="Name unchanged";
        else if(!valid)save="Enter a name";
        else save=rename?"SAVE Rename":rebind?"SAVE Rebind title":"SAVE Write title";
    }
    cv_text(120-text_w(&FONT_B,save)/2,4,&FONT_B,save,valid?C_BLACK:P_GRAY);cv_blit(0,206);
}
static int sb_input(uint32_t buttons,uint32_t push,int sel,int k1,int k2){
    const unsigned chord=(1u<<B_HOME)|(1u<<B_SEQ);
    struct sb_state *s=sb();
    if(!s){
        if(buttons!=chord || !(push&(1u<<B_SEQ)) || cb_song_owns_input())return 0;
        if(live_packs_overlay || cb_module_view || mixer_open || vz_is_open() || t2_pick_phase ||
           cb_track_fx || cb_arp_is_open() || cb_song_recording_busy() || rs_picking() || rs_busy() ||
           cb_loading || cb_preview_frames || cb_editor_frames){
            direct_status("Finish current view first");return 1;
        }
        if((sb_page=hp_lease())==HP_NONE){direct_status("Track RAM full");return 1;}
        s=sb();memset(s,0,sizeof *s);s->filter_page=s->label_page=s->deps_page=HP_NONE;
        sb_queue(s,2,255,0,0);sb_poll();return 1;
    }
    int k3=plat_enc(EN_K3),k4=plat_enc(EN_K4);
    if(s->phase==SB_CLOSING){if(!buttons)sb_release();return 1;}
    if(s->filter_page!=HP_NONE){if(s->title_edit)sb_title_input(s,push,sel,k1,k2);else sb_filter_input(s,push,sel,k1,k2,k3);return 1;}
    if(push&(1u<<B_HOME)){sb_context_changed();return 1;}
    if(push&(1u<<B_SEQ)){
        if(s->joined || s->copy){sb_context_changed();return 1;}
        if(s->detail && sb_guide(sb_deps(s)))sb_context_changed();
        else if(s->detail){
            sb_end_read();sb_deps_release(s);
            if(s->named)sb_queue(s,s->all?2:3,s->pack,s->page,s->cursor);
            else{s->detail=0;s->phase=SB_READY;app_redraw();}
        }
        else sb_context_changed();
        return 1;
    }
    if(s->copy){
        if(push&(1u<<B_SEL))sb_copy_guard_begin(s);
        else if(k4<0 && sb_copy_done(s))sb_title_begin(s,sb_deps(s));
        return 1;
    }
    if(s->joined)return 1;
    if(s->phase==SB_FAILED){
        if(push&(1u<<B_SEL)){sb_queue(s,2,s->pack,0,0);sb_poll();}
        return 1;
    }
    if(k3<0 && sb_guide_active()){sb_context_changed();return 1;}
    if(s->phase!=SB_READY || (sb_deps(s) && sb_title_ctx.state==ST_WRITE_WAIT))return 1;
    if(s->detail){
        /* Read-only inspection, not the SEL/Open command. */
        if(sb_guide(sb_deps(s)))sb_guide_input(s,sb_deps(s),sb_guide(sb_deps(s)),push,k3);
        else if(push&(1u<<B_EDIT))sb_native_begin(s);
        else if(sb_deps(s) && sb_deps(s)->ready){
            struct song_native_deps *d=sb_deps(s);
            unsigned count=snd_count(d);
            if(s->named && sb_title_ctx.state!=ST_VALID){direct_status("Saved title changed - inspect again");return 1;}
            if((push&(1u<<B_SAVE)) && !d->scan_mode){
                s->joined=1;bs_native.valid=1;bs_native.crc=direct_le32(d->native_crc);
                hpf_join_save(d->pack,d->project);app_redraw();
            }else if(k4<0 && !d->scan_mode)sb_title_begin(s,d);
            else if(k4>0)sb_save_begin(s,d);
            else if(k3>0)sb_guide_begin(d);
            else if(k2){
                if(k2<0){sb_scan_release(d);d->scan_mode=d->scan_error=0;d->check_state=0;}
                else d->scan_mode=1;
                app_redraw();
            }else if(d->scan_mode){
                struct song_pcm_scan *scan=sb_scan(d);
                if(push&(1u<<B_SEL))sb_scan_begin(s,d);
                else if(scan && sel){
                    scan->scroll=(uint8_t)cb_bound((int)scan->scroll+(sel<-128?-128:sel>128?128:sel),count>5?count-5:0);
                    scan->focus=0;app_redraw();
                }else if(scan && k1){scan->focus=(uint8_t)cb_bound((int)scan->focus+(k1<-5?-5:k1>5?5:k1),4);app_redraw();}
            }else if(sel){
                unsigned scroll=cb_bound((int)d->scroll+(sel<-128?-128:sel>128?128:sel),count>5?count-5:0);
                if(scroll!=d->scroll){d->scroll=(uint8_t)scroll;sb_pcm_begin(s,d);sb_poll();}
            }else if(k1){d->focus=(uint8_t)cb_bound((int)d->focus+(k1<-5?-5:k1>5?5:k1),4);app_redraw();}
            else if(push&(1u<<B_SEL))sb_pcm_read_begin(s,d);
        }
        return 1;
    }
    if((push&(1u<<B_EDIT)) && (s->kind==3 || s->all)){sb_filter_begin(s);return 1;}
    if(k2 && (s->kind==3 || s->all) && s->named!=(k2>0)){
        s->named=(uint8_t)(k2>0);sb_queue(s,s->all?2:3,s->pack,0,0);sb_poll();return 1;
    }
    if(k1 && s->kind==3 && !s->all){
        int current=s->pack,dir=k1>0?1:-1;
        /* Bound a batched turn to real observed pack slots, never guesses. */
        unsigned steps=(unsigned)(k1>32 || k1<-32?32:k1>0?k1:-k1);
        while(steps--){
            int next=current+dir;
            while(next>=0 && next<32 && !sb_has(s->packs,(unsigned)next))next+=dir;
            if(next<0 || next>=32)break;
            current=next;
        }
        if(current!=s->pack){sb_queue(s,2,(unsigned)current,0,0);sb_poll();}
        return 1;
    }
    if(sel && s->total){
        int cursor=cb_bound((int)s->cursor+(sel<-64?-64:sel>64?64:sel),s->total-1);
        if((unsigned)cursor/4u!=s->page){sb_queue(s,3,s->pack,(unsigned)cursor/4u,(unsigned)cursor);sb_poll();}
        else if(cursor!=s->cursor){s->cursor=(uint16_t)cursor;app_redraw();}
    }else if((push&(1u<<B_SEL)) && s->total){s->detail=1;s->error=0;app_redraw();}
    else if((push&(1u<<B_SEL)) && !s->total){sb_queue(s,2,s->pack,0,0);sb_poll();}
    return 1;
}
/* Use the existing detail renderer for title/binding and explicitly label
 * the observed references and, optionally, one read-checked WAV. */
static void sb_native_row(const struct sb_state *s,struct song_list_row *row){
    unsigned at=s->cursor%4u;
    const struct song_native_deps *d=sb_deps(s);const struct st_observer *t=sb_title(d);
    *row=(struct song_list_row){d && sb_title_ctx.state==ST_VALID && t && t->valid?t->title:s->named && d && sb_title_ctx.state!=ST_VALID?"Title needs recheck":s->name[at],sb_row_pack(s,at),s->id[at]+1,SONG_UNVERIFIED,0,0};
}
static void sb_scan_crc_label(char *label,const uint8_t *crc){
    static const char hex[]="0123456789ABCDEF";
    memcpy(label,"CRC ",4);
    for(unsigned i=0;i<4;i++){unsigned b=crc[3-i];label[4+i*2]=hex[b>>4];label[5+i*2]=hex[b&15];}
    label[12]=0;
}
static void sb_scan_detail(const struct song_native_deps *d){
    const struct song_pcm_scan *scan=sb_scan(d);
    cv_begin(240,20,P_STAGE);
    char summary[28];
    if(scan){
        panel_value(summary,scan->active?"Read ":"WAV OK ",scan->active?scan->done:scan->ok,"/");
        cb_number(scan->total,summary+panel_len(summary));
    }else memcpy(summary,"Check all PCM",14);
    cv_text(10,1,&FONT_XS,summary,P_MINT);
    char archive_summary[28];
    const char *right="Revision unknown";
    if(scan && scan->archive_total){
        panel_value(archive_summary,scan->active?"Arc read ":"Arc CRC ",scan->active?scan->archive_done:scan->archive_ok,"/");
        cb_number(scan->archive_total,archive_summary+panel_len(archive_summary));right=archive_summary;
    }
    cv_text(230-text_w(&FONT_XS,right),1,&FONT_XS,right,P_GRAY);cv_blit(0,68);
    for(unsigned i=0;i<5;i++){
        cv_begin(240,24,C_BLACK);
        if(!scan || scan->active){
            if(i==1 && scan && scan->active){
                char msg[32];panel_value(msg,scan->take_mode?"Reading take ":sps_has(scan->archives,d->check_slot)?"Reading archive ":"Reading PCM ",d->check_slot,"");
                cv_text(15,3,&FONT_S,msg,P_SKY);
            }
            if(i==2)cv_text(15,3,&FONT_S,scan?"Read-only file checks":d->scan_error?"Track RAM full":"SEL to check all",scan?P_GRAY:P_TEXT);
            if(i==3 && !scan)cv_text(15,3,&FONT_XS,"No playback or load",P_GRAY);
        }else{
            unsigned index=scan->scroll+i,slot=snd_row_slot(d,index);
            if(index<snd_count(d)){
                char name[36];const char *state="Unsupported";
                unsigned pcm=snd_pcm_state(d,slot);
                if(index<8){
                    panel_value(name,"T",index+1,": ");
                    unsigned n=panel_len(name);
                    if(slot==255){memcpy(name+n,"Empty/unobserved",17);state="Unverified";}
                    else panel_value(name+n,"PCM ",slot,"");
                }else if(slot<128)panel_value(name,"Flip PCM ",slot,"");
                else panel_value(name,"Unknown flips ",d->unknown_flips,"");
                int good=pcm==2 && sps_has(scan->good,slot);
                if(pcm==1)state="Missing";else if(pcm==3)state="Reserved name";
                else if(pcm==2)state=good?"WAV CRC OK":"Bad WAV";
                int x=231-text_w(&FONT_XS,state);
                uint16_t ink=good?P_MINT:P_WARN;
                if(i==scan->focus)cv_rect(5,1,2,22,P_MINT);
                cv_rect(9,5,4,4,ink);song_list_text(19,0,x-24,&FONT_XS,name,P_TEXT);cv_text(x,0,&FONT_XS,state,ink);
                if(pcm==2){char crc[13];sb_scan_crc_label(crc,sps_crc(scan,slot));cv_text(19,12,&FONT_XS,crc,P_GRAY);}
            }
        }
        cv_blit(0,88+i*24);
    }
    /* No result rows while a partial attempt is active. On completion, show
     * the skip count separately so OK/total cannot imply full dependency proof. */
    char footer[36];
    if(scan && !scan->active){
        const struct song_take_plan *t=sb_takes(d);
        if(d->take_error || (t && (t->bad || scan->missing || scan->reserved || scan->unknown)))memcpy(footer,"Take refs unverified",21);
        else if(t && t->count){panel_value(footer,"Takes OK ",t->ok,"/");cb_number(t->count,footer+panel_len(footer));}
        else panel_value(footer,"Skip ",scan->missing+scan->reserved,scan->unknown?" + unknown":"");
    }else memcpy(footer,scan?"SEQ Cancel":"SEL Check all",scan?11:14);
    song_list_footer(footer,"Open blocked",P_WARN);
}
/* Stock Rhythm Packs: internal memory occupies the first grid position,
 * SD folder 00 is the second. Native project slots 0..63 span two pages.
 * Highlight the requested position in mint, NOT the hardware's live white
 * selection indicator; this is a map, not a mirror of actual LEDs. */
static unsigned sb_guide_project_page(unsigned project){return project/32u+1u;}
static void sb_guide_locator(const struct song_native_deps *d,unsigned pack){
    unsigned slot=pack?d->pack:d->project%32u;
    cv_begin(240,48,C_BLACK);
    for(unsigned i=0;i<32;i++)
        cv_rect(12+(i%8)*12,2+(i/8)*11,10,9,i==slot?P_MINT:P_STAGE);
    char line[30];panel_value(line,"Target pad ",slot+1u,"");
    cv_text(116,0,&FONT_XS,line,P_MINT);
    panel_value(line,"Row ",slot/8u+1u," Col ");cb_number(slot%8u+1u,line+panel_len(line));
    cv_text(116,15,&FONT_XS,line,P_TEXT);
    if(pack){
        if(!d->pack)memcpy(line,"Internal pack",14);
        else{
            unsigned folder=d->pack-1u;memcpy(line,"SD folder 00",13);
            line[10]=(char)('0'+folder/10u);line[11]=(char)('0'+folder%10u);
        }
    }else panel_value(line,"Projects page ",sb_guide_project_page(d->project),"");
    cv_text(116,30,&FONT_XS,line,P_GRAY);
    cv_blit(0,136);
}
static void sb_guide_physical(const struct song_native_deps *d,const struct sb_manual_guide *g){
    unsigned pack=g->stage==SG_PACK,reported=g->reported_slot!=255 && g->reported_slot==d->project && !g->queued;
    cv_begin(240,24,C_BLACK);
    cv_text(12,3,&FONT_XS,pack?"Preserve edits; stop Rhythm":"Rhythm PROJECTS (stopped)",P_TEXT);cv_blit(0,88);
    cv_begin(240,24,C_BLACK);
    char line[36];
    if(pack)cv_text(12,3,&FONT_XS,"Rhythm SHIFT + PROJECTS",P_TEXT);
    else{
        panel_value(line,"UP/DOWN: page ",sb_guide_project_page(d->project),"; tap target");
        cv_text(12,3,&FONT_XS,line,P_TEXT);
    }
    cv_blit(0,112);
    sb_guide_locator(d,pack);
    cv_begin(240,24,C_BLACK);
    const char *first,*second;
    uint16_t ink=P_TEXT;
    if(pack){
        first="Not white: tap, PLAY in Packs";
        second=g->busy?"Busy - SEL retry":!d->pack?"White/no SD internal: FM-1 SEL":"Steady white: skip PLAY; FM-1 SEL";
    }else{
        first="No Shift or PLAY in Projects";
        if(g->busy)second="Busy - SEL retry";
        else if(so_load_line(&ink))second=so_load_line(&ink);
        else if(g->queued){second="Queued: wait, do not confirm";ink=P_WARN;}
        else if(g->reported_slot==255)second="Or SEL: FM-1 loads it";
        else{
            panel_value(line,"Reported ",g->reported_slot+1u,reported?": check steady white":": wrong project");
            second=line;ink=reported?P_MINT:P_WARN;
        }
    }
    cv_text(12,0,&FONT_XS,first,P_TEXT);cv_text(12,12,&FONT_XS,second,ink);cv_blit(0,184);
    const char *load=pack || (reported && !so_open.load)?0:so_load_footer(d,g);
    song_list_footer(pack?"SEL Check pack":load?load:reported?"SEL Confirm":"Await selection","Open blocked",P_WARN);
}
static void sb_save_detail(const struct sb_state *s,const struct song_native_deps *d,const struct sb_manual_guide *g){
    const struct song_native_save_check *v=&g->save;
    sb_named_header(s,"SEQ Exit",P_LILAC);
    cv_begin(240,20,P_STAGE);cv_text(10,1,&FONT_XS,v->duplicate?"Native Duplicate check":"Native Save As check",P_MINT);
    cv_text(230-text_w(&FONT_XS,"Read only"),1,&FONT_XS,"Read only",P_WARN);cv_blit(0,68);
    char line[36];const char *footer="SEQ Exit";
    for(unsigned i=0;i<5;i++){
        cv_begin(240,24,C_BLACK);const char *msg=0;uint16_t ink=P_TEXT;
        if(g->stage==SG_SAVE_ARM){
            if(i==0)msg="Backed-up disposable pack only";
            if(i==1){panel_value(line,"Pack ",d->pack+1u," / source ");cb_number(d->project+1u,line+panel_len(line));msg=line;}
            if(i==2)msg="Exit Grid via Projects, not SAVE";
            if(i==3)msg=v->duplicate?"EDIT: Save As (with a step edit)":"EDIT: Duplicate (no edits)";
            if(i==4)msg=g->busy?"Rhythm busy - SEL retry":"SEL if safe and source selected";
            footer=g->busy?"SEL Retry":"SEL Begin";
        }else if(g->stage==SG_SAVE_WAIT){
            if(g->reported_slot==v->target && !g->queued){
                if(i==0){msg="Destination notice received";ink=P_MINT;}
                if(i==1)msg="Do not press SAVE again";
                if(i==2)msg="Check native project is stopped";
                if(i==3)msg=g->busy?"Rhythm busy - SEL retry":"SEL reads source and destination";
                footer=g->busy?"SEL Retry":"SEL Verify";
            }else if(g->queued){
                if(i==0){msg="Queued: await applied notice";ink=P_WARN;}
                if(i==1)msg="Do not press SAVE again";
            }else if(i==0)msg=v->duplicate?"Keep the source unedited":v->old_mask?"Native T1 P1 Step 4: remove":"Native T1 P1 Step 4: add hit";
            else if(i==1)msg="Native Projects: SAVE once";
            else if(i==2){
                panel_value(line,"Page ",v->target/32u+1u,", pad ");cb_number(v->target%32u+1u,line+panel_len(line));msg=line;ink=P_MINT;
            }
            else if(i==3)msg="Tap only if still empty/dark";
            else if(i==4)msg="No notice? Reselect, not SAVE";
            if(g->reported_slot!=v->target || g->queued)footer="SEQ Cancel";
        }else if(g->stage==SG_SAVE_MATCH){
            if(i==0){msg="Destination bytes checked";ink=P_MINT;}
            if(i==1)msg=v->duplicate?"Exact copy of the source":"Expected step toggled";
            if(i==2)msg=v->duplicate?"Whole file CRC matches":"Other step masks CRC match";
            if(i==3)msg="Source file CRC unchanged";
            if(i==4)msg="SAVE: separate Buddy copy";
            footer="SAVE Buddy copy";
        }else if(g->stage==SG_SAVE_REFUSED){
            if(i==0){msg="Native save not verified";ink=P_WARN;}
            if(i==1)msg=v->reason==1?"Wrong pack or project":v->reason==2?"Project directory differs":v->reason==3?"Source file changed":v->reason==4?"Expected mask check differs":v->reason==6?"PCM directory unverified":v->reason==7?"Target has Buddy files":v->reason==8?"Not an exact copy":"No clean project slot";
            if(i==3)msg="No writes sent by FM-1";
        }else{
            if(i==0)msg=g->stage==SG_SAVE_PACK || g->stage==SG_SAVE_POST_PACK || g->stage==SG_SAVE_READY_PACK || g->stage==SG_SAVE_FINISH_PACK?"Checking active pack":
                g->stage==SG_SAVE_BASE_DIR || g->stage==SG_SAVE_POST_DIR?"Checking native directory":
                g->stage==SG_SAVE_BASE_PCM || g->stage==SG_SAVE_POST_PCM?"Checking orphan song files":"Reading native file bytes";
            if(i==2)msg="No writes sent by FM-1";
            footer="SEQ Cancel";
        }
        if(msg)cv_text(12,3,&FONT_XS,msg,ink);
        cv_blit(0,88+i*24);
    }
    song_list_footer(footer,"Whole song unknown",P_WARN);
}
static void sb_guide_detail(const struct sb_state *s,const struct song_native_deps *d,const struct sb_manual_guide *g){
    if(sb_save_mode(g)){sb_save_detail(s,d,g);return;}
    sb_named_header(s,"SEQ Exit",P_LILAC);
    cv_begin(240,20,P_STAGE);cv_text(10,1,&FONT_XS,"Manual Rhythm selection",P_MINT);
    char observed[20];const char *right="Unverified";
    if(g->stage==SG_PACK && g->observed_pack!=255){
        panel_value(observed,"Saw pack ",g->observed_pack+1u,"");right=observed;
    }
    cv_text(230-text_w(&FONT_XS,right),1,&FONT_XS,right,P_WARN);cv_blit(0,68);
    if(s->phase==SB_READY && (g->stage==SG_PACK || g->stage==SG_PROJECT)){sb_guide_physical(d,g);return;}
    if(s->phase==SB_READY && so_diff_draw((struct song_native_deps *)d,g))return;   /* song-open.h: What differs */
    const char *footer="SEL Check pack";
    const struct song_pcm_scan *scan=sb_scan(d);
    for(unsigned i=0;i<5;i++){
        cv_begin(240,24,C_BLACK);
        const char *msg=0;uint16_t ink=P_TEXT;char progress[32];
        if(s->phase!=SB_READY){
            if(i==1)msg=g->stage==SG_PCM?(scan && scan->archive_total?"Rechecking song files":"Rechecking native PCM"):g->stage==SG_NATIVE?"Re-reading saved project":g->stage==SG_DIRECTORY?"Rechecking file names":g->stage==SG_FINAL?"Checking active pack":"Reading live pack";
            if(i==2 && g->stage==SG_PCM && scan){
                const struct song_take_plan *t=sb_takes(d);
                panel_value(progress,"Checked ",scan->done+scan->archive_done+(t?t->next:0)," / ");
                cb_number(scan->total+scan->archive_total+(t?t->count:0),progress+panel_len(progress));msg=progress;
            }else if(i==2)msg="No selection sent";
            footer="SEQ Cancel";
        }else if(g->stage==SG_MATCH || g->stage==SG_CHANGED || g->stage==SG_NAMES_CHANGED){
            if(i==0)msg="Owner confirmed";
            if(i==1)msg="Reported pack / slot match";
            if(i==2){msg=g->stage==SG_CHANGED?"Saved file CRC changed":"Saved file CRC matches";ink=g->stage==SG_CHANGED?P_WARN:P_MINT;}
            if(i==3){
                if(scan && g->stage==SG_MATCH){
                    unsigned pcm=scan->ok==scan->total,archives=scan->archive_ok==scan->archive_total;
                    msg=scan->archive_total?(pcm?(archives?"PCM + archive CRCs match":"Archive CRCs differ"):(archives?"Native PCM differs":"PCM / archives differ")):
                        (pcm?"Native PCM CRCs match":"Native PCM differs");
                    const struct song_take_plan *t=sb_takes(d);
                    if(d->take_error || (t && (t->bad || t->next!=t->count))) {msg="Take refs unverified";ink=P_WARN;}
                    else if(t && t->ok!=t->count){msg="Take CRC / size differs";ink=P_WARN;}
                    else if(t && t->count && pcm && archives){msg="PCM / archives / takes match";ink=P_MINT;}
                    else ink=pcm && archives?P_MINT:P_WARN;
                }
                else if(g->stage==SG_NAMES_CHANGED){msg="Song file names differ";ink=P_WARN;}
                else msg=g->stage==SG_MATCH?"File name CRCs match":"Applied revision unknown";
            }
            if(i==4)msg=scan && g->stage==SG_MATCH?"Applied / restore unverified":"Whole restore unverified";
            footer="SEQ Exit";
        }
        if(msg)cv_text(12,3,&FONT_XS,msg,ink);
        cv_blit(0,88+i*24);
    }
    so_guide_footer(s,(struct song_native_deps *)d,g,footer);   /* song-open.h */
}
static void sb_native_detail(const struct sb_state *s){
    struct song_list_row row;sb_native_row(s,&row);
    if(s->copy && (sc.title || sb_copy_done(s))){
        row.name=sc.title?"Title destination":"Buddy copy destination";
        row.pack_slot=sc.pack;row.project_slot=sc.dest+1;
    }
    song_detail_draw(&row,0,0,0,0);sb_named_header(s,"SEQ  Back",P_LILAC);
    const struct song_native_deps *d=sb_deps(s);
    if(!d){song_list_footer(s->error==8?"Track RAM full":"EDIT Inspect","Open blocked",P_WARN);return;}
    const struct sb_title_guard *title_guard=sb_guard();
    if(sb_title_ctx.state==ST_BAD && title_guard && title_guard->refused){
        sb_named_header(s,"Title refused",P_LILAC);
        for(unsigned i=0;i<5;i++){
            cv_begin(240,24,C_BLACK);
            const char *msg=i==0?"Title not saved":i==1?direct.status:i==2?"No title write opened":i==4?(s->copy?"SEQ Exit":"EDIT Inspect to retry"):0;
            if(msg)song_list_text(10,3,220,&FONT_XS,msg,i==0?P_WARN:P_TEXT);
            cv_blit(0,88+i*24);
        }
        song_list_footer(s->copy?"SEQ Exit":"SEQ Back",s->copy?"Copy kept":"EDIT Inspect",P_WARN);return;
    }
    if(sb_guard_active() || sb_title_ctx.state==ST_RECHECK || sb_title_ctx.state==ST_WRITE_WAIT){
        const struct sb_title_guard *guard=title_guard;
        sb_named_header(s,sc_armed()?"Copy safety":"Title safety",P_LILAC);
        for(unsigned i=0;i<5;i++){
            cv_begin(240,24,C_BLACK);
            char progress[32];
            const char *msg=i==0?"Checking pack sample refs":i==1?
                (sb_title_ctx.state==ST_GUARD_LIST?"List saved projects":sb_title_ctx.state==ST_GUARD_RELIST?"Recheck project list":sb_title_ctx.state==ST_RECHECK?"Recheck current project":sb_title_ctx.state==ST_WRITE_WAIT?"Preparing writer":0):
                i==3?(sb_copy_done(s)?"No title written yet":"No files changed yet"):i==4?"SEQ Exit":0;
            if(i==2 && guard && sb_title_ctx.state==ST_GUARD_NATIVE){
                panel_value(progress,"Projects ",guard->checked," / ");cb_number(guard->total,progress+panel_len(progress));msg=progress;
            }
            if(msg)song_list_text(10,3,220,&FONT_XS,msg,P_TEXT);
            cv_blit(0,88+i*24);
        }
        song_list_footer("SEQ Cancel","Checking references",P_WARN);return;
    }
    if(s->copy){
        const int name_copy=sb_can_name_copy(s,d);
        sb_named_header(s,sc.title?"Song title":"Buddy copy",P_LILAC);
        char route[32];panel_value(route,"Source ",sc.source+1u," to ");cb_number(sc.dest+1u,route+panel_len(route));
        for(unsigned i=0;i<5;i++){
            cv_begin(240,24,C_BLACK);
            const struct st_observer *t=sb_title(d);
            const char *msg=sc.title?(i==0 && t?t->title:i==1?direct.status:i==2?"Saved native bytes only":i==3?"Not a whole-song save":i==4?"SEQ Exit":0):
                i==0?route:i==1?direct.status:i==2?"Never overwrites source files":
                i==3?"Same-pack take refs shared":i==4?(sc.stage==SC_ARM?"SEL Confirm copy":name_copy?"K4 left Name copy":"SEQ Exit / stop pending"):0;
            if(msg)song_list_text(10,3,220,&FONT_XS,msg,sc.stage==SC_DONE?P_MINT:P_TEXT);
            cv_blit(0,88+i*24);
        }
        song_list_footer(sc.stage==SC_ARM?"SEL Copy":"SEQ Exit",sc.title?"Title only":"Native separate",P_WARN);return;
    }
    if(sb_guide(d)){sb_guide_detail(s,d,sb_guide(d));return;}
    if(s->joined){
        sb_named_header(s,"Buddy SAVE",P_LILAC);
        for(unsigned i=0;i<5;i++){
            cv_begin(240,24,C_BLACK);
            const char *msg=i==0?"Parts + Knobs":i==1?direct.status:i==2?"Native project not saved":i==3?"Assigned takes require proof":i==4?"SEQ Exit / stop pending":0;
            if(msg)song_list_text(10,3,220,&FONT_XS,msg,bs_join_state==BS_DONE?P_MINT:P_TEXT);
            cv_blit(0,88+i*24);
        }
        song_list_footer("Buddy SAVE only","Native separate",P_WARN);return;
    }
    if(d->ready)sb_named_header(s,d->guide_error?"Track RAM full":d->scan_mode?"K2 Single / K3":"K2 All K3 Guide K4 Check",P_LILAC);
    if(d->scan_mode){sb_scan_detail(d);return;}
    cv_begin(240,20,P_STAGE);
    unsigned check_show=d->check_state==2 && snd_row_slot(d,d->scroll+d->focus)==d->check_slot;
    char crc_label[17]="WAV CRC ";
    static const char hex[]="0123456789ABCDEF";
    for(unsigned i=0;i<4;i++){unsigned b=d->check_crc[3-i];crc_label[8+i*2]=hex[b>>4];crc_label[9+i*2]=hex[b&15];}
    cv_text(10,1,&FONT_XS,check_show?crc_label:d->native_ready?"RUSE CRC checked":"Reading saved project",d->native_ready?P_MINT:P_SKY);
    const char *right=check_show?"Revision unknown":d->ready?"Audio unverified":"Wait";
    cv_text(230-text_w(&FONT_XS,right),1,&FONT_XS,right,P_GRAY);cv_blit(0,68);
    for(unsigned i=0;i<5;i++){
        cv_begin(240,24,C_BLACK);
        if(!d->ready || d->check_state==1){
            if(i==2){
                char msg[32];
                if(d->check_state==1)panel_value(msg,"PCM read ",direct.job==DR_SONG_PCM_READ?direct.received/1024u:0," KiB");
                else if(d->native_ready)memcpy(msg,"Reading PCM directory",22);
                else panel_value(msg,"Read ",direct.job==DR_SONG_PROJECT?direct.received/1024u:0," KiB");
                cv_text(14,3,&FONT_S,msg,P_SKY);
            }
        }else{
            unsigned index=d->scroll+i;
            char name[36];const char *state="Unverified";unsigned valid=1;
            unsigned slot=snd_row_slot(d,index);
            if(index<8){
                panel_value(name,"T",index+1,": ");
                unsigned n=panel_len(name);
                if(slot==255){memcpy(name+n,"Empty/unobserved",17);state="Unverified";}
                else{
                    panel_value(name+n,"PCM ",slot,"");
                    if(slot>=128)state="Unsupported";
                }
            }else{
                if(slot<128)panel_value(name,"Flip PCM ",slot,"");
                else if(index<snd_count(d) && d->unknown_flips){panel_value(name,"Unknown flips ",d->unknown_flips,"");state="Unsupported";}
                else valid=0;
            }
            if(valid){
                unsigned pcm=snd_pcm_state(d,slot);
                if(pcm)state=pcm==1?"Missing":pcm==3?"Reserved name":"Listed";
                if(pcm==2 && slot==d->check_slot){if(d->check_state==2)state="WAV CRC OK";else if(d->check_state==3)state="Bad WAV";else if(d->check_state==4)state="RAM full";}
                int x=231-text_w(&FONT_XS,state);
                uint16_t ink=pcm==2?P_GRAY:P_WARN;
                if(i==d->focus)cv_rect(5,1,2,22,P_MINT);
                cv_rect(9,5,4,4,ink);
                song_list_text(19,0,x-24,&FONT_XS,name,P_TEXT);
                cv_text(x,0,&FONT_XS,state,ink);
                if(pcm>=2)song_list_text(19,12,212,&FONT_XS,d->names[i],P_TEXT);
            }
        }
        cv_blit(0,88+i*24);
    }
    const int active=d->pack==direct.pack && d->project==direct.project && direct.known_project;
    const int stale=s->named && sb_title_ctx.state!=ST_VALID;
    const char *action="SEQ Cancel";
    if(stale)action=s->phase==SB_READY?"Title changed / EDIT":"Checking title";
    else if(sb_rebind(s,d) && sb_title_writable(d))action="K4 left Rebind";
    else if(sb_title_ctx.state==ST_BAD)action="Title unverified";
    else if(sb_title_ctx.state==ST_VALID)action=sb_can_rename(d)?"K4 left Rename":"Saved title (native)";
    else if(d->ready && d->check_state!=1)action=active?"K4 left Name":"K1 Row SEL Check";
    song_list_footer(action,d->ready && !stale && active?"SAVE Buddy":"Open blocked",P_WARN);
}
static int sb_frame(void){
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING)return 0;
    if(!cb_dirty)return 1;
    if(s->filter_page!=HP_NONE){sb_filter_frame(s);return 1;}
    if(s->detail && s->cursor<s->total){sb_native_detail(s);return 1;}
    char filter[40]="Pack 00 p00";
    if(s->all){
        panel_value(filter,"All p",s->page+1u," ");
        unsigned length=panel_len(filter);
        if(s->query[0])memcpy(filter+length,s->query,panel_len(s->query)+1u);
        else memcpy(filter+length,"EDIT",5);
    }else if(s->kind==3){
        unsigned pack=s->pack+1u,page=s->page+1u;
        filter[5]+=(char)(pack/10);filter[6]+=(char)(pack%10);
        filter[9]+=(char)(page/10);filter[10]+=(char)(page%10);
        if(s->query[0]){
            filter[11]=' ';unsigned n=0;
            while(s->query[n]){filter[12+n]=s->query[n];n++;}
            filter[12+n]=0;
        }else memcpy(filter+11," K1 EDIT",9);
    }
    if(s->phase==SB_FAILED){
        const char *why=s->error==1?"Playing: Stop / SEL":s->error==2?"Connect Rhythm / SEL":s->error==3?"Busy / SEL retry":s->error==4?"Finish REC / SEL":s->error==5?"Stop not seen / SEL":s->error==6?"Packs changed / SEL":s->error==7?"Stopped / SEL retry":s->error==8?"Track RAM full":s->error==9?"Project read failed":s->error==10?"PCM read failed":s->error==11?"Guide interrupted":"SEL retry";
        song_list_draw(SONG_LIST_FAILED,why,0,0,-1);return 1;
    }
    if(s->phase!=SB_READY){
        if(s->all){
            if(s->kind==2)memcpy(filter,s->verify?"Verify pack list":"List packs",s->verify?17:11);
            else{
                unsigned done=0,count=0;
                for(unsigned p=0;p<32;p++)if(sb_has(s->packs,p)){count++;if(p<=s->pack)done++;}
                panel_value(filter,"Pack ",done," / ");cb_number(count,filter+panel_len(filter));
            }
            song_list_draw(SONG_LIST_SCAN,filter,0,0,-1);sb_named_header(s,"Scan",P_MINT);
        }else song_list_draw(SONG_LIST_SCAN,s->named?"Checking saved titles":0,0,0,-1);
        return 1;
    }
    unsigned first=s->page*4u,count=s->total>first?s->total-first:0;
    if(count>4)count=4;
    struct song_list_row rows[4];
    for(unsigned i=0;i<count;i++)rows[i]=(struct song_list_row){s->name[i],sb_row_pack(s,i),s->id[i]+1,SONG_UNVERIFIED,0,0};
    unsigned cursor=s->cursor-first;
    {
        song_list_draw(SONG_LIST_READY,s->kind==3 || s->all?filter:0,rows,count,cursor<count?(int)cursor:-1);
        song_list_footer(s->named?"K2 left Native / EDIT":"K2 right Titles / EDIT",count?"SEL Details":"SEQ Back",P_MINT);
        char total[24];
        if(cursor<count){panel_value(total,"",s->all?s->cursor+1:cursor+1," / ");cb_number(s->all?s->total:count,total+panel_len(total));}
        else panel_value(total,"",count,count==1?" song":" songs");
        if(s->named){
            char title_total[24]="Titles ";unsigned len=panel_len(total);
            if(len<sizeof title_total-7){memcpy(title_total+7,total,len+1);sb_named_header(s,title_total,P_MINT);}
            else sb_named_header(s,"Saved titles",P_MINT);
        }else sb_named_header(s,total,P_MINT);
    }
    return 1;
}
