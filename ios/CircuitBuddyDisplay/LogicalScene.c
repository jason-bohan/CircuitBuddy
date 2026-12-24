/* SPDX-License-Identifier: MPL-2.0 */
#include "LogicalScene.h"
#include "../../firmware/shapes.h"
#include <math.h>
#include <stdio.h>

enum { INK=0, PANEL=0x0a1117, RULE=0x27363d, GRID=0x162128, WHITE=0xf0f4f6,
       GRAY=0x808c94, DIM=0x465862, SKY=0x87d5fb, MINT=0x86e3c1, TRIM=0x86c8f9,
       LOOP=0xc4a1f4, WAVE=0x86dcd3, REC=0xff5c5c, AMBER=0xf0c878, FULL=16383 };
static const unsigned pads[]={0x20c8a0,0xe04868,0x4070e8,0xa45ce0,0x68d884,0xe06cb6,0x3cb6e8,0xb4a0dc};

static unsigned shade(unsigned c, unsigned pct){
    unsigned rgb=0;
    for(unsigned shift=0;shift<=16;shift+=8) rgb |= (((c>>shift)&255)*pct/100)<<shift;
    return rgb;
}
/* pct % of b painted over a, the browser's mix(). */
static unsigned blend(unsigned a, unsigned b, unsigned pct){
    unsigned rgb=0;
    for(unsigned shift=0;shift<=16;shift+=8)
        rgb |= (((a>>shift&255)*(100-pct)+(b>>shift&255)*pct)/100)<<shift;
    return rgb;
}
static void box(const CBCanvas *c,float x,float y,float w,float h,float r,unsigned color){
    if(w>0 && h>0)c->box(c->ctx,x,y,w,h,r,color);
}
static void label(const CBCanvas *c,float x,float y,float width,float size,unsigned color,const char *s){
    c->label(c->ctx,x,y,width,size,color,s);
}
static void header(const CBCanvas *c,const char *section,const char *title,unsigned color,const char *detail){
    box(c,0,0,844,40,0,shade(color,20)); box(c,0,39,844,1,0,shade(color,55));
    label(c,56,10,80,16,color,section); label(c,144,10,316,16,WHITE,title);
    label(c,470,11,247,15,WHITE,detail); /* the native Song/Live button follows */
}
static void knob(const CBCanvas *c,int x,int k,unsigned id,unsigned pos,unsigned number,unsigned color){
    static const char *const names[]={"","Loop in","Loop out","Cutoff","Resonance","Start","Length","In","Out","Scan"};
    if(!id || id>=sizeof names/sizeof *names)return;
    const float begin=2.3561945f, end=begin+4.712389f*pos/127;
    c->arc(c->ctx,x+12,352,11,0,6.2831853f,RULE);
    if(pos)c->arc(c->ctx,x+12,352,11,begin,end,color);
    box(c,x+10+5.5f*cosf(end),350+5.5f*sinf(end),4,4,2,WHITE);
    char line[32]; snprintf(line,sizeof line,"K%d  %s",k,names[id]);
    label(c,x+34,326,166,14,color,line);
    snprintf(line,sizeof line,"%u%s",number,(id<=2 || id==7 || id==8)?" ms":"");
    label(c,x+34,342,166,26,WHITE,line);
}
static void footer(const CBCanvas *c,const CBLogicalState *s,unsigned color,const char *hint,bool knobs){
    box(c,0,318,844,1,0,RULE);
    if(knobs){
        knob(c,56,1,s->k1_label,s->k1_value,s->k1_number,color);
        knob(c,276,2,s->k2_label,s->k2_value,s->k2_number,color);
    }
    label(c,500,346,300,15,GRAY,hint);
    if(s->has_status){
        char status[56]; snprintf(status,sizeof status,"FM-1  %d%%   ·   %d dropout%s",s->cpu_pct,s->xruns,s->xruns==1?"":"s");
        label(c,500,325,300,14,s->xruns?AMBER:GRAY,status);
        if(s->wave_read_phase){
            char timing[80];
            if(s->wave_read_phase==2)snprintf(timing,sizeof timing,"Rhythm WAV %s%u ms · FM-1 misses %s%u",
                s->wave_read_ms==0xfffffffu?"≥":"",s->wave_read_ms,s->wave_read_misses==FULL?"≥":"+",s->wave_read_misses);
            else snprintf(timing,sizeof timing,"Rhythm WAV read %s",s->wave_read_phase==1?"in progress":"incomplete");
            label(c,500,365,300,12,s->wave_read_phase==3 || s->wave_read_misses?AMBER:GRAY,timing);
        }
    }
}
static float sample_x(unsigned mark,unsigned start,unsigned end){
    return 56+732*fminf(1,fmaxf(0,((float)mark-start)/(end-start)));
}
static void sample(const CBCanvas *c,const CBLogicalState *s){
    unsigned a=s->trim_in,b=s->trim_out,li=s->loop_in,lo=s->loop_out;
    if(!b){a=li=0; b=lo=FULL;}
    unsigned start=s->view_in,end=s->view_out;
    if(end<=start){start=0;end=FULL;}
    const float left=sample_x(a,start,end),right=sample_x(b,start,end);
    const float lin=sample_x(li,start,end),lout=sample_x(lo,start,end);
    char detail[64]; snprintf(detail,sizeof detail,"PAD %d   ·   %d ms   ·   %s",s->track,s->duration_ms,s->active_pair?"LOOP":"TRIM");
    header(c,"SAMPLE",s->title,MINT,detail);
    box(c,56,72,732,196,8,PANEL);
    if(s->active_pair)box(c,lin,82,lout-lin,176,0,0x201b34);
    for(int i=1;i<8;i++)box(c,56+i*91.5f,82,1,174,0,GRID);
    box(c,56,170,732,1,0,RULE);
    for(unsigned i=0;i<s->peaks_known;i++){
        float x=56+i*7.32f,top=170-((int)s->peaks[i][1]-64)*1.30f;
        float bottom=170-((int)s->peaks[i][0]-64)*1.30f;
        box(c,x,top,7.5f,bottom-top+1,0,x>=left && x<=right?WAVE:DIM);
    }
    unsigned tc=s->active_pair?shade(TRIM,55):TRIM,lc=s->active_pair?LOOP:shade(LOOP,60);
    box(c,left,78,2,160,0,tc); box(c,left,78,13,4,0,tc);
    box(c,right-2,78,2,160,0,tc); box(c,right-13,78,13,4,0,tc);
    box(c,lin,142,2,109,0,lc); box(c,lout-2,142,2,109,0,lc);
    box(c,lin,250,lout-lin,2,0,lc);
    for(int i=0;i<10;i++){box(c,lin,240+i,i+1,1,0,lc);box(c,lout-i-1,240+i,i+1,1,0,lc);}
    if(s->cursor!=CB_CURSOR_NONE && s->cursor>=start && s->cursor<=end)
        box(c,sample_x(s->cursor,start,end),78,2,180,0,WHITE);
    if(start || end!=FULL){
        label(c,64,80,60,13,GRAY,"ZOOM"); box(c,56,280,732,3,1,RULE);
        box(c,56+730.0f*start/FULL,280,2+730.0f*(end-start)/FULL,3,1,WHITE);
    }
    if(s->fine){box(c,730,82,49,20,4,WHITE);label(c,739,83,38,13,INK,"FINE");}
    footer(c,s,s->active_pair?LOOP:TRIM,s->active_pair?"Hold a key: plays In, then loops":"Hold a key: plays In to Out",true);
}
static void phrase(const CBCanvas *c,const CBLogicalState *s){
    int bars=s->phrase_bars?s->phrase_bars:8, visible=bars<8?bars:8;
    int bar=s->bar?(s->bar-1)%bars:0,first=bar/8*8;
    int low=60,high=64;
    for(unsigned i=0;i<s->note_count;i++){
        int pitch=s->notes[i].pitch;
        if(pitch<low)low=pitch;
        if(pitch>high)high=pitch;
    }
    low-=2;high+=2;
    float rh=230.0f/(high-low+1),bw=692.0f/visible;
    char track[24],detail[72],tempo[22]="";
    snprintf(track,sizeof track,"TRACK %d",s->phrase_track?s->phrase_track:s->track);
    if(s->bpm_x10)snprintf(tempo,sizeof tempo,"  ·  %.1f BPM",s->bpm_x10/10.0);
    snprintf(detail,sizeof detail,"%sBAR %u / %u%s",s->record_mode==1?"REC OVERDUB   ":s->record_mode==2?"REC REPLACE   ":"",s->bar_origin+bar+1,s->bar_origin+bars,tempo);
    header(c,track,*s->title?s->title:"PHRASE",SKY,detail);
    for(int pitch=high;pitch>=low;pitch--){
        float y=56+(high-pitch)*rh;
        bool black=((1u<<(pitch%12))&0x54a)!=0;
        box(c,96,y,692,rh,0,black?0x0e161d:PANEL);
        box(c,56,y+.5f,36,fmaxf(1,rh-1),0,black?0x1e242a:0xc8ced4);
        if(pitch%12==0 && rh>=10){char n[16];snprintf(n,sizeof n,"C%d",pitch/12-1);label(c,59,y,30,10,INK,n);}
    }
    for(int i=0;i<=visible;i++){
        float x=96+i*bw;box(c,x,56,1.5f,230,0,RULE);
        if(i<visible && first+i<bars){
            char n[16];snprintf(n,sizeof n,"%u",s->bar_origin+first+i+1);label(c,x+4,40,32,12,first+i==bar?WHITE:GRAY,n);
            for(int beat=1;beat<4;beat++)box(c,x+beat*bw/4,56,1,230,0,GRID);
        }
    }
    for(unsigned i=0;i<s->note_count;i++){
        CBNote n=s->notes[i];
        float x=96+((float)n.start/96-first)*bw, end=fminf(788,x+n.length*bw/96);
        if(end<=96 || x>=788)continue;
        float y=57+(high-n.pitch)*rh,left=fmaxf(x,96);
        box(c,left,y,fmaxf(1,end-left-1),fmaxf(1,rh-2),1,SKY);
        if((n.flags&CB_NOTE_ATTACK) && x>=96)box(c,x,y,fminf(3,end-left),fmaxf(1,rh-2),1,WHITE);
    }
    if(s->bar)box(c,96+(bar-first+s->step/16.0f+s->tick/1536.0f)*bw,52,2,238,0,WHITE);
    footer(c,s,SKY,"Hold a note for its gate and pitch",true);
}
static void kit(const CBCanvas *c,const CBLogicalState *s){
    char detail[24];snprintf(detail,sizeof detail,"TRACK %d",s->track);
    box(c,0,0,844,40,0,shade(MINT,20));box(c,0,39,844,1,0,shade(MINT,55));
    float section=c->text_width(c->ctx,15,"RHYTHM");
    label(c,56,12,section,15,MINT,"RHYTHM");
    label(c,56+section+10,12,64,15,WHITE,"·  KIT");
    float right=788;
    if(s->title[0]){
        float width=fminf(350,c->text_width(c->ctx,15,s->title));
        label(c,right-width,12,width,15,GRAY,s->title);
        right-=width+20;
    }
    float width=c->text_width(c->ctx,15,detail);
    label(c,right-width,12,width,15,WHITE,detail);
    for(unsigned i=0;i<8;i++){
        int x=56+i%4*188,y=56+i/4*130;
        unsigned color=pads[s->kit_colour[i]<8?s->kit_colour[i]:i];
        int border=s->kit_selected==i?3:1;
        box(c,x,y,176,118,10,border==3?WHITE:shade(color,75));
        bool held=(s->kit_held>>i)&1;
        box(c,x+border,y+border,176-2*border,118-2*border,10-border,shade(color,held?85:16));
        char n[4];snprintf(n,sizeof n,"%u",i+1);label(c,x+12,y+8,80,24,held?INK:color,n);
        if(s->kit_wave_mask & (1u<<i)){
            float points[64],extent=1;
            for(unsigned j=0;j<16;j++)extent=fmaxf(extent,fmaxf(64-s->kit_wave[i][j][0],s->kit_wave[i][j][1]-64));
            for(unsigned j=0;j<16;j++){
                float px=x+50+j*(114.0f/15);
                float top=y+56-(s->kit_wave[i][j][1]-64)*26.0f/extent;
                float bottom=y+56-(s->kit_wave[i][j][0]-64)*26.0f/extent;
                points[2*j]=points[2*(31-j)]=px;
                points[2*j+1]=top;points[2*(31-j)+1]=fmaxf(top+0.75f,bottom);
            }
            c->polygon(c->ctx,points,32,held?INK:shade(color,80));
        }
        label(c,x+12,y+94,152,13,held?INK:shade(color,60)+0x666666,s->kit_name[i]);
    }
    footer(c,s,MINT,"Tap a pad to hear it  ·  SEL edits",true);
}
static void engine_header(const CBCanvas *c,const CBLogicalState *s,const char *name,const char *setting){
    char detail[48];
    if(s->track)snprintf(detail,sizeof detail,"TRACK %u   ·   %s",s->track,setting);
    else snprintf(detail,sizeof detail,"%s",setting);
    header(c,"ENGINE",name,SKY,detail);
}

/* A knob whose caption and value are words, e.g. "K1  Quality" / "Maj" (Chord and FM pages). */
static void knob_caption(const CBCanvas *c,int x,const char *caption,unsigned pos,const char *value,unsigned color){
    const float begin=2.3561945f, end=begin+4.712389f*pos/127;
    c->arc(c->ctx,x+12,352,11,0,6.2831853f,RULE);
    if(pos)c->arc(c->ctx,x+12,352,11,begin,end,color);
    box(c,x+10+5.5f*cosf(end),350+5.5f*sinf(end),4,4,2,WHITE);
    label(c,x+34,326,166,14,color,caption);
    label(c,x+34,342,166,26,WHITE,value);
}
/* engine_header with the page's own colour (FM is amber, not the sky blue). */
static void engine_header_tint(const CBCanvas *c,const CBLogicalState *s,const char *name,unsigned color,const char *setting){
    char detail[48];
    if(s->track)snprintf(detail,sizeof detail,"TRACK %u   ·   %s",s->track,setting);
    else snprintf(detail,sizeof detail,"%s",setting);
    header(c,"ENGINE",name,color,detail);
}

static void wave_trace(const CBCanvas *c,float frame,float width,unsigned color){
    unsigned left=(unsigned)frame,right=left<7?left+1:left;
    float fraction=frame-left,depth=frame*14,xy[256];
    for(unsigned i=0;i<128;i++){
        float value=cb_shapes[left][i]+fraction*(cb_shapes[right][i]-cb_shapes[left][i]);
        float phase=i/127.0f;
        xy[2*i]=96+1.6f*depth+phase*512;
        xy[2*i+1]=216-depth-phase*26-value*.34f;
    }
    c->stroke(c->ctx,xy,128,width,color);
}

static void wavetable(const CBCanvas *c,const CBLogicalState *s){
    static const char *const chorus[]={"CHORUS OFF","CHORUS I","CHORUS II","CHORUS I+II"};
    engine_header(c,s,"WTS",chorus[s->chorus]);
    box(c,56,56,732,230,8,PANEL);
    float pos=s->scan*7.0f/127;
    for(int frame=7;frame>=0;frame--)wave_trace(c,frame,1.2f,shade(SKY,24+5*(7-frame)));
    wave_trace(c,pos,3.5f,SKY);
    char name[24];snprintf(name,sizeof name,"FRAME %.1f / 8",pos+1);
    label(c,666,68,110,13,GRAY,name);
    float length=652.0f*s->scan/127;
    box(c,96,264,652,3,1,RULE);box(c,96,264,length,3,1,SKY);
    box(c,93+length,256,6,18,2,WHITE);
    footer(c,s,SKY,"Hold a key and turn K2",false);
    knob(c,276,2,9,s->scan,s->scan,SKY);
}

/* Bass (docs/BASS_ENGINE.md), drawn as web/second-screen.js drawBass does. The filter is the four-pole
   ladder's response (1+k)/((1+s)^4 + k): 24 dB per octave past the cutoff, a resonant peak, and the
   passband held at 0 dB, as the 150 Hz highpass in the engine's feedback keeps the low end. */
static const char *const bass_presets[]={"Classic Acid","Squelch","Deep Sub","Rubber","Screamer","Square Pluck",
    "Dark Roll","Bubble","Plastic","Hollow","Tight","Long Sweep","Grit","Velvet","Chirp","Mellow","Custom"};
static float bass_cutoff_hz(unsigned cutoff){return 60*powf(4000.0f/60,cutoff/127.0f);}
static float bass_db(float f,float fc,float k){
    float w=f/fc,a=1-w*w,re=a*a-4*w*w+k,im=4*w*a;
    return 20*log10f(1+k)-10*log10f(re*re+im*im);
}
static float bass_x(float f,float x,float w){return x+10+(w-20)*fminf(1,fmaxf(0,log2f(f/20)/9.6f));}
static void bass_response(const CBCanvas *c,float x,float w,float fc,float k,float width,unsigned color,bool fill){
    enum { points=160 };
    float xy[(points+2)*2];
    for(int i=0;i<points;i++){
        float f=20*exp2f(9.6f*i/(points-1)),db=fminf(18,fmaxf(-54,bass_db(f,fc,k)));
        xy[2*i]=x+10+(w-20)*i/(points-1);
        xy[2*i+1]=128+(18-db)*88/72;
    }
    xy[2*points]=x+w-10;xy[2*points+1]=216;xy[2*points+2]=x+10;xy[2*points+3]=216;
    if(fill)c->polygon(c->ctx,xy,points+2,0x1c2c37);
    c->stroke(c->ctx,xy,points,width,color);
}
static void bass(const CBCanvas *c,const CBLogicalState *s){
    static const char *const arp[]={"ARP OFF","ARP UP","ARP DOWN","ARP UP/DOWN"};
    static const unsigned upDown[]={0,1,2,3,2,1};
    bool x3=s->has_bass;
    unsigned envmod=x3?s->bass_envmod:0,accent=x3?s->bass_accent:0;
    engine_header(c,s,"BASS",arp[s->arp]);
    label(c,56,46,270,30,WHITE,x3?bass_presets[s->bass_preset<=16?s->bass_preset:16]:"Bass");
    for(unsigned i=0;i<2;i++){
        int x=604+i*92;bool active=i==s->poly;
        box(c,x,52,84,26,6,active?SKY:shade(SKY,18));
        const char *mode=i?"POLY 4":"MONO";
        float w=c->text_width(c->ctx,14,mode);
        label(c,x+(84-w)/2,56,w,14,active?INK:GRAY,mode);
    }
    char text[32];
    if(x3){ /* Accent and Drive meters between the name and the chips. */
        const unsigned value[2]={accent,s->bass_drive},color[2]={AMBER,MINT};
        const char *const name[2]={"ACCENT","DRIVE"};
        for(unsigned i=0;i<2;i++){
            float x=340+i*130;
            label(c,x,50,70,12,color[i],name[i]);
            snprintf(text,sizeof text,"%u",value[i]);
            float tw=c->text_width(c->ctx,12,text);
            label(c,x+110-tw,50,tw,12,WHITE,text);
            box(c,x,70,110,5,2,RULE);box(c,x,70,110.0f*value[i]/127,5,2,color[i]);
        }
    }
    /* Filter: the response at rest, the envelope's peak (dim) and the reach of env mod and accent. */
    const float fw=x3?330:732;
    box(c,56,96,fw,132,8,PANEL);
    label(c,66,104,200,12,GRAY,"FILTER  ·  24 dB/OCT");
    for(int o=1;o<10;o++)box(c,bass_x(20*exp2f(o),56,fw),124,1,92,0,GRID);
    float fc=bass_cutoff_hz(s->cutoff),k=3.88f*s->resonance/127;
    float fe=fc*exp2f(4.25f*envmod/127),fa=fe*exp2f(3.0f*accent/127);
    bass_response(c,56,fw,fc,k,2.5f,SKY,true);
    if(envmod)bass_response(c,56,fw,fe,k,1.2f,shade(SKY,45),false);
    float knee=bass_x(fc,56,fw),xe=bass_x(fe,56,fw),xa=bass_x(fa,56,fw);
    box(c,knee,119,xe-knee,3,1,SKY);box(c,xe,119,xa-xe,3,1,AMBER);
    box(c,knee-1,216,3,8,1,MINT);
    if(x3){
        /* Filter envelope over 1.5 s, in octaves of cutoff: a normal note, and an accented one (200 ms). */
        const float ex=398,ew=200;
        box(c,ex,96,ew,132,8,PANEL);
        float tau=.2f*exp2f(3.32f*s->bass_decay/127);
        snprintf(text,sizeof text,"DECAY  %u ms",(unsigned)(tau*1000+.5f));
        label(c,ex+10,104,180,12,GRAY,text);
        enum { points=60 };
        float normal[points*2],accented[points*2],peak=4.25f*envmod/127,boost=3.0f*accent/127;
        for(int i=0;i<points;i++){
            float t=1.5f*i/(points-1),x=ex+10+(ew-20)*i/(points-1);
            normal[2*i]=accented[2*i]=x;
            normal[2*i+1]=218-peak*expf(-t/tau)*90/7.25f;
            accented[2*i+1]=218-(peak+boost)*expf(-t/.2f)*90/7.25f;
        }
        box(c,ex+10,218,ew-20,1,0,RULE);
        if(accent)c->stroke(c->ctx,accented,points,1.5f,AMBER);
        c->stroke(c->ctx,normal,points,2.5f,SKY);
        /* Voice: two cycles of the saw-to-square morph, then the slide's glide over 200 ms. */
        const float vx=610,vw=178;
        box(c,vx,96,vw,132,8,PANEL);
        unsigned wave=s->bass_wave;
        if(!wave)snprintf(text,sizeof text,"WAVE  SAW");
        else if(wave==127)snprintf(text,sizeof text,"WAVE  SQUARE");
        else snprintf(text,sizeof text,"WAVE  %u%% SQUARE",(wave*100+63)/127);
        label(c,vx+10,104,158,12,GRAY,text);
        float m=wave/127.0f,cycle[128*2];
        for(int i=0;i<128;i++){
            float ph=fmodf(2.0f*i/127,1.0f),saw=1-2*ph,sq=ph<.5f?1:-1;
            if(i==127)saw=-1,sq=-1;
            cycle[2*i]=vx+10+(vw-20)*i/127.0f;
            cycle[2*i+1]=150-20*(saw+m*(sq-saw));
        }
        c->stroke(c->ctx,cycle,128,2,SKY);
        float slide=6*exp2f(5.0f*s->bass_slide/127);
        snprintf(text,sizeof text,"SLIDE  %u ms",(unsigned)(slide+.5f));
        label(c,vx+10,180,158,12,GRAY,text);
        float glide[40*2];
        for(int i=0;i<40;i++){
            float t=200.0f*i/39;
            glide[2*i]=vx+90+78*i/39.0f;
            glide[2*i+1]=216-22*(1-expf(-t/slide));
        }
        c->stroke(c->ctx,glide,40,1.5f,MINT);
    }
    label(c,56,250,42,13,s->arp?SKY:DIM,"ARP");
    for(unsigned i=0;i<16;i++){
        unsigned note=0;
        if(s->arp==1)note=i%4;
        if(s->arp==2)note=3-i%4;
        if(s->arp==3)note=upDown[i%6];
        unsigned color=s->arp?shade(SKY,70):RULE;
        if(s->arp && s->playing && s->step==i)color=WHITE;
        box(c,100+43*i,278-6*note,37,4,2,color);
    }
    footer(c,s,SKY,s->poly?"Hold a chord for four voices":"SEL for Poly",false);
    knob(c,56,1,3,s->cutoff,s->cutoff,SKY);
    knob(c,276,2,4,s->resonance,s->resonance,SKY);
}

/* Chord: the same intervals and voicings as firmware/chord.h, drawn on three octaves (web/second-screen.js drawChord). */
static unsigned chord_pitches(const CBLogicalState *s,uint8_t *out){
    static const uint8_t intervals[10][4]={{0,4,7,0},{0,3,7,0},{0,4,7,10},{0,4,7,11},{0,3,7,10},
                                          {0,2,7,0},{0,5,7,0},{0,3,6,0},{0,4,8,0},{0,4,7,14}};
    static const uint8_t counts[10]={3,3,4,4,4,3,3,3,3,4};
    unsigned quality=s->chord_quality<10?s->chord_quality:0, count=counts[quality];
    int root=s->chord_root?s->chord_root:60, pitch[4];
    for(unsigned i=0;i<count;i++)pitch[i]=root+intervals[quality][i];
    if(s->chord_voicing==1 && count>2)pitch[1]+=12;
    if(s->chord_voicing==2 && count>=3)pitch[count-2]-=12;
    if(s->chord_voicing==3){pitch[0]-=12;if(count>2)pitch[count-1]+=12;}
    for(unsigned i=0;i<count;i++){
        while(pitch[i]<29)pitch[i]+=12;
        while(pitch[i]>103)pitch[i]-=12;
        out[i]=(uint8_t)pitch[i];
    }
    return count;
}
static void chord(const CBCanvas *c,const CBLogicalState *s){
    static const char *const quality[]={"Maj","Min","7","Maj7","Min7","Sus2","Sus4","Dim","Aug","Add9"};
    static const char *const voicing[]={"Close","Open","Drop 2","Wide"};
    static const char *const strum[]={"STRUM OFF","STRUM FAST UP","STRUM SLOW UP","STRUM SLOW DOWN"};
    static const char *const note[]={"C","C#","D","D#","E","F","F#","G","G#","A","A#","B"};
    static const int white[]={0,2,4,5,7,9,11};
    static const int black[][2]={{1,0},{3,1},{6,3},{8,4},{10,5}};
    uint8_t notes[4];
    unsigned count=chord_pitches(s,notes);
    unsigned q=s->chord_quality<10?s->chord_quality:0, v=s->chord_voicing<4?s->chord_voicing:0;
    int root=s->chord_root?s->chord_root:60;
    engine_header(c,s,"CHORD",strum[s->chord_strum<4?s->chord_strum:0]);
    char name[32]; snprintf(name,sizeof name,"%s %s",note[root%12],quality[q]);
    label(c,56,50,420,40,s->chord_root?WHITE:GRAY,name);
    const char *right=s->chord_root?voicing[v]:"Hold a key";
    float rw=c->text_width(c->ctx,18,right);
    label(c,788-rw,64,rw,18,GRAY,right);
    /* Three octaves from the C below the lowest chord note. */
    int low=notes[0];
    for(unsigned i=1;i<count;i++)if(notes[i]<low)low=notes[i];
    int base=low-low%12;
    const float x0=56,y0=110,ww=732.0f/21,wh=150,bh=92;
    for(int o=0;o<3;o++)for(unsigned i=0;i<7;i++){
        int p=base+o*12+white[i]; bool lit=false;
        for(unsigned n=0;n<count;n++)lit|=notes[n]==p;
        float x=x0+(o*7+(int)i)*ww;
        box(c,x,y0,ww-2,wh,3,lit?SKY:0xc8ced4);
        if(lit && p==root)box(c,x+ww/2-6,y0+wh-22,12,12,6,INK);
    }
    for(int o=0;o<3;o++)for(unsigned i=0;i<5;i++){
        int p=base+o*12+black[i][0]; bool lit=false;
        for(unsigned n=0;n<count;n++)lit|=notes[n]==p;
        float x=x0+(o*7+black[i][1]+1)*ww-ww*0.32f;
        box(c,x,y0,ww*0.62f,bh,3,lit?SKY:0x1e242a);
        if(lit && p==root)box(c,x+ww*0.31f-5,y0+bh-18,10,10,5,INK);
    }
    footer(c,s,SKY,"SEL cycles the strum",false);
    knob_caption(c,56,"K1  Quality",q*127/9,quality[q],SKY);
    knob_caption(c,276,"K2  Voicing",v*127/3,voicing[v],SKY);
}

/* FM: two operators and the carrier cycle the modulator bends (web/second-screen.js drawFM, fmTrace). */
static void fm(const CBCanvas *c,const CBLogicalState *s){
    static const float ratio[]={0.5f,1,1.5f,2,3,4,5,7};
    static const char *const ratio_name[]={"1/2","1","3/2","2","3","4","5","7"};
    unsigned r=s->fm_ratio<8?s->fm_ratio:0, depth=s->fm_depth, feedback=s->fm_feedback, decay=s->fm_decay;
    char setting[24]; snprintf(setting,sizeof setting,"FEEDBACK %u",feedback);
    engine_header_tint(c,s,"FM",AMBER,setting);
    char title[24]; snprintf(title,sizeof title,"Ratio %s",ratio_name[r]);
    label(c,56,50,400,40,WHITE,title);
    char readout[24];
    if(depth)snprintf(readout,sizeof readout,"Depth %u",depth);
    else snprintf(readout,sizeof readout,"Pure sine");
    float rw=c->text_width(c->ctx,18,readout);
    label(c,788-rw,64,rw,18,GRAY,readout);
    /* Operator pair: modulator feeds the carrier, feedback loops the modulator on itself. */
    const float ox=56,oy=130,ow=96;
    box(c,ox,oy,ow,56,8,blend(PANEL,AMBER,25));
    float mw=c->text_width(c->ctx,13,"MOD");
    label(c,ox+ow/2-mw/2,oy+9,mw,13,AMBER,"MOD");
    char modv[12]; snprintf(modv,sizeof modv,"×%s",ratio_name[r]);
    float mv=c->text_width(c->ctx,18,modv);
    label(c,ox+ow/2-mv/2,oy+26,mv,18,WHITE,modv);
    box(c,ox,oy+90,ow,56,8,blend(PANEL,AMBER,55));
    float cw=c->text_width(c->ctx,13,"CARRIER");
    label(c,ox+ow/2-cw/2,oy+99,cw,13,INK,"CARRIER");
    float cv=c->text_width(c->ctx,18,"×1");
    label(c,ox+ow/2-cv/2,oy+116,cv,18,INK,"×1");
    box(c,ox+46,oy+56,4,34,2,depth?AMBER:RULE);
    if(feedback)c->arc(c->ctx,ox+96,oy+28,18,-1.5707963f,1.5707963f,AMBER);
    /* Two carrier cycles bent by the modulator at the current ratio, depth and feedback. */
    const float x0=200,y0=110,w=588,h=190;
    box(c,x0,y0,w,h,8,PANEL);
    box(c,x0+8,y0+h/2,w-16,1,0,RULE);
    enum { points=200 };
    float xy[points*2], prev=0;
    float index=depth*4.0f/127, fb=feedback/127.0f*0.35f*6.2831853f;
    for(int i=0;i<points;i++){
        float t=i/(points-1.0f)*2, mod=sinf(6.2831853f*ratio[r]*t+fb*prev);
        prev=mod;
        xy[2*i]=x0+8+i/(points-1.0f)*(w-16);
        xy[2*i+1]=y0+h/2-sinf(6.2831853f*t+index*mod)*(h/2-16);
    }
    c->stroke(c->ctx,xy,points,2.5f,AMBER);
    /* Decay: the modulator envelope, longer as decay rises. */
    enum { curve=61 };
    float fade[curve*2], tau=0.05f+decay/127.0f*0.9f;
    for(int i=0;i<curve;i++){
        fade[2*i]=x0+8+i/60.0f*(w-16);
        fade[2*i+1]=y0+h-10-expf(-(i/60.0f)/tau)*30;
    }
    c->stroke(c->ctx,fade,curve,1.5f,MINT);
    box(c,0,318,844,1,0,RULE);
    knob_caption(c,56,"K1  Ratio",r*127/7,ratio_name[r],AMBER);
    char value[12];
    snprintf(value,sizeof value,"%u",depth); knob_caption(c,276,"K2  Depth",depth,value,AMBER);
    snprintf(value,sizeof value,"%u",decay); knob_caption(c,496,"ENV  Decay",decay,value,MINT);
}

static void organ(const CBCanvas *c,const CBLogicalState *s){
    static const char *const names[]={"Flute","Warm","Gospel","Full"};
    static const char *const feet[]={"16'","8'","4'","2 2/3'","2'"};
    static const unsigned values[4][5]={{0,8,0,0,0},{4,8,5,0,0},{6,8,6,4,1},{6,8,7,6,5}};
    unsigned stops=s->organ_stops,speed=s->organ_speed;
    char detail[36],rate[16];
    if(s->track)snprintf(detail,sizeof detail,"TRACK %u   ·   POLY 8",s->track);
    else snprintf(detail,sizeof detail,"LOCAL   ·   POLY 8");
    unsigned tenth=7+(60*speed+63)/127;
    snprintf(rate,sizeof rate,"%u.%u Hz",tenth/10,tenth%10);
    header(c,"ENGINE","ORGAN",SKY,detail);
    box(c,56,56,732,244,8,PANEL);label(c,76,68,440,31,WHITE,names[stops]);
    box(c,88,120,668,3,0,RULE);
    for(unsigned i=0;i<5;i++){
        int x=147+138*i;unsigned v=values[stops][i],ink=i==1?MINT:SKY;
        box(c,x-1,127,2,122,0,GRID);
        for(int t=0;t<=8;t++)box(c,x-6,128+t*14,12,1,0,RULE);
        box(c,x-13,128,26,v*14,2,blend(PANEL,ink,45));
        box(c,x-22,122+v*14,44,16,3,v?ink:DIM);
        char digit[]={(char)('0'+v),0};
        label(c,x-4,123+v*14,12,13,v?INK:WHITE,digit);
        label(c,x-24,269,64,16,ink,feet[i]);
    }
    footer(c,s,SKY,"",false);
    knob_caption(c,56,"K1  Stops",stops*127/3,names[stops],SKY);
    knob_caption(c,276,"K2  Rotor",speed,rate,MINT);
}

static void song_view(const CBCanvas *c,const CBLogicalState *s){
    static const char *const names[]={"Empty","Drum kit","WTS","Resample","Bass","Chord","FM","Organ","Formant"};
    static const unsigned colors[]={DIM,MINT,SKY,REC,SKY,SKY,AMBER,SKY,MINT};
    unsigned bar=s->bar_origin+(s->bar?s->bar-1:0), first=bar/8*8;
    char detail[40];snprintf(detail,sizeof detail,"%s   ·   BAR %u",s->playing?"PLAYING":"STOPPED",bar+1);
    header(c,"SONG",s->page==CB_PAGE_KIT && *s->title?s->title:"Engine rack",WHITE,detail);
    for(unsigned b=0;b<8;b++){char n[16];snprintf(n,sizeof n,"%u",first+b+1);label(c,240+b*69,48,50,12,GRAY,n);}
    for(unsigned i=0;i<CB_TRACKS;i++){
        int y=68+i*31;
        unsigned e=s->rack[i].engine,state=s->rack[i].state,bars=s->rack[i].bars;
        if(e>=sizeof names/sizeof *names)e=0;
        unsigned color=state==CB_TRACK_MUTED?DIM:colors[e];
        if(state==CB_TRACK_SELECTED){box(c,48,y-2,748,29,6,color);box(c,49,y-1,746,27,5,shade(color,13));}
        box(c,58,y+4,18,18,4,state==CB_TRACK_SELECTED?WHITE:shade(color,60));
        char n[4];snprintf(n,sizeof n,"%u",i+1);label(c,63,y+4,12,13,INK,n);
        label(c,86,y+2,140,16,e && state!=CB_TRACK_MUTED?WHITE:GRAY,names[e]);
        for(unsigned b=0;e && bars && b<8;b++)
            box(c,237+b*69,y+1,66,23,4,shade(color,first+b<bars?55:22));
    }
    if(s->bar)box(c,236+(bar-first+s->step/16.0f)*69,64,2,250,0,WHITE);
    footer(c,s,WHITE,"Loops repeat faded after their first pass",false);
}
static const char *const buddy_labels[20]={
    "Cutoff","Resonance","Filter Env","Bloom","Attack","Decay","Sustain","Release","Reverb","Delay",
    "Compressor","Output","Pitch","Mod","Chorus","Cassette","Spinner","Freeze","Stereo Pairs","Voices"};
static const unsigned buddy_inks[20]={
    0x58d1c3,0xe1aa61,0xac97f5,0xfa819f,0x63c3ef,0xda86dc,0x6bd6a6,0xf38e7f,0xc9b2e1,0x8bd0dc,
    0xeea6ad,0x9fdac9,0xc9b2e1,0x8bd0dc,0xedadad,0xe5dd9b,0x9edcd7,0xa7bceb,0x8bd0dc,0xe5dd9b};
static const uint8_t buddy_groups[5][4]={{0,1,2,3},{4,5,6,7},{8,9,10,11},{12,13,18,19},{14,15,16,17}};
static const char *const buddy_names[5]={"FILTER","ENVELOPE","EFFECTS","BEND","PADS"};
static void buddy_value(const CBLogicalState *s,unsigned k,char *v,size_t n){
    unsigned raw=s->buddy_knobs[k];
    if(k==19)snprintf(v,n,"%s",raw==127?"Mono":raw?"Poly":s->buddy_flags&4?"Auto Mono":"Auto Poly");
    else if(k==12)snprintf(v,n,"%d st / ±%u",((int)raw-64)*(int)s->buddy_pitch_range/63,s->buddy_pitch_range);
    else if(k==13)snprintf(v,n,"%u · %ums",raw,s->buddy_mod_ms);
    else if(k>=14)snprintf(v,n,"%s",raw?"On":"Off");
    else snprintf(v,n,"%u",raw);
}
static void buddy(const CBCanvas *c,const CBLogicalState *s){
    char detail[48]="";
    if(s->has_buddy && (s->buddy_flags&1)){
        const char *category=cb_buddy_category(s->buddy_preset),*mode=s->buddy_flags&2?"Loop":"One-shot",*voice=s->buddy_flags&4?"Mono":"Poly";
        int n=snprintf(detail,sizeof detail,"%s · %s%s%s",mode,voice,*category?" · ":"",category);
        if(s->buddy_pack!=127 && n>0 && (size_t)n<sizeof detail)snprintf(detail+n,sizeof detail-(size_t)n," · Pack %u",s->buddy_pack+1u);}
    header(c,"BUDDY PLAY",s->title[0]?s->title:"Preset",LOOP,detail);
    if(!s->has_buddy || !(s->buddy_flags&1)){label(c,260,160,330,18,GRAY,s->has_buddy?"Finding preset on Rhythm…":"Waiting for Buddy Play state");return;}
    box(c,42,50,760,103,4,PANEL);
    float lift[3]={0};
    for(unsigned i=0;i<8;i++)if(s->buddy_phases[i]>=2 && s->buddy_pitches[i]){
        for(unsigned l=0;l<3;l++){float d=fabsf((float)s->buddy_pitches[i]-(48.0f+12*l));lift[l]+=10/(1+d/8);}
    }
    static const unsigned wave[3]={0xbf87f8,0xcc89b7,0x8affd9};
    for(unsigned x=46;x<798;x+=6){
        float u=(x-46)/752.0f,top[3];
        static const float base[3]={88,115,127},a[3]={8,7,4};
        for(unsigned l=0;l<3;l++)top[l]=base[l]+sinf(u*20+2*l)*a[l]-(lift[l]>22?22:lift[l]);
        unsigned m=(unsigned)(u*8),index=m<4?m+4:m-4;
        for(unsigned y=55;y<147;y+=6){
            unsigned ink=0x324050;
            for(unsigned l=0;l<3;l++)if(y>=top[l])ink=wave[l];
            if(y>=136-s->buddy_knobs[index]*.4f && y<136)ink=blend(ink,buddy_inks[index],66);
            box(c,x,y,3.5f,3.5f,0,ink);
        }
    }
    for(unsigned group=0;group<5;group++){
        float x=42+153*group;
        box(c,x,162,148,143,5,group==s->buddy_page?0x18232d:PANEL);
        label(c,x+9,170,132,14,group==s->buddy_page?LOOP:GRAY,buddy_names[group]);
        for(unsigned row=0;row<4;row++){
            unsigned i=buddy_groups[group][row],selected=i==s->buddy_focus;
            float y=190+27*row;char val[20];buddy_value(s,i,val,sizeof val);
            if(selected)box(c,x+4,y-1,140,25,3,RULE);
            c->arc(c->ctx,x+15,y+11,11,0,6.2831853f,RULE);
            if(s->buddy_knobs[i])c->arc(c->ctx,x+15,y+11,11,2.3561945f,2.3561945f+4.712389f*s->buddy_knobs[i]/127,buddy_inks[i]);
            label(c,x+30,y+1,110,11,selected?WHITE:GRAY,buddy_labels[i]);
            label(c,x+78,y+13,65,11,selected?WHITE:buddy_inks[i],val);
        }
    }
    box(c,0,316,844,1,0,RULE);
    static const char *const notes[]={"C","C#","D","Eb","E","F","F#","G","Ab","A","Bb","B"};
    for(unsigned i=0;i<8;i++){
        unsigned phase=s->buddy_phases[i],pitch=s->buddy_pitches[i],
                 color=phase==2?MINT:phase==3?LOOP:phase==1?SKY:DIM;
        float x=42+95*i;char line[24];
        box(c,x,326,90,46,4,phase?PANEL:INK);
        snprintf(line,sizeof line,"Track %u",i+1);label(c,x+8,332,78,12,color,line);
        if(phase>=2)snprintf(line,sizeof line,"%s%d%s",notes[pitch%12],(int)pitch/12-1,phase==3?" · Tail":"");
        else snprintf(line,sizeof line,"%s",phase==1?"Free":"—");
        label(c,x+8,348,78,13,phase?WHITE:DIM,line);
    }
}
void cb_draw_scene(const CBCanvas *c,const CBLogicalState *s,bool song){
    if(song)song_view(c,s);
    else if(s->page==CB_PAGE_BUDDY_PLAY)buddy(c,s);
    else if(s->page==CB_PAGE_DRUM)sample(c,s);
    else if(s->page==CB_PAGE_SYNTH && s->has_engine)wavetable(c,s);
    else if(s->page==CB_PAGE_BASS && s->has_engine)bass(c,s);
    else if(s->page==CB_PAGE_CHORD && s->has_chord)chord(c,s);
    else if(s->page==CB_PAGE_FM && s->has_fm)fm(c,s);
    else if(s->page==CB_PAGE_ORGAN && s->has_organ)organ(c,s);
    else if(s->page==CB_PAGE_SYNTH || s->page==CB_PAGE_ROLL || s->page==CB_PAGE_BASS || s->page==CB_PAGE_CHORD ||
            s->page==CB_PAGE_FM || s->page==CB_PAGE_ORGAN)phrase(c,s);
    else kit(c,s);
}
