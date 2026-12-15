/* The firmware sender carries the 303-class Bass fields (ENGINE bytes 17-23) to the native decoder
   on both ports, and sends them again when the Bass patch changes. */
#define main previous_pressure_main
#include "logical_pressure.c"
#undef main

static void expect(unsigned link,const struct bass_patch *p,unsigned preset){
    const CBLogicalState *s=&sinks[link];
    assert(s->page==CB_BASS && s->engine==4 && s->has_engine && s->has_bass);
    assert(s->cutoff==p->cutoff && s->resonance==p->resonance && s->poly==p->poly && s->arp==p->arp);
    assert(s->bass_envmod==p->envmod && s->bass_decay==p->decay && s->bass_accent==p->accent);
    assert(s->bass_drive==p->drive && s->bass_wave==p->wave && s->bass_slide==p->slide);
    assert(s->bass_preset==preset && !s->has_organ);
}

int main(void){
    cb_logical_reset(&sinks[0]);cb_logical_reset(&sinks[1]);
    cb_page=CB_BASS;bass_slot=1;
    struct bass_patch *p=&bass_lane[1].patch;
    bass_apply_preset(p,0);
    for(unsigned link=0;link<2;link++){send_frame(link,200);assert(sinks[link].track==4);expect(link,p,0);}

    /* A preset load, then each knob page: every change reaches the viewer. */
    bass_apply_preset(p,4);send_frame(1,200);expect(1,p,4);
    assert(sinks[1].bass_drive==96 && sinks[1].bass_accent==127);
    bass_knobs(p,1,-30,+20);send_frame(1,200);expect(1,p,16);   /* off the preset: Custom */
    bass_knobs(p,2,-27,+31);send_frame(1,200);expect(1,p,16);
    bass_knobs(p,3,+64,-72);send_frame(1,200);expect(1,p,16);
    assert(sinks[1].bass_wave==64 && sinks[1].bass_slide==0);
    p->poly=1;p->arp=2;send_frame(1,200);expect(1,p,16);
    bass_knobs(p,4,+1,0);send_frame(1,200);expect(1,p,0);        /* from Custom, K1 starts at the first preset */
    expect(0,&(struct bass_patch){62,38,0,0,80,52,96,24,0,64},0); /* the USB port was not stepped */
    send_frame(0,200);expect(0,p,0);

    /* Another lane: PAGE fits, ENGINE does not; the old lane's Bass is not shown on the new one. */
    bass_slot=2;bass_apply_preset(&bass_lane[2].patch,11);send_frame(1,4);
    assert(sinks[1].track==5 && !sinks[1].has_bass);
    send_frame(1,200);expect(1,&bass_lane[2].patch,11);

    /* Other pages carry no Bass fields. */
    cb_page=CB_SYNTH;send_frame(1,200);
    assert(sinks[1].has_engine && !sinks[1].has_bass);
    return 0;
}
