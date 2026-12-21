/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_MIXER_LEVELS_H
#define CB_MIXER_LEVELS_H
/* Project slots 0..7; element 8 is unity for standalone voices. */
static float mixer_gain[9]={1,1,1,1,1,1,1,1,1};
/* Session trims in percent. The Rhythm owns the final analogue master. */
static volatile unsigned char mixer_level[8]={100,100,100,100,100,100,100,100};
static volatile unsigned mixer_return=100;
static float mixer_return_gain=1;
/* FM-1 Settings "Output Boost": 0..4 steps of 3 dB on the whole FM-1 output, before the
   soft clip. A setting, not the Return trim: trims travel in 7-bit SysEx and stop at 100 %.
   Session-only, like the other FM-1 settings; it starts at 0 dB. */
#define MIXER_BOOST_STEPS 5u
static volatile unsigned mixer_boost;
static float mixer_boost_gain=1;
static const float mixer_boost_table[MIXER_BOOST_STEPS]={1.f,1.4125375f,1.9952623f,2.8183829f,3.9810717f};
/* Unity below MIXER_KNEE (-3 dBFS). Above it the excess bends smoothly toward full scale
   (x/(1+x): slope 1 at the knee, never reaching 1), so a boosted or dense mix saturates
   instead of hard-clipping. One divide, and only for a sample over the knee. */
#define MIXER_KNEE .7f
static inline float mixer_soft_clip(float x){
    const float a=x<0?-x:x;
    if(a<=MIXER_KNEE)return x;
    const float over=(a-MIXER_KNEE)*(1.f/(1.f-MIXER_KNEE));
    const float y=1.f-(1.f-MIXER_KNEE)/(1.f+over);   /* = knee + (1-knee)*over/(1+over); infinity -> 1 */
    return x<0?-y:y;
}
/* Addressed WTS slots (rack 2..7). 100 is neutral; levels are independent. */
static volatile unsigned char mixer_pan[6]={100,100,100,100,100,100};
static float mixer_pan_l[6]={1,1,1,1,1,1},mixer_pan_r[6]={1,1,1,1,1,1};
static inline void mixer_center_pans(void){
    for(unsigned i=0;i<6;i++)mixer_pan[i]=100;
}
static inline float mixer_ramp(float value,unsigned percent){
    float goal=percent*.01f,delta=goal-value;
    return delta<.0001f && delta>-.0001f?goal:value+.5f*delta;
}
static inline void mixer_begin_block(void){
    for(unsigned ch=1;ch<8;ch++)mixer_gain[ch]=mixer_ramp(mixer_gain[ch],mixer_level[ch]);
    mixer_return_gain=mixer_ramp(mixer_return_gain,mixer_return);
    {
        const float goal=mixer_boost_table[mixer_boost<MIXER_BOOST_STEPS?mixer_boost:0],delta=goal-mixer_boost_gain;
        mixer_boost_gain=delta<.0001f && delta>-.0001f?goal:mixer_boost_gain+.5f*delta;
    }
    for(unsigned i=0;i<6;i++){
        unsigned pan=mixer_pan[i];
        mixer_pan_l[i]=mixer_ramp(mixer_pan_l[i],pan>100?200-pan:100);
        mixer_pan_r[i]=mixer_ramp(mixer_pan_r[i],pan<100?pan:100);
    }
}
#endif
