/* Exercise the real voice release/stream code with a bounded MIDI endpoint.
   Reuse the existing lightweight compiled preset-recall harness. */
#define main preset_recall_main
#include "buddy_play_preset_recall_test.c"
#undef main

static void arm_tail(void){
    direct.connected=1;direct.bp_ready=2;direct.bp_mask=bp_mask=8;
    direct.channels[3]=bp_voice[3].channel=11;bp_voice[3].note=60;
    direct.bp_last=now;direct.job=DR_IDLE;direct.quiet=0;
    bp_mode_owned=8;bp_cc_sent[3][4]=0;bp_knob[BPK_OUTPUT]=60;
    bp_env[3].phase=BPV_TAIL;bp_env[3].at=now-2000u;
    bp_voice[3].key=0;
}

int main(void){
    now=3000;capture_notes=1;arm_tail();
    room=1;bp_stream();
    assert(note_count==1 && notes[0]==0x3c8b);
    assert(room==0 && bp_env[3].phase==BPV_RESTORE && bp_cc_sent[3][4]==0);
    room=1;now+=5;bp_stream();
    assert(note_count==1 && room==0);
    assert(bp_env[3].phase==BPV_IDLE && bp_cc_sent[3][4]==60);

    /* If a project or pack was retired while the Level retry was pending,
       not even one old CC may escape into the new project. */
    now+=5;arm_tail();room=1;bp_stream();
    assert(note_count==2 && bp_env[3].phase==BPV_RESTORE);
    direct.bp_ready=0;room=1;
    assert(bp_release(0));
    assert(note_count==2 && room==1 && bp_env[3].phase==BPV_IDLE);

    /* A hard page exit must stop the original channel first, then retry the
       trim when the MIDI queue has one free word. Never send duplicate off. */
    now+=5;arm_tail();bp_voice[3].key=32;bp_env[3].phase=BPV_HELD;
    room=0;assert(!bp_release(0));assert(note_count==2);
    room=1;assert(!bp_release(0));assert(note_count==3 && notes[2]==0x3c8b);
    room=1;assert(bp_release(0));assert(note_count==3 && room==0);
    assert(bp_env[3].phase==BPV_IDLE && bp_cc_sent[3][4]==60);

    /* A non-owned single-track mode may be a still-ringing one-shot. */
    now+=5;arm_tail();bp_mode_owned=0;room=2;bp_stream();
    assert(note_count==4 && room==1 && bp_env[3].phase==BPV_IDLE && bp_cc_sent[3][4]==0);
}
