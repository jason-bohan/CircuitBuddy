/* SPDX-License-Identifier: MPL-2.0
 * Buddy Play's simulator controls on the native Rhythm sample tracks
 * (docs/BUDDY_PLAY.md, "Knobs on the FM-1"). Each held key owns one track, so
 * the FM-1 drives that track's own CCs (Circuit Rhythm Programmer's Reference
 * v5.2, Sampler Parts): Pitch 21, Distortion 25, LP Filter 27, Resonance 28,
 * Level 29, Pan 30, Reverb send 31, Delay send 32. Envelopes, the filter
 * envelope and the LFOs are short CC streams to the voice's track. Nothing here
 * touches the drum tracks or the Rhythm's global Grid FX.
 *
 * SELECT turns five pages; K1-K4 edit the page's four controls:
 *   1 Filter    Cutoff, Resonance, Filter Env., Bloom
 *   2 Envelope  Attack, Decay, Sustain, Release
 *   3 Effects   Reverb, Delay, Compressor, Output
 *   4 Bend      Pitch (+-2 st in semitone steps), Mod (tremolo)
 *   5 Pads      Chorus (voices spread left/right, on by default), Cassette (tape drive),
 *               Spinner (auto-pan), Freeze (held chord keeps sounding)
 */
enum { BPK_CUTOFF,BPK_RESO,BPK_FENV,BPK_BLOOM,BPK_ATTACK,BPK_DECAY,BPK_SUSTAIN,BPK_RELEASE,
       BPK_REVERB,BPK_DELAY,BPK_COMP,BPK_OUTPUT,BPK_PITCH,BPK_MOD,BPK_CHORUS,BPK_CASSETTE,
       BPK_SPINNER,BPK_FREEZE,BPK_PAIRS,BPK_VOICES,BPK_COUNT };
#define BP_PAGES 5
#define BPK_NONE 255
static const uint8_t bp_page_knobs[BP_PAGES][4]={
    {BPK_CUTOFF,BPK_RESO,BPK_FENV,BPK_BLOOM},{BPK_ATTACK,BPK_DECAY,BPK_SUSTAIN,BPK_RELEASE},
    {BPK_REVERB,BPK_DELAY,BPK_COMP,BPK_OUTPUT},{BPK_PITCH,BPK_MOD,BPK_PAIRS,BPK_VOICES},
    {BPK_CHORUS,BPK_CASSETTE,BPK_SPINNER,BPK_FREEZE}
};
static const char *const bp_knob_names[BPK_COUNT]={
    "Cutoff","Resonance","Filter Env","Bloom","Attack","Decay","Sustain","Release",
    "Reverb","Delay","Compressor","Output","Pitch","Mod","Chorus","Cassette","Spinner","Freeze","Stereo Pairs","Voices"
};
static const char *const bp_page_names[BP_PAGES]={"FILTER","ENVELOPE","EFFECTS","BEND","PADS"};
/* The simulator's defaults (web/buddy-play-voice.js defaultPatch), on 0-127, except
 * Chorus: the simulator plays Play's stereo renders, the Rhythm a mono take per track,
 * so voices start spread left/right (#637). */
#define BP_KNOB_DEFAULTS {127,0,0,0, 0,38,127,38, 0,0,0,100, 64,0, 127,0,0,0, 0,0}
static const uint8_t bp_defaults[BPK_COUNT]=BP_KNOB_DEFAULTS;
static uint8_t bp_knob[BPK_COUNT]=BP_KNOB_DEFAULTS;
#undef BP_KNOB_DEFAULTS
enum { BPV_AUTO, BPV_POLY, BPV_MONO };
static unsigned bp_voice_choice(void){
    return bp_knob[BPK_VOICES]==127 ? BPV_MONO : bp_knob[BPK_VOICES] ? BPV_POLY : BPV_AUTO;
}
/* Session-only table: 18 seven-bit continuous/pad controls; the final
 * byte holds Stereo Pairs and the three-state Voices choice.
 * No settings object or nonvolatile write is needed for in-session recall. */
enum { BP_SESSION_CORE_BYTES=16, BP_SESSION_BYTES=BP_SESSION_CORE_BYTES+1 };
_Static_assert(BPK_PAIRS*7==126 && BPK_VOICES==BPK_PAIRS+1 && BPK_COUNT==BPK_VOICES+1,
               "Update Buddy Play preset packing");
static uint8_t bp_session_knobs[BP_NAMES][BP_SESSION_BYTES] PLAT_SPARE;
static uint8_t *bp_preset_row(unsigned preset){
    return preset<BP_NAMES?bp_session_knobs[preset]:0;
}
static void bp_load_knobs(unsigned preset){
    const uint8_t *row=bp_preset_row(preset);
    if(!row || !(row[BP_SESSION_CORE_BYTES-1]&128u)){memcpy(bp_knob,bp_defaults,sizeof bp_knob);return;}
    for(unsigned i=0;i<BPK_PAIRS;i++){
        unsigned bit=i*7, byte=bit/8, shift=bit%8;
        unsigned v=row[byte]>>shift;
        if(shift>1)v|=(unsigned)row[byte+1]<<(8-shift);
        bp_knob[i]=(uint8_t)(v&127u);
    }
    unsigned mode=row[BP_SESSION_CORE_BYTES]&3u;
    bp_knob[BPK_PAIRS]=row[BP_SESSION_CORE_BYTES]&4u ? 127 : 0;
    bp_knob[BPK_VOICES]=mode==BPV_MONO?127:mode==BPV_POLY?63:0;
}
static void bp_session_init(void){
    memset(bp_session_knobs,0,sizeof bp_session_knobs);
    bp_load_knobs(BP_NAMES);
}
static int bp_remember_knobs(unsigned preset){
    uint8_t *row=bp_preset_row(preset);
    if(!row)return 0;
    memset(row,0,BP_SESSION_BYTES);
    for(unsigned i=0;i<BPK_PAIRS;i++){
        unsigned bit=i*7, byte=bit/8, shift=bit%8, v=bp_knob[i];
        row[byte]|=(uint8_t)(v<<shift);
        if(shift>1)row[byte+1]|=(uint8_t)(v>>(8-shift));
    }
    row[BP_SESSION_CORE_BYTES-1]|=128u;
    row[BP_SESSION_CORE_BYTES]=(uint8_t)(bp_voice_choice()|(bp_knob[BPK_PAIRS]?4u:0u));
    return 1;
}/* A wide preset's left/right pairs (buddy-play-direct.h bp_voices): those tracks sit hard
 * left and right. bp_spread: more than one voice plays, so Chorus spreads them. */
static uint8_t bp_wide_left,bp_wide_right,bp_spread;
/* Stereo Pairs off (the default): a wide preset keeps one voice per track, the chosen
 * tracks taking its left and right takes in turn, so the chord stays wide. */
static uint8_t bp_alt_left,bp_alt_right;
#define BP_PAD(k) ((k)>=BPK_CHORUS && (k)!=BPK_VOICES)
/* Sample Rec held on the Rhythm (08blunt.mod): knob 1 Pitch and knob 2 Mod slow (a two-
 * semitone bend, a 1.5 Hz tremolo), knobs 3 and 4 the same fast (an octave, 9 Hz); the last
 * one turned sets the range or speed, which the Bend page's Pitch and Mod then keep.
 * Knobs 5-8 are shoegaze moves made of the page's own controls (buddy-play-direct.h). */
static uint8_t bp_pitch_range=2;
static uint16_t bp_mod_ms=189;

/* One FM-1 envelope per selected track. gain is 0..4096. */
enum { BPV_IDLE,BPV_HELD,BPV_TAIL,BPV_RESTORE };
static struct { uint8_t phase; uint16_t gain,from; uint32_t at; } bp_env[8];
static const uint8_t bp_ccs[8]={21,25,27,28,29,30,31,32};
static uint8_t bp_cc_sent[8][8];       /* per track, per bp_ccs entry; 255 = resend */
static uint32_t bp_tick_ms;

static void bp_cc_resend(void){memset(bp_cc_sent,255,sizeof bp_cc_sent);}
static unsigned bp_ms_curve(unsigned v,unsigned lo,unsigned span){return lo+span*v*v/(127u*127u);}
/* A looped take starts mid-sustain, so it always fades in over at least 10 ms. */
static unsigned bp_loop_attack;
static unsigned bp_attack_ms(void){
    unsigned ms=bp_knob[BPK_ATTACK]?bp_ms_curve(bp_knob[BPK_ATTACK],2,1800):0;
    return bp_loop_attack && ms<10u?10u:ms;
}
static unsigned bp_decay_ms(void){return bp_ms_curve(bp_knob[BPK_DECAY],10,1400);}
static unsigned bp_release_ms(void){return bp_knob[BPK_RELEASE]?bp_ms_curve(bp_knob[BPK_RELEASE],10,1500):0;}
static unsigned bp_sustain(void){return bp_knob[BPK_SUSTAIN]*4096u/127u;}
/* A triangle LFO, 0..1024, with its period in ms and a phase in thousandths. */
static unsigned bp_tri(uint32_t now,unsigned period,unsigned phase){
    unsigned p=(now%period)*1000u/period+phase;
    if(p>=1000u)p-=1000u;
    return p<500?p*1024/500:(1000-p)*1024/500;
}

/* The amp envelope's gain now, and whether its tail has finished. */
static unsigned bp_env_gain(unsigned i,uint32_t now,int *done){
    unsigned t=now-bp_env[i].at,a=bp_attack_ms(),d=bp_decay_ms(),s=bp_sustain();
    *done=0;
    if(bp_env[i].phase==BPV_TAIL){
        unsigned r=bp_release_ms();
        if(t>=r){*done=1;return 0;}
        return bp_env[i].from*(r-t)/r;
    }
    if(bp_env[i].phase!=BPV_HELD)return bp_env[i].gain;
    if(t<a)return 4096u*t/a;
    t-=a;
    return t>=d?s:4096u-(4096u-s)*t/d;
}

/* The values this track should carry now. Static controls go to every
 * selected track; Level only to a track that is sounding or in its tail. */
static void bp_targets(unsigned i,unsigned voice,uint32_t now,uint8_t *v,unsigned *level){
    const uint8_t *k=bp_knob;
    int done;
    unsigned g=bp_env_gain(i,now,&done);
    if(k[BPK_MOD])g=g*(4096u-k[BPK_MOD]*bp_tri(now,bp_mod_ms,0)*2u/127u)/4096u;
    unsigned out=k[BPK_OUTPUT]+k[BPK_OUTPUT]*k[BPK_COMP]*2u/(5u*127u);
    if(out>127)out=127;
    *level=out*g/4096u;
    /* Filter Env. opens the filter at the attack and closes to Cutoff over the decay. */
    unsigned cut=k[BPK_CUTOFF];
    cut+=(127u-cut)*k[BPK_BLOOM]/254u;
    if(k[BPK_FENV] && bp_env[i].phase==BPV_HELD){
        unsigned t=now-bp_env[i].at,span=bp_attack_ms()+bp_decay_ms();
        if(t<span)cut+=(127u-cut)*k[BPK_FENV]*(span-t)/(127u*span);
    }
    unsigned drive=(k[BPK_CASSETTE]?64u:0u)+k[BPK_COMP]/4u+k[BPK_BLOOM]/8u;
    int pan=64;
    if(bp_wide_left&(1u<<i))pan=0;
    else if(bp_wide_right&(1u<<i))pan=127;
    else{
        if(bp_alt_left&(1u<<i))pan=24;
        else if(bp_alt_right&(1u<<i))pan=104;
        else if(k[BPK_CHORUS] && bp_spread)pan+=voice&1?40:-40;
        if(k[BPK_SPINNER])pan+=((int)bp_tri(now,1429,(voice*250)%1000)-512)*48/512;
    }
    v[0]=(uint8_t)(64+((int)k[BPK_PITCH]-64)*(int)bp_pitch_range/63);
    v[1]=(uint8_t)(drive>127?127:drive);
    v[2]=(uint8_t)(cut>127?127:cut);
    v[3]=k[BPK_RESO];
    v[5]=(uint8_t)(pan<0?0:pan>127?127:pan);
    v[6]=k[BPK_REVERB];
    v[7]=k[BPK_DELAY];
}

/* A key-up starts the tail; the note-off goes when the tail ends. */
static void bp_env_start(unsigned i,uint32_t now){bp_env[i].phase=BPV_HELD;bp_env[i].at=now;bp_env[i].gain=0;}
static int bp_env_tail(unsigned i,uint32_t now){
    int done;
    if(!bp_release_ms())return 0;
    bp_env[i].from=(uint16_t)bp_env_gain(i,now,&done);
    bp_env[i].phase=BPV_TAIL;bp_env[i].at=now;
    return 1;
}
static uint8_t bp_focus=BPK_CUTOFF;   /* the control last turned: the screen names it */
static int bp_adjust_knob(unsigned preset,unsigned k,int delta){
    if(preset>=BP_NAMES || k>=BPK_COUNT || !delta)return 0;
    unsigned old=bp_knob[k];
    bp_focus=(uint8_t)k;
    if(k==BPK_VOICES){
        int mode=(int)bp_voice_choice()+(delta>0?1:-1);
        bp_knob[k]=(uint8_t)(mode>=BPV_MONO?127:mode==BPV_POLY?63:0);
    }else if(BP_PAD(k))bp_knob[k]=delta>0?127:0;
    else{int v=(int)bp_knob[k]+delta;bp_knob[k]=(uint8_t)(v<0?0:v>127?127:v);}
    if(bp_knob[k]==old)return 0;
    return bp_remember_knobs(preset);
}
