/* SPDX-License-Identifier: MPL-2.0 */
enum { CB_OVERLAY_CLOSED, CB_OVERLAY_MIXER, CB_OVERLAY_SETTINGS };
static unsigned mixer_open,mixer_selected=1,mixer_dirty;
static uint8_t mixer_drawn_peaks[2];
static unsigned settings_selected,settings_back,settings_usb_previous;
static void mixer_report_overlay(void){
    uint8_t msg[]={240,125,67,66,107,4,mixer_open==CB_OVERLAY_MIXER,247};
    plat_sysex_send(msg,sizeof msg);
}
/* 107/9 report: all eight slot trims, then FM-1 Out (percent each). Sent on request
   (107/9 in), when the mixer opens and after any trim change, but at most every 40 ms:
   a knob turn sends a few frames, and the last one always carries its final value. */
static uint8_t mixer_trims_sent[9]={100,100,100,100,100,100,100,100,100};
static unsigned mixer_trims_force;
static uint32_t mixer_trims_at;
static void mixer_trims_step(void){
    uint8_t msg[16]={240,125,67,66,107,9};
    for(unsigned i=0;i<8;i++)msg[6+i]=mixer_level[i];
    msg[14]=(uint8_t)mixer_return;msg[15]=247;
    if(!mixer_trims_force && !memcmp(msg+6,mixer_trims_sent,9))return;
    if(plat_ms()-mixer_trims_at<40u || plat_sysex_send(msg,sizeof msg)<0)return;
    memcpy(mixer_trims_sent,msg+6,9);mixer_trims_force=0;mixer_trims_at=plat_ms();
}
static void hub_mixer_rack(void);
static void mixer_overlay(unsigned which){
    if(which==CB_OVERLAY_MIXER){
        hub_mixer_rack();
        /* Mixer replaces Track FX, but keeps the underlying editor and audio. */
        cb_track_fx=0;
        for(unsigned i=0;i<8;i++)if(cb_rack[3*i] && cb_rack[3*i+2]==2){mixer_selected=i;break;}
        mixer_trims_force=1;
    }
    mixer_open=which;mixer_dirty=1;mixer_report_overlay();app_redraw();
}
static void mixer_toggle(void){
    mixer_overlay(mixer_open==CB_OVERLAY_MIXER?CB_OVERLAY_CLOSED:CB_OVERLAY_MIXER);
}
static uint8_t mixer_ink[8]={0,1,2,3,4,5,6,7};
static unsigned mixer_fader(unsigned ch);
static uint8_t mixer_remote_mask;
static int hub_mixer_live(void);
static int hub_mixer_trim(unsigned ch,unsigned percent);
static void mixer_turn(unsigned ch,int delta){
    hub_mixer_rack();
    if(!mixer_fader(ch))return;
    unsigned next=cb_bound((int)mixer_level[ch]+delta,100);
    if(next==mixer_level[ch])return;
    if(cb_rack[3*ch]==1 || cb_rack[3*ch]==8){
        if(hub_mixer_live()){if(!hub_mixer_trim(ch,next))return;}   /* the hub: no bridge to trim them */
        else{
            uint8_t msg[]={240,125,67,66,107,6,ch,next,247};
            if(plat_sysex_send(msg,sizeof msg)<0)return;
        }
    }
    mixer_level[ch]=next;mixer_dirty=1;
}
static unsigned mixer_can_pan(unsigned ch){
    return ch>=2 && ch<8 && cb_rack[3*ch]==2 && track_kind[ch-2]==2;
}
static void mixer_pan_turn(unsigned ch,int delta){
    hub_mixer_rack();
    if(!mixer_can_pan(ch))return;
    unsigned next=cb_bound((int)mixer_pan[ch-2]+delta,200);
    if(next==mixer_pan[ch-2])return;
    mixer_pan[ch-2]=next;mixer_dirty=1;
}
static void mixer_message(const uint8_t *p,unsigned n){
    if(n==5 && p[4]==1)mixer_toggle();
    if(n==5 && p[4]==4)mixer_report_overlay();
    if(n==5 && p[4]==9)mixer_trims_force=1;
    /* 107/10 <pack> <project>: confirmed same-slot reload followed again.
       Restore only Buddy trims, not pan, return, rack, voices, or recording.
       Report the resulting trims with 107/9; never echo a Rhythm trim write. */
    if(n==7 && p[4]==10 && p[5]<32 && p[6]<64 && cb_project_id==(unsigned)p[5]*128u+p[6]){
        for(unsigned i=0;i<8;i++)mixer_level[i]=100;
        mixer_dirty=1;mixer_trims_force=1;
    }
    /* Read-only bench snapshot of the two bars actually sent to the LCD. */
    if(n==5 && p[4]==7){
        uint8_t msg[]={240,125,67,66,107,7,mixer_open,mixer_selected,cb_rack[3*mixer_selected],
            mixer_level[mixer_selected],mixer_return,mixer_drawn_peaks[0],mixer_drawn_peaks[1],247};
        plat_sysex_send(msg,sizeof msg);
    }
    if(n==7 && p[4]==5 && p[5]<128 && p[6]<2){
        mixer_remote_mask=p[5]|(p[6]<<7);mixer_dirty=1;
    }
    if(n==7 && p[4]==3 && p[5]<8 && mixer_open==CB_OVERLAY_MIXER)
        mixer_turn(p[5],(int)p[6]-64);
    if(n==7 && p[4]==8 && p[6]>0 && p[6]<128 && mixer_open==CB_OVERLAY_MIXER)
        mixer_pan_turn(p[5],(int)p[6]-64);
    if(n==7 && p[4]==2 && p[5]<8 && p[6]<8 && mixer_ink[p[5]]!=p[6]){
        mixer_ink[p[5]]=p[6];mixer_dirty=1;
    }
}
static unsigned mixer_fader(unsigned ch){
    unsigned type=cb_rack[3*ch];
    return (type>=2 && type<=7) || ((type==1 || type==8) && ((mixer_remote_mask>>ch)&1u));
}

static void phone_toggle(void);
static void mixer_glo_input(uint32_t buttons,uint32_t push){
    /* An overlay keeps sounding keys, transport and the source editor alive. */
    const unsigned glo=1u<<B_GLO,home=1u<<B_HOME,select=1u<<B_SEL;
    static unsigned glo_down,glo_long,home_down;
    static uint32_t glo_start;
    if(buttons==glo && push==glo){glo_down=1;glo_long=0;glo_start=plat_ms();}
    if(glo_down && (buttons&glo)){
        if(buttons!=glo)glo_down=0;
        else if(!glo_long && plat_ms()-glo_start>=700){
            glo_long=1;
            if(mixer_open==CB_OVERLAY_SETTINGS)mixer_overlay(settings_back);
            else{
                settings_back=mixer_open;settings_selected=0;
                mixer_overlay(CB_OVERLAY_SETTINGS);
            }
        }
    }
    if(glo_down && !(buttons&glo)){
        glo_down=0;
        if(!glo_long && !buttons)mixer_toggle();
    }
    if(mixer_open!=CB_OVERLAY_SETTINGS){home_down=0;return;}
    if(push==home && buttons==home)home_down=1;
    if(home_down && !(buttons&home)){
        // Exit on release: don't let HOME navigate the editor underneath.
        home_down=0;mixer_overlay(settings_back);return;
    }
    if(push==select && buttons==select){
        if(!settings_selected)phone_toggle();
        else if(settings_selected==2)mixer_boost=(mixer_boost+1u)%MIXER_BOOST_STEPS;
        else plat_usb_host(plat_usb_host_state()==USBH_OFF);
        mixer_dirty=1;
    }
    unsigned usb=plat_usb_host_state();
    if(usb!=settings_usb_previous){settings_usb_previous=usb;mixer_dirty=1;}
}

static void mixer_adjust(int sel,int k1,int k2){
    if(mixer_open==CB_OVERLAY_SETTINGS){
        unsigned next=cb_bound((int)settings_selected+sel,2);
        if(next!=settings_selected){settings_selected=next;mixer_dirty=1;}
        return;
    }
    if(sel || k1 || k2){
        mixer_selected=cb_bound((int)mixer_selected+sel,7);
        if(k1)mixer_turn(mixer_selected,k1);
        mixer_return=cb_bound((int)mixer_return+k2,100);mixer_dirty=1;
    }
}
