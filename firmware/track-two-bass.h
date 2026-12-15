/* Experimental addressed Bass for logical Buddy Track 2 (wire index 1).
 * Internal app SysEx 111: 0 queries version/slot/kind without arming;
 * 1 + slot/kind + ten patch bytes arms the sequenced lane;
 * 2 + slot/kind + note/velocity sets an edge; 3 + slot/kind clears it.
 * 4 + slot/kind + four 7-bit request bytes reads the native owner without
 * changing it. Reply: 4, version 2, slot/kind, echoed request, armed bit.
 * 8 + slot/kind + four nonzero tagged request bytes reads the edited patch.
 * Reply: 8, version 1, slot/kind, echoed request, armed bit, ten fields only
 * when armed. Picker subcommands 5–7 are handled in app.c.
 * 9 + slot/kind + four nonzero tag bytes + enable bit requests a key feed.
 * Reply: 9, version 1, slot/kind, tag, active bit. A matching inactive
 * reply also ends an active feed on focus loss or lane clear.
 * 10, version 1, slot/kind, tag, sequence (mod 128), physical key index,
 * pitch, velocity (0 = release) observes the keybed; this is not a MIDI note.
 * 11 + slot/kind + tag seals the feed. Reply: 11, version 1, slot/kind,
 * tag, accepted bit and total emitted edges (two 7-bit bytes). Ordinary
 * focus loss or cancel is not a seal; the count detects missing tail edges.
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
static int cb_track_two_capture_focus(void);
static uint8_t t2_capture_active,t2_capture_token[4];
static uint16_t t2_capture_count;
static uint32_t t2_capture_held;

static int track_two_capture_status(const uint8_t *tag,unsigned active){
    const uint8_t msg[]={240,125,67,66,TRACK_TWO_BASS_COMMAND,9,1,
        TRACK_TWO_BASS_WIRE,TRACK_TWO_BASS_KIND,tag[0],tag[1],tag[2],tag[3],active,247};
    return plat_sysex_room()>=sizeof msg?plat_sysex_send(msg,sizeof msg):-1;
}

static void track_two_capture_cancel(void){
    if(!t2_capture_active)return;
    t2_capture_active=0;t2_capture_held=0;
    if(track_two_bass_session && track_two_bass_session==plat_usb_session())
        track_two_capture_status(t2_capture_token,0);
}

static void track_two_capture_request(const uint8_t *tag,unsigned enable){
    if(!cb_track_two_capture_focus())track_two_capture_cancel();
    const int same=!memcmp(tag,t2_capture_token,4);
    if(t2_capture_active && same && !enable){track_two_capture_cancel();return;}
    const unsigned adopt=enable && !t2_capture_active && !same && cb_track_two_capture_focus();
    const unsigned active=adopt || (enable && t2_capture_active && same);
    if(track_two_capture_status(tag,active)>=0 && adopt){
        memcpy(t2_capture_token,tag,4);
        t2_capture_count=0;t2_capture_held=0;t2_capture_active=1;
    }
}

static void track_two_capture_finish(const uint8_t *tag){
    const unsigned accepted=t2_capture_active && !memcmp(tag,t2_capture_token,4) &&
        cb_track_two_capture_focus();
    const unsigned count=accepted?t2_capture_count:0;
    if(accepted){t2_capture_active=0;t2_capture_held=0;}
    const uint8_t msg[]={240,125,67,66,TRACK_TWO_BASS_COMMAND,11,1,
        TRACK_TWO_BASS_WIRE,TRACK_TWO_BASS_KIND,tag[0],tag[1],tag[2],tag[3],
        accepted,count&127,(count>>7)&127,247};
    if(plat_sysex_room()>=sizeof msg)plat_sysex_send(msg,sizeof msg);
}

static void track_two_capture_edge(unsigned key,unsigned pitch,unsigned velocity){
    if(!t2_capture_active)return;
    const uint32_t mask=1u<<key;
    if(!velocity && !(t2_capture_held&mask))return;
    if(t2_capture_count>=4096){track_two_capture_cancel();return;}
    const uint8_t *tag=t2_capture_token;
    const uint8_t msg[]={240,125,67,66,TRACK_TWO_BASS_COMMAND,10,1,
        TRACK_TWO_BASS_WIRE,TRACK_TWO_BASS_KIND,tag[0],tag[1],tag[2],tag[3],
        t2_capture_count&127,key,pitch,velocity,247};
    // An unavailable USB queue must never stall the local keybed.
    if(plat_sysex_room()<sizeof msg || plat_sysex_send(msg,sizeof msg)<0){
        track_two_capture_cancel();return;
    }
    t2_capture_count++;
    if(velocity)t2_capture_held|=mask;
    else t2_capture_held&=~mask;
}

static void track_two_bass_clear(void){
    track_two_capture_cancel();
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
    }else if(p[4]==9 && n==12 && p[11]<=1 && (p[7]|p[8]|p[9]|p[10]) &&
             !((p[7]|p[8]|p[9]|p[10])&128u)){
        track_two_capture_request(p+7,p[11]);
    }else if(p[4]==11 && n==11 && (p[7]|p[8]|p[9]|p[10]) &&
             !((p[7]|p[8]|p[9]|p[10])&128u)){
        track_two_capture_finish(p+7);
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
