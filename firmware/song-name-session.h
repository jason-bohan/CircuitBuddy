/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_NAME_SESSION_H
#define CB_SONG_NAME_SESSION_H

#include "song-name-keyboard-panel.h"

/* One mutable session for the panel and SM4. Keep the last proposal separate
 * so cancelling a subsequent edit never changes the confirmed draft. */
static struct song_name_editor song_edit;
static struct song_name_proposal song_draft;

static struct song_name_keys song_pads;
static uint32_t song_held_on_exit;
static int song_strip;
static unsigned song_releasing;

/* Both panel and remote Buddy SAVE paths honor the same modal lease. */
static int cb_song_owns_input(void){
    return song_edit.state==SONG_NAME_EDITING || song_releasing;
}

/* The transport starts pad ownership only with an observed down-mask.
 * Merely displaying the map never invents a released keyboard. */
static inline enum song_name_result cb_song_pads_begin(uint32_t epoch,uint32_t held){
    if(song_held_on_exit)return SONG_NAME_INACTIVE;
    return song_keys_begin(&song_pads,&song_edit,epoch,held);
}

static inline enum song_name_result cb_song_pad(uint32_t epoch,unsigned pad,int down){
    uint32_t before=song_pads.held;
    enum song_name_result result=song_keys_event(&song_pads,&song_edit,epoch,pad,down);
    if(before!=song_pads.held){
        /* Even a refused insertion can change the held highlight. */
        if(down)song_strip=0;
        app_redraw();
    }
    return result;
}

/* Return still-held pads to the transport for suppression until release. */
static inline uint32_t cb_song_pads_end(uint32_t epoch){
    if(song_pads.epoch!=epoch)return 0;
    if(!song_pads.active){
        uint32_t pending=song_held_on_exit;
        song_held_on_exit=0;
        return pending;
    }
    uint32_t held=song_keys_retire(&song_pads,epoch);
    app_redraw();
    return held;
}

#include "song-grid.h"

static int cb_song_collision(void){
    /* A copy cannot silently reuse its source title. SM5 must additionally
     * recheck the full verified index before allocating or publishing an ID. */
    return (song_edit.intent==SONG_NAME_SAVE_AS || song_edit.intent==SONG_NAME_DUPLICATE) &&
        song_draft.length && song_edit.length==song_draft.length &&
        !memcmp(song_edit.text,song_draft.text,song_edit.length);
}

/* Only call for an already-observed project/link boundary. An unchanged
 * beacon or a plain HOME cancel is not a boundary. Nothing has been saved:
 * retire a stale active edit and discard its old unbound RAM-only proposal.
 * Keep any held-pad receipt until the input owner collects it. */
static void cb_song_context_changed(void){
    song_grid_reset();
    const unsigned active=song_edit.state!=SONG_NAME_CLOSED || song_pads.active;
    if(!active && !song_draft.length)return;
    if(active){
        if(song_pads.active)song_held_on_exit|=song_keys_retire(&song_pads,song_pads.epoch);
        song_name_cancel(&song_edit,song_edit.epoch);
        song_releasing=1;
    }
    memset(&song_draft,0,sizeof song_draft);
    static const char notice[]="Name reset - context changed";
    memcpy(cb_band,notice,sizeof notice);
    cb_band_until=(plat_ms()+2600u)|1u;
    cb_band_rev++;
    app_redraw();
}

/* Naming is not a recording control. Look at all observed capture owners,
 * not just the currently displayed track's REC lamp. Never allocate a part
 * or end a pass here; a native recording not reported to us is still unknown. */
static int cb_song_recording_busy(void){
    /* Kit bit 8 is ordinary transport, bit 4 is the replace preference. */
    if(cb_record || track_capture || t2_capture_active || (cb_kit_flags&3u) ||
       (cb_live_state>=HP_ARMED && cb_live_state<=HP_RECORDING))return 1;
    for(unsigned i=0;i<6;i++)
        if(cb_record_tracks[i].reported && cb_record_tracks[i].state)return 1;
    struct hp_dir *d=hp_table(0);
    return d && d->rec_slot && d->rec_state!=HP_IDLE;
}

static int cb_song_controls(uint32_t buttons,uint32_t push,int sel,int k1,int k2){
    const unsigned chord=(1u<<B_HOME)|(1u<<B_SAVE);
    song_grid_poll();
    if(!song_releasing && song_edit.state!=SONG_NAME_EDITING &&
       (buttons!=chord || !(push&(1u<<B_SAVE))))return 0;
    /* Encoder deltas accumulate until read, including during exit. */
    int k3=plat_enc(EN_K3);
    int k4=plat_enc(EN_K4);
    if(song_releasing){
        song_releasing=buttons!=0;
        return 1;
    }
    if(cb_song_recording_busy()){
        /* A remote REC notice can arrive during an edit. Cancel just the
         * active edit, preserve the confirmed draft, and let REC/PLAY work
         * again after the held naming controls have been released. */
        if(song_edit.state==SONG_NAME_EDITING){
            song_name_cancel(&song_edit,song_edit.epoch);
            if(song_pads.active)song_held_on_exit|=song_keys_retire(&song_pads,song_pads.epoch);
        }
        song_releasing=buttons!=0;
        static const char notice[]="Finish recording to name";
        memcpy(cb_band,notice,sizeof notice);
        cb_band_until=(plat_ms()+2600u)|1u;
        cb_band_rev++;
        app_redraw();
        return 1;
    }
    if(song_edit.state!=SONG_NAME_EDITING){
        /* Do not describe a RAM proposal as a save while an already-confirmed
           file transaction is pending, including preflight and readback. */
        if(hpf_busy() || ks_saving() || rs_busy()){
            song_releasing=1;
            static const char notice[]="Finish current SAVE to name";
            memcpy(cb_band,notice,sizeof notice);
            cb_band_until=(plat_ms()+2600u)|1u;
            cb_band_rev++;
            app_redraw();
            return 1;
        }
        if(live_packs_overlay || cb_module_view ||
           mixer_open || vz_is_open() || t2_pick_phase || cb_track_fx || cb_arp_is_open() ||
           rs_picking()){
            /* Never fall through to an unrelated page SAVE. */
            song_releasing=1;
            return 1;
        }
        if(song_name_begin(&song_edit,song_edit.epoch+1,SONG_NAME_SAVE,
                           song_draft.text,song_draft.length)==SONG_NAME_OK){
            song_strip=0;
            app_redraw();
        }
        return 1;
    }

    if(!push && !sel && !k1 && !k2 && !k3 && !k4)return 1;
    if(k4)song_strip=k4<0;
    if(k3)song_edit.intent=song_name_wrap(song_edit.intent,k3,SONG_NAME_DUPLICATE+1);
    song_panel_input(&song_edit,song_edit.epoch,sel,k1,k2,push,cb_song_collision());
    if(song_edit.state==SONG_NAME_CONFIRMED){
        song_name_take(&song_edit,song_edit.epoch,&song_draft);
        static const char notice[]="Name ready - RAM only";
        memcpy(cb_band,notice,sizeof notice);
        cb_band_until=(plat_ms()+2600u)|1u;
        cb_band_rev++;
    }
    song_releasing=song_edit.state==SONG_NAME_CLOSED;
    if(song_releasing && song_pads.active)
        song_held_on_exit=song_keys_retire(&song_pads,song_edit.epoch);
    app_redraw();
    return 1;
}

static int cb_song_frame(void){
    if(song_edit.state!=SONG_NAME_EDITING)return 0;
    if(cb_dirty){
        int blocked=cb_song_collision();
        if(song_strip)song_panel_draw(&song_edit,blocked);
        else song_keyboard_panel_draw(&song_edit,&song_pads,song_edit.epoch,blocked,song_grid.live);
    }
    return 1;
}
#endif
