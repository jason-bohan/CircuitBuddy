/* SPDX-License-Identifier: MPL-2.0 */
#include "slot-colours.h"
#define MIXER_RGB(i,r,g,b) RGB(r,g,b),
static const uint16_t mixer_palette[8]={BUDDY_SLOT_PALETTE(MIXER_RGB)};
#undef MIXER_RGB
static void panel_fm1_settings(void){
    if(panel_last_layout!=CB_LAYOUT_FM1_SETTINGS){
        lcd_fill(0,0,240,240,C_BLACK);
        panel_last_layout=CB_LAYOUT_FM1_SETTINGS;
        panel_header("FM-1","SETTINGS",P_SKY,"");
        panel_title("FM-1 settings","");
        panel_keys(PK("SEL","Change",P_SKY),PK("TURN","Select",P_SKY),PK("HOME","Back",0));
    }
    static const char *const boosts[MIXER_BOOST_STEPS]={"0 dB","+3 dB","+6 dB","+9 dB","+12 dB"};
    const char *const names[]={"Wireless Display","USB Mode","Output Boost"};
    const char *values[]={phone_enabled?"ON":"OFF",plat_usb_host_state()==USBH_OFF?"DEVICE":"HOST",
        boosts[mixer_boost<MIXER_BOOST_STEPS?mixer_boost:0]};
    for(unsigned i=0;i<3;i++){
        unsigned active=i==settings_selected;
        cv_begin(224,41,active?panel_mix(P_STAGE,P_SKY,14):P_STAGE);
        panel_frame(0,0,224,41,active?P_SKY:P_RULE);
        cv_text(8,8,&FONT_XS,names[i],active?P_SKY:P_TEXT);
        cv_text(215-text_w(&FONT_XS,values[i]),8,&FONT_XS,values[i],P_TEXT);
        if(i==2)cv_text(8,24,&FONT_T,"Whole FM-1 output, soft clip",mixer_boost?P_MINT:P_GRAY);
        else if(i)cv_text(8,24,&FONT_T,direct_label(),direct.connected?P_MINT:P_GRAY);
        else cv_text(8,24,&FONT_T,"Bluetooth display link",P_GRAY);
        cv_blit(8,55+49*i);
    }
}
static void panel_master_mixer(void){
    if(mixer_open==CB_OVERLAY_SETTINGS){panel_fm1_settings();return;}
    static const char *const engine[]={"Empty","Drum kit","WTS","Resample","Bass","Chord","FM","Organ","Formant"};
    static unsigned previous_strip[8],previous_return,previous_notice;
    unsigned full=panel_last_layout!=CB_LAYOUT_MIXER;
    if(full){
        lcd_fill(0,0,240,240,C_BLACK);
        panel_last_layout=CB_LAYOUT_MIXER;
        panel_header("BUDDY","MIXER",P_MINT,"RHYTHM OUT");
        panel_title("Master mixer","PAN: WTS 3-8");
    }
    /* The Mixer overlay returns before cb_band_frame. Surface a native
       trim refusal on the actual Mixer, not just the underlying page. */
    unsigned notice=direct.connected && direct_trim_refusal()?cb_band_rev:0;
    if(full || previous_notice!=notice){
        previous_notice=notice;
        if(notice){
            cv_begin(240,30,C_BLACK);cv_rect(0,0,240,1,P_WARN);
            cv_text(8,6,&FONT_XS,cb_band,P_WARN);cv_blit(0,206);
        }else panel_keys(PK("SEL","Slot",P_SKY),PK("K1","Level",P_SKY),PK("K2","Output",P_MINT));
    }
    for(unsigned i=0;i<8;i++){
        unsigned type=cb_rack[3*i],active=i==mixer_selected;
        unsigned stamp=(mixer_ink[i]<<16)|(mixer_fader(i)<<13)|(type<<8)|(active<<7)|mixer_level[i];
        unsigned pan=mixer_can_pan(i)?mixer_pan[i-2]:255u;
        stamp|=pan<<24;
        if(!full && previous_strip[i]==stamp)continue;
        previous_strip[i]=stamp;
        uint16_t color=mixer_palette[mixer_ink[i]];
        char number[8],value[12];
        panel_value(number,"",i+1,"");
        cv_begin(109,28,active?panel_mix(P_STAGE,color,12):P_STAGE);
        panel_frame(0,0,109,28,active?color:P_RULE);
        cv_text(4,2,&FONT_T,number,color);
        cv_text(17,2,&FONT_XS,engine[type],type?P_TEXT:P_GRAY);
        if(pan!=255u){
            char pan_value[12];
            if(pan==100)cv_text(104-text_w(&FONT_T,"C"),2,&FONT_T,"C",P_GRAY);
            else{
                panel_value(pan_value,pan<100?"L":"R",pan<100?100-pan:pan-100,"");
                cv_text(104-text_w(&FONT_T,pan_value),2,&FONT_T,pan_value,P_MINT);
            }
        }
        if(mixer_fader(i)){
            panel_value(value,"",mixer_level[i],"%");
            cv_rect(6,20,63,3,P_RULE);
            cv_rect(6,20,63*mixer_level[i]/100,3,color);
            cv_text(104-text_w(&FONT_T,value),14,&FONT_T,value,color);
        }else if(type)cv_text(17,15,&FONT_T,"Rhythm mixer",P_GRAY);
        cv_blit(8+115*(i/4),49+31*(i%4));
    }
    if(!full && previous_return==mixer_return)return;
    previous_return=mixer_return;
    char send[12];panel_value(send,"",mixer_return,"%");
    cv_begin(224,30,P_STAGE);
    cv_text(4,0,&FONT_XS,"FM-1 output",P_TEXT);
    cv_text(218-text_w(&FONT_XS,send),0,&FONT_XS,send,P_SKY);
    cv_rect(4,20,216,4,P_RULE);cv_rect(4,20,216*mixer_return/100,4,P_SKY);
    cv_blit(8,175);
}
