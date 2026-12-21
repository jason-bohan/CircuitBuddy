/* SPDX-License-Identifier: MPL-2.0 */
#include <assert.h>
#include <stdint.h>
#include <string.h>

#define PLAT_POOL
#define BP_NAMES 3u
#define BP_ZONES 1u
#define BP_MONO 2u
#define BP_LOOP 1u
#define TO_USB 1u
enum { CB_BUDDY_PLAY=18, DR_IDLE=0, DR_PLAY_SETTINGS };
static const char *const bp_names[BP_NAMES]={"First","Second","Third"};
static const uint8_t bp_flags[BP_NAMES]={0,0,0};
static const uint8_t bp_takes[BP_NAMES][BP_ZONES][2]={{{255,255}},{{255,255}},{{255,255}}};
static const uint8_t bp_roots[BP_ZONES]={60};
static struct {
    unsigned connected,quiet,job;
    uint8_t bp_choice,bp_slot,bp_ready,bp_shown,bp_mask,bp_prepared,bp_found[BP_NAMES],channels[8];
    uint32_t bp_last,bp_pads;
    int8_t bp_pad_octave;
    uint8_t bp_pad_vel[25];
} direct;

static unsigned cb_page=CB_BUDDY_PLAY,cb_dirty,cb_octave=2;
static uint8_t cb_velocity[27];
static void cb_keyboard_octave(int octave){cb_octave=(unsigned)octave;}
static uint32_t now=50;
static unsigned cutoff_cc, sample_cc, resonance_cc, room=32;
static uint32_t plat_ms(void){return now;}
static unsigned plat_midi_out_room(unsigned port){assert(port==TO_USB);return room;}
static void plat_midi_send(uint32_t packet,unsigned port){
    assert(port==TO_USB);
    if((packet&0xffffu)!=0xb00bu)return;
    if(((packet>>16)&255u)==27)cutoff_cc=packet>>24;
    if(((packet>>16)&255u)==28)resonance_cc=packet>>24;
    if(((packet>>16)&255u)==8)sample_cc=packet>>24;
}
static void direct_status(const char *msg){(void)msg;}
static void direct_begin(unsigned job){direct.job=job;}
static void cb_enter(unsigned page){cb_page=page;}
#include "../../firmware/buddy-play-direct.h"
static unsigned bp_store_slot(unsigned preset){return preset<BP_NAMES?preset:BP_STORE_ROWS;}


static void poll(int preset){
    now+=20;
    direct.bp_last=now;
    bp_input(preset,0,1);
}
int main(void){
    /* Verify all 18 knob positions, including the final packed bits. */
    uint8_t values[BPK_COUNT];
    for(unsigned i=0;i<BPK_COUNT;i++)values[i]=(uint8_t)((i*43u+19u)&127u);
    memcpy(bp_knob,values,sizeof values);
    assert(bp_remember_knobs(2));
    bp_load_knobs(1);
    assert(!memcmp(bp_knob,bp_defaults,sizeof bp_knob));
    bp_load_knobs(2);
    assert(!memcmp(bp_knob,values,sizeof values));
    memset(bp_store_wire,0,sizeof bp_store_wire);
    bp_load_knobs(BP_NAMES);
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
    return 0;
}
