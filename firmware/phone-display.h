/* SPDX-License-Identifier: MPL-2.0 */
/* Independent 240px Big Screen rows. Only the BLE subscriber sees these pixels.
 * Keep a single row between frames and cap work when the radio is busy. */
static unsigned phone_enabled, phone_connected, phone_row, phone_col, phone_revision;
static uint32_t phone_heard, phone_notice_until, phone_header_since;
static unsigned phone_listening, phone_header, phone_full;
static unsigned phone_logical, usb_logical, usb_header;
static uint32_t usb_heard;
static void dock_diag_snapshot(void);
static int phone_request(uint32_t packet,unsigned port){
    if(port!=TO_USB && port!=TO_BLE_HOST)return 0;
    unsigned *header=port==TO_USB?&usb_header:&phone_header;
    uint32_t bytes=packet>>8;
    if(bytes==0x467df0u){
        *header=1;
        if(port==TO_BLE_HOST)phone_header_since=plat_ms();
        return 1;
    }
    if(!*header)return 0;
    *header=0;
    if(port==TO_BLE_HOST && plat_ms()-phone_header_since>250u)return 0;
    if(port==TO_USB){
        if(bytes!=0xf70253u)return 0;
        phone_subscribe_usb();return 1;
    }
    if(bytes==0xf70353u){
        /* Explicit BLE diagnostic subscription; no USB-host commands. */
        dock_diag_start();phone_logical=1;
    }else if(bytes==0xf70453u){
        dock_diag_stop();return 1;
    }else if(bytes==0xf70253u){
        phone_logical=1;
    }else if(bytes==0xf70053u || bytes==0xf70153u){
        phone_full|=!phone_listening || bytes==0xf70153u;
    }else return 0;
    phone_heard=plat_ms();phone_listening=1;return 1;
}
static uint16_t phone_pixels[240];
static uint32_t phone_hashes[240];
static unsigned phone_known[8];
/* Freeze one bar for each radio pass. Otherwise a new bar arriving mid-pass
 * would put the old bar at the top of the display and the new one at the bottom. */
static struct phone_bar {
    struct roll_segment notes[144];
    unsigned count, low, high, bar;
} phone_roll;
static void phone_add_note(struct phone_bar *roll,unsigned pitch,unsigned start,unsigned length,unsigned attack){
    if(pitch<29 || pitch>103 || !length || start>=96 || roll->count>=144)return;
    if(length>96-start)length=96-start;
    roll->notes[roll->count++]=(struct roll_segment){pitch,start,length,attack};
    if(pitch<roll->low)roll->low=pitch;
    if(pitch>roll->high)roll->high=pitch;
}
static void phone_capture_roll(struct phone_bar *roll){
    roll->count=0;roll->low=103;roll->high=29;
    roll->bar=cb_live_state?cb_live_bar+1:1;
    if(cb_live_state && cb_poly_ready){
        for(unsigned i=0;i<cb_segment_count;i++){
            struct roll_segment n=cb_segments[i];
            phone_add_note(roll,n.pitch,n.start,n.length,n.attack);
        }
    }else{
        unsigned carry=cb_carry_gate;
        for(unsigned step=0;step<16;step++){
            unsigned pitch=cb_roll_notes[2*step],gate=cb_roll_notes[2*step+1];
            if(!pitch)continue;
            if(carry>step*6)carry=step*6;
            for(unsigned d=1;d<16 && d*6<gate;d++)
                if(cb_roll_notes[2*((step+d)%16)]){gate=d*6;break;}
            phone_add_note(roll,pitch,step*6,gate,1);
            if(!cb_live_state && step*6+gate>96)phone_add_note(roll,pitch,0,step*6+gate-96,0);
        }
        if(cb_live_state)phone_add_note(roll,cb_carry_pitch,0,carry,0);
    }
    if(!roll->count)roll->low=roll->high=cb_roll_base;
    while(roll->high-roll->low<7){
        if(roll->low>29)roll->low--;else roll->high++;
    }
}

static void phone_roll_row(int y){
    const uint16_t ink=RGB(219,234,241),blue=RGB(124,198,247);
    if(y<26){cv_text(7,2-y,&FONT_XS,"PIANO ROLL",RGB(208,174,248));return;}
    if(y<54){
        char bar[20]="Bar ";cb_number(phone_roll.bar,bar+4);
        cv_text(7,26-y,&FONT_M,bar,ink);return;
    }
    if(y<202){
        for(unsigned step=0;step<16;step++)
            cv_rect(8+14*step,0,1,1,step%4?RGB(29,43,51):RGB(60,81,92));
        unsigned pitches=phone_roll.high-phone_roll.low+1, height=148/pitches;
        if(height>12)height=12;
        for(unsigned i=0;i<phone_roll.count;i++){
            struct roll_segment n=phone_roll.notes[i];
            int top=54+(phone_roll.high-n.pitch)*148/pitches;
            if(y<top || y>=top+(int)height)continue;
            int left=8+n.start*224/96,right=8+((n.start+n.length)*224+95)/96;
            cv_rect(left,0,right-left,1,blue);
            if(n.attack)cv_rect(left,0,1,1,ink);
        }
    }else if(y>=214){
        cv_text(8,215-y,&FONT_XS,"1",ink);cv_text(215,215-y,&FONT_XS,"16",ink);
    }
}
static const char *cb_notice;
static void phone_toggle(void){
    phone_enabled=!phone_enabled;
    if(!phone_enabled)dock_diag_stop();
    plat_ble_enable(phone_enabled);
    cb_notice=phone_enabled?"Phone display on":"Phone display off";
    phone_connected=0;
    phone_notice_until=plat_ms()+1400u;
    cb_dirty=1;
}

static void phone_render_row(unsigned row){
    int y=(int)row;
    unsigned drum=cb_page==CB_DRUM, overview=cb_page==CB_OVERVIEW;
    unsigned wave=drum || overview || cb_page==CB_WAVE || cb_page==CB_SLICE || cb_page==CB_RESAMPLE;
    const uint16_t ink=RGB(219,234,241), mint=RGB(112,217,184), blue=RGB(124,198,247);
    cv_begin(240,1,C_BLACK);
    if(cb_page==CB_ROLL){phone_roll_row(y);}
    else if(wave){
        const char *title=drum?cb_drum_title:overview?cb_title:cb_loaded_title;
        const uint8_t *peaks=drum?cb_drum_peaks:overview?cb_pending_peaks:cb_peaks;
        if(y<26)cv_text(7,2-y,&FONT_XS,"SAMPLE WAVEFORM",mint);
        else if(y<54)cv_text(7,26-y,&FONT_M,title,ink);
        else if(y<202){
            for(unsigned i=0;i<100;i++){
                int top=201-peaks[2*i+1]*147/127, bottom=201-peaks[2*i]*147/127;
                int x=5+i*230/100, end=5+(i+1)*230/100;
                if(y>=top && y<=bottom)cv_rect(x,0,end-x,1,mint);
            }
            if(drum && cb_editor_cap){
                unsigned start=5+cb_trim_in*229/CB_MARK_MAX,end=5+cb_trim_out*229/CB_MARK_MAX;
                cv_rect(start,0,1,1,blue);cv_rect(end,0,1,1,blue);
                if(cb_editor_loop && y>153){
                    cv_rect(5+cb_loop_in*229/CB_MARK_MAX,0,2,1,RGB(196,161,244));
                    cv_rect(5+cb_loop_out*229/CB_MARK_MAX,0,2,1,RGB(196,161,244));
                }
            }else if(drum){
                unsigned start=5+cb_start*229u/127u, end=start+(234-start)*cb_length/127u;
                cv_rect(end,0,2,1,blue);cv_rect(start,0,1,1,ink);
            }
        }else if(drum && cb_editor_cap){
            cv_text(6,211-y,&FONT_XS,cb_editor_loop?"LOOP IN / OUT":"TRIM IN / OUT",blue);
        }else if(drum){
            char value[12];
            cb_number(cb_start,value);cv_text(6,211-y,&FONT_XS,"START",ink);cv_text(58,211-y,&FONT_XS,value,ink);
            cb_number(cb_length,value);cv_text(115,211-y,&FONT_XS,"LENGTH",blue);cv_text(185,211-y,&FONT_XS,value,blue);
        }
    }else if(cb_page==CB_BASS){
        struct bass_patch p=bass_lane[bass_slot].patch;
        static const char *const modes[]={"Off","Up","Down","Up/down"};
        if(y<41)cv_text(7,8-y,&FONT_M,p.poly?"BASS / POLY":"BASS / MONO",mint);
        else if(y<93){cv_text(7,61-y,&FONT_M,"Arp",ink);cv_text(78,61-y,&FONT_M,modes[p.arp],blue);}
        else if(y<145){cv_text(7,116-y,&FONT_XS,"CUTOFF",ink);cv_rect(6,138-y,1+p.cutoff*220/127,3,blue);}
        else{cv_text(7,170-y,&FONT_XS,"RESONANCE",ink);cv_rect(6,192-y,1+p.resonance*220/127,3,mint);}
    }else{
        if(y<35)cv_text(7,8-y,&FONT_M,"WTS",blue);
        else if(y<80)cv_text(7,49-y,&FONT_XS,"LIVE NOTES",ink);
        else if(y<157){
            unsigned held=cb_held;
            for(unsigned i=0;i<75;i++){
                int k=(int)i-(int)cb_octave*12;
                unsigned on=(k>=0 && k<27 && (held&(1u<<k))) || cb_seq_velocity[i] || cb_slot_voices[i];
                cv_rect(7+3*i,0,2,1,on?blue:RGB(37,51,62));
            }
        }else{
            char value[12];cb_number(cb_scan,value);
            cv_text(7,174-y,&FONT_M,"Scan",ink);cv_text(91,174-y,&FONT_M,value,blue);
            cv_text(7,207-y,&FONT_XS,"Juno chorus",ink);
            static const char *const modes[]={"Off","I","II","I+II"};
            cv_text(137,207-y,&FONT_XS,modes[cb_chorus],blue);
        }
    }
    memcpy(phone_pixels,cv_px,sizeof phone_pixels);
}

/* Each fragment is self-addressing and fits in the BLE out queue as a whole. */
static unsigned phone_send_part(unsigned row,unsigned col,unsigned end,const uint16_t *pixels){
    uint8_t msg[58]={240,125,70,83,1,row&127,row>>7,col&127,col>>7};
    unsigned n=9,x=col;
    while(x<end && n+5<=sizeof msg){
        uint16_t px=pixels[x],rgb=swap16(px);
        unsigned count=1;
        while(count<127 && x+count<end && pixels[x+count]==px)count++;
        msg[n++]=count;msg[n++]=rgb&127;msg[n++]=(rgb>>7)&127;msg[n++]=rgb>>14;
        x+=count;
    }
    msg[n++]=CB_SYSEX_END;
    if(!cb_usb_midi_send_sysex(TO_BLE_HOST,msg,n))return col;
    return x;
}

enum { PHONE_RAIL_Y=205, PHONE_RAIL_ROWS=3, PHONE_MARK_WIDTH=10 };
static unsigned phone_rail_known;
static uint8_t phone_rail_sent[PHONE_RAIL_ROWS];
/* A cursor edit fits in a single fragment per affected row, even on wrap.
   Track the last accepted position per row so a full queue can skip straight
   to the newest step without leaving an old marker painted. */
static void phone_playhead_step(void){
    if(phone_logical || cb_page!=CB_ROLL){phone_rail_known=0;return;}
    if(!phone_connected || !phone_enabled || !phone_listening || plat_ms()-phone_heard>4500u)return;
    unsigned step=cb_roll_cursor;
    for(unsigned r=0;r<PHONE_RAIL_ROWS;r++){
        unsigned bit=1u<<r,old=phone_rail_sent[r];
        if((phone_rail_known&bit) && old==step)continue;
        unsigned left=0,right=240;
        if(phone_rail_known&bit){
            unsigned first=old<step?old:step;
            unsigned last=old<16 && step<16?(old>step?old:step):first;
            left=8+14*first;right=8+14*last+PHONE_MARK_WIDTH;
        }
        uint16_t pixels[240];
        memset(pixels+left,0,(right-left)*sizeof pixels[0]);
        if(step<16)for(unsigned i=0;i<PHONE_MARK_WIDTH;i++)pixels[8+14*step+i]=swap16(RGB(219,234,241));
        unsigned y=PHONE_RAIL_Y+r;
        if(phone_send_part(y,left,right,pixels)!=right)break;
        phone_rail_known|=bit;phone_rail_sent[r]=step;
        phone_known[y/32]&=~(1u<<(y%32));
    }
}

/* ---- Logical second screen: state messages instead of pixels (docs/SECOND_SCREEN.md).
   Each message is F0 7D 46 53 cmd payload F7 and fits one 58-byte fragment. Nothing is
   queued: every message is the current value, resent until the BLE queue takes it. */
enum { PL_HELLO=0x10, PL_PAGE, PL_TITLE, PL_KNOBS, PL_TRANSPORT, PL_STATUS, PL_ENGINE,
       PL_MARKERS=0x20, PL_PEAKS, PL_CURSOR, PL_DESTINATION, PL_VIEW, PL_PHRASE=0x30, PL_RACK, PL_KIT, PL_PADPEAKS, PL_PADNAME, PL_BUDDY, PL_DIAG };
enum { PL_K_LOOP_IN=1, PL_K_LOOP_OUT, PL_K_CUTOFF, PL_K_RESONANCE, PL_K_START, PL_K_LENGTH, PL_K_IN, PL_K_OUT, PL_K_SCAN };
static struct logical_view {
    unsigned hello, drum_revision, view_revision, bank;
    unsigned kit_generation,kit_names_sent,kit_peaks_sent;
    unsigned key, revision, title_at, markers, knobs, cursor, transport, kit, roll, dest, status_ms, rack, engine;
    uint8_t peaks_at, phrase_at;
    uint8_t kit_shown, kit_tap; /* pads the viewer was last sent as held; held since, not yet sent */
    uint8_t bulk_turn;          /* controls went first and bulk was blocked: bulk leads the next step */
    struct phone_bar phrase; /* A slow port finishes its own frozen bar. */
} usb_view, ble_view;

/* A reloaded USB browser sends the same request as its keepalive. Replay the
   snapshot so it can reconstruct the current page without touching BLE. */
static void phone_subscribe_usb(void){
    usb_heard=plat_ms();usb_logical=1;usb_view.hello=0;
}
static unsigned pl_sent; /* messages accepted, all ports */
static int pl_send(unsigned port,uint8_t cmd,const uint8_t *payload,unsigned n){
    uint8_t m[58]={CB_SYSEX_START,CB_SYSEX_MFR,CB_FS_ID0,CB_FS_ID1,cmd};
    if(n+6>sizeof m)return 0;
    for(unsigned i=0;i<n;i++)m[5+i]=payload[i]&127;
    n+=5;m[n++]=CB_SYSEX_END;
    if(!cb_usb_midi_send_sysex(port,m,n))return 0;
    pl_sent++;
    return 1;
}
static void pl_u14(uint8_t *p,unsigned v){p[0]=v&127;p[1]=(v>>7)&127;}
/* Legacy clients receive saturated milliseconds. Extended packets append the exact value. */
static void pl_ms32(uint8_t *p,unsigned ms){
    for(unsigned i=0;i<4;i++)p[i]=(ms>>(i*7))&127;
}
static unsigned pl_mix(unsigned h,unsigned v){return (h^v)*16777619u;}
static unsigned pl_ms(unsigned mark){
    if(!cb_editor_rate || !cb_editor_frames)return 0;
    return (unsigned)((uint64_t)cb_editor_frames*1000u/cb_editor_rate*mark/CB_MARK_MAX);
}
/* Controls: the small messages a hand or the playhead just changed, each the current
   value. They go ahead of bulk transfers (docs/DISPLAY_FEEDBACK.md). 0: the link is full. */
/* Buddy Play lives below this header in app.c. No persistent per-port storage
   added: the existing engine signature is exclusive to the selected page. */
static unsigned pl_buddy_key(void);
static const char *pl_buddy_title(void);
static void pl_buddy_payload(uint8_t *p,unsigned rev);
static int pl_controls(struct logical_view *pl,unsigned port,unsigned editor,unsigned synth,unsigned engine,unsigned bank,unsigned bass_index){
    if(cb_page==CB_BUDDY_PLAY){
        uint8_t p[48];pl_buddy_payload(p,pl->revision&0x3fff);
        unsigned h=2166136261u;
        for(unsigned i=0;i<sizeof p;i++)h=pl_mix(h,p[i]);
        if(h!=pl->engine){
            if(!pl_send(port,PL_BUDDY,p,sizeof p))return 0;
            pl->engine=h;
        }
    }
    unsigned bar=cb_live_bar%64+1u,step=cb_roll_cursor<16?cb_roll_cursor:0,playing=cb_live_state>=3;
    unsigned mode=cb_live_state==3?(cb_live_mode?2u:1u):0;
    unsigned transport=pl_mix(pl_mix(pl_mix(2166136261u,bar),step),playing|mode<<1);
    if(transport!=pl->transport){
        uint8_t p[10]={(uint8_t)(playing|mode<<1),(uint8_t)bar,(uint8_t)step,0,0,0,0};
        pl_u14(p+7,bank);p[9]=bank>>14;
        if(!pl_send(port,PL_TRANSPORT,p,bank?10:7))return 0;
        pl->transport=transport;
    }
    if(cb_page==CB_DRUM && !editor){ /* the drum page: K1 Start, K2 Length on the Rhythm track */
        unsigned knobs=pl_mix(pl_mix(2166136261u,cb_start),cb_length|1u<<16);
        if(knobs!=pl->knobs){
            uint8_t p[8]={PL_K_START,(uint8_t)(cb_start&127),0,0,PL_K_LENGTH,(uint8_t)(cb_length&127),0,0};
            pl_u14(p+2,cb_start);pl_u14(p+6,cb_length);
            if(!pl_send(port,PL_KNOBS,p,8))return 0;
            pl->knobs=knobs;
        }
    }
    if(editor){
        unsigned loop=cb_editor_loop;
        unsigned a=loop?cb_loop_in:cb_trim_in,b=loop?cb_loop_out:cb_trim_out,dur=pl_ms(CB_MARK_MAX);
        unsigned flags=loop|(panel_fine<<1);
        /* The knob readout first: it is what the hand is watching. */
        unsigned knobs=pl_mix(pl_mix(pl_mix(2166136261u,a),b|loop<<15),dur);
        if(knobs!=pl->knobs){
            uint8_t p[16]={(uint8_t)(loop?PL_K_LOOP_IN:PL_K_IN),(uint8_t)(a*127u/CB_MARK_MAX),0,0,
                          (uint8_t)(loop?PL_K_LOOP_OUT:PL_K_OUT),(uint8_t)(b*127u/CB_MARK_MAX),0,0};
            unsigned ms1=pl_ms(a),ms2=pl_ms(b);
            pl_u14(p+2,ms1>16383?16383:ms1);pl_u14(p+6,ms2>16383?16383:ms2);
            pl_ms32(p+8,ms1);pl_ms32(p+12,ms2);
            if(!pl_send(port,PL_KNOBS,p,ms2>16383?16:8))return 0;
            pl->knobs=knobs;
        }
        unsigned markers=pl_mix(pl_mix(pl_mix(pl_mix(pl_mix(2166136261u,cb_trim_in),cb_trim_out),cb_loop_in),cb_loop_out),flags|dur<<2);
        if(markers!=pl->markers){
            uint8_t p[15];
            pl_u14(p,cb_trim_in);pl_u14(p+2,cb_trim_out);pl_u14(p+4,cb_loop_in);pl_u14(p+6,cb_loop_out);
            p[8]=(uint8_t)flags;pl_u14(p+9,dur>16383?16383:dur);pl_ms32(p+11,dur);
            if(!pl_send(port,PL_MARKERS,p,dur>16383?15:11))return 0;
            pl->markers=markers;
        }
        unsigned cursor=cb_editor_cursor;
        if(cursor!=pl->cursor){
            uint8_t p[2];pl_u14(p,cursor);
            if(!pl_send(port,PL_CURSOR,p,2))return 0;
            pl->cursor=cursor;
        }
        unsigned dest=cb_dest_mode?(cb_destination+1u)|cb_dest_mode<<4:0;
        if(dest!=pl->dest && (dest || pl->dest!=~0u)){
            uint8_t p[3]={(uint8_t)(cb_destination+1u),(uint8_t)cb_destination,(uint8_t)cb_dest_mode};
            if(!pl_send(port,PL_DESTINATION,p,3))return 0;
            pl->dest=dest;
        }
    }
    if(cb_page==CB_DRUM && pl->view_revision!=cb_view_revision){
        uint8_t p[4];pl_u14(p,cb_view_lo);pl_u14(p+2,cb_view_hi);
        if(!pl_send(port,PL_VIEW,p,sizeof p))return 0;
        pl->view_revision=cb_view_revision;pl->peaks_at=0;
    }
    if(cb_page==CB_KIT){
        /* A pad pressed and released while the link was full is still shown pressed
           once, then released: a whole tap never vanishes. */
        unsigned held=cb_kit_held|pl->kit_tap;
        unsigned selected=cb_layout_edit?cb_layout_edit-1u:cb_kit_hit;
        unsigned kit=held|(unsigned)cb_kit_hit<<8|selected<<12;
        if(kit!=pl->kit){
            uint8_t p[11]={(uint8_t)(held&127),(uint8_t)((held>>7&1)|(cb_kit_hit&7)<<1),(uint8_t)selected};
            for(unsigned i=0;i<8;i++)p[3+i]=(uint8_t)i;
            if(!pl_send(port,PL_KIT,p,11))return 0;
            pl->kit=kit;pl->kit_shown=(uint8_t)held;pl->kit_tap=0;
        }
    }
    /* The synth engines' settings, so a viewer can draw the wavetable or filter itself:
       Scan, chorus mode, tone, then Bass cutoff, resonance, Poly, arp (0 when no Bass slot), then Chord. */
    if(synth || cb_page==CB_FX){
        struct bass_patch b={0};
        if(bass_index<BASS_SLOTS)b=bass_lane[bass_index].patch;
        /* Bytes 7-10 (appended; 7-byte readers ignore them): Chord quality, voicing, strum, held root (0: none). */
        struct chord_patch c=chord_lane[chord_slot<CHORD_SLOTS?chord_slot:6].patch;
        unsigned root=0;
        for(unsigned k=0;k<75 && !root;k++)if(chord_lane[chord_slot<CHORD_SLOTS?chord_slot:6].owners[k])root=k+29;
        /* Bytes 11-14 (appended; 11-byte readers ignore them): FM ratio index, depth, feedback, decay. */
        struct fm_patch m=fm_lane[fm_slot<FM_SLOTS?fm_slot:6].patch;
        uint8_t p[24]={(uint8_t)cb_scan,(uint8_t)cb_chorus,(uint8_t)cb_tone,b.cutoff,b.resonance,b.poly,b.arp,
                       c.quality,c.voicing,c.strum,(uint8_t)root,m.ratio,m.depth,m.feedback,m.decay};
        unsigned h=2166136261u;
        unsigned n=15;
        if(engine==7){
            // Organ extension: registration and Rotor, only for the Organ lane.
            p[15]=organ_registration[organ_slot];p[16]=organ_speed[organ_slot];n=17;
        }else if(engine==4 && bass_index<BASS_SLOTS){
            /* Bytes 17-23, Bass page only (15-16 stay 0; readers take them as Organ only on the Organ page):
               env mod, decay, accent, drive, wave, slide, preset 0-15 or 16 when edited off a preset. */
            const uint8_t x[7]={b.envmod,b.decay,b.accent,b.drive,b.wave,b.slide,(uint8_t)bass_preset_of(&b)};
            for(unsigned i=0;i<7;i++)p[17+i]=x[i];
            n=24;
        }
        for(unsigned i=0;i<n;i++)h=pl_mix(h,p[i]);
        if(h!=pl->engine){
            if(!pl_send(port,PL_ENGINE,p,n))return 0;
            pl->engine=h;
        }
    }
    return 1;
}

/* Bulk: load, rack, title and the snapshot transfers (waveform peaks, pad names and
   thumbnails, the bar's notes). Each resumes where the link last filled. 0: the link is full. */
static unsigned direct_wave_timing(uint32_t *ms,uint32_t *misses);   /* direct-rhythm.h */
static int pl_bulk(struct logical_view *pl,unsigned port,unsigned track,unsigned bank,enum cb_page page){
    /* Once a second: audio load in % of the render budget and xruns since boot, for the bench. */
    if(plat_ms()-pl->status_ms>=1000u){
        unsigned pct=plat_cpu_pct(),xr=plat_xruns();
        uint8_t p[12]={(uint8_t)(pct>127?127:pct)};pl_u14(p+1,xr>0x3fff?0x3fff:xr);pl_u14(p+3,0);
        uint32_t ms,misses;p[5]=(uint8_t)direct_wave_timing(&ms,&misses);
        if(ms>0xfffffffu)ms=0xfffffffu;
        pl_u14(p+6,ms&0x3fff);pl_u14(p+8,ms>>14);
        pl_u14(p+10,misses>0x3fff?0x3fff:misses);
        /* A seven-note PHRASE fragment needs 20 packets. Never take its room
           for optional telemetry: legacy STATUS needs four, extended six. */
        unsigned n=p[5] && plat_midi_out_room(port)>=26?sizeof p:5;
        if(!pl_send(port,PL_STATUS,p,n))return 0;
        pl->status_ms=plat_ms();
    }
    if(pl->rack!=cb_rack_revision){
        if(!pl_send(port,PL_RACK,cb_rack,sizeof cb_rack))return 0;
        pl->rack=cb_rack_revision;
    }
    /* Title, 40 bytes per fragment. */
    const char *title=page==CB_BUDDY_PLAY?pl_buddy_title():page==CB_DRUM?cb_drum_title:page==CB_KIT?cb_kit_project:cb_title;
    unsigned len=0;while(title[len] && len<80)len++;
    while(pl->title_at<len){
        unsigned chunk=len-pl->title_at>40?40:len-pl->title_at;
        uint8_t p[41];p[0]=(uint8_t)(pl->title_at/40);
        for(unsigned i=0;i<chunk;i++)p[1+i]=(uint8_t)title[pl->title_at+i]&127;
        if(!pl_send(port,PL_TITLE,p,1+chunk))return 0;
        pl->title_at+=chunk;
    }
    while(page==CB_DRUM && pl->peaks_at<100){
        uint8_t p[41];p[0]=pl->peaks_at;
        memcpy(p+1,cb_plot_peaks()+2*pl->peaks_at,40);
        if(!pl_send(port,PL_PEAKS,p,41))return 0;
        pl->peaks_at+=20;
    }
    if(page==CB_KIT){
        /* One shared bridge reader. Hits and releases went out with the controls. */
        if(cb_kit_peak_cap && cb_kit_generation && cb_kit_answered!=255 && (int32_t)(plat_ms()-cb_kit_request_at)>=0){
            unsigned pad=cb_kit_next;
            while(cb_kit_answered&(1u<<pad))pad=(pad+1)%8;
            uint8_t request[]={240,125,67,66,92,0,0,(uint8_t)pad,247};
            pl_u14(request+5,cb_kit_generation);
            if(plat_sysex_send(request,sizeof request)>=0){
                cb_kit_next=(pad+1)%8;cb_kit_request_at=plat_ms()+3000;
            }
        }
        while(pl->kit_names_sent<8){
            unsigned pad=pl->kit_names_sent,n=0;uint8_t p[49]={(uint8_t)pad};
            while(n<48 && cb_kit_names[pad][n]){p[1+n]=cb_kit_names[pad][n];n++;}
            if(!pl_send(port,PL_PADNAME,p,1+n))return 0;
            pl->kit_names_sent++;
        }
        for(unsigned pad=0;pad<8;pad++){
            unsigned bit=1u<<pad;
            if(!(cb_kit_has_peaks&bit) || (pl->kit_peaks_sent&bit))continue;
            uint8_t p[33]={(uint8_t)pad};memcpy(p+1,cb_kit_peaks[pad],32);
            if(!pl_send(port,PL_PADPEAKS,p,sizeof p))return 0;
            pl->kit_peaks_sent|=bit;
        }
    }
    if(page==CB_ROLL){
        /* The current bar, 7 notes per fragment; bit 6 of the bar byte continues it. */
        if(pl->phrase_at==255 && pl->roll!=phone_revision){phone_capture_roll(&pl->phrase);pl->roll=phone_revision;pl->phrase_at=0;}
        unsigned b=pl->phrase.bar?(pl->phrase.bar-1u)%64:0;
        unsigned total=track && track<=8?cb_rack[(track-1)*3+1]:0;
        unsigned bars=total>bank*64?total-bank*64:8;
        if(bars>64)bars=64;
        if(bars<=b)bars=b+1;
        while(pl->phrase_at!=255){ /* 255: this bar is sent, an empty bar included */
            uint8_t p[3+49]={(uint8_t)track,(uint8_t)bars,(uint8_t)(b|(pl->phrase_at?64:0))};
            unsigned n=0;
            for(;n<7 && pl->phrase_at+n<pl->phrase.count;n++){
                struct roll_segment s=pl->phrase.notes[pl->phrase_at+n];
                pl_u14(p+3+7*n,b*96u+s.start);pl_u14(p+5+7*n,s.length);
                p[7+7*n]=(uint8_t)s.pitch;p[8+7*n]=100;p[9+7*n]=s.attack?1:0;
            }
            if(!pl_send(port,PL_PHRASE,p,3+7*n))return 0;
            pl->phrase_at=pl->phrase_at+n>=pl->phrase.count?255:(uint8_t)(pl->phrase_at+n);
        }
    }
    return 1;
}

/* HELLO and PAGE keep their order; then controls go first, so a knob turn reaches the
   viewer on the next step with room for it however long a transfer is. A transfer
   blocked behind controls leads the following step instead, so a sweeping knob or a
   running playhead cannot starve it: controls wait at most one extra step, and bulk
   makes progress at least every other step. */
static void phone_logical_step(struct logical_view *pl,unsigned port){
    const unsigned track_two_bass=cb_track_two_bass_panel();
    const enum cb_page page=track_two_bass?CB_BASS:cb_page;
    const unsigned bass_index=track_two_bass?BASS_TRACK_TWO_SLOT:bass_slot;
    unsigned editor=page==CB_DRUM && cb_editor_cap;
    if(!pl->hello){
        uint8_t hello[]={1,editor?1:0};
        if(!pl_send(port,PL_HELLO,hello,2))return;
        unsigned revision=pl->revision;
        memset(pl,0,sizeof *pl);pl->revision=revision;pl->hello=1;pl->key=~0u;
    }
    unsigned synth=page==CB_SYNTH || page==CB_ROLL || page==CB_BASS || page==CB_CHORD || page==CB_FM || page==CB_ORGAN;
    unsigned engine=cb_bass_view(page)?4:cb_chord_view(page)?5:cb_fm_view(page)?6:cb_organ_view(page)?7:synth?2:page==CB_BUDDY_PLAY?9:page==CB_RESAMPLE?3:1;
    unsigned track=track_two_bass?2u:page==CB_DRUM?cb_drum_track+1u:synth?(engine==7?(organ_slot<6?organ_slot+3u:0u):engine==4?(bass_slot<6?bass_slot+3u:0u):engine==5?(chord_slot<6?chord_slot+3u:0u):engine==6?(fm_slot<6?fm_slot+3u:0u):wts_focus+2u):
                   page==CB_KIT?(cb_slot_kind==1?cb_slot_number+1u:1u):0;
    unsigned key=page|track<<8|editor<<16|engine<<17;
    if(page==CB_BUDDY_PLAY)key|=pl_buddy_key()<<21;
    unsigned bank=cb_live_bar/64;
    if(key!=pl->key || bank!=pl->bank || (page==CB_KIT && pl->kit_generation!=cb_kit_generation) || (page==CB_DRUM && pl->drum_revision!=cb_drum_revision)){
        uint8_t p[5]={(uint8_t)page,(uint8_t)track,(uint8_t)engine};
        pl_u14(p+3,(pl->revision+1)&0x3fff);
        if(!pl_send(port,PL_PAGE,p,5))return;
        pl->revision++;pl->key=key;pl->bank=bank;
        pl->kit_generation=cb_kit_generation;pl->kit_names_sent=pl->kit_peaks_sent=0;
        pl->drum_revision=cb_drum_revision;pl->view_revision=~0u;
        pl->title_at=pl->peaks_at=0;pl->phrase_at=255;
        pl->markers=pl->knobs=pl->cursor=pl->transport=pl->kit=pl->roll=pl->dest=pl->engine=~0u;
        pl->kit_shown=pl->kit_tap=0;pl->bulk_turn=0;
    }
    if(page==CB_KIT)pl->kit_tap|=(uint8_t)(cb_kit_held&~pl->kit_shown);
    if(pl->bulk_turn){
        pl->bulk_turn=0;
        pl_bulk(pl,port,track,bank,page);
        pl_controls(pl,port,editor,synth,engine,bank,bass_index);
        return;
    }
    unsigned before=pl_sent;
    int controls=pl_controls(pl,port,editor,synth,engine,bank,bass_index);
    unsigned sent=pl_sent!=before;
    if(!(controls && pl_bulk(pl,port,track,bank,page)) && sent)pl->bulk_turn=1;
}

/* The ordinary display gets first use of each frame. Leave room for
   its next control burst; the trace must not make it wait. */
static void phone_diagnostic_step(void){
    if(!dock_diag.enabled)return;
    uint32_t now=plat_ms();
    if(now-dock_diag.heard>DD_TTL){dock_diag_stop();return;}
    dock_diag_snapshot();
    if(now-dock_diag.last_send<(dock_diag.count?100u:1000u) ||
       plat_midi_out_room(TO_BLE_HOST)<32u)return;
    uint8_t p[47];
    unsigned n=dock_diag_payload(p,DD_BATCH);
    if(pl_send(TO_BLE_HOST,PL_DIAG,p,n))dock_diag_sent(p[6],now);
}
static void phone_step(void){
    static unsigned previous_revision;
    if(usb_logical){
        if(plat_ms()-usb_heard<=4500u)phone_logical_step(&usb_view,TO_USB);
        else{usb_logical=usb_view.hello=0;usb_header=0;}
    }
    unsigned linked=phone_enabled && plat_ble_connected();
    if(!linked || plat_ms()-phone_heard>4500u){
        // A reconnect hello spans two MIDI packets. Keep the fresh first
        // fragment across the render tick even if the old session expired.
        if(!linked || plat_ms()-phone_header_since>250u)phone_header=0;
        phone_listening=phone_connected=0;phone_logical=ble_view.hello=0;dock_diag_stop();return;
    }
    if(!phone_listening)return;
    if(phone_logical){phone_connected=1;phone_logical_step(&ble_view,TO_BLE_HOST);phone_diagnostic_step();return;}
    if(!phone_connected || (phone_row==240 && phone_full)){
        phone_connected=1;phone_full=0;phone_row=phone_col=0;
        memset(phone_known,0,sizeof phone_known);
        previous_revision=phone_revision;
        if(cb_page==CB_ROLL)phone_capture_roll(&phone_roll);
        phone_rail_known=0;
    }
    if(phone_row==240 && previous_revision!=phone_revision){
        previous_revision=phone_revision;phone_row=phone_col=0;
        if(cb_page==CB_ROLL)phone_capture_roll(&phone_roll);
    }
    phone_playhead_step();
    for(unsigned budget=0;budget<12 && phone_row<240;budget++){
        if(cb_page==CB_ROLL && phone_row>=PHONE_RAIL_Y && phone_row<PHONE_RAIL_Y+PHONE_RAIL_ROWS){
            phone_row++;phone_col=0;continue;
        }
        unsigned bit=1u<<(phone_row%32);
        if(!phone_col){
            phone_render_row(phone_row);
            uint32_t hash=2166136261u;
            for(unsigned x=0;x<240;x++)hash=(hash^phone_pixels[x])*16777619u;
            if((phone_known[phone_row/32]&bit) && phone_hashes[phone_row]==hash){phone_row++;continue;}
            phone_hashes[phone_row]=hash;
            /* A blocked first fragment must remain pending. */
            phone_known[phone_row/32]&=~bit;
        }
        unsigned next=phone_send_part(phone_row,phone_col,240,phone_pixels);
        if(next==phone_col)return;
        phone_col=next;
        if(phone_col==240){phone_known[phone_row/32]|=bit;phone_row++;phone_col=0;}
    }
}
