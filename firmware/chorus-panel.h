/* SPDX-License-Identifier: MPL-2.0 */
/* Chorus insert page (FX), 240 x 240, panel system. Revamp by Claude Code of
 * Codex's first page, which drew a grey hardware-style button strip whose
 * label sat above its own bar.
 *
 * The stage shows what the chorus does: the delay sweep of the left and right
 * channels over three seconds (one for I + II), in opposite phase, at the mode's rate and
 * depth (I slow and deep, II faster, I + II a fast shallow shimmer, Off flat).
 * Under it, the three modes as chips in the panel system's style; tone is K2.
 *
 * Included by app.c after the panel helpers (panel_header .. panel_keys). */
static void panel_chorus(unsigned track){
    static const float rate[4]={0,.5f,.83f,8.f},depth[4]={0,26,18,8},span[4]={3,3,3,1};   /* Hz, px, s */
    unsigned mode=cb_chorus<4?cb_chorus:0;
    char value[12];
    if(track){
        char slot[12];panel_value(slot,"TRACK ",track,"");
        panel_header("TRACK FX","CHORUS",P_LILAC,slot);
    }else panel_header("INSERT","CHORUS",P_LILAC,"FM-1 OUT");
    panel_title("Juno chorus",mode?"STEREO":"BYPASS");
    panel_stage(102);
    cv_rect(8,36,208,1,P_GRID);
    for(int x=0;x<208;x++){
        float ph=6.2831853f*rate[mode]*span[mode]*(float)x/207.f;
        int l=(int)(depth[mode]*fm_sinf(ph)),r=-l;
        cv_rect(8+x,36-r,1,2,panel_mix(P_STAGE,P_LILAC,45));    /* right channel, behind */
        cv_rect(8+x,36-l,1,2,P_LILAC);                           /* left */
    }
    cv_text(8,2,&FONT_T,"L",P_LILAC);cv_text(18,2,&FONT_T,"R",panel_mix(P_STAGE,P_LILAC,45));
    const char *sp=span[mode]>1?"3 s":"1 s";cv_text(216-text_w(&FONT_T,sp),2,&FONT_T,sp,P_GRAY);
    for(unsigned i=0;i<3;i++){
        int x=8+i*72,w=64;unsigned on=mode==i+1;
        const char *name=panel_modes[i+1];
        cv_rect(x,74,w,22,on?P_LILAC:panel_mix(C_BLACK,P_LILAC,15));
        cv_text(x+(w-text_w(&FONT_B,name))/2,75,&FONT_B,name,on?C_BLACK:P_GRAY);
    }
    cv_blit(8,50);
    panel_control(0,"K1 Mode",panel_modes[mode],mode*127/3,P_LILAC);
    cb_number(cb_tone,value);panel_control(1,"K2 Tone",value,cb_tone,P_LILAC);
    panel_keys(track?PK("FX","Back",0):PK("HOME","WTS",0),PK("SEL","Next mode",P_LILAC),!track && cb_unison_available()?PK("SELECT","Unison",P_LILAC):PN);
}
static void panel_track_fx_unavailable(void){
    panel_header("TRACK FX","UNAVAILABLE",P_LILAC,"");
    panel_title("No insert","THIS TRACK");
    panel_control(0,"Available on","Assigned WTS",-1,P_GRAY);
    panel_keys(PK("FX","Back",0),PN,PN);
}
static void panel_track_fx_shared(void){
    char slot[12]="";
    if(cb_slot_number>=2)panel_value(slot,"TRACK ",cb_slot_number+1u,"");
    panel_header("TRACK FX","SHARED",P_LILAC,slot);
    panel_title("Organ chorus","SHARED BUS");
    panel_control(0,"Route","Shared insert",-1,P_GRAY);
    panel_keys(PK("FX","Back",0),PN,PN);
}
