/* SPDX-License-Identifier: MPL-2.0 */
#include "cb-protocol.h"
#include "mixer-levels.h"
#include "output-meter.h"
#include "fastmath.h"
#include "shapes.h"
#define CB_FRAMES 32768u
static int16_t cb_samples[2][CB_FRAMES] PLAT_POOL;
static volatile unsigned cb_bank, cb_preview_frames, cb_preview_rate, cb_preview_event;
static volatile unsigned cb_count, cb_rate, cb_record;
#define cb_scan (track_wts_patch[wts_focus].scan)
#define cb_tone (track_wts_patch[wts_focus].tone)
#define cb_chorus (track_wts_patch[wts_focus].chorus)
enum { CB_VOICE_SYNTH, CB_VOICE_SLICE, CB_VOICE_WHOLE, CB_VOICE_BROWSER, CB_VOICE_EDITOR, CB_VOICE_BASS, CB_VOICE_CHORD, CB_VOICE_ORGAN, CB_VOICE_FM, CB_VOICE_HOSTED };
static volatile unsigned cb_sample_mode;
static volatile unsigned cb_held, cb_velocity[27], cb_octave = 2, cb_take_play;
/* The Rhythm's monophonic melody lane can keep sounding under another page. */
static volatile uint8_t cb_seq_velocity[75], cb_slot_voices[75];
static uint8_t wts_live[7][75]; /* Direct or arpeggiated keyboard, independent of sequencer note-offs. */
#include "track-audio.h"
#include "wts-tape-drag.h"
static volatile unsigned cb_take_pitch=60,cb_resample_keys;
static void cb_trigger_take(unsigned pitch){cb_take_pitch=pitch;cb_take_play=1;}
#define CB_MARK_MAX 16383u
static volatile unsigned cb_trim_in,cb_trim_out=CB_MARK_MAX,cb_loop_in,cb_loop_out=CB_MARK_MAX;
static volatile unsigned cb_editor_loop,cb_editor_frames,cb_editor_rate,cb_editor_cursor=CB_MARK_MAX;
static float cb_inc[75];
#include "bass.h"
#include "chord.h"
#include "fm.h"
#include "organ-host.h"
#include "fm1-kit.h"
#include "wts-unison.h"
#include "voice-budget.h"
static float cb_delay[512] PLAT_SPARE;
static unsigned cb_delay_i;

static float cb_delayed(float frames) {
    float pos = (float)(cb_delay_i + 512u) - frames;
    unsigned at = (unsigned)pos;
    float f = pos - (float)at;
    return cb_delay[at & 511u] * (1-f) + cb_delay[(at+1u) & 511u] * f;
}
void app_render(int32_t *lr, uint32_t n, uint32_t master_q12) {
    mixer_begin_block();
    static unsigned held, dmode, record_div;
    static float phase[75], level[75], position, boundary, stride, lfo, filtered, smooth_scan;
    static unsigned player, preview_event;
    static const int16_t *source;
    const unsigned keys = cb_held, mode = cb_sample_mode, fresh = keys & ~held;
    if (mode != dmode) player = 0;
    if (preview_event != cb_preview_event) {
        preview_event=cb_preview_event;
        player=mode==CB_VOICE_BROWSER && cb_preview_frames;
        if(player){
            source=cb_samples[1-cb_bank];position=0;boundary=(float)cb_preview_frames;
            stride=(float)cb_preview_rate/44100.0f;
        }
    }
    if(cb_resample_keys && fresh && !cb_record && cb_take_count){
        unsigned key=0;while(!(fresh&(1u<<key)))++key;
        cb_trigger_take(29+cb_octave*12+key);
    }else if ((!cb_resample_keys || cb_record) && (mode==CB_VOICE_WHOLE || mode==CB_VOICE_SLICE) && fresh && cb_count) {
        unsigned key=0;
        while (!(fresh & (1u<<key))) ++key;
        unsigned slice=key%16;
        position = mode==1 ? (float)(cb_count*slice/16u) : 0;
        boundary = mode==1 ? (float)(cb_count*(slice+1)/16u) : (float)cb_count;
        stride = (float)cb_rate/44100.0f * (mode==2 ? fm_exp2f(((float)key-7)/12.0f) : 1.0f);
        player=1; source=cb_samples[cb_bank];
    }
    if(cb_take_play){cb_take_play=0;track_trigger(track_focus,cb_take_pitch,127);}
    /* This monitor uses the inactive sample bank. The UI publishes its length only
       after the last verified chunk, and clears it before any other transfer. */
    static float edit_pos;
    static unsigned last_key=32,last_in,last_out;
    unsigned edit_frames=mode==CB_VOICE_EDITOR?cb_editor_frames:0,edit_key=0;
    unsigned edit_start=edit_frames*cb_trim_in/CB_MARK_MAX;
    unsigned low=edit_frames*(cb_editor_loop?cb_loop_in:cb_trim_in)/CB_MARK_MAX;
    unsigned high=(edit_frames*(cb_editor_loop?cb_loop_out:cb_trim_out)+CB_MARK_MAX-1)/CB_MARK_MAX;
    unsigned play_edit=keys && edit_frames && high>low && high<=edit_frames;
    float edit_rate=0,edit_gain=0;
    if(play_edit){
        while(!(keys&(1u<<edit_key)))++edit_key;
        if(last_key!=edit_key || (!cb_editor_loop && (last_in!=low || last_out!=high)))edit_pos=edit_start;
        if(edit_pos<edit_start || edit_pos>=high ||
           (cb_editor_loop && last_key==edit_key && low!=last_in && edit_pos<low))edit_pos=low;
        edit_rate=cb_editor_rate/44100.0f*fm_exp2f(((int)edit_key+(int)cb_octave*12-31)/12.0f);
        edit_gain=0.65f*(cb_velocity[edit_key]?cb_velocity[edit_key]:96)/(127.0f*32768.0f);
    }
    last_key=play_edit?edit_key:32;last_in=low;last_out=high;
    held=keys; dmode=mode;
    const float tone_coef=1.0f-fm_exp2f(-6.2831853f*(3000.0f+9000.0f*track_wts_patch[0].tone/127.0f)/30568.0f);
    uint8_t active[75];float target[75];unsigned voices=0;
    for(unsigned pitch=0;pitch<75;pitch++){
        unsigned local=pitch-cb_octave*12;
        unsigned velocity=wts_live[0][pitch]?wts_live[0][pitch]:cb_seq_velocity[pitch];
        if(cb_resample_keys && cb_record && !cb_count && local<27 && (keys&(1u<<local)))velocity=cb_velocity[local];
        if(!velocity && level[pitch]<.0001f)continue;
        active[voices]=pitch;target[voices++]=velocity/127.0f;
    }
    bass_block(n);
    chord_block(n);organ_block(n);fm_block(n);kit_block(n);
    const uint32_t unison=wu_control;
    const unsigned unison_mix=(unison&WU_ENABLED)?unison&127u:0u;
    const float trim_target=(unison&WU_ENABLED)?((unison>>20)&127u)/127.f:1.f;
    const float cents=((unison>>15)&31u)/1200.f;
    const float up=fm_exp2f(cents),down=fm_exp2f(-cents);
    const float mix_target=unison_mix/127.f, width_target=((unison>>7)&127u)/127.f;
    const unsigned unison_limit=vb_block(voices);
    wu_block(active,voices,phase,unison_mix,unison_limit);
    vb_cost_now+=wu_count*VB_UNISON_PAIR;
    wts_block();        /* after the budget, so a WTS voice stolen as it starts costs nothing */
    float wu_peak=0.f;
    const unsigned drag_lane=wts_drag_lane;   /* Tape Drag pins one lane per press */
    for (uint32_t i=0;i<n;i++) {
        float mono=bass_sample()+chord_sample()+fm_sample()+track_sample(),extra_l=0,extra_r=0;
        organ_mix(&extra_l,&extra_r);
        const float drag=wts_drag_step(),drag0=drag_lane?1.f:drag;  /* Tape Drag, wts-tape-drag.h */
        wts_sample(cb_inc,drag_lane,drag,&extra_l,&extra_r);
        smooth_scan += ((float)track_wts_patch[0].scan-smooth_scan)*0.004f;
        float table=smooth_scan*(7.0f/127.0f);
        float wts_side=0.f;
        if(wu_trim!=trim_target){
            wu_trim+=(trim_target-wu_trim)*.003f;
            if(fm_fabsf(wu_trim-trim_target)<.00001f)wu_trim=trim_target;
        }
        if(wu_count || wu_mix!=mix_target){
            wu_mix+=(mix_target-wu_mix)*.003f;
            wu_width+=(width_target-wu_width)*.003f;
            if(fm_fabsf(wu_mix-mix_target)<.00001f)wu_mix=mix_target;
            if(fm_fabsf(wu_width-width_target)<.00001f)wu_width=width_target;
        }
        for (unsigned voice=0;voice<voices;voice++) {
            unsigned k=active[voice],pitch=k;
            const float inc=cb_inc[pitch]*drag0;
            float goal=target[voice];
            level[k]+=(goal-level[k])*(goal ? .004f : .0015f);
            float ph=phase[k];
            const unsigned hit_scan=wts_hit_scan[0][k];
            const float dry=wts_wave(ph,table,hit_scan)*level[k]*(.14f/128.0f)*mixer_gain[1]*wu_trim;
            unsigned index=wu_count?wu_map[k]:0;
            if(index && wu_mix>0.f){
                struct wu_voice *v=&wu_voices[index-1];
                const float wet_l=wts_wave(v->left,table,hit_scan)*level[k]*(.14f/128.0f)*mixer_gain[1]*wu_trim;
                const float wet_r=wts_wave(v->right,table,hit_scan)*level[k]*(.14f/128.0f)*mixer_gain[1]*wu_trim;
                mono+=dry+((wet_l+wet_r)*.5f-dry)*wu_mix;
                wts_side+=(wet_l-wet_r)*.5f*wu_mix*wu_width;
                v->left=wu_phase(v->left, inc*down);
                v->right=wu_phase(v->right,inc*up);
            }else mono+=dry;
            ph+=inc; phase[k]=ph>=128.0f ? ph-128.0f : ph;
        }
        if (player && position<boundary) {
            unsigned at=(unsigned)position, next=at+1u<(unsigned)boundary ? at+1u : at;
            mono+=(source[at]+(position-at)*(source[next]-source[at]))/32768.0f*.65f;
            position+=stride;
        } else player=0;
        if (cb_record && (++record_div & 1u)==0) {
            unsigned at=cb_take_count;
            if (at<track_clips[track_focus].reserved*TRACK_BLOCK) {
                float mix=mono+(extra_l+extra_r)*.5f;
                float s=mix>1?1:mix< -1?-1:mix;
                *track_at(track_focus,at)=(int16_t)(s*32767); cb_take_count=at+1;
            }
            if (cb_take_count==track_clips[track_focus].reserved*TRACK_BLOCK) cb_record=0;
        }
        static const float rates[4]={.513f,.513f,.863f,9.75f};
        lfo+=rates[track_wts_patch[0].chorus]/44100.0f; if(lfo>=1)lfo-=1;
        float sweep=(4.0f*fm_fabsf(lfo-.5f)-1.0f)*(track_wts_patch[0].chorus==3?8.82f:81.36f);
        filtered+=(mono-filtered)*tone_coef; cb_delay[cb_delay_i]=filtered;
        float left=mono,right=mono;
        if(track_wts_patch[0].chorus){left=.76f*mono+.44f*cb_delayed(154.57f+sweep);right=.76f*mono+.44f*cb_delayed(154.57f-sweep);}
        cb_delay_i=(cb_delay_i+1u)&511u;
        if(wts_side!=0.f){
            const float peak=fm_fabsf(wts_side);
            if(peak>wu_peak)wu_peak=peak;
            const float side=wts_side*(track_wts_patch[0].chorus?.76f:1.f);
            left+=side;right-=side;
        }
        left+=extra_l;right+=extra_r;
        {float ks=kit_block_buf[i]*(1.0f/32768.0f);left+=ks;right+=ks;}
        if(play_edit){
            const int16_t *pcm=cb_samples[1-cb_bank];
            unsigned at=(unsigned)edit_pos,next=at+1<high?at+1:low;
            float value=pcm[at]+(edit_pos-at)*(pcm[next]-pcm[at]);
            // Ease into the first loop sample over at most one millisecond.
            unsigned blend=cb_editor_rate/1000,quarter=(high-low)/4;
            if(blend>quarter)blend=quarter;
            float left_to_wrap=high-edit_pos;
            if(blend && left_to_wrap<blend)value=pcm[low]+(value-pcm[low])*(left_to_wrap/blend);
            float sample=value*edit_gain;
            left+=sample;right+=sample;
            edit_pos+=edit_rate;
            if(edit_pos>=high){float extra=edit_pos-high;edit_pos=low+(extra<high-low?extra:0);}
        }
        float gain=mixer_return_gain*master_q12*(8200000.0f/4096.0f);
        lr[2*i]=(int32_t)(mixer_soft_clip(left*mixer_boost_gain)*gain);
        lr[2*i+1]=(int32_t)(mixer_soft_clip(right*mixer_boost_gain)*gain);
    }
    const float wu_level=wu_peak*2000.f;
    wu_meter=wu_level>127.f?127u:(unsigned)wu_level;
    meter_capture(lr,n);
    cb_editor_cursor=play_edit?(unsigned)edit_pos*CB_MARK_MAX/edit_frames:CB_MARK_MAX;
}
