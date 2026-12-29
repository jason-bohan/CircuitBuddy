/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_KIT_PANEL_H
#define CB_KIT_PANEL_H

struct panel_sample{char name[96];uint8_t peaks[200],pack;unsigned ms;};
static struct panel_sample panel_samples[8] PLAT_SPARE;
static void panel_remember_sample(unsigned ms){
    struct panel_sample *s=&panel_samples[cb_drum_track];
    s->pack=cb_kit_pack;memcpy(s->name,cb_drum_title,sizeof s->name);
    memcpy(s->peaks,cb_drum_peaks,sizeof s->peaks);s->ms=ms;
}
static const struct panel_sample *panel_kit_sample(unsigned i){
    const struct panel_sample *s=&panel_samples[i];
    return s->name[0] && s->pack==cb_kit_pack && !memcmp(s->name,cb_kit_names[i],panel_len(cb_kit_names[i])+1)?s:0;
}
static void panel_kit(unsigned force){
    static unsigned shape=255,edit=255,mask,hit,flags,readout=~0u;
    static uint8_t positions[8];
    static const uint8_t dock_positions[8]={20,21,22,23,28,29,30,31};
    unsigned dock=cb_direct_kit;
    const uint8_t *kit_positions=dock?dock_positions:cb_kit_positions;
    unsigned kit_flags=cb_kit_flags,kit_edit=dock?0:cb_layout_edit;
    unsigned kit_held=dock?direct.kit_held:cb_kit_held;
    unsigned kit_hit=dock?direct.kit_hit:cb_kit_hit;
    unsigned layout=force || shape!=cb_layout_shape || edit!=kit_edit || memcmp(positions,kit_positions,8);
    unsigned select=kit_edit?kit_edit-1:kit_hit;
    if(layout || flags!=kit_flags){
        char track[20];panel_value(track,"TRACK ",cb_slot_kind==1 && cb_slot_number>=2?cb_slot_number+1:1,"");
        const char *phase=kit_flags&2?"WAIT PAD":kit_flags&1?(kit_flags&8?"REC":"ARMED"):kit_flags&8?"PLAY":dock?"DOCK":track;
        panel_header("RHYTHM","KIT",(kit_flags&1)?P_REC:P_MINT,phase);
        panel_title(kit_edit?"Kit layout":"Finger drum kit",kit_flags&4?"REPLACE":"OVERDUB");
    }
    if(layout){lcd_fill(8,50,224,101,C_BLACK);memcpy(positions,kit_positions,8);}
    int left=7,right=0,top=3,bottom=0;
    for(unsigned i=0;i<8;i++){
        int x=positions[i]%8,y=positions[i]/8;
        if(x<left)left=x;
        if(x>right)right=x;
        if(y<top)top=y;
        if(y>bottom)bottom=y;
    }
    if(kit_edit){left=top=0;right=7;bottom=3;}
    int cw=228/(right-left+1),ch=100/(bottom-top+1),w=cw-4,h=ch-4;
    for(unsigned i=0;i<8;i++){
        if(!layout && !((mask^kit_held)&(1u<<i)) && (select==i)==(hit==i))continue;
        uint16_t c=panel_pad[i];unsigned down=kit_held&(1u<<i);
        cv_begin(w,h,down?c:panel_mix(C_BLACK,c,18));
        panel_frame(0,0,w,h,select==i?P_TEXT:panel_mix(C_BLACK,c,80));
        if(select==i)panel_frame(1,1,w-2,h-2,P_TEXT);
        char digit[4],name[96];cb_number(i+1,digit);
        cv_text(5,0,&FONT_B,digit,down?C_BLACK:c);
        panel_filename(dock?(direct.kit_ready?(direct.kit_names[i][0]?direct.kit_names[i]:"Empty"):""):cb_kit_names[i],name,w-8,&FONT_T);
        if(h>=30)cv_text(5,h-19,&FONT_T,name,down?C_BLACK:panel_mix(c,P_TEXT,30));
        const struct panel_sample *sample=dock?0:panel_kit_sample(i);
        if(sample && w>=49)for(int x=0;x<16;x++){
            int peak=(sample->peaks[(x*99/15)*2+1]-64)/10;
            if(peak>0)cv_rect(w-20+x,13-peak,1,2*peak,down?C_BLACK:c);
        }
        cv_blit(8+(positions[i]%8-left)*cw,50+(positions[i]/8-top)*ch);
    }
    if(!dock && cb_readout_until && !kit_edit && (layout || readout!=cb_readout_rev)){
        /* K-style readout of the Rhythm Start knob: target, parameter, ring and value. */
        uint16_t c=cb_readout[0]=='L'?P_LILAC:P_MINT;char value[8];cb_number(cb_readout_value,value);
        cv_begin(224,49,C_BLACK);cv_rect(0,0,224,1,P_RULE);panel_ring(0,8,21,cb_readout_value,c);
        const char *label=cb_readout_param==2?"DRIVE":cb_readout_param?"CUTOFF":"START";
        int x=cv_text(30,3,&FONT_XS,label,c);
        char target[40];panel_filename(cb_readout,target,214-x,&FONT_XS);
        cv_text(x+8,3,&FONT_XS,target,P_TEXT);cv_text(30,17,&FONT_M,value,P_TEXT);cv_blit(8,152);
    }else if(layout || hit!=select || flags!=kit_flags || readout!=cb_readout_rev){
        const struct panel_sample *sample=dock?0:panel_kit_sample(select);
        char name[96],ms[20]="";
        panel_filename(dock?direct_kit_label():cb_kit_names[select],name,165,&FONT_B);
        cv_begin(224,49,C_BLACK);cv_rect(0,0,224,1,P_RULE);
        if(sample && sample->ms)panel_value(ms,"",sample->ms," ms");
        cv_text(0,3,&FONT_B,name,P_TEXT);cv_text(224-text_w(&FONT_XS,ms),5,&FONT_XS,ms,P_GRAY);cv_blit(8,152);
        if(kit_edit){
            static const char *const layouts[]={"4 x 2","3-3-2","8 wide","2 x 4","Custom"};
            draw_text_box(8,174,224,&FONT_B,layouts[cb_layout_shape],P_MINT,0);
        }else if(sample){
            cv_begin(224,26,C_BLACK);panel_wave(sample->peaks,224,26,0,223,panel_pad[select]);cv_blit(8,176);
        }
        if(kit_edit)panel_keys(PK("PAD","Position",0),PK("PATTERN","Done",P_MINT),PN);
        else if(dock)panel_keys(PK("K1","Mode",P_MINT),PK("REC",kit_flags&1?"End":"Arm",P_REC),PK("HOME","Back",0));
        else panel_keys(PK("SEL","Edit sound",0),PK("REC","Arm",P_REC),PK("PLAY","Transport",0));
    }
    shape=cb_layout_shape;edit=kit_edit;mask=kit_held;hit=select;flags=kit_flags;readout=cb_readout_rev;
}
#endif
