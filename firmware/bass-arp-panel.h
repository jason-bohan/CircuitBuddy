/* SPDX-License-Identifier: MPL-2.0 */
/* Include after the Bass engine, cb_bass_patch() and shared panel primitives.
 * Overlay only: the source page stays active for audio, MIDI and transport.
 * The caller uses BASS_SLOTS for a non-Bass focus and routes edit input only
 * while the overlay owns it. Closing never calls the source page's enter path. */
enum { CB_ARP_OFF, CB_ARP_UP, CB_ARP_DOWN, CB_ARP_UP_DOWN, CB_ARP_MODE_COUNT };
struct cb_arp_overlay { unsigned open, slot; };

static int cb_arp_close(struct cb_arp_overlay *panel){
    int opened=!!panel->open;
    panel->open=0;
    return opened;
}

static void cb_arp_toggle(struct cb_arp_overlay *panel,unsigned focus){
    if(panel->open && panel->slot==focus){cb_arp_close(panel);return;}
    panel->slot=focus;
    panel->open=1;
}

static int cb_arp_focus_changed(struct cb_arp_overlay *panel,unsigned focus){
    if(!panel->open || panel->slot==focus)return 0;
    return cb_arp_close(panel);
}

static int cb_arp_adjust(struct cb_arp_overlay *panel,unsigned focus,int ticks){
    if(!panel->open || focus>=BASS_SLOTS || panel->slot!=focus || bass_slot!=focus || !ticks)return 0;
    struct bass_lane *lane=&bass_lane[focus];
    unsigned old=lane->patch.arp;
    if(old>=CB_ARP_MODE_COUNT)return 0;
    int next=(int)old+(ticks>3?3:ticks< -3?-3:ticks);
    unsigned mode=cb_bound(next,CB_ARP_MODE_COUNT-1);
    if(mode==old)return 0;
    lane->patch.arp=mode;
    lane->origin=bass_clock_steps;
    cb_bass_patch();
    return 1;
}

static void cb_draw_arp_overlay(const struct cb_arp_overlay *panel){
    if(!panel->open)return;
    unsigned slot=panel->slot;
    char lane[20]="LOCAL";
    if(slot<BASS_SLOTS-1)panel_value(lane,"SLOT ",slot+3,"");
    lcd_fill(0,0,240,240,C_BLACK);
    panel_header("ENGINE","ARP",P_SKY,slot<BASS_SLOTS?lane:"UNAVAILABLE");
    panel_title("Arpeggiator",slot<BASS_SLOTS?"BASS":"");
    if(slot>=BASS_SLOTS){
        panel_stage(80);
        cv_text(10,15,&FONT_B,"Select a Bass track",P_TEXT);
        cv_text(10,45,&FONT_XS,"Other engines unchanged",P_GRAY);
        cv_blit(8,50);
        panel_keys(PK("ARP","Back",0),PK("HOME","Back",0),PN);
        return;
    }
    static const char *const labels[]={"Off","Up","Down","Up-down"};
    unsigned mode=bass_lane[slot].patch.arp;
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
