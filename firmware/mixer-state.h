/* SPDX-License-Identifier: MPL-2.0 */
enum { CB_OVERLAY_CLOSED, CB_OVERLAY_MIXER, CB_OVERLAY_SETTINGS };
static unsigned mixer_open,mixer_selected=1,mixer_dirty;
static unsigned settings_selected,settings_back,settings_usb_previous;
static void mixer_overlay(unsigned which){
    mixer_open=which;mixer_dirty=1;app_redraw();
}
static void mixer_toggle(void){
    mixer_overlay(mixer_open==CB_OVERLAY_MIXER?CB_OVERLAY_CLOSED:CB_OVERLAY_MIXER);
}
static uint8_t mixer_ink[8]={0,1,2,3,4,5,6,7};
static void mixer_message(const uint8_t *p,unsigned n){
    if(n==5 && p[4]==1)mixer_toggle();
    if(n==7 && p[4]==2 && p[5]<8 && p[6]<8 && mixer_ink[p[5]]!=p[6]){
        mixer_ink[p[5]]=p[6];mixer_dirty=1;
    }
}
static unsigned mixer_fader(unsigned ch){
    unsigned type=cb_rack[3*ch];
    return type>=2 && type<=7;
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
        else plat_usb_host(plat_usb_host_state()==USBH_OFF);
        mixer_dirty=1;
    }
    unsigned usb=plat_usb_host_state();
    if(usb!=settings_usb_previous){settings_usb_previous=usb;mixer_dirty=1;}
}

static void mixer_adjust(int sel,int k1,int k2){
    if(mixer_open==CB_OVERLAY_SETTINGS){
        unsigned next=cb_bound((int)settings_selected+sel,1);
        if(next!=settings_selected){settings_selected=next;mixer_dirty=1;}
        return;
    }
    if(sel || k1 || k2){
        mixer_selected=cb_bound((int)mixer_selected+sel,7);
        if(mixer_fader(mixer_selected))
            mixer_level[mixer_selected]=cb_bound((int)mixer_level[mixer_selected]+k1,100);
        mixer_return=cb_bound((int)mixer_return+k2,100);mixer_dirty=1;
    }
}
