/* FM-1 output boost and soft clip (firmware/mixer-levels.h), standalone:
 * cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined tests/firmware/mixer_levels_test.c -lm -o /tmp/ml && /tmp/ml */
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include "../../firmware/mixer-levels.h"

static void test_soft_clip_shape(void){
    /* Unity, bit for bit, up to the knee: an unboosted single part is untouched. */
    for(float x=-MIXER_KNEE;x<=MIXER_KNEE;x+=.001f)assert(mixer_soft_clip(x)==x);
    /* Above it: odd, rising, below full scale, and continuous with slope 1 at the knee. */
    float last=mixer_soft_clip(MIXER_KNEE);
    for(float x=MIXER_KNEE+.001f;x<64.f;x*=1.01f){
        float y=mixer_soft_clip(x);
        assert(y>last && y<1.f && mixer_soft_clip(-x)==-y);
        last=y;
    }
    const float d=1e-3f,slope=(mixer_soft_clip(MIXER_KNEE+d)-MIXER_KNEE)/d;
    assert(fabsf(slope-1.f)<.01f);
    /* Old full scale (1.0) now comes out 1.4 dB lower; +12 dB over full scale stays under -0.2 dB. */
    assert(fabsf(20.f*log10f(mixer_soft_clip(1.f))+1.41f)<.05f);
    assert(mixer_soft_clip(3.98f)>.94f);
    assert(mixer_soft_clip(INFINITY)==1.f && mixer_soft_clip(-INFINITY)==-1.f);
}

static void test_boost_steps_and_ramp(void){
    for(unsigned i=0;i<MIXER_BOOST_STEPS;i++)
        assert(fabsf(20.f*log10f(mixer_boost_table[i])-3.f*(float)i)<.001f);
    mixer_boost=2;
    for(unsigned b=0;b<40;b++)mixer_begin_block();
    assert(mixer_boost_gain==mixer_boost_table[2]);
    mixer_boost=0;
    mixer_begin_block();
    assert(mixer_boost_gain>1.f && mixer_boost_gain<mixer_boost_table[2]);  /* ramps, no step */
    for(unsigned b=0;b<40;b++)mixer_begin_block();
    assert(mixer_boost_gain==1.f);
    mixer_boost=99;                       /* out of range reads as 0 dB */
    mixer_begin_block();
    assert(mixer_boost_gain==1.f);
}

int main(void){
    test_soft_clip_shape();
    test_boost_steps_and_ramp();
    puts("mixer levels: ok");
    return 0;
}
