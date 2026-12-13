/* Exercise the actual firmware sender and the native decoder on both ports. */
#define main previous_pressure_main
#include "logical_pressure.c"
#undef main

int main(void){
    cb_logical_reset(&sinks[0]);cb_logical_reset(&sinks[1]);
    cb_page=CB_ORGAN;organ_slot=ORGAN_LOCAL;
    organ_settings(ORGAN_LOCAL,0,0);
    for(unsigned link=0;link<2;link++){
        send_frame(link,200);
        assert(sinks[link].page==16 && sinks[link].track==0 && sinks[link].has_organ);
        assert(sinks[link].organ_stops==0 && sinks[link].organ_speed==0);
    }
    organ_slot=1;
    organ_settings(1,2,65);
    send_frame(1,200);
    assert(sinks[1].track==4 && sinks[1].has_organ);
    assert(sinks[1].organ_stops==2 && sinks[1].organ_speed==65);
    organ_settings(1,3,127);
    send_frame(1,30);
    assert(sinks[1].organ_stops==3 && sinks[1].organ_speed==127);
    assert(sinks[0].track==0 && sinks[0].organ_speed==0);

    /* On a new lane, enough room for PAGE but not ENGINE: no stale Organ. */
    organ_slot=2;organ_settings(2,1,37);send_frame(1,4);
    assert(sinks[1].track==5 && !sinks[1].has_organ);
    send_frame(1,200);
    assert(sinks[1].has_organ && sinks[1].organ_stops==1 && sinks[1].organ_speed==37);

    cb_page=CB_SYNTH;send_frame(1,200);
    assert(sinks[1].has_engine && !sinks[1].has_organ);
    return 0;
}
