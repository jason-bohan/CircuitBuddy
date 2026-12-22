/* SPDX-License-Identifier: MPL-2.0 */
/* Recorded parts for Tracks 3-8 on the hub (hub roadmap item 8): the FM-1 hosts the Rhythm
   and no laptop bridge runs, so the FM-1 keeps each engine track's notes itself, as
   web/engine-slots.js keeps its phrase over the bridge.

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
   Not yet: record from the keys, held-step edits (AA, AC, A6-A9), more than one bar, chords
   beyond four notes a step, the section cue and saving parts to the card. */
enum { HP_PARTS = 6, HP_PAGES = 4, HP_NOTES_PAGE = TRACK_BLOCK * 2 / 4, HP_VOICES = 8,
       HP_LEASED = 2, HP_NONE = 0xffff, HP_GATE = 5, HP_VELOCITY = 96, HP_STEP_NOTES = 4 };
struct hp_note { uint8_t step, pitch, velocity, gate; };
struct hp_voice { uint8_t pitch, left; };
struct hp_part {
    uint16_t pages[HP_PAGES], count;
    uint8_t bars, shown;
    struct hp_voice voices[HP_VOICES];
};
struct hp_dir {                       /* the directory page: must fit 256 bytes */
    uint16_t pulse;
    uint8_t running, base, plays_lo, plays_hi, spare[2];
    struct hp_part parts[HP_PARTS];
};
_Static_assert(sizeof(struct hp_dir) <= TRACK_BLOCK * 2, "the part table fits one pool page");
static uint16_t hp_dir_page = HP_NONE;   /* the only static RAM parts use */

static uint16_t hp_lease(void){
    for(unsigned i=0;i<TRACK_POOL;i++)if(!track_used[i]){track_used[i]=HP_LEASED;return (uint16_t)i;}
    return HP_NONE;
}
static void hp_give(uint16_t page){if(page<TRACK_POOL && track_used[page]==HP_LEASED)track_used[page]=0;}
static struct hp_dir *hp_table(int make){
    if(hp_dir_page==HP_NONE){
        if(!make || (hp_dir_page=hp_lease())==HP_NONE)return 0;
        memset(track_pcm[hp_dir_page],0,sizeof track_pcm[0]);
        struct hp_dir *d=(struct hp_dir *)track_pcm[hp_dir_page];
        for(unsigned p=0;p<HP_PARTS;p++){for(unsigned k=0;k<HP_PAGES;k++)d->parts[p].pages[k]=HP_NONE;d->parts[p].bars=1;}
        d->base=60;
    }
    return (struct hp_dir *)track_pcm[hp_dir_page];
}
static struct hp_note *hp_at(struct hp_part *p,unsigned i){
    return (struct hp_note *)track_pcm[p->pages[i/HP_NOTES_PAGE]] + i%HP_NOTES_PAGE;
}
/* The part's slot 2..7 has an engine that plays notes (not Resample). */
static int hp_plays(unsigned slot){
    if(slot<2 || slot>7)return 0;
    unsigned kind=track_kind[slot-2];
    return kind==2 || (kind>=4 && kind<=7);
}
static int hp_add(struct hp_part *p,struct hp_note n){
    unsigned page=p->count/HP_NOTES_PAGE;
    if(page>=HP_PAGES)return 0;
    if(p->pages[page]==HP_NONE && (p->pages[page]=hp_lease())==HP_NONE)return 0;
    *hp_at(p,p->count++)=n;return 1;
}
static void hp_remove(struct hp_part *p,unsigned i){
    *hp_at(p,i)=*hp_at(p,--p->count);
    unsigned keep=(p->count+HP_NOTES_PAGE-1)/HP_NOTES_PAGE;
    for(unsigned k=keep;k<HP_PAGES;k++)if(p->pages[k]!=HP_NONE){hp_give(p->pages[k]);p->pages[k]=HP_NONE;}
}
static unsigned hp_total(void){
    struct hp_dir *d=hp_table(0);unsigned n=0;
    if(d)for(unsigned p=0;p<HP_PARTS;p++)n+=d->parts[p].count;
    return n;
}
/* The FM-1's roll page for the part in front: one note per step, as SysEx 57 carries it. */
static void hp_show(unsigned slot,unsigned cursor){
    struct hp_dir *d=hp_table(0);
    uint8_t m[45]={0x7d,0x43,0x42,57,4,0,0,0,0,(uint8_t)cursor,0,0,1};
    if(d){
        struct hp_part *p=&d->parts[slot-2];
        for(unsigned i=0;i<p->count;i++){
            struct hp_note n=*hp_at(p,i);
            if(n.step<16 && !m[13+2*n.step]){m[13+2*n.step]=n.pitch;m[14+2*n.step]=n.gate>96?96:n.gate;}
        }
        p->shown=1;
    }
    cb_live_roll(m,sizeof m);
}
static void hp_toggle(unsigned slot,unsigned pitch,unsigned step){
    struct hp_dir *d=hp_table(1);
    if(!d){direct_status("Track RAM full");return;}
    struct hp_part *p=&d->parts[slot-2];
    unsigned at_step=0;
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
/* A Buddy Grid word for the Note grid of the track in front; 1 when handled here. */
static int hp_event(unsigned status,unsigned key,unsigned v){
    if(!hp_plays(hub_focus))return 0;
    if(status==0xad){
        if(key==103)return 0;                         /* leaving the Note grid: app.c closes the roll */
        if(key==104 || key==107){hp_show(hub_focus,127);return 1;}
        return 1;
    }
    if(status==0xab && key>=29 && key<=103 && v>=1 && v<=16){hp_toggle(hub_focus,key,v-1);return 1;}
    if(status>=0xa6 && status<=0xac && key>=29 && key<=103)return 1;   /* held-step edits: not yet */
    return 0;
}
static void hp_off(unsigned slot,struct hp_part *p,int all){
    for(unsigned v=0;v<HP_VOICES;v++){
        struct hp_voice *s=&p->voices[v];
        if(s->pitch && (all || !s->left || !--s->left)){hub_note(slot,s->pitch,0);s->pitch=0;}
    }
}
/* The Rhythm's clock (from app.c's input loop): Start, each pulse, Stop. */
static void hp_clock(unsigned status){
    struct hp_dir *d=hp_table(0);
    if(!d || !direct.connected)return;
    if(status==250){d->pulse=0;d->running=1;}
    if(status==251)d->running=1;
    if(status==252){
        d->running=0;
        for(unsigned s=2;s<8;s++)hp_off(s,&d->parts[s-2],1);
        return;
    }
    if(status!=248 || !d->running)return;
    unsigned pulse=d->pulse++;
    for(unsigned s=2;s<8;s++){
        struct hp_part *p=&d->parts[s-2];
        hp_off(s,p,0);
        if(!p->count || !hp_plays(s))continue;
        unsigned t=pulse%(p->bars*96u);
        if(t%6)continue;
        for(unsigned i=0;i<p->count;i++){
            struct hp_note n=*hp_at(p,i);
            if(n.step*6u!=t)continue;
            for(unsigned v=0;v<HP_VOICES;v++)if(!p->voices[v].pitch){
                p->voices[v]=(struct hp_voice){n.pitch,n.gate?n.gate:1};
                hub_note(s,n.pitch,n.velocity);
                if(!++d->plays_lo)d->plays_hi++;
                break;
            }
        }
        if(s==hub_focus && cb_page==CB_ROLL && p->shown)hp_show(s,(t/6)%16);
    }
}
static unsigned hp_plays_count(void){
    struct hp_dir *d=hp_table(0);
    return d?d->plays_lo+256u*d->plays_hi:0;
}
