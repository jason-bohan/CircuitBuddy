/* Drive the firmware sender at packet boundaries that the stock host's unbounded MIDI log cannot simulate. */
#include <assert.h>
#include <string.h>
#include "plat.h"
#include "app.h"
void lcd_sync(void);
void lcd_blit(int,int,int,int,const uint16_t *);
void lcd_fill(int,int,int,int,uint16_t);
#include "gfx.c"
#include "touch.h"
#include "app.c"
#include "LogicalState.h"

uint32_t plat_sysex_room(void){return 384;}
int plat_sysex_send(const uint8_t *p,uint32_t n){(void)p;(void)n;return 0;}
static CBLogicalState sinks[2];
static unsigned free_slots[2];
static unsigned link_index(unsigned port){return port==TO_USB ? 0 : 1;}
uint32_t plat_ms(void){return 1000;}
uint32_t plat_cpu_pct(void){return 20;}
uint32_t plat_xruns(void){return 0;}
uint32_t plat_midi_out_room(uint32_t port){return free_slots[link_index(port)];}
void plat_midi_send(uint32_t pkt,uint32_t port){
    unsigned link=link_index(port),cin=pkt&15;
    assert(free_slots[link]); free_slots[link]--;
    uint8_t bytes[]={pkt>>8,pkt>>16,pkt>>24};
    cb_logical_receive(&sinks[link],bytes,cin==4?3:cin-4);
}
static void send_frame(unsigned link,unsigned room){
    free_slots[link]=room;
    phone_logical_step(link?&ble_view:&usb_view,link?TO_BLE_HOST:TO_USB);
    assert(!sinks[link].in_sysex);
}
int main(void){
    cb_logical_reset(&sinks[0]); cb_logical_reset(&sinks[1]);
    /* Optional diagnostic timing may not steal the first seven-note fragment. */
    direct_timing.phase=2;direct_timing.ms=935;direct_timing.misses=3;
    cb_page=CB_ROLL;cb_live_state=4;cb_poly_ready=1;cb_segment_count=14;
    cb_slot_kind=4;cb_slot_number=4;bass_slot=2;
    for(unsigned i=0;i<14;i++)cb_segments[i]=(struct roll_segment){60,i,1,1};
    send_frame(1,0);assert(!sinks[1].updates);
    send_frame(1,16); /* HELLO, PAGE and TRANSPORT; ENGINE (a control) and the notes wait. */
    send_frame(1,24); /* Bulk leads after a blocked control step: STATUS and the first 7 notes. */
    assert(sinks[1].note_count==7 && !sinks[1].has_engine);
    cb_live_bar=1;phone_revision++;
    for(unsigned i=0;i<14;i++)cb_segments[i].pitch=64;
    send_frame(0,100);
    send_frame(1,40);
    assert(sinks[1].note_count==14);
    for(unsigned i=0;i<14;i++)assert(sinks[1].notes[i].pitch==60);
    send_frame(1,100);
    assert(sinks[1].note_count==28 && sinks[1].notes[27].pitch==64);
    assert(sinks[1].phrase_track==5 && sinks[1].engine==4);
    unsigned rev=sinks[0].revision;phone_subscribe_usb();send_frame(0,100);
    assert(sinks[0].revision!=rev && sinks[0].note_count==14);

    cb_live_bar=128;phone_revision++;send_frame(1,200);
    assert(sinks[1].bar_origin==128 && sinks[1].bar==1 && sinks[1].note_count==14);
    cb_editor_rate=1000;cb_editor_frames=30000;
    cb_page=CB_DRUM;cb_editor_cap=1;cb_dest_mode=1;cb_destination=3;
    send_frame(1,200);assert(sinks[1].dest_pad==4 && sinks[1].dest_state==1);
    assert(sinks[1].duration_ms==30000 && sinks[1].k2_number==30000);
    cb_dest_mode=0;send_frame(1,200);assert(!sinks[1].dest_state);
    cb_dest_mode=1;send_frame(1,200);assert(sinks[1].dest_state==1);
    return 0;
}
