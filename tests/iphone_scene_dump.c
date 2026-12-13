/* Replay MIDI through the app's decoders and record its Core Graphics drawing calls. */
#include "LogicalScene.h"
#include "DisplayFrame.h"
#include <stdio.h>
#include <string.h>

static unsigned drawn; /* how many Core Graphics calls the scene made */
static void box(void *ctx,float x,float y,float w,float h,float r,unsigned rgb){
    (void)ctx;printf("box %.2f %.2f %.2f %.2f %.2f %06x\n",x,y,w,h,r,rgb);drawn++;
}
static void label(void *ctx,float x,float y,float w,float size,unsigned rgb,const char *s){
    (void)ctx;printf("text %.2f %.2f %.2f %.2f %06x %s\n",x,y,w,size,rgb,s);drawn++;
}
static void arc(void *ctx,float x,float y,float r,float from,float to,unsigned rgb){
    (void)ctx;printf("arc %.2f %.2f %.2f %.2f %.2f %06x\n",x,y,r,from,to,rgb);drawn++;
}
static void polygon(void *ctx,const float *xy,unsigned count,unsigned rgb){
    (void)ctx;printf("poly %06x",rgb);drawn++;
    for(unsigned i=0;i<2*count;i++)printf(" %.2f",xy[i]);
    putchar('\n');
}
static float text_width(void *ctx,float size,const char *s){(void)ctx;return (float)strlen(s)*size/2;}
static void stroke(void *ctx,const float *xy,unsigned count,float width,unsigned rgb){
    (void)ctx;printf("line %06x %.2f",rgb,width);drawn++;
    for(unsigned i=0;i<2*count;i++)printf(" %.2f",xy[i]);
    putchar('\n');
}
int main(int argc,char **argv){
    static CBDisplayFrame pixels;
    CBLogicalState s;
    cb_logical_reset(&s);
    uint8_t bytes[7]; size_t n;
    while((n=fread(bytes,1,sizeof bytes,stdin))>0){
        cb_logical_receive(&s,bytes,n);
        if(!s.logical)cb_display_receive(&pixels,bytes,n);
    }
    if(!s.logical){printf("pixels %u\n",pixels.pixel_count);return 0;}
    CBCanvas c={NULL,box,label,arc,polygon,text_width,stroke};
    cb_draw_scene(&c,&s,argc==2 && !strcmp(argv[1],"song"));
    printf("drawn %u\n",drawn);
    return 0;
}
