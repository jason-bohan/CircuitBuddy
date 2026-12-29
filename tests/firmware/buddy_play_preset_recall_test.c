/* SPDX-License-Identifier: MPL-2.0 */
#include <assert.h>
#include <stdint.h>
#include <string.h>

#define PLAT_POOL
#define PLAT_SPARE
#define BP_NAMES 3u
#define BP_ZONES 3u
#define BP_MONO 2u
#define BP_LOOP 1u
#define TO_USB 1u
enum { CB_BUDDY_PLAY=18, DR_IDLE=0, DR_PLAY_SETTINGS, DR_KNOB_READ=9 };
static const char *const bp_names[BP_NAMES]={"First","Second","Third"};
static const uint8_t bp_flags[BP_NAMES]={0,0,0};
static const uint8_t bp_takes[BP_NAMES][BP_ZONES][2]={{{255,255},{255,21},{255,255}},{{255,255},{255,43},{255,255}},{{255,255},{255,255},{255,255}}};
static const uint8_t bp_roots[BP_ZONES]={48,60,72};
#define BP_LAYERS 2u
static const uint8_t bp_layers[BP_NAMES][BP_LAYERS]={{255,255},{255,255},{255,255}};
static uint8_t bp_rr_turn;
static struct {
    unsigned connected,quiet,job,have_pack,known_project;
    uint8_t bp_choice,bp_slot,bp_ready,bp_shown,bp_mask,bp_prepared,bp_auto,bp_found[BP_NAMES],channels[8];
    uint8_t explicit_stop;
    uint32_t bp_last,bp_pads;
    int8_t bp_pad_octave,bp_out_turn,bp_turn[16];
    uint8_t bp_pad_vel[25];
} direct={.have_pack=1,.known_project=1,.channels={0,1,2,3,4,5,6,7}};

/* The real direct-Rhythm/knob-file code supplies these transport signals.
   Keep this lightweight input/voice harness faithful to that interface. */
static struct { uint8_t retry,verify; } bp_ks;
static int rhythm_playing,knob_saving;
static int lib_playing(void){return rhythm_playing;}
static int ks_saving(void){return knob_saving;}

static unsigned cb_page=CB_BUDDY_PLAY,cb_dirty,cb_octave=2;
static uint8_t cb_velocity[27];
static void cb_keyboard_octave(int octave){cb_octave=(unsigned)octave;}
static uint32_t now=50;
static unsigned cutoff_cc, sample_cc, resonance_cc, room=32;
static unsigned capture_notes,note_count;
static uint16_t notes[24];
static uint32_t plat_ms(void){return now;}
static unsigned plat_midi_out_room(unsigned port){assert(port==TO_USB);return room;}
static void plat_midi_send(uint32_t packet,unsigned port){
    assert(port==TO_USB);
    if(capture_notes){
        assert(room);
        room--;
        unsigned kind=packet&15u;
        if(kind==8 || kind==9){
            assert(note_count<sizeof notes/sizeof notes[0]);
            notes[note_count++]=(uint16_t)(packet>>8);
        }
    }
    if((packet&0xffffu)!=0xb00bu)return;
    if(((packet>>16)&255u)==27)cutoff_cc=packet>>24;
    if(((packet>>16)&255u)==28)resonance_cc=packet>>24;
    if(((packet>>16)&255u)==8)sample_cc=packet>>24;
}
static void direct_status(const char *msg){(void)msg;}
static void direct_begin(unsigned job){direct.job=job;}
static void cb_enter(unsigned page){cb_page=page;}
/* The hub's Buddy Play part (hub-parts.h): REC is never armed here, so keys record nothing. */
enum { HF_SRC_PANEL=0, HF_SRC_PAD=27, HP_BUDDY=8 };
static void hp_key(unsigned slot,unsigned pitch,unsigned velocity,unsigned source){(void)slot;(void)pitch;(void)velocity;(void)source;}
#include "../../firmware/buddy-play-direct.h"


static void poll_keys(int preset,uint32_t keys){
    now+=20;
    direct.bp_last=now;
    bp_input(preset,keys,1);
}
static void poll(int preset){poll_keys(preset,0);}
int main(void){
    /* Verify all 18 knob positions, including the final packed bits. */
    uint8_t values[BPK_COUNT];
    for(unsigned i=0;i<BPK_COUNT;i++)values[i]=(uint8_t)((i*43u+19u)&127u);
    values[BPK_PAIRS]=127;values[BPK_VOICES]=127;
    memcpy(bp_knob,values,sizeof values);
    assert(bp_remember_knobs(2));
    bp_load_knobs(1);
    assert(!memcmp(bp_knob,bp_defaults,sizeof bp_knob));
    bp_load_knobs(2);
    assert(!memcmp(bp_knob,values,sizeof values));
    bp_session_init();
    direct.connected=1;
    direct.bp_mask=1;
    direct.bp_found[0]=12;direct.bp_found[1]=42;direct.bp_found[2]=255;
    poll(0);          /* accept the new group before the name scan completes */
    direct.bp_slot=12;direct.bp_ready=1;
    poll(0);
    assert(sample_cc==12 && cutoff_cc==127);
    bp_knob_turn(BPK_CUTOFF,-27);
    bp_knob_turn(BPK_RESO,40);
    poll(0);
    assert(cutoff_cc==100);
    poll(1);
    assert(sample_cc==42 && cutoff_cc==127 && resonance_cc==0); /* no leak from First into Second */
    bp_knob_turn(BPK_CUTOFF,-72);
    poll(0);
    assert(cutoff_cc==55);
    poll(-1);
    assert(sample_cc==12 && cutoff_cc==100 && resonance_cc==40);
    poll(1);
    assert(sample_cc==42 && cutoff_cc==55);

    /* A fresh scan chose the same name in a different pack, at a different slot. */
    direct.bp_slot=7;direct.bp_prepared=0;direct.bp_ready=1;
    poll(0);
    assert(sample_cc==7 && cutoff_cc==55);

    /* A different name can use the same slot; a congested endpoint can't arm it early. */
    direct.bp_choice=2;direct.bp_prepared=0;direct.bp_ready=1;room=0;
    poll(0);
    assert(direct.bp_ready==1 && cutoff_cc==55);
    bp_knob_turn(BPK_CUTOFF,-20);
    room=32;
    poll(0);
    assert(direct.bp_ready==2 && sample_cc==7 && cutoff_cc==127);
    /* Reconnecting does not power off the FM-1. Unbound edits are ignored. */
    direct.connected=0;
    bp_knob_turn(BPK_CUTOFF,-30);
    poll(0);
    direct.connected=1;
    poll(0);
    direct.bp_choice=0;direct.bp_slot=25;direct.bp_ready=1;direct.bp_prepared=0;
    poll(0);
    assert(sample_cc==25 && cutoff_cc==100 && resonance_cc==40);
    /* Four tracks: default alternates L/R, A overrides to paired/poly,
       B overrides to mono. Both routing and timbre survive the round trip. */
    direct.bp_mask=15;
    poll(0);
    direct.bp_ready=1;direct.bp_prepared=0;
    poll(0);
    assert(bp_alt_right==10 && bp_wide_right==0);
    assert(bp_knob_turn(BPK_PAIRS,1));poll(0);
    assert(bp_knob_turn(BPK_VOICES,1));poll(0);
    assert(bp_wide_right==10 && bp_wide_left==5 && bp_voice_choice()==BPV_POLY);
    poll(1);
    assert(bp_alt_right==10 && bp_wide_right==0 && bp_voice_choice()==BPV_AUTO && cutoff_cc==55);
    assert(bp_knob_turn(BPK_VOICES,1));poll(0);
    assert(bp_knob_turn(BPK_VOICES,1));poll(0);
    assert(bp_wide_right==2 && bp_wide_left==1 && bp_voice_choice()==BPV_MONO);
    poll(-1);
    assert(bp_wide_right==10 && bp_wide_left==5 && bp_voice_choice()==BPV_POLY && cutoff_cc==100);
    assert(bp_track_slot[1]==21 && bp_track_slot[3]==21);
    poll(1);
    assert(bp_wide_right==2 && bp_wide_left==1 && bp_voice_choice()==BPV_MONO && cutoff_cc==55);
    assert(bp_track_slot[1]==43 && bp_track_slot[3]==42);
    /* The reserved room must cover a whole pair, and the second attack
       retries without replacing a pair just started in the same scan. */
    for(unsigned i=0;i<4;i++)direct.channels[i]=(uint8_t)i;
    poll(-1);
    const uint32_t first=(1u<<7)|(1u<<11),next=(1u<<14)|(1u<<16);
    capture_notes=1;room=64;poll_keys(0,first);
    assert(note_count==4);
    room=7;poll_keys(0,first|next);
    assert(note_count==4);
    room=8;poll_keys(0,first|next);
    assert(note_count==8);
    room=32;poll_keys(0,first|next);
    const uint16_t sequence[]={0x3c90,0x3c91,0x4092,0x4093,
                               0x3c80,0x3c81,0x4390,0x4391,
                               0x4082,0x4083,0x4592,0x4593};
    assert(note_count==sizeof sequence/sizeof sequence[0]);
    assert(!memcmp(notes,sequence,sizeof sequence));
    room=32;poll_keys(0,next);
    assert(note_count==sizeof sequence/sizeof sequence[0]);

    /* A later G must not be discarded with the deferred E's scan. */
    capture_notes=0;room=64;poll(1);poll(-1);
    capture_notes=1;note_count=0;
    room=8;poll_keys(0,first);
    assert(note_count==2);
    room=32;poll_keys(0,first|(1u<<14));
    const uint16_t later[]={0x3c90,0x3c91,0x4092,0x4093,
                            0x3c80,0x3c81,0x4390,0x4391};
    assert(note_count==sizeof later/sizeof later[0]);
    assert(!memcmp(notes,later,sizeof later));
    room=32;poll_keys(0,(1u<<11)|(1u<<14));
    assert(note_count==sizeof later/sizeof later[0]);

    /* Three genuinely simultaneous keys still make at most two pairs;
       the third isn't played later just because the queue opens. */
    capture_notes=0;room=64;poll(1);poll(-1);
    capture_notes=1;note_count=0;
    room=8;poll_keys(0,first|(1u<<14));
    assert(note_count==2);
    room=32;poll_keys(0,first|(1u<<14));
    assert(note_count==4);
    assert(!memcmp(notes,later,4*sizeof notes[0]));
    room=32;poll_keys(0,first|(1u<<14));
    assert(note_count==4);

    /* Neither PRESETS nor the automatic finder can override deferred
       discovery, even after clock silence, until an explicit Stop. */
    capture_notes=0;room=64;poll_keys(0,0);
    direct.bp_ready=0;direct.bp_auto=2;direct.explicit_stop=0;
    rhythm_playing=1;poll(1);
    assert(direct.job==DR_IDLE && direct.bp_auto==2);
    rhythm_playing=0;poll(0);
    assert(direct.job==DR_IDLE && direct.bp_auto==2);
    direct.explicit_stop=1;poll(0);
    assert(direct.job==DR_PLAY_SETTINGS && direct.bp_auto==0);

    /* Normal deferred knob recall owns the next lookup: PRESETS must
       neither replace it nor start a duplicate settings request. */
    direct.job=DR_IDLE;bp_ks.retry=2;
    poll(1);
    assert(direct.job==DR_IDLE && bp_ks.retry==2);
    bp_ks.retry=0;poll(1);
    assert(direct.job==DR_PLAY_SETTINGS);

    /* An active deliberate SAVE may delay the track heartbeat. A parked
       verified route does not permit note-ons or a replacement lookup;
       without a fresh heartbeat at completion its readiness retires. */
    direct.job=DR_IDLE;direct.bp_auto=0;direct.known_project=1;
    direct.bp_ready=2;direct.bp_mask=bp_mask=15;direct.bp_last=now;
    bp_previous=bp_pending=0;knob_saving=1;room=64;
    capture_notes=1;note_count=0;now+=1600;
    bp_input(1,1u<<7,1);
    assert(direct.bp_ready==2 && direct.job==DR_IDLE && note_count==0);
    knob_saving=0;bp_input(0,0,1);
    assert(direct.bp_ready==0 && note_count==0);

    return 0;
}
