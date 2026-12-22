/* Actual FM-1 logical sender → native decoder, with independent endpoint backpressure. */
#define main previous_pressure_main
#include "logical_pressure.c"
#undef main

int main(void){
    cb_logical_reset(&sinks[0]);cb_logical_reset(&sinks[1]);
    cb_page=CB_BUDDY_PLAY;direct.bp_ready=2;direct.bp_choice=27;
    direct.have_pack=1;direct.pack=4;direct.bp_mask=56;cb_knob_page=3;bp_focus=BPK_PITCH;
    bp_pitch_range=12;bp_mod_ms=667;bp_knob[BPK_CUTOFF]=81;
    bp_voice[3].key=1;bp_voice[3].pitch=60;bp_env[3].phase=BPV_HELD;
    bp_voice[4].pitch=64;bp_env[4].phase=BPV_TAIL;
    for(unsigned link=0;link<2;link++){
        send_frame(link,200);
        assert(sinks[link].page==18 && sinks[link].engine==9 && sinks[link].has_buddy);
        assert(!strcmp(sinks[link].title,"Blunt"));
        assert(sinks[link].buddy_preset==27 && sinks[link].buddy_knobs[BPK_CUTOFF]==81);
        assert(sinks[link].buddy_pitch_range==12 && sinks[link].buddy_mod_ms==667);
        assert(sinks[link].buddy_phases[3]==2 && sinks[link].buddy_pitches[3]==60);
        assert(sinks[link].buddy_phases[4]==3 && sinks[link].buddy_pitches[4]==64);
        assert(sinks[link].buddy_phases[5]==1 && sinks[link].buddy_pitches[5]==0);
    }
    bp_knob[BPK_CUTOFF]=91;send_frame(1,100);
    assert(sinks[1].buddy_knobs[BPK_CUTOFF]==91 && sinks[0].buddy_knobs[BPK_CUTOFF]==81);
    direct.bp_choice=28;bp_knob[BPK_CUTOFF]=103;send_frame(1,4);
    assert(!sinks[1].has_buddy); /* PAGE arrived, payload could not fit */
    send_frame(1,200);
    assert(sinks[1].has_buddy && sinks[1].buddy_preset==28 && sinks[1].buddy_knobs[BPK_CUTOFF]==103);
    assert(!strcmp(sinks[1].title,"Foam Glass"));
    direct.bp_choice=27;bp_knob[BPK_CUTOFF]=91;send_frame(1,200);
    assert(sinks[1].has_buddy && sinks[1].buddy_preset==27 && sinks[1].buddy_knobs[BPK_CUTOFF]==91);
    cb_page=CB_SYNTH;send_frame(1,200);
    assert(!sinks[1].has_buddy);
    return 0;
}
