/* SPDX-License-Identifier: MPL-2.0 */
/* Visualizer (Next playable slice 2), 240 x 240, panel system. Claude Code,
 * from Pacdot's design/extended-pin/visualizer.mjs.
 *
 * A local, opt-in screen: beat, bar and sixteenth from the incoming MIDI clock
 * (24 ppqn, counted from Start, held on Stop). It is timing, not an audio
 * level. Hold LFO for 0.6 s to open it; tap LFO or HOME to close it. While it
 * is open the keys, transport and audio keep running, the knobs and SELECT
 * edit nothing, and the page underneath (Kick Trim, an engine, the ARP
 * overlay) keeps its state, so closing it returns to exactly that page.
 *
 * Redraw: the header, the whole body and the keycaps on open or when the
 * clock state changes; after that only boxes that move. Each box is rendered
 * from the full scene with an origin offset (the canvas clips), so a box that
 * overlaps another element still draws it correctly:
 *   each sixteenth  the old and new tick, the STEP text      3 small blits
 *   each beat       + the old and new beat arc, the number    3 more
 *   each bar        + the BAR text                            1 more
 * The host counts these blits and pixels (expect vz_blits / vz_pixels).
 *
 * Included by app.c after the panel helpers (panel_header .. panel_keys). */
#define VZ_LAYOUT CB_LAYOUT_VISUALIZER
#define VZ_HOLD_MS 600u
#define VZ_CX 120
#define VZ_CY 104
#define VZ_ARC_R 58
#define VZ_TICK_R 72
#define VZ_TOP 18      /* the body: below the header band, above the keycaps */
#define VZ_BOTTOM 206

static struct {
    unsigned open,running,pulses,held;
    uint32_t last_clock,hold_since;
    unsigned blits,pixels;
} vz;

static unsigned vz_is_open(void){return vz.open;}

/* MIDI realtime, called for every status >= 248 as the LEDs and Bass see it. */
static void vz_clock(unsigned status){
    if(status==CB_MIDI_RT_START){vz.running=1;vz.pulses=0;vz.last_clock=plat_ms();}
    else if(status==CB_MIDI_RT_CONTINUE){vz.running=1;vz.last_clock=plat_ms();}
    else if(status==CB_MIDI_RT_STOP)vz.running=0;
    else if(status==CB_MIDI_RT_CLOCK && vz.running){vz.pulses++;vz.last_clock=plat_ms();}
}

/* 0 stopped, 1 clock running, 2 started but no clock for 2 s */
static unsigned vz_status(void){
    if(!vz.running)return 0;
    return plat_ms()-vz.last_clock<2000u?1:2;
}
static unsigned vz_sixteenth(void){return (vz.pulses?vz.pulses-1:0)/6;}   /* the first clock after Start is 1.1.1 */

/* Panel input. 1: the Visualizer took this frame's buttons (the caller skips the
 * page's own handling); 0: carry on. Not while the Mixer or Settings is open. */
static int vz_input(uint32_t buttons,uint32_t push,unsigned overlay){
    if(overlay){vz.held=0;return vz.open;}
    if(vz.open){
        if(push&((1u<<B_LFO)|(1u<<B_HOME))){vz.open=0;vz.held=0;app_redraw();}
        return 1;
    }
    if(buttons==(1u<<B_LFO)){
        if(!vz.held){vz.held=1;vz.hold_since=plat_ms();}
        else if(plat_ms()-vz.hold_since>=VZ_HOLD_MS){vz.open=1;app_redraw();return 1;}
    }else vz.held=0;
    return 0;
}

static float vz_sin(float deg){return fm_sinf(deg*.0174532925f);}
static float vz_cos(float deg){return fm_cosf(deg*.0174532925f);}
static int vz_px(float r,float deg){return VZ_CX+(int)(r*vz_sin(deg)+(r*vz_sin(deg)<0?-.5f:.5f));}
static int vz_py(float r,float deg){return VZ_CY-(int)(r*vz_cos(deg)+(r*vz_cos(deg)<0?-.5f:.5f));}

struct vz_box{int x,y,w,h;};
static int vz_ox,vz_oy;
static void vz_dot(int x,int y,int s,uint16_t c){cv_rect(x-vz_ox-s/2,y-vz_oy-s/2,s,s,c);}

static uint16_t vz_accent(unsigned status,unsigned beat){
    if(status!=1)return P_GRAY;
    return beat?P_MINT:P_WARN;            /* the downbeat warm, the others mint, as the preview */
}

/* Beat i's arc runs +-39 degrees around 90*i (beat 1 at the top). */
static void vz_arc(unsigned i,unsigned lit,uint16_t c){
    for(float a=90.f*i-39.4f;a<=90.f*i+39.5f;a+=2.5f)
        vz_dot(vz_px(VZ_ARC_R,a),vz_py(VZ_ARC_R,a),lit?7:3,lit?c:P_RULE);
}
static void vz_tick(unsigned i,unsigned lit,uint16_t c){
    float a=22.5f*i;
    for(int r=i%4?66:63;r<=VZ_TICK_R;r++)vz_dot(vz_px(r,a),vz_py(r,a),lit?3:2,lit?c:P_DIM);
}
static struct vz_box vz_arc_box(unsigned i){
    int x0=240,y0=240,x1=0,y1=0;
    for(float a=90.f*i-39.4f;a<=90.f*i+39.5f;a+=2.5f){
        int x=vz_px(VZ_ARC_R,a),y=vz_py(VZ_ARC_R,a);
        if(x<x0)x0=x;
        if(x>x1)x1=x;
        if(y<y0)y0=y;
        if(y>y1)y1=y;
    }
    return (struct vz_box){x0-4,y0-4,x1-x0+9,y1-y0+9};
}
static struct vz_box vz_tick_box(unsigned i){
    float a=22.5f*i;int r0=i%4?66:63;
    int xa=vz_px(r0,a),ya=vz_py(r0,a),xb=vz_px(VZ_TICK_R,a),yb=vz_py(VZ_TICK_R,a);
    int x0=xa<xb?xa:xb,x1=xa<xb?xb:xa,y0=ya<yb?ya:yb,y1=ya<yb?yb:ya;
    return (struct vz_box){x0-2,y0-2,x1-x0+5,y1-y0+5};
}
static const struct vz_box vz_number_box={102,82,36,34};
static const struct vz_box vz_bar_box={8,182,110,20};
static const struct vz_box vz_step_box={150,184,82,16};

/* The whole scene, drawn into the canvas for the screen box b. */
static void vz_scene(struct vz_box b,unsigned status){
    unsigned six=vz_sixteenth(),division=six%16,beat=division/4,bar=1+six/16;
    uint16_t c=vz_accent(status,beat);
    if(b.y<VZ_TOP){b.h-=VZ_TOP-b.y;b.y=VZ_TOP;}
    if(b.y+b.h>VZ_BOTTOM)b.h=VZ_BOTTOM-b.y;
    if(b.x<0){b.w+=b.x;b.x=0;}
    if(b.x+b.w>240)b.w=240-b.x;
    if(b.w<=0 || b.h<=0)return;
    cv_begin(b.w,b.h,P_STAGE);vz_ox=b.x;vz_oy=b.y;
    for(unsigned i=0;i<4;i++)vz_arc(i,i==beat,c);
    for(unsigned i=0;i<16;i++)vz_tick(i,i==division,c);
    char n[2]={(char)('1'+beat),0},s[24];
    cv_text(VZ_CX-text_w(&FONT_L,n)/2-vz_ox,80-vz_oy,&FONT_L,n,c);
    cv_text(VZ_CX-text_w(&FONT_XS,"BEAT")/2-vz_ox,118-vz_oy,&FONT_XS,"BEAT",P_GRAY);
    panel_value(s,bar<10?"BAR 0":"BAR ",bar%1000,"");
    cv_text(10-vz_ox,183-vz_oy,&FONT_B,s,P_TEXT);
    panel_value(s,division<9?"STEP 0":"STEP ",division+1,"/16");
    cv_text(230-text_w(&FONT_XS,s)-vz_ox,185-vz_oy,&FONT_XS,s,P_GRAY);
    cv_blit(b.x,b.y);
    vz.blits++;vz.pixels+=(unsigned)(b.w*b.h);
}

static void panel_visualizer(unsigned full){
    static unsigned last_status,last_six;
    unsigned status=vz_status(),six=vz_sixteenth();
    if(full || status!=last_status){
        static const char *const right[]={"STOPPED","CLOCK","NO CLOCK"};
        panel_header("VISUALIZER","BEAT",P_SKY,right[status]);
        vz_scene((struct vz_box){0,VZ_TOP,240,94},status);
        vz_scene((struct vz_box){0,VZ_TOP+94,240,VZ_BOTTOM-VZ_TOP-94},status);
        if(full)panel_keys(PK("LFO","Back",0),PK("HOME","Back",0),PN);
    }else if(six!=last_six){
        unsigned d0=last_six%16,d1=six%16;
        if(d0!=d1){vz_scene(vz_tick_box(d0),status);vz_scene(vz_tick_box(d1),status);vz_scene(vz_step_box,status);}
        if(d0/4!=d1/4){vz_scene(vz_arc_box(d0/4),status);vz_scene(vz_arc_box(d1/4),status);vz_scene(vz_number_box,status);}
        if(last_six/16!=six/16)vz_scene(vz_bar_box,status);
    }
    last_status=status;last_six=six;
}
