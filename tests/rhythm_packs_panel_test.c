#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "plat.h"
#include "app.h"
void lcd_sync(void);
void lcd_blit(int,int,int,int,const uint16_t *);
void lcd_fill(int,int,int,int,uint16_t);
#include "gfx.c"
#include "touch.h"
#include "app.c"
#include "rhythm-packs-panel.h"

static uint16_t screen[240][240], snapshot[240][240];
void lcd_sync(void){}
void lcd_fill(int x,int y,int w,int h,uint16_t color){
    assert(x>=0 && y>=0 && w>0 && h>0 && x+w<=240 && y+h<=240);
    for(int row=y;row<y+h;row++)for(int col=x;col<x+w;col++)screen[row][col]=color;
}
void lcd_blit(int x,int y,int w,int h,const uint16_t *pixels){
    assert(x>=0 && y>=0 && w>0 && h>0 && x+w<=240 && y+h<=240);
    for(int row=0;row<h;row++)for(int col=0;col<w;col++)
        screen[y+row][x+col]=swap16(pixels[row*w+col]);
}

static void dump(const char *path){
    FILE *f=fopen(path,"wb");assert(f);
    fputs("P6\n240 240\n255\n",f);
    for(unsigned y=0;y<240;y++)for(unsigned x=0;x<240;x++){
        unsigned c=screen[y][x];
        fputc((c>>11)*255/31,f);fputc(((c>>5)&63)*255/63,f);fputc((c&31)*255/31,f);
    }
    assert(!fclose(f));
}
int main(int argc,char **argv){
    struct rhythm_packs_panel p={.active=-1,.highlighted=-1};
    unsigned ids[4];
    assert(rhythm_packs_panel_rows(&p,ids)==0);
    rhythm_packs_panel_draw(&p);
    memcpy(snapshot,screen,sizeof screen);
    p.ready=1;
    p.names[1]="Buddy Formant";p.names[2]="Buddy303";
    p.names[3]="Buddy Rings";p.names[4]="Buddy FM";
    p.active=3;p.highlighted=1;
    assert(rhythm_packs_panel_rows(&p,ids)==4);
    assert(ids[0]==1 && ids[1]==2 && ids[2]==3 && ids[3]==4);
    rhythm_packs_panel_draw(&p);
    assert(memcmp(snapshot,screen,sizeof screen));
    assert(screen[55][12]==P_RULE); // Pad 1 empty, not compacted away.
    assert(screen[55][39]==P_TEXT); // Pad 2 is highlighted.
    assert(screen[55][93]==P_MINT); // Pad 4 is actually Active.
    if(argc>1)dump(argv[1]);

    memcpy(snapshot,screen,sizeof screen);
    p.names[2]="Glass303";
    rhythm_packs_panel_draw(&p);
    assert(memcmp(&snapshot[153],&screen[153],14*sizeof screen[0]));
    p.active=-1;
    rhythm_packs_panel_draw(&p);
    assert(screen[55][93]!=P_MINT && screen[55][39]==P_TEXT);

    p.names[31]="An unusually long pack name that must not run over the active badge or the display edge";
    p.highlighted=31;p.active=31;
    assert(rhythm_packs_panel_rows(&p,ids)==1 && ids[0]==31);
    rhythm_packs_panel_draw(&p);
    assert(screen[118][201]==P_TEXT); // Last physical pad, highlight.
    assert(screen[119][202]==P_MINT); // Same pad also Active.
    p.ready=0;
    rhythm_packs_panel_draw(&p);
    assert(screen[118][201]==P_RULE); // Stale catalogue is not shown.
    assert(!cv_cuts);
    return 0;
}
