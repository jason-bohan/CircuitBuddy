/* SPDX-License-Identifier: MPL-2.0 */
#include "audio.h"
#include "dock-diagnostics.h"
/* Observe all application-side USB submissions, excluding the audio ISR. */
#define plat_midi_send(pkt,to) dock_diag_send((pkt),(to))
#include "cb-wire.h"
/* tools/build_fm1.py applies platform/patches, without which the FM-1 cannot reach the Rhythm through a hub. */
#if !defined(PLAT_HOST) && !defined(FELUCCA_USB_HOST_STATUS_RETRY)
#error "Build the FM-1 firmware with: python tools/build_fm1.py firmware"
#endif
#include "panel-leds.h"
enum cb_page { CB_SYNTH, CB_FX, CB_PACKS, CB_FILES, CB_WAVE, CB_SLICE, CB_RESAMPLE, CB_OVERVIEW, CB_DRUM, CB_ENGINES, CB_ROLL, CB_KIT, CB_SLOT, CB_BASS, CB_CHORD, CB_FM, CB_ORGAN=16, CB_FORMANT, CB_BUDDY_PLAY };
enum { CB_PACK_LIST, CB_FILE_LIST, CB_LOAD, CB_PREVIEW, CB_SELECT_REGION, CB_COPY_REGION, CB_EDITOR_AUDIO };
static enum cb_page cb_page;
enum { CB_NAME_WINDOW=16, CB_DIRECTORY_MAX=128 };
static unsigned cb_list_base,cb_list_total,cb_bridge_pages;
static uint8_t cb_ids[CB_NAME_WINDOW], cb_peaks[200], cb_pack, cb_slot;
/* Names stay in ordinary RAM: the build keeps 8 KB of the pool free. */
static char cb_names[CB_NAME_WINDOW][96], cb_title[96], cb_message[80];
static unsigned cb_rows, cb_sel, cb_loading, cb_token, cb_seq, cb_dirty, cb_choice;
static unsigned cb_focus_reports,cb_sent_local_focus=2;
static unsigned cb_received, cb_expected, cb_pending_rate, cb_got_peaks, cb_timeout;
static unsigned cb_scan_dirty,cb_region_in,cb_region_out=127,cb_region_browser;
static char cb_kit_names[8][49],cb_kit_project[33];
static uint8_t cb_kit_peaks[8][32];
static unsigned cb_kit_generation,cb_kit_peak_cap,cb_kit_answered,cb_kit_has_peaks,cb_kit_next;
static uint32_t cb_kit_request_at;
static uint8_t cb_kit_positions[8]={20,21,22,23,28,29,30,31},cb_layout_edit,cb_layout_shape;
static uint8_t cb_kit_hit,cb_kit_held,cb_kit_dirty,cb_kit_flags,cb_direct_kit;
static unsigned cb_kind, cb_file_index, cb_pack_index, cb_have_files;
static uint8_t cb_pending_peaks[200],cb_take_peaks[200];
static unsigned cb_take_peaks_revision;
static char cb_loaded_title[96];
static unsigned cb_bridge_v,cb_knob_page;
static unsigned cb_zoom_cap,cb_view_lo,cb_view_hi=CB_MARK_MAX;
static unsigned cb_view_revision,cb_drum_revision,cb_zoom_exact,cb_zoom_due,cb_zoom_attempts;
static uint8_t cb_zoom_peaks[200];
#define cb_revision (track_clips[track_focus].revision)
static char cb_save_status[80];
static char cb_drum_title[96];
static uint8_t cb_drum_peaks[200],cb_drum_track,cb_drum_slot,cb_start,cb_length;
/* The drum page's dock peaks: 0 read now, 1 cached and being checked, 2 cached and unchecked. */
static uint8_t cb_drum_cached;
static uint8_t cb_direct_view;   /* the drum page: 0 bridge, 1 read over the direct link, 2 that read is no longer valid */
static unsigned cb_editor_cap,cb_dest_mode,cb_destination;
static char cb_crop_status[48];
static unsigned cb_editor_redraw;
static unsigned cb_engine_pick,cb_engine,cb_slot_number,cb_slot_kind;
static unsigned cb_project_id=~0u;
static void cb_song_context_changed(void);
static void song_grid_receive(unsigned key,unsigned value);
static int cb_song_owns_input(void);
static void sb_context_changed(void);
static int sb_input(uint32_t buttons,uint32_t push,int sel,int k1,int k2);
/* 0 closed, 1 unavailable, 2–7 assigned WTS, 8 shared, 9 kit audition. */
enum { CB_KIT_FX = 9 };
static unsigned cb_track_fx;
static uint32_t cb_kit_fx_at;
static uint8_t cb_kit_fx_velocity,cb_kit_fx_drive,cb_kit_fx_cutoff=127,cb_kit_fx_highpass,cb_kit_fx_trim=127;
static uint8_t cb_kit_fx_edit[4]={0,0,127,127},cb_kit_fx_touched,cb_kit_fx_missing;

static void cb_kit_fx_hit(unsigned velocity,unsigned drive,unsigned highpass,unsigned lowpass,unsigned trim){
    cb_kit_fx_at=plat_ms();cb_kit_fx_velocity=velocity;
    cb_kit_fx_drive=drive;cb_kit_fx_highpass=highpass;cb_kit_fx_cutoff=lowpass;cb_kit_fx_trim=trim;
    cb_kit_fx_missing=0;cb_dirty=1;
}
static void cb_kit_fx_reset(void){
    cb_kit_fx_velocity=cb_kit_fx_touched=cb_kit_fx_missing=0;
    cb_kit_fx_drive=cb_kit_fx_highpass=cb_kit_fx_edit[0]=cb_kit_fx_edit[1]=0;
    cb_kit_fx_cutoff=cb_kit_fx_edit[2]=cb_kit_fx_trim=cb_kit_fx_edit[3]=127;
}
static unsigned cb_replacing,cb_kit_pack;
static void cb_enter(enum cb_page page);
static void hp_buddy_leave(void);  /* hub-parts.h: finish Buddy REC before leaving its page */
static unsigned panel_fine,panel_last_marker,panel_preview_since;
static char panel_pack_name[96];
static uint8_t panel_preview_peaks[200];
static void panel_preview_wave(unsigned frames);
static void panel_remember_sample(unsigned ms);
/* Bridge band, SysEx 108 (docs/SECTION_CUE_DISPLAY.md): kind 0 a pending cue, kept until
   replaced or cleared; 1 what the cue did, for 1.5 s; 2 a kit Start/cutoff readout on the Kit page. */
static char cb_band[64],cb_readout[40];
static uint32_t cb_band_until,cb_readout_until;
static unsigned cb_band_rev,cb_readout_rev,cb_readout_param,cb_readout_value,panel_paints,panel_key_paints;

static int cb_bound(int value,int maximum){return value<0?0:value>maximum?maximum:value;}
static unsigned cb_zoomed(void){return cb_view_lo!=0 || cb_view_hi!=CB_MARK_MAX;}
static const uint8_t *cb_plot_peaks(void){return cb_zoomed()?cb_zoom_peaks:cb_drum_peaks;}
/* While the original-file peaks are in flight, bin only the visible audition PCM. */
static void cb_zoom_update(void){
    unsigned lo=0,hi=CB_MARK_MAX,width=cb_trim_out-cb_trim_in;
    if(cb_page==CB_DRUM && cb_editor_cap && cb_editor_frames && width && width*100<CB_MARK_MAX*15){
        lo=cb_bound((int)cb_trim_in-(int)(width/2),CB_MARK_MAX);
        hi=cb_bound(cb_trim_out+width/2,CB_MARK_MAX);
    }
    static unsigned revision;
    unsigned now=plat_ms();
    if(lo!=cb_view_lo || hi!=cb_view_hi || revision!=cb_drum_revision){
        revision=cb_drum_revision;cb_view_lo=lo;cb_view_hi=hi;cb_view_revision++;
        cb_zoom_exact=0;cb_zoom_attempts=0;cb_zoom_due=now+60;
        if(cb_zoomed()){
            unsigned first=cb_editor_frames*lo/CB_MARK_MAX;
            unsigned end=(cb_editor_frames*hi+CB_MARK_MAX-1)/CB_MARK_MAX;
            unsigned length=end-first,cols=length<100?length:100;
            for(unsigned x=0;x<100;x++){
                unsigned col=x*cols/100,from=first+col*length/cols,to=first+(col+1)*length/cols;
                int low=32767,high=-32768;
                for(unsigned i=from;i<to;i++){
                    int s=cb_samples[1-cb_bank][i];
                    if(s<low)low=s;
                    if(s>high)high=s;
                }
                cb_zoom_peaks[2*x]=((low+32768)*127+32767)/65535;
                cb_zoom_peaks[2*x+1]=((high+32768)*127+32767)/65535;
            }
        }
    }
    if(cb_zoomed() && cb_zoom_cap && !cb_zoom_exact && cb_zoom_attempts<3 && (int32_t)(now-cb_zoom_due)>=0){
        uint8_t req[]={240,125,67,66,90,cb_token&127,cb_token>>7,cb_kit_pack,cb_drum_slot,
                       lo&127,lo>>7,hi&127,hi>>7,247};
        if(plat_sysex_send(req,sizeof req)>=0)cb_zoom_attempts++;
        cb_zoom_due=now+750;
    }
}
/* Circuit Rhythm Start sends a coarse position on CC 22 and fine data on CC 86. */
/* The keyboard octave, for the bridge: the Rhythm's synth-slot keyboard plays the two octaves
   below the FM-1's keys (docs/SYNTH_PADS.md). SysEx 88, FM-1 -> bridge. */
static void cb_report_octave(void){uint8_t m[]={240,125,67,66,88,(uint8_t)cb_octave,247};plat_sysex_send(m,sizeof m);}
static unsigned cb_split_keyboard;
static void cb_keyboard_octave(int requested){
    /* A full lower manual needs 24 pitches below the FM-1. The synth table starts at 29. */
    cb_octave=cb_split_keyboard && requested<2?2:cb_bound(requested,4);
    cb_report_octave();
}
static void cb_report_scan(void){
    plat_midi_send(0x0bu | (0xb0u<<8) | (22u<<16) | ((uint32_t)cb_scan<<24), TO_USB);
}
static void cb_set_scan(int requested){
    unsigned value=cb_bound(requested,127);
    if(value==cb_scan)return;
    cb_scan=value;
    cb_scan_dirty=1;
    cb_report_scan();
}
static void cb_copy(char *dst,unsigned cap,const uint8_t *src,unsigned len){
    unsigned i; for(i=0;i<len && i+1<cap && src[i];i++) dst[i]=src[i]>=32 && src[i]<=126?(char)src[i]:'?';
    dst[i]=0;
}
static void cb_say(const char *s){cb_copy(cb_message,sizeof cb_message,(const uint8_t*)s,sizeof cb_message-1);cb_dirty=1;}
static void cb_number(unsigned v,char *buf){
    char digits[12];unsigned n=0;
    do{digits[n++]=(char)('0'+v%10);v/=10;}while(v);
    while(n)*buf++=digits[--n];*buf=0;
}
static void cb_stop_preview(void){cb_preview_frames=0;cb_preview_event++;}
static void cb_finish_capture(void){
    cb_record=0;
    if(!track_capture)return;
    track_capture=0;
    track_shrink(track_focus,(cb_take_count+TRACK_BLOCK-1)/TRACK_BLOCK);
    if(track_focus==TRACK_LOCAL)return;
    unsigned n=cb_take_count,r=cb_revision;
    uint8_t m[]={240,125,67,66,75,track_focus+2,r&127,r>>7,n&127,(n>>7)&127,n>>14,247};
    plat_sysex_send(m,sizeof m);
}
static void cb_select_take(unsigned slot){
    if(track_focus!=slot){cb_finish_capture();track_focus=slot;cb_take_play=0;cb_save_status[0]=0;}
}
static int lib_fetch(unsigned kind);
static void cb_fetch(unsigned kind,unsigned continuing){
    if(cb_page==CB_BUDDY_PLAY)hp_buddy_leave();
    cb_finish_capture();cb_editor_frames=0;
    cb_kind=kind;cb_token=cb_token%16383u+1;cb_seq=0;cb_loading=1;cb_received=0;cb_expected=0;cb_got_peaks=0;
    cb_stop_preview();cb_resample_keys=0;cb_sample_mode=CB_VOICE_BROWSER;cb_record=0;cb_take_play=0;
    if(kind<2){
        cb_sel=kind==CB_PACK_LIST?cb_pack_index:cb_file_index;
        cb_list_base=(cb_sel/CB_NAME_WINDOW)*CB_NAME_WINDOW;
        cb_rows=cb_have_files=0;cb_list_total=CB_DIRECTORY_MAX+1;
    }
    cb_page=kind==CB_PACK_LIST?CB_PACKS:CB_FILES;
    uint8_t q[]={0xf0,0x7d,0x43,0x42,16,cb_token&127,cb_token>>7,kind,cb_pack,cb_slot,1,cb_region_in,cb_region_out,0xf7};
    if(kind==CB_EDITOR_AUDIO){
        cb_page=CB_DRUM;cb_sample_mode=CB_VOICE_EDITOR;q[8]=cb_kit_pack;q[9]=cb_drum_slot;
    }
    unsigned size=kind==CB_COPY_REGION?sizeof q:cb_bridge_v?12:11;
    if(kind<2 && cb_bridge_pages){q[10]=continuing?2:1;q[11]=cb_list_base/CB_NAME_WINDOW;size=13;}
    q[size-1]=0xf7;
    cb_say(kind==CB_PREVIEW?"Fetching preview...":kind==CB_LOAD?"Loading sample...":"Reading Rhythm...");
    cb_timeout=plat_ms();
    if(lib_fetch(kind))return;   /* hub-library.h: on the hub the FM-1 reads the Rhythm's card itself */
    if(plat_sysex_send(q,size)<0){cb_loading=0;cb_say("Open laptop bridge");}
}
static void cb_request(unsigned kind){cb_fetch(kind,0);}
/* The bridge pulls immutable chunks of the last stopped take, independently of library browsing. */
static void cb_offer_take(void){
    unsigned count=cb_take_count;
    if(cb_record||!count)return;
    uint8_t q[]={0xf0,125,67,66,48,cb_revision&127,cb_revision>>7,count&127,(count>>7)&127,count>>14,cb_pack,0xf7};
    plat_sysex_send(q,sizeof q);
    cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t*)"Name take on bridge",19);cb_dirty=1;
}
static void cb_read_take(const uint8_t *p,unsigned slot,unsigned tagged){
    unsigned offset=(p[6]+128u*p[7])*160;
    struct track_clip *c=&track_clips[slot];
    if((cb_record && track_focus==slot)||c->revision!=p[4]+128u*p[5]||offset>=c->frames)return;
    uint8_t out[491]={0xf0,125,67,66,50,p[4],p[5],p[6],p[7]};
    unsigned used=9;if(tagged){out[4]=77;out[used++]=slot+2;}
    for(unsigned i=offset;i<c->frames && i<offset+160;i++){
        uint16_t s=*track_at(slot,i);out[used++]=s&127;out[used++]=(s>>7)&127;out[used++]=s>>14;
    }
    out[used++]=247;plat_sysex_send(out,used);
}
struct roll_segment{uint8_t pitch,start,length,attack;};
static struct roll_segment cb_segments[144],cb_segments_pending[144];
static unsigned cb_segment_count,cb_poly_ready,cb_pending_count,cb_chunk,cb_serial;
static unsigned cb_roll_labels,cb_roll_dirty,cb_phone_notes_dirty;
static unsigned cb_detail_pitch,cb_detail_step=127,cb_detail_gate,cb_detail_scan,cb_detail_vel=96,cb_roll_zoom;
/* The roll's note was chosen on the FM-1 (SELECT, K1 left/right, K2 up/down), not held on the Rhythm:
 * K1 and K2 keep moving. A held note (the bridge's SysEx 64 or the hub's held pad) makes them Gate and Velocity. */
static uint8_t cb_roll_nav, cb_nav_step=127, cb_nav_pitch;
static uint8_t wts_next_pitch[7],wts_next_scan[7];
static uint8_t cb_rack[24];
static unsigned cb_rack_revision;
static uint8_t cb_rack_bridge; /* source authority, not the display revision */
static void hub_mixer_forget(void);
static struct { uint8_t kind, state, reported; } cb_record_tracks[6];
static uint32_t cb_record_usb;
static unsigned cb_live_state;

static void cb_record_track_kind(unsigned slot,unsigned kind){
    if(cb_record_tracks[slot-2].kind==kind)return;
    cb_record_tracks[slot-2].kind=kind;
    cb_record_tracks[slot-2].state=cb_record_tracks[slot-2].reported=0;
    if(cb_slot_number==slot)cb_live_state=0;
}
static void cb_clear_record_tracks(void){
    memset(cb_record_tracks,0,sizeof cb_record_tracks);
    cb_live_state=0;cb_kit_flags&=~11u;
}
#include "track-two-bass.h"
static void cb_record_check_usb(void){
    uint32_t session=plat_usb_session();
    if(session!=cb_record_usb){
        sb_context_changed();cb_song_context_changed();
        if(cb_rack_bridge)hub_mixer_forget();
        cb_clear_record_tracks();
        cb_record_usb=session;
    }
}
#include "mixer-state.h"
static void cb_live_roll(const uint8_t *p,unsigned n);
static int cb_track_two_bass_panel(void);
static void cb_arp_remote(unsigned wire_slot,unsigned kind);
static void cb_arp_restore(unsigned wire_slot,unsigned kind,unsigned mode);
static unsigned cb_arp_is_open(void);
static unsigned vz_is_open(void);
static unsigned cb_arp_led(void);
static int cb_arp_input(unsigned push,int select);
/* 111 picker pilot (separate from legacy rack assignment 66):
 * 5 open, 6 intent, 7 result. All carry slot 1, kind 4, a nonzero
 * four-byte 7-bit token; intent/result add 0 WTS, 1 Bass (result: 2 unknown).
 * The bridge allocates a fresh token per opening and owns the actual switch.
 * This UI never arms an engine or reports success without native agreement. */
enum { T2_PICK_CLOSED, T2_PICK_READY, T2_PICK_WAIT, T2_PICK_UNKNOWN };
static uint8_t t2_pick_phase,t2_pick_choice,t2_pick_token[4];
static uint32_t t2_pick_session,t2_pick_at;
static int t2_pick_focus(void){
    return cb_slot_number==1 && cb_slot_kind==2 && wts_focus==0 &&
        (cb_page==CB_SYNTH || cb_page==CB_ROLL) && cb_sample_mode==CB_VOICE_SYNTH;
}
static void t2_pick_close(void){
    if(t2_pick_phase){t2_pick_phase=T2_PICK_CLOSED;cb_dirty=1;}
}
static void t2_pick_tick(void){
    if(!t2_pick_phase)return;
    if(t2_pick_session!=plat_usb_session() || !t2_pick_focus())t2_pick_close();
    else if(t2_pick_phase==T2_PICK_WAIT && plat_ms()-t2_pick_at>=5000u){
        t2_pick_phase=T2_PICK_UNKNOWN;cb_dirty=1;
    }
}
static void t2_pick_message(const uint8_t *p,unsigned n){
    t2_pick_tick();
    if(n<11 || !cb_record_usb || !t2_pick_focus() || p[5]!=1 || p[6]!=4 ||
       !(p[7]|p[8]|p[9]|p[10]) || ((p[7]|p[8]|p[9]|p[10])&128u))return;
    if(p[4]==5 && n==11 && t2_pick_phase==T2_PICK_CLOSED && !cb_track_fx &&
       !mixer_open && !cb_arp_is_open() && !vz_is_open() &&
       (t2_pick_session!=cb_record_usb || memcmp(t2_pick_token,p+7,4))){
        track_two_capture_cancel();
        t2_pick_session=cb_record_usb;
        memcpy(t2_pick_token,p+7,4);
        t2_pick_choice=track_two_bass_armed;
        t2_pick_phase=T2_PICK_READY;cb_dirty=1;
    }else if(p[4]==7 && n==12 && t2_pick_phase==T2_PICK_WAIT &&
             !memcmp(t2_pick_token,p+7,4)){
        if(p[11]==2){t2_pick_phase=T2_PICK_UNKNOWN;cb_dirty=1;}
        else if(p[11]==t2_pick_choice && p[11]==track_two_bass_armed)t2_pick_close();
    }
}
static void hp_retire_local(unsigned slot);
static int hp_t2_switch(void);
static void t2_pick_input(unsigned push,int sel){
    if(t2_pick_phase==T2_PICK_WAIT)return;
    if(push&((1u<<B_HOME)|(1u<<B_SEQ))){t2_pick_close();return;}
    if(t2_pick_phase!=T2_PICK_READY)return;
    if(sel){t2_pick_choice=sel>0;cb_dirty=1;}
    if((push&(1u<<B_SEL)) && !(t2_pick_token[0]|t2_pick_token[1]|t2_pick_token[2]|t2_pick_token[3])){
        /* Opened on the hub (hub-engines.h: no bridge, so no token): switch here. The lane
           keeps its patch after a clear, so Bass comes back with its edits. */
        const unsigned before=track_two_bass_armed;
        if(before!=t2_pick_choice && !hp_t2_switch()){t2_pick_close();return;}
        if(t2_pick_choice && !before){
            track_two_blocked_keys|=cb_held;cb_park_primary_wts();
            track_two_bass_session=plat_usb_session();track_two_bass_armed=1;
        }else if(!t2_pick_choice)track_two_bass_clear();
        if(before!=track_two_bass_armed)cb_knob_page=0;
        t2_pick_close();return;
    }
    if(push&(1u<<B_SEL)){
        const uint8_t q[]={240,125,67,66,111,6,1,4,
            t2_pick_token[0],t2_pick_token[1],t2_pick_token[2],t2_pick_token[3],t2_pick_choice,247};
        t2_pick_phase=plat_sysex_send(q,sizeof q)>=0?T2_PICK_WAIT:T2_PICK_UNKNOWN;
        t2_pick_at=plat_ms();cb_dirty=1;
    }
}
/* A request token guards selection changes. Each packet also has a monotonic sequence and ACK. */
static void phone_subscribe_usb(void);
#include "formant-state.h"
static int hub_formant_arp_output(unsigned pitch,unsigned velocity);
#include "synth-arp.h"
static void cb_park_primary_wts(void){
    synth_arp_park_primary();
    for(unsigned p=0;p<75;p++){
        cb_seq_velocity[p]=0;
        wts_live[0][p]=0;
        wts_hit_scan[0][p]=0;
    }
    wts_next_pitch[0]=0;
}
/* Rack slot 2..7 in front: its engine page, or Choose engine while it has none.
   The bridge asks with SysEx 65; on the hub (USB host, no bridge) hub-engines.h does. */
static void cb_focus_slot(unsigned slot,unsigned kind){
    t2_pick_close();
    if(cb_slot_number!=slot || cb_slot_kind!=kind)cb_live_state=0;
    if(cb_track_fx && cb_slot_number==slot && cb_slot_kind==kind)return;
    if(cb_track_fx){cb_track_fx=0;cb_dirty=1;}
    wts_focus=kind==2?slot-1u:0;
    cb_select_take(kind==3?slot-2u:TRACK_LOCAL);
    cb_slot_number=slot;cb_slot_kind=kind?kind:(slot==2?3:1);
    if(!kind || (kind==8 && !formant_available))cb_enter(CB_SLOT);
    else if(kind==2)cb_enter(CB_SYNTH);
    else if(kind==3)cb_enter(CB_RESAMPLE);
    else if(kind==4){bass_slot=slot-2;cb_enter(CB_BASS);}
    else if(kind==6){fm_slot=slot-2;cb_enter(CB_FM);}
    else if(kind==7){organ_slot=slot-2;cb_enter(CB_ORGAN);}
    else if(kind==5){chord_slot=slot-2;cb_enter(CB_CHORD);}
}
/* Give rack slot 2..7 an engine (SysEx 74 from the bridge, or hub-engines.h). */
static void cb_assign_track(unsigned number,unsigned kind){
    unsigned slot=number-2;
    /* Formant has no FM-1 allocation. RACK supplies its actual kind. */
    if(kind || cb_record_tracks[slot].kind!=8)cb_record_track_kind(number,kind);
    if(track_kind[slot]==kind)return;
    if(cb_track_fx==number){cb_track_fx=0;cb_dirty=1;}
    synth_arp_reset(&synth_arps[number-1]);
    mixer_pan[slot]=100;mixer_dirty=1;
    if(track_focus==slot)cb_select_take(TRACK_LOCAL);
    if(track_kind[slot]==7)organ_reset(slot);
    track_begin(slot,0);track_kind[slot]=(uint8_t)kind;
}
static int cb_live_packs_reply(const uint8_t *p,uint32_t n);
int app_sysex(const uint8_t *p,uint32_t n){
    /* The device SDK assembles computer USB SysEx before it calls the app. */
    if(n==4 && p[0]==CB_SYSEX_MFR && p[1]==CB_FS_ID0 && p[2]==CB_FS_ID1 && p[3]==2){phone_subscribe_usb();return 1;}
    if(n<4 || p[0]!=CB_SYSEX_MFR || p[1]!=CB_SYSEX_ID0 || p[2]!=CB_SYSEX_ID1)return 0;
    cb_record_check_usb();
    if(p[3]==TRACK_TWO_BASS_COMMAND){
        unsigned before=track_two_bass_armed;
        int result=track_two_bass_message(p,n);
        if(n>=5 && (p[4]==5 || p[4]==7))t2_pick_message(p,n);
        if(before!=track_two_bass_armed && cb_track_two_bass_panel())cb_knob_page=0;
        if(before!=track_two_bass_armed || (track_two_bass_armed && n>4 && p[4]==1))cb_dirty=1;
        return result;
    }
    if(p[3]==CB_CMD_IN_LIVE_PACKS)return cb_live_packs_reply(p,n);
    if(p[3]==CB_CMD_IN_MIXER){mixer_message(p,n);return 1;}
    if(p[3]==CB_CMD_IN_RECORD_STATE){
        if(n==7 && p[4]>=2 && p[4]<8 && p[5]>=CB_ENGINE_DRUM && p[5]<=CB_ENGINE_FORMANT && p[6]<=3 &&
           cb_record_tracks[p[4]-2].kind==p[5]){
            cb_record_tracks[p[4]-2].state=p[6];
            cb_record_tracks[p[4]-2].reported=1;
        }
        return 1;
    }
    if(p[3]==CB_CMD_IN_ARP && n==8){
        if(p[4]<8 && synth_arp_assigned(p[4],p[5]))synth_arp_key(p[4],p[5],p[6],p[7],1);
        return 1;
    }
    if(p[3]==CB_CMD_IN_ARP){
        if(n==5)cb_arp_remote(p[4],CB_ENGINE_BASS); /* Original Bass shortcut. */
        else if(n==6)cb_arp_remote(p[4],p[5]);
        else if(n==7)cb_arp_restore(p[4],p[5],p[6]);
        return 1;
    }
    if(p[3]==CB_CMD_IN_FORMANT){
        if(n==6 && p[4]==3 && !p[5]){
            for(unsigned slot=2;slot<8;slot++)if(cb_record_tracks[slot-2].kind==CB_ENGINE_FORMANT)cb_record_track_kind(slot,CB_ENGINE_NONE);
            for(unsigned i=1;i<7;i++)if(synth_arps[i].kind==CB_ENGINE_FORMANT)synth_arp_reset(&synth_arps[i]);
        }
        return formant_message(p,n);
    }
    if(p[3]==CB_CMD_IN_SPLIT_KEYBOARD){
        if(n!=5 || p[4]>3)return 1;
        if(p[4]<2)cb_split_keyboard=p[4];
        else if(!cb_split_keyboard)return 1;
        cb_keyboard_octave((int)cb_octave+(p[4]==3)-(p[4]==2));
        if(p[4]>=2){uint8_t ack[]={CB_SYSEX_START,CB_SYSEX_MFR,CB_SYSEX_ID0,CB_SYSEX_ID1,CB_CMD_OUT_SPLIT_ACK,4,CB_SYSEX_END};plat_sysex_send(ack,sizeof ack);}
        return 1;
    }
    if((p[3]==CB_CMD_IN_ORGAN_SPEED || p[3]==CB_CMD_IN_ORGAN_DELTA) && n==5){
        unsigned speed=p[3]==CB_CMD_IN_ORGAN_SPEED?p[4]:cb_bound((int)organ_speed[ORGAN_LOCAL]+p[4]-64,127);
        if(cb_page==CB_ORGAN && organ_slot==ORGAN_LOCAL && speed!=organ_speed[ORGAN_LOCAL]){
            organ_settings(ORGAN_LOCAL,organ_registration[ORGAN_LOCAL],speed);cb_dirty=1;
        }
        return 1;
    }
    if(p[3]==CB_CMD_IN_ZOOM_PEAKS){
        if(n==212 && cb_page==CB_DRUM && cb_editor_frames && cb_zoomed() && !cb_zoom_exact &&
           cb_token==p[4]+128u*p[5] && cb_kit_pack==p[6] && cb_drum_slot==p[7] &&
           cb_view_lo==p[8]+128u*p[9] && cb_view_hi==p[10]+128u*p[11]){
            for(unsigned i=12;i<n;i+=2)if(p[i]>p[i+1])return 1;
            memcpy(cb_zoom_peaks,p+12,200);cb_zoom_exact=1;cb_view_revision++;cb_dirty=1;
        }
        return 1;
    }
    if(p[3]==CB_CMD_IN_WTS_CC && n==7 && p[4]>=2 && p[4]<8){
        struct track_wts_patch *patch=&track_wts_patch[p[4]-1];
        if(p[5]==22)patch->scan=p[6];
        if(p[5]==74)patch->tone=p[6];
        if(p[5]==93 && p[6]<4)patch->chorus=p[6];
        if(wts_focus==p[4]-1u)cb_scan_dirty=1;
        if(cb_track_fx==p[4])cb_dirty=1;
        return 1;
    }
    if(p[3]==CB_CMD_IN_WTS_PATCH && n==8 && p[4]>=1 && p[4]<8 && p[6]<=3){
        track_wts_patch[p[4]-1]=(struct track_wts_patch){p[5],p[6],p[7]};cb_dirty=1;return 1;
    }
    if(p[3]==CB_CMD_IN_PROJECT_CHANGE && n==7){
        unsigned next=p[4]*128u+p[5];
        if(next!=cb_project_id || p[6]){
            sb_context_changed();cb_song_context_changed();
            track_two_bass_clear();t2_pick_close();
            cb_clear_record_tracks();
            for(unsigned i=0;i<7;i++)synth_arp_reset(&synth_arps[i]);
            cb_track_fx=0;cb_dirty=1;
            cb_select_take(TRACK_LOCAL);
            for(unsigned i=0;i<6;i++){track_begin(i,0);track_kind[i]=0;organ_reset(i);}
            for(unsigned i=0;i<8;i++)mixer_level[i]=100;
            mixer_center_pans();
            mixer_dirty=1;cb_project_id=next;
        }
        return 1;
    }
    if(p[3]==CB_CMD_IN_TRACK_ASSIGN && n==6 && p[4]>=2 && p[4]<8 && p[5]<=CB_ENGINE_ORGAN){
        unsigned slot=p[4]-2;
        if(track_kind[slot]==p[5]){
            cb_assign_track(p[4],p[5]);
            struct track_clip *c=&track_clips[slot];
            if(p[5]==CB_ENGINE_RESAMPLE && c->frames && !(track_capture && track_focus==slot)){
                unsigned f=c->frames,r=c->revision;
                uint8_t m[]={CB_SYSEX_START,CB_SYSEX_MFR,CB_SYSEX_ID0,CB_SYSEX_ID1,CB_CMD_OUT_TAKE_READY,p[4],r&127,r>>7,f&127,(f>>7)&127,f>>14,CB_SYSEX_END};
                plat_sysex_send(m,sizeof m);
            }
            return 1;
        }
        cb_assign_track(p[4],p[5]);return 1;
    }
    if(p[3]==CB_CMD_IN_LANE_TAKE_READ && n==9 && p[8]>=2 && p[8]<8){cb_read_take(p,p[8]-2,1);return 1;}
    /* Hydrate a saved clip while its lane is empty. Publish only at the last block.
       Revision guards a crop or REC that supersedes a pending hydration. */
    if(p[3]==CB_CMD_IN_CLIP_HYDRATE && n>=11 && p[4]>=2 && p[4]<8){
        static unsigned token[6],next[6],revision[6],total[6];
        unsigned slot=p[4]-2,id=p[5]+128u*p[6],seq=p[7]+128u*p[8];
        unsigned count=p[9]+128u*p[10],ok=0;
        if(track_kind[slot]==CB_ENGINE_RESAMPLE && !seq && n==12){
            count+=16384u*p[11];
            if(track_clips[slot].frames && !(track_capture && track_focus==slot))ok=2;
            else if(id && count && count<=CB_FRAMES && !track_clips[slot].frames &&
               (!track_capture || track_focus!=slot) && track_free(slot)>=count){
                track_begin(slot,count);revision[slot]=track_clips[slot].revision;
                token[slot]=id;next[slot]=1;total[slot]=count;ok=1;
            }
        }else if(seq && id==token[slot] && revision[slot]==track_clips[slot].revision &&
                 (!track_capture || track_focus!=slot) && seq<=next[slot]){
            unsigned start=(seq-1)*160;
            if(start<total[slot] && count && count<=160 && start+count<=total[slot] &&
               (count==160 || start+count==total[slot]) && n==11+3*count){
                if(seq==next[slot]){
                    for(unsigned i=0;i<count;i++)
                        *track_at(slot,start+i)=(int16_t)(p[11+3*i]|(p[12+3*i]<<7)|(p[13+3*i]<<14));
                    next[slot]++;
                    if(start+count==total[slot]){track_clips[slot].frames=total[slot];cb_dirty=1;}
                }
                ok=1;
            }
        }
        uint8_t ack[]={CB_SYSEX_START,CB_SYSEX_MFR,CB_SYSEX_ID0,CB_SYSEX_ID1,CB_CMD_OUT_CLIP_ACK,p[4],p[5],p[6],p[7],p[8],ok,CB_SYSEX_END};
        plat_sysex_send(ack,sizeof ack);return 1;
    }
    if(p[3]==CB_CMD_IN_ORGAN_PATCH && n==7 && p[4]>=2 && p[4]<8 && p[5]<4 && p[6]<128){
        organ_settings(p[4]-2,p[5],p[6]);cb_dirty=1;return 1;
    }
    if(p[3]==CB_CMD_IN_FM_PATCH && n==9 && p[4]>=2 && p[4]<=7 && p[5]<FM_RATIOS){
        fm_lane[p[4]-2].patch=(struct fm_patch){p[5],p[6],p[7],p[8]};cb_dirty=1;return 1;
    }
    if(p[3]==CB_CMD_IN_CHORD_PATCH && n==9 && p[4]>=2 && p[4]<=7 && p[5]<CHORD_QUALITIES && p[6]<CHORD_VOICINGS && p[7]<CHORD_STRUMS){
        chord_lane[p[4]-2].patch=(struct chord_patch){p[5],p[6],p[7],p[8]};cb_dirty=1;return 1;
    }
    if(p[3]==CB_CMD_IN_BASS_PATCH && (n==9 || n==5+BASS_FIELDS) && p[4]>=2 && p[4]<=7){   /* 4 fields (extras default) or 10 */
        if(bass_load(p[4]-2,p+5,n-5))cb_dirty=1;
        return 1;
    }
    if(p[3]==CB_CMD_IN_SLOT_OPEN && n==6 && p[4]>=2 && p[4]<8 && p[5]>=CB_ENGINE_DRUM && p[5]<=(formant_available?CB_ENGINE_FORMANT:CB_ENGINE_ORGAN)){
        cb_slot_number=p[4];cb_slot_kind=p[5];cb_enter(CB_SLOT);return 1;
    }
    if(p[3]==CB_CMD_IN_SLOT_FOCUS && n==6 && p[4]<2 && p[5]<=CB_ENGINE_FORMANT){
        if(p[4]!=1 || p[5]!=CB_ENGINE_WTS){t2_pick_close();track_two_capture_cancel();}
        if(cb_slot_number!=p[4] || cb_slot_kind!=p[5]){cb_track_fx=0;cb_dirty=1;cb_live_state=0;}
        wts_focus=0;cb_select_take(TRACK_LOCAL);cb_slot_number=p[4];cb_slot_kind=p[5];
        if(p[4]==1 && p[5]==CB_ENGINE_WTS && (cb_page!=CB_SYNTH || cb_sample_mode!=CB_VOICE_SYNTH))cb_enter(CB_SYNTH);
        return 1;
    }
    if(p[3]==CB_CMD_IN_SLOT_FOCUS && n==6 && p[4]>=2 && p[4]<8 && p[5]<=CB_ENGINE_FORMANT){cb_focus_slot(p[4],p[5]);return 1;}
    if(p[3]==CB_CMD_IN_KIT_MAP && n>=13 && p[4]<8){
        unsigned pos=5;for(unsigned i=0;i<8;i++){if(pos>=n || p[pos]>48 || pos+1+p[pos]>n)return 1;pos+=1+p[pos];}
        if(pos!=n)return 1;pos=5;
        for(unsigned i=0;i<8;i++){unsigned len=p[pos++];cb_copy(cb_kit_names[i],49,p+pos,len);pos+=len;}
        cb_direct_kit=0;cb_kit_project[0]=0;
        cb_kit_generation=cb_kit_generation%16383+1;
        cb_kit_answered=cb_kit_has_peaks=cb_kit_next=0;cb_kit_request_at=plat_ms();
        cb_kit_hit=p[4];cb_kit_held=0;cb_enter(CB_KIT);return 1;
    }
    /* The bridge sends the followed RUSE project name after the map. A fresh
       map clears it, including maps from bridges without this extension. */
    if(p[3]==CB_CMD_IN_KIT_PROJECT && cb_page==CB_KIT && n>4 && n<=36 && !cb_kit_project[0]){
        for(unsigned i=4;i<n;i++)if(p[i]<32 || p[i]>126)return 1;
        cb_copy(cb_kit_project,sizeof cb_kit_project,p+4,n-4);return 1;
    }
    if(p[3]==CB_CMD_IN_KIT_PEAKS && (n==7 || n==39) && p[6]<8){
        unsigned id=p[4]+128u*p[5],pad=p[6],bit=1u<<pad;
        if(!id || id!=cb_kit_generation || (cb_kit_answered&bit))return 1;
        if(n==39){
            for(unsigned i=7;i<n;i+=2)if(p[i]>p[i+1])return 1;
            memcpy(cb_kit_peaks[pad],p+7,32);cb_kit_has_peaks|=bit;
        }
        cb_kit_answered|=bit;cb_kit_request_at=plat_ms();return 1;
    }
    if(p[3]==CB_CMD_IN_KIT_HIT_STATE && n==7 && p[4]<8 && p[6]<2){
        cb_kit_hit=p[4];cb_kit_held=p[5]|(p[6]<<7);cb_kit_dirty=1;
        if(cb_page!=CB_KIT)cb_enter(CB_KIT);return 1;
    }
    if(p[3]==CB_CMD_IN_KIT_LAYOUT && n==14 && p[4]<5 && p[5]<=8){
        uint32_t mask=0;for(unsigned i=6;i<14;i++){if(p[i]>=32 || (mask&(1u<<p[i])))return 1;mask|=1u<<p[i];}
        cb_layout_shape=p[4];cb_layout_edit=p[5];memcpy(cb_kit_positions,p+6,8);cb_kit_dirty=1;
        if(cb_layout_edit && cb_page!=CB_KIT)cb_enter(CB_KIT);return 1;
    }
    if(p[3]==CB_CMD_IN_KIT_FLAGS && n==5){cb_kit_flags=p[4];cb_kit_dirty=1;return 1;}
    if(p[3]==CB_CMD_IN_ROLL_SEGMENTS && n>=11 && (n-11)%4==0 && p[5]<p[6] && p[6]<=5){
        if(!p[5]){cb_chunk=0;cb_pending_count=0;cb_serial=p[4];}
        if(p[4]!=cb_serial || p[5]!=cb_chunk || cb_pending_count+(n-11)/4>144)return 1;
        for(unsigned i=11;i<n;i+=4){
            if(p[i]<29||p[i]>103||p[i+1]>=96||!p[i+2]||p[i+1]+p[i+2]>96||p[i+3]>1)return 1;
        }
        /* Keep a chunk only once every segment in it is valid. */
        for(unsigned i=11;i<n;i+=4)memcpy(&cb_segments_pending[cb_pending_count++],p+i,4);
        if(++cb_chunk==p[6]){
            if(!cb_poly_ready || cb_segment_count!=cb_pending_count ||
               memcmp(cb_segments,cb_segments_pending,4*cb_pending_count))cb_phone_notes_dirty=1;
            memcpy(cb_segments,cb_segments_pending,4*cb_pending_count);cb_segment_count=cb_pending_count;cb_poly_ready=1;
            if(cb_detail_step!=p[7] || cb_detail_pitch!=p[8]){cb_detail_scan=0;cb_detail_vel=96;}
            if(p[7]<16)cb_roll_nav=p[7]==cb_nav_step && p[8]==cb_nav_pitch;   /* the bridge echoing the FM-1's pick, or a held pad */
            cb_detail_step=p[7];cb_detail_pitch=p[8];cb_detail_gate=p[9]+128u*p[10];if(cb_detail_step>=16)cb_detail_vel=96;
            cb_roll_dirty=1;
        }
        return 1;
    }
    if(p[3]==CB_CMD_IN_RACK_STATE && n==28){
        if(plat_usb_host_state()!=USBH_OFF)return 1;  /* the host rack is locally owned */
        for(unsigned i=4;i<28;i+=3)if(p[i]>CB_ENGINE_FORMANT || p[i+2]>3)return 1;
        for(unsigned slot=2;slot<8;slot++)cb_record_track_kind(slot,p[4+3*slot]);
        if(!cb_rack_bridge || memcmp(cb_rack,p+4,sizeof cb_rack)){
            for(unsigned slot=2;slot<8;slot++){
                struct synth_arp_lane *l=&synth_arps[slot-1];
                if(l->kind && l->kind!=p[4+slot*3])synth_arp_reset(l);
            }
            memcpy(cb_rack,p+4,sizeof cb_rack);cb_rack_bridge=1;cb_rack_revision++;mixer_dirty=1;
        }
        return 1;
    }
    if(p[3]==CB_CMD_IN_ROLL_DETAIL && (n==9 || n==10 || n==11) && p[4]==cb_slot_number && p[5]==cb_detail_step && p[6]==cb_detail_pitch && p[7]<=1){
        cb_detail_scan=p[7]?1u+p[8]:0;
        if(n>=10 && p[9])cb_detail_vel=p[9];
        if(n==11)cb_roll_nav=!p[10];   /* 1: a Rhythm pad holds it (K1 Gate, K2 Velocity); 0: the FM-1's pick */
        cb_roll_dirty=1;return 1;
    }
    if(p[3]==CB_CMD_IN_KIT_RETIRE && n==5){
        kit_retire(p[4]);
        if(cb_track_fx==CB_KIT_FX){cb_kit_fx_reset();cb_dirty=1;}
        return 1;
    }
    if(p[3]==CB_CMD_IN_KIT_ALLOC && n==9){kit_alloc_slot(p[4],p[5],p[6]+128u*p[7]+16384u*p[8]);return 1;}
    if(p[3]==CB_CMD_IN_KIT_PCM && n>=9 && (n-6)%3==0){kit_append_pcm(p[4],p[5],p+6,n-6);return 1;}
    if(p[3]==CB_CMD_IN_KIT_HIT && (n==7 || n==9 || n==10)){
        if(kit_sysex_hit(p,n) && cb_track_fx==CB_KIT_FX &&
           p[4]==cb_kit_pack && p[5]==cb_drum_slot){
            cb_kit_fx_hit(p[6],n==10?p[9]:0,0,n>=9?p[8]:127,127);
            if(!cb_kit_fx_touched){
                cb_kit_fx_edit[0]=cb_kit_fx_drive;cb_kit_fx_edit[2]=cb_kit_fx_cutoff;
            }
        }
        return 1;
    }
    if(p[3]==CB_CMD_IN_LIVE_ROLL){cb_live_roll(p,n);return 1;}
    if(p[3]==CB_CMD_IN_HELLO){if(n>=7 && p[6]==1){uint8_t cap[]={CB_SYSEX_START,CB_SYSEX_MFR,CB_SYSEX_ID0,CB_SYSEX_ID1,CB_CMD_OUT_CAPABILITY,1,CB_SYSEX_END};plat_sysex_send(cap,sizeof cap);
        uint8_t arp[]={CB_SYSEX_START,CB_SYSEX_MFR,CB_SYSEX_ID0,CB_SYSEX_ID1,CB_CMD_OUT_ARP,127,1,CB_SYSEX_END};plat_sysex_send(arp,sizeof arp);
        uint8_t view[]={CB_SYSEX_START,CB_SYSEX_MFR,CB_SYSEX_ID0,CB_SYSEX_ID1,CB_CMD_OUT_VIEW_CAP,1,CB_SYSEX_END};plat_sysex_send(view,sizeof view);}
        cb_focus_reports=n>=11 && p[10]==1;cb_sent_local_focus=2;
        cb_zoom_cap=n>=9 && p[8]==1;
        cb_kit_peak_cap=n>=10 && p[9]==1;
        cb_bridge_pages=n>=8 && p[7]==1;cb_editor_cap=n>=6 && p[5]==1;cb_bridge_v=n>=5&&p[4]==1;cb_report_scan();cb_report_octave();if((cb_page==CB_PACKS||cb_page==CB_FILES) && (cb_loading||cb_message[0]))cb_request(cb_kind);return 1;}
    if(p[3]==CB_CMD_IN_TAKE_READ && n==8){cb_read_take(p,track_focus,0);return 1;}
    if(p[3]==CB_CMD_IN_BAND_OR_READOUT && n>=5 && p[4]<=2){
        if(p[4]==2){
            if(n<7 || p[5]>2)return 1;
            cb_readout_param=p[5];cb_readout_value=p[6];cb_copy(cb_readout,sizeof cb_readout,p+7,n-7);
            cb_readout_until=(plat_ms()+1500u)|1u;cb_readout_rev++;cb_kit_dirty=1;return 1;
        }
        cb_copy(cb_band,sizeof cb_band,p+5,n-5);
        cb_band_until=p[4] && cb_band[0]?(plat_ms()+1500u)|1u:0;cb_band_rev++;return 1;
    }
    if(p[3]==CB_CMD_IN_SAVE_STATUS && n>6 && cb_revision==p[4]+128u*p[5]){cb_copy(cb_save_status,sizeof cb_save_status,p+6,n-6);cb_dirty=1;return 1;}
    if(p[3]==CB_CMD_IN_CROP_STATUS && n>6 && cb_page==CB_DRUM && cb_token==p[4]+128u*p[5]){
        cb_copy(cb_crop_status,sizeof cb_crop_status,p+6,n-6);cb_dest_mode=0;cb_dirty=1;return 1;
    }
    if(p[3]==CB_CMD_IN_DRUM_OPEN && n>=210 && p[4]<8 && p[8]<=95 && n==210u+p[8] && p[n-1]<32){
        if(cb_editor_cap && cb_page==CB_DRUM && cb_kit_pack==p[n-1] && cb_drum_track==p[4] &&
           cb_drum_slot==p[5] && (cb_editor_frames || cb_loading))return 1;
        if(cb_track_fx==CB_KIT_FX)cb_track_fx=0;
        cb_kit_pack=p[n-1];cb_replacing=0;
        cb_drum_track=p[4];cb_drum_slot=p[5];cb_start=p[6];cb_length=p[7];
        cb_copy(cb_drum_title,sizeof cb_drum_title,p+9,p[8]);
        memcpy(cb_drum_peaks,p+9+p[8],200);
        cb_drum_cached=0;
        cb_drum_revision++;
        panel_last_marker=0;panel_remember_sample(0);
        cb_enter(CB_DRUM);
        if(cb_editor_cap){
            cb_trim_in=cb_bound(cb_start*129,CB_MARK_MAX-1);
            unsigned end=cb_trim_in+(CB_MARK_MAX-cb_trim_in)*cb_length/127;
            cb_trim_out=end>cb_trim_in?end:cb_trim_in+1;
            cb_loop_in=cb_trim_in;cb_loop_out=cb_trim_out;cb_editor_loop=0;
            cb_dest_mode=0;cb_crop_status[0]=0;cb_request(CB_EDITOR_AUDIO);
        }
        return 1;
    }
    if(p[3]==CB_CMD_IN_DRUM_TRIM && n==8 && cb_page==CB_DRUM && p[4]==cb_drum_track && p[5]==cb_drum_slot){
        cb_start=p[6];cb_length=p[7];cb_dirty=1;return 1;
    }
    if(p[3]==CB_CMD_IN_KEEPALIVE && n==6 && cb_loading && cb_token==p[4]+128u*p[5]){cb_timeout=plat_ms();return 1;}
    if(n<8)return 1;
    unsigned token=p[4]+128u*p[5],seq=p[6]+128u*p[7],cmd=p[3];
    if(token!=cb_token || seq>cb_seq)return 1;
    unsigned retry_window=0;
    if(seq==cb_seq){
        if(!cb_loading)return 1;
        const uint8_t *d=p+8;unsigned len=n-8;
        if(cmd==CB_CMD_IN_DIR_PAGE && cb_kind<CB_LOAD && cb_bridge_pages && !seq && len==3){
            unsigned total=d[0]+128u*d[1];
            if(total>CB_DIRECTORY_MAX)return 1;
            unsigned selection=total?cb_bound(cb_sel,total-1):0;
            unsigned base=(selection/CB_NAME_WINDOW)*CB_NAME_WINDOW;
            if(d[2]!=base/CB_NAME_WINDOW)return 1;
            cb_sel=selection;cb_list_base=base;cb_list_total=total;
        }else if(cmd==CB_CMD_IN_DIR_ENTRY && cb_kind<CB_LOAD && len>=2){
            unsigned index=cb_received;
            if(cb_bridge_pages){
                if(cb_list_total>CB_DIRECTORY_MAX || index>=CB_NAME_WINDOW || cb_list_base+index>=cb_list_total)return 1;
                index+=cb_list_base;
            }else if(index>=CB_DIRECTORY_MAX)return 1;
            if(index>=cb_list_base && index<cb_list_base+CB_NAME_WINDOW){
                unsigned local=index-cb_list_base;
                cb_ids[local]=d[0];cb_copy(cb_names[local],sizeof cb_names[local],d+1,len-1);
            }
            cb_received++;
        }else if(cmd==CB_CMD_IN_SAMPLE_HEADER && cb_kind>=CB_LOAD && len==206){
            cb_expected=d[0]+128u*d[1]+16384u*d[2];
            cb_pending_rate=d[3]+128u*d[4]+16384u*d[5];
            if((cb_kind==CB_COPY_REGION && (!cb_expected || cb_pending_rate!=22050)) || cb_expected>CB_FRAMES || (cb_expected && (!cb_pending_rate||cb_pending_rate>48000)))return 1;
            memcpy(cb_pending_peaks,d+6,200);cb_got_peaks=1;
        }else if(cmd==CB_CMD_IN_SAMPLE_CHUNK && cb_got_peaks && len>0 && len%3==0 && cb_received+len/3<=cb_expected){
            for(unsigned i=0;i<len;i+=3)cb_samples[1-cb_bank][cb_received++]=(int16_t)(d[i]|(d[i+1]<<7)|((d[i+2]&3)<<14));
        }else if(cmd==CB_CMD_IN_TRANSFER_DONE && !len && (cb_kind<CB_LOAD || (cb_got_peaks && cb_received==cb_expected))){
            if(cb_kind<CB_LOAD){
                unsigned total=cb_bridge_pages?cb_list_total:cb_received;
                if(total>CB_DIRECTORY_MAX)return 1;
                unsigned available=total>cb_list_base?total-cb_list_base:0;
                if(cb_bridge_pages && cb_received!=(available>CB_NAME_WINDOW?CB_NAME_WINDOW:available))return 1;
                cb_rows=total;cb_sel=total?cb_bound(cb_sel,total-1):0;
                if(cb_kind==CB_FILE_LIST)cb_file_index=cb_sel;else cb_pack_index=cb_sel;
                retry_window=total && cb_sel<cb_list_base;
            }
            cb_loading=0;cb_say("");
            if(cb_kind==CB_EDITOR_AUDIO){
                cb_editor_rate=cb_pending_rate;cb_editor_frames=cb_received;panel_remember_sample(cb_editor_rate?cb_editor_frames*1000/cb_editor_rate:0);
            }else if(cb_kind==CB_PREVIEW){
                panel_preview_wave(cb_received);cb_preview_rate=cb_pending_rate;cb_preview_frames=cb_received;panel_preview_since=plat_ms();cb_preview_event++;
            }else if(cb_kind==CB_SELECT_REGION){
                cb_region_in=0;cb_region_out=127;cb_page=CB_OVERVIEW;
            }else if(cb_kind==CB_COPY_REGION && cb_received && cb_pending_rate==22050){
                if(track_free(track_focus)<cb_received){cb_page=CB_OVERVIEW;cb_say("Track RAM full");}
                else{
                    cb_take_play=0;track_begin(track_focus,cb_received);
                    for(unsigned i=0;i<cb_received;i++)*track_at(track_focus,i)=cb_samples[1-cb_bank][i];
                    cb_save_status[0]=0;cb_take_count=cb_received;track_capture=1;cb_finish_capture();
                    cb_enter(CB_RESAMPLE);
                }
            }else if(cb_kind==CB_LOAD){
                if(cb_received){
                    cb_bank=1-cb_bank;cb_rate=cb_pending_rate;cb_count=cb_received;
                    memcpy(cb_loaded_title,cb_title,sizeof cb_title);
                    memcpy(cb_peaks,cb_pending_peaks,sizeof cb_peaks);
                    cb_page=CB_WAVE;cb_sample_mode=CB_VOICE_WHOLE;cb_engine=1;cb_choice=0;
                }else {cb_region_in=0;cb_region_out=127;cb_page=CB_OVERVIEW;}
            }else if(cb_rows){
                cb_sel=cb_bound(cb_kind==CB_PACK_LIST?cb_pack_index:cb_file_index,cb_rows-1);
                cb_have_files=cb_kind==CB_FILE_LIST;
            }else cb_say("Folder empty");
        }else if(cmd==CB_CMD_IN_TRANSFER_ERR){cb_loading=0;if(cb_kind<CB_LOAD)cb_rows=0;if(cb_kind==CB_COPY_REGION)cb_page=CB_OVERVIEW;cb_copy(cb_message,sizeof cb_message,d,len);cb_dirty=1;}
        else return 1;
        cb_seq++;cb_timeout=plat_ms();
    }
    uint8_t ack[]={CB_SYSEX_START,CB_SYSEX_MFR,CB_SYSEX_ID0,CB_SYSEX_ID1,CB_CMD_OUT_ACK,p[4],p[5],p[6],p[7],CB_SYSEX_END};
    plat_sysex_send(ack,sizeof ack);if(retry_window)cb_request(cb_kind);return 1;
}
/* Keep the primary sound routing and wire focus intact; only the local
 * FM-1 panel and its controls follow the explicitly armed Track 2 lane. */
static int cb_track_two_bass_panel(void){
    return track_two_bass_armed && wts_focus==0 && cb_sample_mode==CB_VOICE_SYNTH &&
        (cb_page==CB_SYNTH || cb_page==CB_ROLL);
}
static int cb_track_two_capture_focus(void){
    return track_two_bass_armed && t2_pick_focus() && !t2_pick_phase &&
        !mixer_open && !cb_track_fx && !cb_arp_is_open() && !vz_is_open();
}
static int cb_bass_view(enum cb_page page){return page==CB_BASS || (page==CB_ROLL && cb_slot_number>=2 && cb_slot_kind==4);}
static int cb_organ_view(enum cb_page page){return page==CB_ORGAN || (page==CB_ROLL && cb_slot_number>=2 && cb_slot_kind==7);}
static int cb_chord_view(enum cb_page page){return page==CB_CHORD || (page==CB_ROLL && cb_slot_number>=2 && cb_slot_kind==5);}
static int cb_fm_view(enum cb_page page){return page==CB_FM || (page==CB_ROLL && cb_slot_number>=2 && cb_slot_kind==6);}
static int cb_formant_view(enum cb_page page){return page==CB_FORMANT || (page==CB_ROLL && cb_slot_number>=2 && cb_slot_kind==8);}
/* FM and Chord have four patch fields and two knobs, so their K1/K2 have two pages. Turning SELECT
   moves between them (right: page 2, left: page 1), as SELECT moves within an editor elsewhere; SEL
   press and the ENV tap keep stepping their fields. Every page starts on 1. docs/FM1_PANEL_CONTROLS.md */
static int hp_hub_connected(void);
static int cb_resample_roll(enum cb_page page){
    return page==CB_ROLL && hp_hub_connected() && cb_slot_number>=2 && cb_slot_number<=7 &&
        cb_slot_kind==3 && track_focus==cb_slot_number-2 && track_kind[track_focus]==3;
}
static void cb_enter(enum cb_page page){
    if(cb_page==CB_BUDDY_PLAY && page!=CB_BUDDY_PLAY)hp_buddy_leave();
    cb_direct_view=0;
    if((page!=CB_SYNTH && page!=CB_ROLL) || cb_slot_number!=1 || cb_slot_kind!=2)t2_pick_close();
    if(cb_track_fx && page!=cb_page){cb_track_fx=0;cb_dirty=1;}
    if(cb_formant_view(cb_page) && !cb_formant_view(page) && !formant_remote_close)formant_control(3,1);
    cb_finish_capture();cb_editor_frames=0;cb_stop_preview();cb_resample_keys=page==CB_RESAMPLE || cb_resample_roll(page);cb_page=page;cb_loading=0;cb_knob_page=0;
    if(page!=CB_FILES)cb_replacing=0;
    if(page!=CB_FILES && page!=CB_PACKS && page!=CB_OVERVIEW)cb_region_browser=0;
    if(page==CB_SYNTH || page==CB_ROLL)cb_engine=0;
    if(page==CB_WAVE && cb_count)cb_engine=1;
    cb_sample_mode=cb_organ_view(page)?CB_VOICE_ORGAN:cb_bass_view(page)?CB_VOICE_BASS:cb_chord_view(page)?CB_VOICE_CHORD:cb_fm_view(page)?CB_VOICE_FM:page==CB_SLICE?CB_VOICE_SLICE:(page==CB_WAVE||page==CB_RESAMPLE||cb_resample_roll(page)||((page==CB_DRUM||page==CB_ENGINES)&&cb_engine))?CB_VOICE_WHOLE:
        page==CB_FILES||page==CB_PACKS||page==CB_BUDDY_PLAY?CB_VOICE_BROWSER:
        page==CB_FORMANT || (page==CB_ROLL && cb_slot_kind==8)?CB_VOICE_HOSTED:CB_VOICE_SYNTH;
    if(t2_capture_active && !cb_track_two_capture_focus())track_two_capture_cancel();
    cb_record=0;cb_take_play=0;cb_say("");
}
/* Snapshot fragments are committed together. Transport and selection never
 * manufacture notes, and an interrupted transfer leaves the last bar intact. */
static uint8_t cb_roll_notes[32], cb_roll_pending[32], cb_roll_index=255;
static uint8_t cb_roll_cursor=127, cb_roll_selected=127, cb_roll_base=60, cb_roll_page, cb_roll_pin;
static unsigned cb_roll_present, cb_live_bar, cb_live_mode;
static unsigned cb_carry_pitch, cb_carry_gate;
static void cb_live_roll(const uint8_t *p,unsigned n){
    if(n!=45 || p[4]>4 || p[5]>1 || (p[9]>15 && p[9]!=127) || p[10]>103 || p[11]>96 || p[12]!=1)return;
    for(unsigned i=13;i<45;i+=2)if(p[i]>103 || p[i+1]>96)return;
    unsigned bar=p[6]+128u*p[7]+16384u*p[8];
    if(!!cb_live_state!=!!p[4] || cb_live_bar!=bar || cb_carry_pitch!=p[10] ||
       cb_carry_gate!=p[11] || memcmp(cb_roll_notes,p+13,32))cb_phone_notes_dirty=1;
    cb_live_state=p[4];cb_live_mode=p[5];cb_live_bar=bar;
    cb_roll_cursor=p[9];cb_carry_pitch=p[10];cb_carry_gate=p[11];
    memcpy(cb_roll_notes,p+13,32);cb_roll_selected=127;cb_roll_dirty=1;
    if(!cb_track_fx && !cb_track_two_bass_panel() && cb_page!=CB_RESAMPLE && cb_page!=CB_DRUM && (!cb_roll_present || ((cb_page==CB_SYNTH || cb_page==CB_BASS || cb_page==CB_ORGAN || cb_page==CB_FM || cb_page==CB_CHORD || cb_page==CB_FORMANT) && cb_live_state))){cb_roll_present=1;cb_enter(CB_ROLL);}
}
static int hp_hit_scan(unsigned encoded);
static void cb_hit_scan(unsigned encoded){
    if(hp_hit_scan(encoded))return;
    uint8_t lock[]={240,125,67,66,85,cb_slot_number,cb_detail_step,cb_detail_pitch,0,247};
    if(encoded)lock[8]=encoded-1;else lock[8]=247;
    plat_sysex_send(lock,encoded?sizeof lock:sizeof lock-1);
    cb_detail_scan=encoded;cb_roll_dirty=1;
}
static unsigned cb_roll_detail_active(unsigned *step_out,unsigned *pitch_out,unsigned *gate_out){
    unsigned poly=cb_live_state && cb_poly_ready;
    unsigned selected=cb_detail_step<16?cb_detail_step:cb_roll_selected;
    unsigned held_detail=cb_detail_step<16 && !cb_roll_nav && cb_detail_pitch>=29 && cb_detail_pitch<=103;
    unsigned pitch=selected<16?((held_detail || (poly && cb_detail_step<16))?cb_detail_pitch:cb_roll_notes[2*selected]):0;
    if(!pitch && poly && selected<16)for(unsigned i=0;i<cb_segment_count;i++)
        if(cb_segments[i].start==selected*6){pitch=cb_segments[i].pitch;break;}
    if(step_out)*step_out=selected;
    if(pitch_out)*pitch_out=pitch;
    if(gate_out){
        unsigned g=(held_detail || (poly && cb_detail_step<16))?cb_detail_gate:(selected<16?cb_roll_notes[2*selected+1]:0);
        if(!g && poly && selected<16)for(unsigned i=0;i<cb_segment_count;i++)
            if(cb_segments[i].start==selected*6){g=cb_segments[i].length;break;}
        *gate_out=g;
    }
    return selected<16 && pitch!=0;
}
static int hp_roll_edit(unsigned step,unsigned pitch,unsigned param,int delta);   /* hub-parts.h: SysEx 89 with no bridge */
static void cb_roll_edit(unsigned param,int delta){
    unsigned step=0,pitch=0,gate=0;
    if(!cb_roll_detail_active(&step,&pitch,&gate))return;
    if(hp_roll_edit(step,pitch,param,delta))return;
    int enc=cb_bound(delta+64,127);
    if(enc<1)enc=1;
    uint8_t msg[]={240,125,67,66,89,cb_slot_number,step,pitch,param,(uint8_t)enc,247};
    plat_sysex_send(msg,sizeof msg);
    if(param==1){
        int next=(int)gate+delta;
        if(next<1)next=1;
        if(next>16383)next=16383;
        cb_detail_gate=(unsigned)next;
        cb_roll_notes[2*step+1]=(uint8_t)(next>96?96:next);
    }else if(param==2){
        int v=cb_bound((int)cb_detail_vel+delta,127);
        cb_detail_vel=(uint8_t)(v<1?1:v);
    }
    cb_roll_dirty=1;
}
static void cb_roll_select_step(int dir){
    if(!dir)return;
    int step=dir>0?1:-1;
    int cur=cb_roll_selected<16?(int)cb_roll_selected:(cb_detail_step<16?(int)cb_detail_step:(dir>0?-1:16));
    for(int tries=0;tries<16;tries++){
        cur=(cur+step+16)%16;
        unsigned pitch=cb_roll_notes[2*cur];
        if(!pitch && cb_poly_ready)for(unsigned i=0;i<cb_segment_count;i++)
            if(cb_segments[i].start==(unsigned)cur*6){pitch=cb_segments[i].pitch;break;}
        if(pitch){
            cb_roll_selected=(uint8_t)cur;
            cb_detail_step=(uint8_t)cur;
            cb_detail_pitch=pitch;
            cb_detail_gate=cb_roll_notes[2*cur+1];
            cb_roll_nav=1;cb_nav_step=(uint8_t)cur;cb_nav_pitch=(uint8_t)pitch;
            uint8_t msg[]={240,125,67,66,90,cb_slot_number,(uint8_t)cur,247};
            plat_sysex_send(msg,sizeof msg);
            cb_roll_dirty=1;
            return;
        }
    }
}
/* K1 and K2 act on a note held on the Rhythm, not on one the FM-1 picked. */
static unsigned cb_roll_held(void){return cb_detail_step<16 && !cb_roll_nav && cb_roll_detail_active(0,0,0);}
/* One roll note in the bar on screen: the bridge's chords once they are in, else one note per step.
 * 0 for an entry with no note on a step (a held-over tail or an off-grid start). */
static unsigned cb_roll_note(unsigned i,unsigned *step,unsigned *pitch,unsigned *gate){
    if(cb_live_state && cb_poly_ready){
        if(i>=cb_segment_count)return 0;
        const struct roll_segment n=cb_segments[i];
        if(!n.attack || n.start%6)return 0;
        *step=n.start/6;*pitch=n.pitch;*gate=n.length;return 1;
    }
    if(i>=16 || !cb_roll_notes[2*i])return 0;
    *step=i;*pitch=cb_roll_notes[2*i];*gate=cb_roll_notes[2*i+1];return 1;
}
/* K1 left/right: the next step with a note, the nearest pitch on it, round the bar.
 * K2 up/down: the nearest note above or below, then the nearest step; it stops at the top and bottom.
 * With nothing picked, the first note (the last for a turn left). Only the FM-1's pick moves:
 * SysEx 90 with the pitch tells the bridge, as SELECT does; the Rhythm moves on SEL (Go CR). */
static void cb_roll_move_one(int dx,int dy){
    unsigned cs=0,cp=0,cg=0;
    const unsigned have=cb_roll_detail_active(&cs,&cp,&cg);
    const unsigned count=cb_live_state && cb_poly_ready?cb_segment_count:16;
    unsigned found=0,bs=0,bp=0,bg=0,best=0;
    for(unsigned i=0;i<count;i++){
        unsigned s,p,g,score;
        if(!cb_roll_note(i,&s,&p,&g))continue;
        if(!have)score=(dx<0?15-s:s)*128+p;
        else if(dx){
            const unsigned far=dx>0?(s+16-cs)%16:(cs+16-s)%16;
            if(!far)continue;
            score=far*256+(p>cp?p-cp:cp-p);
        }else{
            if(dy>0?p<=cp:p>=cp)continue;
            score=(dy>0?p-cp:cp-p)*32+(s>cs?s-cs:cs-s);
        }
        if(!found || score<best){found=1;best=score;bs=s;bp=p;bg=g;}
    }
    if(!found)return;
    if(cb_detail_step!=bs || cb_detail_pitch!=bp){cb_detail_scan=0;cb_detail_vel=96;}
    cb_roll_selected=(uint8_t)bs;cb_detail_step=(uint8_t)bs;cb_detail_pitch=bp;cb_detail_gate=bg;
    cb_roll_nav=1;cb_nav_step=(uint8_t)bs;cb_nav_pitch=(uint8_t)bp;
    uint8_t msg[]={240,125,67,66,90,cb_slot_number,(uint8_t)bs,(uint8_t)bp,247};
    plat_sysex_send(msg,sizeof msg);
    cb_roll_dirty=1;
}
static void cb_roll_move(int dx,int dy){
    for(int i=0;i<(dx<0?-dx:dx) && i<16;i++)cb_roll_move_one(dx,0);
    for(int i=0;i<(dy<0?-dy:dy) && i<75;i++)cb_roll_move_one(0,dy);
}
static int hub_go_cr(unsigned step,unsigned pitch);   /* hub-layout.h: Go CR without the bridge */
static void cb_roll_jump_cr(void){
    unsigned step=0,pitch=0,gate=0;
    if(!cb_roll_detail_active(&step,&pitch,&gate))return;
    const int hub=hub_go_cr(step,pitch);
    if(hub){if(hub==1)cb_say("CR grid -> note");return;}
    /* Only the Circuit Rhythm's pad window moves (#504): the FM-1 keeps its
     * own page, base, zoom and selected note. The bridge restarts Buddy Grid
     * at the note's page and pitch. */
    uint8_t msg[]={240,125,67,66,91,cb_slot_number,(uint8_t)step,(uint8_t)pitch,247};
    plat_sysex_send(msg,sizeof msg);
    cb_say("CR grid -> note");
}
static int hp_gesture(unsigned v);   /* hub-parts.h: REC on Tracks 2-8 without the bridge */
static uint8_t cb_buddy_rec;         /* hub-parts.h: the Buddy Play part's record state (0, 1 armed, 2 waiting for a key, 3 recording) */
static void hp_key(unsigned slot,unsigned pitch,unsigned velocity,unsigned source);
static int hub_layout_gesture(unsigned v);   /* hub-layout.h: the kit's record modes without the bridge */
static int hub_transport_start(void);  /* deferred kit start, never a toggle */
static int hub_transport_play(void);   /* hub-transport.h: FM-1 Play leads the Rhythm's clock on the hub */
static void cb_gesture(unsigned v){
    if(v==2 && hub_transport_play())return;
    if((cb_page==CB_KIT || cb_page==CB_DRUM) && hub_layout_gesture(v))return;   /* on the hub, the dock view too */
    if(cb_page==CB_KIT && cb_direct_kit)return; /* read-only dock view */
    if(cb_page!=CB_KIT && cb_page!=CB_DRUM && hp_gesture(v))return;
    if(cb_page==CB_KIT || cb_page==CB_DRUM)v+=10;
    plat_midi_send(10u|(0xafu<<8)|(117u<<16)|(v<<24),TO_USB);
}
static int cb_assigned_resample(void){
    return cb_page==CB_RESAMPLE && track_focus<TRACK_LOCAL && track_kind[track_focus]==3 &&
        cb_slot_number==track_focus+2 && cb_slot_kind==3;
}
static unsigned cb_unison_insert;
static int cb_unison_available(void){
    return !wts_focus && !track_two_bass_armed &&
        ((cb_slot_number==1 && cb_slot_kind==2) || (!cb_slot_number && !cb_slot_kind));
}
static int cb_unison_view(void){
    return cb_page==CB_FX && cb_unison_insert && cb_unison_available();
}
static void cb_physical_control(unsigned cc,unsigned v){
    plat_midi_send(11u|(0xbeu<<8)|(cc<<16)|(v<<24),TO_USB);
}
static void cb_track_fx_edit(unsigned slot,unsigned cc,unsigned value){
    struct track_wts_patch *patch=&track_wts_patch[slot-1u];
    unsigned *field=cc==93?&patch->chorus:&patch->tone;
    if(*field==value)return;
    *field=value;cb_dirty=1;
    /* Scope the edit to its original project and lane, not the receiver's focus. */
    if(cb_project_id!=~0u){
        uint8_t m[]={240,125,67,66,82,cb_project_id>>7,cb_project_id&127u,slot,cc,value,247};
        plat_sysex_send(m,sizeof m);
    }
}
static int cb_track_fx_input(unsigned push,int k1,int k2){
    unsigned slot=cb_slot_number;
    if(!cb_track_fx && (push&(1u<<B_FX))){
        if(slot<2 && (cb_slot_kind==2 || (!slot && !cb_slot_kind &&
           cb_page!=CB_ORGAN && cb_page!=CB_BASS && cb_page!=CB_CHORD &&
           cb_page!=CB_FM && cb_page!=CB_FORMANT)))return 0; /* FM-1 OUT */
        if(cb_page==CB_DRUM && !slot && cb_slot_kind==1 && !cb_drum_track && cb_drum_revision){
            cb_track_fx=CB_KIT_FX;cb_kit_fx_reset();
        }else if(slot>=2 && slot<8 && wts_focus==slot-1u && track_kind[slot-2u]==2)cb_track_fx=slot;
        else if(cb_organ_view(cb_page) || (slot>=2 && cb_slot_kind==7))cb_track_fx=8;
        else cb_track_fx=1;
        app_redraw();
        return 1;
    }
    if(!cb_track_fx)return 0;
    if(push&((1u<<B_FX)|(1u<<B_SEQ)|(1u<<B_HOME))){
        cb_track_fx=0;app_redraw();return 1;
    }
    if(cb_track_fx==CB_KIT_FX){
        const int turn[4]={k1,k2,plat_enc(EN_K3),plat_enc(EN_K4)};
        for(unsigned i=0;i<4;i++)if(turn[i]){
            cb_kit_fx_edit[i]=cb_bound(cb_kit_fx_edit[i]+turn[i],127);
            cb_kit_fx_touched=1;cb_kit_fx_missing=0;cb_dirty=1;
        }
        if(push&(1u<<B_SEL)){
            cb_kit_fx_touched=1;
            if(kit_fx_audition(cb_kit_pack,cb_drum_slot,cb_start,
                              cb_kit_fx_edit[0],cb_kit_fx_edit[1],cb_kit_fx_edit[2],cb_kit_fx_edit[3])){
                cb_kit_fx_hit(96,cb_kit_fx_edit[0],cb_kit_fx_edit[1],cb_kit_fx_edit[2],cb_kit_fx_edit[3]);
            }else{cb_kit_fx_missing=1;cb_dirty=1;}
        }
        return 1;
    }
    if(cb_track_fx>=2 && cb_track_fx<8){
        if(slot!=cb_track_fx || wts_focus!=slot-1u || track_kind[slot-2u]!=2){
            cb_track_fx=0;app_redraw();return 1;
        }
        if(k1)cb_track_fx_edit(slot,93,cb_bound((int)cb_chorus+k1,3));
        if(push&(1u<<B_SEL))cb_track_fx_edit(slot,93,(cb_chorus+1u)%4u);
        if(k2)cb_track_fx_edit(slot,74,cb_bound((int)cb_tone+k2,127));
    }
    return 1;
}
static void cb_roll_event(unsigned key,unsigned value){
    if(key==100 && value==1){cb_roll_index=0;return;}
    if(key<32){
        if(key!=cb_roll_index){cb_roll_index=255;return;}
        cb_roll_pending[cb_roll_index++]=value;return;
    }
    if(key==101 && value==1 && cb_roll_index==32){
        cb_roll_index=255;
        for(unsigned i=0;i<32;i+=2){
            unsigned pitch=cb_roll_pending[i],gate=cb_roll_pending[i+1];
            if((pitch && (pitch<29 || pitch>103 || !gate || gate>96)) || (!pitch && gate))return;
        }
        if(memcmp(cb_roll_notes,cb_roll_pending,32)){memcpy(cb_roll_notes,cb_roll_pending,32);cb_roll_dirty=cb_phone_notes_dirty=1;}
        if(!cb_track_fx && !cb_roll_present && cb_page!=CB_RESAMPLE){cb_roll_present=1;cb_enter(CB_ROLL);}
        return;
    }
    if(key==103){
        cb_poly_ready=0;cb_detail_step=127;cb_live_state=cb_live_bar=cb_carry_gate=0;cb_roll_present=0;cb_roll_index=255;cb_roll_selected=cb_roll_cursor=127;
        cb_roll_nav=0;cb_nav_step=127;
        if(cb_page==CB_ROLL)cb_enter(cb_organ_view(cb_page)?CB_ORGAN:cb_bass_view(cb_page)?CB_BASS:cb_chord_view(cb_page)?CB_CHORD:cb_fm_view(cb_page)?CB_FM:cb_formant_view(cb_page)?CB_FORMANT:cb_resample_roll(cb_page)?CB_RESAMPLE:CB_SYNTH);
        return;
    }
    uint8_t *field=0;
    if(key==102 && (value<16 || value==127))field=&cb_roll_cursor;
    if(key==104 && value>=29 && value<=100)field=&cb_roll_base;
    if(key==105 && value<2)field=&cb_roll_page;
    if(key==107 && value<2)field=&cb_roll_pin;
    if(key==106 && (value<16 || value==127))field=&cb_roll_selected;
    if(field && *field!=value){*field=value;cb_roll_dirty=1;if(field==&cb_roll_base)cb_phone_notes_dirty=1;}
}
static void cb_take_waveform(void){
    unsigned frames=cb_take_count;
    if(!frames){memset(cb_take_peaks,64,sizeof cb_take_peaks);cb_take_peaks_revision=0;return;}
    if(cb_record || cb_take_peaks_revision==cb_revision)return;
    cb_take_peaks_revision=cb_revision;
    for(unsigned x=0;x<100;x++){
        unsigned start=x*frames/100,end=(x+1)*frames/100;
        int lo=*track_at(track_focus,start),hi=lo;
        for(unsigned i=start+1;i<end;i++){
            int s=*track_at(track_focus,i);if(s<lo)lo=s;if(s>hi)hi=s;
        }
        cb_take_peaks[2*x]=(uint8_t)((lo+32768)/512);
        cb_take_peaks[2*x+1]=(uint8_t)((hi+32768)/512);
    }
}
static void cb_use_take(void){
    unsigned frames=cb_take_count,bank=1-cb_bank;
    if(!frames||cb_record)return;
    cb_take_waveform();memcpy(cb_peaks,cb_take_peaks,sizeof cb_peaks);
    for(unsigned i=0;i<frames;i++)cb_samples[bank][i]=*track_at(track_focus,i);
    cb_bank=bank;cb_count=frames;cb_rate=22050;cb_choice=0;
    cb_copy(cb_loaded_title,sizeof cb_loaded_title,(const uint8_t*)"Resampled take",14);
    cb_enter(CB_WAVE);
}
#include "phone-display.h"
static void cb_bass_patch(void){
    struct bass_patch p=bass_lane[bass_slot].patch;
    if(bass_slot<6){uint8_t m[7+BASS_FIELDS]={240,125,67,66,73,bass_slot+2};
        bass_fields(&p,m+6);m[6+BASS_FIELDS]=247;plat_sysex_send(m,sizeof m);}
    cb_dirty=1;
}
static void cb_fm_patch(void){
    struct fm_patch p=fm_lane[fm_slot].patch;
    if(fm_slot<6){uint8_t m[]={240,125,67,66,84,fm_slot+2,p.ratio,p.depth,p.feedback,p.decay,247};
        plat_sysex_send(m,sizeof m);}
    cb_dirty=1;
}
static void cb_chord_patch(void){
    struct chord_patch p=chord_lane[chord_slot].patch;
    if(chord_slot<6){uint8_t m[]={240,125,67,66,95,chord_slot+2,p.quality,p.voicing,p.strum,p.tone,247};
        plat_sysex_send(m,sizeof m);}
    cb_dirty=1;
}
static void cb_edit_organ(unsigned stops,unsigned speed){
    if(stops==organ_registration[organ_slot] && speed==organ_speed[organ_slot])return;
    organ_settings(organ_slot,stops,speed);cb_dirty=cb_roll_dirty=1;
    if(organ_slot<ORGAN_LOCAL){
        uint8_t m[]={240,125,67,66,97,organ_slot+2,stops,speed,247};plat_sysex_send(m,sizeof m);
    }
}
/* Observe the existing transport stream without changing routing or tempo.
 * Idle clock never starts Play. After a silent lost bridge, stop showing
 * stale playback even if the FM-1 itself remains connected to USB. */
static unsigned cb_led_transport;
/* Notes sounding from the Rhythm's streams, by pitch 29..103: one bit per MIDI channel.
 * The keys light for these as well as for the ones held. */
static uint16_t cb_led_notes[75];
static void cb_led_note(unsigned channel,unsigned note,unsigned on){
    if(note<29 || note>103)return;
    if(on)cb_led_notes[note-29]|=(uint16_t)(1u<<channel);else cb_led_notes[note-29]&=(uint16_t)~(1u<<channel);
}
static uint32_t cb_led_sounding_keys(void){
    uint32_t keys=0;
    for(unsigned k=0;k<27;k++){
        unsigned pitch=29+cb_octave*12+k;
        if(pitch<=103 && cb_led_notes[pitch-29])keys|=1u<<k;
    }
    return keys;
}
static void vz_clock(unsigned status);   /* visualizer-panel.h */
static int vz_input(uint32_t buttons,uint32_t push,unsigned overlay);
static uint32_t cb_led_last_transport;
static void cb_led_realtime(unsigned status){
    if(status==250 || status==251)cb_led_transport=1;
    else if(status==252){cb_led_transport=0;memset(cb_led_notes,0,sizeof cb_led_notes);}
    if(status==248 || status==250 || status==251)cb_led_last_transport=plat_ms();
}
static enum cb_panel_record cb_record_lamp(void){
    if(cb_track_two_bass_panel() && !hp_hub_connected())return CB_REC_OFF;
    if(cb_record)return CB_REC_ACTIVE;
    if(cb_page==CB_BUDDY_PLAY)
        return cb_buddy_rec==3 && cb_led_transport?CB_REC_ACTIVE:cb_buddy_rec?CB_REC_ARMED:CB_REC_OFF;
    if(cb_slot_number>=2 && cb_slot_number<8 && cb_record_tracks[cb_slot_number-2].reported){
        unsigned state=cb_record_tracks[cb_slot_number-2].state;
        return state==3?CB_REC_ACTIVE:state?CB_REC_ARMED:CB_REC_OFF;
    }
    if(cb_page==CB_ROLL || (cb_slot_number==1 && cb_slot_kind==2)){
        if(cb_live_state==3 && cb_led_transport)return CB_REC_ACTIVE;
        if(cb_live_state==1 || cb_live_state==2)return CB_REC_ARMED;
    }
    if((cb_page==CB_KIT || cb_page==CB_DRUM || (!cb_slot_number && cb_slot_kind==1)) && (cb_kit_flags&1u))
        return (cb_led_transport && (cb_kit_flags&8u) && !(cb_kit_flags&2u))?CB_REC_ACTIVE:CB_REC_ARMED;
    return CB_REC_OFF;
}
static void cb_update_panel_leds(void){
    static uint32_t old_modes=~0u,old_keys;
    const uint32_t lit_keys=cb_held|cb_led_sounding_keys();
    static unsigned old_playing;
    static enum cb_panel_record old_record;
    if(cb_led_transport && plat_ms()-cb_led_last_transport>=2000u)cb_led_transport=0;
    uint32_t modes=phone_enabled ? 1u<<B_GLO : 0;
    if(mixer_open)modes|=1u<<B_GLO;
    else if(vz_is_open())modes|=1u<<B_LFO;   /* the Visualizer is the mode now */
    else if(cb_track_fx)modes|=1u<<B_FX;
    else switch(cb_page){
    case CB_FX: modes|=1u<<B_FX;break;
    case CB_ROLL:case CB_KIT: modes|=1u<<B_SEQ;break;
    case CB_PACKS:case CB_FILES:case CB_WAVE:case CB_SLICE:
    case CB_OVERVIEW:case CB_DRUM:case CB_RESAMPLE: modes|=1u<<B_EDIT;break;
    default: modes|=1u<<B_HOME;break;
    }
    if(cb_arp_led())modes|=1u<<B_ARP;
    if(wts_drag_held)modes|=1u<<B_LFO;   /* Tape Drag is bending the WTS notes */
    enum cb_panel_record record=cb_record_lamp();
    if(modes==old_modes && lit_keys==old_keys && cb_led_transport==old_playing && record==old_record)return;
    old_modes=modes;old_keys=lit_keys;old_playing=cb_led_transport;old_record=record;
    cb_panel_leds(modes,lit_keys,cb_led_transport,record);
}
static uint8_t cb_module_view;
static void modules_reply(const uint8_t *p,unsigned n);
/* Actual pitches sent by the panel keys, retained across octave or route changes. */
static uint8_t panel_sent[27];
#include "direct-rhythm.h"
#include "hub-engines.h"
#include "hub-formant.h"
#include "hub-controls.h"
#include "hub-parts.h"
#include "rhythm-modules.h"
#include "buddy-play-direct.h"
#include "buddy-play-knob-file.h"
#include "resample-card-save.h"
#include "hub-parts-file.h"
#include "hub-library.h"
#include "hub-layout.h"
#include "hub-transport.h"
static void dock_diag_snapshot(void){
    dock_diag_state(0,DD_LINK,direct.host,direct.connected,direct.raw);
    dock_diag_state(1,DD_PROJECT,direct.have_pack?direct.pack:255,
                    direct.known_project?direct.project:255,direct.beacon);
    dock_diag_state(2,DD_BUDDY,direct.bp_mask,direct.bp_choice,
                    direct.bp_ready | (direct.bp_auto<<2));
    dock_diag_state(3,DD_FILE,direct.job,
                    direct.file_open | (direct.ack<<1) | (direct.started<<2) | (direct.close_pending<<3),
                    direct.explicit_stop | (direct.transport_wait<<1));
}


/* Additive logical Buddy Play snapshot, same values as the FM-1 rings and
   native voice allocator. Every payload fits one logical display fragment. */
static unsigned pl_buddy_key(void){
    return (direct.bp_choice<BP_NAMES?direct.bp_choice:127u)|((direct.bp_ready==2?1u:0u)<<7);
}
static const char *pl_buddy_title(void){return direct.bp_ready==2?bp_name():"Buddy Play";}
static void pl_buddy_payload(uint8_t *p,unsigned rev){
    pl_u14(p,rev);
    p[2]=(uint8_t)(direct.bp_choice<BP_NAMES?direct.bp_choice:127u);
    p[3]=(uint8_t)(cb_knob_page<BP_PAGES?cb_knob_page:0);
    p[4]=bp_focus;
    unsigned flags=bp_preset_flags();
    p[5]=(uint8_t)((direct.bp_ready==2?1u:0u)|((flags&BP_LOOP)?2u:0u)|((flags&BP_MONO)?4u:0u));
    p[6]=(uint8_t)(direct.have_pack?direct.pack:127u);
    p[7]=bp_pitch_range;pl_u14(p+8,bp_mod_ms);pl_u14(p+10,direct.bp_mask);
    memcpy(p+12,bp_knob,BPK_COUNT);
    for(unsigned i=0;i<8;i++){
        unsigned selected=direct.bp_mask&(1u<<i),pitch=bp_voice[i].pitch;
        unsigned phase=selected?(bp_voice[i].key?2u:bp_env[i].phase==BPV_TAIL?3u:1u):0u;
        if(phase>=2 && (pitch<29 || pitch>103))phase=1;
        p[32+i]=(uint8_t)phase;
        p[40+i]=(uint8_t)(phase>=2?pitch:0);
    }
}

static void cb_silence_voices(void){
    memset(cb_led_notes,0,sizeof cb_led_notes);
    kit_panic();
    synth_arp_release(0);
    synth_arp_release(1);
    fm_release(3);
    organ_silence(3);
    chord_release(3);
    memset(chord_voices,0,sizeof chord_voices);
    chord_active_count=0;
    memset(track_wts,0,sizeof track_wts);
    for(unsigned i=0;i<7;i++)track_clips[i].playing=0;
    bass_release(7);
    for(unsigned p=0;p<75;p++)cb_seq_velocity[p]=cb_slot_voices[p]=0;
}
static void cb_poll_inputs(void){
    cb_record_check_usb();
    unsigned lost=plat_usb_lost();
    if(lost && cb_module_view)modules_link_lost();
    direct_poll_link(lost);
    if(lost){
        cb_clear_record_tracks();
        cb_led_transport=0;
        mixer_remote_mask=0;mixer_dirty=1;
        cb_split_keyboard=0;
        usb_logical=usb_header=usb_view.hello=0;
        synth_arp_release(1);
        bass_release(6);chord_release(2);fm_release(2);organ_silence(2);bass_clock_seen=0;
        for(unsigned i=0;i<6;i++)memset(&track_wts[i],0,sizeof track_wts[i]);
        for(unsigned pitch=0;pitch<75;pitch++)cb_seq_velocity[pitch]=cb_slot_voices[pitch]=0;
        memset(cb_led_notes,0,sizeof cb_led_notes);
    }
    uint32_t packet,from;
    unsigned budget=128;
    for(unsigned i=0;i<32 && direct_next(&packet,&from,&budget);i++){
        if(phone_request(packet,from))continue;
        unsigned status=(packet>>8)&255,note=(packet>>16)&127,velocity=(packet>>24)&127;
        if((status&0xf0)==0xb0 && note==123){cb_silence_voices();if(from==TO_USB)hub_panic();continue;}
        {   /* the melodic streams (Buddy tracks 2..8, synth slots, primary WTS): light their keys */
            unsigned ch=status&15,kd=status&240;
            if(status<240 && ch>=2 && ch!=13 && (kd==144 || kd==128))cb_led_note(ch,note,kd==144 && velocity);
            else if(status<240 && kd==176 && (note==120 || note==123))
                for(unsigned p=0;p<75;p++)cb_led_notes[p]&=(uint16_t)~(1u<<ch);
        }
        if(status>=248 && from==TO_USB && hub_transport_in(status))continue;
        if(status>=248){cb_led_realtime(status);bass_clock(status);vz_clock(status);hp_clock(status);hub_layout_clock(status);continue;}
        /* Legacy channel 15 carries the primary WTS stream, not Track 8. */
        if(track_two_bass_armed && status<240 && (status&15)==14)continue;
        if(((status&15)>=8 && (status&15)<=12) || (status&15)==15){
            if(((status&240)==144 || (status&240)==128) && note>=29 && note<=103){
                unsigned slot=(status&15)==15?5:(status&15)-8;
                if(track_kind[slot]==7)organ_key(slot,note,(status&240)==144?velocity:0,2);
                else if(track_kind[slot]==6)fm_note(slot,note,(status&240)==144?velocity:0,2);
                else if(track_kind[slot]==5 || (cb_rack_bridge && cb_rack[(slot+2)*3]==5))chord_note(slot,note,(status&240)==144?velocity:0,2);
                else bass_note(slot,note,(status&240)==144?velocity:0,2);
                continue;
            }
        }
        if(status==0xbe && (note==22||note==93||note==74)){
            if(note==22){track_wts_patch[0].scan=velocity;cb_scan_dirty=1;}
            if(note==93)track_wts_patch[0].chorus=cb_bound(velocity,3);
            if(note==74)track_wts_patch[0].tone=velocity;
            if(cb_page==CB_FX)cb_dirty=1;
            continue;
        }
        if(status==0x9d && velocity && !cb_record && cb_take_count){cb_trigger_take(note);continue;}
        if(status==0xad){cb_roll_event(note,velocity);continue;}
        unsigned channel=status&15,kind=status&240;
        if(note>=29 && note<=103 && (channel==14 || (channel>=2 && channel<=7 && track_kind[channel-2]==2))){
            unsigned lane=channel==14?0:channel-1;
            if(kind==160){wts_next_pitch[lane]=note;wts_next_scan[lane]=velocity+1;continue;}
            if(kind==144 && velocity){
                wts_hit_scan[lane][note-29]=wts_next_pitch[lane]==note?wts_next_scan[lane]:0;
                wts_next_pitch[lane]=0;
            }
        }
        if(channel>=2 && channel<=7 && (kind==144 || kind==128) && note>=29 && note<=103){
            if(track_kind[channel-2]==3){
                if(kind==144 && velocity && !(track_capture && track_focus==channel-2))track_trigger(channel-2,note,velocity);
                continue;
            }
            track_wts[channel-2].voices[note-29].velocity=kind==144?velocity:0;
            unsigned bit=1u<<channel;
            if(kind==144 && velocity)cb_slot_voices[note-29]|=bit;else cb_slot_voices[note-29]&=~bit;
            continue;
        }
        if((status==0x9e||status==0x8e) && note>=29 && note<=103)
            cb_seq_velocity[note-29]=status==0x9e?velocity:0;
        else if(status==0xbe && note==120)
            for(unsigned p=0;p<75;p++)cb_seq_velocity[p]=0;
        if(kind==176 && note==22){
            if(cb_organ_view(cb_page))cb_edit_organ(organ_registration[organ_slot],velocity);
            else cb_set_scan(velocity);
        }
    }
    synth_arp_update();
}
static void cb_panel_synth_keys(uint32_t keys){
    if(t2_capture_active){
        track_two_bass_check_usb();
        if(!cb_track_two_capture_focus())track_two_capture_cancel();
    }
    const uint32_t previously_held=cb_held;
    cb_held=keys;
    track_two_blocked_keys&=keys;
    static uint8_t key_slot[27],key_kind[27],key_pitch[27];
    unsigned slot=0,kind=0;
    switch(cb_sample_mode){
    case CB_VOICE_SYNTH:slot=wts_focus+1;kind=2;break;
    case CB_VOICE_CHORD:slot=chord_slot+2;kind=5;break;
    case CB_VOICE_FM:slot=fm_slot+2;kind=6;break;
    case CB_VOICE_ORGAN:slot=organ_slot+2;kind=7;break;
    case CB_VOICE_HOSTED:if(!direct.connected && synth_arp_assigned(cb_slot_number,8)){slot=cb_slot_number;kind=8;}break;
    }
    const unsigned primary=slot==1 && kind==2;
    const unsigned queued_panel=direct.connected && direct.parts_parked==PARTS_QUEUED &&
        hub_focus && cb_slot_number==hub_focus;
    if(primary && track_two_bass_armed){slot=TRACK_TWO_PANEL_SLOT;kind=4;}
    for(unsigned k=0;k<27;k++){
        const unsigned mask=1u<<k;
        if(queued_panel && (keys&mask) && key_slot[k])continue;   /* hold old note, do not retrigger */
        unsigned target=!queued_panel && (keys&mask) && !(primary && (track_two_blocked_keys&mask))?slot:0,pitch=29+cb_octave*12+k;
        if(target==key_slot[k] && (!target || (kind==key_kind[k] && (kind!=2 || key_pitch[k]==pitch))))continue;
        if(key_slot[k]==TRACK_TWO_PANEL_SLOT){
            bass_note(BASS_TRACK_TWO_SLOT,key_pitch[k],0,TRACK_TWO_PANEL_OWNER);
            if(!(keys&mask))track_two_capture_edge(k,key_pitch[k],0);
            if(direct.connected)hp_key(1,key_pitch[k],0,HF_SRC_PANEL+k);
        }
        else if(key_slot[k])synth_arp_key(key_slot[k],key_kind[k],key_pitch[k],0,0);
        const unsigned velocity=cb_velocity[k]?cb_velocity[k]:96;
        if(target==TRACK_TWO_PANEL_SLOT){
            bass_note(BASS_TRACK_TWO_SLOT,pitch,velocity,TRACK_TWO_PANEL_OWNER);
            if(!(previously_held&mask)){track_two_capture_edge(k,pitch,velocity);if(direct.connected)hp_key(1,pitch,velocity,HF_SRC_PANEL+k);}
        }
        else if(target)synth_arp_key(target,kind,pitch,velocity,0);
        key_slot[k]=target;key_kind[k]=kind;key_pitch[k]=pitch;
        if(kind==6)cb_dirty=1;
    }
}
static int cb_live_packs_input(uint32_t buttons,uint32_t push,int sel);
static int cb_live_modules_input(uint32_t buttons,uint32_t push,int sel);
/* Tape Drag (wts-tape-drag.h): on the WTS page, an LFO press that finds an FM-1 key holding a note
 * on the focused WTS lane belongs to the drag until LFO is released, so it never opens the Visualizer.
 * Leaving the page, or opening the Mixer, Settings, ARP or Track FX, lets the notes glide back. */
static int cb_wts_drag_input(uint32_t buttons,uint32_t push){
    static uint8_t owned;
    const unsigned lfo=1u<<B_LFO;
    const unsigned page=cb_page==CB_SYNTH && cb_sample_mode==CB_VOICE_SYNTH && !cb_track_two_bass_panel() &&
        !mixer_open && !vz_is_open() && !cb_arp_is_open() && !t2_pick_phase && !cb_track_fx;
    if(!(buttons&lfo))owned=0;
    else if((push&lfo) && page && wts_drag_lane_keyed(wts_focus)){owned=1;wts_drag_lane=(uint8_t)wts_focus;}
    wts_drag_held=owned && page && wts_drag_lane==wts_focus;
    return owned;
}
static int cb_song_controls(uint32_t buttons,uint32_t push,int sel,int k1,int k2);
static void cb_input(void){
    static uint32_t previous;
    uint32_t buttons=plat_buttons(),push=buttons & ~previous; previous=buttons;
    int sel=plat_enc(EN_SELECT), k2=plat_enc(EN_K2),k1=plat_enc(EN_K1);
    /* Consume Songs/naming gestures before page shortcuts, but keep scanning
     * keys and servicing USB so held notes can still be released. */
    const int browsing=sb_input(buttons,push,sel,k1,k2);
    const int naming=!browsing && cb_song_controls(buttons,push,sel,k1,k2);
    if(naming || browsing)buttons=push=0;
    if(push&((1u<<B_HOME)|(1u<<B_FX)|(1u<<B_SEQ)))direct_leave_preview();
    const uint32_t drag_lfo=cb_wts_drag_input(buttons,push)?1u<<B_LFO:0u;
    t2_pick_tick();
    const int modal_input=naming || browsing || cb_live_modules_input(buttons,push,sel) || cb_live_packs_input(buttons,push,sel);
    if(modal_input){sel=k1=k2=0;push=0;}
    const unsigned was_track_two_panel=cb_track_two_bass_panel();
    unsigned overlay=mixer_open;
    mixer_glo_input(buttons,push);
    if(mixer_open){mixer_adjust(sel,k1,k2);sel=k1=k2=0;}
    if(vz_is_open())sel=k1=k2=0;   /* the page under the Visualizer keeps its values */
    if(cb_page==CB_FORMANT && !overlay && !mixer_open && !vz_is_open() &&
       !t2_pick_phase && !cb_arp_is_open() && !(push&(1u<<B_ARP))){
        formant_input(sel,k1,k2,!!(push&(1u<<B_SEL)));   /* four knob pages: firmware/formant-panel.h */
        push&=~(1u<<B_SEL);
    }
    if(!modal_input && cb_page==CB_BUDDY_PLAY && !overlay && !mixer_open && !vz_is_open() && !t2_pick_phase && !cb_arp_is_open()){
        /* Five knob pages (firmware/buddy-play-knobs.h): SELECT turns, K1-K4 edit. */
        const int turn[4]={k1,k2,plat_enc(EN_K3),plat_enc(EN_K4)};
        unsigned page=cb_knob_page<BP_PAGES?cb_knob_page:0;
        if(sel){page=cb_knob_page=(unsigned)cb_bound((int)page+sel,BP_PAGES-1);bp_focus=bp_page_knobs[page][0];cb_dirty=1;}
        for(unsigned i=0;i<4;i++)if(turn[i]){bp_knob_turn(bp_page_knobs[page][i],turn[i]);cb_dirty=1;}
        /* SAVE keeps this project's knobs on the Rhythm card (firmware/buddy-play-knob-file.h);
           with a recorded Buddy Play part, the parts too, as one Buddy SAVE (hub-parts-file.h). */
        if(push&(1u<<B_SAVE)){
            struct hp_part *part=hp_buddy(0);
            if(bp_sounding() || bp_tails())direct_status("Release keys to save");
            else if(part && part->count)hpf_join_save(direct.pack,direct.project);
            else bp_store_save();
            cb_dirty=1;
        }
        sel=k1=k2=0;
    }
    touch_poll();uint32_t keys=touch_keys();
    hf_retired_keys&=keys; /* a held key must not reattack Formant on a new view or link after route retirement */
    /* Naming owns the input surface. Retire sounding local touch keys through
     * the normal release paths and quarantine every press seen during naming
     * until that physical key rises, even after confirm or cancel. USB polling
     * and other pads' normal input ownership are unchanged. */
    static uint32_t naming_keys;
    naming_keys&=keys;
    if(naming)naming_keys=keys;
    keys&=~naming_keys;
    for(unsigned k=0;k<27;k++)if(keys&(1u<<k))cb_velocity[k]=touch_vel(k);
    int preset=plat_enc(EN_PRESET);
    unsigned panel_input=!mixer_open && !vz_is_open() && !t2_pick_phase && !modal_input && !cb_track_fx && !cb_arp_is_open();
    if(preset && panel_input && cb_page==CB_ROLL && hp_roll_slot()){
        hp_length(hub_focus,preset);preset=0;
    }
    bp_input(preset,keys,panel_input);
    cb_panel_synth_keys(keys);
    static uint8_t bass_key_slot[27],bass_key_pitch[27];
    const unsigned queued_panel=direct.connected && direct.parts_parked==PARTS_QUEUED &&
        hub_focus && cb_slot_number==hub_focus;
    for(unsigned k=0;k<27;k++){
        if(queued_panel && (keys&(1u<<k)) && bass_key_slot[k])continue;
        unsigned now=!queued_panel && cb_bass_view(cb_page) && (keys&(1u<<k))?bass_slot+1:0;
        if(bass_key_slot[k]!=now){
            if(bass_key_slot[k])bass_note(bass_key_slot[k]-1,bass_key_pitch[k],0,1);
            if(now){bass_key_pitch[k]=29+cb_octave*12+k;bass_note(now-1,bass_key_pitch[k],cb_velocity[k]?cb_velocity[k]:96,1);}
            bass_key_slot[k]=now;
        }
    }
    for(unsigned k=0;k<27;k++){
        unsigned down=(cb_page==CB_FORMANT || cb_page==CB_ORGAN || cb_page==CB_BASS || cb_page==CB_CHORD || cb_page==CB_FM || cb_page==CB_SYNTH || cb_page==CB_FX || cb_page==CB_ROLL || (cb_page==CB_RESAMPLE && !cb_record)) && (keys&(1u<<k));
        if(cb_sample_mode==CB_VOICE_SYNTH && wts_focus==0 &&
           (track_two_bass_armed || (track_two_blocked_keys&(1u<<k))))down=0;
        if(queued_panel && !panel_sent[k])down=0;
        if(down && !panel_sent[k]){
            if(cb_page==CB_SYNTH || cb_page==CB_FX || cb_page==CB_ROLL)wts_hit_scan[wts_focus][cb_octave*12+k]=0;
            panel_sent[k]=(uint8_t)(29+cb_octave*12+k);
            unsigned vel=cb_velocity[k]?cb_velocity[k]:1;
            plat_midi_send(9u|(0x9eu<<8)|((unsigned)panel_sent[k]<<16)|(vel<<24),TO_USB);
            hp_key(cb_slot_number,panel_sent[k],vel,HF_SRC_PANEL+k);
            /* On the hub the Rhythm's Formant plays the FM-1 keys on Track 8, as the bridge routes them. */
            if(cb_formant_view(cb_page) && hub_formant_owns() && !(hf_retired_keys&(1u<<k))){hf_live_key(HF_SRC_PANEL+k,panel_sent[k],vel);hf_keys|=1u<<k;}
        }else if(!down && panel_sent[k]){
            plat_midi_send(8u|(0x8eu<<8)|((unsigned)panel_sent[k]<<16),TO_USB);
            hp_key(cb_slot_number,panel_sent[k],0,HF_SRC_PANEL+k);
            if(hf_keys&(1u<<k)){hf_live_key(HF_SRC_PANEL+k,panel_sent[k],0);hf_keys&=~(1u<<k);}
            panel_sent[k]=0;
        }
    }
    static unsigned transport_used,transport_scope,rec_blocked;
    if(modal_input){transport_scope=transport_used=0;cb_poll_inputs();return;}
    unsigned bass_rec_block=cb_track_two_bass_panel() && !direct.connected;
    if((bass_rec_block || t2_pick_phase) && (buttons&(1u<<B_REC)))rec_blocked=1;
    unsigned rec=bass_rec_block||rec_blocked?0:1u<<B_REC;
    if(!(buttons&(1u<<B_REC)))rec_blocked=0;
    unsigned play=1u<<B_PLAY, pair=rec|play;
    if(direct.swap_active && cb_page==CB_FILES && (buttons&play))transport_used=1; /* preview release never starts transport */
    unsigned assigned_sample=cb_assigned_resample();
    unsigned scope=mixer_open==CB_OVERLAY_MIXER || cb_page==CB_ORGAN || cb_page==CB_BASS ||
        cb_page==CB_SYNTH || cb_page==CB_ROLL || cb_page==CB_KIT || cb_page==CB_DRUM ||
        cb_page==CB_CHORD || cb_page==CB_FM || cb_page==CB_FORMANT || cb_page==CB_BUDDY_PLAY || assigned_sample;
    if(cb_page==CB_DRUM && !mixer_open && (buttons&pair)==play && (k1 || k2))
        transport_used=1; /* PLAY is the trim editor's fine-adjust modifier. */
    if(scope && rec && (buttons&pair)==pair && !transport_used){cb_gesture(3);transport_used=1;}
    /* Hold REC alone 0.6 s on a synth track (WTS 2 or an assigned lane): undo its last take (gesture 6, docs/FM1_PANEL_CONTROLS.md). */
    static uint32_t rec_since;
    unsigned lane=cb_page==CB_BASS || cb_page==CB_ORGAN || cb_page==CB_CHORD || cb_page==CB_FM ||
        cb_page==CB_FORMANT || cb_page==CB_BUDDY_PLAY || assigned_sample ||
        (mixer_open==CB_OVERLAY_MIXER && cb_slot_number>=2 && cb_slot_kind!=1) ||
        (cb_page==CB_ROLL && cb_slot_number>=1 && cb_slot_kind!=1) || (cb_page==CB_SYNTH && cb_slot_number>=1 && cb_slot_kind==2);
    if(lane && rec && buttons==rec && !transport_used){
        if(!(transport_scope&rec))rec_since=plat_ms();
        else if(plat_ms()-rec_since>=600){cb_gesture(6);transport_used=1;}
    }
    if(scope && !transport_used && transport_scope){
        if((transport_scope&rec) && !(buttons&rec))cb_gesture(1);
        if((transport_scope&play) && !(buttons&play))cb_gesture(2);
    }
    if(!(buttons&pair))transport_used=0;
    transport_scope=scope?(buttons&pair):0;
    if(vz_input(buttons&~drag_lfo,push&~drag_lfo,overlay||mixer_open)){cb_poll_inputs();return;}
    if(t2_pick_phase && !mixer_open && !vz_is_open()){
        t2_pick_input(push,sel);cb_poll_inputs();return;
    }
    if(cb_arp_input(push,sel) || mixer_open || cb_track_fx_input(push,k1,k2)){cb_poll_inputs();return;}
    static unsigned host_press,host_switched;
    static uint32_t host_since;
    unsigned capture=cb_page==CB_RESAMPLE && !assigned_sample && (push&rec);
    if(buttons==(1u<<B_ENV)){
        if(!host_press){host_press=1;host_since=plat_ms();}
        if(!host_switched && plat_ms()-host_since>=1200){
            host_switched=1;
            int enable=plat_usb_host_state()==USBH_OFF;
            plat_usb_host(enable);
            phone_notice_until=plat_ms()+1400u;
            cb_notice=enable?"USB host mode":"USB device mode";
            cb_dirty=1;
        }
    }else{
        /* A short ENV tap (released before the 1.2 s host switch) steps FM Decay on the FM page. */
        if(host_press && !host_switched && assigned_sample)capture=1;
        if(host_press && !host_switched && cb_page==CB_FM){
            struct fm_patch *f=&fm_lane[fm_slot].patch;static const uint8_t steps[5]={0,32,64,95,127};
            unsigned i=0;while(i<5 && steps[i]<=f->decay)i++;f->decay=steps[i%5];cb_fm_patch();
        }
        host_press=host_switched=0;
    }
    if((rs_picking() || rs_busy()) && rs_input(push,sel)){cb_poll_inputs();return;}

    static uint32_t last_back_ms,hold_reset_btn,hold_reset_since;
    static uint8_t back_armed,hold_reset_done;
    if(push&~(1u<<B_SEQ))back_armed=0;
    uint32_t reset_eligible=0;
    if(buttons==(1u<<B_FX) && cb_page==CB_FX && !cb_unison_view())reset_eligible=buttons;
    else if(buttons==(1u<<B_HOME) && cb_page==CB_SYNTH)reset_eligible=buttons;
    else if(buttons==(1u<<B_SEL) && cb_page==CB_ORGAN)reset_eligible=buttons;
    if(reset_eligible){
        if(hold_reset_btn!=reset_eligible){hold_reset_btn=reset_eligible;hold_reset_since=plat_ms();hold_reset_done=0;}
        else if(!hold_reset_done && plat_ms()-hold_reset_since>=700u){
            hold_reset_done=1;
            if(reset_eligible==(1u<<B_FX)){
                cb_chorus=1;cb_tone=70;
                cb_physical_control(93,cb_chorus);cb_physical_control(74,cb_tone);
                cb_notice="FX reset";
            }else if(reset_eligible==(1u<<B_HOME)){
                cb_set_scan(32);cb_physical_control(22,cb_scan);
                cb_notice="Scan reset";
            }else if(reset_eligible==(1u<<B_SEL)){
                organ_reset(organ_slot);
                cb_edit_organ(organ_registration[organ_slot],organ_speed[organ_slot]);
                cb_notice="Organ reset";
            }
            phone_notice_until=plat_ms()+1000u;cb_dirty=1;
        }
    }else{hold_reset_btn=0;hold_reset_done=0;}

    if(cb_page==CB_DRUM && (direct.connected || cb_direct_view==2) && (push&((1u<<B_SEL)|(1u<<B_EDIT)))){
        if(direct.connected)direct_swap_open();else direct_status("Direct waveform preview");cb_poll_inputs();return;
    }
    if(push&(1u<<B_HOME))cb_enter(CB_SYNTH);
    else if(push&(1u<<B_FX)){if(cb_page!=CB_FX)cb_unison_insert=0;cb_enter(CB_FX);}
    else if((push&(1u<<B_EDIT)) && cb_page==CB_ROLL){
        cb_roll_zoom=(cb_roll_zoom+1)%3;
        cb_roll_labels=0;cb_roll_dirty=1;
    }
    else if((push&(1u<<B_EDIT)) && cb_page==CB_DRUM && cb_editor_cap){
        panel_pack_name[0]=0;cb_pack=cb_kit_pack;cb_file_index=0;cb_replacing=1;cb_request(CB_FILE_LIST);
    }
    else if(push&(1u<<B_EDIT)){cb_replacing=0;cb_region_browser=cb_page==CB_RESAMPLE;cb_request(CB_PACK_LIST);}
    else if(push&(1u<<B_SEQ)){
        uint32_t now=plat_ms();
        /* Cancelling a request or modal is not the first tap of Go Home. */
        unsigned cancelling=(cb_page==CB_DRUM && cb_editor_cap && cb_dest_mode) ||
            (cb_page==CB_FILES && (cb_replacing || (cb_loading && cb_kind>=CB_LOAD)));
        if(!cancelling && back_armed && now-last_back_ms<=350u){
            back_armed=0;cb_dest_mode=0;cb_replacing=0;cb_enter(CB_SYNTH);
        }else{
            back_armed=!cancelling;last_back_ms=now;
            if(cb_page==CB_DRUM && cb_editor_cap && cb_dest_mode){if(cb_dest_mode==1)cb_dest_mode=0;cb_dirty=1;}
            else if(cb_page==CB_FILES && cb_replacing){if(direct.connected || direct.swap_active)direct_swap_back();else{cb_replacing=0;cb_enter(CB_DRUM);if(cb_editor_cap)cb_request(CB_EDITOR_AUDIO);}}
            else if(cb_page==CB_FILES && cb_loading && cb_kind>=CB_LOAD)cb_enter(CB_FILES);
            else if(cb_page==CB_FILES)cb_request(CB_PACK_LIST);
            else if(cb_page==CB_WAVE||cb_page==CB_OVERVIEW){
                if(cb_have_files)cb_enter(CB_FILES);else cb_request(CB_FILE_LIST);
            }
            else if(cb_page==CB_SLICE||cb_page==CB_RESAMPLE)cb_enter(CB_WAVE);
            else cb_enter(CB_SYNTH);
        }
    }else if(push&(1u<<B_SEL)){
        if(cb_track_two_bass_panel()){
            bass_lane[BASS_TRACK_TWO_SLOT].patch.poly^=1;
            cb_dirty=1;
        }else if(cb_page==CB_ROLL && cb_detail_step<16 && cb_detail_scan && !cb_organ_view(cb_page))cb_hit_scan(0);
        else if(cb_page==CB_ROLL && cb_roll_detail_active(0,0,0))cb_roll_jump_cr();
        else if(cb_page==CB_SLOT){
            if(direct.connected)hub_choose();   /* the hub: no bridge to answer SysEx 66 */
            else{uint8_t reply[]={240,125,67,66,66,cb_slot_number,cb_slot_kind,247};plat_sysex_send(reply,sizeof reply);}
        }else if(cb_page==CB_KIT){if(!cb_direct_kit){uint8_t q[]={240,125,67,66,60,cb_kit_hit,247};plat_sysex_send(q,sizeof q);}}
        else if(cb_page==CB_BASS){bass_lane[bass_slot].patch.poly^=1;cb_bass_patch();}
        else if(cb_page==CB_FM){struct fm_patch *f=&fm_lane[fm_slot].patch;static const uint8_t steps[5]={0,32,64,95,127};
            unsigned i=0;while(i<5 && steps[i]<=f->feedback)i++;f->feedback=steps[i%5];cb_fm_patch();}
        else if(cb_page==CB_CHORD){struct chord_patch *c=&chord_lane[chord_slot].patch;c->strum=(c->strum+1)%CHORD_STRUMS;cb_chord_patch();}
        else if(cb_page==CB_SYNTH){cb_engine_pick=0;cb_enter(CB_ENGINES);}
        else if(cb_page==CB_DRUM && cb_editor_cap){
            if(cb_dest_mode==1){
                unsigned a=cb_editor_loop?cb_loop_in:cb_trim_in,b=cb_editor_loop?cb_loop_out:cb_trim_out;
                uint8_t q[]={240,125,67,66,69,cb_token&127,cb_token>>7,cb_kit_pack,cb_drum_track,
                    cb_drum_slot,cb_destination,a&127,a>>7,b&127,b>>7,247};
                if(plat_sysex_send(q,sizeof q)>=0)cb_dest_mode=2;
            }else if(!cb_dest_mode){cb_editor_loop^=1;cb_crop_status[0]=0;}
            cb_dirty=1;
        }
        else if(cb_page==CB_DRUM){
            panel_pack_name[0]=0;cb_pack=cb_kit_pack;cb_file_index=0;cb_replacing=1;cb_request(CB_FILE_LIST);
        }
        else if(cb_page==CB_ENGINES){
            if(cb_engine_pick==5){organ_slot=ORGAN_LOCAL;cb_enter(CB_ORGAN);}
            else if(cb_engine_pick==6){fm_slot=6;cb_enter(CB_FM);}
            else if(cb_engine_pick==4){chord_slot=6;cb_enter(CB_CHORD);}
            else if(cb_engine_pick==3){bass_slot=BASS_LOCAL_SLOT;cb_enter(CB_BASS);}
            else if(cb_engine_pick==2)cb_enter(CB_RESAMPLE);
            else if(cb_engine_pick && !cb_count)cb_request(CB_PACK_LIST);
            else cb_enter(cb_engine_pick?CB_WAVE:CB_SYNTH);
        }
        else if(cb_unison_view()){wu_control^=WU_ENABLED;cb_dirty=1;}
        else if(cb_page==CB_FX){cb_chorus=(cb_chorus+1)%4;cb_physical_control(93,cb_chorus);cb_dirty=1;}
        else if(!cb_loading && cb_page==CB_PACKS && cb_rows){
            if(cb_pack!=cb_ids[cb_sel-cb_list_base])cb_file_index=0;
            memcpy(panel_pack_name,cb_names[cb_sel-cb_list_base],sizeof panel_pack_name);cb_pack_index=cb_sel;cb_pack=cb_ids[cb_sel-cb_list_base];cb_request(CB_FILE_LIST);
        }else if(cb_page==CB_FILES && cb_replacing && !cb_loading && cb_rows){
            if(direct.connected || direct.swap_active)direct_swap_choose();
            else{uint8_t change[]={0xf0,125,67,66,56,cb_drum_track,cb_drum_slot,cb_ids[cb_sel-cb_list_base],0xf7};
                cb_replacing=0;cb_enter(CB_DRUM);plat_sysex_send(change,sizeof change);}
        }else if(cb_page==CB_FILES && cb_rows && (!cb_loading||cb_kind==CB_PREVIEW)){
            cb_slot=cb_ids[cb_sel-cb_list_base];memcpy(cb_title,cb_names[cb_sel-cb_list_base],sizeof cb_title);cb_request(cb_region_browser?CB_SELECT_REGION:CB_LOAD);
        }else if(cb_page==CB_OVERVIEW){cb_request(CB_COPY_REGION);}
        else if(cb_page==CB_WAVE)cb_enter(cb_choice?CB_RESAMPLE:CB_SLICE);
        else if(cb_page==CB_RESAMPLE)cb_use_take();
        else if(!cb_loading && cb_message[0] && cb_page<=CB_FILES)cb_request(cb_kind);
    }
    /* Without the bridge or the Rhythm, PLAY on HOME opens the loaded sample; linked, PLAY is the transport. */
    if(cb_page==CB_SYNTH && !cb_track_two_bass_panel() && cb_count && (push&(1u<<B_PLAY)) && !cb_bridge_v && !direct.connected)cb_enter(CB_WAVE);
    if(cb_page==CB_FILES && !cb_replacing && !cb_loading && cb_rows && (push&(1u<<B_PLAY))){
        if(cb_preview_frames){panel_preview_since=plat_ms();cb_preview_event++;}
        else{cb_slot=cb_ids[cb_sel-cb_list_base];cb_request(CB_PREVIEW);}
    }
    if(cb_page==CB_FILES && cb_replacing && !cb_loading && cb_rows && (push&(1u<<B_PLAY))){
        if(direct.connected || direct.swap_active)direct_swap_preview();
        else{uint8_t audition[]={0xf0,125,67,66,55,cb_drum_track,cb_drum_slot,cb_ids[cb_sel-cb_list_base],0xf7};
            plat_sysex_send(audition,sizeof audition);}
    }
    cb_poll_inputs();
    if(was_track_two_panel!=cb_track_two_bass_panel())sel=k1=k2=0;
    if(cb_track_two_bass_panel() && (sel||k1||k2)){
        cb_knob_page=(unsigned)cb_bound((int)cb_knob_page+sel,BASS_PAGES-1);
        bass_knobs(&bass_lane[BASS_TRACK_TWO_SLOT].patch,cb_knob_page,k1,k2);
        cb_dirty=1;
        sel=k1=k2=0; /* Never send primary WTS or legacy slot patch edits. */
    }
    if(cb_page==CB_ROLL){
        /* Browsing: K1 left/right, K2 up/down through the notes (SELECT steps too), SEL Go CR.
         * A note held on the Rhythm: K1 Gate, K2 Velocity, and on WTS K3 locks its Scan (SEL clears it).
         * K3 picks Overdub/Replace otherwise, and K4 is the overview knob (Scan, Bass Res, Organ Rotor). */
        int k3=plat_enc(EN_K3),k4=plat_enc(EN_K4);
        if(mixer_open || vz_is_open() || cb_track_two_bass_panel())k3=k4=0;
        if(sel){cb_roll_select_step(sel);sel=0;}
        const unsigned held=cb_roll_held();
        if(held){if(k1)cb_roll_edit(1,k1);if(k2)cb_roll_edit(2,k2);}
        else if(k1||k2)cb_roll_move(k1,k2);
        if(k3 && held && cb_live_state && (cb_slot_kind==2 || (!cb_slot_number && !cb_slot_kind))){
            unsigned next=cb_bound((int)(cb_detail_scan?cb_detail_scan-1:cb_scan)+k3,127);
            cb_hit_scan(next+1);
        }else if(k3)cb_gesture(k3>0?5:4); /* Selecting a take mode must not also move the underlying patch. */
        k1=0;k2=k4;
    }
    if(cb_page==CB_KIT && k1){cb_gesture(k1>0?5:4);k1=0;}
    if((cb_page==CB_SYNTH || cb_page==CB_ROLL) && !cb_bass_view(cb_page) && !cb_chord_view(cb_page) && !cb_organ_view(cb_page) && k2){
        cb_set_scan((int)cb_scan+k2);cb_physical_control(22,cb_scan);
    }
    if(cb_bass_view(cb_page)){
        struct bass_patch *p=&bass_lane[bass_slot].patch;
        if(k1||k2){bass_knobs(p,cb_page==CB_BASS?cb_knob_page:0,k1,k2);cb_bass_patch();}
    }
    if(cb_organ_view(cb_page) && ((cb_page==CB_ORGAN && k1)||k2)){
        unsigned stops=cb_bound((int)organ_registration[organ_slot]+(cb_page==CB_ORGAN?k1:0),3);
        unsigned speed=cb_bound((int)organ_speed[organ_slot]+k2,127);
        cb_edit_organ(stops,speed);
    }
    if((cb_page==CB_FM || cb_page==CB_CHORD) && sel && cb_knob_page!=(sel>0)){cb_knob_page=sel>0;cb_dirty=1;}
    if(cb_page==CB_BASS && sel){cb_knob_page=(unsigned)cb_bound((int)cb_knob_page+sel,BASS_PAGES-1);cb_dirty=1;}
    if(cb_page==CB_FM && (k1||k2)){
        struct fm_patch *f=&fm_lane[fm_slot].patch;
        if(cb_knob_page){
            f->feedback=(uint8_t)cb_bound((int)f->feedback+k1,127);
            f->decay=(uint8_t)cb_bound((int)f->decay+k2,127);
        }else{
            if(k1)f->ratio=(uint8_t)(((int)f->ratio+k1%FM_RATIOS+FM_RATIOS)%FM_RATIOS);
            f->depth=(uint8_t)cb_bound((int)f->depth+k2,127);
        }
        cb_fm_patch();
    }
    if(cb_page==CB_CHORD && (k1||k2)){
        struct chord_patch *c=&chord_lane[chord_slot].patch;
        if(cb_knob_page){
            c->strum=(uint8_t)cb_bound((int)c->strum+k1,CHORD_STRUMS-1);
            c->tone=(uint8_t)cb_bound((int)c->tone+k2,127);
        }else{
            c->quality=(uint8_t)cb_bound((int)c->quality+k1,CHORD_QUALITIES-1);
            c->voicing=(uint8_t)cb_bound((int)c->voicing+k2,CHORD_VOICINGS-1);
        }
        cb_chord_patch();
    }
    if(sel && cb_page==CB_SLOT){
        if(direct.connected)hub_step(sel);
        else cb_slot_kind=1+cb_bound((int)cb_slot_kind-1+sel,formant_available?7:6);
        cb_dirty=1;
    }
    if(sel && (cb_page==CB_SYNTH||cb_page==CB_ENGINES)){
        if(cb_page==CB_SYNTH){cb_engine_pick=0;cb_enter(CB_ENGINES);}
        cb_engine_pick=cb_bound((int)cb_engine_pick+sel,6);cb_dirty=1;
    }
    if(cb_page==CB_DRUM && cb_editor_cap){
        if(!cb_dest_mode && (k1||k2)){
            panel_last_marker=k2?2:1;
            int delta=(buttons&(1u<<B_PLAY))?1:129;
            unsigned a=cb_editor_loop?cb_loop_in:cb_trim_in,b=cb_editor_loop?cb_loop_out:cb_trim_out;
            unsigned lo=cb_editor_loop?cb_trim_in:0,hi=cb_editor_loop?cb_trim_out:CB_MARK_MAX;
            a=lo+cb_bound((int)a-(int)lo+k1*delta,b-lo-1);
            b=a+1+cb_bound((int)b-(int)a-1+k2*delta,hi-a-1);
            if(cb_editor_loop){cb_loop_in=a;cb_loop_out=b;}
            else{
                unsigned follows_in=cb_loop_in==cb_trim_in,follows_out=cb_loop_out==cb_trim_out;
                cb_trim_in=a;cb_trim_out=b;
                cb_loop_in=follows_in || cb_loop_in<a || cb_loop_in>=b?a:cb_loop_in;
                cb_loop_out=follows_out || cb_loop_out>b || cb_loop_out<=cb_loop_in?b:cb_loop_out;
            }
            cb_crop_status[0]=0;cb_dirty=1;
        }
        if((push&(1u<<B_SAVE)) && !cb_dest_mode && cb_editor_frames){
            cb_destination=cb_drum_track;cb_dest_mode=1;cb_crop_status[0]=0;cb_dirty=1;
        }
        if(cb_dest_mode==1 && sel){cb_destination=cb_bound((int)cb_destination+sel,7);cb_dirty=1;}
        if(!cb_loading && !cb_editor_frames && (push&(1u<<B_PLAY)))cb_request(CB_EDITOR_AUDIO);
    }else if(cb_page==CB_DRUM && direct.connected && (k1||k2)){
        direct_drum_trim(k1,k2);
    }else if(cb_page==CB_DRUM && !direct.connected && cb_direct_view!=2 && (k1||k2)){
        cb_start=cb_bound((int)cb_start+k1,127);cb_length=cb_bound((int)cb_length+k2,127);
        uint8_t edit[]={0xf0,125,67,66,54,cb_drum_track,cb_drum_slot,cb_start,cb_length,0xf7};
        plat_sysex_send(edit,sizeof edit);cb_dirty=1;
    }
    if(cb_page==CB_FX && sel && cb_unison_available()){
        cb_unison_insert=sel>0;
        cb_dirty=1;
    }
    if(cb_unison_view()){
        int k3=plat_enc(EN_K3),k4=plat_enc(EN_K4);
        if(k1||k2||k3||k4){wu_control=wu_set(wu_control,k1,k2,k3,k4);cb_dirty=1;}
    }else if(cb_page==CB_FX && (k1||k2)){
        cb_chorus=cb_bound((int)cb_chorus+k1,3);cb_tone=cb_bound((int)cb_tone+k2,127);if(k1)cb_physical_control(93,cb_chorus);if(k2)cb_physical_control(74,cb_tone);cb_dirty=1;
    }
    if(sel && cb_rows && (cb_page==CB_PACKS||cb_page==CB_FILES) && (!cb_loading||cb_kind==CB_PREVIEW||cb_kind<CB_LOAD)){
        unsigned next=cb_bound((int)cb_sel+sel,cb_rows-1);
        if(next!=cb_sel){
            if(direct.swap_pending)direct_swap_cancel_choice();
            cb_stop_preview();if(cb_kind==CB_PREVIEW)cb_loading=0;
            cb_sel=next;if(cb_page==CB_FILES)cb_file_index=next;else cb_pack_index=next;
            if(next<cb_list_base || next>=cb_list_base+CB_NAME_WINDOW){
                unsigned total=cb_rows;cb_fetch(cb_page==CB_FILES?CB_FILE_LIST:CB_PACK_LIST,1);
                if(cb_loading)cb_rows=total;
            }else if(!cb_loading)cb_say("");
        }
    }
    if(cb_page==CB_OVERVIEW && (k1||k2)){
        cb_region_in=cb_bound((int)cb_region_in+k1,cb_region_out-1);
        cb_region_out=cb_region_in+1+cb_bound((int)cb_region_out+k2-(int)cb_region_in-1,126-cb_region_in);
        cb_say("");
    }
    if(cb_page==CB_WAVE && sel){cb_choice=cb_bound((int)cb_choice+sel,1);cb_dirty=1;}
    if(cb_page==CB_RESAMPLE && capture){
        if(assigned_sample && direct.connected && hp_sample_rec_busy(cb_slot_number)){direct_status("Finish REC first");return;}
        if(cb_record)cb_finish_capture();
        else{
            unsigned room=track_free(track_focus);
            if(room){track_begin(track_focus,room);cb_save_status[0]=0;cb_take_play=0;track_capture=cb_record=1;}
            else cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t*)"Track RAM full",14);
        }
        cb_dirty=1;
    }
    if(cb_page==CB_RESAMPLE && !assigned_sample && (push&play) && !cb_record && cb_take_count)cb_trigger_take(60);
    if((cb_page==CB_RESAMPLE||cb_page==CB_WAVE) && (push&(1u<<B_SAVE)))rs_save_pressed();
    else if(push&(1u<<B_SAVE))hpf_save_pressed();   /* hub-parts-file.h: Tracks 2-8 parts to the Rhythm card */
    if(push & ((1u<<B_OCTUP)|(1u<<B_OCTDN)))cb_keyboard_octave((int)cb_octave+((push&(1u<<B_OCTUP))?1:-1));
}
#include "panel-ui.h"
#include "bass-panel.h"
#include "fm-panel.h"
#include "wts-home-panel.h"
#include "roll-panel.h"
#include "kit-panel.h"
#include "sample-editor-panel.h"
#include "files-panel.h"
#include "engines-panel.h"
#include "chord-panel.h"
#include "resample-panel.h"
#include "organ-panel.h"
#include "chorus-panel.h"
#include "wts-unison-panel.h"
static unsigned panel_last_layout=~0u;
#include "kick-fx-panel.h"
#ifdef PLAT_HOST
static unsigned panel_full_clears;
#endif
#include "formant-panel.h"
#include "buddy-play-panel.h"
#include "master-mixer-panel.h"
#include "output-meter-panel.h"
#include "bass-arp-panel.h"
#include "visualizer-panel.h"
static struct cb_arp_overlay arp_overlay;

static unsigned cb_arp_is_open(void){return arp_overlay.open;}
static struct cb_arp_target cb_arp_focus(void){
    struct cb_arp_target t={0};
    if(cb_track_two_bass_panel()){
        /* Standalone owns the dedicated lane and its saved patch. The
           laptop pilot keeps its earlier readback/capture contract. */
        if(direct.connected && !direct.parts_parked && hub_focus==1 && cb_slot_number==1)
            return (struct cb_arp_target){1,4};
        return t;
    }
    if(cb_bass_view(cb_page))t=(struct cb_arp_target){bass_slot+2u,4};
    else if(cb_chord_view(cb_page))t=(struct cb_arp_target){chord_slot+2u,5};
    else if(cb_fm_view(cb_page))t=(struct cb_arp_target){fm_slot+2u,6};
    else if(cb_organ_view(cb_page))t=(struct cb_arp_target){organ_slot+2u,7};
    else if(cb_page==CB_FORMANT || (direct.connected && cb_formant_view(cb_page)))t=(struct cb_arp_target){cb_slot_number,8};
    else if(cb_page==CB_SYNTH || (cb_page==CB_ROLL && cb_slot_kind==2))
        t=(struct cb_arp_target){wts_focus+1u,2};
    if(t.slot==8 && t.kind!=8 && cb_page!=CB_ROLL)return t; /* Local engine picker. */
    if(t.slot==1 && !cb_slot_number && !cb_slot_kind)return t; /* Standalone WTS. */
    if(t.slot==cb_slot_number && t.kind==cb_slot_kind && t.slot<8 &&
       (t.kind==4?track_kind[t.slot-2]==4:synth_arp_assigned(t.slot,t.kind)))return t;
    return (struct cb_arp_target){0};
}

static unsigned cb_arp_led(void){return arp_overlay.open || cb_arp_value(cb_arp_focus());}

static void cb_arp_restore(unsigned slot,unsigned kind,unsigned mode){
    if(slot>=1 && slot<8)
        synth_arp_set(slot,kind,mode); /* Restore never emits a patch edit. */
}

static void cb_arp_remote(unsigned wire_slot,unsigned kind){
    /* The bridge already checked its selection. Revalidate against the actual
       on-device view and patch; a delayed request is never a focus change. */
    struct cb_arp_target focus=cb_arp_focus();
    if(wire_slot<1 || wire_slot>=8 || !kind || kind!=focus.kind ||
       focus.slot!=wire_slot || mixer_open==CB_OVERLAY_SETTINGS)return;
    if(mixer_open)mixer_overlay(CB_OVERLAY_CLOSED);
    if(arp_overlay.open && cb_arp_same(arp_overlay.target,focus))return; /* idempotent OPEN */
    cb_arp_toggle(&arp_overlay,focus);
    app_redraw();
}

static int cb_arp_input(unsigned push,int select){
    struct cb_arp_target focus=cb_arp_focus();
    if(cb_arp_focus_changed(&arp_overlay,focus))app_redraw();
    if(mixer_open==CB_OVERLAY_SETTINGS)return 0;
    if(cb_track_two_bass_panel() && !focus.kind && (push&(1u<<B_ARP)))return 1;
    if(push&(1u<<B_ARP)){
        if(mixer_open){mixer_overlay(CB_OVERLAY_CLOSED);cb_arp_close(&arp_overlay);}
        cb_arp_toggle(&arp_overlay,focus);app_redraw();return 1;
    }
    if(!arp_overlay.open || mixer_open)return 0;
    if(push&(1u<<B_HOME)){cb_arp_close(&arp_overlay);app_redraw();return 1;}
    cb_arp_adjust(&arp_overlay,focus,select);
    return 1;
}
/* The Packs overlay is separate from EDIT's sample-folder browser and
 * does not publish a new logical page ID to the companion displays. */
#include "rhythm-packs-panel.h"
#include "rhythm-packs-controller.h"
static struct rhythm_packs_controller live_packs;
static unsigned live_packs_overlay;
#include "song-name-session.h"
#include "hub-song-browser.h"
static uint32_t live_packs_poll_at;
static int cb_live_packs_input(uint32_t buttons,uint32_t push,int sel){
    const uint32_t chord=(1u<<B_HOME)|(1u<<B_EDIT);
    if(!live_packs_overlay){
        if((buttons&chord)!=chord || !(push&(1u<<B_EDIT)) ||
           mixer_open || vz_is_open() || t2_pick_phase || cb_track_fx || cb_arp_is_open())return 0;
        live_packs_overlay=1;
        live_packs_poll_at=plat_ms();
        rhythm_packs_open(&live_packs,plat_usb_session(),live_packs_poll_at);
        app_redraw();
    }else if(push&((1u<<B_HOME)|(1u<<B_SEQ))){
        live_packs_overlay=0;rhythm_packs_close(&live_packs);app_redraw();
    }else if(push&(1u<<B_SEL)){
        if(rhythm_packs_refresh(&live_packs,plat_ms()))live_packs_poll_at=plat_ms();
    }else if(sel){
        rhythm_packs_turn(&live_packs,sel,plat_ms());
    }
    return 1;
}
static int cb_live_packs_reply(const uint8_t *p,uint32_t n){
    unsigned refreshing=live_packs.pending==2;
    if(live_packs_overlay && rhythm_packs_reply(&live_packs,p,n,plat_usb_session()) && refreshing)
        live_packs_poll_at=plat_ms();
    return 1;
}
static int cb_live_packs_frame(void){
    if(!live_packs_overlay)return 0;
    const uint32_t when=plat_ms(),session=plat_usb_session();
    unsigned refreshing=live_packs.pending==2;
    rhythm_packs_tick(&live_packs,session,when);
    if(refreshing && !live_packs.pending)live_packs_poll_at=when;
    if(session && !live_packs.open){
        rhythm_packs_open(&live_packs,session,when);live_packs_poll_at=when;
    }else if(live_packs.open && !live_packs.pending && !live_packs.refresh_queued &&
             (uint32_t)(when-live_packs_poll_at)>=1800u){
        live_packs_poll_at=when;rhythm_packs_status(&live_packs,when);
    }
    static uint32_t last_rev;
    if(panel_last_layout!=CB_LAYOUT_LIVE_PACKS || last_rev!=live_packs.revision){
        if(panel_last_layout!=CB_LAYOUT_LIVE_PACKS)lcd_fill(0,0,240,240,C_BLACK);
        panel_last_layout=CB_LAYOUT_LIVE_PACKS;last_rev=live_packs.revision;
        if(live_packs.open)rhythm_packs_draw(&live_packs);
        else{
            struct rhythm_packs_panel disconnected={.active=-1,.highlighted=-1,.notice="CONNECT THE BRIDGE"};
            rhythm_packs_panel_draw(&disconnected);
        }
        panel_keys(PK("SEL","Browse / refresh",P_SKY),PK("RHYTHM","Pad + Play",P_MINT),PN);
    }
    return 1;
}
/* Hold HOME and tap FX: separate from HOME + EDIT's Packs overlay. */
static int cb_live_modules_input(uint32_t buttons,uint32_t push,int sel){
    const unsigned chord=(1u<<B_HOME)|(1u<<B_FX);
    if(!cb_module_view){
        if((buttons&chord)!=chord || !(push&(1u<<B_FX)) || live_packs_overlay ||
           mixer_open || vz_is_open() || t2_pick_phase || cb_track_fx || cb_arp_is_open())return 0;
        cb_module_view=1;modules.cursor=0;modules_link_lost();
        direct.wanted=0;
        if(direct.job!=DR_IDLE){direct_end();direct_kit_clear();direct.quiet=plat_ms()+250;}
        app_redraw();
    }else if(push&((1u<<B_HOME)|(1u<<B_SEQ))){
        cb_module_view=0;modules_link_lost();app_redraw();
    }else if(push&(1u<<B_SEL)){
        if(modules.phase==RM_IDLE){
            modules_clear(RM_READING);modules.next_poll=plat_ms();
        }
    }else if(sel){
        unsigned next=cb_bound((int)modules.cursor+sel,31);
        if(next!=modules.cursor){modules.cursor=next;modules.revision++;}
    }
    return 1;
}
static int cb_live_modules_frame(void){
    if(!cb_module_view)return 0;
    static const char *const notice[]={"Connect Rhythm in USB Host","Reading the picker","Needs Arrhythmia 7474",
        "Open picker on Rhythm","No card","No modules folder","Cannot read picker","No modules","Live picker"};
    static uint32_t drawn;
    modules_tick();
    if(panel_last_layout==CB_LAYOUT_LIVE_MODULES && drawn==modules.revision)return 1;
    panel_last_layout=CB_LAYOUT_LIVE_MODULES;drawn=modules.revision;
    lcd_fill(0,0,240,240,C_BLACK);
    panel_header("RHYTHM","MODULES",P_MINT,"DOCK");
    panel_title("Module Map",notice[modules.note]);
    /* Solid light outline is the FM-1 cursor, not a running module. */
    for(unsigned i=0;i<32;i++){
        unsigned present=modules.pad[i],cursor=i==modules.cursor;
        int x=8+(i%8)*28,y=55+(i/8)*25;
        cv_begin(25,21,present?panel_mix(C_BLACK,P_MINT,35):P_STAGE);
        panel_frame(0,0,25,21,cursor?P_TEXT:present?P_MINT:P_RULE);
        char digit[4];cb_number(i+1,digit);cv_text(4,2,&FONT_XS,digit,present?P_TEXT:P_GRAY);
        cv_blit(x,y);
    }
    unsigned index=modules.pad[modules.cursor];
    const char *name=index?modules.names[index-1]:modules.note==RM_READY?"Empty pad":notice[modules.note];
    draw_text_box(8,165,224,&FONT_B,name,index?P_MINT:P_GRAY,0);
    panel_keys(PK("SEL","Refresh",P_SKY),PK("HOME","Back",0),PN);
    return 1;
}
/* The cue band covers the key hints (y 206) while a cue is pending or just landed. It repaints
   after anything else paints that row, and on clearing hands the row back to the page. */
static void cb_band_frame(void){
    static unsigned rev=~0u,paints,shown;
    if(phone_notice_until)return;
    unsigned changed=rev!=cb_band_rev;rev=cb_band_rev;
    if(!cb_band[0]){
        if(shown && changed){shown=0;lcd_fill(0,206,240,30,C_BLACK);cb_dirty=1;}
        paints=panel_paints;return;
    }
    if(!changed && shown && paints==panel_paints)return;
    uint16_t c=cb_band_until?P_MINT:P_WARN;
    const char *tag=cb_band_until?"LIVE":"CUE";
    int w=text_w(&FONT_T,tag)+8;char text[64];
    cv_begin(240,30,C_BLACK);cv_rect(0,0,240,1,panel_mix(C_BLACK,c,40));
    cv_rect(8,8,w,15,panel_mix(C_BLACK,c,25));panel_frame(8,8,w,15,panel_mix(C_BLACK,c,70));
    cv_text(12,8,&FONT_T,tag,P_TEXT);
    panel_filename(cb_band,text,224-w-12,&FONT_XS);cv_text(w+20,6,&FONT_XS,text,c);
    cv_blit(0,206);paints=++panel_paints;shown=1;
}
static void cb_draw(void){
    /* Each band paints its own background. Erase the whole LCD only when
     * the bands move or disappear, or the platform invalidates the display. */
    const unsigned track_two=cb_track_two_bass_panel();
    unsigned layout=cb_page|(track_two<<8);
    if(cb_page==CB_DRUM)layout|=(!!cb_editor_cap<<8)|(!!cb_dest_mode<<9)|(!!cb_crop_status[0]<<10)|((cb_direct_view==2)<<11);
    if(cb_page==CB_RESAMPLE)layout|=(!!cb_record<<8)|(!!cb_take_count<<9)|(!!cb_save_status[0]<<10)|((unsigned)rs_picking()<<11);
    if(cb_page==CB_OVERVIEW)layout|=!!cb_message[0]<<8;
    unsigned full=layout!=panel_last_layout;
    if(full){
        lcd_fill(0,0,240,240,C_BLACK);panel_last_layout=layout;
#ifdef PLAT_HOST
        panel_full_clears++;
#endif
    }
    if(track_two)panel_bass(BASS_TRACK_TWO_SLOT);
    else switch(cb_page){
    case CB_KIT: panel_kit(1);break;
    case CB_DRUM: if(cb_direct_view==2)panel_retired_wave();else if(cb_editor_cap)panel_sample_editor();else panel_sample_view();break;
    case CB_PACKS: case CB_FILES: panel_files();break;
    case CB_ENGINES: case CB_SLOT: panel_engines();break;
    case CB_BASS: panel_bass(bass_slot);break;
    case CB_CHORD: panel_chord();break;
    case CB_FM: panel_fm();break;
    case CB_ORGAN: panel_organ(full);break;
    case CB_FORMANT: panel_formant(full);break;
    case CB_BUDDY_PLAY: {
        /* The emulator's LED screen (firmware/buddy-play-panel.h) with the knob pages.
         * An animation tick repaints only the LED field; the bands around it
         * repaint when what they show changes, so they don't flicker. */
        static uint32_t shown;
        /* A wide preset plays each voice on a left/right pair of tracks (#637). */
        unsigned wide=direct.bp_ready && bp_wide_right;
        unsigned voices=bp_count(direct.bp_mask)/(wide?2u:1u);
        unsigned sounding=bp_sounding(),playing=!!sounding;
        unsigned mono=direct.bp_ready && voices>1 && (bp_preset_flags()&BP_MONO);
        uint32_t now=(uint32_t)voices|(direct.bp_ready?1u:0u)<<4|(uint32_t)direct.bp_choice<<5|playing<<13|(uint32_t)direct.bp_mask<<14|
                     (uint32_t)sounding<<22|(uint32_t)mono<<26|(uint32_t)wide<<27;
        if(full || now!=shown){
            char label[24];
            if(voices==1 || mono){
                /* One track plays: a single choice, or a mono preset on the lowest chosen track. */
                unsigned i=0;while(!(direct.bp_mask&(1u<<i)))i++;
                panel_value(label,wide?(mono?"MONO STEREO ":"STEREO TRACK "):mono?"MONO TRACK ":"TRACK ",i+1,"");
            }else if(direct.bp_ready){
                /* Voices in use out of the chosen tracks: every Rhythm track plays one note. */
                char *o=label;cb_number(sounding,o);while(*o)o++;*o++='/';
                panel_value(o,"",voices,wide?" STEREO":" VOICES");
            }else panel_value(label,"",voices," VOICES");
            panel_header("BUDDY PLAY","RHYTHM",P_MINT,label);
            panel_title(direct.bp_ready?bp_name():"Buddy Play",playing?"PLAYING":"");
            shown=now;
        }
        bp_draw_page(cb_knob_page<BP_PAGES?cb_knob_page:0,direct.status?direct.status:"Choose Rhythm track",full);
        static unsigned keys_rev;   /* the cue band hands the key row back when it clears */
        if(full || keys_rev!=cb_band_rev){
            panel_keys(PK("SAVE","Knobs",P_SKY),PK("SELECT","Pages",P_MINT),PK("HOME","Back",0));
            keys_rev=cb_band_rev;
        }
        break;
    }
    case CB_SYNTH:
        panel_scan(P_SKY);panel_keys(PK("SEL","Engine",0),PK("FX","Chorus",P_LILAC),PK("EDIT","Files",0));break;
    case CB_ROLL: cb_roll_labels=0;panel_roll();break;
    case CB_RESAMPLE: panel_resample();break;
    case CB_FX: if(cb_unison_view())panel_wts_unison();else panel_chorus(0);break;
    default: panel_sample_view();break;
    }
    panel_record_header();
    panel_paints++;
}
void app_init(void){bp_session_init();for(unsigned f=0;f<FM_SLOTS;f++)fm_lane[f].patch=(struct fm_patch){1,64,0,48};for(unsigned i=0;i<ORGAN_LANES;i++)organ_reset(i);for(unsigned c=0;c<CHORD_SLOTS;c++)chord_lane[c].patch=(struct chord_patch){0,0,0,90};for(unsigned i=0;i<7;i++)track_wts_patch[i]=(struct track_wts_patch){32,1,70};for(unsigned s=0;s<BASS_SLOTS;s++)bass_load(s,(const uint8_t[]){62,38,0,0},4);for(unsigned i=0;i<75;i++)cb_inc[i]=128.0f*440.0f/44100.0f*fm_exp2f(((int)i+29-69)/12.0f);}
void app_panic(void){cb_silence_voices();track_two_capture_cancel();cb_held=0;cb_count=0;cb_sample_mode=0;cb_record=cb_take_play=0;}
void app_say(const char *a,const char *b){(void)b;cb_say(a);}
void app_ui_init(void){touch_on(1);cb_dirty=1;}
void app_redraw(void){panel_last_layout=~0u;cb_dirty=1;mixer_dirty=1;}
void app_input_only(void){cb_input();phone_playhead_step();}
void app_frame(void){
    if(track_two_bass_armed){
        track_two_bass_check_usb();
        if(!track_two_bass_armed)cb_dirty=1;
    }
    static unsigned old_record,last_preview,last_capture,last_editor_progress,old_arp_step;
    unsigned fine=!!(plat_buttons()&(1u<<B_PLAY));
    if(cb_page==CB_DRUM && cb_editor_cap && panel_fine!=fine)cb_dirty=1;
    panel_fine=fine;
    if(track_capture && !cb_record)cb_finish_capture();cb_input();
    cb_update_panel_leds();
    static uint32_t unison_paint_ms;
    static unsigned unison_last_meter;
    if(cb_unison_view()){
        unsigned meter=wu_meter/8u;
        uint32_t now=plat_ms();
        if(meter!=unison_last_meter && now-unison_paint_ms>=50u){
            unison_last_meter=meter;unison_paint_ms=now;cb_dirty=1;
        }
    }
    unsigned local_organ=cb_page==CB_ORGAN && organ_slot==ORGAN_LOCAL;
    if(cb_focus_reports && local_organ!=cb_sent_local_focus){
        uint8_t m[]={CB_SYSEX_START,CB_SYSEX_MFR,CB_SYSEX_ID0,CB_SYSEX_ID1,CB_CMD_OUT_LOCAL_ORGAN,local_organ,CB_SYSEX_END};
        if(plat_sysex_send(m,sizeof m)>=0)cb_sent_local_focus=local_organ;
    }
    cb_zoom_update();
    if(cb_loading && plat_ms()-cb_timeout>8000u){cb_loading=0;if(cb_kind<CB_LOAD)cb_rows=0;cb_say("Bridge timeout");}
    static unsigned last_activity;
    unsigned activity=cb_held;
    for(unsigned i=0;phone_connected && cb_page!=CB_ROLL && i<75;i++)
        activity=activity*31u+cb_seq_velocity[i]+cb_slot_voices[i];
    if(cb_dirty || (cb_page==CB_ROLL?cb_phone_notes_dirty:(cb_scan_dirty || activity!=last_activity)))phone_revision++;
    cb_phone_notes_dirty=0;
    phone_playhead_step();
    last_activity=activity;
    if(phone_notice_until && (int32_t)(plat_ms()-phone_notice_until)>=0){phone_notice_until=0;app_redraw();}
    if(cb_band_until && (int32_t)(plat_ms()-cb_band_until)>=0){cb_band_until=0;cb_band[0]=0;cb_band_rev++;if(mixer_open==CB_OVERLAY_MIXER)mixer_dirty=1;}
    if(cb_readout_until && (int32_t)(plat_ms()-cb_readout_until)>=0){cb_readout_until=0;cb_readout_rev++;cb_kit_dirty=1;}
    meter_enabled=mixer_open==CB_OVERLAY_MIXER;
    mixer_trims_step();
    if(sb_frame() || cb_song_frame() || cb_live_modules_frame() || cb_live_packs_frame()){
        cb_dirty=0;cb_scan_dirty=0;cb_roll_dirty=0;cb_kit_dirty=0;
        phone_step();return;
    }
    if(mixer_open){
        if(mixer_open==CB_OVERLAY_MIXER)hub_mixer_rack();
        unsigned meter_full=panel_last_layout!=CB_LAYOUT_MIXER;
        if(mixer_dirty){
            panel_master_mixer();mixer_dirty=0;
            if(phone_notice_until)cb_line(218,cb_notice,C_WHITE);
        }
        if(panel_last_layout==CB_LAYOUT_MIXER)panel_output_meter(meter_full);
        cb_dirty=0;cb_phone_notes_dirty=0;cb_scan_dirty=0;cb_roll_dirty=0;cb_kit_dirty=0;
        phone_step();
        return;
    }
    if(vz.open){   /* over any page or the ARP overlay; they keep their state underneath */
        unsigned full=panel_last_layout!=VZ_LAYOUT;
        if(full){
            lcd_fill(0,0,240,240,C_BLACK);panel_last_layout=VZ_LAYOUT;
#ifdef PLAT_HOST
            panel_full_clears++;
#endif
        }
        panel_visualizer(full);
        cb_dirty=0;cb_scan_dirty=0;cb_roll_dirty=0;cb_kit_dirty=0;
        phone_step();return;
    }
    if(t2_pick_phase){
        if(panel_last_layout!=CB_LAYOUT_T2_PICKER || cb_dirty){
            if(panel_last_layout!=CB_LAYOUT_T2_PICKER)lcd_fill(0,0,240,240,C_BLACK);
            panel_last_layout=CB_LAYOUT_T2_PICKER;panel_track_two_picker();panel_paints++;
        }
        cb_dirty=0;cb_scan_dirty=0;cb_roll_dirty=0;cb_kit_dirty=0;
        phone_step();return;
    }
    if(arp_overlay.open){
        static unsigned last_mode=CB_ARP_MODE_COUNT;
        unsigned mode=cb_arp_value(arp_overlay.target);
        if(panel_last_layout!=CB_LAYOUT_ARP || mode!=last_mode){
            cb_draw_arp_overlay(&arp_overlay);panel_last_layout=CB_LAYOUT_ARP;last_mode=mode;
        }
        cb_dirty=0;cb_scan_dirty=0;cb_roll_dirty=0;cb_kit_dirty=0;
        phone_step();return;
    }
    if(cb_track_fx==CB_KIT_FX){
        panel_kit_fx();
        cb_scan_dirty=cb_roll_dirty=cb_kit_dirty=0;
        cb_band_frame();phone_step();return;
    }
    if(cb_track_fx){
        if(panel_last_layout!=CB_LAYOUT_TRACK_FX || cb_dirty){
            if(panel_last_layout!=CB_LAYOUT_TRACK_FX)lcd_fill(0,0,240,240,C_BLACK);
            panel_last_layout=CB_LAYOUT_TRACK_FX;
            if(cb_track_fx==1)panel_track_fx_unavailable();
            else if(cb_track_fx==8)panel_track_fx_shared();
            else panel_chorus(cb_track_fx+1u);
            panel_paints++;cb_dirty=0;
        }
        cb_scan_dirty=0;cb_roll_dirty=0;cb_kit_dirty=0;
        cb_band_frame();phone_step();return;
    }
    if(cb_dirty || old_record!=cb_record){old_record=cb_record;cb_dirty=0;cb_draw();
        if(phone_notice_until)cb_line(218,cb_notice,C_WHITE);
    }
    else if(cb_page==CB_DRUM && cb_editor_cap){
        static unsigned last_cursor=128;
        if((last_cursor!=cb_editor_cursor || (cb_loading && cb_received!=last_editor_progress)) && plat_ms()-cb_editor_redraw>=40){
            last_editor_progress=cb_received;
            cb_editor_redraw=plat_ms();last_cursor=cb_editor_cursor;panel_sample_editor_plot();
        }
    }
    else if(cb_page==CB_RESAMPLE && cb_record && plat_ms()-last_capture>=80){
        last_capture=plat_ms();panel_resample_stage();
    }else if(cb_page==CB_FILES && cb_preview_frames && cb_preview_rate &&
             plat_ms()-panel_preview_since<100+cb_preview_frames*1000/cb_preview_rate && plat_ms()-last_preview>=50){
        last_preview=plat_ms();panel_preview_strip();
    }else if(cb_track_two_bass_panel()){
        if(bass_lane[BASS_TRACK_TWO_SLOT].patch.arp && old_arp_step!=bass_clock_steps){
            old_arp_step=bass_clock_steps;panel_bass_arp(bass_lane[BASS_TRACK_TWO_SLOT].patch.arp);
        }
    }else if(cb_page==CB_BASS && bass_lane[bass_slot].patch.arp && old_arp_step!=bass_clock_steps){
        old_arp_step=bass_clock_steps;panel_bass_arp(bass_lane[bass_slot].patch.arp);
    }
    else if(cb_kit_dirty && cb_page==CB_KIT)panel_kit(0);
    else if((cb_roll_dirty || cb_scan_dirty) && cb_page==CB_ROLL)panel_roll();
    else if(cb_scan_dirty && cb_page==CB_SYNTH)panel_scan(RGB(135,213,251));
    cb_band_frame();
    static unsigned previous_glow;
    if(!cb_track_two_bass_panel() && cb_page==CB_ROLL && cb_live_state>=1 && cb_live_state<=3){
        unsigned phase=plat_ms()%2000u;unsigned level=phase<1000?phase:2000-phase;
        unsigned glow=6+level/40;
        if(glow!=previous_glow){lcd_fill(235,5,4,7,RGB(52+glow*6,27+glow,47+glow));previous_glow=glow;}
    }else if(previous_glow){if(cb_page==CB_ROLL)lcd_fill(235,5,4,7,panel_mix(C_BLACK,P_SKY,22));previous_glow=0;}
    phone_step();
    cb_scan_dirty=0;cb_roll_dirty=0;cb_kit_dirty=0;
}
#ifdef PLAT_HOST
int app_expect(const char *what,int *got){
    if(!strcmp(what,"module_overlay")){*got=cb_module_view;return 1;}
    if(!strcmp(what,"module_count")){*got=modules.count;return 1;}
    if(!strcmp(what,"module_focus")){*got=modules.cursor;return 1;}
    if(!strncmp(what,"module_pad",10)){
        unsigned pad=0;
        for(const char *p=what+10;*p;p++){if(*p<'0'||*p>'9'||pad>32)return 0;pad=pad*10+*p-'0';}
        if(!pad || pad>32)return 0;
        *got=modules.pad[pad-1];return 1;
    }
    if(!strcmp(what,"songs_state")){*got=sb()?sb()->phase:0;return 1;}
    if(!strcmp(what,"songs_filter")){*got=sb() && sb()->filter_page!=HP_NONE;return 1;}
    if(!strcmp(what,"songs_error")){*got=sb()?sb()->error:0;return 1;}
    if(!strcmp(what,"songs_pack")){*got=sb()?sb()->pack:-1;return 1;}
    if(!strcmp(what,"songs_total")){*got=sb() && sb()->phase==SB_READY?sb()->total:0;return 1;}
    if(!strcmp(what,"songs_detail")){*got=sb()?sb()->detail:0;return 1;}
    if(!strcmp(what,"songs_project") || !strcmp(what,"songs_name_hash")){
        struct sb_state *s=sb();*got=-1;
        if(s && s->phase==SB_READY && s->cursor<s->total){
            unsigned at=s->cursor%4u;
            if(!strcmp(what,"songs_project"))*got=s->id[at];
            else {uint32_t hash=0;for(const char *p=s->name[at];*p;p++)hash=hash*31u+(uint8_t)*p;*got=(int)(hash&0x7fffffffu);}
        }
        return 1;
    }
    if(!strcmp(what,"song_grid")){*got=song_grid.live;return 1;}
    if(!strcmp(what,"song_pad")){
        uint32_t held=song_keys_highlight(&song_pads,&song_edit,song_edit.epoch);
        *got=held?(int)__builtin_ctz(held)+1:0;return 1;
    }
    if(!strcmp(what,"song_open")){*got=song_edit.state==SONG_NAME_EDITING;return 1;}
    if(!strcmp(what,"song_cursor")){*got=song_edit.cursor;return 1;}
    if(!strcmp(what,"song_intent")){*got=song_draft.intent;return 1;}
    if(!strcmp(what,"song_copy")){*got=song_draft.new_id;return 1;}
    if(!strcmp(what,"song_draft_length")){*got=song_draft.length;return 1;}
    if(!strncmp(what,"song_byte_",10)){
        unsigned at=0;
        if(!what[10])return 0;
        for(const char *p=what+10;*p;p++){
            if(*p<'0' || *p>'9')return 0;
            at=at*10u+(*p-'0');
            if(at>=song_draft.length)return 0;
        }
        *got=(uint8_t)song_draft.text[at];return 1;
    }
    if(!strcmp(what,"song_draft_hash")){
        uint32_t hash=0;
        for(unsigned i=0;i<song_draft.length;i++)hash=hash*31u+(uint8_t)song_draft.text[i];
        *got=(int)(hash&0x7fffffffu);return 1;
    }
    if(!strcmp(what,"packs_overlay")){*got=live_packs_overlay;return 1;}
    if(!strcmp(what,"packs_active")){*got=live_packs.open?live_packs.active:-1;return 1;}
    if(!strcmp(what,"packs_count")){*got=live_packs.total;return 1;}
    if(!strcmp(what,"packs_highlight")){*got=live_packs.count?live_packs.ids[live_packs.cursor]:-1;return 1;}
    if(!strcmp(what,"direct_connected"))*got=direct.connected;
    else if(!strcmp(what,"direct_job"))*got=direct.job;
    else if(!strcmp(what,"direct_project"))*got=direct.known_project?direct.project+1:0;
    else if(!strcmp(what,"hub_save_waiting"))*got=hpf(0) && hpf(0)->load_pending==3;
    else if(!strcmp(what,"hub_parts_listing"))*got=direct.job==DR_PART_LIST && hpf_phase()==HPF_LOAD_LIST;
    else if(!strcmp(what,"bp_ready"))*got=direct.bp_ready;
    else if(!strncmp(what,"hub_part_",9))*got=hp_probe(what+9);
    else if(!strncmp(what,"hub_rack_",9))*got=hpf_rack_probe(what+9);
    else if(!strcmp(what,"hub_transport_lead"))*got=hub_transport_lead();
    else if(!strcmp(what,"led_playing"))*got=(int)cb_led_transport;
    else if(!strcmp(what,"knob_slot0"))*got=bp_ks.slot[0];
    else if(!strcmp(what,"knob_gen0"))*got=bp_ks.gen[0];
    else if(!strcmp(what,"knob_slot1"))*got=bp_ks.slot[1];
    else if(!strcmp(what,"take_phase"))*got=rs.phase;
    else if(!strcmp(what,"take_pick"))*got=rs.pick;
    else if(!strcmp(what,"take_choices"))*got=rs_choices();
    else if(!strcmp(what,"take_target"))*got=rs.target;
    else if(!strcmp(what,"take_frames"))*got=(int)cb_take_count;
    else if(!strcmp(what,"take_playing"))*got=(int)track_clips[track_focus].playing;
    else if(!strcmp(what,"take_position"))*got=(int)track_clips[track_focus].position;
    else if(!strcmp(what,"take_slot"))*got=(int)track_focus;
    else if(!strcmp(what,"take_pcm_peak")){
        int peak=0;for(unsigned i=0;i<cb_take_count;i++){int n=*track_at(track_focus,i);if(n<0)n=-n;if(n>peak)peak=n;}*got=peak;
    }else if(!strcmp(what,"take_pcm_hash")){
        unsigned hash=0;for(unsigned i=0;i<cb_take_count;i++)hash=31u*hash+(uint16_t)*track_at(track_focus,i);*got=hash&0x7fffffffu;
    }
    else if(!strcmp(what,"dock_kit_ready"))*got=direct.kit_ready;
    else if(!strcmp(what,"dock_kit_held"))*got=direct.kit_held;
    else if(!strcmp(what,"dock_kit_hit"))*got=direct.kit_hit;
    else if(!strcmp(what,"dock_kit_name0")){
        unsigned sum=0;for(const char *p=direct.kit_names[0];direct.kit_ready && *p;p++)sum=31u*sum+(uint8_t)*p;
        *got=sum&0x7fffffffu;
    }
    else if(!strcmp(what,"direct_slot"))*got=cb_drum_slot;
    else if(!strcmp(what,"hf_state"))*got=hf_state;
    else if(!strcmp(what,"hf_note_lease"))*got=hf_ext.note_page && track_used[hf_ext.note_page-1]==HP_LEASED;
    else if(!strcmp(what,"track_pages_used")){*got=0;for(unsigned i=0;i<TRACK_POOL;i++)*got+=!!track_used[i];}
    else if(!strcmp(what,"hf_owner_hash")){
        uint32_t hash=0;for(const char *p=hf_ext.owner;*p;p++)hash=hash*31u+(uint8_t)*p;
        *got=(int)(hash&0x7fffffffu);
    }
    else if(!strcmp(what,"cb_band_hash")){
        uint32_t hash=0;for(const char *p=cb_band;*p;p++)hash=hash*31u+(uint8_t)*p;
        *got=(int)(hash&0x7fffffffu);
    }
    else if(!strcmp(what,"have_map"))*got=direct.have_map;
    else if(!strcmp(what,"track8_channel"))*got=direct.channels[7];
    else if(!strcmp(what,"direct_view"))*got=cb_direct_view;
    else if(!strcmp(what,"direct_cached"))*got=cb_drum_cached;
    else if(!strcmp(what,"direct_peak"))*got=cb_drum_peaks[0]*128+cb_drum_peaks[1];
    else if(!strcmp(what,"direct_title")){
        uint32_t hash=0;for(const char *p=cb_drum_title;*p;p++)hash=hash*31+(unsigned)*p;
        *got=hash&0x7fffffff;
    }
    else if(!strcmp(what,"cb_page"))*got=cb_page;
    else if(!strcmp(what,"slot_number"))*got=(int)cb_slot_number;
    else if(!strcmp(what,"slot_kind"))*got=(int)cb_slot_kind;
    else if(!strcmp(what,"hub_focus"))*got=hub_focus;
    else if(!strncmp(what,"track_kind",10) && what[10]>='3' && what[10]<='8' && !what[11])*got=(int)track_kind[what[10]-'3'];
    /* Host-only probe: bit 0 live keyboard gate, bit 1 sequencer gate. */
    else if(!strncmp(what,"hub_gate_",9)){
        unsigned pitch=0;
        for(const char *p=what+9;*p;p++){if(*p<'0'||*p>'9'||pitch>103)return 0;pitch=pitch*10+*p-'0';}
        if(pitch<29 || pitch>103 || hub_focus<1 || hub_focus>7)return 0;
        unsigned i=pitch-29,slot=hub_focus,lane=slot>=2?slot-2:0,kind=slot==1?2:track_kind[lane],owners=0;
        if(slot==1 && track_two_bass_armed)owners=bass_lane[BASS_TRACK_TWO_SLOT].owners[i];
        else if(kind==4)owners=bass_lane[lane].owners[i];
        else if(kind==2)owners=(wts_live[slot-1][i]?1u:0u)|((slot==1?cb_seq_velocity[i]:track_wts[lane].voices[i].velocity)?2u:0u);
        else if(kind==5)owners=chord_lane[lane].owners[i];
        else if(kind==6)owners=fm_lane[lane].owners[i];
        else if(kind==7)for(unsigned v=0;v<ORGAN_VOICES;v++){
            const OrganVoice *o=&organ_lanes[lane].voices[v];
            if(o->held && o->token%128u==pitch)owners|=o->token/128u;
        }
        *got=(owners&5u?1:0)|(owners&2u?2:0);
    }
    else if(!strncmp(what,"keys_held",9) && what[9]>='2' && what[9]<='8' && !what[10])*got=synth_arps[what[9]-'2'].count;
    else if(!strcmp(what,"panel_full_clears"))*got=panel_full_clears;
    else if(!strcmp(what,"panel_key_paints"))*got=panel_key_paints;
    else if(!strcmp(what,"cb_rows"))*got=cb_rows;
    else if(!strcmp(what,"cb_band"))*got=cb_band[0]?(cb_band_until?2:1):0;
    else if(!strcmp(what,"cb_readout"))*got=cb_readout_until?(int)cb_readout_value:-1;
    else if(!strcmp(what,"cb_scan"))*got=cb_scan;
    else if(!strcmp(what,"wu_view"))*got=cb_unison_view();
    else if(!strcmp(what,"wu_enabled"))*got=(wu_control&WU_ENABLED)!=0;
    else if(!strcmp(what,"wu_mix"))*got=wu_control&127u;
    else if(!strcmp(what,"wu_width"))*got=(wu_control>>7)&127u;
    else if(!strcmp(what,"wu_cents"))*got=(wu_control>>15)&31u;
    else if(!strcmp(what,"wu_trim"))*got=(wu_control>>20)&127u;
    else if(!strcmp(what,"wu_doubled"))*got=wu_count;
    else if(!strcmp(what,"cb_roll_zoom"))*got=(int)cb_roll_zoom;
    else if(!strcmp(what,"cb_roll_selected"))*got=(int)cb_roll_selected;
    else if(!strncmp(what,"wts_voice_scan_",15)){
        unsigned pitch=0;
        for(const char *p=what+15;*p;p++){if(*p<'0'||*p>'9'||pitch>103)return 0;pitch=pitch*10+*p-'0';}
        if(pitch<29||pitch>103)return 0;
        *got=(int)wts_hit_scan[wts_focus][pitch-29];
    }
    else if(!strcmp(what,"cb_detail_scan"))*got=(int)cb_detail_scan;
    else if(!strcmp(what,"cb_detail_gate"))*got=(int)cb_detail_gate;
    else if(!strcmp(what,"cb_detail_vel"))*got=(int)cb_detail_vel;
    else if(!strcmp(what,"cb_roll_base"))*got=(int)cb_roll_base;
    else if(!strcmp(what,"cb_detail_step"))*got=(int)cb_detail_step;
    else if(!strcmp(what,"cb_detail_pitch"))*got=(int)cb_detail_pitch;
    else if(!strcmp(what,"cb_roll_held"))*got=(int)cb_roll_held();
    else if(!strcmp(what,"cb_roll_page"))*got=(int)cb_roll_page;
    else if(!strcmp(what,"track_two_picker"))*got=t2_pick_phase;
    else if(!strcmp(what,"track_two_picked"))*got=t2_pick_choice;
    else if(!strcmp(what,"track_two_bass"))*got=track_two_bass_armed;
    else if(!strcmp(what,"track_two_bass_keys"))*got=bass_lane[BASS_TRACK_TWO_SLOT].count;
    else if(!strcmp(what,"track_two_bass_voice")){
        *got=0;
        for(unsigned i=0;i<BASS_VOICES;i++)if(bass_voices[i].slot==BASS_TRACK_TWO_SLOT+1 && bass_voices[i].target>0)
            *got=bass_voices[i].pitch+29;
    }
    else if(!strcmp(what,"track3_bass_keys"))*got=bass_lane[0].count;
    else if(!strcmp(what,"track_two_cutoff"))*got=bass_lane[BASS_TRACK_TWO_SLOT].patch.cutoff;
    else if(!strcmp(what,"track_two_resonance"))*got=bass_lane[BASS_TRACK_TWO_SLOT].patch.resonance;
    else if(!strcmp(what,"track_two_decay"))*got=bass_lane[BASS_TRACK_TWO_SLOT].patch.decay;
    else if(!strcmp(what,"track_two_poly"))*got=bass_lane[BASS_TRACK_TWO_SLOT].patch.poly;
    else if(!strcmp(what,"cb_chorus"))*got=cb_chorus;
    else if(!strcmp(what,"cb_tone"))*got=cb_tone;
    else if(!strcmp(what,"cb_track_fx"))*got=cb_track_fx;
    else if(!strcmp(what,"cb_record_lamp"))*got=cb_record_lamp();
    else if(!strcmp(what,"cb_arp_open"))*got=arp_overlay.open;
    else if(!strcmp(what,"cb_arp_mode"))*got=cb_arp_value(cb_arp_focus());
    else if(!strcmp(what,"mixer_open"))*got=mixer_open;
    else if(!strcmp(what,"mixer_selected"))*got=mixer_selected;
    else if(!strncmp(what,"mixer_ink",9) && what[9]>='0' && what[9]<='7' && !what[10])*got=mixer_ink[what[9]-'0'];
    else if(!strcmp(what,"mixer_level"))*got=mixer_level[mixer_selected];
    else if(!strcmp(what,"mixer_pan"))*got=mixer_can_pan(mixer_selected)?(int)mixer_pan[mixer_selected-2]-100:0;
    else if(!strcmp(what,"mixer_return"))*got=mixer_return;
    else if(!strcmp(what,"mixer_boost"))*got=mixer_boost;
    else if(!strcmp(what,"formant_morph"))*got=formant_morph;
    else if(!strcmp(what,"formant_attack"))*got=formant_attack;
    else if(!strcmp(what,"formant_preset"))*got=formant_preset;
    else if(!strcmp(what,"formant_saved"))*got=formant_saved;
    else if(!strcmp(what,"formant_shift"))*got=formant_extra[FORMANT_SHIFT];
    else if(!strcmp(what,"formant_known"))*got=formant_known;
    else if(!strcmp(what,"cb_count"))*got=cb_count;
    else if(!strcmp(what,"bass_clock_pulses"))*got=bass_pulses;
    else if(!strcmp(what,"organ_stops"))*got=organ_registration[organ_slot];
    else if(!strcmp(what,"organ_speed"))*got=organ_speed[organ_slot];
    else if(!strcmp(what,"chord_quality"))*got=chord_lane[chord_slot].patch.quality;
    else if(!strcmp(what,"chord_voicing"))*got=chord_lane[chord_slot].patch.voicing;
    else if(!strcmp(what,"chord_strum"))*got=chord_lane[chord_slot].patch.strum;
    else if(!strcmp(what,"chord_voices"))*got=(int)chord_active_count;
    else if(!strcmp(what,"fm_ratio"))*got=fm_lane[fm_slot].patch.ratio;
    else if(!strcmp(what,"fm_depth"))*got=fm_lane[fm_slot].patch.depth;
    else if(!strcmp(what,"fm_feedback"))*got=fm_lane[fm_slot].patch.feedback;
    else if(!strcmp(what,"fm_decay"))*got=fm_lane[fm_slot].patch.decay;
    else if(!strcmp(what,"chord_tone"))*got=chord_lane[chord_slot].patch.tone;
    else if(!strcmp(what,"cb_knob_page"))*got=(int)cb_knob_page;
    else if(!strcmp(what,"bass_accent"))*got=bass_lane[bass_slot].patch.accent;
    else if(!strcmp(what,"bass_drive"))*got=bass_lane[bass_slot].patch.drive;
    else if(!strcmp(what,"cb_octave"))*got=(int)cb_octave;
    else if(!strcmp(what,"bp_focus_value"))*got=bp_knob[bp_focus];
    else if(!strcmp(what,"fm_voices"))*got=(int)fm_active_count;
    else if(!strcmp(what,"cb_take_count"))*got=cb_take_count;
    else if(!strcmp(what,"cb_trim_in"))*got=(int)cb_trim_in;
    else if(!strcmp(what,"cb_trim_out"))*got=(int)cb_trim_out;
    else if(!strcmp(what,"vz_open"))*got=vz.open;
    else if(!strcmp(what,"wts_drag_held"))*got=wts_drag_held;
    else if(!strcmp(what,"wts_drag_lane"))*got=wts_drag_lane;
    else if(!strcmp(what,"wts_drag_milli"))*got=(int)(wts_drag*1000.f+.5f);
    else if(!strcmp(what,"vz_beat"))*got=vz_sixteenth()%16/4+1;
    else if(!strcmp(what,"vz_bar"))*got=vz_sixteenth()/16+1;
    else if(!strcmp(what,"vz_step"))*got=vz_sixteenth()%16+1;
    else if(!strcmp(what,"vz_status"))*got=vz_status();
    else if(!strcmp(what,"vz_blits"))*got=vz.blits;
    else if(!strcmp(what,"vz_pixels"))*got=vz.pixels;
    else if(!strcmp(what,"layout_shape"))*got=cb_layout_shape;
    else if(!strcmp(what,"layout_edit"))*got=cb_layout_edit;
    else if(!strncmp(what,"kit_pos",7) && what[7]>='0' && what[7]<='7' && !what[8])*got=cb_kit_positions[what[7]-'0'];
    else if(!strcmp(what,"kit_flags"))*got=cb_kit_flags;
    else if(!strcmp(what,"layout_saved"))*got=hl_flags;
    else if(!strcmp(what,"rack_kit_bars"))*got=cb_rack[1];
    else if(!strcmp(what,"kit_active"))*got=(int)kit_active();
    else if(!strcmp(what,"kit_pack"))*got=(int)kit_pack;
    else if(!strcmp(what,"kit_pool_used"))*got=(int)kit_pool_cursor;
    else if(!strcmp(what,"vb_cost_now"))*got=(int)vb_cost_now;
    else if(!strcmp(what,"xruns"))*got=(int)plat_xruns();
    else return 0;
    return 1;
}
#endif

#undef plat_midi_send
