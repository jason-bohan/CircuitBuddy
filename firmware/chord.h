/* SPDX-License-Identifier: MPL-2.0 */
#include "mixer-levels.h"
/* Chord engine: each held key plays a chord. K1 chooses the quality, K2 the voicing,
 * SEL the strum. A soft pad voice: two detuned saws per note through a one-pole
 * low-pass, with a gentle attack and release. Same lane model as bass.h: six
 * assignable tracks (slots 0-5 = tracks 3-8) plus the standalone engine (slot 6).
 * Needs cb_inc[75] (phase increment per pitch, 128 = one cycle) from the firmware. */
#define CHORD_SLOTS 7
#define CHORD_VOICES 12
#define CHORD_QUALITIES 10
#define CHORD_VOICINGS 4
#define CHORD_STRUMS 4

struct chord_patch {uint8_t quality,voicing,strum,tone;};
struct chord_lane {
    struct chord_patch patch;
    uint8_t owners[75],velocity[75];   /* held roots, by pitch-29 */
};
static struct chord_lane chord_lane[CHORD_SLOTS];
static unsigned chord_slot=6;

static const char *const chord_quality_name[CHORD_QUALITIES]={"Maj","Min","7","Maj7","Min7","Sus2","Sus4","Dim","Aug","Add9"};
static const char *const chord_voicing_name[CHORD_VOICINGS]={"Close","Open","Drop 2","Wide"};
static const char *const chord_strum_name[CHORD_STRUMS]={"Off","Fast up","Slow up","Slow down"};
/* Intervals above the root, in semitones; 0xff ends a chord shorter than four notes. */
static const uint8_t chord_intervals[CHORD_QUALITIES][4]={
    {0,4,7,0xff},{0,3,7,0xff},{0,4,7,10},{0,4,7,11},{0,3,7,10},
    {0,2,7,0xff},{0,5,7,0xff},{0,3,6,0xff},{0,4,8,0xff},{0,4,7,14}};

/* The chord a root plays, written into out[]; returns how many notes (3 or 4).
   Pitches outside 29-103 are folded back by octaves so every note sounds. */
static unsigned chord_notes(unsigned root,const struct chord_patch *p,uint8_t out[4]){
    const uint8_t *iv=chord_intervals[p->quality<CHORD_QUALITIES?p->quality:0];
    int n=0,note[4];
    for(unsigned i=0;i<4 && iv[i]!=0xff;i++)note[n++]=(int)root+iv[i];
    switch(p->voicing<CHORD_VOICINGS?p->voicing:0){
    case 1: if(n>2)note[1]+=12; break;                              /* Open: second note up an octave */
    case 2: if(n>=3)note[n-2]-=12; break;                            /* Drop 2: second from top down an octave */
    case 3: note[0]-=12; if(n>2)note[n-1]+=12; break;                /* Wide: root down, top up */
    default: break;                                                  /* Close */
    }
    for(int i=0;i<n;i++){
        while(note[i]<29)note[i]+=12;
        while(note[i]>103)note[i]-=12;
        out[i]=(uint8_t)note[i];
    }
    return (unsigned)n;
}

static void chord_note(unsigned slot,unsigned pitch,unsigned velocity,unsigned owner){
    if(slot>=CHORD_SLOTS || pitch<29 || pitch>103)return;
    struct chord_lane *l=&chord_lane[slot];unsigned p=pitch-29;
    if(velocity){l->owners[p]|=owner;l->velocity[p]=velocity;}
    else l->owners[p]&=~owner;
}
static void chord_release(unsigned owner){
    for(unsigned s=0;s<CHORD_SLOTS;s++)for(unsigned p=0;p<75;p++)chord_lane[s].owners[p]&=~owner;
}

struct chord_voice {
    unsigned slot,pitch,root,delay;   /* delay: frames before a strummed note starts */
    float level,target,phase_a,phase_b,increment,low,coef;
};
static struct chord_voice chord_voices[CHORD_VOICES];
static unsigned chord_active[CHORD_VOICES],chord_active_count;

/* Once per audio block: the wanted notes, matched to running voices so held notes never retrigger. */
static void chord_block(uint32_t frames){
    unsigned used=0,slots[CHORD_VOICES],pitches[CHORD_VOICES],roots[CHORD_VOICES],order[CHORD_VOICES],count[CHORD_VOICES];
    uint8_t targets[CHORD_VOICES];
    for(unsigned s=0;s<CHORD_SLOTS && used<CHORD_VOICES;s++){
        struct chord_lane *l=&chord_lane[s];
        for(unsigned p=0;p<75 && used<CHORD_VOICES;p++){
            if(!l->owners[p])continue;
            uint8_t notes[4];unsigned n=chord_notes(p+29,&l->patch,notes);
            for(unsigned j=0;j<n && used<CHORD_VOICES;j++){
                slots[used]=s;pitches[used]=notes[j];roots[used]=p+29;order[used]=j;count[used]=n;
                targets[used++]=l->velocity[p];
            }
        }
    }
    unsigned reserved=0,match[CHORD_VOICES];
    for(unsigned i=0;i<used;i++){
        match[i]=CHORD_VOICES;
        for(unsigned v=0;v<CHORD_VOICES;v++)
            if(!(reserved&(1u<<v)) && chord_voices[v].slot==slots[i]+1 && chord_voices[v].pitch==pitches[i] && chord_voices[v].root==roots[i]){
                match[i]=v;reserved|=1u<<v;break;
            }
    }
    for(unsigned v=0;v<CHORD_VOICES;v++)chord_voices[v].target=0;
    for(unsigned i=0;i<used;i++){
        unsigned v=match[i];
        struct chord_patch patch=chord_lane[slots[i]].patch;
        if(v==CHORD_VOICES){   /* a new note: take a free voice, else the quietest */
            for(unsigned k=0;k<CHORD_VOICES;k++)if(!(reserved&(1u<<k)) &&
               (v==CHORD_VOICES || chord_voices[k].level<chord_voices[v].level))v=k;
            reserved|=1u<<v;chord_voices[v]=(struct chord_voice){0};
            chord_voices[v].slot=slots[i]+1;chord_voices[v].pitch=pitches[i];chord_voices[v].root=roots[i];
            chord_voices[v].increment=cb_inc[pitches[i]-29]/128.0f;
            chord_voices[v].phase_b=.37f;   /* the two saws start apart */
            unsigned strum=patch.strum<CHORD_STRUMS?patch.strum:0,step=strum==1?529:strum?1764:0; /* 12 ms, 40 ms */
            unsigned rank=strum==3?count[i]-1-order[i]:order[i];
            chord_voices[v].delay=step*rank;
        }
        struct chord_voice *voice=&chord_voices[v];
        float t=patch.tone/127.0f;
        voice->coef=.02f+.55f*t*t;
        voice->target=targets[i]/127.0f;
    }
    chord_active_count=0;
    for(unsigned v=0;v<CHORD_VOICES;v++)
        if(chord_voices[v].target || chord_voices[v].level>.0001f)chord_active[chord_active_count++]=v;
        else if(!(reserved&(1u<<v)))chord_voices[v].slot=0;
    (void)frames;
}
/* Once per frame: the mixed pad, mono, roughly -1..1 with twelve voices at full velocity. */
static float chord_sample(void){
    float sum=0;
    for(unsigned i=0;i<chord_active_count;i++){
        struct chord_voice *v=&chord_voices[chord_active[i]];
        if(v->delay){v->delay--;continue;}
        v->level+=(v->target-v->level)*(v->target>v->level?.0016f:.00035f);   /* ~15 ms attack, ~65 ms-scale release */
        v->phase_a+=v->increment;if(v->phase_a>=1)v->phase_a-=1;
        v->phase_b+=v->increment*1.0041f;if(v->phase_b>=1)v->phase_b-=1;     /* about +7 cents */
        float raw=(2*v->phase_a-1)+(2*v->phase_b-1);
        v->low+=v->coef*(raw-v->low);
        sum+=.05f*v->level*mixer_gain[v->slot+1]*v->low;
    }
    return sum;
}
