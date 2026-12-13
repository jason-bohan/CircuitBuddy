/* Drives the real Bass lane, patch packet and shared FM-1 renderer.
 * The overlay API is under test here, not the as-yet-unwired panel button. */
#include <assert.h>
#include <limits.h>
#include <string.h>
#include "plat.h"
#include "app.h"

void lcd_sync(void);
void lcd_blit(int,int,int,int,const uint16_t *);
void lcd_fill(int,int,int,int,uint16_t);
#include "gfx.c"
#include "touch.h"
#include "app.c"
#include "bass-arp-panel.h"

static uint16_t lcd[240][240];
static uint8_t outgoing[16];
static unsigned packets, bytes;
void lcd_sync(void){}

void lcd_fill(int x,int y,int w,int h,uint16_t ink){
    assert(x>=0 && y>=0 && x+w<=240 && y+h<=240);
    for(int row=y;row<y+h;row++)for(int col=x;col<x+w;col++)lcd[row][col]=ink;
}

void lcd_blit(int x,int y,int w,int h,const uint16_t *pixels){
    assert(x>=0 && y>=0 && x+w<=240 && y+h<=240);
    for(int row=0;row<h;row++)memcpy(&lcd[y+row][x],pixels+row*w,w*sizeof *pixels);
}

int plat_sysex_send(const uint8_t *data,uint32_t n){
    assert(n<=sizeof outgoing);
    bytes=n;packets++;
    memcpy(outgoing,data,n);
    return 0;
}
uint32_t plat_ms(void){return 1000;}

static unsigned target_count(unsigned slot,unsigned pitch){
    unsigned total=0;
    for(unsigned i=0;i<BASS_VOICES;i++)
        if(bass_voices[i].slot==slot+1 && bass_voices[i].target>0 &&
           (!pitch || bass_voices[i].pitch+29==pitch))total++;
    return total;
}

int main(void){
    struct cb_arp_overlay panel={0};
    unsigned slot=1,other=2;
    bass_slot=slot;
    bass_lane[slot].patch=(struct bass_patch){96,38,1,0};
    bass_lane[other].patch=(struct bass_patch){71,32,1,3};
    bass_clock_seen=1;bass_last_clock=plat_ms();bass_clock_steps=37;

    bass_note(slot,53,96,1);bass_note(slot,60,92,2);
    bass_block(64);
    assert(target_count(slot,0)==2);
    cb_arp_toggle(&panel,slot);
    assert(panel.open && panel.slot==slot && !packets);
    assert(bass_clock_steps==37 && bass_lane[slot].origin==37 && target_count(slot,0)==2);
    cb_draw_arp_overlay(&panel);
    assert(lcd[74][102]==swap16(P_SKY) && lcd[74][210]!=swap16(P_SKY));

    assert(cb_arp_adjust(&panel,slot,1));
    const uint8_t expected[]={240,125,67,66,73,3,96,38,1,1,247};
    assert(packets==1 && bytes==sizeof expected && !memcmp(outgoing,expected,bytes));
    assert(bass_lane[other].patch.arp==3 && bass_clock_steps==37);
    cb_draw_arp_overlay(&panel);
    assert(lcd[74][102]!=swap16(P_SKY) && lcd[74][210]==swap16(P_SKY));
    bass_block(64);
    assert(target_count(slot,53)==1 && target_count(slot,60)==0);
    bass_clock_steps++;
    bass_block(64);
    assert(target_count(slot,60)==1 && target_count(slot,53)==0);
    assert(cb_arp_adjust(&panel,slot,1)); /* Down starts from the higher held note. */
    bass_block(64);
    assert(target_count(slot,60)==1 && target_count(slot,53)==0);
    assert(cb_arp_adjust(&panel,slot,INT_MAX));
    assert(bass_lane[slot].patch.arp==3 && packets==3);
    assert(!cb_arp_adjust(&panel,slot,1) && packets==3);

    /* A focus change must not direct a stale editor event to the new track. */
    bass_slot=other;
    assert(!cb_arp_adjust(&panel,other,-3));
    assert(cb_arp_focus_changed(&panel,other) && !panel.open);
    assert(bass_lane[other].patch.arp==3 && packets==3);
    bass_note(slot,53,0,1);bass_note(slot,60,0,2);
    bass_block(64);
    assert(target_count(slot,0)==0 && bass_lane[slot].count==0);

    cb_arp_toggle(&panel,BASS_SLOTS);
    cb_draw_arp_overlay(&panel);
    assert(!cb_arp_adjust(&panel,BASS_SLOTS,1) && packets==3);
    cb_arp_toggle(&panel,BASS_SLOTS);
    assert(!panel.open && !cb_arp_close(&panel));

    bass_slot=BASS_SLOTS-1;
    cb_arp_toggle(&panel,bass_slot);
    assert(cb_arp_adjust(&panel,bass_slot,2));
    assert(bass_lane[bass_slot].patch.arp==2 && packets==3); /* local, no bridge write */
    assert(cb_arp_close(&panel) && bass_lane[bass_slot].patch.arp==2);
    return 0;
}
