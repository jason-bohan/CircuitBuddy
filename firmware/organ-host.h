#include "mixer-levels.h"
/* FM-1 runs at 44.1 kHz. Maximum cabinet delay is 38 frames here. */
#define ORGAN_DELAY 64
#include "organ.h"
enum { ORGAN_LANES = 7, ORGAN_LOCAL = 6 };
static Organ organ_lanes[ORGAN_LANES] PLAT_SPARE;
static uint8_t organ_registration[ORGAN_LANES], organ_speed[ORGAN_LANES], organ_slot=ORGAN_LOCAL;
static uint8_t organ_awake[ORGAN_LANES], organ_render_lanes[ORGAN_LANES], organ_render_count;
static unsigned organ_tail[ORGAN_LANES];
static const char *const organ_names[]={"Flute","Warm","Gospel","Full"};
static void organ_settings(unsigned slot,unsigned stops,unsigned speed){
    organ_registration[slot]=stops;organ_speed[slot]=speed;
    organ_patch(&organ_lanes[slot],stops,speed);
}
static void organ_reset(unsigned slot){
    organ_init(&organ_lanes[slot],44100);organ_settings(slot,1,0);
    organ_awake[slot]=0;organ_tail[slot]=0;
}
static void organ_key(unsigned slot,unsigned pitch,unsigned velocity,unsigned owner){
    Organ *o=&organ_lanes[slot];
    unsigned token=128*owner+pitch;
    if(velocity){organ_on(o,token,pitch,velocity);organ_awake[slot]=1;}
    else organ_off(o,token);
}
static void organ_silence(unsigned owner){
    for(unsigned s=0;s<ORGAN_LANES;s++)
        for(unsigned v=0;v<ORGAN_VOICES;v++){
            OrganVoice *voice=&organ_lanes[s].voices[v];
            if((voice->token/128)&owner)voice->held=0;
        }
}
static void organ_block(unsigned frames){
    organ_render_count=0;
    for(unsigned s=0;s<ORGAN_LANES;s++)if(organ_awake[s]){
        unsigned held=0;
        for(unsigned v=0;v<ORGAN_VOICES;v++)held|=organ_lanes[s].voices[v].held;
        if(held)organ_tail[s]=860; /* 18 ms release plus the cabinet delay */
        organ_render_lanes[organ_render_count++]=s;
        if(!held){
            if(organ_tail[s]<=frames){organ_tail[s]=0;organ_awake[s]=0;}
            else organ_tail[s]-=frames;
        }
    }
}
static void organ_mix(float *left,float *right){
    for(unsigned i=0;i<organ_render_count;i++){
        float l,r;organ_frame(&organ_lanes[organ_render_lanes[i]],&l,&r);
        float gain=mixer_gain[organ_render_lanes[i]+2];
        *left+=l*gain;*right+=r*gain;
    }
}
