/* SPDX-License-Identifier: MPL-2.0 */
/* The source page stays active for audio, MIDI and transport under this overlay.
 * Slots 1..7 are bridge wire slots; slot 8 is a local engine. Kind 0 is unavailable. */
enum { CB_ARP_OFF, CB_ARP_UP, CB_ARP_DOWN, CB_ARP_UP_DOWN, CB_ARP_MODE_COUNT };
struct cb_arp_target { unsigned slot, kind; };
struct cb_arp_overlay { unsigned open; struct cb_arp_target target; };

static int cb_arp_same(struct cb_arp_target a,struct cb_arp_target b){
    return a.slot==b.slot && a.kind==b.kind;
}

static unsigned cb_arp_value(struct cb_arp_target target){
    if(target.kind==4)return bass_lane[target.slot==1?BASS_TRACK_TWO_SLOT:target.slot-2].patch.arp;
    return target.kind?synth_arp_mode(target.slot,target.kind):CB_ARP_OFF;
}

static int cb_arp_close(struct cb_arp_overlay *panel){
    int opened=!!panel->open;
    panel->open=0;
    return opened;
}

static void cb_arp_toggle(struct cb_arp_overlay *panel,struct cb_arp_target focus){
    if(panel->open && cb_arp_same(panel->target,focus)){cb_arp_close(panel);return;}
    panel->target=focus;
    panel->open=1;
}

static int cb_arp_focus_changed(struct cb_arp_overlay *panel,struct cb_arp_target focus){
    if(!panel->open || cb_arp_same(panel->target,focus))return 0;
    return cb_arp_close(panel);
}

static int cb_arp_adjust(struct cb_arp_overlay *panel,struct cb_arp_target focus,int ticks){
    if(!panel->open || !focus.kind || !cb_arp_same(panel->target,focus) || !ticks)return 0;
    unsigned old=cb_arp_value(focus);
    if(old>=CB_ARP_MODE_COUNT)return 0;
    int next=(int)old+(ticks>3?3:ticks< -3?-3:ticks);
    unsigned mode=cb_bound(next,CB_ARP_MODE_COUNT-1);
    if(mode==old)return 0;
    if(focus.kind==4){
        if(focus.slot==1){
            if(!direct.connected || direct.parts_parked || !cb_track_two_bass_panel() || hub_focus!=1)return 0;
            struct bass_lane *lane=&bass_lane[BASS_TRACK_TWO_SLOT];
            lane->patch.arp=(uint8_t)mode;lane->origin=bass_clock_steps;cb_dirty=1;
            return 1; /* Never emit a legacy rack/Base WTS patch. The next parts SAVE owns recall. */
        }
        if(bass_slot!=focus.slot-2)return 0;
        bass_lane[bass_slot].patch.arp=mode;
        bass_lane[bass_slot].origin=bass_clock_steps;
        cb_bass_patch();
    }else{
        if(focus.kind==8 && direct.connected)return hf_arp_set(mode);
        if(!synth_arp_set(focus.slot,focus.kind,mode))return 0;
        if(focus.slot<8){
            uint8_t m[]={240,125,67,66,109,focus.slot,focus.kind,mode,247};
            plat_sysex_send(m,sizeof m);
        }
    }
    return 1;
}

static void cb_draw_arp_overlay(const struct cb_arp_overlay *panel){
    if(!panel->open)return;
    static const char *const names[]={"","","WTS","","BASS","CHORD","FM","ORGAN","FORMANT"};
    struct cb_arp_target target=panel->target;
    char lane[20]="LOCAL";
    if(target.slot<8)panel_value(lane,"SLOT ",target.slot+1,"");
    lcd_fill(0,0,240,240,C_BLACK);
    panel_header("FM-1","LOCAL ARP",P_SKY,target.kind?lane:"UNAVAILABLE");
    panel_title("Arpeggiator",names[target.kind]);
    if(!target.kind){
        panel_stage(80);
        cv_text(10,15,&FONT_B,"Select a synth",P_TEXT);
        cv_text(10,45,&FONT_XS,"Open its engine or roll",P_GRAY);
        cv_blit(8,50);
        panel_keys(PK("ARP","Back",0),PK("HOME","Back",0),PN);
        return;
    }
    static const char *const labels[]={"Off","Up","Down","Up-down"};
    unsigned mode=cb_arp_value(target);
    if(mode>=CB_ARP_MODE_COUNT)mode=CB_ARP_OFF;
    /* Only the selected order is known here. The contour is a static
     * illustration, not a note display, a step counter or a live playhead. */
    static const uint8_t contour[3][8]={
        {0,1,2,3,4,5,6,7}, {7,6,5,4,3,2,1,0}, {0,2,4,6,4,2,0,2}
    };
    panel_stage(101);
    cv_text(9,7,&FONT_XS,"ORDER PREVIEW",P_GRAY);
    cv_text(215-text_w(&FONT_B,labels[mode]),5,&FONT_B,labels[mode],mode?P_SKY:P_GRAY);
    cv_rect(8,26,208,1,P_RULE);
    for(unsigned row=0;row<3;row++)cv_rect(10,38+(int)row*16,204,1,P_RULE);
    if(mode==CB_ARP_OFF){
        for(int x=18;x<=202;x+=13)cv_rect(x,54,5,1,P_GRAY);
    }else{
        const uint8_t *points=contour[mode-1];
        for(unsigned i=1;i<8;i++){
            int x=19+26*(int)i,y=72-5*points[i],py=72-5*points[i-1];
            cv_line(x-26,py,x,y,P_SKY);cv_line(x-26,py+1,x,y+1,P_SKY);
        }
        for(unsigned i=0;i<8;i++){
            int x=19+26*(int)i,y=72-5*points[i];
            cv_rect(x-2,y-2,5,5,P_SKY);
        }
    }
    static const char *const chips[]={"OFF","UP","DOWN","UP/DOWN"};
    for(unsigned i=0;i<CB_ARP_MODE_COUNT;i++){
        int x=8+53*(int)i,w=48;
        if(i==mode)cv_rect(x,82,w,15,panel_mix(P_STAGE,P_SKY,27));
        panel_frame(x,82,w,15,i==mode?P_SKY:P_RULE);
        cv_text(x+(w-text_w(&FONT_T,chips[i]))/2,82,&FONT_T,chips[i],i==mode?P_TEXT:P_GRAY);
    }
    cv_blit(8,52);
    panel_control(0,"RATE (FIXED)","1/16",-1,P_GRAY);
    panel_control(1,"GATE (FIXED)","73%",-1,P_GRAY);
    panel_keys(PK("SELECT","Order",P_SKY),PK("ARP","Back",0),PK("HOME","Back",0));
}
