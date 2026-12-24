/* SPDX-License-Identifier: MPL-2.0 */
/* Bass (engine type 4): a TB-303-class acid voice. docs/BASS_ENGINE.md
 *
 * One oscillator morphing a band-limited saw into a square (PolyBLEP) feeds a
 * four-pole ladder. Its feedback runs through a 150 Hz highpass, so resonance
 * squeals without thinning the bass, and a soft clipper bounds the loop. A
 * filter envelope (4 ms attack, exponential decay) sweeps the cutoff by Env
 * Mod. A note at velocity 100 or more is accented: louder, brighter, its
 * filter decay fixed at 200 ms and its release at 50 ms, and the accent sweep
 * charges a slow capacitor, so a run of accents climbs. In Mono a note that
 * starts while the previous one is still held slides: the pitch glides over
 * Slide Time with no new attack. (The arp closes its gate between steps, so
 * each arp step is a new note.) Drive pushes the voice into
 * a soft saturator after the filter.
 *
 * The design follows Open303 by Robin Schmidt (MIT licence; notice below):
 * its feedback-highpassed TeeBee filter, the decay and accent envelope laws
 * and the slide as an RC glide on the pitch. The code is this file's own,
 * written for the FM-1: float only, no libm on the per-sample path, the
 * cutoff read from a quarter-octave table so the envelope costs no exp().
 *
 *   Open303 - Copyright (c) Robin Schmidt.
 *
 *   Permission is hereby granted, free of charge, to any person obtaining a copy
 *   of this software and associated documentation files (the "Software"), to deal
 *   in the Software without restriction, including without limitation the rights
 *   to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 *   copies of the Software, and to permit persons to whom the Software is
 *   furnished to do so, subject to the following conditions:
 *
 *   The above copyright notice and this permission notice shall be included in
 *   all copies or substantial portions of the Software.
 *
 *   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 *   IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 *   FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 *   AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 *   LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 *   OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
 *   THE SOFTWARE.
 */
#include "cb-protocol.h"
#include "fastmath.h"
#include "mixer-levels.h"
#define BASS_LOCAL_SLOT 6u
#define BASS_TRACK_TWO_SLOT 7u
#define BASS_SLOTS 8u /* six existing Buddy slots, standalone, and the addressed Track 2 */
#define BASS_VOICES 8
#define BASS_FIELDS 10 /* SysEx 72/73 carry 4 (the original patch) or all 10 */
#define BASS_RATE 44100.0f
/* The first four fields are the original patch, in their original order. */
struct bass_patch {uint8_t cutoff,resonance,poly,arp,envmod,decay,accent,drive,wave,slide;};
/* What an old four-field patch gets for the fields it lacks: Classic Acid's. */
static const uint8_t bass_extra_default[BASS_FIELDS-4]={80,52,96,24,0,64};

#define BASS_PRESETS 16
/* cutoff, resonance, env mod, decay, accent, drive, wave, slide. A preset leaves Mono/Poly and the arp alone. */
static const uint8_t bass_preset[BASS_PRESETS][8]={
    {62, 38, 80, 52, 96, 24,  0, 64},   /* Classic Acid */
    {40,108,112, 40,118, 40,  0, 64},   /* Squelch */
    {22, 20, 30, 70, 50, 10,110, 50},   /* Deep Sub */
    {34, 84, 92, 30, 90, 30, 64, 80},   /* Rubber */
    {70,120,100, 60,127, 96,  0, 72},   /* Screamer */
    {48, 60, 96, 18, 80, 20,127, 40},   /* Square Pluck */
    {28, 70, 60, 90, 70, 50,  0, 90},   /* Dark Roll */
    {54,100, 70, 26,100, 16, 40, 56},   /* Bubble */
    {80, 56, 54, 44, 84, 60, 20, 64},   /* Plastic */
    {44, 92, 76,100, 92, 12, 90, 70},   /* Hollow */
    {58, 30,104, 10, 76, 28,  0, 32},   /* Tight */
    {30,112,120,127,110, 36,  0,100},   /* Long Sweep */
    {66, 76, 84, 48,104,127, 30, 64},   /* Grit */
    {36, 44, 48, 76, 60,  0, 80, 76},   /* Velvet */
    {86, 90,127,  6,120, 44,  0, 24},   /* Chirp */
    {50, 20, 36, 84, 40,  8, 54, 88},   /* Mellow */
};
static const char *const bass_preset_name[BASS_PRESETS]={
    "Classic Acid","Squelch","Deep Sub","Rubber","Screamer","Square Pluck","Dark Roll","Bubble",
    "Plastic","Hollow","Tight","Long Sweep","Grit","Velvet","Chirp","Mellow"};

struct bass_lane {
    struct bass_patch patch;
    uint8_t keys[75],owners[75],velocity[75],count;
    unsigned origin,trigger; /* trigger: a note-on with no key held (a new gate, not a slide) */
};
static struct bass_lane bass_lane[BASS_SLOTS];
static unsigned bass_slot=BASS_LOCAL_SLOT,bass_clock_steps,bass_pulses,bass_last_clock,bass_clock_seen,bass_restart;
static unsigned bass_start_pending;
static float bass_period=5512.5f; /* sixteenth at 120 BPM, in audio frames */

/* A patch from SysEx (72) or a project: 4 fields (the rest from bass_extra_default) or all 10. 0: refused. */
static int bass_load(unsigned slot,const uint8_t *v,unsigned n){
    if(slot>=BASS_SLOTS || (n!=4 && n!=BASS_FIELDS))return 0;
    uint8_t b[BASS_FIELDS];
    for(unsigned i=0;i<BASS_FIELDS;i++){b[i]=i<n?v[i]:bass_extra_default[i-4];if(b[i]>127)return 0;}
    if(b[2]>1 || b[3]>3)return 0;
    bass_lane[slot].patch=(struct bass_patch){b[0],b[1],b[2],b[3],b[4],b[5],b[6],b[7],b[8],b[9]};
    return 1;
}
static void bass_fields(const struct bass_patch *p,uint8_t *out){
    const uint8_t b[BASS_FIELDS]={p->cutoff,p->resonance,p->poly,p->arp,p->envmod,p->decay,p->accent,p->drive,p->wave,p->slide};
    for(unsigned i=0;i<BASS_FIELDS;i++)out[i]=b[i];
}
static void bass_apply_preset(struct bass_patch *p,unsigned i){
    const uint8_t *s=bass_preset[i%BASS_PRESETS];
    p->cutoff=s[0];p->resonance=s[1];p->envmod=s[2];p->decay=s[3];p->accent=s[4];p->drive=s[5];p->wave=s[6];p->slide=s[7];
}
/* The preset the patch is exactly, else BASS_PRESETS (edited). */
static unsigned bass_preset_of(const struct bass_patch *p){
    for(unsigned i=0;i<BASS_PRESETS;i++){
        const uint8_t *s=bass_preset[i];
        if(p->cutoff==s[0] && p->resonance==s[1] && p->envmod==s[2] && p->decay==s[3] &&
           p->accent==s[4] && p->drive==s[5] && p->wave==s[6] && p->slide==s[7])return i;
    }
    return BASS_PRESETS;
}

#define BASS_PAGES 5

/* The Bass page's knob pages (a SELECT turn): Filter, Envelope, Accent, Voice, Preset. */
static int bass_bound(int v,int max){return v<0?0:v>max?max:v;}
/* A knob turn on knob page `page` (0 on the Bass roll). */
static void bass_knobs(struct bass_patch *p,unsigned page,int k1,int k2){
    uint8_t *a=&p->cutoff,*b=&p->resonance;
    if(page==1){a=&p->envmod;b=&p->decay;}
    else if(page==2){a=&p->accent;b=&p->drive;}
    else if(page==3){a=&p->wave;b=&p->slide;}
    else if(page==4){
        if(k1){unsigned now=bass_preset_of(p);
            int next=now==BASS_PRESETS?(k1>0?0:BASS_PRESETS-1):(int)now+(k1>0?1:-1);
            bass_apply_preset(p,(unsigned)bass_bound(next,BASS_PRESETS-1));}
        p->envmod=(uint8_t)bass_bound((int)p->envmod+k2,127);
        return;
    }
    *a=(uint8_t)bass_bound((int)*a+k1,127);*b=(uint8_t)bass_bound((int)*b+k2,127);
}

static void bass_note(unsigned slot,unsigned pitch,unsigned velocity,unsigned owner){
    if(slot>=BASS_SLOTS || pitch<29 || pitch>103)return;
    struct bass_lane *l=&bass_lane[slot];unsigned p=pitch-29,n=l->count;
    if(velocity){if(!n){l->origin=bass_clock_steps;l->trigger++;}l->owners[p]|=owner;l->velocity[p]=velocity;}
    else{l->owners[p]&=~owner;if(l->owners[p])return;}
    unsigned i=0;while(i<n && l->keys[i]!=p)i++;
    if(i<n){for(;i+1<n;i++)l->keys[i]=l->keys[i+1];n--;}
    if(velocity)l->keys[n++]=p;
    l->count=n;
}
static void bass_release(unsigned owner){
    for(unsigned s=0;s<BASS_SLOTS;s++)for(unsigned p=0;p<75;p++)
        if(bass_lane[s].owners[p]&owner)bass_note(s,p+29,0,owner);
}
static void bass_downbeat(void){
    bass_clock_steps=0;bass_restart++;
    for(unsigned s=0;s<BASS_SLOTS;s++)bass_lane[s].origin=0;
}
static void bass_clock(unsigned status){
    if(status==CB_MIDI_RT_START){bass_pulses=0;bass_start_pending=1;bass_downbeat();return;}
    if(status==CB_MIDI_RT_STOP){bass_clock_seen=0;bass_start_pending=0;return;}
    if(status!=CB_MIDI_RT_CLOCK)return;
    unsigned now=plat_ms(),delta=now-bass_last_clock;
    if(bass_clock_seen && delta>=8 && delta<=100)bass_period+=(delta*264.6f-bass_period)*.12f;
    bass_last_clock=now;bass_clock_seen=1;
    if(!(bass_pulses++%6)){
        /* The first Clock after Start is the downbeat. Re-anchor its gate
         * even if a late first pulse left time for a local step. */
        if(bass_start_pending){bass_start_pending=0;bass_downbeat();}
        else bass_clock_steps++;
    }
}

/* The ladder's one-pole coefficient g = 1 - exp(-2 pi fc / 44100) and the feedback at which it
 * self-oscillates, at fc = 20 Hz * 2^(i/4) (quarter octaves, 20 Hz .. 7.2 kHz). Worked out
 * offline from the filter's own transfer function (docs/BASS_ENGINE.md). */
#define BASS_CUT_STEPS 35
static const float bass_cut_g[BASS_CUT_STEPS]={
    0.00285f,0.00338f,0.00402f,0.00478f,0.00568f,0.00675f,0.00803f,0.00954f,0.01133f,0.01346f,0.01599f,0.01899f,
    0.02254f,0.02675f,0.03172f,0.03761f,0.04457f,0.05278f,0.06244f,0.07381f,0.08715f,0.10276f,0.12099f,0.14217f,
    0.16671f,0.19497f,0.22733f,0.26413f,0.30562f,0.35193f,0.40299f,0.45850f,0.51784f,0.58000f,0.64358f};
static const float bass_cut_k[BASS_CUT_STEPS]={
    4.010f,4.012f,4.014f,4.016f,4.018f,4.021f,4.024f,4.028f,4.032f,4.038f,4.045f,4.054f,
    4.064f,4.078f,4.094f,4.115f,4.141f,4.172f,4.210f,4.258f,4.316f,4.388f,4.476f,4.585f,
    4.722f,4.893f,5.110f,5.388f,5.749f,6.226f,6.871f,7.761f,9.020f,10.88f,13.70f};

struct bass_voice {
    unsigned slot,pitch,trigger;
    uint8_t mono,mix_slot;                /* Mono and arp share a voice; mix slot is separate from lane address. */
    float level,target,release;           /* amplitude: target 0 is the gate off */
    float phase,increment,glide,glide_coef,pitch_now; /* pitch_now: semitones above key 0, gliding */
    float env,env_attack,env_decay,accent_env,accent_cap;
    float cut,env_depth,accent_depth,keytrack,res,wave,drive,makeup;
    float y1,y2,y3,y4,hp;
};
static struct bass_voice bass_voices[BASS_VOICES];
static unsigned bass_active[BASS_VOICES],bass_active_count;

/* A one-pole leak's per-frame factor for a time constant in seconds. Block rate only: it calls exp. */
static float bass_leak(float seconds){return fm_expf(-1.0f/(seconds*BASS_RATE));}

static void bass_trigger(struct bass_voice *v,unsigned velocity){
    v->env_attack=1;v->accent_env=velocity>=100?1.0f:0.0f;
}

static void bass_block(uint32_t frames){
    static unsigned last_step,last_restart;
    static float elapsed;
    unsigned external=bass_clock_seen && plat_ms()-bass_last_clock<500;
    if(last_restart!=bass_restart){elapsed=0;last_restart=bass_restart;}
    if(external){if(last_step!=bass_clock_steps)elapsed=0;}
    else if(elapsed>=bass_period){elapsed-=bass_period;bass_clock_steps++;}
    last_step=bass_clock_steps;
    unsigned step=bass_clock_steps,used=0;
    unsigned slots[BASS_VOICES],pitches[BASS_VOICES],targets[BASS_VOICES],mono[BASS_VOICES];
    for(unsigned s=0;s<BASS_SLOTS && used<BASS_VOICES;s++){
        struct bass_lane *l=&bass_lane[s];unsigned n=l->count;if(!n)continue;
        if(l->patch.arp){
            unsigned age=step>=l->origin?step-l->origin:step;
            unsigned idx=age%n;
            if(l->patch.arp==2)idx=n-1-idx;
            if(l->patch.arp==3 && n>1){idx=age%(2*n-2);if(idx>=n)idx=2*n-2-idx;}
            unsigned p=0;
            for(;p<75;p++)if(l->owners[p] && idx--==0)break;
            if(p<75){slots[used]=s;pitches[used]=p;mono[used]=1;targets[used++]=elapsed<bass_period*.73f?l->velocity[p]:0;}
        }else{
            unsigned voices=l->patch.poly?4:1;
            for(unsigned j=0;j<n && j<voices && used<BASS_VOICES;j++){
                unsigned p=l->keys[n-1-j];slots[used]=s;pitches[used]=p;mono[used]=!l->patch.poly;targets[used++]=l->velocity[p];
            }
        }
    }
    elapsed+=frames;
    unsigned reserved=0,match[BASS_VOICES];
    for(unsigned i=0;i<used;i++){
        match[i]=BASS_VOICES;
        for(unsigned v=0;v<BASS_VOICES;v++)if(!(reserved&(1u<<v)) && bass_voices[v].slot==slots[i]+1 &&
            (mono[i]?bass_voices[v].mono:!bass_voices[v].mono && bass_voices[v].pitch==pitches[i])){
            match[i]=v;reserved|=1u<<v;break;
        }
    }
    float was[BASS_VOICES];
    for(unsigned v=0;v<BASS_VOICES;v++){was[v]=bass_voices[v].target;bass_voices[v].target=0;}
    for(unsigned i=0;i<used;i++){
        unsigned v=match[i],fresh=0;
        struct bass_lane *lane=&bass_lane[slots[i]];
        if(v==BASS_VOICES){
            for(unsigned k=0;k<BASS_VOICES;k++)if(!(reserved&(1u<<k)) &&
               (v==BASS_VOICES || bass_voices[k].level<bass_voices[v].level))v=k;
            reserved|=1u<<v;bass_voices[v]=(struct bass_voice){0};
            bass_voices[v].slot=slots[i]+1;bass_voices[v].mono=mono[i];fresh=1;
            bass_voices[v].mix_slot=slots[i]==BASS_TRACK_TWO_SLOT?1u:slots[i]+2u;
            bass_voices[v].pitch=pitches[i];bass_voices[v].pitch_now=(float)pitches[i];
        }
        struct bass_voice *voice=&bass_voices[v];
        struct bass_patch patch=lane->patch;
        unsigned velocity=targets[i];
        /* A new gate retriggers: a fresh voice, a gate that was off, or (Mono) a note-on with no key
         * held. Otherwise a Mono voice whose note changed slides there, with no new attack. */
        unsigned gate=velocity && (fresh || !was[v] || (voice->mono && voice->trigger!=lane->trigger));
        if(velocity){
            if(gate){voice->pitch_now=(float)pitches[i];bass_trigger(voice,velocity);}
            else voice->accent_env=velocity>=100?1.0f:0.0f;   /* a slide keeps the envelope; the accent follows the note */
            voice->pitch=pitches[i];voice->trigger=lane->trigger;
            voice->release=1.0f-bass_leak(velocity>=100?.050f:.008f);
        }
        voice->glide=(float)voice->pitch;
        voice->glide_coef=1.0f-bass_leak(.006f*fm_exp2f(5.0f*patch.slide/127.0f)); /* 6 .. 190 ms */
        voice->increment=cb_inc[0]/128.0f*fm_exp2f(voice->pitch_now/12.0f);
        /* The cutoff in quarter octaves above 20 Hz: 60 Hz .. 4 kHz on the knob, half key tracking from F2. */
        float cut=6.3f+24.3f*patch.cutoff/127.0f;
        voice->keytrack=((float)voice->pitch-12.0f)/6.0f;
        voice->cut=cut;
        voice->env_depth=17.0f*patch.envmod/127.0f;           /* up to 4.25 octaves */
        voice->accent_depth=12.0f*patch.accent/127.0f;        /* up to 3 octaves more */
        voice->env_decay=bass_leak(voice->accent_env>0?.200f:.200f*fm_exp2f(3.32f*patch.decay/127.0f)); /* .2 .. 2 s */
        float r=patch.resonance/127.0f;
        voice->res=.985f*r*(2.0f-r);                           /* more of the knob near the squeal */
        voice->wave=patch.wave/127.0f;
        voice->drive=1.0f+6.0f*patch.drive/127.0f;
        voice->makeup=1.0f/(1.0f+.45f*(voice->drive-1.0f));
        float accent=velocity>=100?1.0f+.85f*patch.accent/127.0f:1.0f;
        voice->target=velocity?.62f*accent:0;
    }
    bass_active_count=0;
    for(unsigned v=0;v<BASS_VOICES;v++)if(bass_voices[v].target || bass_voices[v].level>.0001f)
        bass_active[bass_active_count++]=v;
    else if(!(reserved&(1u<<v)))bass_voices[v].slot=0;
}

/* One-sample PolyBLEP: the step's residual, t the phase (0..1) and dt the increment. */
static inline float bass_blep(float t,float dt){
    if(t<dt){t/=dt;return t+t-t*t-1.0f;}
    if(t>1.0f-dt){t=(t-1.0f)/dt;return t*t+t+t+1.0f;}
    return 0;
}
/* A soft clip: tanh-like, 1 at |x| >= 3, no exp. */
static inline float bass_clip(float x){
    if(x>3.0f)return 1.0f;
    if(x<-3.0f)return -1.0f;
    float z=x*x;
    return x*(27.0f+z)/(27.0f+9.0f*z);
}

static float bass_sample(void){
    float sum=0;
    for(unsigned i=0;i<bass_active_count;i++){
        struct bass_voice *v=&bass_voices[bass_active[i]];
        v->level+=(v->target-v->level)*(v->target>v->level?.006f:v->release);
        /* Pitch: an RC glide in semitones, then the oscillator's increment. */
        float d=v->glide-v->pitch_now;
        if(d>.0005f || d<-.0005f){v->pitch_now+=d*v->glide_coef;v->increment=cb_inc[0]/128.0f*fm_exp2f(v->pitch_now/12.0f);}
        float dt=v->increment;
        v->phase+=dt;if(v->phase>=1.0f)v->phase-=1.0f;
        float ph=v->phase,x=2.0f*ph-1.0f-bass_blep(ph,dt);
        if(v->wave>0){
            float half=ph<.5f?ph+.5f:ph-.5f;
            float sq=(ph<.5f?1.0f:-1.0f)+bass_blep(ph,dt)-bass_blep(half,dt);
            x+=v->wave*(sq-x);
        }
        /* Envelopes: the filter's (3 ms attack, then the decay), and the accent capacitor. */
        if(v->env_attack){v->env+=(1.3f-v->env)*.0075f;if(v->env>=1.0f){v->env=1.0f;v->env_attack=0;}}
        else if(v->env>1e-5f)v->env*=v->env_decay;
        else v->env=0;                                    /* no denormals on a long hold */
        float a=v->env*v->accent_env;
        if(a>0 || v->accent_cap>1e-5f)v->accent_cap+=(a-v->accent_cap)*(a>v->accent_cap?.003f:.00018f); /* charge 8 ms, leak 125 ms */
        else v->accent_cap=0;
        /* The ladder: cutoff from the table, feedback highpassed at 150 Hz, soft-clipped input. */
        float idx=v->cut+v->keytrack+v->env*v->env_depth+v->accent_cap*v->accent_depth;
        if(idx<0)idx=0;
        if(idx>BASS_CUT_STEPS-1.001f)idx=BASS_CUT_STEPS-1.001f;
        int k=(int)idx;float f=idx-(float)k;
        float g=bass_cut_g[k]+f*(bass_cut_g[k+1]-bass_cut_g[k]);
        float fb=v->res*(bass_cut_k[k]+f*(bass_cut_k[k+1]-bass_cut_k[k]));
        v->hp+=.0211f*(v->y4-v->hp);
        float u=bass_clip(.7f*x-fb*(v->y4-v->hp));
        v->y1+=g*(u-v->y1);v->y2+=g*(v->y1-v->y2);v->y3+=g*(v->y2-v->y3);v->y4+=g*(v->y3-v->y4);
        float y=v->y4*(1.0f+.35f*fb);
        if(v->drive>1.0f)y=bass_clip(y*v->drive)*v->makeup*1.6f;
        sum+=.36f*v->level*mixer_gain[v->mix_slot]*y;
    }
    return sum;
}
