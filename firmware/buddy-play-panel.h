/* SPDX-License-Identifier: MPL-2.0 */
/* Buddy Play page stage: the current knob page as four rings (K1-K4), in the
 * simulator panel's order. Include after the shared panel helpers. */
static void bp_draw_knobs(unsigned page,unsigned sounding){
    static const uint16_t ink[4]={P_SKY,P_LILAC,P_MINT,RGB(240,200,120)};
    char head[24];
    panel_value(head,"",page+1,"/5");
    cv_text(cv_text(4,0,&FONT_XS,bp_page_names[page],P_GRAY)+6,0,&FONT_XS,head,P_GRAY);
    if(sounding)cv_text(220-text_w(&FONT_XS,"PLAYING"),0,&FONT_XS,"PLAYING",P_MINT);
    for(unsigned c=0;c<4;c++){
        unsigned k=bp_page_knobs[page][c];
        int x=4+56*(int)c;
        char value[12]="--";
        if(k==BPK_NONE){cv_text(x+22,40,&FONT_XS,"-",P_DIM);continue;}
        unsigned v=bp_knob[k];
        if(BP_PAD(k)){const char *t=v?"On":"Off";for(unsigned n=0;(value[n]=t[n]);n++){}}
        else if(k==BPK_PITCH){
            int st=((int)v-64)*2/63;
            panel_value(value,st<0?"-":st?"+":"",(unsigned)(st<0?-st:st)," st");
        }else cb_number(v,value);
        panel_ring(x+15,14,25,v,ink[c]);
        const char *name=bp_knob_names[k];
        cv_text(x+27-text_w(&FONT_T,name)/2,42,&FONT_T,name,ink[c]);
        cv_text(x+27-text_w(&FONT_XS,value)/2,58,&FONT_XS,value,P_TEXT);
    }
}
