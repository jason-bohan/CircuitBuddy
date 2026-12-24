/* SPDX-License-Identifier: MPL-2.0 */
/* Selected primary-kit sample audition/readback. The bars illustrate accepted
 * voice parameters, not audio metering. Knob edits belong to the local audition. */
static void panel_kit_fx(void){
    enum { LAYOUT=CB_LAYOUT_KIT_FX, FRAMES=13, STEP_MS=44 };
    static unsigned last=FRAMES+1;
    const unsigned full=panel_last_layout!=LAYOUT;
    const uint32_t age=cb_kit_fx_velocity ? plat_ms()-cb_kit_fx_at : FRAMES*STEP_MS;
    const unsigned frame=age>=FRAMES*STEP_MS?FRAMES:age/STEP_MS;
    const unsigned life=FRAMES-frame;
    const unsigned hit=life*life*cb_kit_fx_velocity*cb_kit_fx_trim*100u/(FRAMES*FRAMES*127u*127u);
    const unsigned drive=life?cb_kit_fx_drive:cb_kit_fx_edit[0];
    const unsigned highpass=life?cb_kit_fx_highpass:cb_kit_fx_edit[1];
    const unsigned cutoff=life?cb_kit_fx_cutoff:cb_kit_fx_edit[2];
    if(full){
        lcd_fill(0,0,240,240,C_BLACK);
        panel_header("KIT FX","VOICE",P_MINT,"TRACK 1");
        panel_title(cb_drum_title,"AUDITION FX");

        panel_last_layout=LAYOUT;
    }
    if(full || cb_dirty){
        char values[4][10];
        const char *labels[4]={"K1 DRIVE","K2 HI-PASS","K3 LO-PASS","K4 TRIM"};
        const uint16_t palette[4]={P_MINT,RGB(255,161,89),RGB(245,209,103),P_SKY};
        for(unsigned i=0;i<4;i++)cb_number(cb_kit_fx_edit[i],values[i]);
        cv_begin(224,46,C_BLACK);
        for(unsigned i=0;i<4;i++){
            const int x=3+i*56;
            cv_text(x,4,&FONT_XS,labels[i],palette[i]);
            cv_text(x,20,&FONT_M,values[i],P_TEXT);
        }
        cv_blit(8,158);
        panel_keys(PK("FX","Back",0),PK("SEL",cb_kit_fx_missing?"Sample not ready":"Audition",P_MINT),PN);
    }
    if(full || cb_dirty || frame!=last){
        panel_stage(105);
        const unsigned edge=cutoff*29u/127u, floor=highpass*29u/127u;
        for(unsigned x=0;x<30;x++){
            const unsigned xmid=12+x*7;
            const int front=(int)x-(int)(frame*3);
            const unsigned lp=x<=edge?100u:(x-edge<5u?100u-(x-edge)*20u:0u);
            const unsigned hp=x>=floor?100u:(floor-x<5u?100u-(floor-x)*20u:0u);
            const unsigned pass=lp*hp/100u;
            const unsigned body=(30u-x)*(30u-x)/10u;
            const unsigned harmonic=drive*(x%6u)*(8u+x)/256u;
            const unsigned burst=front>-5&&front<5?(5u-(unsigned)(front<0?-front:front))*hit/14u:0;
            const unsigned height=((body+harmonic)*(28u+hit)/95u+burst)*pass/100u;
            for(unsigned y=0;y<12;y++){
                const unsigned light=height>y*9u?(height-y*9u):0;
                const unsigned bright=light>100u?100u:light;
                const uint16_t color=x<9?P_MINT:(drive>32u&&y>2u&&x%3u?RGB(255,151,75):P_SKY);
                const uint16_t pixel=panel_mix(P_STAGE,color,12u+bright*88u/100u);
                const int yy=88-y*6;
                /* Three short spans make rounded LEDs without per-dot geometry math. */
                if(bright>48u){cv_rect(xmid-1,yy-2,3,1,pixel);cv_rect(xmid-2,yy-1,5,3,pixel);cv_rect(xmid-1,yy+2,3,1,pixel);}
                else cv_rect(xmid-1,yy-1,2,2,pixel);
            }
        }
        cv_text(10,91,&FONT_T,"SUB",P_MINT);
        cv_text(157,91,&FONT_T,"HARMONICS",P_SKY);
        if(highpass)cv_rect(12+floor*7,14,1,77,RGB(245,209,103));
        if(cutoff<127)cv_rect(12+edge*7,14,1,77,P_SKY);
        if(hit)cv_rect(175,5,37*hit/100,2,RGB(255,177,92));
        cv_blit(8,50);
        last=frame;panel_paints++;
    }
    cb_dirty=0;
}
