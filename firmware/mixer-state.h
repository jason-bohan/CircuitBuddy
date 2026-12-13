/* SPDX-License-Identifier: MPL-2.0 */
static unsigned mixer_open,mixer_selected=1,mixer_dirty;
static void mixer_toggle(void){
    mixer_open=!mixer_open;mixer_dirty=1;app_redraw();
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
    static unsigned glo_down,glo_long;
    static uint32_t glo_start;
    if(push==(1u<<B_GLO)){glo_down=1;glo_long=0;glo_start=plat_ms();}
    if(glo_down && (buttons&(1u<<B_GLO)) && !glo_long && plat_ms()-glo_start>=700){
        glo_long=1;phone_toggle();mixer_dirty=1;
    }
    if(glo_down && !(buttons&(1u<<B_GLO))){
        glo_down=0;
        if(!glo_long){
            if(mixer_open || cb_rack[0])mixer_toggle();else phone_toggle();
        }
    }
}

static void mixer_adjust(int sel,int k1,int k2){
    if(sel || k1 || k2){
        mixer_selected=cb_bound((int)mixer_selected+sel,7);
        if(mixer_fader(mixer_selected))
            mixer_level[mixer_selected]=cb_bound((int)mixer_level[mixer_selected]+k1,100);
        mixer_return=cb_bound((int)mixer_return+k2,100);mixer_dirty=1;
    }
}
