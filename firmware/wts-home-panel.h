#ifndef CB_WTS_HOME_PANEL_H
#define CB_WTS_HOME_PANEL_H

/* Real LCD translation of the Dot Tunnel study: a fixed LED word and vector
 * Scan readout, with perspective dots steered by the same patch blend as WTS.
 * Nothing here touches synth state or schedules an idle redraw. */
static void wts_home_led_title(const char *shape) {
    static const uint8_t glyph[3][5] = {
        {17,17,21,21,10}, {31,4,4,4,4}, {15,16,14,1,30}
    };
    const uint16_t lime=RGB(211,247,117), off=RGB(27,39,27);
    cv_begin(240,31,C_BLACK);
    for(unsigned letter=0;letter<3;letter++)
        for(unsigned row=0;row<5;row++)
            for(unsigned col=0;col<5;col++){
                int x=13+24*letter+4*col,y=6+4*row;
                if(glyph[letter][row] & (16u>>col)){
                    cv_rect(x-1,y-1,3,3,panel_mix(C_BLACK,lime,42));
                    cv_rect(x-1,y,3,1,lime);cv_rect(x,y-1,1,3,lime);
                }else cv_rect(x,y,1,1,off);
            }
    cv_text(232-text_w(&FONT_XS,shape),8,&FONT_XS,shape,P_GRAY);
    cv_blit(0,19);
}

static void wts_home_dot(int x,int y,unsigned radius,uint16_t color){
    if(radius<2){cv_rect(x,y,1,1,color);return;}
    cv_rect(x-1,y,3,1,color);cv_rect(x,y-1,1,3,color);
    if(radius>2)cv_rect(x-1,y-1,3,3,color);
}

static void wts_home_tunnel(unsigned scan,uint16_t accent){
    /* The rendered cross section interpolates the same adjacent tables and
     * integer mix used by the old truthful trace. No synthetic phase clock. */
    unsigned pos=scan*7,k=pos/127,next=k<7?k+1:7;
    int blend=pos%127;
    int contour[25];
    for(int c=0;c<25;c++){
        int i=c*127/24;
        contour[c]=(cb_shapes[k][i]*(127-blend)+cb_shapes[next][i]*blend)/127;
    }
    const uint16_t blue=RGB(88,150,251), mint=RGB(138,242,194), lime=RGB(208,246,105);
    uint16_t wall[13],floor[13],ridge[13];
    for(unsigned row=0;row<13;row++){
        wall[row]=panel_mix(P_STAGE,blue,16+row*5);
        floor[row]=panel_mix(P_STAGE,mint,14+row*4);
        ridge[row]=panel_mix(P_STAGE,lime,32+row*5);
    }
    panel_stage(102);
    for(int row=0;row<13;row++){
        int depth=(row+4)*(row+4);
        int center=112+((int)scan-64)*depth/1700;
        unsigned radius=row<5?1:row<10?2:3;
        for(int c=0;c<25;c++){
            int u=c-12;
            int x=center+u*depth/31;
            int y=38+depth*(19+contour[c]/13)/126;
            wts_home_dot(x,y,radius,(row==8||row==12)?ridge[row]:floor[row]);
        }
        for(int side=-1;side<=1;side+=2)
            for(int c=0;c<11;c++){
                int x=center+side*depth*(41+contour[(c*2+row)%25]/20)/115;
                int y=40+depth*(c-8)/44;
                if(x>=3 && x<=220 && y>=4 && y<=85) wts_home_dot(x,y,radius,wall[row]);
            }
    }
    /* The small status bar remains a precise, stable position indicator. */
    unsigned x=204*scan/127;
    cv_rect(10,92,204,2,P_RULE);cv_rect(10,92,x,2,accent);cv_rect(8+x,88,5,10,P_TEXT);
    cv_blit(8,50);
}

/* Seven bevelled line segments, not bitmap glyphs. Right-align 0..127. */
static void wts_home_scan_number(unsigned scan) {
    static const uint8_t masks[]={0x3f,0x06,0x5b,0x4f,0x66,0x6d,0x7d,0x07,0x7f,0x6f};
    static const uint8_t parts[][4]={
        {3,1,9,3},{12,4,3,7},{12,14,3,7},{3,21,9,3},{0,14,3,7},{0,4,3,7},{3,11,9,3}
    };
    const uint16_t on=RGB(211,247,117), off=RGB(28,37,20);
    cv_begin(76,25,C_BLACK);
    for(int x=57;;x-=19){
        unsigned mask=masks[scan%10];
        for(unsigned i=0;i<7;i++){
            int left=x+parts[i][0],top=parts[i][1],w=parts[i][2],h=parts[i][3];
            uint16_t c=mask&(1u<<i)?on:off;
            if(w>h){cv_rect(left,top+1,w,1,c);cv_rect(left+1,top,w-2,h,c);}
            else{cv_rect(left+1,top,1,h,c);cv_rect(left,top+1,w,h-2,c);}
        }
        scan/=10;
        if(!scan)break;
    }
    cv_blit(144,171);
}

static void panel_scan(uint16_t accent){
    char n[16],shape[20],slot[20];
    unsigned scan=cb_scan;
    panel_value(slot,"SLOT ",wts_focus?wts_focus+2:2,"");
    panel_header("ENGINE","WTS",accent,slot);
    unsigned index=1+(scan*7+63)/127;
    panel_value(shape,"SHAPE ",index," / 8");
    wts_home_led_title(shape);
    wts_home_tunnel(scan,accent);
    cb_number(index,n);panel_control(0,"Shape",n,-1,accent);
    panel_control(1,"K2 Scan","",scan,accent);
    wts_home_scan_number(scan);
}
#endif
