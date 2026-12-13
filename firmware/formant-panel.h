/* SPDX-License-Identifier: MPL-2.0 */
/* Include after the shared panel helpers. The stage illustrates morph position;
 * it is not audio metering. Only a changed band is blitted. */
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

static void formant_stage(unsigned morph){
    /* Nine sections from throat to lips, interpolated between five vowel poses. */
    static const unsigned char profile[5][9]={
        {11,14,20,24,21,16,23,29,26},{13,21,25,22,13,9,12,20,16},
        {18,25,29,24,14,8,6,11,12},{10,13,22,27,28,24,17,14,19},
        {11,18,25,28,25,16,9,8,11}
    };
    unsigned scaled=morph*4,pose=scaled/127,frac=scaled%127,next=pose==4?4:pose+1;
    int radius[9];
    for(unsigned i=0;i<9;i++)radius[i]=(profile[pose][i]*(127-frac)+profile[next][i]*frac+63)/127;
    panel_stage(102);
    cv_line(16,71,201,71,P_GRID);
    for(int x=20;x<=204;x+=23)cv_rect(x,70,1,3,P_RULE);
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
    const char *vowels[]={"A","E","I","O","U"};
    for(int i=0;i<5;i++){
        int x=18+47*i,w=text_w(&FONT_XS,vowels[i]);
        cv_text(x-w/2,76,&FONT_XS,vowels[i],(unsigned)i==(scaled+63)/127?P_TEXT:P_GRAY);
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
    if(full || morph!=old_morph){
        char value[8];cb_number(morph,value);
        formant_stage(morph);panel_control(0,"K1 Vowel",value,morph,P_MINT);
    }
    if(full || attack!=old_attack){
        char value[8];cb_number(attack,value);panel_control(1,"K2 Attack",value,attack,P_LILAC);
    }
    if(full)panel_keys(PK("SELECT","Preset",P_GRAY),PN,PN);
    old_preset=preset;old_morph=morph;old_attack=attack;old_saved=saved;
}
