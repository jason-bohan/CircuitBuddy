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
    if(target.kind==4)return bass_lane[target.slot-2].patch.arp;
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
        if(bass_slot!=focus.slot-2)return 0;
        bass_lane[bass_slot].patch.arp=mode;
        bass_lane[bass_slot].origin=bass_clock_steps;
        cb_bass_patch();
    }else{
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
    panel_header("ENGINE","ARP",P_SKY,target.kind?lane:"UNAVAILABLE");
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
    panel_stage(90);
    for(unsigned i=0;i<CB_ARP_MODE_COUNT;i++){
        int x=8+108*(i%2),y=8+40*(i/2);
        uint16_t ink=i==mode?P_SKY:P_GRAY;
        panel_frame(x,y,100,34,i==mode?P_SKY:P_RULE);
        if(i==mode)cv_rect(x+1,y+1,98,32,panel_mix(P_STAGE,P_SKY,25));
        cv_text(x+9,y+7,&FONT_B,labels[i],ink);
        if(i==mode)cv_rect(x+83,y+13,6,6,P_SKY);
    }
    cv_blit(8,52);
    panel_control(0,"SELECT Mode",labels[mode],-1,P_SKY);
    panel_control(1,"RATE","1/16",-1,P_GRAY);
    panel_keys(PK("ARP","Back",0),PK("HOME","Back",0),PN);
}
