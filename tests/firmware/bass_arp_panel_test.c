/* Drives the Bass compatibility path and the shared FM-1 ARP renderer. */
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

static uint16_t lcd[240][240];
static uint8_t outgoing[32];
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

uint32_t plat_sysex_room(void){return 384;}
int plat_sysex_send(const uint8_t *data,uint32_t n){
    assert(n<=sizeof outgoing);
    bytes=n;packets++;
    memcpy(outgoing,data,n);
    return 0;
}
uint32_t plat_ms(void){return 1000;}
uint32_t plat_xruns(void){return 0;} /* This isolated panel harness renders no audio. */
static uint32_t test_usb_session=1;
uint32_t plat_usb_session(void){return test_usb_session;}
/* The isolated panel models a computer connection unless a test explicitly
   changes modes. The real served-host transition is covered by HubMixerChain. */
static int test_usb_mode=USBH_OFF;
int plat_usb_host_state(void){return test_usb_mode;}
void plat_midi_send(uint32_t pkt,uint32_t to){(void)pkt;(void)to;}
uint32_t plat_midi_out_room(uint32_t to){(void)to;return 0;}

static unsigned target_count(unsigned slot,unsigned pitch){
    unsigned total=0;
    for(unsigned i=0;i<BASS_VOICES;i++)
        if(bass_voices[i].slot==slot+1 && bass_voices[i].target>0 &&
           (!pitch || bass_voices[i].pitch+29==pitch))total++;
    return total;
}

static void track_two_expect_status(unsigned armed){
    const uint8_t get[]={125,67,66,111,4,1,4,0,13,127,30};
    const uint8_t expect[]={240,125,67,66,111,4,2,1,4,0,13,127,30,armed,247};
    const unsigned before=packets;
    const unsigned notes=bass_lane[BASS_TRACK_TWO_SLOT].count;
    const struct bass_patch patch=bass_lane[BASS_TRACK_TWO_SLOT].patch;
    assert(app_sysex(get,sizeof get));
    assert(packets==before+1 && bytes==sizeof expect && !memcmp(outgoing,expect,bytes));
    assert(track_two_bass_armed==armed && notes==bass_lane[BASS_TRACK_TWO_SLOT].count);
    assert(patch.cutoff==bass_lane[BASS_TRACK_TWO_SLOT].patch.cutoff);
    const uint8_t malformed[]={125,67,66,111,4,1,4,0,128,127,30};
    assert(app_sysex(malformed,sizeof malformed) && packets==before+1);
}

static void track_two_route(void){
    const unsigned track_two=7, track_eight=5;
    const uint8_t query[]={125,67,66,111,0};
    const uint8_t capability[]={240,125,67,66,111,0,1,1,4,247};
    const uint8_t patch[]={125,67,66,111,1,1,4,40,38,0,0,80,52,96,24,0,64};
    const uint8_t on[]={125,67,66,111,2,1,4,57,96};
    const uint8_t bad[]={125,67,66,111,2,1,4,58,255};
    const uint8_t clear[]={125,67,66,111,3,1,4};
    const uint8_t project[]={125,67,66,80,4,1,1};
    const uint8_t old_patch[]={125,67,66,72,1,19,1,0,0};
    assert(app_sysex(on,sizeof on) && bass_lane[track_two].count==0);
    assert(app_sysex(query,sizeof query));
    assert(bytes==sizeof capability && !memcmp(outgoing,capability,bytes));
    track_two_expect_status(0);
    assert(bass_lane[track_two].count==0);
    const unsigned old_8_cut=bass_lane[track_eight].patch.cutoff;
    app_sysex(old_patch,sizeof old_patch);
    assert(bass_lane[track_two].patch.cutoff!=19);
    const uint8_t split[]={125,67,66,109,1,2,63,112};
    const uint8_t split_off[]={125,67,66,109,1,2,63,0};
    cb_sample_mode=CB_VOICE_SYNTH;wts_focus=0;cb_octave=2;
    cb_velocity[0]=101;cb_panel_synth_keys(1);
    app_sysex(split,sizeof split);
    cb_seq_velocity[60-29]=91;
    assert(wts_live[0][53-29]==101 && wts_live[0][63-29]==112 && cb_seq_velocity[60-29]==91);
    assert(app_sysex(patch,sizeof patch) && bass_lane[track_two].patch.cutoff==40);
    assert(wts_live[0][53-29]==0 && wts_live[0][63-29]==0 && cb_seq_velocity[60-29]==0);
    cb_panel_synth_keys(1); // Held at handoff, not a new Bass key.
    app_sysex(split,sizeof split); // A delayed WTS split note must not sound.
    assert(wts_live[0][63-29]==0 && bass_lane[track_two].count==0);
    cb_panel_synth_keys(0);cb_panel_synth_keys(1u<<4); // Fresh pitch 57.
    assert(bass_lane[track_two].owners[57-29]==1 && !wts_live[0][57-29]);
    assert(bass_lane[track_eight].patch.cutoff==old_8_cut);
    bass_note(track_eight,69,95,2);
    assert(app_sysex(on,sizeof on));
    app_sysex(bad,sizeof bad);
    assert(bass_lane[track_two].owners[57-29]==3 && bass_lane[track_two].count==1);
    cb_panel_synth_keys(0);
    assert(bass_lane[track_two].owners[57-29]==2); // Panel lift doesn't cut the sequence.
    track_two_expect_status(1);
    app_sysex(split_off,sizeof split_off);
    bass_block(64);
    assert(target_count(track_two,57)==1 && target_count(track_eight,69)==1);
    for(unsigned i=0;i<BASS_VOICES;i++){
        if(bass_voices[i].slot==track_two+1)assert(bass_voices[i].mix_slot==1);
        if(bass_voices[i].slot==track_eight+1)assert(bass_voices[i].mix_slot==7);
    }
    mixer_gain[1]=mixer_gain[7]=0;
    for(unsigned i=0;i<256;i++)assert(bass_sample()==0);
    mixer_gain[1]=1;
    float pcm=0;
    for(unsigned i=0;i<256;i++){float v=bass_sample();pcm+=v<0?-v:v;}
    assert(pcm>0);
    mixer_gain[7]=1;
    app_sysex(clear,sizeof clear);app_sysex(on,sizeof on);bass_block(64);
    assert(target_count(track_two,0)==0 && target_count(track_eight,69)==1);
    track_two_expect_status(0);
    app_sysex(patch,sizeof patch);app_sysex(on,sizeof on);
    cb_panel_synth_keys(1);
    app_sysex(project,sizeof project);
    track_two_expect_status(0);
    cb_panel_synth_keys(1); // A held Bass key doesn't become a WTS note on reset.
    assert(!wts_live[0][53-29]);
    cb_panel_synth_keys(0);cb_panel_synth_keys(1);
    assert(wts_live[0][53-29]==101);cb_panel_synth_keys(0);
    app_sysex(split,sizeof split);assert(wts_live[0][63-29]==112);
    app_sysex(split_off,sizeof split_off);
    app_sysex(on,sizeof on);bass_block(64);
    assert(target_count(track_two,0)==0);
    synth_arp_set(1,2,2);
    synth_arp_key(1,2,63,95,1);
    assert(synth_arps[0].sounding==63);
    app_sysex(patch,sizeof patch);app_sysex(on,sizeof on);
    assert(synth_arp_mode(1,2)==2 && !synth_arps[0].count && !synth_arps[0].sounding);
    cb_panel_synth_keys(1);
    test_usb_session=0;track_two_bass_check_usb();
    cb_panel_synth_keys(1);assert(!wts_live[0][53-29]);
    cb_panel_synth_keys(0);
    app_sysex(on,sizeof on);bass_block(64);
    assert(target_count(track_two,0)==0 && !track_two_bass_armed);

    /* Preserve current priority under saturation; do not enable the picker
     * until the full-rig budget and musician-facing allocation are agreed. */
    bass_release(2);
    test_usb_session=2;app_sysex(patch,sizeof patch);
    bass_lane[0].patch.poly=bass_lane[track_eight].patch.poly=1;
    for(unsigned i=0;i<4;i++){
        bass_note(0,45+i,96,2);bass_note(track_eight,62+i,96,2);
    }
    app_sysex(on,sizeof on);bass_block(64);
    assert(BASS_VOICES==8 && target_count(0,0)==4 &&
           target_count(track_eight,0)==4 && target_count(track_two,0)==0);
    bass_note(0,45,0,2);bass_block(64);
    assert(target_count(0,0)==3 && target_count(track_eight,0)==4 && target_count(track_two,57)==1);
}

static void rack_source_guard(void){
    uint8_t rack[28]={125,67,66,87,1,1,1,2,1,1};
    rack[10]=4; /* the bridge's Track 3 Bass assignment */
    assert(app_sysex(rack,sizeof rack));
    assert(cb_rack_bridge && cb_rack[6]==4);
    unsigned revision=cb_rack_revision;
    rack[10]=7;
    test_usb_mode=USBH_LOOKING;
    assert(app_sysex(rack,sizeof rack));
    assert(cb_rack[6]==4 && cb_rack_revision==revision);
    test_usb_mode=USBH_CONNECTED;
    assert(app_sysex(rack,sizeof rack));
    assert(cb_rack[6]==4 && cb_rack_revision==revision);
    test_usb_mode=USBH_OFF;
    assert(app_sysex(rack,sizeof rack));
    assert(cb_rack_bridge && cb_rack[6]==7 && cb_rack_revision!=revision);
}

int main(void){
    struct cb_arp_overlay panel={0};
    unsigned slot=1,other=2;
    struct cb_arp_target focus={slot+2,4},next={other+2,4},missing={0},local={8,4};
    bass_slot=slot;
    bass_lane[slot].patch=(struct bass_patch){96,38,1,0};
    bass_lane[other].patch=(struct bass_patch){71,32,1,3};
    bass_clock_seen=1;bass_last_clock=plat_ms();bass_clock_steps=37;

    bass_note(slot,53,96,1);bass_note(slot,60,92,2);
    bass_block(64);
    assert(target_count(slot,0)==2);
    cb_arp_toggle(&panel,focus);
    assert(panel.open && cb_arp_same(panel.target,focus) && !packets);
    assert(bass_clock_steps==37 && bass_lane[slot].origin==37 && target_count(slot,0)==2);
    cb_draw_arp_overlay(&panel);
    /* Off selects its chip and does not draw a misleading active contour. */
    assert(lcd[134][16]==swap16(P_SKY) && lcd[134][69]!=swap16(P_SKY));
    assert(lcd[124][27]!=swap16(P_SKY) && lcd[89][209]!=swap16(P_SKY));

    assert(cb_arp_adjust(&panel,focus,1));
    const uint8_t expected[]={240,125,67,66,73,3,96,38,1,1,0,0,0,0,0,0,247};
    assert(packets==1 && bytes==sizeof expected && !memcmp(outgoing,expected,bytes));
    assert(bass_lane[other].patch.arp==3 && bass_clock_steps==37);
    cb_draw_arp_overlay(&panel);
    assert(lcd[134][16]!=swap16(P_SKY) && lcd[134][69]==swap16(P_SKY));
    assert(lcd[124][27]==swap16(P_SKY) && lcd[89][209]==swap16(P_SKY));
    bass_block(64);
    assert(target_count(slot,53)==1 && target_count(slot,60)==0);
    bass_clock_steps++;
    bass_block(64);
    assert(target_count(slot,60)==1 && target_count(slot,53)==0);
    assert(cb_arp_adjust(&panel,focus,1)); /* Down starts from the higher held note. */
    cb_draw_arp_overlay(&panel);
    assert(lcd[134][122]==swap16(P_SKY) && lcd[89][27]==swap16(P_SKY) && lcd[124][209]==swap16(P_SKY));
    bass_block(64);
    assert(target_count(slot,60)==1 && target_count(slot,53)==0);
    assert(cb_arp_adjust(&panel,focus,INT_MAX));
    assert(bass_lane[slot].patch.arp==3 && packets==3);
    cb_draw_arp_overlay(&panel);
    assert(lcd[134][175]==swap16(P_SKY));
    assert(lcd[94][105]==swap16(P_SKY) && lcd[124][183]==swap16(P_SKY));
    assert(!cb_arp_adjust(&panel,focus,1) && packets==3);

    /* A focus change must not direct a stale editor event to the new track. */
    bass_slot=other;
    assert(!cb_arp_adjust(&panel,next,-3));
    assert(cb_arp_focus_changed(&panel,next) && !panel.open);
    assert(bass_lane[other].patch.arp==3 && packets==3);
    bass_note(slot,53,0,1);bass_note(slot,60,0,2);
    bass_block(64);
    assert(target_count(slot,0)==0 && bass_lane[slot].count==0);

    cb_arp_toggle(&panel,missing);
    cb_draw_arp_overlay(&panel);
    assert(!cb_arp_adjust(&panel,missing,1) && packets==3);
    cb_arp_toggle(&panel,missing);
    assert(!panel.open && !cb_arp_close(&panel));

    bass_slot=BASS_LOCAL_SLOT;
    cb_arp_toggle(&panel,local);
    assert(cb_arp_adjust(&panel,local,2));
    assert(bass_lane[bass_slot].patch.arp==2 && packets==3); /* local, no bridge write */
    assert(cb_arp_close(&panel) && bass_lane[bass_slot].patch.arp==2);
    track_two_route();
    rack_source_guard();
    return 0;
}
