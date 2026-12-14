/* SPDX-License-Identifier: MPL-2.0 */
/* Include after the shared panel helpers. The stage is preset artwork, not
 * an audio trace. The ruler still shows the actual morph value. */
static const char *const formant_presets[] = {
    "Choir Ah","Choir Oo","Monk Om","Tenor Ee","Soprano Oh","Vowel Lead","Talk Bass","Yoi Sweep",
    "Whisper","Robot","Throat","Wah Pad","Kids Choir","Ghost","Vowel Pluck","Giant"
};

/* A tilted cross-section. Moving in from the edge darkens the cavity;
 * the split rim lighting keeps overlapping sections distinct at LCD scale. */
static void formant_section(int x,int y,int w,int h,uint16_t face,uint16_t light,uint16_t shade){
    int span=w,previous=w;
    for(int dy=0;dy<=h;dy++){
        while(span>0 && span*span*h*h+dy*dy*w*w>w*w*h*h)span--;
        for(int side=-1;side<=1;side+=2){
            if(!dy && side>0)continue;
            int tilt=side*dy/4,left=x+tilt-span,right=x+tilt+span,yy=y+side*dy;
            cv_rect(left,yy,right-left+1,1,face);
            int rim=1+previous-span;
            cv_rect(left,yy,rim,1,side<0?light:shade);
            cv_rect(right-rim+1,yy,rim,1,shade);
        }
        previous=span;
    }
}

/* Art direction, in preset order: silhouette anchor, accent, signature bits.
 * Kept separate from the engine's patch and CC assignments. */
static const uint8_t formant_art[16][3] = {
    {0,0,90},{108,0,126},{92,2,60},{36,1,102},{84,1,129},{58,1,165},
    {69,2,195},{126,1,153},{46,3,36},{75,2,170},{20,2,240},{100,1,231},
    {54,0,219},{30,3,66},{42,2,24},{10,2,255}
};
/* Compact transparent sprite stencils: accent, highlight, ink, mouth.
 * The renderer exports these stencils for the browser preview as well. */
static const char formant_sprites[16][10][12] = {
    { "...####....", "..######...", ".########..", ".#o###o##..", ".########..",
      ".###M####..", "..######...", "...####....", "..++++++...", ".++++++++.." }, /* singer */
    { ".....+.....", ".....#.....", "..#######..", ".+##o#o##+.", ".+#######+.",
      ".+##M####+.", "..#######..", "....###....", "...+++++...", "..#######.." }, /* robot */
    { "...####....", "..######...", ".########..", ".####o###..", ".########..",
      "..####M#.++", "...#####...", "....###...+", "...#####...", "..#######.." }, /* whisper */
    { "...#####...", "..#######..", ".#########.", ".##o###o##.", ".#########.",
      ".####M####.", ".#########.", ".##.###.##.", ".#...#...#.", "..........." }, /* ghost */
    { "..#######..", ".#########.", "###########", "#++#####++#", "##o#####o##",
      "###########", "#####M#####", "###########", ".#########.", "..+++++++.." }  /* giant */,
    { "..+.+.+....", "..#####....", ".#######...", ".#o###o#...", ".#######...",
      ".###M###...", "..#####....", "...###.....", "..+++++....", "..#####...." },
    { "....+......", "...###.....", "..#####....", ".#######...", ".#o###o#...",
      ".#######...", ".###M###...", "..#####....", "...###.....", "..##.##...." },
    { "....+++....", "...#####...", "..#######..", ".#########.", ".##o###o##.",
      ".#########.", ".####M####.", "..#######..", "..###+###..", ".+++++++++." },
    { "....##.....", "...####....", "..######...", "..++++++...", "..######...",
      "...####....", "....##.....", "..##+###...", "....##.....", "..######..." },
    { "..+...+....", "...+++.....", "..#####....", "..#####....", ".#o###o#...",
      ".###M###...", "..#####....", "...###.....", "..+###+....", ".+#####+..." },
    { "........+..", "......###..", "...+####...", "..#####....", ".#####.....",
      ".####......", ".###.......", "..##.......", "...+.......", "..+........" },
    { ".#########.", "###########", "##o#####o##", "###########", "#####M#####",
      "###########", ".+++++++++.", "..###.###..", "..###.###..", ".####.####." },
    { ".....++++..", "...+++..++.", "..++.....++", ".++..###..+", "++..##+##..",
      "+.##...##..", "..##.....+.", ".##.....++.", "..###.++...", "...+++....." },
    { "...#####...", "..#######..", ".##+###+##.", "###########", "#####M#####",
      ".##.....##.", "..#######..", "...#####...", "...#####...", "....###...." },
    { "......####.", "....#####..", "..######...", "######.....", "#########..",
      "##+##+###..", "#########..", ".#######...", "..#####....", "...###....." },
    { ".......+...", ".......#...", "......##...", "....##+....", "...##+.....",
      "..##+......", "..##.......", "+##........", "#o#........", "###........" }
};
/* One lead actor, stage treatment and blocking per preset. */
static const uint8_t formant_cast[16][3] = {
    {5,0,0},{6,0,1},{7,1,0},{8,2,0},{9,2,1},{10,3,0},{11,4,0},{12,3,1},
    {2,4,1},{1,5,0},{13,4,2},{14,5,1},{0,6,0},{3,7,0},{15,8,0},{4,5,2}
};
static void formant_icon(unsigned icon,int x,int y,int size,unsigned morph,uint16_t color){
    for(int row=0;row<10;row++)for(int col=0;col<11;col++){
        char p=formant_sprites[icon][row][col];
        int xx=x+col*size,yy=y+row*size;
        if(p=='#' || p=='+')cv_rect(xx,yy,size,size,p=='+'?P_TEXT:color);
        if(p=='o')cv_rect(xx,yy,size,size,P_STAGE);
        if(p=='M'){
            int open=1+(127-morph)*size/127;
            cv_rect(xx-size,yy,3*size,open,P_STAGE);
        }
    }
}

static void formant_character(unsigned preset,unsigned morph){
    int focus=(morph*4+63)/127;
    if(preset==12){
        static const uint16_t color[]={P_MINT,P_SKY,P_LILAC,RGB(240,200,120),RGB(249,150,166)};
        static const uint8_t height[]={30,25,19,24,27};
        for(int i=0;i<5;i++){
            int x=18+47*i,selected=i==focus,y=height[i]-selected*7;
            int distance=focus>i?focus-i:i-focus;
            uint16_t hue=panel_mix(P_STAGE,color[i],selected?100:distance==1?72:58);
            cv_rect(x-17,y-3,34,33,panel_mix(P_STAGE,hue,12));
            formant_icon(0,x-16,y,3,selected?morph:127,hue);
            cv_rect(x-10,65,20,selected?3:1,selected?hue:P_RULE);
        }
        return;
    }
    unsigned icon=formant_cast[preset][0],layout=formant_cast[preset][1],detail=formant_cast[preset][2];
    static const uint16_t accent[]={P_LILAC,P_SKY,RGB(240,200,120),P_MINT};
    uint16_t hue=accent[formant_art[preset][1]],shade=panel_mix(P_STAGE,hue,39);
    int x=79,y=4,size=6,move=((int)morph-64)/5;
    if(layout==0){
        for(int i=0;i<3;i++){
            int highlighted=i==(int)(morph*3/128),scale=highlighted?5:4;
            formant_icon(icon,30+62*i+(5-scale)*5,highlighted?9:21,scale,morph,
                         panel_mix(P_STAGE,hue,highlighted?100:65));
            cv_rect(42+62*i,62,30,detail?3:1,highlighted?hue:shade);
        }
        return;
    }
    if(layout==1 || layout==2){
        for(int i=0;i<5;i++){
            int w=layout==1 ? 164-26*i : 40+26*i;
            int left=(224-w)/2,yy=12+i*11;
            cv_rect(left,yy,w,1,shade);
        }
        if(detail){cv_rect(55,15,3,3,P_TEXT);cv_rect(169,21,3,3,P_TEXT);}
    }else if(layout==3){
        for(int i=0;i<6;i++){
            int yy=7+i*10,cx=43+23*i;
            cv_rect(detail?220-cx-18:cx,yy,18+i,2,shade);
        }
        x+=detail?-move:move;
    }else if(layout==4){
        for(int i=0;i<8;i++){
            int h=4+(morph+11*i+7*detail)%35;
            cv_rect(13+5*i,61-h,3,h,shade);
            cv_rect(209-5*i,61-h/2,3,h/2,hue);
        }
    }else if(layout==5){
        for(int i=0;i<4;i++){
            cv_rect(17,11+13*i,49,1,shade);cv_rect(158,11+13*i,49,1,shade);
            cv_rect(17+(morph*45+63)/127,10+13*i,4,3,hue);
            cv_rect(203-(morph*45+63)/127,10+13*i,4,3,hue);
        }
        if(detail==2){x=73;y=2;size=7;}
    }else if(layout==7){
        x+=move;y=9;
        cv_rect(x-23,y+25,13,2,panel_mix(P_STAGE,hue,49));
        cv_rect(x-14,y+37,8,1,panel_mix(P_STAGE,hue,35));
        cv_rect(x+73,y+9,3,3,P_TEXT);
        cv_rect(41,16,2,2,shade);cv_rect(179,55,2,2,shade);
    }else if(layout==8){
        for(int i=0;i<6;i++){
            int yy=15+8*i;
            cv_rect(19,yy,186,1,shade);
            cv_rect(22+(173*morph+63)/127,yy-1,3,3,hue);
        }
        x+=move;
    }
    formant_icon(icon,x,y,size,morph,hue);
}

static void formant_stage(unsigned preset,unsigned morph){
    unsigned art=preset<16 ? (morph+formant_art[preset][0]+1)/2 : morph;
    /* Nine sections from throat to lips, interpolated between five vowel poses. */
    static const unsigned char profile[5][9]={
        {11,14,20,24,21,16,23,29,26},{13,21,25,22,13,9,12,20,16},
        {18,25,29,24,14,8,6,11,12},{10,13,22,27,28,24,17,14,19},
        {11,18,25,28,25,16,9,8,11}
    };
    unsigned shape=art*4,pose=shape/127,frac=shape%127,next=pose==4?4:pose+1;
    int radius[9];
    for(unsigned i=0;i<9;i++)radius[i]=(profile[pose][i]*(127-frac)+profile[next][i]*frac+63)/127;
    panel_stage(102);
    cv_line(16,71,201,71,P_GRID);
    for(int x=20;x<=204;x+=23)cv_rect(x,70,1,3,P_RULE);
    unsigned character=preset<16;
    if(character)formant_character(preset,morph);
    else {
        for(int i=0;i<=16;i++){
            int k=i/2,h=(i%2)?(radius[k]+radius[k+1])/2:radius[k];
            int x=23+i*10,y=43-i/2,w=8+h/3+i/4;
            uint16_t body=panel_mix(P_STAGE,P_LILAC,25+i);
            formant_section(x,y,w,h,body,panel_mix(P_LILAC,P_MINT,i*6),panel_mix(P_STAGE,P_LILAC,55));
            if(i==16){
                formant_section(x+1,y,w-3,h-3,P_MINT,P_TEXT,P_MINT);
                formant_section(x+2,y,w-5,h-5,P_RULE,P_DIM,P_TEXT);
                formant_section(x+5,y,w-8,h-7,P_STAGE,P_STAGE,P_DIM);
            }
        }
    }
    const char *vowels[]={"A","E","I","O","U"};
    for(int i=0;i<5;i++){
        int x=18+47*i,w=text_w(&FONT_XS,vowels[i]);
        cv_text(x-w/2,76,&FONT_XS,vowels[i],(unsigned)i==(morph*4+63)/127?P_TEXT:P_GRAY);
    }
    cv_rect(18,96,189,1,P_RULE);
    int cursor=18+(188*morph+63)/127;
    cv_rect(cursor-2,93,5,4,P_MINT);
    cv_blit(8,50);
}

static void panel_formant(unsigned full,unsigned preset,unsigned morph,unsigned attack,unsigned saved){
    static unsigned old_preset,old_morph,old_attack,old_saved;
    if((preset>=16 && preset!=127) || morph>127 || attack>127)return;
    if(full)panel_header("RHYTHM","FORMANT",P_MINT,"TRACK 8");
    if(full || preset!=old_preset || saved!=old_saved)
        panel_title(preset==127?"Select preset":formant_presets[preset],saved?"SAVED":"POLY 4");
    if(full || morph!=old_morph || preset!=old_preset)formant_stage(preset,morph);
    if(full || morph!=old_morph){
        char value[8];cb_number(morph,value);
        panel_control(0,"K1 Vowel",value,morph,P_MINT);
    }
    if(full || attack!=old_attack){
        char value[8];cb_number(attack,value);panel_control(1,"K2 Attack",value,attack,P_LILAC);
    }
    if(full)panel_keys(PK("SELECT","Preset",P_GRAY),PN,PN);
    old_preset=preset;old_morph=morph;old_attack=attack;old_saved=saved;
}
