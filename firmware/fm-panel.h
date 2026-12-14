/* SPDX-License-Identifier: MPL-2.0 */
/* Panel page for the FM engine (engine type 6), 240 x 240, panel system.
 *
 * The accent is amber (P_WARN): Bass and Chord share P_SKY, so FM takes the
 * only accent left that reads warm. The stage shows the two operators as
 * chips (MOD above, CAR below, the arrow between them the phase modulation,
 * the strip on the modulator its feedback) and the modulator's envelope over
 * 1.5 s to its right. Everything below the stage is the panel system's own:
 * band, title, two controls, keycaps.
 *
 * Included by app.c after the panel helpers, bass.h's and chord.h's pages
 * (panel_header .. panel_keys, PK, PN), because it uses them as they are. */
static void panel_fm(void){
    struct fm_patch p=fm_lane[fm_slot].patch;
    uint16_t accent=P_WARN;
    unsigned ratio=p.ratio<FM_RATIOS?p.ratio:0,depth=p.depth>127?127:p.depth,
             feedback=p.feedback>127?127:p.feedback,decay=p.decay>127?127:p.decay;
    char slot[20]="LOCAL",held[12],n[12],ms[20],legend[20],label[16];
    if(fm_slot<6)panel_value(slot,"SLOT ",fm_slot+3,"");
    panel_value(held,"",fm_lane[fm_slot<FM_SLOTS?fm_slot:6].count," held");   /* keys held now, not voices still ringing */
    panel_header("ENGINE","FM",accent,slot);
    panel_title("Two operators",held);
    panel_stage(102);
    /* The operators. The modulator's second line is its ratio, its right edge
       a strip for feedback; the carrier's is the way out of the voice. */
    for(unsigned op=0;op<2;op++){
        int y=op?58:6;
        uint16_t c=op?panel_mix(P_STAGE,accent,55):accent;
        cv_rect(8,y,64,30,panel_mix(P_STAGE,c,20));
        panel_frame(8,y,64,30,c);
        cv_text(13,y+3,&FONT_XS,op?"CAR":"MOD",c);
        if(op)cv_text(13,y+15,&FONT_T,"audio out",P_GRAY);
        else{
            char *o=label;*o++='x';
            for(const char *s=fm_ratio_name[ratio];*s;)*o++=*s++;
            *o=0;
            cv_text(13,y+15,&FONT_T,label,P_GRAY);
            unsigned h=20*feedback/127;
            cv_rect(62,y+5,3,20,P_RULE);
            if(h)cv_rect(62,y+25-h,3,h,accent);
        }
    }
    cv_line(40,38,40,56,accent);
    cv_line(36,51,40,56,accent);cv_line(44,51,40,56,accent);
    /* The modulator's envelope over 1.5 s: full at the attack, near nothing
       after. Horizontal is time, vertical the envelope, drawn from the same
       fm_decay_tau() the audio uses. */
    float tau=fm_decay_tau(decay);
    cv_text(84,2,&FONT_XS,"MOD ENV",panel_mix(accent,P_TEXT,35));
    panel_value(ms,"",(unsigned)(tau*1000.0f)," ms");
    cv_text(212-text_w(&FONT_T,ms),3,&FONT_T,ms,P_GRAY);
    panel_frame(84,14,132,72,P_RULE);
    for(int x=0;x<128;x++){
        int y=83-(int)(fm_exp2f(-(1.5f*(float)x/127.0f)/tau)*66.0f);
        cv_rect(86+x,y,1,84-y,panel_mix(P_STAGE,accent,18));
        cv_rect(86+x,y,1,1,accent);
    }
    panel_value(legend,"FB ",feedback,"");
    cv_text(84,88,&FONT_T,legend,P_GRAY);
    panel_value(legend,"DEC ",decay,"");
    cv_text(132,88,&FONT_T,legend,P_GRAY);
    cv_blit(8,50);
    cb_number(depth,n);
    if(cb_knob_page){   /* page 2 (SELECT turned right): the modulator's feedback and envelope */
        cb_number(feedback,n);panel_control(0,"K1 Feedback 2/2",n,feedback,accent);
        cb_number(decay,n);panel_control(1,"K2 Decay",n,decay,accent);
    }else{
        panel_control(0,"K1 Ratio 1/2",fm_ratio_name[ratio],ratio*127/(FM_RATIOS-1),accent);
        panel_control(1,"K2 Depth",n,depth,accent);
    }
    panel_keys(PK("SEL","Feedback",accent),PK("ENV","Decay",accent),PK("REC","Phrase",P_REC));
}
