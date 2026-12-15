/* SPDX-License-Identifier: MPL-2.0 */
/* Include after the shared panel helpers. The stage is preset artwork, not
 * an audio trace. The ruler still shows the actual morph value.
 *
 * Four knob pages (cb_knob_page), stepped by a SELECT turn as on Bass:
 *   1 Voice      K1 Vowel,     K2 Shift     the cast over A-E-I-O-U; Shift under the ruler
 *   2 Envelope   K1 Attack,    K2 Decay     the note's envelope, attack and decay lit
 *   3 Tail/Tone  K1 Sustain,   K2 Release   the held tone's level and its tail after key-up
 *   4 Texture    K1 Bandwidth, K2 Breath    three formant peaks at the vowel, their width, breath noise
 * The values are the native Track 8 macros the bridge last observed (CC 21-28,
 * formant-state.h); one it has not seen yet reads "--" and draws dim. */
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

static void formant_stage(unsigned preset,unsigned morph,int shift){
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
    if(shift>=0){   /* Formant Shift: a lilac bar from the ruler's middle, down or up the scale */
        int mid=18+94,at=18+(188*shift+63)/127;
        cv_rect(at<mid?at:mid,99,(at<mid?mid-at:at-mid)+1,2,P_LILAC);
        cv_rect(mid,98,1,4,P_GRAY);
    }
    cv_blit(8,50);
}

/* A macro the bridge has observed, or a neutral 64 (drawn dim) until it has. */
static unsigned formant_value(unsigned i,unsigned *known){
    *known=(formant_known>>i)&1;
    return *known?formant_extra[i]:64;
}

/* Envelope and Tail/Tone: the note's level over time, baseline at y 84.
 * lit selects the segments in colour: 0 attack and decay, 1 sustain and release. */
static void formant_envelope(unsigned lit){
    unsigned kd,ks,kr,decay=formant_value(FORMANT_DECAY,&kd),
             sustain=formant_value(FORMANT_SUSTAIN,&ks),release=formant_value(FORMANT_RELEASE,&kr);
    const int base=84,top=8;
    int ys=base-(int)(76*sustain/127);
    uint16_t dim=panel_mix(P_STAGE,P_GRAY,55);
    uint16_t color[4]={lit?dim:P_MINT,lit?dim:(kd?P_LILAC:P_DIM),!lit?dim:(ks?P_MINT:P_DIM),!lit?dim:(kr?P_LILAC:P_DIM)};
    if(lit){
        /* Tail/Tone: a short onset, a long held tone, key-up, then the release tail. */
        int up=96,len=12+(int)(release*112/127),prev=base;
        for(int x=4;x<up;x++){
            int y=x<10?base-(base-top)*(x-4)/6:x<20?ys+(top-ys)*(20-x)*(20-x)/100:ys;
            uint16_t c=x<20?dim:color[2];
            cv_rect(x,y,1,base-y,panel_mix(P_STAGE,c,x<20?10:22));
            cv_line(x-1,prev,x,y,c);prev=y;
        }
        for(int y=4;y<base;y+=4)cv_rect(up,y,1,2,P_RULE);
        cv_text(up+4,2,&FONT_T,"KEY UP",P_GRAY);
        for(int x=up;x<=up+len;x++){
            int t=x-up,y=base-(base-ys)*(len-t)*(len-t)/(len*len);
            unsigned fade=100-70*t/len;
            if(t%4<2)cv_rect(x,y,1,base-y,panel_mix(P_STAGE,color[3],fade*35/100));
            cv_line(x-1,prev,x,y,panel_mix(P_STAGE,color[3],fade));prev=y;
        }
        cv_text(50-text_w(&FONT_T,"HELD")/2,88,&FONT_T,"HELD",color[2]);
        cv_text(up+len/2-text_w(&FONT_T,"TAIL")/2,88,&FONT_T,"TAIL",color[3]);
        return;
    }
    int a=4+(int)(formant_attack*48/127),d=4+(int)(decay*48/127),w=40,r=4+(int)(release*60/127);
    int edge[5]={8,8+a,8+a+d,8+a+d+w,8+a+d+w+r},prev=base;
    for(int x=edge[0];x<=edge[4];x++){
        int seg=x<edge[1]?0:x<edge[2]?1:x<edge[3]?2:3,y;
        if(seg==0)y=base-(base-top)*(x-edge[0])/a;
        else if(seg==1){int t=edge[2]-x;y=ys+(top-ys)*t*t/(d*d);}
        else if(seg==2)y=ys;
        else {int t=x-edge[3];y=base-(base-ys)*(r-t)*(r-t)/(r*r);}
        cv_rect(x,y,1,base-y,panel_mix(P_STAGE,color[seg],18));
        cv_line(x-1,prev,x,y,color[seg]);prev=y;
    }
    for(int y=4;y<base;y+=4)cv_rect(edge[3],y,1,2,P_RULE);
    static const char *const names[]={"A","D","S","R"};
    for(int i=0;i<4;i++)cv_text((edge[i]+edge[i+1])/2-text_w(&FONT_T,names[i])/2,88,&FONT_T,names[i],color[i]);
}

/* Texture: the three formant peaks of the current vowel on a log-frequency
 * axis, moved by Shift, widened by Bandwidth, over a floor of breath noise. */
static void formant_texture(void){
    static const uint8_t peak[5][3]={{102,132,191},{78,170,193},{28,187,207},{84,112,190},{36,115,185}};
    static const uint8_t height[3]={62,50,36};
    unsigned ks,kb,kn,shift=formant_value(FORMANT_SHIFT,&ks),
             width=formant_value(FORMANT_BANDWIDTH,&kb),breath=formant_value(FORMANT_BREATH,&kn);
    const int base=80;
    unsigned shape=formant_morph*4,pose=shape/127,frac=shape%127,next=pose==4?4:pose+1;
    float sigma=2.5f+width*12.0f/127.0f;
    int centre[3];
    for(int f=0;f<3;f++)
        centre[f]=(peak[pose][f]*(127-(int)frac)+peak[next][f]*(int)frac+63)/127+((int)shift-64)*20/64;
    cv_rect(4,base,216,1,P_RULE);
    for(int x=4;x<220;x+=23)cv_rect(x,base,1,3,P_RULE);
    if(kn)for(int x=4;x<220;x+=2){       /* breath: a deterministic hiss, as tall as the knob */
        unsigned h=(unsigned)(x*2654435761u)>>27,tall=breath*(4+h)/127;
        if(tall)cv_rect(x,base-(int)tall,1,(int)tall,panel_mix(P_STAGE,P_GRAY,30+h*2));
        if(tall>6 && h&1)cv_rect(x,base-(int)tall-3,1,1,P_GRAY);
    }
    uint16_t ink=kb?P_LILAC:P_DIM;
    for(int x=4;x<220;x++){
        float level=0;
        for(int f=0;f<3;f++){float u=(x-centre[f])/sigma;level+=height[f]*fm_expf(-.5f*u*u);}
        int y=base-(int)(level>74?74:level);
        if(y<base){
            cv_rect(x,y,1,base-y,panel_mix(P_STAGE,ink,22));
            cv_rect(x,y,1,1,ink);
        }
    }
    static const char *const names[]={"F1","F2","F3"};
    for(int f=0;f<3;f++){
        int x=centre[f]-text_w(&FONT_T,names[f])/2;
        if(x<4)x=4;
        if(x>204)x=204;
        cv_text(x,86,&FONT_T,names[f],ks?P_GRAY:P_DIM);
    }
}

static void formant_page_stage(unsigned page){
    if(!page){formant_stage(formant_preset,formant_morph,(formant_known>>FORMANT_SHIFT)&1?formant_extra[FORMANT_SHIFT]:-1);return;}
    panel_stage(102);
    if(page==3)formant_texture();else formant_envelope(page==2);
    cv_blit(8,50);
}

static void formant_knob(unsigned column,unsigned control,const char *label){
    unsigned known=1,value=control==1?formant_morph:control==2?formant_attack:formant_value(control-4,&known);
    char text[8]="--";
    if(known)cb_number(value,text);
    panel_control(column,label,text,known?(int)value:-1,column?P_LILAC:P_MINT);
}

static void panel_formant(unsigned full){
    static unsigned old_preset,old_morph,old_attack,old_saved,old_page;
    static uint8_t old_extra[6],old_known;
    unsigned preset=formant_preset,morph=formant_morph,page=cb_knob_page<FORMANT_PAGES?cb_knob_page:0;
    if((preset>=16 && preset!=127) || morph>127 || formant_attack>127)return;
    unsigned flip=full || page!=old_page;
    /* Which inputs each page's stage draws from; only a change among them repaints it. */
    const unsigned stage_macros[]={
        1u<<FORMANT_SHIFT,
        (1u<<FORMANT_DECAY)|(1u<<FORMANT_SUSTAIN)|(1u<<FORMANT_RELEASE),
        (1u<<FORMANT_SUSTAIN)|(1u<<FORMANT_RELEASE),
        (1u<<FORMANT_SHIFT)|(1u<<FORMANT_BANDWIDTH)|(1u<<FORMANT_BREATH)
    };
    unsigned extra_changed=formant_known^old_known;
    for(unsigned i=0;i<6;i++)if(formant_extra[i]!=old_extra[i])extra_changed|=1u<<i;
    unsigned stage=flip || (extra_changed&stage_macros[page]) || (!page && preset!=old_preset) ||
                   ((page==0 || page==3) && morph!=old_morph) || (page==1 && formant_attack!=old_attack);
    if(full)panel_header("RHYTHM","FORMANT",P_MINT,"TRACK 8");
    if(full || preset!=old_preset || formant_saved!=old_saved)
        panel_title(preset==127?"Select preset":formant_presets[preset],formant_saved?"SAVED":"POLY 4");
    if(stage)formant_page_stage(page);
    static const char *const k1[FORMANT_PAGES]={"K1 Vowel 1/4","K1 Attack 2/4","K1 Sustain 3/4","K1 Bandwidth 4/4"};
    static const char *const k2[FORMANT_PAGES]={"K2 Shift","K2 Decay","K2 Release","K2 Breath"};
    const uint8_t *c=formant_page_controls[page];
    unsigned v1=c[0]==1?morph:c[0]==2?formant_attack:formant_extra[c[0]-4]|((formant_known>>(c[0]-4))&1)<<7;
    unsigned o1=c[0]==1?old_morph:c[0]==2?old_attack:old_extra[c[0]-4]|((old_known>>(c[0]-4))&1)<<7;
    unsigned v2=formant_extra[c[1]-4]|((formant_known>>(c[1]-4))&1)<<7;
    unsigned o2=old_extra[c[1]-4]|((old_known>>(c[1]-4))&1)<<7;
    if(flip || v1!=o1)formant_knob(0,c[0],k1[page]);
    if(flip || v2!=o2)formant_knob(1,c[1],k2[page]);
    if(full)panel_keys(PK("SEL","Preset",0),PK("TURN","Pages",P_MINT),PK("REC","Phrase",P_REC));
    old_preset=preset;old_morph=morph;old_attack=formant_attack;old_saved=formant_saved;old_page=page;
    memcpy(old_extra,formant_extra,sizeof old_extra);old_known=formant_known;
}
