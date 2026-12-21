/* SPDX-License-Identifier: MPL-2.0 */
/* The Buddy Play page, after the FM-1 emulator's screen (web/buddy-play-display.js):
 * a perforated LED field where three colored surfaces rise with the held
 * pitches and drift while notes sound, the eight macro lights sized by their
 * knobs (web/buddy-play-shapes.js profiles), and a row of knob rings. On the
 * Filter and Envelope pages the rings are the eight macros, with the four that
 * K1-K4 edit lit; the Effects, Bend and Pads pages show their own four rings.
 * Include after the shared panel helpers. */
#define BPF_COLS 54
#define BPF_ROWS 26
static const uint16_t bp_macro_ink[8]={
    RGB(99,195,239),RGB(218,134,220),RGB(107,214,166),RGB(243,142,127),
    RGB(88,209,195),RGB(225,170,97),RGB(172,151,245),RGB(250,129,159)
};
/* Rings for the controls that are not macros, in knob order from Reverb. */
static const uint16_t bp_other_ink[12]={
    RGB(201,178,225),RGB(139,208,220),RGB(238,166,173),RGB(159,218,201),
    RGB(201,178,225),RGB(139,208,220),
    RGB(237,173,174),RGB(229,221,155),RGB(158,220,215),RGB(167,188,235),
    RGB(139,208,220),RGB(229,221,155)
};
/* The emulator's macro light profiles as polylines on 0-100, top edge only. */
static const uint8_t bp_profile[8][11][2]={
    {{0,100},{20,90},{45,50},{65,20},{78,8},{84,8},{92,55},{100,100}},                 /* Attack */
    {{0,100},{12,5},{22,25},{35,55},{50,75},{70,87},{100,93}},                         /* Decay */
    {{0,100},{5,50},{10,30},{18,25},{82,25},{90,30},{95,50},{100,100}},                /* Sustain */
    {{0,100},{1,9},{15,10},{25,35},{40,65},{60,88},{100,99}},                          /* Release */
    {{0,100},{1,14},{42,14},{58,18},{69,47},{80,80},{100,98}},                         /* Cutoff */
    {{0,100},{30,95},{40,70},{46,20},{50,8},{54,20},{60,70},{70,95},{100,100}},        /* Resonance */
    {{0,100},{15,80},{28,20},{33,5},{39,12},{50,44},{60,62},{73,68},{100,75}},         /* Filter Env. */
    {{0,100},{10,60},{20,55},{28,61},{36,35},{48,40},{60,20},{72,10},{80,29},{95,40},{100,100}} /* Bloom */
};
static unsigned bp_macro_of(unsigned k){return k<BPK_ATTACK?k+4:k<BPK_REVERB?k-4:255;}
static uint16_t bp_ink(unsigned k){unsigned m=bp_macro_of(k);return m<8?bp_macro_ink[m]:bp_other_ink[k-BPK_REVERB];}
static unsigned bp_percent(unsigned k){
    if(k==BPK_VOICES)return direct.bp_choice<BP_NAMES?bp_voice_mode[direct.bp_choice]*50u:0;
    return bp_knob[k]*100u/127u;
}
static int bp_profile_top(unsigned m,int u){
    const uint8_t (*p)[2]=bp_profile[m];
    for(unsigned i=1;i<11 && (i==1 || p[i][0]);i++)
        if(u<=p[i][0]){
            int x0=p[i-1][0],x1=p[i][0],y0=p[i-1][1],y1=p[i][1];
            return x1>x0?y0+(y1-y0)*(u-x0)/(x1-x0):y1;
        }
    return 100;
}
static uint16_t bp_gradient(const uint16_t *stop,unsigned c){
    return c<24?panel_mix(stop[0],stop[1],c*100/24):panel_mix(stop[1],stop[2],(c-24)*100/(BPF_COLS-25));
}
static void bp_field(uint32_t now,int sounding,const uint8_t *pitches,unsigned held){
    static const uint16_t rear[3]={RGB(191,135,248),RGB(104,156,233),RGB(208,165,255)};
    static const uint16_t front[3]={RGB(66,149,172),RGB(138,255,217),RGB(105,147,219)};
    static const uint16_t period[3]={3400,4200,2800};
    static const float base[3]={46,74,82},a1[3]={12,9,5},f1[3]={.05f,.045f,.06f},p1[3]={0,2,4},
                       a2[3]={6,4,3},f2[3]={.13f,.11f,.15f},p2[3]={1,0,.5f};
    int lift[3],dx[3],dy[3];
    for(unsigned l=0;l<3;l++){
        float energy=0;
        for(unsigned i=0;i<held;i++){int d=(int)pitches[i]-(48+12*(int)l);energy+=1.f/(1.f+(d<0?-d:d)/8.f);}
        lift[l]=(int)(energy*10>22?22:energy*10);
        unsigned t=sounding?bp_tri(now,period[l],l*300):512;
        dx[l]=((int)t-512)*6/512;dy[l]=(512-(int)t)*4/512;
    }
    int lights[8][2];   /* each light's left edge and width; height from its knob */
    int tall[8];
    for(unsigned m=0;m<8;m++){
        int v=(int)bp_percent(m<4?m+BPK_ATTACK:m-4);
        int w=27*(74+205*v/100)/100;
        lights[m][0]=15+27*(int)m-w/2;lights[m][1]=w;tall[m]=74*(24+76*v/100)/100;
    }
    for(unsigned c=0;c<BPF_COLS;c++){
        int x=3+4*(int)c,light_top[8];
        float top[3];
        for(unsigned l=0;l<3;l++){
            float xx=(float)(x+dx[l]);
            top[l]=base[l]+a1[l]*fm_sinf(xx*f1[l]+p1[l])+a2[l]*fm_sinf(xx*f2[l]+p2[l])+(float)(dy[l]-lift[l]);
        }
        for(unsigned m=0;m<8;m++){
            int u=x-lights[m][0];
            light_top[m]=u<0||u>lights[m][1]?999:88-tall[m]+tall[m]*bp_profile_top(m,u*100/lights[m][1])/100;
        }
        uint16_t ink_rear=bp_gradient(rear,c),ink_front=bp_gradient(front,c);
        for(unsigned r=0;r<BPF_ROWS;r++){
            int y=3+4*(int)r;
            /* A dot on a surface's edge takes the share of it the edge covers,
             * so the surfaces glide instead of jumping a whole dot row. */
            uint16_t ink=RGB(50,64,80);
            const uint16_t face[3]={ink_rear,RGB(204,137,183),ink_front};
            for(unsigned l=0;l<3;l++){
                float cover=((float)y+4.f-top[l])*25.f;
                if(cover>=100.f)ink=face[l];
                else if(cover>0.f)ink=panel_mix(ink,face[l],(unsigned)cover);
            }
            for(unsigned m=0;m<8;m++)if(y>=light_top[m] && y<=88)ink=panel_mix(ink,bp_macro_ink[m],80);
            cv_rect(x,y,3,3,ink);
        }
    }
}
static void bp_ring(int cx,int cy,unsigned percent,uint16_t ink,int lit){
    uint16_t edge=lit?ink:panel_mix(RGB(9,14,23),ink,45);
    for(int dy=-10;dy<=10;dy++){
        int w=0;while((w+1)*(w+1)+dy*dy<=100)w++;
        cv_rect(cx-w,cy+dy,2*w+1,1,RGB(48,46,53));
    }
    for(int a=0;a<360;a+=8){
        float r=a*.0174532925f;
        cv_rect(cx+(int)(fm_cosf(r)*10.f)-1,cy+(int)(fm_sinf(r)*10.f)-1,2,2,edge);
    }
    float n=(-128.f+256.f*percent/100.f-90.f)*.0174532925f;
    cv_line(cx+(int)(fm_cosf(n)*4.f),cy+(int)(fm_sinf(n)*4.f),cx+(int)(fm_cosf(n)*8.f),cy+(int)(fm_sinf(n)*8.f),lit?P_TEXT:P_GRAY);
}
static void bp_value_text(unsigned k,char *value){
    unsigned v=bp_knob[k];
    if(BP_PAD(k)){const char *t=v?"On":"Off";for(unsigned n=0;(value[n]=t[n]);n++){}}
    else if(k==BPK_VOICES){
        unsigned m=direct.bp_choice<BP_NAMES?bp_voice_mode[direct.bp_choice]:0;
        unsigned mono=direct.bp_choice<BP_NAMES && (bp_flags[direct.bp_choice]&BP_MONO);
        const char *t=m==BPV_POLY?"Poly":m==BPV_MONO?"Mono":mono?"Auto Mono":"Auto Poly";
        for(unsigned n=0;(value[n]=t[n]);n++){}
    }
    else if(k==BPK_PITCH){
        int st=((int)v-64)*(int)bp_pitch_range/63;
        panel_value(value,st<0?"-":st?"+":"",(unsigned)(st<0?-st:st)," st");
    }else cb_number(v,value);
}
/* The stage (field and rings) and the control line under it. */
static void bp_draw_page(unsigned page,const char *status,unsigned full){
    uint8_t pitches[8];unsigned held=0;
    for(unsigned i=0;i<8;i++)if(bp_voice[i].key)pitches[held++]=bp_voice[i].pitch;
    cv_begin(224,112,RGB(9,14,23));
    bp_field(plat_ms(),held>0,pitches,held);
    if(page<2){
        for(unsigned m=0;m<8;m++){
            unsigned k=m<4?m+BPK_ATTACK:m-4,lit=0;
            for(unsigned c=0;c<4;c++)lit|=bp_page_knobs[page][c]==k;
            bp_ring(15+27*(int)m,95,bp_percent(k),bp_macro_ink[m],(int)lit);
        }
    }else for(unsigned c=0;c<4;c++){
        unsigned k=bp_page_knobs[page][c];
        if(k!=BPK_NONE)bp_ring(28+54*(int)c,95,bp_percent(k),bp_ink(k),1);
    }
    cv_blit(8,50);
    char value[12]="--",head[16];
    bp_value_text(bp_focus,value);
    /* The control line: only when its text changes. */
    static uint32_t line;
    uint32_t sig=bp_focus|(uint32_t)bp_knob[bp_focus]<<5|page<<12|(uint32_t)held<<15|((uintptr_t)status&0xffffu)<<19;
    for(unsigned i=0;i<held;i++)sig=sig*31u+pitches[i];
    if(!full && sig==line)return;
    line=sig;
    cv_begin(240,42,C_BLACK);
    cv_text(8,0,&FONT_B,bp_knob_names[bp_focus],P_TEXT);
    cv_text(232-text_w(&FONT_B,value),0,&FONT_B,value,bp_ink(bp_focus));
    panel_value(head,"",page+1,"/5");
    int x=cv_text(8,24,&FONT_XS,bp_page_names[page],P_GRAY);
    cv_text(x+6,24,&FONT_XS,head,P_GRAY);
    char notes[40];unsigned n=0;
    static const char *const name[12]={"C","C#","D","Eb","E","F","F#","G","Ab","A","Bb","B"};
    for(unsigned i=0;i<held && i<5;i++){
        for(const char *s=name[pitches[i]%12];*s;)notes[n++]=*s++;
        cb_number(pitches[i]/12-1,notes+n);while(notes[n])n++;
        notes[n++]=' ';notes[n++]=' ';
    }
    notes[n?n-2:0]=0;
    const char *right=held?notes:status;
    cv_text(232-text_w(&FONT_XS,right),24,&FONT_XS,right,held?P_GRAY:P_MINT);
    cv_blit(0,163);
}
