#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "../../firmware/organ.h"

static void advance(Organ *o, int frames) {
    float l,r;
    while (frames--) {
        organ_frame(o,&l,&r);
        assert(isfinite(l) && isfinite(r) && fabsf(l)<1 && fabsf(r)<1);
    }
}
static unsigned held(const Organ *o) {
    unsigned n=0;
    for (unsigned i=0; i<ORGAN_VOICES; ++i) n+=o->voices[i].held;
    return n;
}
int main(void) {
    Organ o;
    organ_init(&o,44100);
    organ_on(&o,1,69,127); organ_on(&o,2,69,96); organ_off(&o,1);
    assert(held(&o)==1);
    organ_on(&o,2,69,0); assert(held(&o)==0);
    for (unsigned i=0;i<8;++i) organ_on(&o,10+i,48+i*4,127);
    advance(&o,4410); assert(held(&o)==8);
    organ_off(&o,12); organ_on(&o,20,64,127); organ_off(&o,12);
    assert(held(&o)==8); /* late release from the stolen voice */
    organ_patch(&o,3,127);
    advance(&o,1); assert(o.rotor_hz>.7f && o.rotor_hz<.71f);
    advance(&o,88200); assert(o.rotor_hz>6.65f && o.rotor_hz<6.71f);
    for (unsigned i=0;i<32;++i) organ_off(&o,i);
    advance(&o,4410);
    float l,r; organ_frame(&o,&l,&r); assert(l==0 && r==0);
    organ_init(&o,48000); organ_on(&o,1,127,127);
    assert(o.voices[0].partials==2);
    advance(&o,2400);
    organ_init(&o,8000);
    for (unsigned i=0;i<8;++i) organ_on(&o,i,48+i,96);
    organ_on(&o,9,127,96);
    assert(held(&o)==8); /* an inaudible note must not steal a sounding voice */
    printf("Organ passes native polyphony, release ownership, stealing, rotor ramp, headroom and high-key limits (%zu bytes).\n",sizeof o);
}
