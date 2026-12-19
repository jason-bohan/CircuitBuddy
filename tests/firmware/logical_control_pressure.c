/* Reuse the real firmware sender + native decoder and its bounded link harness. */
#define main previous_pressure_main
#include "logical_pressure.c"
#undef main
#include <stdio.h>

int main(void){
    CBLogicalState *phone=&sinks[1];
    cb_logical_reset(phone);
    cb_page=CB_DRUM;cb_editor_cap=1;
    cb_editor_frames=32000;cb_editor_rate=1000;
    cb_trim_in=0;cb_trim_out=CB_MARK_MAX;
    send_frame(1,200);
    assert(phone->page==CB_DRUM && phone->k1_number==0);

    /* Control-only baseline. A fresh view below forces five peak fragments. */
    cb_trim_in=4096;send_frame(1,16);
    const unsigned idle=phone->k1_number;
    assert(idle>0);
    cb_view_revision++;
    cb_trim_in=6144;send_frame(1,0);
    assert(phone->k1_number==idle);
    cb_trim_in=8192; /* latest knob position supersedes the blocked value */
    const unsigned latest=pl_ms(cb_trim_in);
    unsigned trim_frames=0;
    do{
        send_frame(1,16);
        trim_frames++;
        assert(phone->k1_number==idle || phone->k1_number==latest);
    }while(phone->k1_number!=latest && trim_frames<8);
    assert(phone->k1_number==latest);

    /* Change the page with a waveform snapshot pending. The page should take
       effect on the next available burst instead of finishing the old view. */
    cb_view_revision++;send_frame(1,16);
    cb_page=CB_KIT;send_frame(1,12);
    assert(phone->page==CB_KIT);
    send_frame(1,200);
    cb_kit_hit=2;cb_kit_held=4;send_frame(1,6);
    assert(phone->kit_hit==2 && phone->kit_held==4);
    cb_kit_held=0;send_frame(1,6);
    assert(phone->kit_held==0);

    cb_page=CB_ROLL;cb_live_state=4;cb_slot_kind=2;cb_slot_number=3;
    cb_poly_ready=1;cb_segment_count=21;
    for(unsigned i=0;i<21;i++)cb_segments[i]=(struct roll_segment){60,i,1,1};
    cb_scan=32;phone_revision++;send_frame(1,200);
    assert(phone->has_engine && phone->scan==32);
    for(unsigned i=0;i<21;i++)cb_segments[i].pitch=64;
    phone_revision++;
    cb_scan=60;send_frame(1,0);
    assert(phone->scan==32);
    cb_scan=91;
    unsigned scan_frames=0;
    do{
        send_frame(1,20);scan_frames++;
        assert(phone->scan==32 || phone->scan==91);
    }while(phone->scan!=91 && scan_frames<6);
    assert(phone->scan==91);
    send_frame(1,200);
    assert(phone->note_count==21 && phone->notes[20].pitch==64);
    printf("Sender bursts, not ms: Trim idle 1 / waveform %u; Scan with dense roll %u. Page, pad press and release each received.\n",
           trim_frames,scan_frames);
    return 0;
}
