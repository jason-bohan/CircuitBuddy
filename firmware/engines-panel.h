/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_ENGINES_PANEL_H
#define CB_ENGINES_PANEL_H

static void panel_icon(unsigned type,uint16_t c){
    if(type==0 || type==4){for(unsigned i=0;i<8;i++)cv_rect(10+(i%4)*7,9+(i/4)*7,5,5,c);}
    else if(type==1){for(int x=0;x<27;x++){int y=17-(int)(6*fm_sinf(x/6.f))-x/9;cv_rect(10+x,y,2,2,c);}}
    else if(type==2){for(int deg=0;deg<360;deg+=8){
        float a=deg*.0174532925f;cv_rect(22+(int)(7*fm_cosf(a)),16+(int)(6*fm_sinf(a)),2,2,c);
    }cv_rect(21,15,3,3,c);}
    else if(type==6){for(unsigned k=0;k<4;k++){cv_rect(12+k*5,7,1,16,c);cv_rect(10+k*5,9+k*3,5,3,c);}}
    else if(type==5){for(unsigned i=0;i<3;i++)cv_rect(12+i*3,20-i*6,18,3,c);}
    else{cv_line(10,12,23,12,c);cv_line(23,12,34,24,c);cv_line(10,13,23,13,c);}
}
static void panel_engines(void){
    unsigned rack=cb_page==CB_SLOT;char section[20],right[20]="";
    if(rack){panel_value(section,"SLOT ",cb_slot_number+1,"");panel_value(right,"TRACK ",cb_slot_number+1,"");}
    panel_header(rack?section:"FM-1",rack?"ASSIGN":"ENGINES",P_SKY,right);
    panel_title("Choose an engine","");
    static const char *const names[]={"Drum kit","WTS","Resample","Bass","Sampler","Chord","FM","Organ","Formant"};
    static const char *const desc[]={"Rhythm drum sounds","Wavetable synth","Record the mix","Mono / Poly + arp","Whole sample or slices","One key plays a chord","Two-operator sine FM","Tonewheels and rotor","Rhythm track 8"};
    static const unsigned local[]={1,4,2,3,5,7,6};   /* name index; a rack row's kind is row+1 */
    unsigned selected=rack?(cb_slot_kind?cb_slot_kind-1:0):cb_engine_pick,first=selected>4?selected-4:0;
    for(unsigned i=0;i<5;i++){
        unsigned row=i+first,type=rack?(row<4?row:row+1):local[row];
        unsigned on=row==selected;
        uint16_t c=type==0||type==4?P_MINT:type==2?P_REC:type==6?P_WARN:P_SKY;
        cv_begin(224,30,on?panel_mix(C_BLACK,c,20):RGB(10,14,18));panel_frame(0,0,224,30,on?c:P_RULE);
        panel_icon(type,on?c:P_DIM);cv_text(44,0,&FONT_B,names[type],on?P_TEXT:P_GRAY);
        cv_text(44,15,&FONT_T,desc[type],P_GRAY);
        if(rack && on)cv_text(166,7,&FONT_T,"keeps notes",c);
        cv_blit(8,50+32*i);
    }
    panel_keys(PK("SELECT","Turn",0),PK("SEL",rack?"Assign":"Choose",P_SKY),PK("SEQ","Back",0));
}
static void panel_track_two_picker(void){
    panel_header("TRACK 2","ENGINE",P_SKY,"PILOT");
    panel_title("Choose an engine","");
    for(unsigned i=0;i<2;i++){
        unsigned on=t2_pick_choice==i;
        uint16_t c=on?P_SKY:P_RULE;
        cv_begin(224,30,RGB(10,14,18));panel_frame(0,0,224,30,c);
        panel_icon(i?3:1,on?c:P_DIM);
        cv_text(44,7,&FONT_B,i?"Bass":"Wavetable",on?P_TEXT:P_GRAY);
        if(t2_pick_phase==T2_PICK_READY && i==track_two_bass_armed)
            cv_text(165,8,&FONT_T,"ON FM-1",P_MINT);
        cv_blit(8,62+35*i);
    }
    cv_begin(224,30,C_BLACK);
    if(t2_pick_phase==T2_PICK_WAIT)cv_text(0,5,&FONT_T,"Waiting for the bridge",P_SKY);
    if(t2_pick_phase==T2_PICK_UNKNOWN)cv_text(0,5,&FONT_T,"Switch not confirmed",P_WARN);
    cv_blit(8,140);
    unsigned ready=t2_pick_phase==T2_PICK_READY;
    panel_keys(ready?PK("SELECT","Turn",0):PN,ready?PK("SEL","Choose",P_SKY):PN,
               t2_pick_phase==T2_PICK_WAIT?PN:PK("SEQ","Back",0));
}
#endif
