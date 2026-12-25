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
#include "song-name-keyboard-panel.h"

static uint16_t screen[240][240];
static int row;
void lcd_sync(void){}
void lcd_blit(int x,int y,int w,int h,const uint16_t *pixels){
    assert(!x && w==240 && y==row && y+h<=240);
    memcpy(screen[y],pixels,h*sizeof screen[0]);
    row+=h;
}

static struct song_name_editor e;
static struct song_name_keys keys;
static uint32_t epoch;

static void paint(int destination_blocked){
    struct song_name_editor before=e;
    struct song_name_keys before_keys=keys;
    row=0;
    song_keyboard_panel_draw(&e,&keys,epoch,destination_blocked,1);
    assert(row==240 && !cv_cuts);
    assert(!memcmp(&before,&e,sizeof e) && !memcmp(&before_keys,&keys,sizeof keys));
    const uint32_t held=song_keys_highlight(&keys,&e,epoch);
    for(unsigned pad=0;pad<32;pad++){
        int x=8+(int)(pad%8)*28;
        int y=83+(int)(pad/8)*26;
        struct song_key key=song_key_lookup(e.bank,pad);
        unsigned down=(held>>pad)&1u;
        uint16_t bg=down?P_TEXT:key.role==SONG_KEY_CHAR?
            panel_mix(P_STAGE,P_MINT,18):panel_mix(P_STAGE,P_LILAC,23);
        assert(screen[y+2][x+2]==swap16(bg));
        assert(screen[y+23][x+26]==swap16(C_BLACK)); // gap
        char glyph[2]={(char)key.character,0};
        const char *label=key.role==SONG_KEY_CHAR?glyph:song_keyboard_key_label(key.role);
        const felucca_font_t *font=key.role==SONG_KEY_CHAR?&FONT_B:&FONT_T;
        assert(text_w(font,label)<=24);
        unsigned ink=0;
        for(int dy=4;dy<21;dy++)for(int dx=2;dx<24;dx++)
            if(screen[y+dy][x+dx]!=swap16(bg))ink++;
        assert(ink>0); // each label really drew glyph pixels
    }
    int valid=song_name_valid(e.text,e.length,1)&&!destination_blocked;
    assert(screen[213][10]==swap16(valid?P_MINT:P_GRID));
}
static void begin(const char *name,uint32_t held){
    epoch++;
    assert(song_name_begin(&e,epoch,SONG_NAME_SAVE_AS,name,strlen(name))==SONG_NAME_OK);
    assert(song_keys_begin(&keys,&e,epoch,held)==SONG_NAME_OK);
}
static void edge(unsigned pad,int down){
    assert(song_keys_event(&keys,&e,epoch,pad,down)==SONG_NAME_OK);
}
static void finish(void){
    song_keys_retire(&keys,epoch);
    assert(song_name_cancel(&e,epoch)==SONG_NAME_OK);
}
int main(int argc,char **argv){
    begin("Midnight Run",UINT32_C(1)<<0);
    paint(0); // quarantined Q is not a held highlight
    edge(0,0);
    edge(12,1); // G, fifth pad of second row
    paint(0);
    assert(!strcmp(e.text,"Midnight RunG"));
    assert(screen[111][122]==swap16(P_TEXT));
    if(argc==2){
        FILE *out=fopen(argv[1],"wb");
        assert(out && fwrite(screen,sizeof screen,1,out)==1);
        fclose(out);
    }
    edge(12,0);
    paint(1); // an occupied/unverified destination, NOT a duplicate title
    assert(screen[111][122]!=swap16(P_TEXT));
    assert(song_panel_input(&e,epoch,0,0,0,1u<<B_SAVE,1)==SONG_NAME_INVALID);
    // The SELECT glyph A is outlined at its actual CR pad, not at the held G.
    assert(screen[109][8]==swap16(P_MINT));
    for(unsigned bank=1;bank<SONG_NAME_BANK_COUNT;bank++){
        assert(song_name_bank(&e,epoch,1)==SONG_NAME_OK);
        paint(0);
        edge(0,1);paint(0);edge(0,0);paint(0);
    }
    finish();
    for(unsigned bank=0;bank<SONG_NAME_BANK_COUNT;bank++){
        begin("",0);
        for(unsigned pad=0;pad<32;pad++){
            assert(song_name_bank(&e,epoch,(int)bank-e.bank)==SONG_NAME_OK);
            edge(pad,1);
            paint(0);
            int x=8+(int)(pad%8)*28,y=83+(int)(pad/8)*26;
            assert(screen[y+2][x+2]==swap16(P_TEXT));
            edge(pad,0);paint(0);
            assert(screen[y+2][x+2]!=swap16(P_TEXT));
        }
        finish();
    }
    row=0; song_keyboard_panel_draw(&e,&keys,epoch,0,0); assert(!row);
    char full[65];
    memset(full,'W',62);memcpy(full+62,"\xc3\xa9",3);
    begin(full,0);
    paint(0);
    assert(song_keys_event(&keys,&e,epoch,0,1)==SONG_NAME_FULL);
    paint(0);edge(0,0);
    for(unsigned i=0;i<=62;i++){
        assert(song_name_cursor(&e,epoch,-1)==SONG_NAME_OK);paint(0);
    }
    finish();
    begin("",0);paint(0);finish();
    begin("Midnight Run",0);paint(0); // same display name may be a new destination.
    row=0;song_keyboard_panel_draw(&e,&keys,epoch-1,0,0);assert(!row);
    assert(song_panel_input(&e,epoch,0,0,0,1u<<B_SAVE,0)==SONG_NAME_OK);
    row=0;song_keyboard_panel_draw(&e,&keys,epoch,0,0);assert(!row);
    struct song_name_proposal proposal;
    assert(song_name_take(&e,epoch,&proposal)==SONG_NAME_OK && proposal.new_id);
    song_keys_retire(&keys,epoch);
    return 0;
}
