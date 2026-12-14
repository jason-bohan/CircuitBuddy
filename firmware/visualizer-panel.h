/* SPDX-License-Identifier: MPL-2.0 */
/* Visualizer page, 240 x 240: the panel-system port of Pacdot's preview
 * (design/extended-pin/visualizer.mjs). State and clock: visualizer-state.h.
 *
 * Four beat arcs around a ring, sixteen step ticks outside them, the beat
 * number in the middle, bar and step in the lower corners. Beat 1 is amber,
 * beats 2-4 mint; stopped, the accent turns grey and the header says PAUSED.
 * It is timing, not an audio level: nothing here reads the audio.
 *
 * Redraw: opening clears the LCD once (as every page change does). After
 * that the clock repaints only what moved, each as its own small canvas:
 *   every sixteenth  the old tick, the new tick, the STEP readout   (3 blits)
 *   every beat       + the old arc, the new arc, the beat number    (+3)
 *   every bar        + the BAR readout                              (+1)
 * so at most 16 blits a beat and never a full-screen clear. Start/Stop
 * repaints the header and the stage bands (accent colour changes).
 * tests/test_visualizer.py holds the bounds.
 *
 * Every repaint goes through vz_paint, which renders the whole scene clipped
 * to its rectangle, so overlapping boxes can never erase a neighbour.
 * Arcs and ticks are drawn as distance fields with a 1 px soft edge.
 *
 * Included by app.c after the panel helpers (panel_header .. panel_keys). */
#define VZ_CX 120
#define VZ_CY 112
#define VZ_R 70.f                       /* beat arcs: centre line */
#define VZ_TICK_OUT 88.f                /* step ticks: outer end */
#define VZ_TOP 18                       /* stage rows 18..205: header above, keycaps below */
#define VZ_BAND 94                      /* two bands of 240 x 94 fit the 240 x 144 canvas */
#define VZ_LAYOUT 0x4100u               /* panel_last_layout while shown (the mixer uses 0x4000) */
#define VZ_DOWN RGB(255,196,140)        /* the preview's inks */
#define VZ_BEAT RGB(141,227,204)
#define VZ_PAUSED RGB(173,182,197)
#define VZ_ARC RGB(45,65,78)
#define VZ_TICK RGB(80,99,114)
#define VZ_LABEL RGB(167,186,195)

struct vz_state{unsigned step,playing;};
struct vz_box{int16_t x,y,w,h;};
static float vz_tick_x[16],vz_tick_y[16],vz_arc_x[4][3],vz_arc_y[4][3],vz_cos_span;
static struct vz_box vz_tick_box[16],vz_arc_box[4];
static unsigned vz_ready;

static void vz_grow(struct vz_box *b,float x,float y,float pad){
    int x0=(int)(VZ_CX+x-pad)-1,y0=(int)(VZ_CY+y-pad)-1,x1=(int)(VZ_CX+x+pad)+2,y1=(int)(VZ_CY+y+pad)+2;
    if(!b->w){b->x=x0;b->y=y0;b->w=x1-x0;b->h=y1-y0;return;}
    if(x0<b->x){b->w+=b->x-x0;b->x=x0;}
    if(y0<b->y){b->h+=b->y-y0;b->y=y0;}
    if(x1>b->x+b->w)b->w=x1-b->x;
    if(y1>b->y+b->h)b->h=y1-b->y;
}
static void vz_geometry(void){
    if(vz_ready)return;
    const float step=3.14159265f/8;     /* one sixteenth of the circle; 0 at twelve o'clock, clockwise */
    vz_cos_span=fm_cosf(1.75f*step);
    for(unsigned i=0;i<16;i++){
        float sx=fm_sinf(i*step),sy=-fm_cosf(i*step),inner=i%4?82.f:78.f;
        vz_tick_x[i]=sx;vz_tick_y[i]=sy;
        vz_grow(&vz_tick_box[i],sx*inner,sy*inner,2.5f);vz_grow(&vz_tick_box[i],sx*VZ_TICK_OUT,sy*VZ_TICK_OUT,2.5f);
    }
    for(unsigned b=0;b<4;b++){
        for(unsigned e=0;e<3;e++){      /* start, centre, end */
            float a=(4.f*b-1.75f+1.75f*e)*step;
            vz_arc_x[b][e]=fm_sinf(a);vz_arc_y[b][e]=-fm_cosf(a);
        }
        for(int k=0;k<=14;k++){
            float a=(4.f*b-1.75f+.25f*k)*step;
            vz_grow(&vz_arc_box[b],fm_sinf(a)*VZ_R,-fm_cosf(a)*VZ_R,5.5f);
        }
    }
    vz_ready=1;
}
static uint16_t vz_accent(struct vz_state s){return !s.playing?VZ_PAUSED:(s.step/4)%4?VZ_BEAT:VZ_DOWN;}
static float vz_cover(float half,float d){float c=half+.5f-d;return c<0?0:c>1?1:c;}

/* the beat number, bar and step readouts: positions shared by drawing and boxes */
#define VZ_NUM_Y (VZ_CY-27)
#define VZ_BAR_X 8
#define VZ_BAR_Y 184
#define VZ_STEP_Y 187
static void vz_texts(int x0,int y0,struct vz_state s){
    unsigned beat=(s.step/4)%4,bar=1+s.step/16,division=s.step%16;
    char n[2]={(char)('1'+beat),0},bars[12],steps[16];
    cv_text(VZ_CX-text_w(&FONT_L,n)/2-x0,VZ_NUM_Y-y0,&FONT_L,n,vz_accent(s));
    cv_text(VZ_CX-text_w(&FONT_T,"BEAT")/2-x0,VZ_CY+12-y0,&FONT_T,"BEAT",VZ_LABEL);
    panel_value(bars,bar<10?"BAR 0":"BAR ",bar,"");
    cv_text(VZ_BAR_X-x0,VZ_BAR_Y-y0,&FONT_B,bars,P_TEXT);
    panel_value(steps,division<9?"STEP 0":"STEP ",division+1,"/16");
    cv_text(232-text_w(&FONT_T,steps)-x0,VZ_STEP_Y-y0,&FONT_T,steps,VZ_LABEL);
}
static void vz_paint(struct vz_box b,struct vz_state s){
    unsigned beat=(s.step/4)%4,division=s.step%16;
    uint16_t accent=vz_accent(s);
    cv_begin(b.w,b.h,P_STAGE);
    for(int y=0;y<b.h;y++){
        float dy=b.y+y+.5f-VZ_CY;
        for(int x=0;x<b.w;x++){
            float dx=b.x+x+.5f-VZ_CX,r2=dx*dx+dy*dy;
            if(r2<64.f*64.f || r2>91.f*91.f)continue;      /* inside the arcs or outside the ticks */
            float r=fm_sqrtf(r2),cover=0;uint16_t c=P_STAGE;
            if(r<76.f){
                for(unsigned i=0;i<4 && !cover;i++){
                    float d;
                    if(dx*vz_arc_x[i][1]+dy*vz_arc_y[i][1]>=r*vz_cos_span)d=fm_fabsf(r-VZ_R);
                    else{                                    /* past either end: round cap */
                        float ax=dx-vz_arc_x[i][0]*VZ_R,ay=dy-vz_arc_y[i][0]*VZ_R;
                        float bx=dx-vz_arc_x[i][2]*VZ_R,by=dy-vz_arc_y[i][2]*VZ_R;
                        d=fm_sqrtf(fm_minf(ax*ax+ay*ay,bx*bx+by*by));
                    }
                    cover=vz_cover(i==beat?4.5f:2.f,d);c=i==beat?accent:VZ_ARC;
                }
            }else{
                for(unsigned i=0;i<16 && !cover;i++){
                    float along=dx*vz_tick_x[i]+dy*vz_tick_y[i],across=dx*vz_tick_y[i]-dy*vz_tick_x[i];
                    if(along<70.f)continue;                  /* the far side of the ring */
                    float lo=i%4?82.f:78.f,past=along<lo?lo-along:along>VZ_TICK_OUT?along-VZ_TICK_OUT:0;
                    cover=vz_cover(i==division?1.5f:.75f,fm_sqrtf(past*past+across*across));
                    c=i==division?accent:VZ_TICK;
                }
            }
            if(cover>0)cv_pset(x,y,panel_mix(P_STAGE,c,(unsigned)(cover*100.f+.5f)));
        }
    }
    vz_texts(b.x,b.y,s);
    cv_blit(b.x,b.y);
#ifdef PLAT_HOST
    visualizer_blits++;visualizer_px+=(unsigned)(b.w*b.h);
#endif
}
static const char *vz_return_label(void){
    static const char *const names[]={"Back to WTS","Back to Chorus","Back to packs","Back to files","Back to wave",
        "Back to slices","Back to Resample","Back to region","Back to sample","Back to engines","Back to roll",
        "Back to kit","Back to slot","Back to Bass","Back to Chord","Back to FM","Back to Organ","Back to Formant"};
    if(cb_page==CB_DRUM && cb_editor_cap)return cb_editor_loop?"Back to Loop":"Back to Trim";
    return (unsigned)cb_page<sizeof names/sizeof *names?names[cb_page]:"Back";
}
static void vz_header(struct vz_state s){
    panel_header("VISUALIZER","",P_MINT,s.playing?"CLOCK":"PAUSED");
#ifdef PLAT_HOST
    visualizer_blits++;visualizer_px+=240*18;
#endif
}
static void vz_stage(struct vz_state s){
    vz_paint((struct vz_box){0,VZ_TOP,240,VZ_BAND},s);
    vz_paint((struct vz_box){0,VZ_TOP+VZ_BAND,240,VZ_BAND},s);
}
static void panel_visualizer(void){
    static struct vz_state shown;
    static uint32_t notice;
    struct vz_state now={visualizer_step(),cb_led_transport};
    vz_geometry();
    if(panel_last_layout!=VZ_LAYOUT){
        lcd_fill(0,0,240,240,C_BLACK);panel_last_layout=VZ_LAYOUT;
#ifdef PLAT_HOST
        panel_full_clears++;
#endif
        vz_header(now);vz_stage(now);
        panel_keys(PK("LFO",vz_return_label(),P_MINT),cb_rack[0]?PK("GLO","Mixer",0):PK(0,0,0),PK(0,0,0));
#ifdef PLAT_HOST
        visualizer_blits++;visualizer_px+=240*30;
#endif
        notice=0;
    }else if(now.playing!=shown.playing){vz_header(now);vz_stage(now);}
    else if(now.step!=shown.step){
        unsigned was=shown.step%16,is=now.step%16;
        vz_paint(vz_tick_box[was],now);
        if(is!=was)vz_paint(vz_tick_box[is],now);
        static struct vz_box step_box;
        if(!step_box.w)step_box=(struct vz_box){(int16_t)(230-text_w(&FONT_T,"STEP 16/16")),VZ_STEP_Y,(int16_t)(text_w(&FONT_T,"STEP 16/16")+4),14};
        vz_paint(step_box,now);
        unsigned old_beat=(shown.step/4)%4,new_beat=(now.step/4)%4;
        if(old_beat!=new_beat || shown.step/4!=now.step/4){
            vz_paint(vz_arc_box[old_beat],now);
            if(new_beat!=old_beat)vz_paint(vz_arc_box[new_beat],now);
            vz_paint((struct vz_box){VZ_CX-20,VZ_NUM_Y,40,32},now);
        }
        if(shown.step/16!=now.step/16)vz_paint((struct vz_box){VZ_BAR_X,VZ_BAR_Y,80,18},now);
    }
    shown=now;
    if(phone_notice_until && notice!=phone_notice_until)cb_line(218,cb_notice,C_WHITE);
    notice=phone_notice_until;
}
#ifdef PLAT_HOST
static int visualizer_expect(const char *what,int *got){
    unsigned s=visualizer_step();
    if(!strcmp(what,"visualizer_open"))*got=(int)visualizer_open;
    else if(!strcmp(what,"visualizer_bar"))*got=(int)(1+s/16);
    else if(!strcmp(what,"visualizer_beat"))*got=(int)(1+(s/4)%4);
    else if(!strcmp(what,"visualizer_step"))*got=(int)(1+s%16);
    else if(!strcmp(what,"visualizer_blits"))*got=(int)visualizer_blits;
    else if(!strcmp(what,"visualizer_px"))*got=(int)visualizer_px;
    else if(!strcmp(what,"cb_trim_in"))*got=(int)cb_trim_in;
    else if(!strcmp(what,"cb_trim_out"))*got=(int)cb_trim_out;
    else if(!strcmp(what,"cb_editor_loop"))*got=(int)cb_editor_loop;
    else return 0;
    return 1;
}
#endif
