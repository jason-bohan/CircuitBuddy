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
#include "song-name-keys.h"

static uint16_t screen[240][240];
static int row;
void lcd_sync(void){}
void lcd_blit(int x,int y,int w,int h,const uint16_t *pixels){
    assert(!x && w==240 && y==row && y+h<=240);
    memcpy(screen[y],pixels,h*sizeof screen[0]);
    row+=h;
}

static struct song_name_editor e;
static void paint(int collision){
    struct song_name_editor before=e;
    row=0;
    song_panel_draw(&e,collision);
    assert(row==240 && !cv_cuts && !memcmp(&before,&e,sizeof e));
    assert(screen[105][106]==swap16(P_MINT));
    int valid=!collision && song_name_valid(e.text,e.length,1);
    assert(screen[208][10]==swap16(valid?P_MINT:P_GRID));
}

#define TAP(b) (1u<<(b))
uint32_t plat_ms(void){return 100;}
int32_t plat_enc(int role){(void)role;return 0;}

static void live_keyboard(void){
    const unsigned chord=TAP(B_HOME)|TAP(B_SAVE);
    assert(cb_song_controls(chord,TAP(B_SAVE),0,0,0));
    uint32_t epoch=song_edit.epoch;
    assert(cb_song_pads_begin(epoch,1)==SONG_NAME_OK);
    assert(cb_song_pad(epoch,0,1)==SONG_NAME_OK && !song_edit.length);
    assert(cb_song_pad(epoch,0,0)==SONG_NAME_OK);
    assert(cb_song_pad(epoch,0,1)==SONG_NAME_OK);
    assert(!strcmp(song_edit.text,"Q"));
    row=0;
    assert(cb_song_frame() && row==240 && screen[85][10]==swap16(P_TEXT));
    assert(cb_song_controls(TAP(B_SEL),TAP(B_SEL),0,-1,1));
    assert(!strcmp(song_edit.text,"aQ"));
    assert(cb_song_controls(TAP(B_SAVE),TAP(B_SAVE),0,0,0));
    assert(!strcmp(song_draft.text,"aQ") && !song_pads.active);
    assert(cb_song_pad(epoch,0,0)==SONG_NAME_INACTIVE);
    assert(!cb_song_pads_end(epoch-1));
    assert(cb_song_pads_end(epoch)==1 && !cb_song_pads_end(epoch));

    cb_song_controls(0,0,0,0,0);
    assert(cb_song_controls(chord,TAP(B_SAVE),0,0,0));
    assert(cb_song_pads_begin(epoch+1,0)==SONG_NAME_OK);
    assert(cb_song_pad(epoch,1,1)==SONG_NAME_INACTIVE);
    assert(cb_song_pad(epoch+1,1,1)==SONG_NAME_OK);
    assert(cb_song_pads_end(epoch+1)==2);
    row=0;
    assert(cb_song_frame() && screen[85][38]!=swap16(P_TEXT));
    assert(cb_song_controls(TAP(B_HOME),TAP(B_HOME),0,0,0));
    assert(!strcmp(song_draft.text,"aQ"));

    /* A true context boundary is not HOME cancel. Retire the old epoch and
       both entry-held and newly-held pad bits, once, and clear the proposal. */
    cb_song_controls(0,0,0,0,0);
    assert(cb_song_controls(chord,TAP(B_SAVE),0,0,0));
    epoch=song_edit.epoch;
    assert(cb_song_pads_begin(epoch,1u<<4)==SONG_NAME_OK);
    assert(cb_song_pad(epoch,5,1)==SONG_NAME_OK);
    cb_song_context_changed();
    assert(!song_draft.length && song_edit.state==SONG_NAME_CLOSED && !song_pads.active);
    cb_song_context_changed(); /* duplicate invalidation cannot drop receipt */
    assert(!cb_song_pads_end(epoch-1));
    assert(cb_song_pad(epoch,5,0)==SONG_NAME_INACTIVE);
    assert(cb_song_pads_end(epoch)==((1u<<4)|(1u<<5)) && !cb_song_pads_end(epoch));
    assert(cb_song_controls(TAP(B_SAVE),0,0,0,0)); /* swallow held SAVE */
    cb_song_controls(0,0,0,0,0);
    assert(cb_song_controls(chord,TAP(B_SAVE),0,0,0));
    assert(song_edit.epoch==epoch+1 && !song_edit.length);
    assert(cb_song_pads_begin(epoch+1,0)==SONG_NAME_OK);
    assert(cb_song_pad(epoch,5,1)==SONG_NAME_INACTIVE);
    assert(cb_song_pad(epoch+1,5,1)==SONG_NAME_OK);
    assert(cb_song_pads_end(epoch+1)==1u<<5);
    assert(cb_song_controls(TAP(B_HOME),TAP(B_HOME),0,0,0));
}

int main(int argc,char **argv){
    live_keyboard();
    const char *original="Midnight Run";
    assert(song_name_begin(&e,1,SONG_NAME_SAVE_AS,original,12)==SONG_NAME_OK);
    song_panel_input(&e,1,12,0,0,0,0);
    paint(0);
    if(argc==2){
        FILE *out=fopen(argv[1],"wb");
        assert(out && fwrite(screen,sizeof screen,1,out)==1);
        fclose(out);
    }
    paint(1);
    assert(song_panel_input(&e,1,0,0,0,TAP(B_SAVE),1)==SONG_NAME_INVALID);
    assert(song_panel_input(&e,1,0,0,0,TAP(B_SEL)|TAP(B_SAVE),0)==SONG_NAME_OK);
    assert(e.state==SONG_NAME_EDITING && !strcmp(e.text,"Midnight RunM"));
    song_panel_input(&e,1,0,0,0,TAP(B_SEQ),0);
    assert(!strcmp(e.text,original));
    song_panel_input(&e,1,0,0,0,TAP(B_HOME)|TAP(B_SAVE),0);
    assert(e.state==SONG_NAME_CLOSED && !strcmp(original,"Midnight Run"));

    assert(song_name_begin(&e,2,SONG_NAME_DUPLICATE,"",0)==SONG_NAME_OK);
    paint(0);
    assert(song_panel_input(&e,2,0,0,0,TAP(B_SAVE),0)==SONG_NAME_INVALID);
    assert(song_panel_input(&e,1,0,0,0,TAP(B_HOME),0)==SONG_NAME_INACTIVE);
    song_panel_input(&e,2,-1,0,0,TAP(B_SEL),0);
    struct song_name_keys pads={0};
    assert(song_keys_begin(&pads,&e,2,0)==SONG_NAME_OK);
    assert(song_keys_event(&pads,&e,2,3,1)==SONG_NAME_OK); /* Hold R while editing on FM-1. */
    song_panel_input(&e,2,0,-1,-1,0,0);
    assert(e.bank==SONG_NAME_SYMBOLS && e.cursor==1);
    for(unsigned i=0;i<song_name_count(e.bank);i++){
        paint(0);
        song_panel_input(&e,2,1,0,0,0,0);
    }
    song_panel_input(&e,2,0,0,0,TAP(B_SEL),0);
    assert(!strcmp(e.text,"Z R"));
    struct song_name_proposal p;
    song_panel_input(&e,2,0,0,0,TAP(B_SAVE),0);
    assert(song_name_take(&e,2,&p)==SONG_NAME_OK && p.new_id);

    assert(song_keys_event(&pads,&e,2,3,1)==SONG_NAME_INACTIVE);
    assert(song_keys_retire(&pads,2)==(1u<<3));

    char full[65];
    memset(full,'W',62);
    memcpy(full+62,"\xc3\xa9",3);
    assert(song_name_begin(&e,3,SONG_NAME_RENAME,full,64)==SONG_NAME_OK);
    assert(song_panel_input(&e,3,0,0,0,TAP(B_SEL),0)==SONG_NAME_FULL);
    paint(0);
    song_panel_input(&e,3,0,-1,0,0,0);
    assert(e.cursor==62);
    for(int i=0;i<=62;i++){
        paint(0);
        song_panel_input(&e,3,0,-1,0,0,0);
    }
    song_panel_input(&e,3,0,0,0,TAP(B_SAVE),0);
    assert(song_name_take(&e,3,&p)==SONG_NAME_OK && !p.new_id && !strcmp(p.text,full));
    return 0;
}
