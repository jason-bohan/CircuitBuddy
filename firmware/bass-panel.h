/* SPDX-License-Identifier: MPL-2.0 */
/* Panel page for the Bass engine (engine type 4), 240 x 240, panel system. docs/BASS_ENGINE.md
 *
 * A SELECT turn steps through five knob pages (cb_knob_page 0..4), as FM and
 * Chord turn to their second page; entering the page starts on the first, so
 * K1 Cutoff and K2 Resonance stay where they were. The stage draws what the
 * page's knobs change:
 *   1 Filter    K1 Cutoff, K2 Resonance   the response, and how far Env Mod and Accent sweep it
 *   2 Envelope  K1 Env Mod, K2 Decay      the cutoff over 1.5 s, normal and accented
 *   3 Accent    K1 Accent, K2 Drive       the saturator's curve, normal and accented level
 *   4 Voice     K1 Wave, K2 Slide         one cycle of the saw-to-square morph, and the glide
 *   5 Preset    K1 Preset, K2 Env Mod     the 16 presets; a preset leaves Mono/Poly and the arp
 * The ARP strip under the stage repaints alone on each step (panel_bass_arp).
 *
 * Included by app.c after the panel helpers and before fm-panel.h. The pages
 * themselves (BASS_PAGES, bass_knobs) are in bass.h, with the patch. */
static void panel_bass_arp(unsigned arp){
    cv_begin(224,31,C_BLACK);cv_text(0,0,&FONT_XS,"ARP",P_SKY);
    static const char *const modes[]={"Off","Up  /  1/16","Down  /  1/16","Up-down  /  1/16"};
    cv_text(24,0,&FONT_XS,modes[arp],P_TEXT);
    for(unsigned i=0;i<16;i++){
        unsigned h=arp==1?i%4:arp==2?3-i%4:arp==3?(i%6<3?i%6:6-i%6):0;
        cv_rect(14*i,26-h*3,12,3,arp && i==bass_clock_steps%16?P_TEXT:arp?P_SKY:P_RULE);
    }
    cv_blit(8,121);
}

/* The filter's response as the knobs set it: cutoff at the knee, resonance as its peak. */
static void bass_curve(int knee,unsigned res,uint16_t ink,int fill){
    int prev=20;
    for(int x=0;x<224;x++){
        int d=x-knee,dist=d<0?-d:d,y=d<0?20:cb_bound(20+d,62);
        if(dist<14)y-=(int)res*(14-dist)/100;
        if(fill)cv_rect(x,y+2,1,62-y,RGB(16,38,52));
        cv_line(x,prev,x,y+1,ink);prev=y;
    }
}

static void panel_bass_stage(const struct bass_patch *p,unsigned page){
    const uint16_t sky=P_SKY,warm=P_WARN;
    panel_stage(70);
    for(int x=0;x<224;x+=28)cv_rect(x,6,1,58,P_GRID);
    if(page==0 || page==4){
        /* The sweep: where the envelope takes the knee (sky), and an accent further (amber). */
        int knee=14+p->cutoff*182/127;
        int env=p->envmod*182*17/(127*24),acc=p->accent*182*12/(127*24);
        int top=cb_bound(knee+env,222),hot=cb_bound(knee+env+acc,222);
        cv_rect(knee,2,top-knee+1,3,panel_mix(P_STAGE,sky,45));
        if(hot>top)cv_rect(top,2,hot-top+1,3,panel_mix(P_STAGE,warm,55));
        bass_curve(hot,p->resonance,panel_mix(P_STAGE,warm,40),0);
        bass_curve(knee,p->resonance,sky,1);
    }else if(page==1){
        /* The cutoff over 1.5 s: the normal decay (sky), an accented note's 200 ms (amber). */
        float tau=.2f*fm_exp2f(3.32f*p->decay/127.0f),depth=p->envmod/127.0f;
        int prev_n=62,prev_a=62;
        for(int x=0;x<224;x++){
            float t=1.5f*x/223.0f;
            int yn=62-(int)(54.0f*depth*fm_expf(-t/tau)),ya=62-(int)(54.0f*fm_minf(1.0f,depth+p->accent/254.0f)*fm_expf(-t/.2f));
            cv_rect(x,yn,1,63-yn,RGB(16,38,52));
            cv_line(x,prev_a,x,ya,panel_mix(P_STAGE,warm,75));cv_line(x,prev_n,x,yn,sky);
            prev_n=yn;prev_a=ya;
        }
        char ms[20];panel_value(ms,"",(unsigned)(tau*1000.0f)," ms");
        cv_text(220-text_w(&FONT_T,ms),2,&FONT_T,ms,P_GRAY);
        cv_text(4,2,&FONT_T,"1.5 s",P_GRAY);
    }else if(page==2){
        /* The saturator: input across, output up. Normal level (sky) and accented (amber). */
        float drive=1.0f+6.0f*p->drive/127.0f,makeup=1.6f/(1.0f+.45f*(drive-1.0f));
        int prev=34;
        for(int x=0;x<224;x++){
            float in=(x-112)/112.0f*1.6f,out=drive>1.0f?bass_clip(in*drive)*makeup:in;
            int y=cb_bound(34-(int)(out*26.0f),66);
            cv_line(x,prev,x,y,sky);prev=y;
        }
        cv_rect(0,34,224,1,P_RULE);cv_rect(112,4,1,62,P_RULE);
        unsigned lvl=62*100/185,hot=(unsigned)(62*(100+85*p->accent/127)/185);
        cv_rect(198,64-lvl,8,lvl,panel_mix(P_STAGE,sky,60));
        cv_rect(210,64-hot,8,hot,panel_mix(P_STAGE,warm,80));
        cv_text(4,2,&FONT_T,"DRIVE",P_GRAY);
    }else{
        /* One cycle of the oscillator, saw morphing to square, then the slide as a glide. */
        float w=p->wave/127.0f;int prev=34;
        for(int x=0;x<112;x++){
            float ph=x/112.0f,saw=2*ph-1,sq=ph<.5f?1.0f:-1.0f,v=saw+w*(sq-saw);
            int y=34-(int)(v*24.0f);
            cv_line(x,prev,x,y,sky);prev=y;
        }
        float tau=.006f*fm_exp2f(5.0f*p->slide/127.0f);prev=56;
        for(int x=120;x<224;x++){
            float t=(x-120)/103.0f*.6f;int y=56-(int)(44.0f*(1.0f-fm_expf(-t/tau)));
            cv_line(x,prev,x,y,warm);prev=y;
        }
        char ms[20];panel_value(ms,"",(unsigned)(tau*1000.0f)," ms");
        cv_text(220-text_w(&FONT_T,ms),2,&FONT_T,ms,P_GRAY);
        cv_text(124,2,&FONT_T,"SLIDE",P_GRAY);
    }
    /* Which of the five knob pages is showing: a dot each along the stage's foot. */
    for(unsigned i=0;i<BASS_PAGES;i++)cv_rect(100+8*i,66,5,2,i==page?P_TEXT:P_RULE);
    cv_blit(8,50);
}

static void panel_bass(unsigned lane){
    struct bass_patch p=bass_lane[lane].patch;char slot[20]="LOCAL",n[12],m[12];
    unsigned page=cb_knob_page<BASS_PAGES?cb_knob_page:0,preset=bass_preset_of(&p);
    if(lane<6)panel_value(slot,"SLOT ",lane+3,"");
    panel_header("ENGINE","BASS",P_SKY,lane==BASS_TRACK_TWO_SLOT?"TRACK 2":slot);
    /* The title is the preset (or Custom once a knob moves off it), in the space left of the chips. */
    const char *title=preset<BASS_PRESETS?bass_preset_name[preset]:"Custom";
    cv_begin(124,31,C_BLACK);
    if(text_w(&FONT_M,title)<=116)cv_text(8,-1,&FONT_M,title,P_TEXT);else cv_text(8,4,&FONT_B,title,P_TEXT);
    cv_blit(0,19);cv_begin(116,31,C_BLACK);cv_blit(124,19);
    for(unsigned i=0;i<2;i++){
        cv_begin(46,17,p.poly==i?P_SKY:panel_mix(C_BLACK,P_SKY,15));
        const char *label=i?"POLY 4":"MONO";cv_text((46-text_w(&FONT_XS,label))/2,0,&FONT_XS,label,p.poly==i?C_BLACK:P_GRAY);cv_blit(132+50*i,26);
    }
    panel_bass_stage(&p,page);
    panel_bass_arp(p.arp);
    static const char *const k1[BASS_PAGES]={"K1 Cutoff 1/5","K1 Env Mod 2/5","K1 Accent 3/5","K1 Wave 4/5","K1 Preset 5/5"};
    static const char *const k2[BASS_PAGES]={"K2 Resonance","K2 Decay","K2 Drive","K2 Slide","K2 Env Mod"};
    const uint8_t a[BASS_PAGES]={p.cutoff,p.envmod,p.accent,p.wave,(uint8_t)(preset<BASS_PRESETS?preset*127/(BASS_PRESETS-1):0)};
    const uint8_t b[BASS_PAGES]={p.resonance,p.decay,p.drive,p.slide,p.envmod};
    cb_number(a[page],n);cb_number(b[page],m);
    if(page==3)panel_control(0,k1[page],p.wave==0?"Saw":p.wave==127?"Square":n,a[page],P_SKY);
    else if(page==4)panel_control(0,k1[page],preset<BASS_PRESETS?bass_preset_name[preset]:"Custom",preset<BASS_PRESETS?a[page]:-1,P_SKY);
    else panel_control(0,k1[page],n,a[page],P_SKY);
    panel_control(1,k2[page],m,b[page],page==2?P_WARN:P_SKY);
    if(lane==BASS_TRACK_TWO_SLOT)
        panel_keys(PK("SEL","Mono/Poly",0),PK("TURN","Pages",P_SKY),PK("BASS","Session",0));
    else panel_keys(PK("SEL","Mono/Poly",0),PK("ARP","Open",P_SKY),PK("REC","Phrase",P_REC));
}
