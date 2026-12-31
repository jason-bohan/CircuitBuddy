/* SPDX-License-Identifier: MPL-2.0 */
/* Recorded parts for Tracks 2-8 on the hub (hub roadmap item 8): the FM-1 hosts the Rhythm
   and no laptop bridge runs, so the FM-1 keeps each engine track's notes itself, as
   web/engine-slots.js keeps its phrase over the bridge (and web/jacquard-live.js Track 2's
   WTS take, whose first bar also goes to the Rhythm's track 7: hub-layout.h hub_wts_commit).

   Memory: static RAM is full, so parts live in pages leased from the Resample pool
   (track-audio.h). The leased pages carry their own mark in track_used[], so a Resample take
   and a part never share one; a take that finds the pool full says "Track RAM full" as it
   always has. One directory page holds the part table and the voices sounding; each further
   page holds 64 notes of 4 bytes (step, pitch, velocity, gate in clock ticks). A page is
   128 frames of a 22,050 Hz take, about 6 ms, and is given back when the notes it held go.

   What works so far, as the bridge does it:
   - Buddy Grid's Note grid on Tracks 3-8 (AD roll words, AB tap toggle) edits the part in
     front and the FM-1 shows its roll page (SysEx 57's layout, built here)
   - on the Rhythm's clock every part plays into its track's engine, notes off after their gates
   - REC on the FM-1 (Tracks 2-8 in front): a tap arms (REC + PLAY waits for the first key, which
     starts the Rhythm if needed and begins the loop there), recording starts with the clock, and
     the FM-1 keys overdub notes onto the nearest step with the gate they were held for; a
     tap ends the pass. Holding REC undoes the last pass, at once when stopped and at the next
     bar line while playing, as the bridge does, unless the part was edited since.
   - Overdub or Replace per track (K3 on the FM-1 roll, Rhythm REC held + 7/8, AF 117/109/118 4 or 5):
     a Replace pass clears each step it passes from its first note on, and holding REC puts the
     cleared notes back (hp_wipe)
   - held-step edits from the Note grid: AA holds a step's note, AC lets it go, and while it
     is held A6 moves its pitch, A7 its velocity, A8 its gate and A9 sets a tied gate
   - parts up to 16 bars (over the bridge a part has no limit): in Growing take, notes past
     the part's end extend it a bar at a time. Fixed loop wraps instead; the Note grid edits the bar playing, or the bar
     pinned with AD 107, and the FM-1 roll shows that bar. A part holds up to 384 notes.
   - the section cue: Buddy Grid's Patterns + pad (AF 120: 1 Verse, 2 Fill, 0 cancel) swaps
     every part to its other section at the next bar line, unless REC is active (like the bridge).
     The first Fill cue starts each
     track's Fill as a copy of its Verse. The Fill table is a second leased page.
   - saving to the Rhythm card and loading with the project: hub-parts-file.h
   - Buddy Play (08blunt.mod's native sample tracks, buddy-play-direct.h) keeps one part too,
     HP_BUDDY, outside Verse/Fill like Track 2's Bass: FM-1 REC on the Buddy Play page records
     the FM-1 keys and the Rhythm's pads, always Overdub, and the clock plays it back through
     Buddy Play's own voices while Buddy Play is open with its tracks chosen (#1280)
   Not yet: chords beyond four notes a step. */
enum { HP_PARTS = 7, HP_PAGES = 6, HP_NOTES_PAGE = TRACK_BLOCK * 2 / 4, HP_VOICES = 6,
       HP_LEASED = 2, HP_NONE = 0xffff, HP_GATE = 5, HP_VELOCITY = 96, HP_STEP_NOTES = 4,
       HP_MAX_BARS = 16 };
_Static_assert(HF_SRC_PART + HP_VOICES == HF_SRC_COUNT, "Formant part voice release slots");
struct hp_note { uint8_t step, pitch, velocity, gate; };
/* Bit 7 of a sounding pitch identifies a local shared sequencer gate.
   Native Kit/Formant voices retain their separate accepted source routes. */
struct hp_voice { uint8_t pitch, left; };
#define HP_LOCAL_GATE 128u
struct hp_part {
    uint16_t pages[HP_PAGES], count;
    uint16_t pos;                     /* clock ticks into the part's loop of bars*96 */
    uint8_t bars, clocked; /* pos is the current tick, including the last tick of a bar */
    struct hp_voice voices[HP_VOICES];
};
/* Source + 1 in six low bits; exact note index in the upper bits.
   Both keyboards can hold the same pitch; keep the same four-byte entry. */
struct hp_held { uint16_t token, at; };
#define HP_HELD_SOURCE 63u
enum { HP_HELD = 6, HP_IDLE = 4, HP_ARMED = 1, HP_INPUT = 2, HP_RECORDING = 3 };   /* INPUT: REC + PLAY, waiting for the first key */
struct hp_dir {                       /* the directory page: must fit 256 bytes */
    uint16_t pulse;
    uint8_t base, plays_lo, plays_hi, rec_slot, rec_state;
    uint8_t running:1, pinned:1, rec_notes:1, live:1, cue:2;
    uint16_t undo_count;              /* the part's note count before its last pass, HP_NONE: none */
    uint8_t undo_slot, focus_step;    /* the held step being edited (with focus_pitch) */
    uint8_t focus_pitch, focus_key;   /* its note's pitch now (0: none held), the pitch it was held by */
    uint8_t view_bar, undo_bars;      /* the displayed bar and bars before the last recording pass */
    uint16_t other_page,scan_root,bass_page;    /* other section and optional Scan data, HP_NONE when absent */
    struct hp_held held[HP_HELD];     /* keys down while recording: their note, the pulse they began */
    struct hp_part parts[HP_PARTS];
};
_Static_assert(sizeof(struct hp_dir) <= TRACK_BLOCK * 2, "the part table fits one pool page");
_Static_assert(sizeof(struct hp_part) * HP_PARTS <= TRACK_BLOCK * 2, "the other section's parts fit one pool page");
static uint16_t hp_dir_page = HP_NONE;
/* Buddy Play's part: slot 8 in the hp_* calls. Its hp_part lives on its own leased page, as
   Track 2's Bass does; the directory page is full, so the page index is static. */
enum { HP_BUDDY = 8 };
static uint16_t hp_buddy_page = HP_NONE;
static int bp_part_route(void);                        /* buddy-play-direct.h: Buddy Play can sound */
static void bp_part_note(unsigned pitch,unsigned velocity);   /* a part note through Buddy Play */

static uint16_t hp_lease(void){
    for(unsigned i=0;i<TRACK_POOL;i++)if(!track_used[i]){track_used[i]=HP_LEASED;return (uint16_t)i;}
    return HP_NONE;
}
static void hp_give(uint16_t page){if(page<TRACK_POOL && track_used[page]==HP_LEASED)track_used[page]=0;}
/* Replace (web/jacquard-take.js mode "replace"): from a pass's first note, each step the playhead
   passes loses the notes it had, unless the pass has played one there. Static RAM, as the part
   table is full: the slots in Replace (bit = slot), the steps the pass has played, and the notes it
   cleared (5 bytes: step, pitch, velocity, gate, Scan) on a leased page, so holding REC puts them
   back. A pass that clears more than a page holds can't be undone. */
enum { HP_KEPT = TRACK_BLOCK * 2 / 5, HP_PASS_REPLACE = 1, HP_PASS_LOST = 2 };
static uint8_t hp_clock_phase; /* F8s in the current bar, even before the first part exists */
static uint8_t hp_fixed; /* same per-engine bits as hp_replace; default to the existing growing take */
static uint8_t hp_replace, hp_written[HP_MAX_BARS * 16 / 8], hp_kept, hp_pass, hp_pass_step;
static uint16_t hp_kept_page = HP_NONE;
static uint8_t hp_undo_at;   /* a slot whose undo waits for the next bar line (the Rhythm playing) */
static void hp_pass_end(void){hp_give(hp_kept_page);hp_kept_page=HP_NONE;hp_kept=0;hp_pass=0;}
static struct hp_dir *hp_table(int make){
    if(hp_dir_page==HP_NONE){
        if(!make || (hp_dir_page=hp_lease())==HP_NONE)return 0;
        memset(track_pcm[hp_dir_page],0,sizeof track_pcm[0]);
        struct hp_dir *d=(struct hp_dir *)track_pcm[hp_dir_page];
        for(unsigned p=0;p<HP_PARTS;p++){for(unsigned k=0;k<HP_PAGES;k++)d->parts[p].pages[k]=HP_NONE;d->parts[p].bars=1;}
        d->base=60;d->rec_state=HP_IDLE;d->undo_count=HP_NONE;d->other_page=d->scan_root=d->bass_page=HP_NONE;
        d->running=(uint8_t)!!cb_led_transport;
        if(d->running && hp_clock_phase){
            d->pulse=hp_clock_phase;
            for(unsigned i=0;i<HP_PARTS;i++){
                d->parts[i].pos=(uint16_t)(hp_clock_phase-1);
                d->parts[i].clocked=1;
            }
        }
    }
    return (struct hp_dir *)track_pcm[hp_dir_page];
}
/* Track 2 Bass has its own phrase, outside Verse/Fill and native WTS.
   Allocate only if a Bass take is recorded or recalled. */
static struct hp_part *hp_bass(struct hp_dir *d,int make){
    if(d->bass_page==HP_NONE){
        if(!make || (d->bass_page=hp_lease())==HP_NONE)return 0;
        struct hp_part *p=(struct hp_part *)track_pcm[d->bass_page];
        memset(p,0,sizeof *p);p->bars=1;
        p->clocked=d->parts[0].clocked;p->pos=d->parts[0].pos%96u;
        for(unsigned k=0;k<HP_PAGES;k++)p->pages[k]=HP_NONE;
    }
    return (struct hp_part *)track_pcm[d->bass_page];
}
static struct hp_part *hp_buddy(int make){
    if(hp_buddy_page==HP_NONE){
        if(!make || (hp_buddy_page=hp_lease())==HP_NONE)return 0;
        struct hp_part *p=(struct hp_part *)track_pcm[hp_buddy_page];
        struct hp_dir *d=hp_table(0);
        memset(p,0,sizeof *p);p->bars=1;
        if(d){p->clocked=d->parts[0].clocked;p->pos=(uint16_t)(d->parts[0].pos%96u);}   /* the shared phase, as Bass takes it */
        for(unsigned k=0;k<HP_PAGES;k++)p->pages[k]=HP_NONE;
    }
    return (struct hp_part *)track_pcm[hp_buddy_page];
}
static struct hp_part *hp_active(struct hp_dir *d,unsigned slot){
    if(slot==HP_BUDDY)return hp_buddy(0);
    return slot==1 && track_two_bass_armed?hp_bass(d,0):&d->parts[slot-1];
}
/* Buddy Play records Overdub only: it has no Replace bit. */
static unsigned hp_modebit(unsigned slot){return slot==HP_BUDDY?0u:1u<<((slot==1 && track_two_bass_armed)?0:slot);}
static struct hp_note *hp_at(struct hp_part *p,unsigned i){
    return (struct hp_note *)track_pcm[p->pages[i/HP_NOTES_PAGE]] + i%HP_NOTES_PAGE;
}
#include "hub-scan-locks.h"
/* The FM-1's REC lamp follows the part's record state, as the bridge reports it: Track 2's
   from cb_live_state (as the bridge's WTS take sets it), Tracks 3-8's from cb_record_tracks. */
static void hp_lamp(unsigned slot,unsigned state,int reported){
    unsigned on=state==HP_IDLE?0:state;
    if(slot==HP_BUDDY)cb_buddy_rec=(uint8_t)on;
    else if(slot==1)cb_live_state=(uint8_t)on;
    else if(slot>=2 && slot<8){cb_record_tracks[slot-2].state=(uint8_t)on;cb_record_tracks[slot-2].reported=(uint8_t)reported;}
}
/* The part's slot 1 (Track 2, the FM-1's own WTS) or 2..7 has an engine that plays notes. */
static int hp_plays(unsigned slot){
    if(direct.parts_parked)return 0;
    if(slot==HP_BUDDY)return bp_part_route();
    if(slot==1)return 1;
    if(slot<2 || slot>7)return 0;
    unsigned kind=track_kind[slot-2];
    if(slot==7 && !kind)return hub_formant_owns();       /* the Rhythm's Formant on Track 8 */
    return kind>=1 && kind<=7;   /* 1: Drum Kit, the Rhythm's tracks */
}
static int hp_add(struct hp_part *p,struct hp_note n){
    unsigned page=p->count/HP_NOTES_PAGE;
    if(page>=HP_PAGES)return 0;
    if(p->pages[page]==HP_NONE && (p->pages[page]=hp_lease())==HP_NONE)return 0;
    *hp_at(p,p->count++)=n;return 1;
}
static int hp_remove(struct hp_part *p,unsigned i){
    unsigned last=p->count-1u;
    if(i!=last){
        /* Moving a note to fill the hole must carry its lock. If the target
           needs a new block and none can be leased, leave both notes intact. */
        if(!hp_scan_put(p,i,hp_scan_get(p,last))){direct_status("Track RAM full");return 0;}
        *hp_at(p,i)=*hp_at(p,last);
    }
    hp_scan_put(p,last,0);
    struct hp_dir *d=hp_table(0);
    if(d && d->rec_slot && p==hp_active(d,d->rec_slot)){
        for(unsigned h=0;h<HP_HELD;h++)if(d->held[h].token){
            unsigned index=d->held[h].token>>6;
            if(index==i)d->held[h].token=0;
            else if(index==last)d->held[h].token=(uint16_t)((i<<6)|(d->held[h].token&HP_HELD_SOURCE));
        }
    }
    p->count--;
    unsigned keep=(p->count+HP_NOTES_PAGE-1)/HP_NOTES_PAGE;
    for(unsigned k=keep;k<HP_PAGES;k++)if(p->pages[k]!=HP_NONE){hp_give(p->pages[k]);p->pages[k]=HP_NONE;}
    return 1;
}
static unsigned hp_total(void){
    struct hp_dir *d=hp_table(0);unsigned n=0;
    if(d){for(unsigned p=0;p<HP_PARTS;p++)n+=d->parts[p].count;struct hp_part *b=hp_bass(d,0);if(b)n+=b->count;}
    struct hp_part *bp=hp_buddy(0);if(bp)n+=bp->count;
    return n;
}
/* Forget every part (both sections) and give their pages back: a new project, or a load. */
static void hp_off(unsigned slot,struct hp_part *p,int all);
static void hp_clear(void){
    struct hp_dir *d=hp_table(0);
    if(!d)return;
    hp_scan_clear();
    cb_detail_scan=0;cb_detail_step=127;
    for(unsigned i=0;i<HP_PARTS;i++){
        if(i || !track_two_bass_armed)hp_off(i+1,&d->parts[i],1);
        for(unsigned k=0;k<HP_PAGES;k++)hp_give(d->parts[i].pages[k]);
    }
    struct hp_part *bass=hp_bass(d,0);
    if(bass){if(track_two_bass_armed)hp_off(1,bass,1);for(unsigned k=0;k<HP_PAGES;k++)hp_give(bass->pages[k]);hp_give(d->bass_page);}
    struct hp_part *buddy=hp_buddy(0);
    if(buddy){hp_off(HP_BUDDY,buddy,1);for(unsigned k=0;k<HP_PAGES;k++)hp_give(buddy->pages[k]);hp_give(hp_buddy_page);hp_buddy_page=HP_NONE;}
    if(d->other_page!=HP_NONE){
        struct hp_part *o=(struct hp_part *)track_pcm[d->other_page];
        for(unsigned i=0;i<HP_PARTS;i++)for(unsigned k=0;k<HP_PAGES;k++)hp_give(o[i].pages[k]);
        hp_give(d->other_page);
    }
    if(d->rec_slot)hp_lamp(d->rec_slot,HP_IDLE,0);
    cb_poly_ready=0;cb_segment_count=0;
    hp_pass_end();hp_undo_at=0;
    uint8_t running=d->running;uint16_t pulse=d->pulse;
    hp_give(hp_dir_page);hp_dir_page=HP_NONE;
    if(running){d=hp_table(1);if(d){d->running=running;d->pulse=pulse;}}
}
static int hpf_busy(void);   /* hub-parts-file.h: a save streams the parts; they hold still */
static int hpf_phase(void);
static int hpf_recall_reading(void);
static void hpf_clock_gate(void);
static void hpf_cancel_deferred_recall(void);
static int hpf_buddy_recall_first(void);
/* The bar the Note grid edits and the roll shows: the pinned bar, else the bar playing. */
static unsigned hp_bar(struct hp_dir *d,struct hp_part *p){
    if(!d->pinned)d->view_bar=(uint8_t)(p->pos/96u);
    if(d->view_bar>=p->bars)d->view_bar=(uint8_t)(p->bars-1);
    return d->view_bar;
}
/* Keep the legacy first note per step and fill the same polyphonic display buffer
   as the bridge. A chord member outside the pad window still gets its own hint. */
static unsigned hp_roll_slot(void){
    return direct.connected && !direct.parts_parked && !direct.bp_mask && hub_focus>=1 &&
           hub_focus<=7 && hp_plays(hub_focus) && !(hub_focus==1 && track_two_bass_armed)?hub_focus:0;
}
static void hp_show(unsigned slot,unsigned cursor){
    if(slot==1 && track_two_bass_armed)return; /* native WTS grid is not the Bass take */
    struct hp_dir *d=hpf_recall_reading()?0:hp_table(0);
    uint8_t m[45]={0x7d,0x43,0x42,57,HP_IDLE,0,0,0,0,(uint8_t)cursor,0,0,1};
    unsigned count=0;
    m[5]=!!(hp_replace&hp_modebit(slot));
    if(d){
        struct hp_part *p=&d->parts[slot-1];
        unsigned bar=hp_bar(d,p);
        if(d->running && bar==p->pos/96u)m[9]=(uint8_t)(p->pos/6u%16);
        else m[9]=127;
        if(d->rec_slot==slot)m[4]=d->rec_state;
        m[6]=(uint8_t)bar;
        for(unsigned i=0;i<p->count;i++){
            struct hp_note n=*hp_at(p,i);
            unsigned st=n.step-bar*16u;
            if(st<16 && count<sizeof cb_segments/sizeof *cb_segments){
                struct roll_segment seg={n.pitch,(uint8_t)(st*6),n.gate,1};
                if(memcmp(&cb_segments[count],&seg,sizeof seg))cb_phone_notes_dirty=1;
                cb_segments[count++]=seg;
            }
            if(st<16 && !m[13+2*st]){m[13+2*st]=n.pitch;m[14+2*st]=n.gate>96?96:n.gate;}
        }
    }
    if(cb_segment_count!=count || !cb_poly_ready)cb_phone_notes_dirty=1;
    cb_poly_ready=1;cb_segment_count=count;
    cb_live_roll(m,sizeof m);
}
static void hp_toggle(unsigned slot,unsigned pitch,unsigned step){
    if(hpf_busy()){direct_status("Saving parts");return;}
    if(hpf_recall_reading()){direct_status("Loading parts - try again");return;}
    hpf_cancel_deferred_recall();
    struct hp_dir *d=hp_table(1);
    if(!d){direct_status("Track RAM full");return;}
    struct hp_part *p=&d->parts[slot-1];
    step+=hp_bar(d,p)*16u;
    unsigned at_step=0;
    if(d->undo_slot==slot)d->undo_count=HP_NONE;    /* an edit since the pass: nothing to undo */
    for(unsigned i=0;i<p->count;i++){
        struct hp_note n=*hp_at(p,i);
        if(n.step!=step)continue;
        if(n.pitch==pitch){hp_remove(p,i);hp_show(slot,127);return;}
        at_step++;
    }
    if(at_step>=HP_STEP_NOTES)return;
    if(!hp_add(p,(struct hp_note){(uint8_t)step,(uint8_t)pitch,HP_VELOCITY,HP_GATE}))direct_status("Track RAM full");
    hp_show(slot,127);
}
static void hp_off(unsigned slot,struct hp_part *p,int all){
    if(!p)return;
    for(unsigned v=0;v<HP_VOICES;v++){
        struct hp_voice *s=&p->voices[v];
        if(!s->pitch || (all==2 && !(s->pitch&HP_LOCAL_GATE)) || (!all && s->left && --s->left))continue;
        unsigned pitch=s->pitch;s->pitch=0;
        if(pitch&HP_LOCAL_GATE){
            /* Two overlapping sequenced notes can share an engine pitch.
               Only the last gate releases that owner's note. */
            unsigned held=0;
            for(unsigned i=0;i<HP_VOICES;i++)if(p->voices[i].pitch==pitch)held=1;
            if(held)continue;
        }
        if(slot==HP_BUDDY)bp_part_note(pitch&127u,0);
        else hub_note(slot,pitch&127u,0,HF_SRC_PART+v);
    }
}
/* A local engine change retires its old sequencer gates before changing
   the routing. Native kit/Formant releases have their own route ledger. */
static void hp_retire_local(unsigned slot){
    struct hp_dir *d=hp_table(0);
    if(d && hub_local_synth(slot))hp_off(slot,hp_active(d,slot),2);
}
/* The FM-1's REC lamp follows the part's record state, as the bridge reports it. */
/* Replace: the notes on STEP go, unless this pass has played that step. */
static void hp_wipe(struct hp_part *p,unsigned step){
    if(step>=HP_MAX_BARS*16u || (hp_written[step>>3]&(1u<<(step&7))))return;
    for(unsigned i=p->count;i-->0;){
        const struct hp_note n=*hp_at(p,i);
        if(n.step!=step)continue;
        if(!(hp_pass&HP_PASS_LOST)){
            if(hp_kept_page==HP_NONE)hp_kept_page=hp_lease();
            if(hp_kept_page==HP_NONE || hp_kept>=HP_KEPT)hp_pass|=HP_PASS_LOST;
            else{
                uint8_t *k=(uint8_t *)track_pcm[hp_kept_page]+5u*hp_kept++;
                k[0]=n.step;k[1]=n.pitch;k[2]=n.velocity;k[3]=n.gate;k[4]=(uint8_t)hp_scan_get(p,i);
            }
        }
        if(!hp_remove(p,i))hp_pass|=HP_PASS_LOST;
    }
}
static int hub_wts_commit(struct hp_part *p);   /* hub-layout.h: bar 1 onto the Rhythm's track 7 */
static int hp_wts(unsigned slot);
static void hp_end_held(struct hp_dir *d,unsigned h){
    unsigned token=d->held[h].token;
    if(token && d->rec_slot){
        struct hp_part *p=hp_active(d,d->rec_slot);
        unsigned gate=(uint16_t)(d->pulse-d->held[h].at),index=token>>6;
        if(p && index<p->count)hp_at(p,index)->gate=(uint8_t)(gate<1?1:gate>255?255:gate);
    }
    d->held[h].token=0;
}
static void hp_finish_held(struct hp_dir *d){
    for(unsigned h=0;h<HP_HELD;h++)hp_end_held(d,h);
}
static void hp_rec_state(struct hp_dir *d,unsigned slot,unsigned state){
    if(d->rec_state==HP_RECORDING && (state!=HP_RECORDING || d->rec_slot!=slot))hp_finish_held(d);
    if(state==HP_IDLE && slot==1 && d->rec_slot==1 && d->rec_state==HP_RECORDING && d->rec_notes && hp_wts(1))
        hub_wts_commit(&d->parts[0]);   /* a WTS pass on Track 2 ended with notes */
    if(d->rec_slot && d->rec_slot!=slot)hp_lamp(d->rec_slot,HP_IDLE,0);
    if(state!=HP_IDLE)hp_undo_at=0;   /* a new pass supersedes a queued undo */
    if(state==HP_RECORDING && !(d->rec_slot==slot && d->rec_state==HP_RECORDING)){
        memset(d->held,0,sizeof d->held);
        d->undo_slot=(uint8_t)slot;d->undo_count=hp_active(d,slot)->count;
        d->undo_bars=hp_active(d,slot)->bars;d->rec_notes=0;
        hp_pass_end();memset(hp_written,0,sizeof hp_written);
        hp_pass=(uint8_t)!!(hp_replace&hp_modebit(slot));hp_pass_step=(uint8_t)(hp_active(d,slot)->pos/6u);
    }
    if(state!=HP_RECORDING)memset(d->held,0,sizeof d->held);
    d->rec_slot=(uint8_t)slot;d->rec_state=(uint8_t)state;
    hp_lamp(slot,state,1);
    if(slot==HP_BUDDY)   /* the Buddy Play page has no roll: its status line says where the pass is */
        direct_status(state==HP_ARMED?"REC armed - press Play":state==HP_INPUT?"REC - first key starts":
                      state==HP_RECORDING?"Recording Buddy Play":"Buddy Play part kept");
    if(cb_page==CB_ROLL && hub_focus==slot && !(slot==1 && track_two_bass_armed))hp_show(slot,127);
    cb_dirty=1;
}
/* Buddy Play cannot record keys off its page. Finish just that pass (or disarm it)
   before the REC lamp loses its focus; keep the take, gate, Undo and transport. */
static void hp_buddy_leave(void){
    struct hp_dir *d=hp_table(0);
    if(d && d->rec_slot==HP_BUDDY && d->rec_state!=HP_IDLE)hp_rec_state(d,HP_BUDDY,HP_IDLE);
}
/* An engine switch must finish the old pass before changing its part
   identity; it is not a request to commit WTS back to the native project. */
static int hp_t2_switch(void){
    if(!direct.connected || direct.parts_parked){direct_status("Project unknown - parts parked");return 0;}
    if(hpf_busy()){direct_status("Saving parts");return 0;}
    if(hpf_recall_reading()){direct_status("Loading parts - try again");return 0;}
    struct hp_dir *d=hp_table(0);if(!d)return 1;
    hp_retire_local(1);
    if(d->rec_slot==1 && d->rec_state!=HP_IDLE){
        hp_finish_held(d);d->rec_state=HP_IDLE;d->rec_slot=0;hp_lamp(1,HP_IDLE,0);
    }
    if(d->undo_slot==1){d->undo_count=HP_NONE;hp_pass_end();}
    if(hp_undo_at==1)hp_undo_at=0;
    hp_drop_focus();
    return 1;
}
/* A confirmed pack boundary retires only the old hosted Formant route while its
   channel is still known. Other tracks and their saved parts are not touched. */
static void hp_formant_retire(void){
    struct hp_dir *d=hp_table(0);
    if(!d || !hub_formant_route())return;
    hp_off(7,&d->parts[6],1);
    if(d->rec_slot==7 && d->rec_state!=HP_IDLE)hp_rec_state(d,7,HP_IDLE);
    if(hub_focus==7)hp_drop_focus();
}
/* A first connection with no previous hub session remains playable. A lost
   previous project, focus or unsaved rack/part needs a real project notice. */
static int hp_link_project_ram(void){
    if(direct.known_project || direct.parts_parked || hub_focus || hp_table(0) || track_two_bass_armed)return 1;
    for(unsigned i=0;i<6;i++)if(track_kind[i])return 1;
    return 0;
}
/* A confirmed new pack or lost link leaves the applied project unknown.
   Release old routes (locally only if detached), but keep notes/patches in RAM:
   SAVE may still be draining bytes from them. Only an applied project PC replaces them. */
static void hp_pack_park(void){
    struct hp_dir *d=hp_table(0);
    hub_release();
    if(d){
        for(unsigned s=1;s<=HP_BUDDY;s++)hp_off(s,hp_active(d,s),1);
        /* Do not use hp_rec_state here: ending Track 2 REC can commit WTS to the Rhythm. */
        if(d->rec_slot)hp_lamp(d->rec_slot,HP_IDLE,0);
        d->rec_state=HP_IDLE;d->rec_slot=0;d->running=0;d->cue=0;
        memset(d->held,0,sizeof d->held);
    }
    hp_undo_at=0;hp_drop_focus();
    direct.parts_parked=PARTS_PARKED;
    if(hub_focus>=2 && hub_focus<=7 && cb_slot_number==hub_focus && cb_page!=CB_KIT)hub_open(hub_focus);
    else if(hub_focus==1 && (cb_page==CB_SYNTH || cb_page==CB_ROLL))cb_enter(CB_ENGINES);
    direct_status("Project unknown - parts parked");
}
/* A high-number PC is a request, not proof that its target is active. Freeze
   new part edits and attacks but do not cut a sounding note at the request.
   Old voices may still release on their original gates or physical key-up. */
static void hp_queue_park(void){
    if(!direct.parts_parked)direct.parts_parked=PARTS_QUEUED;
    struct hp_dir *d=hp_table(0);
    if(d){d->cue=0;if(d->rec_slot)hp_lamp(d->rec_slot,HP_IDLE,0);}
    hp_undo_at=0;hp_drop_focus();
    direct_status("Project queued - parts waiting");
}
static int hp_can_undo(struct hp_dir *d,unsigned slot){
    const struct hp_part *p=hp_active(d,slot);
    return p && d->undo_slot==slot && d->undo_count!=HP_NONE && ((hp_pass&HP_PASS_REPLACE) || d->undo_count<=p->count) &&
           !(hp_pass&HP_PASS_LOST);
}
static void hp_undo_now(struct hp_dir *d,unsigned slot){
    struct hp_part *p=hp_active(d,slot);
    const unsigned replaced=hp_pass&HP_PASS_REPLACE;
    if(!hp_can_undo(d,slot)){direct_status("Nothing to undo");return;}
    hp_off(slot,p,1);
    if(replaced){   /* the pass's notes are the ones on the steps it played; then the cleared notes return */
        for(unsigned i=p->count;i-->0;){
            const unsigned st=hp_at(p,i)->step;
            if(st<HP_MAX_BARS*16u && (hp_written[st>>3]&(1u<<(st&7))))hp_remove(p,i);
        }
        for(unsigned k=0;k<hp_kept;k++){
            const uint8_t *e=(const uint8_t *)track_pcm[hp_kept_page]+5u*k;
            if(!hp_add(p,(struct hp_note){e[0],e[1],e[2],e[3]})){direct_status("Track RAM full");break;}
            hp_scan_put(p,p->count-1u,e[4]);
        }
        hp_pass_end();
    }
    else while(p->count>d->undo_count)hp_remove(p,p->count-1);
    if(d->undo_bars>=1 && d->undo_bars<p->bars){p->bars=d->undo_bars;p->pos%=(uint16_t)(p->bars*96u);}
    d->undo_count=HP_NONE;
    direct_status("Undid last take");
    if(slot==1 && hp_wts(1))hub_wts_commit(p);   /* bar 1 goes back on track 7 too */
    if(cb_page==CB_ROLL && hub_focus==slot && !(slot==1 && track_two_bass_armed))hp_show(slot,127);
}
/* Holding REC: stopped, the undo lands at once; playing, at the next bar line, so the drums and the
   other parts never skip (web/engine-slots.js undoTake, "Undo at next bar"). */
static void hp_undo(struct hp_dir *d,unsigned slot){
    if(!d->running){hp_undo_now(d,slot);return;}
    if(!hp_can_undo(d,slot)){direct_status("Nothing to undo");return;}
    hp_undo_at=(uint8_t)slot;direct_status("Undo at next bar");
}
/* An FM-1 REC gesture (AF 117: 1 tap, 3 REC+PLAY, 6 hold) on the hub; 1 when handled here. */
static int hp_sample_rec_busy(unsigned slot){
    struct hp_dir *d=hp_table(0);
    return d && d->rec_slot==slot && d->rec_state!=HP_IDLE;
}
static void hp_band(int live,const char *a,const char *b,const char *c);
static int hp_settings_locked(unsigned slot){
    if(hpf_recall_reading())return 1;
    struct hp_dir *d=hp_table(0);
    if(!d || d->rec_slot!=slot || d->rec_state!=HP_RECORDING)return 0;
    if(!d->cue)hp_band(1,"End REC to change settings",0,0);
    return 1;
}
static void hp_length(unsigned slot,int delta){
    if(hp_settings_locked(slot))return;
    if(delta<0)hp_fixed|=(uint8_t)hp_modebit(slot);else hp_fixed&=(uint8_t)~hp_modebit(slot);
    cb_roll_dirty=1;
}
static int hp_rec(unsigned slot,unsigned v);
/* On the Buddy Play page REC records its part; nothing else there takes REC, so a refusal stays here. */
static int hp_gesture(unsigned v){
    if(cb_page!=CB_BUDDY_PLAY)return hp_rec(cb_slot_number,v);
    if(v!=2 && !hp_rec(HP_BUDDY,v))direct_status(direct.bp_ready==2?"REC needs the hub":"Choose Rhythm tracks first");
    return 1;
}
static int hp_hub_connected(void){return direct.connected;}
/* The same for the slot in front: FM-1 REC (AF 117) or the Rhythm's REC on a synth slot (AF 109,
   1 tap, 3 arm), as web/engine-slots.js record() does over the bridge. */
static int hp_rec(unsigned slot,unsigned v){
    if(direct.connected && direct.parts_parked){direct_status("Project unknown - parts parked");return 1;}
    /* Ending an existing Buddy pass is a local operation, even if preset
       lookup or a temporarily unready nonzero route prevents new notes. */
    if(slot==HP_BUDDY && (v==1 || v==3 || v==6)){
        struct hp_dir *active=hp_table(0);
        if(active && active->rec_slot==HP_BUDDY && active->rec_state!=HP_IDLE){
            hp_buddy_leave();return 1;
        }
    }
    if(!direct.connected || slot<1 || slot>HP_BUDDY || !hp_plays(slot) || (v!=1 && v!=3 && v!=4 && v!=5 && v!=6))return 0;
    if(slot==HP_BUDDY && (v==4 || v==5)){direct_status("Buddy Play records Overdub");return 1;}
    if(v==4 || v==5){   /* K3 on the roll, or Rhythm REC held + 7/8: Overdub or Replace for this track */
        if(hp_settings_locked(slot))return 1;
        if(v==5)hp_replace|=(uint8_t)hp_modebit(slot);else hp_replace&=(uint8_t)~hp_modebit(slot);
        if(cb_page!=CB_ROLL)direct_status(v==5?"Replace":"Overdub");
        if(cb_page==CB_ROLL && hub_focus==slot && !(slot==1 && track_two_bass_armed))hp_show(slot,127);
        return 1;
    }
    if(slot>=2 && slot<=7 && track_kind[slot-2]==3 && track_capture && track_focus==slot-2){direct_status("Finish sampling first");return 1;}
    if(hpf_busy()){direct_status("Saving parts");return 1;}
    if(hpf_recall_reading()){direct_status("Loading parts - try again");return 1;}
    if(slot==HP_BUDDY && v!=6 && hpf_buddy_recall_first())return 1;
    if(v!=6)hpf_cancel_deferred_recall();
    struct hp_dir *d=hp_table(1);
    if(!d || (slot==1 && track_two_bass_armed && !hp_bass(d,v!=6) && v!=6) ||
       (slot==HP_BUDDY && !hp_buddy(v!=6) && v!=6)){direct_status("Track RAM full");return 1;}
    if(slot==HP_BUDDY && v==6 && !hp_buddy(0)){direct_status("Nothing to undo");return 1;}
    unsigned state=d->rec_slot==slot?d->rec_state:HP_IDLE;
    if(state!=HP_IDLE)hp_rec_state(d,slot,HP_IDLE);           /* a tap or a hold ends the pass */
    else if(v==6)hp_undo(d,slot);
    else hp_rec_state(d,slot,v==3?HP_INPUT:d->running?HP_RECORDING:HP_ARMED);   /* REC + PLAY: the first key starts it */
    return 1;
}
/* A physical key from either keyboard, addressed to that keyboard's
   focused part on attack. Release follows its captured recording source. */
static void hp_key(unsigned slot,unsigned pitch,unsigned velocity,unsigned source){
    if(direct.parts_parked || source>=HF_SRC_PART)return;
    if(velocity && slot>=2 && slot<=7 && track_kind[slot-2]==3 && track_capture && track_focus==slot-2)return;
    struct hp_dir *d=hp_table(0);
    if(d && velocity && d->rec_state==HP_INPUT && d->rec_slot==slot){
        /* REC + PLAY's first key (engine-slots.js inputTrigger): the Rhythm starts if it is stopped,
           with the FM-1 leading its clock, and the part's loop begins at this key. */
        if(!d->running)hub_transport_play();
        if(!d->running)return;
        hp_active(d,d->rec_slot)->pos=0;hp_active(d,d->rec_slot)->clocked=0;
        hp_rec_state(d,d->rec_slot,HP_RECORDING);
    }
    if(!d || d->rec_state!=HP_RECORDING || !d->rec_slot || !d->running || (velocity && d->rec_slot!=slot))return;
    struct hp_part *p=hp_active(d,d->rec_slot);
    if(!p)return;
    uint16_t now=d->pulse;
    if(velocity){
        for(unsigned h=0;h<HP_HELD;h++)if((d->held[h].token&HP_HELD_SOURCE)==source+1u)return;
        unsigned t=(p->pos+3u)/6u;
        if(t>=p->bars*16u){
            if(!(hp_fixed&hp_modebit(slot)) && t<HP_MAX_BARS*16u)p->bars=(uint8_t)(t/16u+1);  /* a growing pass: the part takes a bar more */
            else t%=p->bars*16u;
        }
        if(hp_pass&HP_PASS_REPLACE){
            if(!d->rec_notes){   /* the pass's first note: the steps already passed are punched too */
                const unsigned loop=p->bars*16u,from=hp_pass_step%loop;
                for(unsigned k=0,s=from;k<loop && s!=t%loop;k++,s=(s+1)%loop)hp_wipe(p,s);
            }
            hp_wipe(p,t);
            if(t<HP_MAX_BARS*16u)hp_written[t>>3]|=(uint8_t)(1u<<(t&7));
        }
        d->rec_notes=1;
        for(unsigned h=0;h<HP_HELD;h++)if(!d->held[h].token){
            unsigned index=p->count;
            if(!hp_add(p,(struct hp_note){(uint8_t)t,(uint8_t)pitch,(uint8_t)(velocity>127?127:velocity),HP_GATE})){direct_status("Track RAM full");return;}
            d->held[h]=(struct hp_held){(uint16_t)((index<<6)|(source+1u)),now};
            if(cb_page==CB_ROLL && hub_focus==d->rec_slot)hp_show(d->rec_slot,127);
            return;
        }
        return;
    }
    for(unsigned h=0;h<HP_HELD;h++)if((d->held[h].token&HP_HELD_SOURCE)==source+1u){
        hp_end_held(d,h);
        if(cb_page==CB_ROLL && hub_focus==d->rec_slot)hp_show(d->rec_slot,127);
        return;
    }
}
/* The note a held step edits: the focused step's note at the focused pitch. */
static struct hp_note *hp_focused(struct hp_dir *d,struct hp_part *p,unsigned key){
    if(!d->focus_pitch || (key!=d->focus_pitch && key!=d->focus_key))return 0;
    for(unsigned i=0;i<p->count;i++){
        struct hp_note *n=hp_at(p,i);
        if(n->step==d->focus_step && n->pitch==d->focus_pitch)return n;
    }
    return 0;
}
/* The FM-1 roll's detail line follows the held note, as the bridge's SysEx 64 sets it. */
static int hp_wts(unsigned slot){
    return slot==1?!track_two_bass_armed:slot>=2 && slot<=7 && track_kind[slot-2]==2;
}
static void hp_drop_focus(void){
    struct hp_dir *d=hp_table(0);
    if(d)d->focus_pitch=0;
    cb_detail_step=127;cb_detail_scan=0;cb_roll_dirty=1;
}
static void hp_detail(struct hp_dir *d,struct hp_part *p){
    struct hp_note *n=d->focus_pitch?hp_focused(d,p,d->focus_pitch):0;
    if(n){cb_detail_step=n->step%16u;cb_detail_pitch=n->pitch;cb_detail_gate=n->gate;cb_detail_vel=n->velocity;cb_roll_nav=0;}
    else {cb_detail_step=127;cb_detail_vel=96;}
    cb_detail_scan=n && hp_wts(hub_focus)?hp_scan_get(p,hp_scan_index(p,n)):0;
    cb_roll_dirty=1;
}
static int hp_hit_scan(unsigned encoded){
    if(!direct.connected)return 0;
    if(direct.parts_parked)return 1;
    if(hpf_busy()){direct_status("Saving parts");return 1;}
    if(hpf_recall_reading()){direct_status("Loading parts - try again");return 1;}
    if(!hp_wts(hub_focus) || cb_slot_number!=hub_focus)return 1;
    struct hp_dir *d=hp_table(0);
    if(!d || !d->focus_pitch)return 1;
    struct hp_part *p=&d->parts[hub_focus-1];
    struct hp_note *n=hp_focused(d,p,d->focus_pitch);
    if(!n || n->step%16u!=cb_detail_step || n->pitch!=cb_detail_pitch)return 1;
    if(!hp_scan_put(p,hp_scan_index(p,n),encoded)){direct_status("Track RAM full");return 1;}
    if(d->undo_slot==hub_focus)d->undo_count=HP_NONE;
    hp_detail(d,p);
    return 1;
}
/* FM-1 K1 Gate and K2 Velocity on the roll's held note (app.c cb_roll_edit), as the bridge answers
   SysEx 89 and the Rhythm's own encoders edit it above. 1 when the hub took it. */
static int hp_roll_edit(unsigned step,unsigned pitch,unsigned param,int delta){
    if(direct.connected && direct.parts_parked)return 1;
    if(!direct.connected || !hp_plays(hub_focus) || step>=16)return 0;
    if(hub_focus==1 && track_two_bass_armed)return 1;
    if(hpf_busy()){direct_status("Saving parts");return 1;}
    if(hpf_recall_reading()){direct_status("Loading parts - try again");return 1;}
    struct hp_dir *d=hp_table(0);
    if(!d)return 1;
    struct hp_part *p=&d->parts[hub_focus-1];
    /* The held pad captured an absolute step. The visible bar can move
       with the clock while that pad is still down; don't edit its twin
       in the next bar. A detached FM-1 pick must not become a held edit. */
    if(!d->focus_pitch || d->focus_pitch!=pitch || d->focus_step%16u!=step)return 1;
    const unsigned at=d->focus_step;
    for(unsigned i=0;i<p->count;i++){
        struct hp_note *n=hp_at(p,i);
        if(n->step!=at || n->pitch!=pitch)continue;
        if(param==1)n->gate=(uint8_t)(cb_bound((int)n->gate+delta-1,254)+1);
        else if(param==2)n->velocity=(uint8_t)(cb_bound((int)n->velocity+delta-1,126)+1);
        if(d->undo_slot==hub_focus)d->undo_count=HP_NONE;   /* an edit since the pass: nothing to undo */
        cb_detail_step=step;cb_detail_pitch=pitch;cb_detail_gate=n->gate;cb_detail_vel=n->velocity;cb_roll_dirty=1;
        hp_show(hub_focus,127);
        return 1;
    }
    return 1;
}
static void hp_hold(unsigned status,unsigned key,unsigned v){
    if(hpf_busy() || hpf_recall_reading())return;
    struct hp_dir *d=hp_table(1);
    if(!d)return;
    struct hp_part *p=&d->parts[hub_focus-1];
    if(status==0xaa || status==0xab){
        if(v){d->focus_step=(uint8_t)(hp_bar(d,p)*16u+v-1);d->focus_pitch=d->focus_key=(uint8_t)key;}
        else if(key==d->focus_pitch || key==d->focus_key)d->focus_pitch=0;
        hp_detail(d,p);
        return;
    }
    if(status==0xac){
        if((key==d->focus_pitch || key==d->focus_key) && v-1u==d->focus_step%16u)d->focus_pitch=0;
        hp_detail(d,p);
        return;
    }
    struct hp_note *n=hp_focused(d,p,key);
    if(!n)return;
    int delta=(int)v-64;
    if(status==0xa9)n->gate=(uint8_t)(v<1?1:v);
    else if(status==0xa8)n->gate=(uint8_t)cb_bound((int)n->gate+delta-1,254)+1;
    else if(status==0xa7)n->velocity=(uint8_t)cb_bound((int)n->velocity+delta-1,126)+1;
    else if(status==0xa6){
        unsigned next=29u+(unsigned)cb_bound((int)n->pitch+delta-29,103-29);
        for(unsigned i=0;i<p->count;i++){struct hp_note *o=hp_at(p,i);if(o!=n && o->step==n->step && o->pitch==next)return;}
        d->focus_pitch=n->pitch=(uint8_t)next;
    }
    if(d->undo_slot==hub_focus)d->undo_count=HP_NONE;   /* an edit since the pass: nothing to undo */
    hp_detail(d,p);
    hp_show(hub_focus,127);
}
/* A Buddy Grid word for the Note grid of the track in front; 1 when handled here. */
static void hp_section_cue(unsigned v);
static int hp_event(unsigned status,unsigned key,unsigned v){
    if(direct.parts_parked){
        if((status>=0xa6 && status<=0xad) ||
           (status==0xaf && (key==109 || key==118 || key==120)))return 1;
        return 0;
    }
    if(status==0xaf && key==119 && (v<9 || v-8u!=hub_focus))hp_drop_focus();
    if(status==0xaf && key==120 && direct.connected){hp_section_cue(v);return 1;}
    if(hub_focus==1 && track_two_bass_armed){
        if(status==0xaf && key==118){direct_status("Use FM-1 REC for Bass");return 1;}
        if(status>=0xa6 && status<=0xad)return 1;
    }
    if(status==0xaf && key==109 && (v==1 || v==3 || v==4 || v==5))return hp_rec(hub_focus,v);
    /* AF 118, Buddy Grid's record notice for Track 2's WTS (rhythm-companion/grid.c: 1 armed, 2 capture
       off, 3 REC + PLAY), as web/jacquard-live.js gesture(v,"cr") takes it: 1 arms or ends a pass, 2 ends
       one, 3 arms. A pass that ends writes bar 1 to track 7 (hub_wts_commit). */
    if(status==0xaf && key==118 && hub_focus==1 && (v==4 || v==5))return hp_rec(1,v);
    if(status==0xaf && key==118 && hub_focus==1 && (v==1 || v==2 || v==3)){
        struct hp_dir *d=hp_table(0);
        const unsigned busy=d && d->rec_slot==1 && d->rec_state!=HP_IDLE;
        if(v==1 || busy==(v==2))hp_rec(1,busy?1:v);
        return 1;
    }
    if(!hp_plays(hub_focus))return 0;
    if(status==0xad){
        // The dock owns the part. The guest's native WTS mailbox snapshot
        // can be blank after a saved CB Parts load; it must not overwrite
        // the roll we just hydrated with hp_show(). Keep its window fields.
        if(key<32 || key==100 || key==102)return 1;   /* the dock supplies its own playhead */
        /* Buddy Grid's extra-slot Note entry emits AD 104 (base) and
           107 (pin), not necessarily a completed native WTS snapshot. */
        if((key==104 || (key==101 && v==1)) && hub_focus>=2 && track_kind[hub_focus-2]==3 && cb_page==CB_RESAMPLE && !cb_track_fx){
            cb_roll_present=1;cb_enter(CB_ROLL);hp_show(hub_focus,127);
        }
        if(key==101){if(v==1 && !cb_roll_present)hp_show(hub_focus,127);return 1;}
        if(key==103){hp_drop_focus();return 0;}                         /* leaving the Note grid: app.c closes the roll */
        if(key==107){
            struct hp_dir *d=hp_table(1);
            if(d){hp_bar(d,&d->parts[hub_focus-1]);d->pinned=!!v;}
        }
        if(key==104 || key==107)hp_show(hub_focus,127);
        return 0;                                     /* the roll view still follows the window, page and pin */
    }
    if(status==0xab && key>=29 && key<=103 && v>=1 && v<=16){hp_hold(status,key,v);hp_toggle(hub_focus,key,v-1);return 1;}
    if(status>=0xa6 && status<=0xac && key>=29 && key<=103){hp_hold(status,key,v);return 1;}
    return 0;
}
static const char *const hp_section_names[2]={"Verse","Fill"};
/* The other section's parts (a leased page); the first time, each is a copy of the part playing. */
static struct hp_part *hp_other(struct hp_dir *d){
    if(d->other_page==HP_NONE){
        uint16_t page=hp_lease();
        if(page==HP_NONE)return 0;
        d->other_page=page;
        struct hp_part *o=(struct hp_part *)track_pcm[page];
        memset(o,0,sizeof(struct hp_part)*HP_PARTS);
        for(unsigned i=0;i<HP_PARTS;i++)
            for(unsigned k=0;k<HP_PAGES;k++)o[i].pages[k]=HP_NONE;
        for(unsigned i=0;i<HP_PARTS;i++){
            struct hp_part *from=&d->parts[i];
            o[i].bars=from->bars;
            for(unsigned n=0;n<from->count;n++){
                if(hp_add(&o[i],*hp_at(from,n)) && hp_scan_put(&o[i],n,hp_scan_get(from,n)))continue;
                for(unsigned r=0;r<HP_PARTS;r++)while(o[r].count)hp_remove(&o[r],o[r].count-1);
                hp_give(page);d->other_page=HP_NONE;direct_status("Track RAM full");return 0;
            }
        }
    }
    return (struct hp_part *)track_pcm[d->other_page];
}
/* The FM-1's section band, as the bridge's SysEx 108 sets it: the amber CUE band while a cue
   waits, the mint LIVE band for a moment after a launch or a cancel. */
static void hp_band(int live,const char *a,const char *b,const char *c){
    unsigned n=0;
    for(const char *t=a;t && *t && n<sizeof cb_band-1;t++)cb_band[n++]=*t;
    for(const char *t=b;t && *t && n<sizeof cb_band-1;t++)cb_band[n++]=*t;
    for(const char *t=c;t && *t && n<sizeof cb_band-1;t++)cb_band[n++]=*t;
    cb_band[n]=0;
    cb_band_until=live?(plat_ms()+1500u)|1u:0;cb_band_rev++;
}
static void hp_cancel_band(struct hp_dir *d){hp_band(1,"Cancelled - Live: ",hp_section_names[d->live],0);}
/* Buddy Grid's section cue (AF 120), as web/section-launch.js does it over the bridge. */
static void hp_section_cue(unsigned v){
    struct hp_dir *d=hp_table(0);
    if(!d){direct_status("No synth parts to cue");return;}
    if(!d->running){direct_status("Press Play to cue a section.");return;}
    if(hpf_busy() && v){direct_status("Saving parts");return;}
    if(hpf_recall_reading() && v){direct_status("Loading parts - try again");return;}
    if(!v){direct_status(d->cue?"Cue cancelled":"No section cued");if(d->cue)hp_cancel_band(d);d->cue=0;return;}
    if(v>2)return;
    if(v-1u==d->live){if(d->cue)hp_cancel_band(d);d->cue=0;direct_status(hp_section_names[d->live]);return;}
    if(!hp_other(d))return;
    d->cue=(uint8_t)v;
    direct_status(v==2?"Fill at next bar":"Verse at next bar");
    hp_band(0,"Live: ",hp_section_names[d->live],v==2?" / Next: Fill":" / Next: Verse");
}
/* The bar line a cue waits for: every part swaps to the other section and starts at step 1. */
static void hp_launch(struct hp_dir *d){
    hp_finish_held(d); /* finish old section's gates before switching its note indices */
    struct hp_part *o=(struct hp_part *)track_pcm[d->other_page];
    for(unsigned i=0;i<HP_PARTS;i++){
        if(i || !track_two_bass_armed)hp_off(i+1,&d->parts[i],1);
        struct hp_part t=d->parts[i];d->parts[i]=o[i];o[i]=t;
        d->parts[i].pos=0;d->parts[i].clocked=0;memset(d->parts[i].voices,0,sizeof d->parts[i].voices);
    }
    d->live=(uint8_t)(d->cue-1);d->cue=0;
    if(!(d->undo_slot==1 && track_two_bass_armed))d->undo_count=HP_NONE;
    hp_drop_focus();
    direct_status(hp_section_names[d->live]);
    hp_band(1,"Live: ",hp_section_names[d->live],0);
    if(hp_plays(hub_focus) && cb_page==CB_ROLL)hp_show(hub_focus,0);
}
/* Tick zero belongs to the first F8. Do not append a silent bar at tick 95
   or advance the edit window before the next downbeat actually arrives. */
static void hp_tick(struct hp_part *p,int grow){
    if(!p->clocked){p->clocked=1;return;}
    if(++p->pos<p->bars*96u)return;
    if(grow && p->bars<HP_MAX_BARS)p->bars++;
    else p->pos=0;
}
/* The Rhythm's clock (from app.c's input loop): Start, each pulse, Stop. */
static void hp_clock(unsigned status){
    if(status==250)hp_clock_phase=0;
    if(status==248 && direct.connected && cb_led_transport)hp_clock_phase=hp_clock_phase%96u+1u;
    unsigned had=hp_table(0)!=0;
    hpf_clock_gate();
    if(direct.parts_parked==PARTS_QUEUED){
        if(status==248){
            struct hp_dir *d=hp_table(0);
            if(d)for(unsigned s=1;s<=HP_BUDDY;s++)hp_off(s,hp_active(d,s),0);
        }else if(status==250 || status==251 || status==252){
            /* A transport boundary ends the old performance, not the ambiguity.
               In particular Stop must not commit the old Track 2 record pass. */
            hub_formant_pack_retire();hp_pack_park();
        }
        return;
    }
    if(direct.parts_parked)return;
    struct hp_dir *d=hp_table(0);
    /* Cancelling a partial recall on Start may have freed its table. The
       new empty table still needs that Start for subsequent real edits. */
    if(!d && had && direct.connected && (status==250 || status==251))d=hp_table(1);
    if(!d || !direct.connected)return;
    if(status==250){
        hp_finish_held(d);d->cue=0;d->pulse=0;d->running=1;
        for(unsigned s=0;s<HP_PARTS;s++){d->parts[s].pos=0;d->parts[s].clocked=0;}
        struct hp_part *b=hp_bass(d,0);if(b){b->pos=0;b->clocked=0;}
        b=hp_buddy(0);if(b){b->pos=0;b->clocked=0;}
    }
    if(status==251)d->running=1;
    if((status==250 || status==251) && d->rec_state==HP_ARMED && d->rec_slot>=1)hp_rec_state(d,d->rec_slot,HP_RECORDING);
    if(status==252){
        if(d->cue)hp_cancel_band(d);
        d->running=0;d->cue=0;              /* a cue never survives Stop */
        for(unsigned s=1;s<=HP_BUDDY;s++)hp_off(s,hp_active(d,s),1);
        if(d->rec_state==HP_RECORDING)hp_rec_state(d,d->rec_slot,HP_IDLE);   /* Stop ends the pass, as the bridge does */
        if(cb_page==CB_ROLL && hp_roll_slot())hp_show(hub_focus,127);
        if(hp_undo_at){const unsigned u=hp_undo_at;hp_undo_at=0;hp_undo_now(d,u);}   /* stopped: a queued undo lands */
        return;
    }
    if(status!=248 || !d->running)return;
    if(hp_undo_at && d->pulse%96u==0){const unsigned u=hp_undo_at;hp_undo_at=0;hp_undo_now(d,u);}   /* the bar line */
    if(d->cue && d->other_page!=HP_NONE && d->pulse%96u==0){
        /* Like SectionLauncher.blocker(), an active take is not ready to swap.
           Skip, never transplant its held-note indices/replace pass to another section. */
        if(d->rec_state!=HP_IDLE){
            d->cue=0;
            direct_status("Cue skipped - recording");
            hp_band(1,"Recording - Live: ",hp_section_names[d->live],0);
        }else if(!hpf_busy())hp_launch(d);
    }
    d->pulse++;
    /* The hidden Track 2 phrase follows the shared clock silently, so a
       WTS/Bass switch mid-song does not restart its bar. */
    struct hp_part *hidden=track_two_bass_armed?&d->parts[0]:hp_bass(d,0);
    if(hidden)hp_tick(hidden,0);
    for(unsigned s=1;s<=HP_BUDDY;s++){
        struct hp_part *p=hp_active(d,s);
        if(!p)continue;
        hp_tick(p,d->rec_state==HP_RECORDING && d->rec_slot==s && d->rec_notes && !(hp_fixed&hp_modebit(s)));
        unsigned t=p->pos;
        hp_off(s,p,0);
        if((hp_pass&HP_PASS_REPLACE) && d->rec_state==HP_RECORDING && d->rec_slot==s && d->rec_notes && !(t%6))hp_wipe(p,t/6);
        if(t%6 || !hp_plays(s))continue;
        if(t%96==0 && cb_page!=CB_ROLL && s==hub_focus && d->rec_slot==s && d->rec_state==HP_RECORDING)
            cb_dirty=1;
        if(s==hub_focus && cb_page==CB_ROLL && !(s==1 && track_two_bass_armed))
            hp_show(s,(t/6)%16);   /* keep moving through empty steps and bars too */
        for(unsigned i=0;i<p->count;i++){
            struct hp_note n=*hp_at(p,i);
            if(n.step*6u!=t)continue;
            /* Resample is one-shot: the next hit retriggers the PCM, regardless of
               previous note gate lengths. Never exhaust the synth voice slots. */
            if(s==HP_BUDDY){   /* Buddy Play's own voices take the note; a gate releases its key */
                for(unsigned v=0;v<HP_VOICES;v++)if(!p->voices[v].pitch){
                    p->voices[v]=(struct hp_voice){(uint8_t)(n.pitch|HP_LOCAL_GATE),n.gate?n.gate:1};
                    bp_part_note(n.pitch,n.velocity);
                    if(!++d->plays_lo)d->plays_hi++;
                    break;
                }
                continue;
            }
            if(s>=2 && s<=7 && track_kind[s-2]==3){
                if(track_clips[s-2].frames && !(track_capture && track_focus==s-2)){
                    hub_note_scan(s,n.pitch,n.velocity,0,HF_SRC_PART);
                    if(!++d->plays_lo)d->plays_hi++;
                }
                continue;
            }
            for(unsigned v=0;v<HP_VOICES;v++)if(!p->voices[v].pitch){
                p->voices[v]=(struct hp_voice){(uint8_t)(n.pitch|(hub_local_synth(s)?HP_LOCAL_GATE:0u)),n.gate?n.gate:1};
                hub_note_scan(s,n.pitch,n.velocity,hp_wts(s)?hp_scan_get(p,i):0,HF_SRC_PART+v);
                if(!++d->plays_lo)d->plays_hi++;
                break;
            }
        }
    }
}
/* Host test values (app_expect "hub_part_..."): notes, plays, rec, undo_at (a queued undo's slot), replace (the part in front), the part in front's bars and
   the bar it shows, and its first note's pitch, velocity and gate (-1 without one); gate_P and
   vel_P for pitch P on step 1 of the bar shown, and step1 for how many notes that step holds. */
static int hp_is(const char *a,const char *b){return cb_str_eq(a,b);}   /* no C library on the FM-1 */
static int hp_probe(const char *what){
    struct hp_dir *d=hp_table(0);
    if(hp_is(what,"notes"))return (int)hp_total();
    if(hp_is(what,"file"))return hpf_phase();
    if(hp_is(what,"undo_at"))return hp_undo_at;
    if(hp_is(what,"fixed"))return hub_focus>=1 && hub_focus<8?!!(hp_fixed&hp_modebit(hub_focus)):-1;
    if(hp_is(what,"cursor"))return cb_roll_cursor;
    if(hp_is(what,"segments"))return cb_poly_ready?(int)cb_segment_count:0;
    if(hp_is(what,"replace"))return hub_focus>=1 && hub_focus<8?!!(hp_replace&hp_modebit(hub_focus)):-1;
    if(hp_is(what,"bass_notes")){struct hp_part *b=d?hp_bass(d,0):0;return b?b->count:0;}
    if(hp_is(what,"wts_notes"))return d?d->parts[0].count:0;
    if(hp_is(what,"buddy_notes")){struct hp_part *b=hp_buddy(0);return b?b->count:0;}
    if(hp_is(what,"buddy_bars")){struct hp_part *b=hp_buddy(0);return b?b->bars:0;}
    if(hp_is(what,"buddy_pitch")){struct hp_part *b=hp_buddy(0);return b && b->count?hp_at(b,0)->pitch:-1;}
    if(hp_is(what,"buddy_step")){struct hp_part *b=hp_buddy(0);return b && b->count?hp_at(b,0)->step:-1;}
    if(hp_is(what,"buddy_gate")){struct hp_part *b=hp_buddy(0);return b && b->count?hp_at(b,0)->gate:-1;}
    if(!d)return hp_is(what,"plays") || hp_is(what,"rec")?0:-1;
    if(hp_is(what,"plays"))return d->plays_lo+256*d->plays_hi;
    if(hp_is(what,"rec"))return d->rec_state;
    if(hp_is(what,"section"))return d->live+1;
    if(hp_is(what,"cue"))return d->cue;
    struct hp_part *p=hub_focus>=1 && hub_focus<8?hp_active(d,hub_focus):0;
    if(p && hp_is(what,"bars"))return p->bars;
    if(p && hp_is(what,"view_bar"))return hp_bar(d,p);
    if(!p || !p->count)return -1;
    /* "gate_60" / "velocity_60": that pitch's note on step 1 of the bar shown; "step1": how many */
    unsigned want=0,field=hp_is(what,"step1")?3:0;
    if(!field && what[0]=='g' && what[1]=='a' && what[2]=='t' && what[3]=='e' && what[4]=='_'){field=1;what+=5;}
    else if(!field && what[0]=='v' && what[1]=='e' && what[2]=='l' && what[3]=='_'){field=2;what+=4;}
    else if(!field && what[0]=='s' && what[1]=='c' && what[2]=='a' && what[3]=='n' && what[4]=='_'){field=4;what+=5;}
    if(field){
        if(field!=3)while(*what>='0' && *what<='9')want=want*10u+(unsigned)(*what++-'0');
        unsigned step=hp_bar(d,p)*16u;
        int count=0;
        for(unsigned i=0;i<p->count;i++){
            struct hp_note *o=hp_at(p,i);
            if(o->step!=step)continue;
            count++;
            if(field!=3 && o->pitch==want)return field==1?o->gate:field==2?o->velocity:(int)hp_scan_get(p,i);
        }
        return field==3?count:-1;
    }
    struct hp_note n=*hp_at(p,0);
    return hp_is(what,"pitch")?n.pitch:hp_is(what,"velocity")?n.velocity:hp_is(what,"gate")?n.gate:-1;
}
