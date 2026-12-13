/* SPDX-License-Identifier: MPL-2.0 */
/* Signed 24-bit full scale is 0 dBFS. The final red cell starts at -1 dBFS. */
static unsigned meter_cells(unsigned peak){
    static const uint16_t threshold[]={130,260,519,1036,2068,4125,8231,11627,16423,23198,29205};
    unsigned n=0;
    while(n<sizeof threshold/sizeof *threshold && peak>=threshold[n])n++;
    return n;
}

static void panel_output_meter(unsigned full){
    static unsigned previous;
    static uint32_t last;
    uint32_t now=plat_ms();
    if(!full && now-last<40u)return;
    last=now;
    uint32_t peaks=meter_stereo;
    unsigned levels[]={meter_cells(peaks&65535u),meter_cells(peaks>>16)};
    unsigned stamp=levels[0]|(levels[1]<<4);
    if(!full && previous==stamp)return;
    previous=stamp;
    cv_begin(94,29,C_BLACK);
    cv_text(0,0,&FONT_T,"FM-1 OUT",P_GRAY);
    cv_text(94-text_w(&FONT_T,"dBFS"),0,&FONT_T,"dBFS",P_GRAY);
    for(unsigned ch=0;ch<2;ch++){
        int y=10+9*ch;
        cv_text(0,y-1,&FONT_T,ch?"R":"L",P_TEXT);
        for(unsigned cell=0;cell<11;cell++){
            uint16_t lit=cell==10?P_REC:cell>=8?P_SKY:P_MINT;
            cv_rect(9+7*cell,y+2,6,4,cell<levels[ch]?lit:P_RULE);
        }
    }
    cv_blit(138,18);
    mixer_drawn_peaks[0]=levels[0];mixer_drawn_peaks[1]=levels[1];
}
