/* CircuitBuddy control-surface prototype for the Arrhythmia module host. */
/* The pattern mailbox shares the 15 KiB module area with code. */
#ifdef __clang__
#pragma clang attribute push (__attribute__((minsize)), apply_to=function)
#endif
/* SDK hook (module_common.h): note_port's record flag, evaluated inside the SDK's
 * note_port(t, ...) where `t` is the 0-based track. Keep live drum 7 out of the
 * legacy synth lane. It must stay an object-like macro that reads `t`. */
#define MC_NOTE_REC (t==6u ? 0u : 1u)
#include <module_common.h>
#include "../firmware/slot-colours.h"
#include "dock-log.h"
MC_CAPABILITY(3, 0x3f4);
/* Mutable musical parameters in the standard CRM2 image. The bridge uses the
 * SDK module loader and verifies the image checksum before restarting it. */
__asm__(".pushsection .text\n.balign 4\n.ascii \"CBJQ0001\"\n.space 56\n.ascii \"CBPOLY01\"\n.space 48\n.ascii \"CBGATE01\"\n.space 48\n.popsection");
struct clip_note { uint8_t pitch, velocity, gate; };
struct import { uint8_t magic[8]; uint32_t generation; uint8_t pattern, enabled, base, page; struct clip_note note[16]; };
#define TAKE ((const volatile struct import *)0x420u)
enum { JQ=6, SET_PITCH=1, TUNE, VELOCITY, DURATION, DRUM_HIT, DRUM_CLEAR, DRUM_VELOCITY, ABS_GATE };
struct clip_status { uint32_t tag, generation; uint8_t pattern, capture, result, base, page, safe, running, pulse; };
#define STATUS ((volatile struct clip_status *)0x3d0u)
#define MAILBOX ((volatile uint32_t *)0x3f4u)

enum {
    BUTTON_SAMPLE = 8, BUTTON_NOTE = 9, BUTTON_VELOCITY = 10, BUTTON_PATTERNS = 13,
    BUTTON_MIXER = 14, BUTTON_DOWN = 19, BUTTON_UP = 20, BUTTON_SAVE = 25, BUTTON_PROJECTS = 26
};
enum { HOLD_FRAMES = 33 }; /* approximately 350 ms at the host's 94 Hz */

struct press {
    uint8_t active:1, track:3, page:3, piano:1;
    uint8_t age:6, edit:2;
    uint8_t velocity;
};
struct change { uint32_t generation; uint8_t track:3, action:5; uint8_t step, velocity, pattern; };
struct grid {
    /* The most used bytes first: Thumb loads a byte at offsets 0-31 in two bytes. */
    uint8_t edit, synth_selected, page, base, pulse, engine_slot, count, follow;
    uint8_t mixer_button, marked, chord_used, error, drum_arm, capture, playing, layout_edit;
    uint8_t head, exit_requested, sample_down, rec_down, play_down, layout_tx, eligible, drum_wait;
    uint8_t cue_next, shape, ready, bank, syncing_edit, slot_rec, acid, stop_timer;
    uint8_t pad_led[96], page_led[8];
    uint8_t steps[8][8]; /* [track][page], one bit per step */
    struct press held[32];
    uint8_t voices[8];
    uint8_t op, sequence, pattern[8], start[8], end[8];
    uint8_t delay, dirty;
    uint8_t cue_hold; /* Patterns: 1 held, 2 held and a section pad tapped */
    uint8_t naming; /* in alignment padding, preserves all host offsets */
    uint32_t generation;
    struct change queue[16];
    uint32_t bar_steps;
    uint8_t row_notice; /* 1..8 = drum row, 9 = FM-1 Jacquard */
    uint8_t last_drum;
    uint8_t engine_held,engine_browsed,engine_hold;
    int8_t engine_delta;
    struct clip_note note[16];
    uint8_t imported, import_write;
    uint8_t background, remaining, sounding, record_notice;
    uint8_t roll_active, roll_dirty, roll_index, roll_cursor, roll_view, roll_refresh, roll_selection;
    uint8_t replace, kit_notice, touched;
    uint8_t kit_mask,kit_sent,kit_state_sent;
    uint8_t kit_pos[8],layout_save;
    uint8_t cue_live; /* live section 0 Verse/1 Fill; cue_next is 1 while the other one waits for the bar line */
    uint32_t swept[8];
    uint32_t drawn[2]; /* synth slots 3-8, Note view: notes drawn here, one bit per pad, per page */
    uint8_t chord[16][3], chord_gate[16][3];
    uint8_t roll_pin, pending_kit, pending_velocity, kit_bars_sent;
    uint32_t slot_inks; /* One palette index per nibble. */
    /* acid: Velocity in the slot keyboard plays Arrhythmia's engine on track 8
     * (the 303) instead of the FM-1, and the knobs turn its macros 1-8. */
    uint8_t acid_base, acid_note, acid_show, acid_knob, ui_t8;
    uint8_t macro[8]; /* last value sent per macro; 64 = the preset as designed */
    uint8_t layout_sound, custom_pick;
    uint8_t project_seen; /* last applied-project sample: 128 | slot | load parity << 6, 0 unknown */
    uint32_t physical; /* down edges, including pads with no musical action */
};
_Static_assert(sizeof(struct grid) <= 0x3d0 - MC_RAM, "module RAM budget");
/* An opaque base: the compiler keeps it in a register and reaches fields by
 * offset instead of building every field's absolute address. */
static inline struct grid *grid_base(void){struct grid *g;__asm__("":"=r"(g):"0"(MC_RAM));return g;}
#define GRID (grid_base())

/* The module loader accepts position-independent .text only. Keep the SDK
 * pad map, the number-button lights and the slot inks in one PC-relative
 * table and read it in place: RAM holds state only. */
struct map { uint8_t pad_led[96], page_led[8], colour[8][3]; };
static __attribute__((noinline)) const struct map *map(void) {
    const struct map *m;
    __asm__("adr %0, 1f\n b 2f\n .balign 4\n 1:\n"
            ".word 0x18272625,0x65641a19,0x59586766,0x9f9e9d9c\n"
            ".word 0xcbca9190,0xcfcecdcc,0x5a101f1e,0x5e5d5c5b\n"
            ".word 0x5251505f,0x95949392,0x89889796,0xc5c4c38a\n"
            ".word 0x53161514,0x57565554,0x4b4a4948,0x8e8d8c8b\n"
            ".word 0x8281808f,0xbbbab983,0x4c0c0b0a,0x404f4e4d\n"
            ".word 0x44434241,0x87868584,0x7b7a7978,0xb1b0bf7c\n"
            /* Green channel for each numbered button, in physical order, then the slot inks. */
            ".byte 45,32,111,98,167,154,210,213\n"
#define INIT_INK(i,r,g,b) ".byte " #r "," #g "," #b "\n"
            BUDDY_SLOT_PALETTE(INIT_INK)
#undef INIT_INK
            ".balign 2\n 2:" : "=r"(m));
    return m;
}

void init(uint8_t *leds) {
    for (unsigned i=0;i<sizeof(struct grid);i++) ((volatile uint8_t *)GRID)[i]=0;
    MAILBOX[0]=0;
    mc_clear(leds);
    unsigned enabled=TAKE->enabled; /* the bridge writes the take before the module starts */
    for(unsigned i=0;i<26;i++)((uint32_t *)GRID->pad_led)[i]=((const uint32_t *)map())[i];
    GRID->slot_inks=0x76543210u;
    GRID->edit = 1;
    GRID->follow=1;
    GRID->pulse=255;
    GRID->base=60;
    GRID->acid_base=36;
    if(enabled==2 || enabled==3 || enabled==5){
        const volatile uint8_t *extra=(const volatile uint8_t *)0x468u;
        const volatile uint8_t *gates=(const volatile uint8_t *)0x4a0u;
        for(unsigned i=0;i<48;i++){
            ((uint8_t *)GRID->chord)[i]=extra[i];
            ((uint8_t *)GRID->chord_gate)[i]=gates[i]?gates[i]:5;
        }
    }
    ((volatile uint16_t *)0x3e0u)[0]=(uint16_t)(unsigned long)GRID->note;
    for(unsigned i=0;i<8;i++){GRID->kit_pos[i]=20+i%4+8*(i/4);GRID->macro[i]=64;}
    if(enabled==3 && TAKE->note[0].velocity==77){
        uint32_t used=0;unsigned valid=TAKE->note[0].gate<5;
        for(unsigned i=0;i<8 && valid;i++){unsigned p=TAKE->note[i].pitch;
            if(p>=32 || (used&(1u<<p)))valid=0;else used|=1u<<p;}
        if(valid){for(unsigned i=0;i<8;i++)GRID->kit_pos[i]=TAKE->note[i].pitch;
            GRID->shape=TAKE->note[0].gate;GRID->layout_tx=1;}
    }
    STATUS->tag=0x3153514au; STATUS->capture=0; STATUS->result=0; STATUS->safe=0;
    if(enabled==3){
        GRID->edit=0;GRID->drum_arm=TAKE->base&1;GRID->drum_wait=(TAKE->base>>1)&1;
        GRID->replace=(TAKE->base>>2)&1;GRID->last_drum=TAKE->page&7;GRID->kit_notice=GRID->last_drum+1;
    }
    if((enabled==1 || enabled==2)){
        GRID->engine_slot=1;
        GRID->synth_selected=1;
        GRID->base=TAKE->base;
        GRID->page=TAKE->page&1;
    }
    /* Go CR (#504): the bridge restarts the grid in one synth slot's Note view
     * at the FM-1 note's page and pitch window. Page byte: bit 0 page, bits 1-3
     * slot, bit 4 running. Follow is off so the window holds while it plays. */
    unsigned view=TAKE->page,slot=(view>>1)&7;
    if(enabled==6 && slot>=2){
        GRID->engine_slot=slot;GRID->page=view&1;GRID->base=TAKE->base;GRID->follow=0;GRID->playing=(view>>4)&1;
        GRID->row_notice=8+slot;
        for(unsigned s=0;s<16;s++){unsigned row=GRID->base+3u-TAKE->note[s].pitch;
            if(TAKE->note[s].velocity && row<4)GRID->drawn[s>>3]|=1u<<(row*8+s%8);}
    }
}

static __attribute__((noinline)) unsigned pattern_host(void) { return mc_abi()>=4; }
/* One checked caller for the ABI-3 words: 4 note_port, 5 param, 6 ui, 7 midi.
 * note_port records like a front-panel pad, except live drum 7 (MC_NOTE_REC). */
static __attribute__((noinline)) unsigned host(unsigned word,unsigned a,unsigned b,unsigned c) {
    const volatile uint32_t *h=(const volatile uint32_t *)0x0806a570u;
    if(mc_abi()<3)return 0;
    uint32_t fn=h[word];if(!(fn&1)||fn<0x08000001u||fn>=0x08080000u)return 0;
    return ((uint32_t(*)(uint32_t,uint32_t,uint32_t,uint32_t))fn)(a,b,c,a!=6);
}
static __attribute__((noinline)) unsigned midi(unsigned msg) {
    return pattern_host() && host(7,msg,0,0);
}
#undef mc_note_port
#define mc_note_port(t,n,v) host(4,t,n,v)
/* #520: the project the Rhythm has applied, for the FM-1 after a USB replug. Host 7474:
 * the stock project controller (as Arrhythmia's tm_attach finds it) holds the loaded
 * slot, which moves only when a project loads (Renode, docs/LINKED_ROUTE_TESTS.md);
 * Arrhythmia's track-modes block counts the loads, same-slot reloads included.
 * 0 when anything doesn't check out. */
#define TM_BLOCK 0x2004f440u
/* Prove the whole span before reading an SRAM observer. */
static inline unsigned valid_span(uint32_t p,uint32_t off){
    return !(p&3u) && p-0x20000000u<=0x4fffcu-off;
}
static inline uint32_t peek(uint32_t p,uint32_t off){
    return valid_span(p,off) ? *(volatile uint32_t *)(p+off) : 0;
}
static unsigned applied_project(void){
    uint32_t P=peek(peek(peek(peek(0x20006eecu,0),0),0x38),0)-4u;
    const volatile uint32_t *tm=(const volatile uint32_t *)TM_BLOCK;
    const volatile uint32_t *pc=(const volatile uint32_t *)P;
    uint32_t gen=tm[3];
    if(!valid_span(P,0x44) || pc[0]!=0x08066f64u || tm[0]!=0x54524d54u || tm[1]!=P)return 0;
    /* 7474 observer field 11: bit 11 selects +12 or +16;
     * the old fixed word can stay at the other project's slot (#1269). */
    uint32_t o=pc[17];
    if(!valid_span(o,16))return 0;
    const volatile uint32_t *obs=(const volatile uint32_t *)o;
    uint32_t flags=obs[1],index=3+((flags>>11)&1u),buf=obs[index];
    if(!valid_span(buf,44))return 0;
    uint32_t slot=*(volatile uint8_t *)(buf+44);
    return slot<64 && flags==obs[1] && buf==obs[index] && o==pc[17]
        && gen==tm[3] ? 128u|slot|(gen&1u)<<6 : 0;
}
static __attribute__((noinline)) void release_synth(void){
    if(GRID->sounding && midi(0x8eu | ((unsigned)GRID->sounding<<8)))GRID->sounding=0;
}

static int chord_index(unsigned step,unsigned pitch){
    for(unsigned i=0;i<3;i++)if(GRID->chord[step][i]==pitch)return (int)i;return -1;
}
static unsigned kit_track(unsigned pad){
    for(unsigned track=0;track<8;track++)if(GRID->kit_pos[track]==pad)return track;
    return 8;
}
/* Synth slots 3-8, Sample view: two octaves as a keyboard, two rows each
 * (black keys above white). Semitone above the lower C, or -1 for a gap. */
static int piano_key(unsigned pad){
    unsigned col=pad%8,row=pad/8;int semitone;
    if(row&1)semitone=2*col-(col>=3)-(col==7);
    else{if(col==0||col==3||col==7)return -1;semitone=2*col-1-(col>=4);}
    return semitone+(row<2?12:0);
}
static unsigned kit_pad(unsigned pad){return kit_track(pad)<8;}
static void place_kit(unsigned shape,unsigned anchor){
    unsigned width=shape==1?3:shape==2?8:shape==3?2:4;
    unsigned height=(8+width-1)/width,x=anchor%8,y=anchor/8;
    if(x>8-width)x=8-width;if(y>4-height)y=4-height;
    for(unsigned i=0;i<8;i++)GRID->kit_pos[i]=8*(y+i/width)+x+i%width;
    GRID->shape=shape;GRID->layout_tx=1;
}
/* The layout travels on AF 56..66, apart from the AF 80..87 knob turns:
 * 56..63 pad positions, 64 shape, 65 edit/sound, 66 save. */
#define LAYOUT_CC 56u
static void layout_messages(void){
    for(unsigned budget=0;GRID->layout_tx && budget<2;budget++){
        unsigned i=GRID->layout_tx-1;
        unsigned value=i<8?GRID->kit_pos[i]:i==8?GRID->shape:i==9?(GRID->layout_edit?1+GRID->layout_sound:0):GRID->layout_save;
        if(!midi(0xafu|((LAYOUT_CC+i)<<8)|(value<<16)))return;
        if(++GRID->layout_tx>11){GRID->layout_tx=GRID->layout_save=0;}
    }
}
static uint8_t limit(int v,int lo,int hi);
static __attribute__((noinline)) void queue_push(unsigned track,unsigned step,unsigned action,unsigned velocity){
    if(GRID->count>=16){GRID->error=94;return;}
    struct change *entry=&GRID->queue[(GRID->head+GRID->count)&15];
    entry->generation=GRID->generation;entry->track=track;entry->action=action;
    entry->pattern=GRID->pattern[track];entry->step=step;entry->velocity=velocity;GRID->count++;
}
static void drum_change(unsigned track,unsigned step,unsigned action,unsigned velocity){
    if(track==JQ && GRID->marked){
        unsigned value=action==DRUM_VELOCITY?limit((int8_t)velocity+64,1,127):action==DRUM_CLEAR?0:velocity;
        midi((action==DRUM_VELOCITY?0xa2u:0xa3u)|(step<<8)|(value<<16));return;
    }
    if(!(GRID->ready&(1u<<track))){GRID->error=94;return;}
    queue_push(track,step,action,velocity);
}
static unsigned playing_step(unsigned track);
/* The transport supplies 96 pulses per bar. Use its position even when the
 * display skips a frame; rendering never clocks or triggers a drum. */
void clock(uint8_t *leds,uint32_t event,uint32_t pos,uint32_t bpm) {
    (void)leds; (void)bpm;
    if (event==1 || event==3) {
        release_synth();
        if(event==3){
            GRID->drum_arm=0;
            GRID->drum_wait=0;
            GRID->pending_kit=0;
            GRID->slot_rec=0;
        }
        GRID->cue_next=0; /* the bridge launcher drops a cue on Start and Stop */
        if(event==3 && GRID->capture){GRID->capture=0;GRID->record_notice=2;}
        GRID->playing=event==1;
        GRID->bar_steps=0;
        GRID->pulse=255;
    } else if (event==2 && GRID->playing && (pos&255)<96) {
        unsigned pulse=pos&255;
        if(GRID->pulse==pulse)return;
        if(GRID->sounding && (!GRID->remaining || !--GRID->remaining))release_synth();
        if(GRID->marked && pulse%6==0){
            struct clip_note n=GRID->note[pulse/6];
            if(n.velocity){
                release_synth();
                if(midi(0x9eu | ((unsigned)n.pitch<<8) | ((unsigned)n.velocity<<16))){
                    GRID->sounding=n.pitch;GRID->remaining=n.gate;
                }
            }
        }
        if (GRID->pulse!=255 && pulse<GRID->pulse){GRID->bar_steps+=16;
            if(GRID->cue_next){GRID->cue_next=0;GRID->cue_live^=1;}}
        GRID->pulse=pulse;
        if(GRID->pending_kit){unsigned t=GRID->pending_kit-1;GRID->pending_kit=0;
            GRID->touched|=1u<<t;unsigned s=playing_step(t);GRID->swept[t]|=1u<<s;
            drum_change(t,s,DRUM_HIT,GRID->pending_velocity);}
        if(GRID->drum_arm && !GRID->drum_wait && GRID->replace && pulse%6==0){
            for(unsigned t=0;t<8;t++)if(GRID->touched&(1u<<t)){
                unsigned s=playing_step(t);unsigned bit=1u<<s;
                if(!(GRID->swept[t]&bit)){GRID->swept[t]|=bit;
                    if((t==JQ && GRID->marked) || (GRID->steps[t][s/8]&(1u<<(s%8))))drum_change(t,s,DRUM_CLEAR,0);}
            }
        }
    }
}

static unsigned playing_step(unsigned track) {
    unsigned start=GRID->start[track];
    unsigned length=1+((GRID->end[track]-start)&31u);
    unsigned elapsed=GRID->bar_steps+GRID->pulse/6;
    return (start+elapsed%length)&31u;
}

static void offer(unsigned op) {
    volatile struct mc_pw_req *q=mc_pw_block();
    q->magic=MC_PW_MAGIC;
    q->zero=q->zero2=0;
    q->op=GRID->op=op;
    q->seq=++GRID->sequence;
    mc_dmb();
    MAILBOX[0]=(MC_PW_P<<24)|((unsigned)q->seq<<16);
}

static void discard_change(void) {
    GRID->head=(GRID->head+1)&15;
    GRID->count--;
}

/* Keep snapshot code out of frame to leave room for the observer checks. */
static __attribute__((noinline)) void take_snapshot(volatile struct mc_pw_ent *e, unsigned written) {
    unsigned t=e->track;
    GRID->pattern[t]=e->pattern;
    GRID->start[t]=e->old_set>>8;
    GRID->end[t]=e->old_set&31;
    GRID->ready |= 1u<<t;
    if(t==JQ){
        volatile uint8_t (*v)[5]=written?e->neu:e->old;
        unsigned marker=v[16][0]==74 && v[17][0]==81 && v[18][0]==55 && v[19][0]==49;
        unsigned empty=1,tail_empty=1;
        for(unsigned s=0;s<32;s++)if(v[s][1]){empty=0;if(s>=16)tail_empty=0;}
        GRID->eligible=e->old_set==15 && tail_empty && (empty||marker);
        GRID->marked=marker && GRID->eligible;
        MAILBOX[1]=GRID->marked ? (MC_SE_MAGIC<<16)|(1u<<JQ) : 0;
        for(unsigned s=0;s<16;s++){
            struct clip_note *n=&GRID->note[s];
            unsigned pitch=v[s][0]>=12?v[s][0]-12:0;
            unsigned velocity=GRID->marked && v[s][1]?v[s][2]:0;
            if ((velocity!=0)!=(n->velocity!=0) || (velocity && (pitch!=n->pitch || v[16+s][2]!=n->gate)))
                GRID->roll_dirty=1;
            n->pitch=pitch;n->velocity=velocity;
            n->gate=v[16+s][2];
        }
        STATUS->generation=GRID->generation; STATUS->pattern=e->pattern;
    }
    for (unsigned page=0;page<4;page++) {
        unsigned bits=0;
        for (unsigned k=0;k<8;k++) {
            unsigned s=8*page+k;
            if (written ? e->neu[s][1] : e->old[s][1]) bits |= 1u<<k;
        }
        GRID->steps[t][page]=bits;
    }
}

static void mark_clip(volatile struct mc_pw_ent *e){
    e->neu[16][0]=74;e->neu[17][0]=81;e->neu[18][0]=55;e->neu[19][0]=49;
}
static __attribute__((noinline)) void write_step(volatile uint8_t *v,unsigned pitch,unsigned vel){
    v[0]=pitch;v[1]=1;v[2]=vel;v[3]=7;v[4]&=0xc1;
}
static void put_note(volatile struct mc_pw_ent *e,unsigned s,struct clip_note n){
    volatile uint8_t *v=e->neu[s];
    if(!n.velocity){v[1]=0;return;}
    write_step(v,n.pitch+12,n.velocity);
    e->neu[16+s][2]=n.gate;
}
static __attribute__((noinline)) uint8_t limit(int v,int lo,int hi){return v<lo?lo:v>hi?hi:v;}

static unsigned in_loop(unsigned track,unsigned step) {
    return ((step-GRID->start[track])&31u)<=((GRID->end[track]-GRID->start[track])&31u);
}

static void service_pattern(void) {
    volatile struct mc_pw_req *q=mc_pw_block();
    struct change *c=&GRID->queue[GRID->head];
    if (GRID->op) {
        unsigned reply=MAILBOX[0];
        if (reply>>24!=MC_PW_D || ((reply>>16)&255)!=GRID->sequence) return;
        mc_dmb();
        unsigned op=GRID->op, result=reply&65535;
        GRID->op=0;
        MAILBOX[0]=0;
        if (result!=MC_PW_OK) {
            if(GRID->import_write){
                GRID->import_write=0;
                GRID->imported=result!=MC_PW_BUSY;
                STATUS->result=GRID->imported?3:0;
            }
            if (result!=MC_PW_BUSY && GRID->syncing_edit) {
                discard_change();
                GRID->exit_requested=0;
            }
            if (result!=MC_PW_BUSY) GRID->error=94;
            GRID->delay=3;
            return;
        }
        if (q->gen!=GRID->generation) {
            if(GRID->generation || (TAKE->enabled && q->gen!=TAKE->generation))
                for(unsigned i=0;i<48;i++)((uint8_t *)GRID->chord)[i]=0;
            GRID->ready=0;GRID->marked=0;release_synth();
        }
        GRID->generation=q->gen;
        for (unsigned i=0;i<q->n;i++) take_snapshot(&q->e[i],op==MC_PW_WRITE);
        if (op==MC_PW_WRITE) {
            if(GRID->import_write){GRID->import_write=0;STATUS->result=2;}
            else discard_change();
            GRID->dirty=1;
        } else if((TAKE->enabled==1 || TAKE->enabled==2) && !GRID->imported && q->n==1 && q->e[0].track==JQ){
            GRID->imported=1;
            if(!GRID->eligible || q->gen!=TAKE->generation || q->e[0].pattern!=TAKE->pattern){STATUS->result=3;}
            else {
                for(unsigned s=0;s<16;s++){
                    struct clip_note n=TAKE->note[s];
                    if(!n.velocity){if(TAKE->enabled==2)put_note(&q->e[0],s,n);continue;}
                    if(n.pitch<29||n.pitch>103||n.velocity>127||!n.gate||n.gate>96){STATUS->result=3;return;}
                    put_note(&q->e[0],s,n);
                }
                mark_clip(&q->e[0]);GRID->import_write=1;offer(MC_PW_WRITE);return;
            }
        } else if (GRID->syncing_edit) {
            if (q->gen==c->generation && q->e[0].pattern==c->pattern && in_loop(c->track,c->step)) {
                volatile uint8_t *step=q->e[0].neu[c->step];
                unsigned action=GRID->queue[GRID->head].action;
                if(action==DRUM_VELOCITY){
                    if(!step[1]){discard_change();return;}
                    step[2]=limit(step[2]+(int8_t)c->velocity,1,127);
                }else if(action==DRUM_HIT || action==DRUM_CLEAR){
                    if(action==DRUM_CLEAR)step[1]=0;
                    else {if(!step[1])write_step(step,72,c->velocity);else step[2]=c->velocity;}
                }else if(action && c->track==JQ){
                    if(!GRID->eligible){
                        discard_change();
                        GRID->error=94;
                        return;
                    }
                    struct clip_note n=GRID->note[c->step];
                    int delta=(int8_t)c->velocity;
                    if(action==SET_PITCH){
                        if(!n.velocity)n.gate=5;
                        n.velocity=n.velocity && n.pitch==c->velocity ? 0 : (n.velocity?n.velocity:96);
                        if(!n.gate||!GRID->marked)n.gate=5;
                        n.pitch=c->velocity;
                    }else if(!n.velocity){discard_change();return;}
                    else if(action==TUNE)n.pitch=limit(n.pitch+delta,29,103);
                    else if(action==VELOCITY)n.velocity=limit(n.velocity+delta,1,127);
                    else n.gate=action==ABS_GATE?c->velocity:limit(n.gate+delta,1,96);
                    mark_clip(&q->e[0]);put_note(&q->e[0],c->step,n);
                }else if(c->track==JQ && GRID->marked){
                    discard_change();
                    GRID->error=94;
                    return;
                }
                else if (step[1]) step[1]=0;
                else write_step(step,72,c->velocity);
                offer(MC_PW_WRITE);
                return;
            }
            discard_change();
            GRID->error=94;
            GRID->exit_requested=0;
        } else GRID->delay=12;
    }
    if (!GRID->count && GRID->exit_requested) return;
    if (GRID->delay && !GRID->count) { GRID->delay--; return; }
    GRID->syncing_edit=GRID->count!=0;
    unsigned read_synth=GRID->synth_selected || ((TAKE->enabled==1||TAKE->enabled==2) && !GRID->imported);
    unsigned bank=GRID->bank;
    if(!GRID->syncing_edit && !GRID->edit && !GRID->synth_selected)bank=(GRID->background++&1)*4;
    else if(!GRID->syncing_edit && !read_synth && bank==0)read_synth=GRID->background++&1;
    q->n=GRID->syncing_edit || read_synth ? 1 : 4;
    for (unsigned i=0;i<q->n;i++) {
        q->e[i].track=GRID->syncing_edit ? GRID->queue[GRID->head].track : read_synth ? JQ : bank+i;
        q->e[i].flags=0;
    }
    offer(MC_PW_READ);
}

static __attribute__((noinline)) void send_notice(uint8_t *p,unsigned cc){
    if(*p && midi(cc|((unsigned)*p<<16)))*p=0;
}
static void send_row_notice(void) {
    /* A physical selection, independent of the native sequencer's notes. */
    send_notice(&GRID->row_notice,0x77afu);
}

/* Display-only poly pressure on channel 14. A complete snapshot has a start,
 * 16 pitch/gate pairs in order and an end. Retry a full snapshot after a
 * change; budget four messages per frame so audio messages have priority. */
static unsigned roll_send(unsigned key,unsigned value){
    return midi(0xadu | key<<8 | value<<16);
}
static __attribute__((noinline)) void send_roll_view(void){
    roll_send(104,GRID->base);roll_send(107,!GRID->follow);
}
static __attribute__((noinline)) void acid_off(void){
    if(GRID->acid_note){mc_note_port(7,GRID->acid_note,0);GRID->acid_note=0;}
}
static void publish_roll(unsigned running){
    unsigned active=GRID->edit && GRID->synth_selected && !GRID->exit_requested;
    if(!active){
        if(GRID->roll_active && roll_send(103,0))GRID->roll_active=0;
        return;
    }
    if(!(GRID->ready & (1u<<JQ)))return;
    if(!GRID->roll_active){
        GRID->roll_pin=255;
        GRID->roll_active=1;
        GRID->roll_refresh=150;
    }
    if(++GRID->roll_refresh>=150){
        GRID->roll_refresh=0;
        GRID->roll_dirty=1;
        GRID->roll_view=255;
        GRID->roll_cursor=255;
        GRID->roll_selection=255;
    }
    if(GRID->roll_pin!=GRID->follow && roll_send(107,!GRID->follow))GRID->roll_pin=GRID->follow;
    unsigned view=(GRID->base-29)*2+(GRID->page&1);
    /* Base spans up to 100 so base and page travel separately. */
    if(view!=GRID->roll_view && roll_send(104,GRID->base) && roll_send(105,GRID->page&1))
        GRID->roll_view=view;
    unsigned cursor=running?GRID->pulse/6:127;
    if(cursor!=GRID->roll_cursor && roll_send(102,cursor))GRID->roll_cursor=cursor;
    unsigned selection=127;
    for(unsigned pad=0;pad<32;pad++){
        struct press *press=&GRID->held[pad];
        unsigned step=8*(press->page&1)+pad%8;
        if(press->active && press->edit>=2 && GRID->note[step].velocity &&
           (press->edit==3 || GRID->note[step].pitch==press->velocity)){selection=step;break;}
    }
    if(selection!=GRID->roll_selection && roll_send(106,selection))GRID->roll_selection=selection;
    if(GRID->roll_dirty){GRID->roll_dirty=0;GRID->roll_index=0;}
    for(unsigned budget=0;budget<4 && GRID->roll_index<34;budget++){
        unsigned i=GRID->roll_index,key=100,value=1;
        if(i==33){key=101;value=1;}
        else if(i){unsigned step=(i-1)/2;struct clip_note n=GRID->note[step];
            key=i-1;value=n.velocity ? ((i&1)?n.pitch:n.gate) : 0;}
        if(!roll_send(key,value))break;
        GRID->roll_index++;
    }
}

/* One out-of-line pad write instead of twenty inlined copies of the SDK's mc_rgb. */
static __attribute__((noinline)) void paint(uint8_t *leds,unsigned pad,unsigned red,unsigned green,unsigned blue){
    mc_rgb(GRID->pad_led,leds,pad,red,green,blue);
}
static unsigned slow_pulse(unsigned frame){
    unsigned phase=frame%188;
    unsigned x=phase<=94?phase:188-phase;
    return 50+(x*x*(282-2*x)*150)/(94u*94u*94u);
}
static unsigned slot_ink(unsigned slot){return (GRID->slot_inks>>(4*slot))&7u;}
static void send_slot_colour(unsigned slot){
    midi(0x5eafu|((slot*8u+slot_ink(slot))<<16));
}
static unsigned pads_held(void){
    unsigned b=GRID->capture;
    for(unsigned p=0;p<32 && !b;p++)b=GRID->held[p].active || GRID->held[p].piano;
    return b;
}
static unsigned busy(void){
    return pads_held() || GRID->drum_arm;
}
/* AF 32..36, low seven bits first. Retry the complete snapshot periodically
 * so a missed packet or USB replug cannot strand a key. */
static __attribute__((noinline)) void name_report(void){
    uint32_t mask=GRID->physical;
    for(unsigned k=32;k<=36;k++,mask>>=7)midi(0xafu|(k<<8)|((mask&127u)<<16));
}
static __attribute__((noinline)) void draw_pads(uint8_t *leds,unsigned frame_no,unsigned running,unsigned native);
uint32_t frame(uint8_t *leds, uint32_t frame_no) {
    const struct map *M=map();
    unsigned native=pattern_host();
    if (native) service_pattern();
    if(native && GRID->ready==255){
        unsigned bars=1;
        for(unsigned t=0;t<8;t++)if((t!=JQ || !GRID->marked) && GRID->end[t]>=GRID->start[t]+16)bars=2;
        if((bars!=GRID->kit_bars_sent || !(frame_no&255)) && midi(0x6eafu|(bars<<16)))GRID->kit_bars_sent=bars;
    }
    send_row_notice();layout_messages();
    if(GRID->engine_held>=2){
        unsigned slot=GRID->engine_held-1;
        if(GRID->edit || GRID->engine_slot!=slot)GRID->engine_held=0;
        else if(GRID->engine_hold<HOLD_FRAMES)GRID->engine_hold++;
        else if(!GRID->engine_browsed && midi(0x6cafu|((slot*4u+3u)<<16)))GRID->engine_browsed=1;
    }
    /* Follow the native panel: track 8 in front in its Sample or Note view (view 0,
     * 1, or 7 for the expanded Note view) selects the 303 keyboard, leaving track 8
     * leaves it. Act only on a change, and only from Buddy Grid's Sample view with
     * nothing held, so neither side fights. */
    unsigned ui=host(6,0,0,0);
    unsigned t8=(ui&0x80fffeffu)==0x80010007u || ui==0x80010707u;
    if(t8!=GRID->ui_t8 && !GRID->edit && !busy()){
        GRID->ui_t8=t8;GRID->acid=t8;
        if(t8){
            GRID->engine_slot=7;
            GRID->synth_selected=0;
            GRID->page=0;
        }
    }
    if(GRID->acid_show)GRID->acid_show--;
    if(GRID->stop_timer)GRID->stop_timer--;
    /* Refresh one slot at a time so a late bridge or dropped event recovers. */
    if(!(frame_no&15))send_slot_colour((frame_no>>4)&7);
    /* Two equal samples a third of a second apart: never a load in progress. */
    if((frame_no&31)==8){
        unsigned p=applied_project();
        if(p && p==GRID->project_seen)midi(0x43afu|((p&127u)<<16));
        GRID->project_seen=p;
    }
    if(GRID->kit_mask!=GRID->kit_sent && midi(0x72afu|((GRID->kit_mask&127u)<<16)) && midi(0x71afu|((GRID->kit_mask>>7)<<16)))GRID->kit_sent=GRID->kit_mask;
    send_notice(&GRID->kit_notice,0x74afu);
    send_notice(&GRID->record_notice,0x76afu);
    STATUS->running=GRID->playing;STATUS->pulse=GRID->pulse;
    STATUS->capture=GRID->synth_selected?GRID->capture:(GRID->drum_arm|(GRID->drum_wait<<1)|(GRID->replace<<2));
    STATUS->base=GRID->base;
    STATUS->page=GRID->page;
    STATUS->safe=0;
    if(!GRID->count && !GRID->exit_requested){
        if(GRID->synth_selected && GRID->eligible)STATUS->safe=1;
        if(!GRID->synth_selected && !GRID->edit && !GRID->kit_mask)STATUS->safe=2;
        if(GRID->engine_slot>=2 && GRID->edit && !GRID->slot_rec && !pads_held())STATUS->safe=3;
    }
    unsigned kit_state=GRID->engine_slot<2 && !GRID->synth_selected && !GRID->edit ? 16+STATUS->capture+(GRID->playing<<3):0;
    if(kit_state!=GRID->kit_state_sent && midi(0x70afu | kit_state<<16))GRID->kit_state_sent=kit_state;
    dl_frame(frame_no,2u|GRID->playing<<8|GRID->exit_requested<<9|GRID->project_seen<<16); /* dock-log.h: module 2 */
    if (GRID->exit_requested && !GRID->op && !GRID->count){
        /* Save hands the Buddy archive to the bridge after queued edits drain.
         * Projects remains an unconditional return to the native panel. */
        if(GRID->exit_requested==2 && !midi(0x014baf))return 1;
        publish_roll(0);release_synth();return 0;
    }
    if(GRID->naming){
        if(!(frame_no&7))name_report();
        STATUS->safe=0;
        for(unsigned p=0;p<32;p++){
            if((GRID->physical>>p&1) && !GRID->held[p].age)paint(leds,p,220,225,245);
            else if(p<26)paint(leds,p,18,84,60);
            else paint(leds,p,75,40,102);
        }
        return 1;
    }
    unsigned running=native && GRID->playing && GRID->pulse<96;
    unsigned anchor=GRID->synth_selected?JQ:GRID->bank;
    unsigned live_page=playing_step(anchor)/8;
    if (GRID->engine_slot<2 && running && GRID->follow && (GRID->ready>>anchor&1)) GRID->page=live_page;
    if(running && GRID->follow && GRID->engine_slot>=2)GRID->page=GRID->pulse/48;
    if(native && GRID->engine_slot<2)publish_roll(running);
    draw_pads(leds,frame_no,running,native);
    for (unsigned i=0; i<8; ++i) leds[GRID->page_led[i]]= i==GRID->page ? 190 : 12;
    unsigned beat=GRID->pulse%24<12;
    if (native) {
        for (unsigned i=4;i<8;i++) leds[GRID->page_led[i]]=0;
        if(GRID->synth_selected){leds[GRID->page_led[2]]=0;leds[GRID->page_led[3]]=0;}
        if (running && live_page!=GRID->page) leds[GRID->page_led[live_page]]=90;
        if (!GRID->edit) {
            unsigned sel=running && !beat ? 120 : 210;
            for (unsigned i=0;i<8;i++) leds[GRID->page_led[i]]=i==GRID->engine_slot ? sel : 22;
        }
        leds[200]=GRID->follow ? 170 : 8; /* Patterns / View Lock */
        leds[201]=GRID->follow ? 140 : 8;
        leds[179]=running ? 185 : 16;
        leds[217]=GRID->dirty ? 160 : 16;
        leds[188]=(GRID->capture||GRID->drum_arm||GRID->slot_rec)?slow_pulse(frame_no):(GRID->synth_selected||GRID->engine_slot>=2)?30:0;
        leds[216]=GRID->error ? 240 : 0;
        if (GRID->error) GRID->error--;
    }
    if(GRID->layout_edit){
        leds[23]=60;leds[8]=150;leds[9]=160;
        for(unsigned i=0;i<8;i++)leds[GRID->page_led[i]]=i==(GRID->custom_pick?GRID->layout_sound:GRID->shape)?210:22;
    }
    /* While choosing colours the top row lines up with the eight slot buttons. */
    if(GRID->mixer_button)for(unsigned i=0;i<8;i++){
        const uint8_t *rgb=M->colour[slot_ink(i)];
        if(!GRID->held[i].active && !GRID->held[i].piano)
            paint(leds,i,rgb[0],rgb[1],rgb[2]);
    }
    /* OXI pending action: the queued section flashes green in tempo until the bar line;
     * the live one is solid white. Pads 1-2 show it while Patterns is held. */
    unsigned flash=GRID->cue_next && beat;
    if(GRID->cue_next)leds[200]=leds[201]=flash?220:0;
    if(GRID->cue_hold)for(unsigned i=0;i<2;i++){
        unsigned live=i==GRID->cue_live;
        if(!live && GRID->cue_next)paint(leds,i,flash?40:4,flash?210:24,flash?70:8);
        else paint(leds,i,live?200:14,live?205:14,live?215:18);
    }
    leds[42]=GRID->edit ? 12 : 160; /* Sample */
    leds[27]=leds[28]=GRID->acid?150:0; /* Velocity: the keyboard plays the 303 */
    leds[35]=GRID->edit ? 160 : 12; /* Note */
    leds[52]=GRID->bank ? 160 : 12;
    leds[55]=GRID->bank ? 12 : 160;
    return 1;
}

static __attribute__((noinline)) void draw_pads(uint8_t *leds,unsigned frame_no,unsigned running,unsigned native){
    const struct map *M=map();
    for (unsigned p=0; p<32; ++p) {
        struct press *held = &GRID->held[p];
        if (held->active && held->age < HOLD_FRAMES) ++held->age;
        if(GRID->engine_slot>=2 || (GRID->synth_selected && !GRID->edit)){
            if(GRID->edit){
                /* The notes drawn here, as the Jacquard grid shows its own: bright, the playhead brighter. */
                unsigned cursor=running && GRID->page*8+p%8==GRID->pulse/6;
                if(held->active)paint(leds,p,220,225,245);
                else if(GRID->drawn[GRID->page&1]>>p&1)paint(leds,p,55+110*cursor,150+55*cursor,215+30*cursor);
                else paint(leds,p,cursor?64:8,cursor?78:16,cursor?96:24);
            }else{
                /* Keyboard in the slot's colour: white keys dim, black keys dimmer, every C bright (the OXI's root). */
                int k=piano_key(p);const uint8_t *rgb=M->colour[slot_ink(GRID->engine_slot)];
                unsigned shift=k<0?8:k%12==0?0:p/8&1?2:3;
                /* Turning a 303 macro: the top row is the eight knobs, the one turned white
                 * (the OXI's selected state); the lower 24 pads fill with its value. */
                if(GRID->acid_show)shift=p<8?3:16*(p-8)<3u*GRID->macro[GRID->acid_knob]?0:6;
                if(held->piano || (GRID->acid_show && p==GRID->acid_knob))paint(leds,p,220,225,235);
                else paint(leds,p,rgb[0]>>shift,rgb[1]>>shift,rgb[2]>>shift);
            }
            continue;
        }
        if(GRID->synth_selected && GRID->edit){
            unsigned col=p%8,row=p/8,s=8*(GRID->page&1)+col;
            struct clip_note n=GRID->note[s];
            unsigned pitch=GRID->base+3-row;
            unsigned lit=(n.velocity && n.pitch==pitch) || chord_index(s,pitch)>=0;
            unsigned tail=0;
            for(unsigned back=1;!lit && back<16;back++){
                unsigned prev=(s-back)&15;
                struct clip_note root=GRID->note[prev];
                int voice=chord_index(prev,pitch);
                if(voice<0 && (!root.velocity || root.pitch!=pitch))continue;
                unsigned gate=voice<0?root.gate:GRID->chord_gate[prev][voice];
                tail=lit=gate>6*back;
                break;
            }
            unsigned edge=0;
            for(unsigned k=0;k<4;k++){
                unsigned q=k?GRID->chord[s][k-1]:n.velocity?n.pitch:0;
                if(q && ((row==0 && q>GRID->base+3)||(row==3 && q<GRID->base)))edge=1;
            }
            unsigned cursor=running && GRID->pulse/6==s;
            unsigned pulse=slow_pulse(frame_no)*3/4;
            /* On an occupied edge, tint only red so attack, sustain and cursor
             * retain their usual green/blue levels throughout the pulse. */
            unsigned tint=edge?pulse/2:0;
            if(held->active)paint(leds,p,220,225,245);
            else if(edge && !lit)paint(leds,p,pulse+30*cursor,16+60*cursor,pulse+45*cursor);
            else if(lit && tail)paint(leds,p,14+60*cursor+tint,52+60*cursor,92+64*cursor);
            else if(lit)paint(leds,p,55+110*cursor+tint,150+55*cursor,215+30*cursor);
            else paint(leds,p,cursor?64:3,cursor?78:8,cursor?96:15);
            continue;
        }
        if(GRID->layout_edit && !kit_pad(p)){paint(leds,p,3,5,8);continue;}
        if(native && !GRID->synth_selected && !GRID->edit && kit_pad(p)){
            unsigned t=kit_track(p);const uint8_t *rgb=M->colour[t];
            if(GRID->layout_edit && GRID->custom_pick && GRID->layout_sound==t)paint(leds,p,190,200,211);
            else if(held->active)paint(leds,p,220,225,235);
            else paint(leds,p,rgb[0],rgb[1],rgb[2]);
            continue;
        }
        unsigned t = GRID->bank + p/8;
        unsigned set = GRID->steps[t][GRID->page] >> (p%8) & 1;
        unsigned shift=GRID->edit && !set ? 3 : 0;
        if (native && !GRID->edit) {
            shift=4;
            if (p%8==0 && !GRID->synth_selected) shift=t==GRID->last_drum ? 0 : 1;
        }
        const uint8_t *rgb = M->colour[t];
        if (held->active && held->track==t && held->page==GRID->page)
            paint(leds,p,210,220,230);
        else if (GRID->edit && running && (GRID->ready>>t&1) && playing_step(t)==8*GRID->page+p%8) {
            /* White on an empty step; a brighter row-coloured pad on a hit. */
            paint(leds,p,set ? 110+(rgb[0]>>1) : 80,
                   set ? 110+(rgb[1]>>1) : 90,set ? 110+(rgb[2]>>1) : 105);
        } else
            paint(leds,p,rgb[0]>>shift,rgb[1]>>shift,rgb[2]>>shift);
    }
}

static void synth_edit(unsigned step,unsigned action,unsigned value){
    if(!GRID->eligible || GRID->capture){GRID->error=94;return;}
    queue_push(JQ,step,action,value);
}

static void clear_engine_hold(void){
    GRID->engine_held=0;GRID->engine_browsed=0;GRID->engine_delta=0;GRID->engine_hold=0;
}
static __attribute__((noinline)) int rec_play_event(uint32_t index, uint32_t value, unsigned allow){
    /* Ignore a release whose press was consumed by the naming modal. */
    unsigned was_record=GRID->rec_down;
    if(index==16)GRID->rec_down=value!=0;else GRID->play_down=value!=0;
    int hit=0;
    if(allow && GRID->rec_down && GRID->play_down && !GRID->chord_used){GRID->chord_used=1;hit=2;}
    else if(allow && index==16 && !value && was_record && !GRID->chord_used)hit=1;
    if(!GRID->rec_down && !GRID->play_down)GRID->chord_used=0;
    return hit;
}
static __attribute__((noinline)) void piano_event(unsigned index,unsigned value){
    unsigned vel=(value&256)?(value&255)/2:0;
    struct press *h=&GRID->held[index];
    int k=piano_key(index);
    if(k>=0 && (vel!=0)!=h->piano){
        /* Pad 31 and pad 8 are two switches for one pitch. Latch each light,
           send the attack on the first press and the release on the last lift. */
        unsigned shared=(index==31 || index==8) && GRID->held[39-index].piano,ok=shared;
        if(GRID->acid){
            /* One note at a time, as the engine plays. A new key while one sounds
             * is sent as the next note and the engine decides on a slide; only
             * the sounding key's lift ends it. A hard press (>= 100) is its accent. */
            if(vel)h->velocity=GRID->acid_base+k;
            unsigned n=h->velocity;
            if(!ok){
                if(vel){if((ok=mc_note_port(7,n,vel)))GRID->acid_note=n;}
                else{ok=1;if(n==GRID->acid_note)acid_off();}
            }
        }else if(!ok)ok=midi(0xa5u|((24u+k)<<8)|(vel<<16));
        if(ok)h->piano=vel!=0;
    }
}

/* Keep the opaque RAM base in a local for each half of input. Smaller
 * dispatchers reduce register spills and keep the pattern mailbox clear. */
#undef GRID
static __attribute__((noinline)) void grid_play_input(unsigned kind,unsigned index,unsigned value);
void input(uint8_t *leds, uint32_t kind, uint32_t index, uint32_t value) {
    (void)leds;
    struct grid *const GRID=grid_base();
    if(kind==1 && index<32){
        uint32_t bit=1u<<index;
        if(value&256)GRID->physical|=bit;else GRID->physical&=~bit;
    }
    if(GRID->naming){
        if(kind==1 && index<32){
            if(!(value&256))GRID->held[index].age=0;
            midi(0x25afu|((index|((value&256)>>3))<<16));
        }
        if(kind==2 && index==BUTTON_SAVE && value && !GRID->physical){
            GRID->naming=0;
            midi(0x26afu);
        }
        return;
    }
    /* Mixer + Save enters typing. Save alone leaves after all pads lift. */
    if(kind==2 && index==BUTTON_SAVE && value && GRID->mixer_button && pattern_host()){
        GRID->mixer_button=2;
        if(GRID->capture || GRID->drum_arm || GRID->slot_rec || GRID->layout_edit ||
           GRID->rec_down || GRID->play_down || GRID->engine_held || GRID->cue_hold)return;
        for(unsigned p=0;p<32;p++)if(GRID->held[p].active)return;
        for(unsigned p=0;p<32;p++)if(GRID->held[p].piano){
            piano_event(p,0);
            if(GRID->held[p].piano)return;
        }
        /* No active edit at entry. Reuse idle ages to dim quarantined pads. */
        for(unsigned p=0;p<32;p++)GRID->held[p].age=(GRID->physical>>p)&1;
        GRID->sample_down=GRID->mixer_button=0;
        GRID->naming=1;
        name_report();
        return;
    }
    /* Hold Patterns and tap pad 1 (Verse) or 2 (Fill) to cue that section at the next
     * bar line; tap either again to cancel. A plain tap still toggles View Lock, on release. */
    if(kind==2 && index==BUTTON_PATTERNS && pattern_host()){
        if(value){GRID->cue_hold=1;return;}
        unsigned used=GRID->cue_hold==2;GRID->cue_hold=0;
        if(used)return;
        value=1;
    }
    if(GRID->cue_hold && kind==1 && (value&256)){
        if(index<2){
            GRID->cue_hold=2;
            unsigned section=0; /* 0 cancels */
            if(GRID->cue_next)GRID->cue_next=0;
            else if(index!=GRID->cue_live && GRID->playing){GRID->cue_next=1;section=index+1;}
            else return;
            midi(0x78afu|(section<<16));
        }
        return;
    }
    if(kind==2 && index==BUTTON_MIXER){
        if(value){if(!GRID->mixer_button)GRID->mixer_button=1;}
        else{
            if(GRID->mixer_button==1)midi(0x015faf);
            GRID->mixer_button=0;
        }
        return;
    }
    /* Mixer is deferred until release. The bridge checks the focused synth. */
    if(kind==2 && index==BUTTON_NOTE && GRID->mixer_button && GRID->engine_slot>=1){
        if(value && GRID->mixer_button==1){
            GRID->mixer_button=2;
            midi(0x5cafu|((unsigned)GRID->engine_slot<<16));
        }
        return;
    }
    if(kind==2 && value && index<8 && GRID->mixer_button){
        GRID->mixer_button=2;
        unsigned shift=4*index, ink=(slot_ink(index)+1)&7u;
        GRID->slot_inks=(GRID->slot_inks&~(7u<<shift))|(ink<<shift);
        send_slot_colour(index);
        return;
    }
    if(kind==2 && index==BUTTON_SAMPLE)GRID->sample_down=value!=0;
    if(kind==2 && index==17 && value && !GRID->rec_down){
        if(GRID->stop_timer){
            GRID->stop_timer=0;
            midi(0x7bbcu);midi(0x7bbeu);release_synth();acid_off();
        }else GRID->stop_timer=HOLD_FRAMES;
    }
    /* Hold Record and choose 7/8 without navigating to that engine. Suppress
       the ordinary arm toggle when Record is lifted after choosing a mode. */
    if(kind==2 && GRID->rec_down && (index==6 || index==7)){
        if(value){
            unsigned replace=index-6;
            GRID->chord_used=1;
            if(GRID->engine_slot>=2)midi(0x6dafu|((4u+replace)<<16));
            else if(GRID->synth_selected)midi(0x76afu|((4u+replace)<<16));
            else{GRID->replace=replace;midi(0x73afu|((1u+replace)<<16));}
        }
        return;
    }
    if(GRID->engine_held){
        unsigned slot=GRID->engine_held-1;
        if(kind==2 && index==slot && !value){
            if(slot>=2 && GRID->engine_browsed)midi(0x6cafu|((slot*4+2)<<16));
            clear_engine_hold();
        }else if(slot>=2 && ((kind==2 && value && (index==BUTTON_UP || index==BUTTON_DOWN)) || (kind==5 && index==1))){
            int direction=index==BUTTON_UP?1:-1;
            if(kind==5){
                int delta=GRID->engine_delta+(int16_t)value;
                if(delta>-4 && delta<4){GRID->engine_delta=delta;return;}
                direction=delta>0?1:-1;GRID->engine_delta=0;
            }
            send_row_notice();
            if(midi(0x6cafu|((slot*4+(direction>0))<<16)))GRID->engine_browsed=1;
            return;
        }
    }
    /* 303 macros: relative turns from the last value sent, clamped to 0..127,
     * shown on the pads for about a second. */
    if(kind==5 && index<8 && GRID->acid && !GRID->edit && !GRID->mixer_button){
        unsigned v=limit(GRID->macro[index]+(int16_t)value,0,127);
        if(host(5,7,6+index,v))GRID->macro[index]=v;
        GRID->acid_knob=index;GRID->acid_show=94;return;
    }
    /* A plain turn belongs to its slot in Mixer. Retain the existing Tune and
     * Start event numbers so older bridges still handle engine edits. Explicit
     * held-step and held-number gestures remain with their editors. */
    if(kind==5 && value && index<8 && !GRID->layout_edit && !GRID->engine_held){
        /* 1 is a fresh Mixer hold, 3 already used for pan. The bridge and
         * FM-1 gate this separate event against the actual open Buddy Mixer. */
        unsigned pan=GRID->mixer_button&1u;
        unsigned p=0;while(p<32 && !GRID->held[p].active)p++;
        unsigned tune=index==0 && GRID->engine_slot>=2 && !GRID->edit;
        /* In Sample a held kit pad keeps Start, Distortion and LP Filter: the bridge
         * locks that pad's nearest hit (docs/PARAMETER_LOCKS.md). */
        if(pan || p==32 || tune || ((index==1 || index==4 || index==6) && !GRID->edit)){
            if(pan)GRID->mixer_button=3;
            unsigned control=pan?48+index:tune?96:index==1?111:80+index;
            midi(0xafu|(control<<8)|(limit(64+(int16_t)value,1,127)<<16));
            if(pan || p==32)return;
        }
    }
    if(kind==2 && value && index<8 && !GRID->layout_edit && pattern_host()){
        /* A number key is distinct from a row audition. In Sample the normal
         * engine notice follows; in Note the same button navigates a page. */
        unsigned page_key=GRID->edit && !GRID->sample_down;
        unsigned held=pads_held();
        if(!held)midi(0x5dafu|((index+8u*page_key)<<16));
        if(!page_key){
            if(held)return;
            clear_engine_hold();
            GRID->acid=0;
            GRID->engine_slot=index;
            GRID->slot_rec=0;
            if(index>=1 && !GRID->sample_down)GRID->engine_held=index+1;
            if(index){GRID->drum_arm=0;GRID->drum_wait=0;}
            if(index>=2){
                GRID->synth_selected=0;
                publish_roll(0);
                GRID->edit=GRID->sample_down;
                GRID->page=0;
                GRID->drawn[0]=GRID->drawn[1]=0;
                GRID->row_notice=8+index;send_row_notice();
                if(GRID->edit)send_roll_view();return;
            }
        }
    }
    /* Velocity in Sample: the keyboard plays the Rhythm's own track 8 (the pack's
     * engine, the 303) and back. Unused by Buddy Grid before, so it steals nothing. */
    if(kind==2 && value && index==BUTTON_VELOCITY && !GRID->edit && !GRID->layout_edit && pattern_host() && !busy()){
        if((GRID->acid^=1)){
            GRID->engine_slot=7;
            GRID->synth_selected=0;
            GRID->page=0;
        }
        return;
    }
    /* Both keyboards follow the FM-1 octave. Send a direction, never a local offset.
     * The 303 keyboard keeps its own octave, C1 to C6 at the ends. */
    if((GRID->engine_slot>=2 || GRID->synth_selected) && !GRID->edit){
        if(kind==2 && value && (index==BUTTON_UP || index==BUTTON_DOWN)){
            if(GRID->acid)GRID->acid_base=limit(GRID->acid_base+(index==BUTTON_UP?12:-12),24,84);
            else midi(0xa5u|(127u<<8)|((index==BUTTON_UP?65u:63u)<<16));
            return;
        }
    }
    grid_play_input(kind,index,value);
}

static __attribute__((noinline)) void grid_play_input(unsigned kind,unsigned index,unsigned value){
    struct grid *const GRID=grid_base();
    if(kind==1 && index<32 && (GRID->held[index].piano ||
        ((GRID->engine_slot>=2 || GRID->synth_selected) && !GRID->edit))){
        piano_event(index,value);
        return;
    }
    if(GRID->engine_slot>=2){
        if(kind==2 && value && index==BUTTON_SAMPLE){GRID->edit=0;roll_send(103,0);}
        if(kind==2 && value && index==BUTTON_NOTE){if(GRID->edit)roll_send(108,1);else{GRID->edit=1;send_roll_view();}}
        if(kind==2 && value && (index==BUTTON_UP || index==BUTTON_DOWN)){
            int d=index==BUTTON_UP?1:-1;
            GRID->base=limit(GRID->base+4*d,29,100);roll_send(104,GRID->base);GRID->drawn[0]=GRID->drawn[1]=0;
        }
        if(kind==2 && index<2 && value && GRID->edit && !GRID->sample_down){
            GRID->page=index;if(GRID->playing)GRID->follow=0;roll_send(107,!GRID->follow);
        }
        if(kind==2 && index==13 && value){GRID->follow^=1;roll_send(107,!GRID->follow);}
        if(kind==2 && index<2 && value && (!GRID->edit || GRID->sample_down))return;
        if(kind==2 && (index==16 || index==17)){
            int hit=rec_play_event(index,value,1);
            if(hit){midi(hit==2?0x036dafu:0x016dafu);GRID->slot_rec=hit==2?1:(GRID->slot_rec^1);}
        }
        if(kind==5 && GRID->edit && index<4){
            unsigned which=index==3?2:index;
            for(unsigned p=0;p<32;p++){struct press *h=&GRID->held[p];if(!h->active)continue;
                midi(0xaau|(h->velocity<<8)|((1+h->page*8+p%8)<<16));
                midi((0xa6u+which)|(h->velocity<<8)|(limit((int16_t)value+64,1,127)<<16));h->edit=3;}
        }
        if(kind==1 && index<32){
            unsigned vel=(value&256)?((value&255)/2):0;
            struct press *h=&GRID->held[index];
            if(GRID->edit || h->active){
                if(value&256){if(h->active)return;
                    unsigned end=8*GRID->page+index%8;
                    for(unsigned p=index&24;p<(index&24)+8;p++){
                        struct press *origin=&GRID->held[p];unsigned start=8*origin->page+p%8;
                        if(!origin->active || origin->age<HOLD_FRAMES || end<=start)continue;
                        midi(0xaau|(origin->velocity<<8)|((start+1)<<16));
                        midi(0xa9u|(origin->velocity<<8)|(((end-start+1)*6)<<16));origin->edit=3;
                        for(unsigned s=start;s<=end;s++)if(s<16)GRID->drawn[s>>3]|=1u<<((index&24)|(s&7));
                        return;
                    }
                    h->active=1;h->edit=2;h->age=0;
                    h->page=GRID->page;h->velocity=GRID->base+3-index/8;}
                else if(!h->active)return;
                unsigned selection=(1+8*h->page+index%8)<<16,pitch=h->velocity<<8;
                if(value&256)midi(0xaau|pitch|selection);
                else{if(h->edit==2 && h->age<HOLD_FRAMES && midi(0xabu|pitch|selection))GRID->drawn[h->page&1]^=1u<<index;
                    midi(0xacu|pitch|selection);h->active=0;}
            }
        }
        if(kind==2 && value && (index==BUTTON_PROJECTS || index==BUTTON_SAVE))GRID->exit_requested=index==BUTTON_SAVE && pattern_host()?2:1;
        return;
    }
    if(!GRID->synth_selected && !GRID->edit && !GRID->drum_arm && kind==2 && index==12 && value){
        for(unsigned i=0;i<32;i++)if(GRID->held[i].active)return;
        GRID->layout_edit^=1;GRID->custom_pick=0;GRID->layout_tx=1;
        GRID->layout_save=!GRID->layout_edit;return;
    }
    if(GRID->layout_edit){
        if(kind==2 && value && index<8){
            if(GRID->custom_pick)GRID->layout_sound=index;
            else if(index<4)place_kit(index,GRID->kit_pos[0]);
            else if(index==4){GRID->custom_pick=1;GRID->shape=4;GRID->layout_sound=0;}
            GRID->layout_tx=1;
        }else if(kind==1 && (value&256) && index<32){
            if(GRID->custom_pick){
                unsigned other=kit_track(index);
                if(other<8)GRID->kit_pos[other]=GRID->kit_pos[GRID->layout_sound];
                GRID->kit_pos[GRID->layout_sound]=index;GRID->layout_tx=1;
            }else if(GRID->shape<4)place_kit(GRID->shape,index);
        }
        return;
    }
    if(kind==2 && !GRID->synth_selected && !GRID->edit){
        if((index==6 || index==7) && value){
            GRID->replace=index==7;midi(0x73afu | ((GRID->replace?2u:1u)<<16));return;
        }
        if(index==16 || index==17){
            int hit=rec_play_event(index,value,1);
            if(hit){
                GRID->drum_arm=hit==2?1:(GRID->drum_arm^1);GRID->drum_wait=hit==2;GRID->touched=0;
                for(unsigned t=0;t<8;t++)GRID->swept[t]=0;
            }
            return;
        }
    }
    if(kind==2 && GRID->synth_selected && (index==16 || index==17)){
        int hit=rec_play_event(index,value,GRID->eligible);
        if(hit){
            GRID->edit=1;GRID->capture=hit==2?1:(GRID->capture^1);
            GRID->record_notice=hit==2?3:(GRID->capture?1:2);
        }
        return;
    }
    if(kind==5 && GRID->edit && !GRID->synth_selected && index==1){
        for(unsigned p=0;p<32;p++){struct press *h=&GRID->held[p];if(!h->active || h->edit!=1)continue;
            drum_change(h->track,8*h->page+p%8,DRUM_VELOCITY,(uint8_t)(int16_t)value);h->age=HOLD_FRAMES;}
        return;
    }
    if(kind==5 && GRID->edit && GRID->synth_selected && index<4){
        if(index==3)index=2; /* Physical Length and the original gate macro. */
        int delta=(int8_t)(int16_t)value;unsigned encoded=limit(delta+64,1,127);
        for(unsigned p=0;p<32;p++)if(GRID->held[p].active && GRID->held[p].edit>=2){
            unsigned step=8*GRID->held[p].page+p%8;
            unsigned pitch=GRID->held[p].velocity;
            int extra=chord_index(step,pitch);
            if(extra<0 && (!GRID->note[step].velocity || (GRID->held[p].edit==2 && GRID->note[step].pitch!=pitch)))continue;
            midi(0xaau|(pitch<<8)|((step+1)<<16));midi((0xa6u+index)|(pitch<<8)|(encoded<<16));
            GRID->held[p].edit=3;
            if(extra>=0){
                if(!index){unsigned next=limit((int)pitch+delta,29,103);
                    if(next!=GRID->note[step].pitch && chord_index(step,next)<0){GRID->chord[step][extra]=next;GRID->held[p].velocity=next;}}
                if(index==2)GRID->chord_gate[step][extra]=limit(GRID->chord_gate[step][extra]+delta,1,96);
            }else synth_edit(step,TUNE+index,(unsigned)delta);
            if(index!=2)break;
        }
        return;
    }
    if (kind==2 && value==1) {
        if(GRID->capture && index!=16 && index!=17)return;
        if (index<8 && (!GRID->edit || GRID->sample_down) && pattern_host()) {
            if (index<2) {
                GRID->synth_selected=index;
                GRID->row_notice=index ? 9 : GRID->last_drum+1;
                if(GRID->sample_down)GRID->edit=1;
                if(index)GRID->page&=1;
            }
        } else if (index<8 && (!pattern_host() || index<(GRID->synth_selected?2u:4u))) {
            if (GRID->playing) GRID->follow=0;
            GRID->page=index;
        } else if (index==13 && pattern_host()) GRID->follow^=1;
        else if (index==BUTTON_DOWN && GRID->synth_selected) GRID->base=limit(GRID->base-4,29,100);
        else if (index==BUTTON_UP && GRID->synth_selected) GRID->base=limit(GRID->base+4,29,100);
        else if (index==BUTTON_DOWN) GRID->bank=4;
        else if (index==BUTTON_UP) GRID->bank=0;
        else if (index==BUTTON_SAMPLE) GRID->edit=0;
        else if (index==BUTTON_NOTE) {
            if (GRID->edit && GRID->synth_selected) {
                unsigned start=(GRID->page&1)*8u;
                for(unsigned off=1;off<=16;off++){
                    unsigned s=(start+off)&15u;
                    if(GRID->note[s].velocity && GRID->note[s].pitch){
                        GRID->page=(s/8u)&1u;
                        GRID->base=limit((int)GRID->note[s].pitch-1,29,100);
                        roll_send(104,GRID->base);roll_send(105,GRID->page);
                        break;
                    }
                }
            } else GRID->edit=1;
        }
        else if (index==BUTTON_PROJECTS || (index==BUTTON_SAVE && pattern_host())) GRID->exit_requested=index==BUTTON_SAVE?2:1;
        return;
    }
    if (kind!=1 || index>=32) return;
    struct press *held=&GRID->held[index];
    if(value & 256 && GRID->synth_selected && GRID->edit && !held->active && !GRID->capture){
        /* Hold an onset, then tap its last column to tie through that step. */
        unsigned end=8*(GRID->page&1)+index%8, pitch=GRID->base+3-index/8;
        for(unsigned p=0;p<32;p++){
            struct press *h=&GRID->held[p];unsigned start=8*h->page+p%8;
            if(!h->active || h->edit<2 || h->age<HOLD_FRAMES || h->velocity!=pitch || start>=end)continue;
            unsigned gate=(end-start+1)*6;int voice=chord_index(start,pitch);
            if(voice>=0)GRID->chord_gate[start][voice]=gate;
            else if(GRID->note[start].velocity && GRID->note[start].pitch==pitch)synth_edit(start,ABS_GATE,gate);
            else continue;
            h->edit=3;midi(0xaau|(pitch<<8)|((start+1)<<16));midi(0xa9u|(pitch<<8)|(gate<<16));
            return;
        }
        held->active=1;held->edit=2;held->age=0;held->page=GRID->page&1;
        held->velocity=GRID->base+3-index/8;
        midi(0xaau|((unsigned)held->velocity<<8)|((1+8*held->page+index%8)<<16));return;
    }
    if(!(value&256) && held->active && held->edit>=2){
        unsigned step=8*held->page+index%8,pitch=held->velocity;
        if(held->edit==2 && held->age<HOLD_FRAMES && GRID->eligible){
            struct clip_note primary=GRID->note[step];
            /* Several pad releases can arrive before the host confirms the first edit. */
            for(unsigned n=0;n<GRID->count;n++){
                unsigned i=(GRID->head+n)&15;
                const struct change *c=&GRID->queue[i];
                if(GRID->queue[i].action!=SET_PITCH || c->track!=JQ || c->step!=step)continue;
                primary.velocity=primary.velocity && primary.pitch==c->velocity?0:96;
                primary.pitch=c->velocity;
            }
            int extra=chord_index(step,pitch);
            unsigned sent=1;
            if(!primary.velocity || primary.pitch==pitch){
                unsigned promote=pitch,promoted_gate=0;
                if(primary.velocity)for(unsigned i=0;i<3;i++)if(GRID->chord[step][i]){
                    promote=GRID->chord[step][i];promoted_gate=GRID->chord_gate[step][i];GRID->chord[step][i]=0;break;}
                synth_edit(step,SET_PITCH,promote);
                if(promoted_gate && promoted_gate!=primary.gate)synth_edit(step,DURATION,promoted_gate-primary.gate);
            }else if(extra>=0)GRID->chord[step][extra]=0;
            else{int free=chord_index(step,0);
                if(free>=0){GRID->chord[step][free]=pitch;GRID->chord_gate[step][free]=5;}
                else{GRID->error=94;sent=0;}}
            if(sent)midi(0xabu|(pitch<<8)|((step+1)<<16));
        }
        midi(0xacu|(pitch<<8)|((step+1)<<16));
        held->active=0;return;
    }
    if (value & 256) {
        if(!GRID->edit && !GRID->synth_selected && GRID->shape==1 && index==GRID->kit_pos[0]+18)return;
        if (held->active || GRID->exit_requested || GRID->synth_selected) return;
        unsigned corner=pattern_host() && !GRID->edit && kit_pad(index);
        held->track=corner?kit_track(index):GRID->bank+index/8;
        held->page=GRID->page;
        held->edit=GRID->edit;
        held->age=0;
        held->active=1;
        unsigned velocity=(value & 255)/2;
        held->velocity=velocity ? velocity : 1;
        mc_note_port(held->track,60,velocity ? velocity : 1);
        GRID->last_drum=held->track;
        if(corner){
            unsigned t=held->track;GRID->kit_mask|=1u<<t;GRID->kit_notice=t+1;
            send_notice(&GRID->kit_notice,0x74afu);
            if(GRID->drum_arm && GRID->drum_wait && (!GRID->playing || GRID->pulse>=96)){
                GRID->drum_wait=0;GRID->pending_kit=t+1;GRID->pending_velocity=held->velocity;midi(0x0776afu);
            }else if(GRID->drum_arm && GRID->playing && GRID->pulse<96){
                GRID->drum_wait=0;GRID->touched|=1u<<t;unsigned step=playing_step(t);
                if(GRID->pulse%6>=3)step=step==GRID->end[t]?GRID->start[t]:(step+1)&31;
                GRID->swept[t]|=1u<<step;drum_change(t,step,DRUM_HIT,held->velocity);
            }
        }else GRID->row_notice=held->track+1;
        ++GRID->voices[held->track];
    } else if (held->active) {
        if (held->edit && held->age<HOLD_FRAMES) {
            unsigned t=held->track, s=8*held->page+index%8;
            if (!pattern_host()) GRID->steps[t][held->page] ^= 1u << (index%8);
            else if ((GRID->ready>>t & 1) && in_loop(t,s)) queue_push(t,s,0,held->velocity);
            else GRID->error=94;
        }
        if(!held->edit && kit_pad(index))GRID->kit_mask&=~(1u<<held->track);
        if (!--GRID->voices[held->track]) mc_note_port(held->track,60,0);
        held->active=0;
    }
}
#ifdef __clang__
#pragma clang attribute pop
#endif
