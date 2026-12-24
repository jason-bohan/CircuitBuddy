/* SPDX-License-Identifier: MPL-2.0 */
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
#include "song-browser-panel.h"

static uint16_t lcd[240][240];
static int next_y;
void lcd_sync(void){}
void lcd_blit(int x,int y,int w,int h,const uint16_t *pixels){
    assert(!x && w==240 && y==next_y && y+h<=240 && !cv_cuts);
    memcpy(lcd[y],pixels,h*sizeof lcd[0]);
    next_y+=h;
}
static void frame(const char *path){
    assert(next_y==240);
    next_y=0;
    if(path){
        FILE *out=fopen(path,"wb");
        assert(out && fwrite(lcd,sizeof lcd,1,out)==1);
        fclose(out);
    }
}
static uint16_t blocked_footer[32][240];
static void blocked(void){
    frame(NULL);
    assert(!memcmp(blocked_footer,lcd[208],sizeof blocked_footer));
}

int main(int argc,char **argv){
    struct song_list_row rows[]={
        {"Midnight Run",1,8,SONG_VERIFIED,1,0},
        {"Midnight Run",6,12,SONG_INCOMPLETE,0,0},
        {"Night Bloom",9,4,SONG_VERIFIED,1,1},
        {"Night Train",63,64,SONG_LEGACY,0,0},
        {"Night \xc3\xa9 WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW",0,1,SONG_AMBIGUOUS,0,0}
    };
    struct song_dependency files[]={
        {"Rhythm project",SONG_VERIFIED},{"Kit samples",SONG_VERIFIED},
        {"Vocal take 02",SONG_MISSING},{"Synth patches",SONG_VERIFIED},
        {"Mixer and FX",SONG_VERIFIED},{"Knob edits",SONG_UNVERIFIED}
    };
    song_list_draw(SONG_LIST_READY,"night",rows,5,1);
    frame(argc==3?argv[1]:NULL);
    assert(lcd[89][6]==swap16(P_MINT) && lcd[49][6]!=swap16(P_MINT));
    /* Duplicate names must still have different locations on the left. */
    int distinct=0;
    for(int y=67;y<86;y++)distinct|=memcmp(&lcd[y][14],&lcd[y+40][14],112*sizeof(uint16_t));
    assert(distinct);
    song_detail_draw(rows+1,"7",files,6,0);
    frame(argc==3?argv[2]:NULL);
    assert(lcd[98][9]==swap16(P_MINT) && lcd[146][9]==swap16(P_WARN));
    memcpy(blocked_footer,lcd[208],sizeof blocked_footer);
    /* An issue outside the visible five files must also block Open. */
    files[2].state=SONG_VERIFIED;
    song_detail_draw(rows,"7",files,6,0);
    blocked();
    files[5].state=SONG_VERIFIED;
    song_detail_draw(rows,"9007199254740991",files,6,1);
    frame(NULL);
    assert(memcmp(blocked_footer,lcd[208],sizeof blocked_footer));
    rows[0].openable=0;
    song_detail_draw(rows,"7",files,6,0);
    blocked();
    rows[0].openable=1;
    rows[0].pack_slot=64;
    song_detail_draw(rows,"7",files,6,0);
    blocked();

    song_list_draw(SONG_LIST_READY,"night",rows,5,4);
    frame(NULL);
    assert(lcd[49][6]==swap16(P_MINT) && lcd[89][6]==swap16(C_BLACK));
    for(int cursor=-1;cursor<=5;cursor+=6){
        song_list_draw(SONG_LIST_READY,"",rows,5,cursor);
        frame(NULL);
        for(int i=0;i<4;i++)assert(lcd[49+40*i][6]!=swap16(P_MINT));
    }
    for(int state=SONG_LIST_IDLE;state<=SONG_LIST_UNKNOWN_CARD;state++){
        song_list_draw(state,"night",rows,state==SONG_LIST_READY?0:5,0);
        frame(NULL);
        assert(lcd[49][6]==swap16(C_BLACK));
    }
    song_detail_draw(NULL,NULL,NULL,0,0);
    frame(NULL);
    return 0;
}
