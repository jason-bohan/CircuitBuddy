/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_NAME_SESSION_H
#define CB_SONG_NAME_SESSION_H

#include "song-name-panel.h"

/* One mutable session for the panel and SM4. Keep the last proposal separate
 * so cancelling a subsequent edit never changes the confirmed draft. */
static struct song_name_editor song_edit;
static struct song_name_proposal song_draft;

static int cb_song_collision(void){
    /* A copy cannot silently reuse its source title. SM5 must additionally
     * recheck the full verified index before allocating or publishing an ID. */
    return (song_edit.intent==SONG_NAME_SAVE_AS || song_edit.intent==SONG_NAME_DUPLICATE) &&
        song_draft.length && song_edit.length==song_draft.length &&
        !memcmp(song_edit.text,song_draft.text,song_edit.length);
}

static int cb_song_controls(uint32_t buttons,uint32_t push,int sel,int k1,int k2){
    static unsigned releasing;
    const unsigned chord=(1u<<B_HOME)|(1u<<B_SAVE);
    if(!releasing && song_edit.state!=SONG_NAME_EDITING &&
       (buttons!=chord || !(push&(1u<<B_SAVE))))return 0;
    /* Encoder deltas accumulate until read, including during exit. */
    int k3=plat_enc(EN_K3);
    (void)plat_enc(EN_K4);
    if(releasing){
        releasing=buttons!=0;
        return 1;
    }
    if(song_edit.state!=SONG_NAME_EDITING){
        if(live_packs_overlay || cb_module_view ||
           mixer_open || vz_is_open() || t2_pick_phase || cb_track_fx || cb_arp_is_open() ||
           rs_picking() || rs_busy() || cb_record || track_capture){
            /* Never fall through to an unrelated page SAVE. */
            releasing=1;
            return 1;
        }
        if(song_name_begin(&song_edit,song_edit.epoch+1,SONG_NAME_SAVE,
                           song_draft.text,song_draft.length)==SONG_NAME_OK)app_redraw();
        return 1;
    }

    if(!push && !sel && !k1 && !k2 && !k3)return 1;
    if(k3)song_edit.intent=song_name_wrap(song_edit.intent,k3,SONG_NAME_DUPLICATE+1);
    song_panel_input(&song_edit,song_edit.epoch,sel,k1,k2,push,cb_song_collision());
    if(song_edit.state==SONG_NAME_CONFIRMED){
        song_name_take(&song_edit,song_edit.epoch,&song_draft);
        static const char notice[]="Name ready - RAM only";
        memcpy(cb_band,notice,sizeof notice);
        cb_band_until=(plat_ms()+2600u)|1u;
        cb_band_rev++;
    }
    releasing=song_edit.state==SONG_NAME_CLOSED;
    app_redraw();
    return 1;
}

static int cb_song_frame(void){
    if(song_edit.state!=SONG_NAME_EDITING)return 0;
    if(cb_dirty)song_panel_draw(&song_edit,cb_song_collision());
    return 1;
}
#endif
