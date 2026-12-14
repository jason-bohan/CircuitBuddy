/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_MIXER_LEVELS_H
#define CB_MIXER_LEVELS_H
/* Project slots 0..7; element 8 is unity for standalone voices. */
static float mixer_gain[9]={1,1,1,1,1,1,1,1,1};
/* Session trims in percent. The Rhythm owns the final analogue master. */
static volatile unsigned char mixer_level[8]={100,100,100,100,100,100,100,100};
static volatile unsigned mixer_return=100;
static float mixer_return_gain=1;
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
    for(unsigned i=0;i<6;i++){
        unsigned pan=mixer_pan[i];
        mixer_pan_l[i]=mixer_ramp(mixer_pan_l[i],pan>100?200-pan:100);
        mixer_pan_r[i]=mixer_ramp(mixer_pan_r[i],pan<100?pan:100);
    }
}
#endif
