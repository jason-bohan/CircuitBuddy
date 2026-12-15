/* Experimental addressed Bass for logical Buddy Track 2 (wire index 1).
 * Internal app SysEx 111: 0 queries version/slot/kind without arming;
 * 1 + slot/kind + ten patch bytes arms the sequenced lane;
 * 2 + slot/kind + note/velocity sets an edge; 3 + slot/kind clears it.
 * 4 + slot/kind + four 7-bit request bytes reads the native owner without
 * changing it. Reply: 4, version 2, slot/kind, echoed request, armed bit.
 * 8 + slot/kind + four nonzero tagged request bytes reads the edited patch.
 * Reply: 8, version 1, slot/kind, echoed request, armed bit, ten fields only
 * when armed. Picker subcommands 5–7 are handled in app.c.
 * The old version-1 probe and version-2 status remain unchanged.
 * Outside the explicit arm, legacy WTS and old Bass patch 72 are unchanged.
 * The primary FM-1 keyboard follows this lane only while it is armed.
 */
#define TRACK_TWO_BASS_COMMAND 111u
#define TRACK_TWO_BASS_WIRE 1u
#define TRACK_TWO_BASS_KIND 4u
#define TRACK_TWO_BASS_OWNER 2u
#define TRACK_TWO_PANEL_OWNER 1u
#define TRACK_TWO_PANEL_SLOT 9u /* panel route token; not a mixer or MIDI slot */
static uint8_t track_two_bass_armed;
static uint32_t track_two_bass_session,track_two_blocked_keys;
static void cb_park_primary_wts(void);

static void track_two_bass_clear(void){
    if(!track_two_bass_armed)return;
    track_two_bass_armed=0;
    track_two_blocked_keys|=cb_held;
    struct bass_lane *lane=&bass_lane[BASS_TRACK_TWO_SLOT];
    while(lane->count)bass_note(BASS_TRACK_TWO_SLOT,lane->keys[lane->count-1]+29,0,255);
}

static void track_two_bass_check_usb(void){
    const uint32_t session=plat_usb_session();
    if(session!=track_two_bass_session){
        track_two_bass_clear();
        track_two_bass_session=session;
    }
}

static int track_two_bass_message(const uint8_t *p,unsigned n){
    track_two_bass_check_usb();
    if(n<5||!track_two_bass_session)return 1;
    if(p[4]==0 && n==5){
        const uint8_t answer[]={240,125,67,66,TRACK_TWO_BASS_COMMAND,
            0,1,TRACK_TWO_BASS_WIRE,TRACK_TWO_BASS_KIND,247};
        plat_sysex_send(answer,sizeof answer);
        return 1;
    }
    if(n<7||p[5]!=TRACK_TWO_BASS_WIRE||p[6]!=TRACK_TWO_BASS_KIND)return 1;
    if(p[4]==4 && n==11 && !((p[7]|p[8]|p[9]|p[10])&128u)){
        const uint8_t answer[]={240,125,67,66,TRACK_TWO_BASS_COMMAND,
            4,2,TRACK_TWO_BASS_WIRE,TRACK_TWO_BASS_KIND,
            p[7],p[8],p[9],p[10],track_two_bass_armed,247};
        plat_sysex_send(answer,sizeof answer);
    }else if(p[4]==8 && n==11 && (p[7]|p[8]|p[9]|p[10]) &&
             !((p[7]|p[8]|p[9]|p[10])&128u)){
        uint8_t answer[15+BASS_FIELDS]={240,125,67,66,TRACK_TWO_BASS_COMMAND,
            8,1,TRACK_TWO_BASS_WIRE,TRACK_TWO_BASS_KIND,
            p[7],p[8],p[9],p[10],track_two_bass_armed};
        unsigned end=14;
        if(track_two_bass_armed){
            bass_fields(&bass_lane[BASS_TRACK_TWO_SLOT].patch,answer+end);
            end+=BASS_FIELDS;
        }
        answer[end]=247;plat_sysex_send(answer,end+1);
    }else if(p[4]==1 && n==7+BASS_FIELDS){
        if(bass_load(BASS_TRACK_TWO_SLOT,p+7,BASS_FIELDS) && !track_two_bass_armed){
            track_two_blocked_keys|=cb_held;
            cb_park_primary_wts();
            track_two_bass_armed=1;
        }
    }else if(p[4]==2 && n==9 && track_two_bass_armed && p[8]<=127){
        bass_note(BASS_TRACK_TWO_SLOT,p[7],p[8],TRACK_TWO_BASS_OWNER);
    }else if(p[4]==3 && n==7)track_two_bass_clear();
    return 1;
}
