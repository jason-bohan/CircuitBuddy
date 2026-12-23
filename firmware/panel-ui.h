/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_PANEL_UI_H
#define CB_PANEL_UI_H

static void cb_line(unsigned y,const char *s,uint16_t c){draw_text_box(8,y,224,&FONT_B,s,c,0);}
/* Panel bands fit the platform's strip canvas. All page renderers use the
 * design/system grid; time-sensitive redraws repaint only the affected bands. */
#define P_STAGE RGB(10,17,23)
#define P_RULE RGB(39,54,61)
#define P_GRID RGB(24,36,43)
#define P_TEXT RGB(240,244,246)
#define P_GRAY RGB(128,140,148)
#define P_DIM RGB(70,88,98)
#define P_SKY RGB(135,213,251)
#define P_MINT RGB(134,227,193)
#define P_LILAC RGB(212,183,250)
#define P_TRIM RGB(134,200,249)
#define P_LOOP RGB(196,161,244)
#define P_WAVE RGB(134,220,211)
#define P_REC RGB(255,92,92)
#define P_WARN RGB(240,200,120)
static const uint16_t panel_pad[]={RGB(32,200,160),RGB(224,72,104),RGB(64,112,232),RGB(164,92,224),
    RGB(104,216,132),RGB(224,108,182),RGB(60,182,232),RGB(180,160,220)};
static const char *const panel_modes[]={"Off","I","II","I + II"};
static uint16_t panel_mix(uint16_t a,uint16_t b,unsigned percent){
    unsigned t=100-percent;
    return ((((a>>11)*t+(b>>11)*percent)/100)<<11) |
           (((((a>>5)&63)*t+((b>>5)&63)*percent)/100)<<5) |
           (((a&31)*t+(b&31)*percent)/100);
}
static void panel_frame(int x,int y,int w,int h,uint16_t c){
    cv_rect(x,y,w,1,c);cv_rect(x,y+h-1,w,1,c);cv_rect(x,y,1,h,c);cv_rect(x+w-1,y,1,h,c);
}
static void panel_value(char *out,const char *prefix,unsigned n,const char *suffix){
    while(*prefix)*out++=*prefix++;
    cb_number(n,out);while(*out)out++;
    while(*suffix)*out++=*suffix++;
    *out=0;
}
static unsigned panel_len(const char *s){
    const char *end=s;while(*end)end++;return end-s;
}
static void panel_filename(const char *src,char *out,int w,const felucca_font_t *font){
    cb_copy(out,96,(const uint8_t*)src,95);
    unsigned n=panel_len(out);
    if(n>=4 && out[n-4]=='.' && (out[n-3]|32)=='w' && (out[n-2]|32)=='a' && (out[n-1]|32)=='v')out[n-=4]=0;
    if(text_w(font,out)<=w)return;
    char original[96];memcpy(original,out,n+1);
    for(int keep=(int)n-1;keep>0;keep--){
        int head=(keep+1)/2,tail=keep/2;
        if(keep+4>96)continue;
        memcpy(out,original,head);memcpy(out+head,"...",3);
        memcpy(out+head+3,original+n-tail,tail);out[keep+3]=0;
        if(text_w(font,out)<=w)return;
    }
    out[0]=0;
}
static void panel_header(const char *section,const char *page,uint16_t c,const char *right){
    cv_begin(240,18,panel_mix(C_BLACK,c,22));
    cv_rect(0,17,240,1,panel_mix(C_BLACK,c,55));
    int x=cv_text(8,0,&FONT_XS,section,c);
    if(*page){cv_rect(x+5,8,2,2,P_TEXT);cv_text(x+12,0,&FONT_XS,page,P_TEXT);}
    cv_text(232-text_w(&FONT_XS,right),0,&FONT_XS,right,P_TEXT);cv_blit(0,0);
}
static void panel_title(const char *name,const char *sub){
    int width=224-(*sub?8+text_w(&FONT_XS,sub):0);
    char s[96];const felucca_font_t *font=text_w(&FONT_M,name)<=width?&FONT_M:&FONT_B;
    panel_filename(name,s,width,font);cv_begin(240,31,C_BLACK);
    cv_text(8,font==&FONT_M?-1:4,font,s,P_TEXT);
    cv_text(232-text_w(&FONT_XS,sub),8,&FONT_XS,sub,P_GRAY);cv_blit(0,19);
}
static void panel_stage(unsigned height){cv_begin(224,height,P_STAGE);}
static void panel_ring(int x,int y,int size,unsigned value,uint16_t c){
    int r=(size-1)/2,cx=x+r,cy=y+r;
    for(int a=0;a<360;a+=4){
        float rad=(a+135)*.0174532925f;
        int dx=(int)(fm_cosf(rad)*(r-1)),dy=(int)(fm_sinf(rad)*(r-1));
        cv_rect(cx+dx,cy+dy,2,2,a<=270u*value/127?c:P_RULE);
    }
    float pos=(135.f+270.f*value/127)*.0174532925f;
    cv_rect(cx+(int)(fm_cosf(pos)*(r-4))-1,cy+(int)(fm_sinf(pos)*(r-4))-1,3,3,P_TEXT);
}
static void panel_control(unsigned column,const char *label,const char *value,int position,uint16_t c){
    int x=column?124:8;
    cv_begin(108,44,C_BLACK);
    if(position>=0)panel_ring(0,4,15,position,c);
    int tx=position>=0?20:0;
    cv_text(tx,0,&FONT_XS,label,c);
    cv_text(tx,12,text_w(&FONT_M,value)>104-tx?&FONT_B:&FONT_M,value,P_TEXT);
    cv_blit(x,156);
}
struct panel_key{const char *key,*verb;uint16_t color;};
static void panel_keys(struct panel_key a,struct panel_key b,struct panel_key c){
    struct panel_key keys[]={a,b,c};int x=8;
    cv_begin(240,30,C_BLACK);
    for(unsigned i=0;i<3;i++){
        if(!keys[i].key)continue;
        uint16_t color=keys[i].color?keys[i].color:P_GRAY;
        int w=text_w(&FONT_T,keys[i].key)+8;
        cv_rect(x,8,w,15,panel_mix(C_BLACK,color,25));panel_frame(x,8,w,15,panel_mix(C_BLACK,color,70));
        cv_text(x+4,8,&FONT_T,keys[i].key,P_TEXT);
        x=cv_text(x+w+4,6,&FONT_XS,keys[i].verb,color)+10;
    }
    cv_blit(0,206);panel_paints++;panel_key_paints++;
}
#define PK(k,v,c) ((struct panel_key){k,v,c})
#define PN ((struct panel_key){0,0,0})
static void panel_wave(const uint8_t *peaks,int w,int h,int lo,int hi,uint16_t c){
    cv_rect(0,h/2,w,1,P_RULE);
    if(!peaks)return;
    for(int x=0;x<w;x++){
        int col=2*(x*99/(w-1));
        int top=3+(127-peaks[col+1])*(h-7)/127,bottom=3+(127-peaks[col])*(h-7)/127;
        cv_rect(x,top,1,bottom>=top?bottom-top+1:1,x<lo||x>hi?P_DIM:c);
    }
}
#endif
