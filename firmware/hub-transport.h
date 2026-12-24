/* SPDX-License-Identifier: MPL-2.0 */
#include "cb-protocol.h"
/* FM-1 Play on the hub (#729): the FM-1 hosts the Rhythm and no laptop bridge runs.

   Over the bridge, FM-1 Play sends AF 117 2 and web/jacquard-live.js transport() starts the
   Rhythm with Start plus its own MIDI clock. On the hub nothing answered that word. Measured on
   the real 7474 guest (#729): a lone Start (FA) is echoed but doesn't run the Rhythm; Start plus
   external clocks (F8) does, and Stop (FC) then stops it with no echo. A lone Stop, or a short
   clock burst then Stop, does not stop a transport started from the Rhythm's own panel.

   So on the hub FM-1 Play makes the FM-1 the clock leader:
   - Play with the Rhythm stopped sends Start, then a clock at the last tempo observed from the
     Rhythm's clock (bass_period; 120 BPM if unknown; a tempo changed while stopped isn't seen), and feeds that one stream to the FM-1's own
     clock users (LEDs, Bass, Visualizer, hub parts, kit layout), as if the Rhythm sent it.
   - While the FM-1 leads, realtime bytes from the Rhythm are dropped, so its echoes don't
     advance anything twice; a Stop from the Rhythm (its panel) ends the lead.
   - Play again sends Stop and stops the clock, and the FM-1's own users get Stop even if the
     Rhythm sends none: held part notes end, REC and a queued Fill stop.
   - Play while the Rhythm runs on its own clock changes nothing and says to stop it there.
   - A Stop the USB queue can't take yet is kept: no more clocks, the FM-1's own users stop at
     once, and Stop goes out as soon as there is room; PLAY waits for it.
   - Unplugging ends the lead (and drops a pending Stop); nothing is sent on the next connection.
   Static RAM: 7 bytes. */
enum { HT_IDLE, HT_LEAD, HT_STOPPING };
static uint8_t ht_lead;      /* HT_*: HT_STOPPING is a Stop still waiting for USB room */
static uint16_t ht_period;   /* the clock's period while leading, microseconds */
static uint32_t ht_due;      /* when the next clock is due, plat_ms()*1000 (wraps; compared by difference) */

static void ht_local(unsigned status){
    cb_led_realtime(status);bass_clock(status);vz_clock(status);hp_clock(status);hub_layout_clock(status);
}
static int ht_send(unsigned status){
    if(!plat_midi_out_room(TO_USB))return 0;
    plat_midi_send(15u|(status<<8),TO_USB);   /* CIN F: a single realtime byte */
    return 1;
}
/* Only a successfully queued leader Stop, or a received FC, establishes
   Stop evidence. A refused send must keep the SD and takeover gates closed. */
static void ht_sent_stop(void){
    direct.explicit_stop=1;direct.transport_wait=0;
}
static void ht_end(int send){
    if(ht_lead!=HT_LEAD)return;
    ht_lead=send && !ht_send(252)?HT_STOPPING:HT_IDLE;
    if(send && ht_lead==HT_IDLE)ht_sent_stop();
    ht_local(252);
    cb_led_last_transport=0;   /* its own clocks: not a Rhythm still running */
}
/* Start only: a deferred Kit REC+PLAY must never toggle an existing lead. */
static int hub_transport_start(void){
    if(!direct.connected)return 0;
    if(ht_lead==HT_STOPPING){direct_status("Stopping - try again");return 1;}
    if(ht_lead==HT_LEAD)return 1;
    /* Use the same current-link evidence as the SD clients. An idle clock
       after confirmed Stop does not mean running; silence alone is not Stop. */
    if(lib_playing()){
        direct_status("Stop on the Rhythm");return 1;
    }
    /* A deliberate SAVE can remain in flight after HOME. Do not let a
       local Start abort preflight, interrupt a write or invalidate readback.
       The take chooser and automatic knob recall are not confirmed saves. */
    if(ks_saving()){direct_status("Finish knob SAVE first");return 1;}
    if(rs_busy()){direct_status("Finish take SAVE first");return 1;}
    if(!hpf_prepare_play())return 1;   /* automatic recall defers, explicit parts SAVE wins */
    /* A deliberate FM-1 Play must close its ordinary read lease before
       sending Start. Never try to start through a queued file-session end. */
    rs_prepare_play();
    lib_prepare_play();
    if(direct.job==DR_PLAY_NAMES)direct_play_defer();
    if(direct.job==DR_KNOB_READ && !bp_ks.verify)bp_store_defer_read();
    if(direct_wave_job())direct_wave_defer();
    if(direct.close_pending){direct_status("USB busy - try again");return 1;}
    float us=bass_period*(1000.0f/264.6f);              /* bass_period: a sixteenth, in audio frames */
    if(!(us>=10000.0f))us=10000.0f;                     /* 250 BPM .. 40 BPM */
    if(us>62500.0f)us=62500.0f;
    if(!ht_send(250)){direct_status("USB busy - try again");return 1;}
    ht_period=(uint16_t)(us+0.5f);
    ht_lead=HT_LEAD;ht_due=plat_ms()*1000u;                   /* the first clock goes out this frame */
    ht_local(250);
    return 1;
}
/* FM-1 Play on the hub; 0 when there is no direct link (the bridge's AF 117 2 then). */
static int hub_transport_play(void){
    if(!direct.connected)return 0;
    if(ht_lead==HT_LEAD){ht_end(1);return 1;}
    return hub_transport_start();
}
static void hub_transport_poll(void){
    if(!ht_lead)return;
    if(!direct.connected){if(ht_lead==HT_STOPPING)ht_lead=HT_IDLE;else ht_end(0);return;}
    if(ht_lead==HT_STOPPING){if(ht_send(252)){ht_lead=HT_IDLE;ht_sent_stop();}return;}
    const uint32_t now=plat_ms()*1000u;
    for(unsigned n=0;n<8 && (int32_t)(now-ht_due)>=0;n++){
        if(!ht_send(248))return;
        ht_local(248);
        ht_due+=ht_period;
    }
    if((int32_t)(now-ht_due)>=0)ht_due=now+ht_period;   /* far behind: don't burst */
}
/* The link was reset (direct-rhythm.h direct_poll_link), even if it is up again at once: the lead
   and a pending Stop belong to the old connection, so nothing more goes out on the new one. */
static void hub_transport_forget(void){
    if(ht_lead==HT_LEAD){ht_local(CB_MIDI_RT_STOP);cb_led_last_transport=0;}
    ht_lead=HT_IDLE;
}
/* A realtime byte from the Rhythm; 1 when the FM-1 leads and it is not passed on. */
static int hub_transport_in(unsigned status){
    if(!ht_lead){if(status==CB_MIDI_RT_STOP)cb_led_last_transport=0;return 0;}   /* its Stop beats older clocks */
    if(status==CB_MIDI_RT_STOP){if(ht_lead==HT_STOPPING)ht_lead=HT_IDLE;else ht_end(0);}   /* the Rhythm's own Stop */
    return 1;
}
/* Test probe "hub_transport_lead". */
static int hub_transport_lead(void){return ht_lead;}
