/* Unison LCD: RGB bands follow actual stereo activity and insert settings. */
static void panel_wu_value(int x,int y,const char *label,unsigned value,uint16_t ink){
    char n[12];cb_number(value,n);
    cv_text(x,y,&FONT_XS,label,P_GRAY);
    cv_text(x+60,y,&FONT_XS,n,ink);
}
static void panel_wts_unison(void){
    const unsigned p=wu_control,on=!!(p&WU_ENABLED),mix=p&127u,width=(p>>7)&127u;
    const unsigned cents=(p>>15)&31u,trim=(p>>20)&127u;
    const uint16_t cyan=RGB(70,211,251), pink=RGB(239,104,200), gold=RGB(246,209,100);
    panel_header("INSERT","WTS",P_LILAC,"TRACK 2");
    panel_title("Unison",on?"ACTIVE":"BYPASS");
    panel_stage(102);
    const unsigned separation=on?width*14/127:0;
    const unsigned levels=on?(mix*72/127+wu_meter*20/127):0;
    for(unsigned x=0;x<45;x++)for(unsigned y=0;y<13;y++){
        const int curve=(int)((x*(44-x)+36u)/66u)-6;
        const int upper=(int)separation+9+curve,lower=51-(int)separation-curve;
        const int py=4*(int)y+3;
        const unsigned a=py>upper?py-upper:upper-py;
        const unsigned b=py>lower?py-lower:lower-py;
        unsigned n=a<b?a:b;
        uint16_t color=a<b?cyan:pink;
        if(n<2 && (x%7u)<2)color=gold;
        const unsigned strength=n<9?7+levels*(9-n)/9:7;
        cv_rect(2+5*x,py,3,3,panel_mix(P_STAGE,on?color:P_GRAY,strength));
    }
    cv_rect(4,59,216,1,P_RULE);
    panel_wu_value(6,63,"K1 Mix",mix,cyan);
    panel_wu_value(116,63,"K2 Spread",width,pink);
    panel_wu_value(6,80,"K3 Detune",cents,gold);
    cv_text(81,80,&FONT_XS,"ct",P_GRAY);
    panel_wu_value(116,80,"K4 Output",trim,P_TEXT);
    cv_blit(8,50);
    /* Replacing Chorus in the same view must clear its stale knob row. */
    cv_begin(240,54,C_BLACK);cv_blit(0,152);
    panel_keys(PK("HOME","WTS",0),PK("SEL",on?"Bypass":"Enable",P_LILAC),PK("SELECT","Chorus",0));
}
