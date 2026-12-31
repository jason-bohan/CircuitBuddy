/* SPDX-License-Identifier: MPL-2.0 */
/* Novation file protocol, matching web/rhythm-sample.js. One open file session,
   no full SysEx block or WAV in RAM. Reads only, except two writes, each on an
   explicit SAVE: Buddy Play's own knob file (buddy-play-knob-file.h, #662) and
   Resample takes (resample-card-save.h, #669). */
#include "direct-rhythm-wave.h"
#include "buddy-play-names.h"
enum direct_job { DR_IDLE,DR_SETTINGS,DR_PROJECTS,DR_PROJECT,DR_NAMES,DR_WAVE,DR_PLAY_SETTINGS,DR_PLAY_NAMES,DR_KIT_NAMES,
                  DR_KNOB_READ,DR_KNOB_LIST,DR_KNOB_WRITE,     /* buddy-play-knob-file.h */
                  DR_TAKE_SETTINGS,DR_TAKE_LIST,DR_TAKE_WRITE,  /* resample-card-save.h */
                  DR_PART_SETTINGS,DR_PART_LIST,DR_PART_READ,DR_PART_WRITE, /* hub-parts-file.h */
                  DR_LIB_PACKS,DR_LIB_FILES,DR_LIB_READ,DR_SWAP_SETTINGS, /* hub-library.h */
                  DR_TAKE_VERIFY,                              /* resample-card-save.h */
                  DR_SONG_PACKS,DR_SONG_PROJECTS,DR_SONG_PROJECT,DR_SONG_PCM,DR_SONG_PCM_READ,DR_SONG_GUIDE_SETTINGS,  /* hub-song-browser.h */
                  DR_PACK_REF_LIST,DR_PACK_REF_READ,             /* shared pack reference guard */
                  DR_KNOB_NATIVE };                              /* knob SAVE: the saved project's CRC (#1014) */
enum { PARTS_PARKED=1, PARTS_QUEUED=2 };
static struct {
    /* USB host enum and boolean flags fit bytes; keep the guaranteed audio pool spare. */
    uint8_t host,connected,raw,file_open,close_pending,ack,started,have_map,have_pack;
    enum direct_job job;
    uint8_t bp_mask,bp_slot,bp_ready,bp_shown,bp_prepared;
    uint8_t bp_listed;              /* pack + 1 whose Buddy WAVs bp_found holds, 0 none: opening a file session
                                       can stop the Rhythm's transport, so a pack is listed once */
    uint8_t bp_auto;                /* 1: find presets after track choice; 2: deferred until Rhythm Stop; 3: route parked */
    uint8_t bp_choice;              /* index into bp_names, kept across finds */
    uint8_t bp_found[BP_NAMES];     /* sample slot per name; 255 absent, 254 duplicated */
    uint32_t bp_last;
    uint32_t bp_pads;               /* 08blunt.mod keyboard keys held, bit = semitone 0..24 */
    uint8_t bp_pad_vel[25];
    int8_t bp_pad_octave;           /* pending octave steps from the Rhythm's Up/Down */
    int8_t bp_out_turn;             /* Mixer held in 08blunt.mod: pending Output detents for the Buddy Play tracks */
    int8_t bp_turn[16];             /* pending Rhythm knob detents from 08blunt.mod: macros, then with Sample Rec held */
    uint8_t pack,project,known_project,beacon,beacon_hold,beacon_checked,beacon_base,row,wanted,slot[8],start[8],length[8],volume[8],channels[8],live_slot[8],live_mask,tune8;
    uint8_t header[112],seen[16],project_header[8],mask,group,streaming,bad;
    unsigned rx_len,row_count,expected,listed,counter,declared,received;
    uint32_t crc,deadline,quiet;
    uint8_t in_frame,explicit_stop;   /* FC observed or sent as leader on this link */
    uint8_t transport_wait;         /* unknown F8 or FA/FB, latched until FC, not silence */
    uint8_t parts_parked;           /* 1 parked, 2 queued: only sounding notes may release */
    uint8_t swap_active,swap_pending,swap_row,swap_pack,swap_project,swap_slot,swap_ch,swap_new;
    uint8_t kit_pending,kit_loading,kit_ready,kit_hit,kit_held;
    char kit_names[8][49];
    char filename[96];
    const char *status;
    struct direct_wave wave;
} direct;
/* Bench evidence only: the last standalone waveform's file session, not project
   or sample-directory lookup. The byte-sized flags above recover more static
   RAM than this state needs; the audio pool reserve is unchanged. */
static struct {uint32_t ms,misses;uint8_t phase;} direct_timing;
static unsigned direct_wave_timing(uint32_t *ms,uint32_t *misses){
    *ms=direct_timing.phase==2?direct_timing.ms:0;
    *misses=direct_timing.phase==2?direct_timing.misses:0;
    return direct_timing.phase;
}
static void direct_wave_incomplete(void){
    direct_timing.ms=direct_timing.misses=0;direct_timing.phase=3;
}
/* Buddy Play's knob file for the loaded project (buddy-play-knob-file.h), in the pool
   (zeroed at boot), not ordinary RAM. Cleared on unplug, so the next PRESETS listing
   loads it again. */
static struct {
    uint8_t loaded,pack,project,slot[2],tried,retry,verify,phase,target,bad,row[19],rowpos,rows;
    uint16_t gen[2],newgen,readgen,cache_r,cache_k;
    uint32_t out,out_len,crc,size;
} bp_ks PLAT_POOL;
static void bp_store_drop_snapshot(void);
/* The directory's knob-file candidates are filtered by project, not just pack.
   Retire on a project boundary, but leave the rows/target intact for a write
   already streaming. The next preset lookup clears or restores the rows. */
static void direct_retire_bp_project(void){
    /* A deferred normal recall follows the next confirmed project, not the
       cancelled old file. Preserve the wait for Stop for these selected tracks. */
    if(direct.bp_auto==3)direct.bp_auto=0;
    if(direct.bp_mask && bp_ks.retry==2 && !bp_ks.verify)direct.bp_auto=2;
    direct.bp_ready=direct.bp_listed=0;
    if(bp_ks.loaded)bp_ks.loaded=2;  /* previous project's rows, not current */
    bp_ks.retry=bp_ks.verify=0;
    /* A started write still owes the frozen bytes to its original target. */
    if(direct.job!=DR_KNOB_WRITE)bp_store_drop_snapshot();
}
static void bp_store_name(unsigned id,const uint8_t *s,unsigned len);
static int bp_store_names_done(void);
static void bp_store_list_done(void);
static int bp_store_settings_pending(void);
static void bp_store_settings_done(void);
static void bp_store_read_byte(unsigned pos,uint8_t b);
static int bp_store_read_done(void);
static void bp_store_failed(enum direct_job job);
static void ks_native_done(int ok,uint32_t crc);
static void bp_store_reply(const uint8_t *h,unsigned n);
static void bp_store_poll(void);
static int ks_saving(void);
static int bp_store_clock_gate(void);
static void bp_store_defer_read(void);
static void bp_store_cancel_recall(void);
static void direct_play_picked(void);
static const char *bp_route_error(void);
static void rs_name(unsigned id,const uint8_t *s,unsigned len);
static int lib_job(void);
static int sb_job(void);
static unsigned sb_pack(void);
static unsigned sb_slot(void);
static void sb_native_byte(unsigned pos,uint8_t b);
static int sb_native_done(void);
static void sb_pcm_read_byte(unsigned pos,uint8_t b);
static int sb_pcm_read_done(void);
static void sb_guide_pack_edge(void);
static void sb_guide_project_edge(unsigned key,unsigned first_beacon);
static int sb_guide_settings_done(unsigned pack);
static void sb_direct_fail(void);
static void sb_poll(void);
static void sb_directory(const uint8_t *h,unsigned n);
static unsigned lib_pack(void);
static unsigned lib_slot(void);
static void lib_directory(const uint8_t *h,unsigned n);
static void lib_read_done(void);
static void lib_failed(const char *s);
static void lib_reset(void);
static void lib_poll(void);
static void rs_list_done(void);
static void rs_settings_done(void);
static void rs_reply(const uint8_t *h,unsigned n);
static void rs_poll(void);
static int rs_clock_gate(void);
static void rs_failed(void);
static void rs_cancel(void);
static void rs_reset(void);
static int rs_verifying(void);
static int rs_reading(void);
static unsigned rs_verify_slot(void);
static unsigned rs_verify_size(void);
static int rs_verify_done(void);
enum { PRG_NONE,PRG_TAKE,PRG_PARTS,PRG_KNOBS };
static unsigned prg_owner(void);
static int prg_start(unsigned owner,unsigned pack);
static int prg_tick(void);
static void prg_release(unsigned owner);
static int prg_available(unsigned owner,unsigned slot);
static unsigned prg_pack(void);
static unsigned prg_slot(void);
static void prg_directory(const uint8_t *h,unsigned n);
static void prg_byte(unsigned pos,uint8_t b);
static int prg_native_done(void);
static int prg_job(void){return direct.job==DR_PACK_REF_LIST || direct.job==DR_PACK_REF_READ;}
static void hpf_name(unsigned id,const uint8_t *s,unsigned len);   /* hub-parts-file.h */
static void hpf_list_reset(void);
static void hpf_list_done(void);
static void hpf_settings_done(void);
static void hpf_read_byte(unsigned pos,uint8_t b);
static int hpf_read_done(void);
static unsigned hpf_read_slot(void);
static int hpf_read_size_valid(uint32_t size);
static void hpf_reply(const uint8_t *h,unsigned n);
static void hpf_poll(void);
static int hpf_retire_clock_read(void);
static void hpf_job_cut(void);
static int hpf_busy(void);
static void hpf_failed(void);
static void hpf_reset(void);
static void hpf_project(void);
static void hp_pack_park(void);
static void hp_queue_park(void);
static int hp_link_project_ram(void);
static int hub_event(unsigned status,unsigned key,unsigned v);   /* hub-engines.h */
static void hub_reset(void);
static void hub_panic_forget(void);
/* Formant on Track 8 without the bridge (hub-formant.h). */
static void hub_formant_tail(unsigned pos,uint8_t b);
static int hub_formant_frame(unsigned n);
static int hub_formant_mapped(void);
static void hub_formant_poll(void);
static void hub_formant_pack_retire(void);
static void hub_formant_project_edge(int applied);
static void hub_formant_arp_channel_edge(void);
static void hub_formant_forget(void);
static int hub_layout_frame(unsigned n);    /* hub-layout.h: the saved kit layout */
static void hub_layout_poll(void);
static void hub_transport_poll(void);   /* hub-transport.h */
static void hub_transport_forget(void);
static int hub_transport_lead(void);
static void hub_layout_forget(void);
static void hub_layout_project_edge(void);
/* A write or its verification owns the file session: navigation must not cut it off halfway. */
static int direct_writing(void){return direct.job==DR_KNOB_WRITE || direct.job==DR_TAKE_WRITE || direct.job==DR_PART_WRITE || direct.job==DR_TAKE_VERIFY || (direct.job==DR_TAKE_LIST && rs_verifying());}
/* Each Buddy name's takes in the loaded pack, by zone (low, middle, high C) and side
   (left, or a wide preset's right): a sample slot, 255 absent, 254 duplicated. In the
   pool (zeroed at boot, filled at each listing), not ordinary RAM. */
#define BP_ZONES 3u
static uint8_t bp_takes[BP_NAMES][BP_ZONES][2] PLAT_POOL;
static const uint8_t bp_roots[BP_ZONES]={36,60,84};
static const char *const bp_suffix[BP_ZONES][2]={{" lo"," lo r"},{""," r"},{" hi"," hi r"}};
/* A mono preset's extra middle-C takes (#639): " soft", its soft velocity layer, and " rr",
   its second round robin. A slot, 255 absent, 254 duplicated, as above. bp_rr_turn
   alternates the round robin from one key to the next. */
#define BP_LAYERS 2u
static uint8_t bp_layers[BP_NAMES][BP_LAYERS] PLAT_POOL;
static uint8_t bp_rr_turn PLAT_POOL;
static const char *const bp_layer_suffix[BP_LAYERS]={" soft"," rr"};
/* Peaks, never PCM, for each Rhythm row read on this link. An entry is valid
   only for the pack, project and slot it was read under. A repeat tap paints
   it at once, marked as checking, while the full read verifies it. Dropped on
   unplug, pack or project change, a slot change on its row, a different name
   or size, and any failed verification. */
static struct {
    uint8_t valid,slot,peaks[200];
    uint32_t size;
    char name[sizeof cb_drum_title];
} direct_cache[8] PLAT_POOL;   /* 2.4 KB in the pool (zeroed at boot), not ordinary RAM */
static struct {uint8_t pack,project,slot,row;} direct_reading;
static void direct_cache_drop(unsigned row){
    if(row<8)direct_cache[row].valid=0;
    if(row==cb_drum_track && cb_drum_cached==1){cb_drum_cached=2;cb_dirty=1;}
}
static void direct_cache_clear(void){
    for(unsigned i=0;i<8;i++)direct_cache[i].valid=0;
    if(cb_drum_cached==1){cb_drum_cached=2;cb_dirty=1;}
}
/* The waveform on screen came over this link, and the link, pack or project it
   belonged to has gone: stop showing it until a tap reads the new one. */
static void direct_swap_retire(void);
static void direct_retire_wave(void){
    if(direct.swap_active)direct_swap_retire();
    if(cb_direct_view){cb_direct_view=2;cb_dirty=1;}   /* also redraws the reason */
}
static int lib_playing(void);
static int direct_wave_blocked(void){return lib_playing();}
static int direct_wave_job(void){
    return (direct.job>=DR_SETTINGS && direct.job<=DR_WAVE) || direct.job==DR_KIT_NAMES;
}
/* The dock view owns a names-only map, separate from browser waveforms. */
static const char *direct_kit_label(void){
    if(!direct.connected || !direct.known_project)return "Project unknown";
    if(direct.kit_loading || direct.kit_pending)return direct_wave_blocked()?"Waiting for Stop":"Reading kit";
    if(!direct.kit_ready)return "Tap a Rhythm pad";
    const char *name=direct.kit_names[direct.kit_hit];
    return name[0]?name:"Empty";
}
static void direct_kit_clear(void){
    direct.kit_ready=direct.kit_loading=direct.kit_pending=direct.kit_held=0;
    if(cb_direct_kit && cb_page==CB_KIT)cb_dirty=1;
}
static const char *direct_label(void){
    if(direct.connected)return "Connected: Circuit Rhythm";
    return direct.status?direct.status:"USB device mode";
}
static void direct_status(const char *s){
    direct.status=s;mixer_dirty=1;
    cb_copy(cb_band,sizeof cb_band,(const uint8_t *)s,sizeof cb_band-1);
    cb_band_until=(plat_ms()+2600u)|1u;cb_band_rev++;
}
static const uint8_t direct_prefix[]={240,0,32,41,1,99,3};
static int direct_usb_frame(const uint8_t *msg,unsigned n){return cb_usb_midi_send_sysex(TO_USB,msg,n);}
static int direct_send(const uint8_t *body,unsigned len,int settings){
    uint8_t msg[24];
    unsigned n=settings?6:7;
    memcpy(msg,direct_prefix,n);
    memcpy(msg+n,body,len);n+=len;msg[n++]=247;
    int ok=direct_usb_frame(msg,n);
    if(len)dock_diag_event(DD_FILE_TX,body[0],ok!=0,settings!=0);
    return ok;
}
static int direct_command(uint8_t op){return direct_send(&op,1,0);}
static void direct_end(void){
    if(direct.job!=DR_IDLE || direct.file_open)dock_diag_event(DD_END,direct.job,direct.file_open,direct.close_pending);
    if(direct.job==DR_WAVE && direct_timing.phase==1)direct_wave_incomplete();
    if(direct.file_open && direct.connected && !direct_command(65))direct.close_pending=1;
    direct.file_open=direct.ack=direct.started=0;direct.job=DR_IDLE;
}
static const char direct_preview_loading[]="Reading Rhythm sample";
static const char direct_preview_wait[]="Stop Rhythm to read sample";
static void direct_wave_waiting(void){
    if(direct.kit_pending){direct_status("Stop Rhythm to read kit");cb_dirty=1;return;}
    if(cb_drum_cached==1){cb_drum_cached=2;cb_dirty=1;}
    unsigned row=direct.wanted?direct.wanted-1u:8u;
    unsigned cached=row<8 && direct.have_map && direct_cache[row].valid &&
        direct_cache[row].slot==direct.slot[row] && cb_drum_slot==direct.slot[row];
    if(cb_page!=CB_DRUM || cb_direct_view!=1 ||
       !cb_drum_cached || cb_drum_track!=row || !cached){
        if(cb_page!=CB_DRUM)cb_enter(CB_DRUM);
        cb_direct_view=2;
    }
    direct_status(direct_preview_wait);cb_dirty=1;
}
/* Preserve only the latest deliberate request. A partial map/name/WAV is
   never published, and the old file's queued bytes are drained before retry. */
static void direct_wave_defer(void){
    if(!direct_wave_job())return;
    if(direct.kit_loading){
        direct.kit_loading=direct.kit_ready=0;direct.kit_pending=1;
    }else if(!direct.wanted)direct.wanted=direct.row+1;
    direct_end();direct.quiet=plat_ms()+250;
    direct_wave_waiting();
}
static void direct_leave_preview(void){
    /* Deliberate local navigation wins, even if the same row's valid WAV
       footer is already queued. Do not interrupt the independent kit or
       Buddy Play lookups. A later Rhythm row tap can request a fresh read. */
    direct.wanted=0;
    /* A queued Kit read must not start on Stop after leaving its view. */
    if(direct.kit_pending && direct_wave_blocked())direct.kit_pending=0;
    if(!memcmp(cb_band,direct_preview_wait,sizeof direct_preview_wait)){
        cb_band[0]=0;cb_band_until=0;cb_band_rev++;
    }
    if(cb_drum_cached==1)cb_drum_cached=2;   /* the check never finished */
    if(direct.kit_loading || direct.job<DR_SETTINGS || direct.job>DR_WAVE)return;
    direct_end();
    direct.quiet=plat_ms()+250;
    if(!memcmp(cb_band,direct_preview_loading,sizeof direct_preview_loading)){
        cb_band[0]=0;cb_band_until=0;cb_band_rev++;
    }
}
static void direct_fail(const char *s){
    enum direct_job job=direct.job;
    if(dock_diag.enabled){
        unsigned why=cb_str_eq(s,"SD timeout - tap again")?1:cb_str_eq(s,"Rhythm refused SD read")?2:
                     cb_str_eq(s,"Read failed checksum")?3:cb_str_eq(s,"USB busy - tap again")?4:
                     cb_str_eq(s,"Packet lost - tap again")?5:0;
        dock_diag_event(DD_FAIL,job,why,0);
    }
    if(direct.kit_loading)direct_kit_clear();
    if(direct.job==DR_NAMES || direct.job==DR_WAVE)direct_cache_drop(direct.row);
    direct_end();direct_status(s);cb_dirty=1;
    direct.quiet=plat_ms()+250;
    if(job>=DR_KNOB_READ && job<=DR_KNOB_WRITE)bp_store_failed(job);
    if(job==DR_KNOB_NATIVE)bp_store_failed(job);   /* no project CRC: the knobs aren't written */
    if((job>=DR_TAKE_SETTINGS && job<=DR_TAKE_WRITE) || job==DR_TAKE_VERIFY)rs_failed();
    if(job==DR_PACK_REF_LIST || job==DR_PACK_REF_READ){
        if(prg_owner()==PRG_PARTS)hpf_failed();else if(prg_owner()==PRG_KNOBS)bp_store_failed(job);else if(prg_owner()==PRG_TAKE)rs_failed();
    }
    if(job>=DR_PART_SETTINGS && job<=DR_PART_WRITE)hpf_failed();
    if(job==DR_SWAP_SETTINGS){direct_swap_retire();direct_status(s);}
    else if(job>=DR_LIB_PACKS && job<=DR_LIB_READ)lib_failed(s);
    else if(job==DR_SONG_PACKS || job==DR_SONG_PROJECTS || job==DR_SONG_PROJECT || job==DR_SONG_PCM || job==DR_SONG_PCM_READ || job==DR_SONG_GUIDE_SETTINGS)sb_direct_fail();
}
/* 255 is also a saved empty slot, but a live override of 255 specifically
   means an ambiguous native observation, not evidence of an empty pad. */
static int direct_sample_unknown(unsigned row){
    return (direct.live_mask&(1u<<row)) && direct.live_slot[row]==255;
}
static void direct_begin(enum direct_job job){
    dock_diag_event(DD_BEGIN,job,0,0);
    direct_end();
    if(direct.close_pending){
        /* Parts owns a leased SAVE snapshot even before the next job opens. */
        if((job>=DR_PART_SETTINGS && job<=DR_PART_WRITE) || (job==DR_KNOB_LIST && bp_store_settings_pending()) || job==DR_SONG_PACKS || job==DR_SONG_PROJECTS || job==DR_SONG_PROJECT || job==DR_SONG_PCM || job==DR_SONG_PCM_READ || job==DR_SONG_GUIDE_SETTINGS || job==DR_PACK_REF_LIST || job==DR_PACK_REF_READ)direct.job=job;
        direct_fail("USB busy - tap again");return;
    }
    if(job==DR_NAMES && direct_sample_unknown(direct.row)){
        if(cb_page!=CB_DRUM)cb_enter(CB_DRUM);
        cb_direct_view=2;direct_fail("Sample unknown - reload project");return;
    }
    direct.job=job;direct.deadline=plat_ms()+4000;
    if(job==DR_WAVE){direct_timing.ms=plat_ms();direct_timing.misses=plat_xruns();direct_timing.phase=1;}
    direct.row_count=0;direct.expected=~0u;direct.listed=255;
    if(job==DR_PLAY_NAMES){memset(direct.bp_found,255,sizeof direct.bp_found);memset(bp_takes,255,sizeof bp_takes);memset(bp_layers,255,sizeof bp_layers);}
    if(job==DR_PLAY_NAMES || job==DR_KNOB_LIST){bp_ks.slot[0]=bp_ks.slot[1]=255;bp_ks.gen[0]=bp_ks.gen[1]=0;}
    if(job==DR_PART_LIST)hpf_list_reset();
    memset(direct.seen,0,sizeof direct.seen);
    if(job==DR_SETTINGS || job==DR_PLAY_SETTINGS || job==DR_TAKE_SETTINGS || job==DR_PART_SETTINGS || job==DR_SWAP_SETTINGS || job==DR_SONG_GUIDE_SETTINGS || (job==DR_KNOB_LIST && bp_store_settings_pending())){
        uint8_t query=73;
        if(!direct_send(&query,1,1))direct_fail("USB busy - tap again");
    }else{
        direct.file_open=direct_command(64);
        if(!direct.file_open)direct_fail("USB busy - tap again");
    }
}
static unsigned direct_type(void){return direct.job==DR_PROJECTS || direct.job==DR_PROJECT || direct.job==DR_KNOB_NATIVE || direct.job==DR_SONG_PROJECTS || direct.job==DR_SONG_PROJECT || prg_job()?3:direct.job==DR_LIB_PACKS || direct.job==DR_SONG_PACKS?2:5;}
/* The pack a job reads: the Rhythm's loaded pack, or the one the FM-1's Packs browser opened. */
static unsigned direct_file_pack(void){return sb_job()?sb_pack():lib_job()?lib_pack():prg_job()?prg_pack():direct.pack;}
static unsigned direct_slot(void){return direct.job==DR_PACK_REF_READ?prg_slot():(direct.job==DR_SONG_PROJECT || direct.job==DR_SONG_PCM_READ)?sb_slot():direct.job==DR_PROJECT?direct.project:direct.job==DR_KNOB_NATIVE?bp_ks.project:direct.job==DR_KNOB_READ?bp_ks.slot[bp_ks.tried]:direct.job==DR_PART_READ?hpf_read_slot():direct.job==DR_LIB_READ?lib_slot():direct.job==DR_TAKE_VERIFY?rs_verify_slot():direct.slot[direct.row];}
static int direct_nibbles(const uint8_t *p,uint32_t *value){
    uint32_t n=0;
    for(unsigned i=0;i<8;i++){if(p[i]>15)return 0;n=(n<<4)|p[i];}
    *value=n;return 1;
}
static void direct_data(uint8_t b){
    if(direct.received>=direct.declared){direct.bad=1;return;}
    unsigned pos=direct.received++;
    direct.crc=cb_crc32_byte(direct.crc,b);
    if(direct.job==DR_PROJECT){
        if(pos<8)direct.project_header[pos]=b;
        if(pos>=CB_RUSE_SAMPLE_SLOTS_OFF && pos<CB_RUSE_SAMPLE_SLOTS_END)
            direct.slot[pos-CB_RUSE_SAMPLE_SLOTS_OFF]=b;
        if(pos>=CB_RUSE_TRACK_PARAMS_OFF && pos<CB_RUSE_TRACK_PARAMS_OFF+8u*CB_RUSE_TRACK_STRIDE){
            unsigned rel=pos-CB_RUSE_TRACK_PARAMS_OFF;
            if(rel%CB_RUSE_TRACK_STRIDE==CB_RUSE_PARAM_START)direct.start[rel/CB_RUSE_TRACK_STRIDE]=b&127;
            if(rel%CB_RUSE_TRACK_STRIDE==CB_RUSE_PARAM_LENGTH)direct.length[rel/CB_RUSE_TRACK_STRIDE]=b&127;
            if(rel%CB_RUSE_TRACK_STRIDE==CB_RUSE_PARAM_LEVEL)direct.volume[rel/CB_RUSE_TRACK_STRIDE]=b&127;   /* the track's saved Level (0x28d30 + 41 * track) */
            if(rel==CB_RUSE_TRACK8_TUNE_REL)direct.tune8=b&127;            /* Track 8's Tune (0x28d20 + 41 * 7): Formant's Vowel */
        }
    }else if(direct.job==DR_SONG_PROJECT)sb_native_byte(pos,b);
    else if(direct.job==DR_PACK_REF_READ)prg_byte(pos,b);
    else if(direct.job==DR_SONG_PCM_READ)sb_pcm_read_byte(pos,b);
    else if(direct.job==DR_KNOB_READ)bp_store_read_byte(pos,b);
    else if(direct.job==DR_PART_READ)hpf_read_byte(pos,b);
    else if(direct.job!=DR_TAKE_VERIFY)direct_wave_byte(&direct.wave,b);
}
static void direct_show(unsigned row,const uint8_t *peaks,const char *name,unsigned cached){
    cb_editor_cap=0;cb_loading=0;cb_replacing=0;
    cb_kit_pack=direct.pack;cb_drum_track=row;cb_drum_slot=direct.slot[row];
    cb_start=direct.start[row];cb_length=direct.length[row];
    cb_copy(cb_drum_title,sizeof cb_drum_title,(const uint8_t *)name,sizeof cb_drum_title-1);
    memcpy(cb_drum_peaks,peaks,sizeof cb_drum_peaks);
    cb_drum_cached=cached;
    cb_drum_revision++;panel_last_marker=0;panel_remember_sample(0);
    cb_enter(CB_DRUM);cb_direct_view=1;cb_dirty=1;
}
/* The FM-1 image has no C library, so strlen and strncmp would not link. */
static unsigned direct_same(const char *a,const char *b,unsigned n){return cb_str_eq_n(a,b,n);}
/* A finished, checked read: keep its peaks for this row, then show them
   unless a newer tap or local navigation superseded it. */
static void direct_publish(int show){
    if(show)cb_direct_view=1;   /* also when the same wave is read again and only its status changes */
    uint8_t peaks[200];
    for(unsigned i=0;i<100;i++){
        unsigned k=i*direct.wave.columns/100;
        peaks[2*i]=((direct.wave.low[k]+32768)*127+32767)/65535;
        peaks[2*i+1]=((direct.wave.high[k]+32768)*127+32767)/65535;
    }
    unsigned row=direct_reading.row;
    if(row<8 && direct_reading.pack==direct.pack && direct_reading.project==direct.project &&
       direct_reading.slot==direct.slot[row] && direct.have_map){
        direct_cache[row].valid=1;direct_cache[row].slot=direct_reading.slot;
        direct_cache[row].size=direct.wave.size;
        memcpy(direct_cache[row].peaks,peaks,sizeof peaks);
        cb_copy(direct_cache[row].name,sizeof direct_cache[row].name,(const uint8_t *)direct.filename,sizeof direct.filename-1);
    }
    if(!show)return;
    unsigned same=cb_drum_cached && cb_page==CB_DRUM && cb_drum_track==direct.row &&
        cb_drum_slot==direct.slot[direct.row] && !memcmp(cb_drum_peaks,peaks,sizeof peaks) &&
        direct_same(cb_drum_title,direct.filename,sizeof cb_drum_title-1);
    if(same){cb_drum_cached=0;cb_dirty=1;direct_status("Rhythm waveform checked");return;}
    unsigned replaced=cb_drum_cached && cb_page==CB_DRUM && cb_drum_track==direct.row;
    direct_show(direct.row,peaks,direct.filename,0);
    direct_status(replaced?"Rhythm waveform updated":"Rhythm waveform ready");
}
/* A repeat tap: paint this row's verified peaks now, if they still belong to
   the current pack, project and slot. The full read still follows. */
static void direct_cached(unsigned row){
    if(row>=8 || !direct.have_map || !direct_cache[row].valid || direct_cache[row].slot!=direct.slot[row])return;
    direct_show(row,direct_cache[row].peaks,direct_cache[row].name,direct_wave_blocked()?2:1);
}
static void direct_directory(unsigned n){
    const uint8_t *h=direct.header;
    if(n<11 || n>sizeof direct.header || h[8]!=direct_type() || h[9]!=direct.pack)return;
    unsigned strict=(direct.job==DR_PART_LIST && prg_owner()==PRG_PARTS) ||
        (direct.job==DR_KNOB_LIST && prg_owner()==PRG_KNOBS);
    if(strict && ((h[7]==11 && (n!=12 || direct.expected!=~0u)) ||
       (h[7]==12 && (n<=11 || h[10]>=128 || direct.expected==~0u ||
        (direct.seen[h[10]/8]&(1u<<(h[10]%8))) || direct.row_count>=direct.expected)))){
        direct_fail("Invalid PCM directory");return;
    }
    if(h[7]==11 && n==12){
        direct.expected=h[10]+128u*h[11];
        if(direct.expected>(direct.job==DR_PROJECTS?64u:128u)){direct_fail("Invalid SD directory");return;}
    }else if(h[7]==12 && n>11){
        unsigned id=h[10];
        if(id>=(direct.job==DR_PROJECTS?64u:128u))return;
        uint8_t bit=1u<<(id%8);
        if(!(direct.seen[id/8]&bit)){direct.seen[id/8]|=bit;direct.row_count++;}
        if(direct.job==DR_PLAY_NAMES || direct.job==DR_KNOB_LIST)bp_store_name(id,h+11,n-11);
        if(direct.job==DR_TAKE_LIST)rs_name(id,h+11,n-11);
        if(direct.job==DR_PART_LIST)hpf_name(id,h+11,n-11);
        if(direct.job==DR_PLAY_NAMES){
            /* The file service can include the native slot prefix; compare the
               complete basename and extension, accepting the card's case. */
            unsigned i=11;
            while(i<n && h[i]>='0' && h[i]<='9')i++;
            if(i>11 && i<n && h[i]=='_')i++;else i=11;
            unsigned end=n;while(end>i && !h[end-1])end--;
            /* Each name's takes (tools/stage_buddy_play.py): <name>.wav at middle C, with
               " lo" or " hi" for low and high C (#635), " R" for a wide preset's right side (#637),
               and " soft" or " rr" for a mono preset's soft layer and second round robin (#639). */
            unsigned rest=end-i;
            for(unsigned k=0;k<BP_NAMES;k++){
                const char *name=bp_names[k];
                unsigned len=0,j=0;while(name[len])len++;
                if(rest<len+4)continue;
                while(j<len && (h[i+j]|32)==(unsigned)(name[j]|32))j++;
                if(j<len)continue;
                int hit=-1;
                for(unsigned t=0;t<BP_ZONES*2u+BP_LAYERS && hit<0;t++){
                    const char *sfx=t<BP_ZONES*2u?bp_suffix[t/2][t%2]:bp_layer_suffix[t-BP_ZONES*2u];
                    unsigned n=0,m=0;while(sfx[n])n++;
                    if(rest!=len+n+4)continue;
                    while(m<n+4 && (h[i+len+m]|32)==(unsigned)(m<n?sfx[m]:".wav"[m-n]))m++;
                    if(m==n+4)hit=(int)t;
                }
                if(hit<0)continue;
                uint8_t *slot=hit<(int)(BP_ZONES*2u)?&bp_takes[k][hit/2][hit%2]:&bp_layers[k][hit-(int)(BP_ZONES*2u)];
                if(*slot!=id)*slot=*slot==255?id:254;
                if(hit==2)direct.bp_found[k]=*slot;
                break;
            }
        }else if(direct.job==DR_KIT_NAMES){
            for(unsigned i=0;i<8;i++)if(direct.slot[i]==id){
                cb_copy(direct.kit_names[i],49,h+11,n-11<48?n-11:48);
            }
        }else if(direct.job==DR_PROJECTS)direct.listed=id;
        else if(id==direct.slot[direct.row]){
            cb_copy(direct.filename,sizeof direct.filename,h+11,n-11<95?n-11:95);
            direct.listed=id;
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(direct.expected!=direct.row_count)return;
    if(direct.job==DR_KNOB_LIST){bp_store_list_done();return;}
    if(direct.job==DR_TAKE_LIST){rs_list_done();return;}
    if(direct.job==DR_PART_LIST){hpf_list_done();return;}
    if(direct.job==DR_KIT_NAMES){
        for(unsigned i=0;i<8;i++)if(direct_sample_unknown(i))memcpy(direct.kit_names[i],"Unknown",8);
        direct.kit_loading=0;direct.kit_ready=1;direct_end();
        if(cb_direct_kit && cb_page==CB_KIT)cb_dirty=1;
        return;
    }
    if(direct.job==DR_PLAY_NAMES){direct_play_picked();return;}
    if(direct.job==DR_PROJECTS){
        /* #520: only the Rhythm's own Program Change names the loaded project. A saved-project
           listing never does: one saved file can be A while an unsaved B is what plays. */
        if(!direct.known_project){direct_fail("Reload the Rhythm project");return;}
        if(!(direct.seen[direct.project/8]&(1u<<(direct.project%8)))){direct_fail("Save the Rhythm project");return;}
        direct_begin(DR_PROJECT);
    }else if(direct.listed!=direct.slot[direct.row] || !direct.filename[0])direct_fail("Sample slot empty");
    else{
        if(direct_cache[direct.row].valid &&
           !direct_same(direct_cache[direct.row].name,direct.filename,sizeof direct_cache[direct.row].name-1))
            direct_cache_drop(direct.row);   /* renamed or replaced: never show the old peaks again */
        direct_reading.pack=direct.pack;direct_reading.project=direct.project;
        direct_reading.slot=direct.slot[direct.row];direct_reading.row=direct.row;
        direct_begin(DR_WAVE);
    }
}
/* The pack's Buddy WAVs are known (listed now, or earlier for this pack): choose the
   preset last played, or the first, and prepare the tracks. */
static void direct_play_picked(void){
    unsigned pick=255,dup=0;
    for(unsigned k=0;k<BP_NAMES;k++){
        const uint8_t *takes=&bp_takes[k][0][0];
        unsigned twice=0;
        for(unsigned t=0;t<BP_ZONES*2u;t++)twice|=takes[t]==254;
        for(unsigned t=0;t<BP_LAYERS;t++)twice|=bp_layers[k][t]==254;
        if(twice)dup=1;
        else if(direct.bp_found[k]<128 && (pick==255 || k==direct.bp_choice))pick=k;
    }
    if(pick==255){direct.bp_listed=0;direct_fail(dup?"Duplicate preset WAVs":"No Buddy Play WAVs in pack");return;}
    direct.bp_listed=(uint8_t)(direct.pack+1u);
    direct.bp_choice=pick;direct.bp_slot=direct.bp_found[pick];
    direct.bp_prepared=0;direct_end();
    if(!bp_store_names_done())direct.bp_ready=1;   /* else after this project's knob file is read */
}
/* A track's mixer trim on the hub (no bridge): percent in the shared mixer_level, as the
   Buddy Mixer shows it, sent as the track's Level (CC 29). The bridge sends the project's
   Level times the trim; the FM-1 can't read the saved Level, so it takes 100, the
   Rhythm's default, and a trim never raises a track past it. 0 if the link was busy. */
static int direct_track_level(unsigned k,unsigned percent){
    unsigned ch=k<8?direct.channels[k]:15;
    if(!direct.connected || !direct.have_pack || ch>=15){direct_status("Check track MIDI channel");return 0;}
    /* Blunt's individual drum fader is independent of its selected voices,
       but a native CC still cannot identify a row on a shared channel. */
    for(unsigned i=0;i<8;i++)if(i!=k && direct.channels[i]==ch){
        direct_status("Channel shared by tracks");return 0;
    }
    if(!plat_midi_out_room(TO_USB)){direct_status("USB busy - turn again");return 0;}
    if(percent>100)percent=100;
    mixer_level[k]=(unsigned char)percent;mixer_dirty=1;
    plat_midi_send(11u|((0xb0u+ch)<<8)|(29u<<16)|(percent<<24),TO_USB);
    direct_status("Track level");cb_dirty=1;
    return 1;
}
/* The Buddy Mixer's kit fader on the hub: CC 29 on native tracks first..end-1, each its saved
   Level times percent, as the bridge's trimNative does. The saved Levels come from the project
   read that a drum-row tap makes, so until then nothing is sent: a guess would overwrite the
   project's mix. 0 if nothing could be sent. */
static int direct_trim_refusal(void){
    return cb_band_until &&
        (!memcmp(cb_band,"Tap a drum row first",sizeof "Tap a drum row first") ||
         !memcmp(cb_band,"Check track MIDI channel",sizeof "Check track MIDI channel") ||
         !memcmp(cb_band,"Channel shared by tracks",sizeof "Channel shared by tracks") ||
         !memcmp(cb_band,"USB busy - turn again",sizeof "USB busy - turn again"));
}
static int direct_native_trim(unsigned first,unsigned end,unsigned percent){
    if(!direct.connected || !direct.have_pack || !direct.known_project || !direct.have_map){
        direct_status("Tap a drum row first");return 0;
    }
    /* Validate the whole target set before the first write. An excluded
       engine can still share a channel with a kit track. Never scale a
       shared channel twice, address the project channel, or commit a
       partial trim when one track has MIDI disabled. */
    for(unsigned i=first;i<end;i++){
        unsigned ch=direct.channels[i];
        if(ch>=15){direct_status("Check track MIDI channel");return 0;}
        for(unsigned j=0;j<8;j++)if(j!=i && direct.channels[j]==ch){
            direct_status("Channel shared by tracks");return 0;
        }
    }
    if(plat_midi_out_room(TO_USB)<end-first){direct_status("USB busy - turn again");return 0;}
    for(unsigned i=first;i<end;i++){
        unsigned ch=direct.channels[i];
        plat_midi_send(11u|((0xb0u+ch)<<8)|(29u<<16)|(((direct.volume[i]*percent+50u)/100u)<<24),TO_USB);
    }
    if(direct_trim_refusal())direct_status("Track level"); /* accepted retry retires the old warning */
    return 1;
}
/* Plain native waveform trim on the hub. Like web/rhythm-kit.js edit(),
   a coarse Start resets only its own fine CC to 0, Length to 127.
   Do not edit Track 8 (one pack may own its engine) or a Buddy Play voice,
   or infer a native track from a shared/reserved MIDI channel. The last
   displayed waveform must still match the confirmed project and sample;
   a cached/unchecked drawing is not a verified target. No SD writes. */
static void direct_drum_trim(int k1,int k2){
    unsigned row=cb_drum_track;
    if(!direct.connected || !direct.have_pack || !direct.known_project || !direct.have_map ||
       cb_direct_view!=1 || cb_kit_pack!=direct.pack || row>=8 ||
       cb_drum_cached || !direct_cache[row].valid ||
       cb_drum_slot!=direct.slot[row] || direct_cache[row].slot!=cb_drum_slot){
        direct_status("Tap a verified drum row");return;
    }
    if(row==7 || (direct.bp_mask&(1u<<row))){direct_status("Edit this track on Rhythm");return;}
    unsigned ch=direct.channels[row];
    if(ch>=15){direct_status("Check track MIDI channel");return;}
    for(unsigned i=0;i<8;i++)if(i!=row && direct.channels[i]==ch){
        direct_status("Channel shared by tracks");return;
    }
    if(direct.job!=DR_IDLE || direct.file_open || direct.close_pending || direct.quiet || direct.wanted){
        direct_status("SD busy - tap again");return;
    }
    unsigned start=cb_bound((int)direct.start[row]+k1,127);
    unsigned length=cb_bound((int)direct.length[row]+k2,127);
    unsigned change_start=start!=direct.start[row],change_length=length!=direct.length[row];
    unsigned need=2u*(change_start+change_length);
    if(!need)return;
    /* Reserve the entire gesture before publishing markers. A partial
       coarse/fine pair changes what the Rhythm plays, so refuse instead. */
    if(plat_midi_out_room(TO_USB)<need){direct_status("USB busy - turn again");return;}
    uint32_t status=11u|((0xb0u+ch)<<8);
    if(change_start){
        plat_midi_send(status|(22u<<16)|(start<<24),TO_USB);
        plat_midi_send(status|(86u<<16),TO_USB);
        cb_start=direct.start[row]=(uint8_t)start;
    }
    if(change_length){
        plat_midi_send(status|(23u<<16)|(length<<24),TO_USB);
        plat_midi_send(status|(87u<<16)|(127u<<24),TO_USB);
        cb_length=direct.length[row]=(uint8_t)length;
    }
    panel_last_marker=change_length?2:1;cb_dirty=1;
}
/* Change Sample on the dock: the picker borrows the ordinary library
   browser for read-only local PCM preview. It never pretends to audition
   on the Rhythm by temporarily swapping a native sample. A deliberate SEL
   is the only assignment; recheck settings before the single live CC8. */
/* Even an unknown running clock can mean the Rhythm is playing. Opening its
   file session can stop the beat. Keep the selected tracks, not partial names. */
static void direct_play_defer(void){
    direct_end();direct.quiet=plat_ms()+250;
    direct.bp_ready=direct.bp_listed=0;direct.bp_auto=direct.bp_mask?2:0;
    direct_status("Stop Rhythm to find presets");cb_dirty=1;
}
static int direct_swap_playing(void){
    return lib_playing();
}
static int direct_swap_target(unsigned row,unsigned pack,unsigned project,unsigned slot,unsigned ch){
    if(!direct.connected || !direct.have_pack || !direct.known_project || !direct.have_map ||
       cb_direct_view!=1 || cb_drum_cached || row>=7 || ch>=15 ||
       cb_kit_pack!=pack || cb_drum_track!=row || cb_drum_slot!=slot ||
       direct.pack!=pack || direct.project!=project || direct.slot[row]!=slot ||
       direct.channels[row]!=ch || !direct_cache[row].valid || direct_cache[row].slot!=slot ||
       (direct.bp_mask&(1u<<row)))return 0;
    for(unsigned i=0;i<8;i++)if(i!=row && direct.channels[i]==ch)return 0;
    return 1;
}
static int direct_swap_valid(void){
    return direct.swap_active && cb_page==CB_FILES && cb_replacing && cb_pack==direct.swap_pack &&
        direct_swap_target(direct.swap_row,direct.swap_pack,direct.swap_project,direct.swap_slot,direct.swap_ch);
}
static void direct_swap_retire(void){
    if(!direct.swap_active)return;
    direct.swap_active=direct.swap_pending=0;
    if(direct.job==DR_SWAP_SETTINGS){direct_end();direct.quiet=plat_ms()+250;}
    if(cb_page==CB_FILES && cb_replacing){
        cb_enter(CB_DRUM);cb_direct_view=2;
        direct_status("Sample choice retired - tap row");cb_dirty=1;
    }
}
static void direct_swap_back(void){
    unsigned valid=direct_swap_valid(),row=direct.swap_row;
    if(!valid){direct_swap_retire();return;}
    direct.swap_active=direct.swap_pending=0;
    if(direct.job==DR_SWAP_SETTINGS){direct_end();direct.quiet=plat_ms()+250;}
    direct_show(row,direct_cache[row].peaks,direct_cache[row].name,0);
}
static void direct_swap_open(void){
    unsigned row=cb_drum_track,ch=row<8?direct.channels[row]:15;
    if(!direct_swap_target(row,direct.pack,direct.project,cb_drum_slot,ch)){
        direct_status("Tap a verified ordinary drum row");return;
    }
    if(direct_swap_playing()){direct_status("Stop the Rhythm to choose a sample");return;}
    if(direct.job!=DR_IDLE || direct.file_open || direct.close_pending || direct.quiet || direct.wanted){
        direct_status("SD busy - tap again");return;
    }
    direct.swap_active=1;direct.swap_pending=0;
    direct.swap_row=(uint8_t)row;direct.swap_pack=direct.pack;direct.swap_project=direct.project;
    direct.swap_slot=cb_drum_slot;direct.swap_ch=(uint8_t)ch;
    panel_pack_name[0]=0;cb_pack=direct.pack;cb_file_index=0;cb_replacing=1;cb_region_browser=0;
    cb_request(CB_FILE_LIST);
}
static int direct_swap_selection(void){
    return cb_have_files && cb_rows && cb_sel>=cb_list_base && cb_sel<cb_rows && cb_sel-cb_list_base<CB_NAME_WINDOW;
}
static void direct_swap_cancel_choice(void){
    if(!direct.swap_pending)return;
    direct.swap_pending=0;
    if(direct.job==DR_SWAP_SETTINGS){direct_end();direct.quiet=plat_ms()+250;}
    direct_status("Selection changed - press SEL");
}
static void direct_swap_preview(void){
    if(!direct_swap_valid()){direct_swap_retire();return;}
    if(direct_swap_playing()){direct_swap_retire();direct_status("Stop the Rhythm to preview");return;}
    if(direct.swap_pending || cb_loading || !direct_swap_selection())return;
    unsigned slot=cb_ids[cb_sel-cb_list_base];
    if(cb_preview_frames && cb_slot==slot){panel_preview_since=plat_ms();cb_preview_event++;return;}
    cb_slot=slot;cb_request(CB_PREVIEW);
}
static void direct_swap_choose(void){
    if(!direct_swap_valid()){direct_swap_retire();return;}
    if(direct_swap_playing()){direct_swap_retire();direct_status("Stop the Rhythm to choose a sample");return;}
    if(direct.swap_pending || cb_loading || !direct_swap_selection())return;
    if(direct.job!=DR_IDLE || direct.file_open || direct.close_pending || direct.quiet || direct.wanted){
        direct_status("SD busy - try again");return;
    }
    unsigned slot=cb_ids[cb_sel-cb_list_base];
    if(slot==direct.swap_slot){direct_swap_back();return;}
    cb_stop_preview();direct.swap_new=(uint8_t)slot;direct.swap_pending=1;
    direct_status("Checking Rhythm track");
    direct_begin(DR_SWAP_SETTINGS);
}
static void direct_swap_checked(void){
    if(!direct.swap_pending || !direct_swap_valid() || direct_swap_playing()){
        direct_swap_retire();return;
    }
    if(!direct_swap_selection() || cb_ids[cb_sel-cb_list_base]!=direct.swap_new){direct_swap_cancel_choice();return;}
    if(!plat_midi_out_room(TO_USB)){direct_end();direct.swap_pending=0;direct_status("USB busy - try again");return;}
    unsigned row=direct.swap_row,ch=direct.swap_ch,slot=direct.swap_new;
    direct_end();direct.swap_active=direct.swap_pending=0;
    plat_midi_send(11u|((0xb0u+ch)<<8)|(8u<<16)|(slot<<24),TO_USB);
    direct.live_slot[row]=direct.slot[row]=(uint8_t)slot;direct.live_mask|=1u<<row;
    direct_cache_drop(row);direct_kit_clear();
    cb_enter(CB_DRUM);cb_direct_view=2;direct.wanted=(uint8_t)(row+1);
    direct_status("Sample selected - checking");cb_dirty=1;
}
static void direct_swap_poll(void){
    if(!direct.swap_active)return;
    if(cb_page!=CB_FILES || !cb_replacing){
        direct.swap_active=direct.swap_pending=0;
        if(direct.job==DR_SWAP_SETTINGS){direct_end();direct.quiet=plat_ms()+250;}
        return;
    }
    if(!direct_swap_valid() || direct_swap_playing())direct_swap_retire();
}
static void direct_finish_frame(unsigned n){
    const uint8_t *h=direct.header;
    if(dock_diag.enabled && n>=7 && !memcmp(h,direct_prefix,6)){
        if(h[6]==9)dock_diag_event(DD_FILE_RX,9,0,1);
        else if(n>=8 && h[6]==3 && (h[7]==1 || h[7]==3 || h[7]==5 || h[7]==11 ||
                                    (h[7]==4 && !direct.ack)))
            dock_diag_event(DD_FILE_RX,h[7],h[7]==5 && n>19?h[19]:0,0);
    }
    if(cb_module_view && n<=sizeof direct.header)modules_reply(h,n);
    if(hub_formant_frame(n))return;
    if(hub_layout_frame(n))return;
    if(n>=26 && !memcmp(h,direct_prefix,6) && h[6]==9 && h[25]<32){
        unsigned changed=direct.have_pack && h[25]!=direct.pack;
        unsigned kit_was_loading=direct.kit_loading;
        if(changed){sb_guide_pack_edge();cb_song_context_changed();hub_layout_project_edge();hub_formant_pack_retire();hp_pack_park();direct_retire_bp_project();for(unsigned i=0;i<8;i++)mixer_level[i]=100;mixer_dirty=1;}   /* the pack brings its own levels */
        if(changed){
            /* Even unbound Buddy Play edits belong to the old pack. Keep
               rows while any transfer drains; the next listing resets them. */
            bp_ks.loaded=2;
            /* #1015: the beacon has no pack. The value it had when the old
               pack was last confirmed is no evidence of a load in this one. */
            direct.beacon_base=direct.beacon_checked;
            rs_cancel();direct_retire_wave();direct_kit_clear();direct_cache_clear();direct.have_map=direct.known_project=direct.live_mask=direct.beacon=0;direct.wanted=0;
        }
        direct.beacon_checked=direct.beacon;
        unsigned remapped=memcmp(direct.channels,h+7,8)!=0,selected_remap=0;
        if(remapped && !changed)hub_formant_arp_channel_edge();
        if(remapped)for(unsigned i=0;i<8;i++)
            if((direct.bp_mask&(1u<<i)) && direct.channels[i]!=h[7+i])selected_remap=1;
        direct.pack=h[25];direct.have_pack=1;memcpy(direct.channels,h+7,8);
        if(!changed && remapped && (direct.bp_ready || direct.bp_auto==3)){
            const char *refusal=bp_route_error();
            if(refusal){
                direct.bp_ready=0;direct.bp_prepared=0;direct.bp_auto=3;
                direct_status(refusal);cb_dirty=1;
            }else if(selected_remap || direct.bp_auto==3){
                /* Only changed selected routes need a new preparation.
                   Release accepted notes on their old channels first, then
                   reuse the verified catalogue and project/session knobs. */
                direct.bp_ready=1;direct.bp_prepared=0;direct.bp_auto=0;
                direct_status("Updating Buddy Play routes");cb_dirty=1;
            }
        }

        if(changed && rs_verifying()){direct_fail("Take save not verified");return;}
        if(changed && kit_was_loading){direct_fail("Reload the Rhythm project");return;}
        if(remapped && direct.job==DR_PLAY_NAMES){
            direct_fail("MIDI channels changed");return;
        }
        if(direct.job==DR_PLAY_SETTINGS){
            const char *refusal=bp_route_error();
            if(refusal){direct_fail(refusal);return;}
            direct.bp_auto=0;
            /* Listed already: no file session, so a running beat keeps going. */
            if(direct.bp_listed==direct.pack+1u)direct_play_picked();
            else if(lib_playing())direct_play_defer();
            else direct_begin(DR_PLAY_NAMES);
        }else if(direct.job==DR_KNOB_LIST && bp_store_settings_pending()){
            bp_store_settings_done();
        }else if(direct.job==DR_TAKE_SETTINGS){
            rs_settings_done();
        }else if(direct.job==DR_PART_SETTINGS){
            hpf_settings_done();
        }else if(direct.job==DR_SWAP_SETTINGS){
            direct_swap_checked();
        }else if(direct.job==DR_SONG_GUIDE_SETTINGS){
            if(!sb_guide_settings_done(h[25]))direct_fail("Guide settings not confirmed");
        }else if(direct.job==DR_SETTINGS){
            if(changed){direct_fail("Reload the Rhythm project");return;}
            if(direct_wave_blocked()){direct_wave_defer();return;}
            if(direct.kit_loading && !direct.known_project){direct_fail("Reload the Rhythm project");return;}
            direct_begin(direct.have_map?(direct.kit_loading?DR_KIT_NAMES:DR_NAMES):DR_PROJECTS);
        }else if(changed && direct.job!=DR_IDLE && !direct_writing())direct_fail("Pack changed - tap again");
        return;
    }
    if(n<8 || memcmp(h,direct_prefix,7) || !direct.file_open)return;
    if(sb_job()){sb_poll();if(!sb_job())return;}
    if(prg_job()){if(prg_owner()==PRG_PARTS)hpf_poll();else if(prg_owner()==PRG_KNOBS)bp_store_poll();else rs_poll();if(!prg_job())return;}
    /* Realtime can arrive in the same USB batch as a directory row or footer. */
    if(direct_wave_job() && direct_wave_blocked()){direct_wave_defer();return;}
    if(lib_playing()){
        if(lib_job()){lib_poll();return;}
        if(direct.job==DR_PLAY_NAMES){direct_play_defer();return;}
        if(direct.job==DR_KNOB_READ && !bp_ks.verify){bp_store_defer_read();return;}
        /* The first SAVE's open ACK or final directory row can follow
           external Start in this same drain, before rs_poll gets to cancel.
           Never send another listing command or publish its stale chooser. */
        if((direct.job==DR_TAKE_LIST && rs_reading()) || (prg_job() && prg_owner()==PRG_TAKE)){
            direct_fail("Stop the Rhythm to save a take");return;
        }
    }
    if(direct.job==DR_KNOB_WRITE){bp_store_reply(h,n);return;}
    if(direct.job==DR_TAKE_WRITE){rs_reply(h,n);return;}
    if(direct.job==DR_PART_WRITE){hpf_reply(h,n);return;}
    if(h[7]==5){direct_fail("Rhythm refused SD read");return;}
    if(h[7]==4 && !direct.ack){
        /* OPEN acknowledgements for save-side reads can follow external
           Start in this drain, before the regular client polls. Give the
           owning client its existing cancel/defer decision before sending
           any directory or read command. Write jobs were handled above. */
        if(lib_playing()){
            if(direct.job==DR_KNOB_LIST || direct.job==DR_KNOB_READ){bp_store_poll();return;}
            if(direct.job==DR_TAKE_LIST || direct.job==DR_TAKE_VERIFY || prg_job()){if(prg_job() && prg_owner()==PRG_PARTS)hpf_poll();else if(prg_job() && prg_owner()==PRG_KNOBS)bp_store_poll();else rs_poll();return;}
            if(direct.job==DR_PART_LIST || direct.job==DR_PART_READ){hpf_poll();return;}
        }
        direct.ack=1;
        uint8_t kind=direct_type();
        uint8_t dir[]={11,kind,(uint8_t)direct_file_pack(),2};
        uint8_t file[]={1,0,0,0,0,0,0,0,0,kind,(uint8_t)direct_file_pack(),(uint8_t)direct_slot(),2};
        int ok=(direct.job==DR_LIB_PACKS || direct.job==DR_SONG_PACKS)?direct_send(dir,2,0):(direct.job==DR_LIB_FILES || direct.job==DR_SONG_PROJECTS || direct.job==DR_SONG_PCM || direct.job==DR_PACK_REF_LIST)?direct_send(dir,sizeof dir,0):direct.job==DR_PROJECTS || direct.job==DR_NAMES || direct.job==DR_PLAY_NAMES || direct.job==DR_KIT_NAMES || direct.job==DR_KNOB_LIST || direct.job==DR_TAKE_LIST || direct.job==DR_PART_LIST?direct_send(dir,sizeof dir,0):direct_send(file,sizeof file,0);
        if(!ok)direct_fail("USB busy - tap again");
        return;
    }
    if(!direct.ack)return;
    if(direct.job==DR_PACK_REF_LIST){prg_directory(h,n);return;}
    if(sb_job() && direct.job!=DR_SONG_PROJECT && direct.job!=DR_SONG_PCM_READ){sb_directory(h,n);return;}
    if(direct.job==DR_LIB_PACKS || direct.job==DR_LIB_FILES){lib_directory(h,n);return;}
    if(direct.job==DR_PROJECTS || direct.job==DR_NAMES || direct.job==DR_PLAY_NAMES || direct.job==DR_KIT_NAMES || direct.job==DR_KNOB_LIST || direct.job==DR_TAKE_LIST || direct.job==DR_PART_LIST){direct_directory(n);return;}
    if(n<19 || h[16]!=direct_type() || h[17]!=direct_file_pack() || h[18]!=direct_slot())return;
    if(h[7]==1 && n==28 && !direct.started && h[19]==1){
        uint32_t size;
        if(!direct_nibbles(h+20,&size) || ((direct.job==DR_PROJECT || direct.job==DR_SONG_PROJECT || direct.job==DR_PACK_REF_READ || direct.job==DR_KNOB_NATIVE)?size!=CB_RUSE_PROJECT_SIZE:direct.job==DR_TAKE_VERIFY?size!=rs_verify_size():direct.job==DR_PART_READ?!hpf_read_size_valid(size):(size<44 || size>(direct.job==DR_KNOB_READ?8192u:12u*1024*1024)))){
            direct_fail("Invalid SD file size");return;
        }
        direct.started=1;direct.declared=size;direct.received=0;direct.counter=1;direct.crc=~0u;
        if(direct.job==DR_WAVE || direct.job==DR_LIB_READ){
            memset(&direct.wave,0,sizeof direct.wave);direct.wave.size=size;
            /* Library audition reads a different file, not this native row. */
            if(direct.job==DR_WAVE && direct_cache[direct.row].valid && direct_cache[direct.row].size!=size)direct_cache_drop(direct.row);
        }
    }else if(direct.started && (h[7]==2 || h[7]==3)){
        uint32_t counter,crc;
        if(!direct_nibbles(h+8,&counter) || counter!=direct.counter++ || direct.bad){
            direct_fail("Packet lost - tap again");return;
        }
        if(h[7]==2){
            if(n<=20 || direct.group==1){direct_fail("Invalid SD packet");return;}
        }else{
            if(n!=27 || direct.received!=direct.declared || !direct_nibbles(h+19,&crc) || crc!=~direct.crc){
                direct_fail("Read failed checksum");return;
            }
            if(direct.job==DR_PROJECT){
                if(memcmp(direct.project_header,"RUSE",4) || direct_le32(direct.project_header+4)!=direct.declared){
                    direct_fail("Invalid Rhythm project");return;
                }
                for(unsigned i=0;i<8;i++)if(direct.live_mask&(1u<<i))direct.slot[i]=direct.live_slot[i];
                direct.have_map=1;
                if(!hub_formant_mapped())direct_begin(direct.kit_loading?DR_KIT_NAMES:DR_NAMES);
            }else if(direct.job==DR_PACK_REF_READ){
                if(!prg_native_done()){direct_fail("Pack project references unverified");return;}
            }else if(direct.job==DR_SONG_PROJECT){
                if(!sb_native_done()){direct_fail("Unsupported saved project");return;}
            }else if(direct.job==DR_SONG_PCM_READ){
                if(!sb_pcm_read_done()){direct_fail("PCM read check failed");return;}
            }else if(direct.job==DR_KNOB_NATIVE){
                {uint32_t crc=~direct.crc;ks_native_done(1,crc);}
            }else if(direct.job==DR_KNOB_READ){
                if(!bp_store_read_done()){direct_fail("Knob file unreadable");return;}
            }else if(direct.job==DR_TAKE_VERIFY){
                if(!rs_verify_done()){direct_fail("Take readback differs");return;}
            }else if(direct.job==DR_PART_READ){
                if(!hpf_read_done()){direct_fail("Parts file unreadable");return;}
            }else{
                if(direct.wave.invalid || !direct.wave.data_ok || direct.wave.begin!=direct.wave.size){
                    direct_fail("Unsupported Rhythm WAV");return;
                }
                if(direct.job==DR_LIB_READ){lib_read_done();direct.deadline=plat_ms()+4000;return;}
                if(direct.job==DR_WAVE && direct_timing.phase==1){
                    direct_timing.ms=plat_ms()-direct_timing.ms;
                    direct_timing.misses=plat_xruns()-direct_timing.misses;
                    direct_timing.phase=2;
                }
                int show=!direct.wanted || direct.wanted==direct.row+1;
                if(show)direct.wanted=0;
                direct_publish(show);
                direct_end();
            }
        }
    }
    direct.deadline=plat_ms()+4000;
}
static void direct_byte(uint8_t b){
    if(b==240){direct.rx_len=0;direct.in_frame=1;direct.streaming=direct.bad=direct.group=0;return;}
    if(!direct.in_frame)return;
    if(b==247){direct.in_frame=0;direct_finish_frame(direct.rx_len);return;}
    if(b&128){direct.in_frame=0;return;}
    /* The prefix includes F0. Data payloads can exceed 9 KB on the wire. */
    if(!direct.rx_len)direct.header[direct.rx_len++]=240;
    unsigned pos=direct.rx_len++;
    if(pos<sizeof direct.header)direct.header[pos]=b;
    else hub_formant_tail(pos,b);
    if(pos==18 && direct.started && direct.header[7]==2 && !memcmp(direct.header,direct_prefix,7) &&
       direct.header[16]==direct_type() && direct.header[17]==direct_file_pack() && b==direct_slot()){
        uint32_t count;
        direct.streaming=direct_nibbles(direct.header+8,&count) && count==direct.counter;
    }
    if(pos>=19 && direct.streaming){
        if(!direct.group)direct.mask=b;
        else direct_data(b|(((direct.mask>>(direct.group-1))&1)<<7));
        direct.group=(direct.group+1)%8;
        if((pos&255)==0)direct.deadline=plat_ms()+4000;
    }
}
static int direct_product(const char *s){
    const char *want="circuit rhythm";
    if(!s)return 0;
    for(;*want;want++,s++){
        unsigned c=(uint8_t)*s;
        if(c>='A' && c<='Z')c+='a'-'A';
        if(c!=(unsigned)*want)return 0;
    }
    return !*s || *s==' ';
}
static void direct_poll_link(unsigned lost){
    unsigned host=plat_usb_host_state();
    int event=plat_usb_host_msg();
    if(host!=direct.host || lost){
        if(direct_timing.phase==1)direct_wave_incomplete();
        else if(direct_timing.phase==2)direct_timing.phase=0;
        unsigned was_rhythm=direct.connected;
        if(direct.raw)plat_usb_host_raw(0);
        unsigned was=direct.host;
        /* The old endpoint is already gone. Release local routes and park retained
           project RAM before forgetting its focus; do not send to another endpoint. */
        direct.connected=0;dock_diag.host=0;
        if(was_rhythm){
            sb_context_changed();cb_song_context_changed();
            direct_retire_wave();
            if(hp_link_project_ram()){
                hub_formant_pack_retire();
                hp_pack_park();
            }
        }
        direct_kit_clear();direct_cache_clear();
        hub_reset();hub_formant_forget();hub_layout_forget();hub_transport_forget();hub_panic_forget();hub_mixer_forget();
        /* The lost link may also own edited, unbound rows (loaded==0). */
        unsigned stored_rows=bp_ks.loaded!=0 || was_rhythm,parked=direct.parts_parked;
        bp_store_drop_snapshot();memset(&direct,0,sizeof direct);memset(&bp_ks,0,sizeof bp_ks);rs_reset();hpf_reset();lib_reset();
        direct.parts_parked=(uint8_t)parked;  /* neither a cable nor settings proves an applied project */
        if(stored_rows)bp_ks.loaded=2;  /* the next link has no confirmed project */
        direct.host=host;
        if(host==USBH_CONNECTED){
            const char *name=plat_usb_host_name();
            direct.connected=direct_product(name);
            if(direct.connected){plat_usb_host_raw(1);direct.raw=1;}
            direct_status(direct.connected?(direct.parts_parked?"Rhythm connected - project unknown":"Rhythm connected"):
                name && *name?"Other USB MIDI device":"USB MIDI name unknown");
            if(cb_direct_view==2)cb_dirty=1;
        }else if(host==USBH_LOOKING)direct_status(was_rhythm?"Rhythm unplugged":"Looking for Rhythm");
        else if(was!=USBH_OFF)direct_status("USB device mode");
    }
    if(host==USBH_LOOKING && (event==USBH_MSG_NOMIDI || event==USBH_MSG_LOW))
        direct_status(event==USBH_MSG_LOW?"USB low speed":"No USB MIDI interface");
    dock_diag.host=direct.connected;
    hub_transport_poll();
    if(!direct.connected)return;
    direct_swap_poll();
    sb_poll();
    lib_poll();   /* abandon cancelled library requests before processing further USB data */
    hub_formant_poll();
    hub_layout_poll();
    if(direct.close_pending){
        if(direct_command(65))direct.close_pending=0;
        else return;
    }
    if(direct_wave_job() && direct_wave_blocked())direct_wave_defer();
    if(direct.kit_pending && cb_page!=CB_KIT)direct.kit_pending=0;
    if(direct.job==DR_PLAY_NAMES && lib_playing())direct_play_defer();
    if(direct.job==DR_KNOB_READ && !bp_ks.verify && lib_playing())bp_store_defer_read();
    if(direct.job!=DR_IDLE && (int32_t)(plat_ms()-direct.deadline)>=0)direct_fail("SD timeout - tap again");
    if(direct.quiet && (int32_t)(plat_ms()-direct.quiet)>=0)direct.quiet=0;
    bp_store_poll();
    rs_poll();
    hpf_poll();
    if(direct.job==DR_IDLE && direct.kit_pending && !direct.quiet && !direct_wave_blocked()){
        direct.kit_pending=0;direct.kit_loading=1;
        memset(direct.kit_names,0,sizeof direct.kit_names);
        direct_begin(DR_SETTINGS);
    }else if(direct.job==DR_IDLE && direct.wanted && !direct.quiet && !direct_wave_blocked()){
        direct.row=direct.wanted-1;direct.wanted=0;
        if(cb_page==CB_DRUM && cb_direct_view==1 && cb_drum_track==direct.row && cb_drum_cached==2){
            cb_drum_cached=1;cb_dirty=1;
        }
        direct.filename[0]=0;direct_status(direct_preview_loading);
        direct_begin(DR_SETTINGS);
    }
}
/* Both realtime transport and an accepted Buddy Grid playing report are
   unsafe edges. Cancel the pre-header/read work now; later idle reports
   or file replies in this same USB drain cannot revive it. This does not
   generate a transport event, and never treats a kit view exit as Stop. */
static void direct_playing_edge(void){
    if(!lib_playing())return;
    sb_poll();
    if(direct_wave_job())direct_wave_defer();
    /* Retire the actual in-flight read/pre-header lease, not the
       final transport level. These gates cannot advance writes
       already past their header. A later Stop cannot revive it. */
    /* A library replacement may already have a lease while its
       OPEN waits for the quiet window. Poll before changing pages
       so it is retired here even when direct.job is still IDLE. */
    lib_poll();
    /* Change Sample also owns a chooser even without a read lease.
       Stop cannot revive an idle chooser or its pending assignment. */
    if(direct.swap_active)direct_swap_retire();
    if(direct.job==DR_PLAY_NAMES)direct_play_defer();
    else if(direct.job==DR_KNOB_READ && !bp_ks.verify)bp_store_defer_read();
    else if(direct.job>=DR_KNOB_READ && direct.job<=DR_KNOB_WRITE)bp_store_clock_gate();
    else if(prg_job() && prg_owner()==PRG_PARTS)hpf_retire_clock_read();
    else if(prg_job() && prg_owner()==PRG_KNOBS)bp_store_clock_gate();
    else if((direct.job>=DR_TAKE_SETTINGS && direct.job<=DR_TAKE_WRITE) ||
            direct.job==DR_TAKE_VERIFY || prg_job())rs_clock_gate();
    else if(direct.job>=DR_PART_SETTINGS && direct.job<=DR_PART_WRITE)hpf_retire_clock_read();
    else if(direct.job==DR_IDLE){
        /* A confirmed SAVE can be queued while old replies drain.
           It is still cancellable, even before its OPEN is sent. */
        bp_store_clock_gate();
        rs_clock_gate();
        hpf_retire_clock_read();
    }
}
static int hub_mixer_event(unsigned status,unsigned key,unsigned v);
static void hub_formant_cc(unsigned status,unsigned cc,unsigned v);
static int direct_event(uint32_t pkt){
    unsigned cin=pkt&15,status=(pkt>>8)&255,key=(pkt>>16)&127,v=pkt>>24;
    if((pkt&0xf0)!=0)return 1; /* the Rhythm's USB MIDI port is cable zero */
    if(cin==10 && status==CB_GRID_CTRL_STATUS && key>=32 && key<=38){
        if(direct.connected && v<128)song_grid_receive(key,v);
        return 1;
    }
    if(cin==15){
        if(status==CB_MIDI_RT_STOP){direct.explicit_stop=1;direct.transport_wait=0;}
        else if(!hub_transport_lead()){
            if(status==CB_MIDI_RT_START || status==CB_MIDI_RT_CONTINUE){direct.explicit_stop=0;direct.transport_wait=1;}
            else if(status==CB_MIDI_RT_CLOCK && !direct.explicit_stop)direct.transport_wait=1;
        }
        /* While FM-1 leads, echoed clocks aren't independent transport
           evidence. Its own Stop (including pending send) gates the read. */
        /* The realtime packet has not reached the LED transport state yet.
           Retire immediately so a footer in the same drain cannot publish. */
        if(status==CB_MIDI_RT_START || status==CB_MIDI_RT_CONTINUE || status==CB_MIDI_RT_CLOCK)direct_playing_edge();
        else if(direct_wave_blocked() && direct_wave_job())direct_wave_defer();
    }
    if(cin==11)hub_formant_cc(status,key,v);   /* Track 8's knobs, for its Formant page */
    if(cin>=4 && cin<=7){
        unsigned count=cin==4?3:cin-4;
        if(!direct.quiet)for(unsigned i=0;i<count;i++)direct_byte((uint8_t)(pkt>>(8+i*8)));
        else direct.quiet=plat_ms()+250;
        return 1;
    }
    if(cin==10 && status==0xab && ((key==126 && v>=80 && v<=88) || ((key==124 || key==125) && v<128))){
        unsigned mask=key==126 ? (v==80?0:1u<<(v-81)) : ((key-124)<<7)|v;
        if(mask!=direct.bp_mask){
            /* Removing the last lane is an explicit end to the Buddy Play input.
               A nonzero lane change/temporary preset lookup is not. */
            if(!mask)hp_buddy_leave();
            direct.bp_ready=0;
            if(direct.job==DR_PLAY_SETTINGS || direct.job==DR_PLAY_NAMES)direct_fail("Rhythm track changed");
            bp_store_cancel_recall();
            direct.bp_auto=mask!=0;
            if(mask)direct_status("Finding presets in pack");
            cb_dirty=1;
        }
        if(mask)hub_reset();   /* 08blunt.mod owns the pads now, not Buddy Grid */
        direct.bp_mask=mask;direct.bp_last=plat_ms();return 1;
    }
    /* Buddy Grid's engines without the bridge (hub-engines.h). Only Buddy Grid sends AF 119,
       so it also ends a Buddy Play session that 08blunt.mod left behind. */
    if(cin==10 && status==CB_GRID_CTRL_STATUS && key==CB_AF_TRACK_FOCUS_KEY && v>=9 && v<=15 && direct.bp_mask && !cb_module_view){
        direct.bp_mask=direct.bp_ready=direct.bp_auto=0;
        if(direct.job==DR_PLAY_SETTINGS || direct.job==DR_PLAY_NAMES){direct_end();direct.quiet=plat_ms()+250;}
        bp_store_cancel_recall();cb_dirty=1;
    }
    if(cin==10 && !cb_module_view && hub_event(status,key,v))return 1;
    /* 08blunt.mod's keyboard (Note on the Rhythm): Buddy Grid's channel-6 poly pressure,
       key 24 + semitone with the velocity (0 releases), key 127 = 63 / 65 octave down / up. */
    /* 08blunt.mod's Rhythm knobs: AF 80+knob, 64 + detents (Buddy Grid's relative words);
       with Sample Rec held, knobs 1-4 are Pitch and 5-8 Mod at four ranges and speeds, AF 88-95. */
    /* Mixer held in 08blunt.mod, knob k (AF 48+k): a Buddy Play track's knob turns Output,
       since the FM-1 streams those tracks' Level; any other track's trim is set directly. */
    if(cin==10 && status==CB_GRID_CTRL_STATUS && key>=CB_AF_KIT_PAD_FIRST && key<=CB_AF_KIT_PAD_LAST && direct.bp_mask && v>=1 && v<=127){
        unsigned k=key-CB_AF_KIT_PAD_FIRST;
        int d=(int)v-64;
        if(direct.bp_mask&(1u<<k)){
            int t=direct.bp_out_turn+d;
            direct.bp_out_turn=(int8_t)(t<-100?-100:t>100?100:t);
        }else{
            int level=(int)mixer_level[k]+d;
            direct_track_level(k,(unsigned)(level<0?0:level>100?100:level));
        }
        return 1;
    }
    if(cin==10 && hub_mixer_event(status,key,v))return 1;
    if(cin==10 && status==CB_GRID_CTRL_STATUS && key>=CB_AF_BP_STEP_FIRST && key<=CB_AF_BP_STEP_LAST && direct.bp_mask && v>=1 && v<=127){
        int t=direct.bp_turn[key-CB_AF_BP_STEP_FIRST]+(int)v-64;
        direct.bp_turn[key-CB_AF_BP_STEP_FIRST]=(int8_t)(t<-100?-100:t>100?100:t);
        return 1;
    }
    if(cin==10 && status==CB_GRID_KNOB_STATUS && direct.bp_mask){
        if(key==127){if(v==63 || v==65)direct.bp_pad_octave+=v==65?1:-1;}
        else if(key>=24 && key<=48){
            unsigned bit=1u<<(key-24);
            if(v){direct.bp_pads|=bit;direct.bp_pad_vel[key-24]=(uint8_t)v;}
            else direct.bp_pads&=~bit;
        }
        return 1;
    }
    if(cb_module_view && status==CB_GRID_CTRL_STATUS && (key==CB_AF_MIXER_VOL || key==CB_AF_MIXER_MUTE || key==CB_AF_MIXER_SELECT || key==CB_AF_TRACK_FOCUS_KEY))return 1;
    if(cin==10 && status==CB_GRID_CTRL_STATUS && (key==CB_AF_MIXER_VOL || key==CB_AF_MIXER_MUTE) && v<128){
        if(key==CB_AF_MIXER_MUTE)direct.kit_held=(direct.kit_held&128)|v;
        else direct.kit_held=(direct.kit_held&127)|((v&1)<<7);
        if(cb_direct_kit && cb_page==CB_KIT)cb_kit_dirty=1;
        return 1;
    }
    if(cin==10 && status==CB_GRID_CTRL_STATUS && key==CB_AF_MIXER_SELECT && v>=1 && v<=8){
        direct.kit_hit=v-1;direct.wanted=0;
        if(!cb_direct_kit || cb_page!=CB_KIT){
            /* Reopening after another view requires a fresh pack check. */
            direct.kit_ready=0;cb_direct_kit=1;cb_enter(CB_KIT);
        }
        if(direct.known_project && !direct.kit_ready && !direct.kit_loading && !direct.kit_pending && !direct_writing()){
            if(direct.job!=DR_IDLE && !hpf_busy()){hpf_job_cut();direct_end();direct.quiet=plat_ms()+250;}
            direct.kit_pending=1;cb_dirty=1;
            if(direct_wave_blocked())direct_wave_waiting();
        }
        cb_kit_dirty=1;return 1;
    }
    if(status==CB_GRID_CTRL_STATUS && key==CB_AF_TRACK_FOCUS_KEY){
        if(direct.swap_active)direct_swap_retire();
        if(direct.kit_loading){direct_end();direct.quiet=plat_ms()+250;}
        direct.kit_pending=direct.kit_loading=0;
        if(v>=1 && v<=8){
            direct.wanted=v;direct_cached(v-1);
            if(direct_wave_blocked())direct_wave_waiting();
        }
        else if(v>=9 && v<=15){
            direct.wanted=0;
            if(direct.job!=DR_IDLE && !direct_writing() && !hpf_busy()){hpf_job_cut();direct_end();direct.quiet=plat_ms()+250;}
        }
        return 1;
    }
    /* #520: Buddy Grid repeats the applied slot (bit 6 flips on every load) while it
       runs, also after a replug. A new value is an applied notice like the Program
       Change; an unchanged one, or the first after a queued request, is not. */
    unsigned beacon_edge=0,beacon_first=0;
    if(status==CB_GRID_CTRL_STATUS && key==CB_AF_APPLIED_PROJECT && v<128){
        unsigned seen=direct.beacon,hold=direct.beacon_hold,base=direct.beacon_base;
        direct.beacon=(uint8_t)(v|128);direct.beacon_hold=direct.beacon_base=0;
        if(seen==direct.beacon || hold || (!seen && base==direct.beacon) || (!seen && direct.known_project && direct.project==(v&63)))return 1;
        status=0xcf;key=v&63;beacon_edge=1;beacon_first=!seen;
    }
    if(status==0xcf && key>=64){
        sb_guide_project_edge(key,beacon_first);cb_song_context_changed();
        direct.beacon_hold=!direct.beacon;
        /* A queued change need not emit a second notice at commit. Never
           reuse the old kit or treat the target as already applied. */
        hub_layout_project_edge();hp_queue_park();hub_formant_project_edge(0);
        if(direct.kit_loading || (direct.job>=DR_SETTINGS && direct.job<=DR_WAVE)){
            direct_end();direct.quiet=plat_ms()+250;
        }
        rs_cancel();
        direct_retire_bp_project();
        direct_retire_wave();direct_kit_clear();direct_cache_clear();direct.known_project=direct.have_map=direct.live_mask=direct.wanted=0;
        if(direct.job>=DR_KNOB_READ)direct_fail("Project changed - tap again");
    }
    if(status==0xcf && key<64){
        sb_guide_project_edge(key,beacon_first);cb_song_context_changed();
        if(direct.parts_parked==PARTS_QUEUED){hub_formant_pack_retire();hp_pack_park();}
        else hub_formant_project_edge(1);
        direct_retire_wave();direct_kit_clear();direct_cache_clear();
        direct_retire_bp_project();
        for(unsigned i=0;i<8;i++)mixer_level[i]=100;   /* the new project brings its own levels */
        mixer_dirty=1;
        direct.project=key;direct.known_project=1;direct.parts_parked=0;direct.have_map=direct.live_mask=direct.wanted=0;
        if(direct.job!=DR_IDLE && !direct_writing())direct_fail("Project changed - tap again");
        hpf_project();   /* the parts in RAM were the old project's; load this one's */
        if(beacon_edge)return 1;
        direct.beacon=0;  /* the next beacon for this slot only confirms it */
    }
    /* The hardware publishes coarse Start/Length on its native track channel.
       Fine CC 86/87 are not the displayed 7-bit markers. A shared channel
       cannot name a single row; don't apply its value to an arbitrary lane. */
    if((status&240)==176 && (key==22 || key==23) && direct.have_pack && v<128){
        unsigned row=8;
        for(unsigned i=0;i<8;i++)if(direct.channels[i]==(status&15)){
            if(row<8)return 1;
            row=i;
        }
        if(row<8){
            if(direct.have_map && direct.known_project){
                uint8_t *marker=key==22?&direct.start[row]:&direct.length[row];
                *marker=(uint8_t)v;
                if(cb_page==CB_DRUM && cb_direct_view==1 && cb_kit_pack==direct.pack &&
                   cb_drum_track==row && cb_drum_slot==direct.slot[row]){
                    if(key==22)cb_start=(uint8_t)v;else cb_length=(uint8_t)v;
                    cb_dirty=1;
                }
            }
            return 1;   /* a native drum CC must not also reach an FM-1 synth on this channel */
        }
    }
    if((status&240)==176 && key==8 && direct.have_pack && v<128){
        unsigned matches=0;
        for(unsigned i=0;i<8;i++)if(direct.channels[i]==(status&15))matches|=1u<<i;
        if(matches&(matches-1u)){
            /* One native CC on a shared channel does not identify the row.
               Keep the uncertainty through saved-map reads, until a new
               applied project or unique-channel observation proves it. */
            if(direct.known_project){
                for(unsigned i=0;i<8;i++)if(matches&(1u<<i)){
                    direct.live_slot[i]=255;direct.live_mask|=1u<<i;
                    if(direct.have_map)direct.slot[i]=255;
                    direct_cache_drop(i);
                }
                if(direct.wanted && (matches&(1u<<(direct.wanted-1))))direct.wanted=0;
                if(direct.kit_loading || ((direct.job==DR_NAMES || direct.job==DR_WAVE) && (matches&(1u<<direct.row)))){
                    direct_end();direct.quiet=plat_ms()+250;
                }
                direct_kit_clear();
                if(cb_direct_view && (cb_page==CB_DRUM || direct.swap_active) && cb_drum_track<8 && (matches&(1u<<cb_drum_track)))direct_retire_wave();
                direct_status("Shared channel - sample unknown");cb_dirty=1;
            }
            return 1;
        }
        for(unsigned i=0;i<8;i++)if(matches&(1u<<i)){
            if(direct.have_map && cb_page==CB_DRUM && cb_direct_view==1 &&
               cb_kit_pack==direct.pack && cb_drum_track==i && cb_drum_slot!=v){
                /* Don't leave the previously verified peaks visible after a
                   live sample change. A new SD read requires another tap. */
                direct_retire_wave();direct_status("Sample changed - tap row");
            }
            if(direct.have_map && direct.slot[i]!=v){
                if(direct.kit_loading){direct_end();direct.quiet=plat_ms()+250;}
                direct_kit_clear();
            }
            if(direct_cache[i].valid && direct_cache[i].slot!=v)direct_cache_drop(i);
            direct.live_slot[i]=v;direct.live_mask|=1u<<i;
            if(direct.have_map){
                if(i==direct.row && direct.slot[i]!=v &&
                   (direct.job==DR_NAMES || direct.job==DR_WAVE)){
                    /* Drain the old slot's reply, then read the latest requested row. */
                    if(!direct.wanted)direct.wanted=i+1;
                    direct_end();
                    direct.quiet=plat_ms()+250;
                }
                direct.slot[i]=v;
            }
        }
    }
    return 0;
}
/* Non-file MIDI continues through the usual instrument input handler. Bound
   each drain; the BSP holds the next bulk packet while its raw ring is full. */
static int direct_next(uint32_t *pkt,uint32_t *from,unsigned *budget){
    if(plat_midi_in(pkt,0)){*from=plat_midi_in_from();return 1;}
    if(direct.raw)while(*budget && plat_usb_host_rx(pkt)){
        --*budget;
        dock_diag_midi(*pkt,DD_RX);
        if(!direct_event(*pkt)){*from=TO_USB;return 1;}
    }
    return 0;
}
