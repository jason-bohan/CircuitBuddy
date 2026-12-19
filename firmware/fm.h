/* SPDX-License-Identifier: MPL-2.0 */
#include "mixer-levels.h"
/* FM engine (engine type 6): two operators, a carrier and one modulator.
 *
 * The carrier is a sine at the note's pitch. The modulator is a sine at
 * ratio x that pitch, and its output bends the carrier's phase. Its own
 * output feeds back into its phase, which turns it from a sine towards a
 * saw as feedback rises. What gives the voice its shape is the modulator's
 * envelope: it starts at full depth on the attack (bright, metallic) and
 * decays exponentially to nothing, so the tail is the carrier alone (mellow).
 *
 * Same lane model as bass.h and chord.h: six assignable tracks (slots 0-5 =
 * tracks 3-8) plus the standalone engine (slot 6), note-on/off through owner
 * bits, a block function that assigns voices, and a per-sample render that
 * returns a float to add into the mono mix.
 *
 * Included by audio.h after fastmath.h, bass.h and chord.h. It needs
 * cb_inc[75] (phase increment per pitch, 128 = one cycle), fm_exp2f() and
 * fm_sin_turns() from the firmware's maths; tests/firmware/fm_test.c supplies its own
 * copies of those three, which is why nothing here includes a header. */
#define FM_SLOTS 7
#define FM_VOICES 6
#define FM_RATIOS 8
#define FM_RATE 44100.0f
#define FM_INDEX_MAX 1.6f      /* carrier phase deviation at depth 127, in turns */
#define FM_FEEDBACK_MAX .35f   /* modulator self-modulation at feedback 127, in turns */

struct fm_patch {uint8_t ratio,depth,feedback,decay;};
struct fm_lane {
    struct fm_patch patch;
    uint8_t keys[75],owners[75],velocity[75],count;
};
static struct fm_lane fm_lane[FM_SLOTS];
static unsigned fm_slot=6;

/* Ratio index 0..7 into the modulator's frequency relative to the carrier. */
static const float fm_ratio[FM_RATIOS]={.5f,1.0f,1.5f,2.0f,3.0f,4.0f,5.0f,7.0f};
static const char *const fm_ratio_name[FM_RATIOS]={"1/2","1","3/2","2","3","4","5","7"};

/* The modulator envelope's time constant, in seconds: 20 ms at decay 0,
 * 2.95 s at 127. A pure exponential, so the panel can draw the same curve
 * the audio runs. */
static float fm_decay_tau(unsigned decay){
    if(decay>127)decay=127;
    return fm_exp2f(7.2f*(float)decay/127.0f-5.64f);
}

static void fm_note(unsigned slot,unsigned pitch,unsigned velocity,unsigned owner){
    if(slot>=FM_SLOTS || pitch<29 || pitch>103)return;
    struct fm_lane *l=&fm_lane[slot];unsigned p=pitch-29,n=l->count;
    if(velocity){l->owners[p]|=owner;l->velocity[p]=velocity;}
    else{l->owners[p]&=~owner;if(l->owners[p])return;}
    unsigned i=0;while(i<n && l->keys[i]!=p)i++;
    if(i<n){for(;i+1<n;i++)l->keys[i]=l->keys[i+1];n--;}
    if(velocity)l->keys[n++]=p;
    l->count=n;
}
static void fm_release(unsigned owner){
    for(unsigned s=0;s<FM_SLOTS;s++)for(unsigned p=0;p<75;p++)
        if(fm_lane[s].owners[p]&owner)fm_note(s,p+29,0,owner);
}

struct fm_voice {
    unsigned slot,pitch;
    float level,target;            /* output envelope, 0..1 */
    float carrier,modulator;       /* phases in turns */
    float increment,mod_increment;
    float index;                   /* carrier phase deviation at the envelope's peak, turns */
    float feedback;                /* modulator self-modulation, turns */
    float env,env_coef;            /* the modulator's exponential envelope */
    float bend;                    /* the modulator's last output, for its feedback */
};
static struct fm_voice fm_voices[FM_VOICES];
static unsigned fm_active[FM_VOICES],fm_active_count;

/* Once per audio block: the wanted notes, matched to running voices so a held
   key never retriggers. New notes take the oldest free voice, else the
   quietest one. */
static void fm_block(uint32_t frames){
    unsigned used=0,slots[FM_VOICES],pitches[FM_VOICES];
    uint8_t targets[FM_VOICES];
    for(unsigned s=0;s<FM_SLOTS && used<FM_VOICES;s++){
        struct fm_lane *l=&fm_lane[s];unsigned n=l->count;
        for(unsigned j=0;j<n && used<FM_VOICES;j++){
            unsigned p=l->keys[n-1-j];             /* newest note first */
            slots[used]=s;pitches[used]=p;targets[used++]=l->velocity[p];
        }
    }
    unsigned reserved=0,match[FM_VOICES];
    for(unsigned i=0;i<used;i++){
        match[i]=FM_VOICES;
        for(unsigned v=0;v<FM_VOICES;v++)
            if(!(reserved&(1u<<v)) && fm_voices[v].slot==slots[i]+1 && fm_voices[v].pitch==pitches[i]){
                match[i]=v;reserved|=1u<<v;break;
            }
    }
    for(unsigned v=0;v<FM_VOICES;v++)fm_voices[v].target=0;
    for(unsigned i=0;i<used;i++){
        unsigned v=match[i];
        if(v==FM_VOICES){                              /* a new note: a free voice, else the quietest */
            for(unsigned k=0;k<FM_VOICES;k++)if(!(reserved&(1u<<k)) &&
               (v==FM_VOICES || fm_voices[k].level<fm_voices[v].level))v=k;
            reserved|=1u<<v;fm_voices[v]=(struct fm_voice){0};
            fm_voices[v].slot=slots[i]+1;fm_voices[v].pitch=pitches[i];
            fm_voices[v].increment=cb_inc[pitches[i]]/128.0f;
            fm_voices[v].env=1;                        /* the attack starts brighter than the patch's depth alone */
        }
        struct fm_voice *voice=&fm_voices[v];
        struct fm_patch patch=fm_lane[slots[i]].patch;
        unsigned ratio=patch.ratio<FM_RATIOS?patch.ratio:0;
        voice->mod_increment=voice->increment*fm_ratio[ratio];
        voice->index=FM_INDEX_MAX*(patch.depth>127?127:patch.depth)/127.0f;
        voice->feedback=FM_FEEDBACK_MAX*(patch.feedback>127?127:patch.feedback)/127.0f;
        voice->env_coef=fm_exp2f(-1.0f/(FM_RATE*fm_decay_tau(patch.decay)));
        voice->target=targets[i]/127.0f;
    }
    fm_active_count=0;
    for(unsigned v=0;v<FM_VOICES;v++)if(fm_voices[v].target || fm_voices[v].level>.0001f)
        fm_active[fm_active_count++]=v;
    else if(!(reserved&(1u<<v)))fm_voices[v].slot=0;
    (void)frames;
}

/* Once per frame: the mixed FM, mono. Six voices at full velocity stay under
   0.9, so the voice gain below needs no limiter after it. */
static float fm_sample(void){
    float sum=0;
    for(unsigned i=0;i<fm_active_count;i++){
        struct fm_voice *v=&fm_voices[fm_active[i]];
        v->level+=(v->target-v->level)*(v->target?.004f:.0028f);   /* ~6 ms attack, ~40 ms-scale release */
        v->env*=v->env_coef;
        v->carrier+=v->increment;if(v->carrier>=1)v->carrier-=1;
        v->modulator+=v->mod_increment;if(v->modulator>=1)v->modulator-=1;
        float modulator=fm_sin_turns(v->modulator+v->feedback*v->bend);
        v->bend=modulator;
        sum+=.15f*v->level*mixer_gain[v->slot+1]*fm_sin_turns(v->carrier+v->index*v->env*modulator);
    }
    return sum;
}
