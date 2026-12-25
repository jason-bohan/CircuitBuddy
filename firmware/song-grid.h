/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_GRID_H
#define CB_SONG_GRID_H

/* Buddy Grid has an output-only MIDI port. AF 32..36 are an ordered
 * little-endian 7-bit physical snapshot, AF 37 is a single live edge
 * (bit 5 = down), AF 38 leaves the keyboard. A snapshot never types. */
static struct {
    uint32_t bits,epoch,seen;
    unsigned next,live;
} song_grid;

static void song_grid_reset(void){
    if(song_grid.live && song_pads.active && song_grid.epoch==song_pads.epoch){
        song_pads.held=song_pads.quarantined=0;
        app_redraw();
    }
    memset(&song_grid,0,sizeof song_grid);
}

static void song_grid_poll(void){
    if(!song_grid.epoch)return;
    if(song_grid.epoch!=song_edit.epoch || song_edit.state!=SONG_NAME_EDITING ||
       plat_ms()-song_grid.seen>400u)song_grid_reset();
}

static void song_grid_receive(unsigned key,unsigned value){
    if(song_edit.state!=SONG_NAME_EDITING)return;
    song_grid_poll();
    if(key==32){
        song_grid.epoch=song_edit.epoch;
        song_grid.bits=value;
        song_grid.next=33;
        if(!song_grid.live)song_grid.seen=plat_ms();
        return;
    }
    if(key==38){song_grid_reset();return;}
    if(key==37){
        song_grid.next=0;
        if(song_grid.live && value<64)
            cb_song_pad(song_grid.epoch,value&31u,value>>5);
        return;
    }
    if(key!=song_grid.next || (key==36 && value>15)){
        song_grid.next=0;
        return;
    }
    song_grid.bits|=(uint32_t)value<<((key-32)*7);
    if(key!=36){song_grid.next++;return;}
    song_grid.next=0;
    uint32_t held=song_grid.bits;
    if(!song_pads.active){
        /* Entry is authoritative even after offline releases. Grid itself
         * will not return to performance with any physical key still down. */
        if(song_held_on_exit)cb_song_pads_end(song_pads.epoch);
        if(cb_song_pads_begin(song_grid.epoch,held)!=SONG_NAME_OK)return;
    }else if(held!=song_pads.held){
        /* Repair lost releases. Unknown presses stay silent until lifted. */
        song_pads.quarantined=(song_pads.quarantined | ~song_pads.held)&held;
        song_pads.held=held;
        app_redraw();
    }
    if(!song_grid.live)app_redraw();
    song_grid.seen=plat_ms();
    song_grid.live=1;
}
#endif
