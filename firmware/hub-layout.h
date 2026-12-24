/* SPDX-License-Identifier: MPL-2.0 */
/* Buddy Grid's saved kit layout on the hub (no laptop bridge).

   Buddy Grid boots with its default pad layout. Over the bridge, web/jacquard-live.js keeps
   the layout the player saved (AF 66 = 1 when Pattern Settings ends an edit) and, the first
   time the idle kit comes to the front (AF 112 16), stages it into the module and restarts
   it once (web/jacquard-record.js kitControl). On the hub the FM-1 does the same:
   - every layout Buddy Grid announces with the saved flag is kept here (hl_saved);
   - each time the idle kit comes to the front (AF 112 16), the FM-1 reads the module's status
     and the live pad positions from its RAM (7D reads; see HL_META), so a module that kept its
     layout over a cable reconnect is left alone, and one loaded again on the same link is
     restored (#725);
   - when the live pads differ, it reads the module's header and configuration table, writes the
     new table with the saved positions and shape (04 writes), fixes the image CRC, reads it all
     back, and restarts the module (05);
   - a Start, or the kit leaving the front or arming, before the first write stops the try until
     the idle kit comes back; an ordinary transport/view edge does not cancel a staged try.
   Outbound queue/SD stalls have the same 1.2 s no-progress deadline as a
   pending reply: only a successful SDK send or valid reply renews it.
   After a failed staged write, open the card module picker (06 00). A confirmed picker
   lets the owner choose Buddy Grid by name; neither route guesses a physical pad.

   The CRC: the loader checks the CRC-32 of the whole image (with its CRC word zeroed).
   Only the 64-byte table at offset 32 changes, so the new CRC is the old one XOR the raw
   (zero-start, no final XOR) CRC register of the change: the old table XOR the new, fed
   from offset 32 (32 zero bytes leave a zero register alone) and then followed by the
   image's remaining zero bytes. So no copy of the image or of the old table is kept.

   On the card: the layout rides in the project's parts file (hub-parts-file.h, flags bit 1),
   written on SAVE (also on the Finger Drums page) and read with the project's parts, when a
   Tracks 2-8 slot first comes to the front. A layout read from the card is put back the same
   way, the next time the idle kit is in front.

   Memory: the saved layout and the job page index are the only static RAM (12 bytes); the
   job's state lives in a page leased from the Resample pool while it runs (hub-parts.h). */
enum { HL_IDLE, HL_STATUS, HL_META, HL_LIVE1, HL_LIVE2, HL_HEADER, HL_OLD1, HL_OLD2, HL_EXT, HL_WRITE, HL_CHECK1,
       HL_CHECK2, HL_XCHK, HL_CHECK3, HL_RESTART, HL_RESULT, HL_DRAIN,
       HL_DRAIN_RESTART, HL_RECOVERY_PICKER };
enum { HL_GO_CR = 7, HL_WTS = 8 };   /* the job's want for Go CR, and for Track 2's WTS bar 1 on track 7 */
enum { HL_HAVE=1, HL_TRIED=2, HL_PLACED=4, HL_KIT=8, HL_WROTE=16, HL_BOUND=32 };   /* WROTE: this link's try reached a write */
static uint8_t hl_saved[9];          /* the 8 pad positions, then the shape */
static uint8_t hl_flags;
static uint16_t hl_page = HP_NONE;
static uint8_t hl_last_pad;         /* AF 116: the kit sound last played (the table's page byte) */
struct hl_job {
    uint8_t step, sent, pattern, pads[9], want, flags, running, nopads;   /* want: 0 the layout, 1-6 a kit gesture, 7 Go CR */
    uint8_t cr_base, cr_page, cr_notes[48];   /* Go CR: the pitch window, page | slot << 1, a note per step */
    uint8_t same;                             /* the live pads read so far match the saved ones */
    uint8_t k, gates;                         /* WTS: the block or write in hand; the module keeps chord gates */
    uint8_t transport_edge;                   /* a newer Start/Continue/Stop supersedes deferred kit Start */
    uint8_t dirty;                            /* an SDK 04 was queued; do not confuse preflight with a stopped image */
    uint8_t chord[48], cgate[48];             /* WTS: up to 3 more notes per step (pitch, gate), as jacquard-record.js */
    uint16_t live, address;                   /* live pads and outstanding SDK read address */
    uint16_t at, size, gen[2], old[2], reg[2], crc[2];   /* pool pages are 2-byte aligned */
};
_Static_assert(sizeof(struct hl_job) <= TRACK_BLOCK * 2, "the layout job fits one pool page");
static const uint8_t hl_sdk[]={240,0,32,41,0,96};
static const char hl_magic[8]={'C','B','J','Q','0','0','0','1'};

static struct hl_job *hl_job(void){return hl_page==HP_NONE?0:(struct hl_job *)track_pcm[hl_page];}
static uint32_t hl_get(const uint16_t *w){return w[0]|(uint32_t)w[1]<<16;}
static void hl_put(uint16_t *w,uint32_t v){w[0]=(uint16_t)v;w[1]=(uint16_t)(v>>16);}
static void hl_end(void){hp_give(hl_page);hl_page=HP_NONE;}
static void hub_layout_forget(void){
    hl_end();
    hl_flags=hl_flags&HL_HAVE?HL_HAVE|HL_BOUND:0;
}

static int hub_layout_in_front(void){return hl_flags&HL_KIT;}
static int hub_layout_have(void){return hl_flags&HL_HAVE;}
static unsigned hub_layout_byte(unsigned i){return i<9?hl_saved[i]:0;}
static int hl_valid(const uint8_t *l){
    uint32_t mask=0;
    for(unsigned k=0;k<8;k++){if(l[k]>=32 || (mask&(1u<<l[k])))return 0;mask|=1u<<l[k];}
    return l[8]<5;
}
/* A layout read from the project's parts file. */
static void hub_layout_loaded(const uint8_t *l){
    if(!hl_valid(l))return;
    if((hl_flags&HL_HAVE) && !memcmp(l,hl_saved,9)){hl_flags|=HL_BOUND;return;}
    memcpy(hl_saved,l,9);
    hl_flags=(uint8_t)((hl_flags|HL_HAVE|HL_BOUND)&~(HL_TRIED|HL_PLACED));
}
/* A layout Buddy Grid announced (hub-controls.h hub_kit_layout): 8 positions, shape, edit, saved. */
static void hub_layout_seen(const uint8_t *l){
    if(l[10]==1){
        memcpy(hl_saved,l,9);hl_flags|=HL_HAVE|HL_PLACED;
        if(direct.known_project)hl_flags|=HL_BOUND;else hl_flags&=(uint8_t)~HL_BOUND;
    }
}
/* The new table's byte i (web/jacquard-record.js configure, mode 3). */
static unsigned hl_table(const struct hl_job *j,unsigned i){
    if(i<8)return (uint8_t)hl_magic[i];
    if(i<12)return (hl_get(j->gen)>>(8*(i-8)))&255;
    if(i==12)return j->pattern;
    if(j->want==HL_GO_CR || j->want==HL_WTS){   /* jacquard-record.js view(): mode 6; commit(): mode 2 */
        if(i==13)return j->want==HL_WTS?2:6;
        if(i==14)return j->cr_base;
        if(i==15)return j->want==HL_WTS?j->cr_page:j->cr_page|(j->running?16u:0u);
        return i-16<48?j->cr_notes[i-16]:0;
    }
    if(i==13)return 3;
    if(i==14)return j->flags&7;
    if(i==15)return hl_last_pad&7;
    i-=16;
    if(i>=24 || j->nopads)return 0;
    unsigned k=i/3,f=i%3;
    return f==0?j->pads[k]:k?0:f==1?77:j->pads[8];
}
/* WTS commit (jacquard-record.js configure, mode 2): the image bytes 96-223 the job writes, read
   in four 32-byte blocks. The chord table (CBPOLY01 at 96, three pitches a step from 104) and,
   when the module has it, the gate table (CBGATE01 at 152, three gates a step from 160). Every
   other byte keeps the module's own value b. */
static const char hl_poly[8]={'C','B','P','O','L','Y','0','1'},hl_gate[8]={'C','B','G','A','T','E','0','1'};
static unsigned hl_new(const struct hl_job *j,unsigned o){
    return o<104?(uint8_t)hl_poly[o-96]:o<152?j->chord[o-104]:j->cgate[o-160];
}
static int hl_mine(const struct hl_job *j,unsigned o){return (o>=96 && o<152) || (j->gates && o>=160 && o<208);}
static uint32_t hl_crc_byte(uint32_t r,unsigned b){return cb_crc32_byte(r,(uint8_t)b);}
static unsigned hl_read_byte(unsigned i){return direct.header[12+2*i]*16u+direct.header[13+2*i];}
static uint32_t hl_read_word(unsigned at){
    return hl_read_byte(at)|hl_read_byte(at+1)<<8|hl_read_byte(at+2)<<16|(uint32_t)hl_read_byte(at+3)<<24;
}
static int hl_read(struct hl_job *j,unsigned address){
    const uint8_t q[]={240,0,32,41,0,96,125,0,0,0,(uint8_t)(address>>7),(uint8_t)(address&127),247};
    if(!direct_usb_frame(q,sizeof q))return 0;
    j->address=(uint16_t)address;j->sent=1;j->at=(uint16_t)plat_ms();
    return 1;
}
/* An 04 write of 32 or 4 bytes at an image offset. */
static int hl_write(struct hl_job *j,unsigned offset,const uint8_t *b,unsigned n){
    uint8_t m[11+64];
    memcpy(m,hl_sdk,6);m[6]=4;m[7]=0;m[8]=(uint8_t)(offset>>7);m[9]=(uint8_t)(offset&127);
    for(unsigned i=0;i<n;i++){m[10+2*i]=b[i]>>4;m[11+2*i]=b[i]&15;}
    m[10+2*n]=247;
    if(!direct_usb_frame(m,11+2*n))return 0;
    j->dirty=1;j->at=(uint16_t)plat_ms();return 1;
}
/* A failed staged image must never execute its unverified table. If a first
   04 was sent, request the existing module picker. Even a confirmed open
   picker does not identify Buddy Grid's pad, so the owner selects the card module. */
static void hl_recover(struct hl_job *j){
    if(!j->dirty){hl_end();return;}
    j->step=HL_RECOVERY_PICKER;j->sent=0;j->k=0;j->at=(uint16_t)plat_ms();j->live=j->at;
    direct_status("Checking module recovery");
}
static void hl_fail(struct hl_job *j){
    if(j->step==HL_RESULT){hl_end();direct_status("WTS write not confirmed");return;}   /* the module runs the new table */
    if(!j->dirty){hl_end();direct_status("Rhythm update not sent");return;}
    hl_recover(j);
}
/* A queued/applied project or confirmed pack edge invalidates even explicit
   Go CR, REC and WTS preflight. A queued request is not an applied identity.
   Keep an outstanding reply's job page until it drains or expires. */
static void hub_layout_project_edge(void){
    if(hl_flags&HL_HAVE)hl_flags|=HL_BOUND;
    hl_flags&=(uint8_t)~(HL_TRIED|HL_PLACED);
    struct hl_job *j=hl_job();
    if(!j || j->step==HL_DRAIN || j->step==HL_DRAIN_RESTART ||
       j->step==HL_RECOVERY_PICKER)return;
    if(j->step==HL_RESTART && j->sent){
        /* Already sent cannot be undone. The reply must not launch old PLAY. */
        j->step=HL_DRAIN_RESTART;j->dirty=0;return;
    }
    if(j->step==HL_RESULT)j->dirty=0;  /* the old restart already happened */
    if(j->sent){j->step=HL_DRAIN;return;}
    hl_recover(j);
}
/* A confirmed project change retires the old project's saved layout.
   When the old layout was custom, restore the default only after this
   project's parts lookup; a valid file or a new edit supersedes it. */
static void hub_layout_project(void){
    hub_layout_project_edge();
    if(hl_flags&HL_HAVE){
        static const uint8_t defaults[9]={20,21,22,23,28,29,30,31,0};
        memcpy(hl_saved,defaults,9);
        hl_flags=(uint8_t)((hl_flags&HL_KIT)|HL_HAVE|HL_BOUND);
    }else hl_flags&=HL_KIT;
}
static struct hl_job *hl_begin(unsigned want){
    if(hl_page!=HP_NONE || (hl_page=hp_lease())==HP_NONE)return 0;
    struct hl_job *j=hl_job();
    memset(j,0,sizeof *j);
    j->want=(uint8_t)want;j->step=HL_STATUS;j->at=(uint16_t)plat_ms();
    return j;
}
static void hl_start(void){
    struct hl_job *j=hl_begin(0);
    if(!j)return;
    memcpy(j->pads,hl_saved,9);
    hl_flags|=HL_TRIED;
}
/* A kit-page gesture on the FM-1 (app.c cb_gesture, v 1..6), as web/jacquard-live.js kitGesture
   answers AF 117 v+10 over the bridge: 1 REC arms or disarms, 2 PLAY starts or stops the Rhythm,
   3 REC + PLAY arms and plays, 4/5 K1 picks Overdub/Replace, 6 REC held. Each but PLAY writes the
   module's table with the new capture flags and restarts it, carrying the layout. 1 when taken. */
static int hub_layout_gesture(unsigned v){
    if(!direct.connected || v<1 || v>6)return 0;
    if(direct.parts_parked && v!=2){direct_status("Project unknown - kit edit parked");return 1;}
    struct hl_job *j=hl_begin(v);
    if(!j){direct_status("Rhythm busy - try again");return 1;}
    if((hl_flags&HL_HAVE) && (!(hl_flags&HL_BOUND) || direct.known_project))memcpy(j->pads,hl_saved,9);
    else if(cb_layout_shape<5 && (memcpy(j->pads,cb_kit_positions,8),j->pads[8]=cb_layout_shape,hl_valid(j->pads)));
    else j->nopads=1;
    return 1;
}
/* Go CR on the hub (app.c cb_roll_jump_cr): restarts Buddy Grid in the Note view of the track in
   front at the note's page and pitch window, Follow off, with that bar's notes in the window lit,
   as web/engine-slots.js jumpCRToNote and jacquard-record.js view() do over the bridge. Only the
   Rhythm's pad window moves. 0 with no hub (the bridge's job), 1 when taken, 2 when the hub says why not:
   Buddy Grid's Go CR view takes Tracks 3-8 only (rhythm-companion/grid.c). */
static int hub_go_cr(unsigned step,unsigned pitch){
    const unsigned slot=hub_focus;
    if(!direct.connected)return 0;
    if(slot<2 || slot>7 || !hp_plays(slot) || step>=16){direct_status("Go CR needs Tracks 3-8");return 2;}
    struct hp_dir *d=hp_table(0);
    if(!d){direct_status("Go CR: no part on this track");return 2;}
    struct hl_job *j=hl_begin(HL_GO_CR);
    if(!j){direct_status("Rhythm busy - try again");return 1;}
    struct hp_part *p=&d->parts[slot-1];
    const unsigned bar=hp_bar(d,p),base=pitch<30?29:pitch>101?100:pitch-1;
    j->cr_base=(uint8_t)base;j->cr_page=(uint8_t)(((step/8)&1)|slot<<1);
    for(unsigned i=0;i<p->count;i++){   /* one note per step in the window, the chosen note first */
        const struct hp_note n=*hp_at(p,i);
        const unsigned s=n.step-bar*16u;
        if(n.step<bar*16u || s>=16 || n.pitch<base || n.pitch>base+3)continue;
        uint8_t *at=&j->cr_notes[3*s];
        if(at[0] && !(s==step && n.pitch==pitch))continue;
        at[0]=n.pitch;at[1]=n.velocity<1?1:n.velocity>127?127:n.velocity;at[2]=!n.gate?6:n.gate>96?96:n.gate;
    }
    return 1;
}
/* Track 2's WTS part on the hub: bar 1 also goes to the Rhythm's native track 7, as
   web/jacquard-live.js commitFirstBar does over the bridge when a pass ends or is undone. The
   module takes the bar in its table (mode 2), restarts and writes track 7 itself, then reports
   the result in its status. One note a step leads, three more ride in the chord table. 1 when
   started. */
static int hub_wts_commit(struct hp_part *p){
    if(!direct.connected)return 0;
    if(direct.parts_parked){direct_status("Project unknown - WTS not committed");return 0;}
    struct hl_job *j=hl_begin(HL_WTS);
    if(!j){direct_status("Rhythm busy - bar 1 not on track 7");return 0;}
    for(unsigned i=0;i<p->count;i++){
        const struct hp_note n=*hp_at(p,i);
        if(n.step>=16)continue;
        const uint8_t gate=!n.gate?1:n.gate>96?96:n.gate;
        uint8_t *at=&j->cr_notes[3*n.step];
        if(!at[0]){at[0]=n.pitch;at[1]=n.velocity<1?1:n.velocity>127?127:n.velocity;at[2]=gate;continue;}
        for(unsigned c=0;c<3;c++)if(!j->chord[3*n.step+c]){j->chord[3*n.step+c]=n.pitch;j->cgate[3*n.step+c]=gate;break;}
    }
    return 1;
}
static void hub_layout_last_pad(unsigned v){if(v>=1 && v<=8)hl_last_pad=(uint8_t)(v-1);}
/* Retire an automatic pre-write transaction on the actual unsafe edge.
   If its SDK read is outstanding, keep its page until the echoed address
   returns (or the read deadline expires). Starting a new 7D for the same
   address while the old one is still in flight would be ambiguous. */
static void hl_retire_prewrite(void){
    struct hl_job *j=hl_job();
    if(!j || j->want || j->step>HL_WRITE)return;
    if(j->sent)j->step=HL_DRAIN;
    else hl_end();
    hl_flags&=(uint8_t)~(HL_TRIED|HL_KIT);
}
/* AF 112, the kit's state: 16 is the kit in front with nothing held, armed or playing.
   A playing report, arming or leaving the view interrupts a preflight even if a subsequent
   idle report is in the same USB drain. Each new 16 may start a fresh automatic check. */
static void hub_layout_kit_state(unsigned v){
    if(v==16){   /* Buddy Grid sends AF 112 only on a change, so each 16 is a new idle kit */
        if(hl_page==HP_NONE)hl_flags&=(uint8_t)~(HL_TRIED|HL_WROTE);
        hl_flags|=HL_KIT;
    }else{
        hl_retire_prewrite();
        hl_flags&=(uint8_t)~HL_KIT;
    }
}
/* Same cancellation on actual MIDI Start or Continue; already-written tries finish. */
static void hub_layout_clock(unsigned status){
    struct hl_job *j=hl_job();
    if(j && (j->want==3 || j->want==6) && (status==CB_MIDI_RT_START || status==CB_MIDI_RT_CONTINUE || status==CB_MIDI_RT_STOP))
        j->transport_edge=1;
    if(status==CB_MIDI_RT_START || status==CB_MIDI_RT_CONTINUE)hl_retire_prewrite();
}
/* The automatic layout follows the saved project file and yields to ordinary
   SD work. Retire a pre-write attempt, not the intent to restore the current
   layout; only an idle kit and a fresh preflight may start it again. */
static int hl_auto_file_busy(void){
    return direct.job!=DR_IDLE || direct.quiet || direct.kit_pending || hpf_busy() ||
           (hpf(0) && hpf(0)->load_pending && direct.known_project);
}
static void hub_layout_poll(void){
    struct hl_job *j=hl_job();
    if(!j){
        if(!direct.parts_parked && (hl_flags&(HL_KIT|HL_HAVE))==(HL_KIT|HL_HAVE) && !(hl_flags&HL_TRIED) &&
           (!(hl_flags&HL_BOUND) || direct.known_project) &&
           !hl_auto_file_busy())hl_start();   /* the project's file first: it may hold one */
        return;
    }
    const uint16_t waited=(uint16_t)((uint16_t)plat_ms()-j->at);
    if(j->step==HL_DRAIN){if(waited>1200)hl_recover(j);return;}
    if(j->step==HL_DRAIN_RESTART){if(waited>1200)hl_end();return;}
    if(j->step==HL_RECOVERY_PICKER){
        if(waited>1200){hl_end();direct_status("Module recovery not confirmed");return;}
        if(j->sent)return;
        if(direct.job!=DR_IDLE || direct.file_open || direct.close_pending || direct.quiet)return;
        /* The immediate Open reply may be LD_SCAN. Poll the status only,
           never reopen or choose a pad; the total deadline remains fixed. */
        if(j->k && (uint16_t)((uint16_t)plat_ms()-j->live)<80)return;
        const uint8_t q[]={240,0,32,41,0,96,6,j->k?127:0,247};
        if(direct_usb_frame(q,sizeof q)){j->sent=1;j->k=1;}
        return;
    }
    /* A card read may legitimately run longer than a SDK progress deadline.
       Only an automatic, untouched layout can defer and start fresh after the
       file route is idle. A sent read must first drain or reach its deadline. */
    if(!j->want && !j->dirty && hl_auto_file_busy() && (!j->sent || waited>1200)){
        hl_end();hl_flags&=(uint8_t)~HL_TRIED;return;
    }
    /* A job with no outstanding reply can still be stalled on the MIDI
       queue or the shared file route. Never resume abandoned image writes. */
    if(waited>1200){hl_fail(j);return;}
    if(j->sent)return;
    if(j->step==HL_RESULT && waited<45)return;   /* the module's status, about as often as the bridge asks */
    if(direct.job!=DR_IDLE || direct.quiet || direct.kit_pending)return;
    switch(j->step){
    case HL_STATUS: hl_read(j,0x3c0);break;
    case HL_META: hl_read(j,0x3e0);break;
    case HL_LIVE1: hl_read(j,j->live&~31u);break;
    case HL_LIVE2: hl_read(j,(j->live&~31u)+32);break;
    case HL_HEADER: hl_read(j,0x400);break;
    case HL_OLD1: case HL_CHECK1: hl_read(j,0x420);break;
    case HL_OLD2: case HL_CHECK2: hl_read(j,0x440);break;
    case HL_CHECK3: hl_read(j,0x400);break;
    case HL_EXT: case HL_XCHK: hl_read(j,0x460+32u*j->k);break;
    case HL_RESULT: hl_read(j,0x3c0);break;
    case HL_WRITE:{
        if(!j->want && (!(hl_flags&HL_KIT) || ((hl_flags&HL_BOUND) && !direct.known_project))){hl_end();return;}   /* the kit left the front, or was armed: not now */
        uint8_t b[32];
        if(j->want==HL_WTS){   /* one write a poll, as room allows: table, chords, gates, then the CRC */
            static const uint8_t at[6]={32,64,96,128,160,192},len[6]={32,32,32,24,32,16};
            if(j->k==4 && !j->gates)j->k=6;
            if(j->k<6){
                for(unsigned i=0;i<len[j->k];i++){const unsigned o=at[j->k]+i;b[i]=(uint8_t)(o<96?hl_table(j,o-32):hl_new(j,o));}
                if(hl_write(j,at[j->k],b,len[j->k]))j->k++;
                return;
            }
            const uint32_t c=hl_get(j->crc);
            const uint8_t w[4]={(uint8_t)c,(uint8_t)(c>>8),(uint8_t)(c>>16),(uint8_t)(c>>24)};
            if(!hl_write(j,8,w,4))return;
            j->step=HL_CHECK1;j->at=(uint16_t)plat_ms();hl_flags|=HL_WROTE;
            break;
        }
        for(unsigned half=0;half<2;half++){
            for(unsigned i=0;i<32;i++)b[i]=(uint8_t)hl_table(j,32*half+i);
            if(!hl_write(j,32+32*half,b,32)){hl_fail(j);return;}
        }
        const uint32_t c=hl_get(j->crc);
        const uint8_t w[4]={(uint8_t)c,(uint8_t)(c>>8),(uint8_t)(c>>16),(uint8_t)(c>>24)};
        if(!hl_write(j,8,w,4)){hl_fail(j);return;}
        j->step=HL_CHECK1;j->at=(uint16_t)plat_ms();hl_flags|=HL_WROTE;
        break;
    }
    case HL_RESTART:{
        static const uint8_t restart[]={240,0,32,41,0,96,5,247};
        if(direct_usb_frame(restart,sizeof restart)){j->sent=1;j->at=(uint16_t)plat_ms();}
        break;
    }
    }
}
/* 1 when the frame was this job's SDK reply. */
static int hub_layout_frame(unsigned n){
    struct hl_job *j=hl_job();
    const uint8_t *h=direct.header;
    if(!j || !j->sent || n<8 || memcmp(h,hl_sdk,6))return 0;
    if(j->step==HL_DRAIN_RESTART){
        if(h[6]!=127)return 0;
        hl_end();return 1;
    }
    if(j->step==HL_RECOVERY_PICKER){
        if(h[6]!=6 || n!=14)return 0;
        if(h[7]==1 && h[8]==4){j->sent=0;j->live=(uint16_t)plat_ms();return 1;}
        const unsigned picking=h[7]==2 && h[8]==4 && h[10]>0 && h[10]<=32 && h[12]==1;
        hl_end();direct_status(picking?"Select Buddy Grid to recover":"Module recovery not confirmed");return 1;
    }
    if(j->step==HL_RESTART){
        if(h[6]!=127)return 0;
        j->sent=0;
        if(n>18 && h[7]==3 && h[18]==1 && j->want==HL_WTS){j->step=HL_RESULT;j->k=0;j->at=(uint16_t)plat_ms();return 1;}
        if(n>18 && h[7]==3 && h[18]==1){
            const unsigned want=j->want,placed=!j->nopads && (hl_flags&HL_HAVE) && !memcmp(j->pads,hl_saved,9);
            const unsigned play=(want==3 || want==6) && !j->running && !j->transport_edge;
            hl_end();
            if(placed)hl_flags|=HL_PLACED;
            direct_status(!want?"Kit layout restored":want==HL_GO_CR?"Rhythm grid at the note":
                          want==5?"Kit: Replace":want==4?"Kit: Overdub":"Kit ready");
            if(play)hub_transport_start();  /* a refused Start overrides the ready banner */
        }
        else hl_fail(j);
        return 1;
    }
    if(h[6]!=125)return 0;
    /* 7D echoes the five address digits, including on refusal. An older
       response for another address cannot consume a fresh read or advance
       the current transaction. The same-address drain uses this too. */
    if(n<12 || h[7] || h[8] || h[9] ||
       h[10]!=(uint8_t)(j->address>>7) || h[11]!=(uint8_t)(j->address&127))return 0;
    if(j->step==HL_DRAIN){hl_recover(j);return 1;}
    j->sent=0;
    if(n!=76){hl_fail(j);return 1;}
    j->at=(uint16_t)plat_ms();   /* valid correlated read: progress even if the next send waits */
    switch(j->step){
    case HL_STATUS:{
        const unsigned armed=hl_read_byte(25),safe=hl_read_byte(29),running=hl_read_byte(30);
        if(hl_read_word(16)!=0x3153514au){hl_end();break;}
        if(!j->want && (running || armed || safe!=2)){hl_end();break;}   /* the layout waits for an idle kit */
        if(j->want==2){   /* PLAY: the Rhythm's transport, no restart */
            const uint8_t m=running?0xfc:0xfa;
            hl_end();direct_usb_frame(&m,1);break;
        }
        if(j->want==HL_GO_CR && !safe){hl_end();direct_status("Release the Rhythm pads before Go CR.");break;}
        if(j->want==HL_WTS){   /* jacquard-record.js commit(): Buddy Grid's WTS lane, at its own window */
            if(safe!=1){hl_end();direct_status("Bar 1 not on track 7: open WTS on the Rhythm");break;}
            j->cr_base=(uint8_t)hl_read_byte(27);j->cr_page=(uint8_t)hl_read_byte(28);
        }
        if(j->want && j->want!=HL_GO_CR && j->want!=HL_WTS && safe!=2){hl_end();direct_status("Release the pads in drum Sample view first");break;}
        unsigned f=armed&7;
        if(j->want==1)f=(f&4)|((f&1)?0:1);
        if(j->want==3)f=(f&4)|3;
        if(j->want==4 || j->want==5){
            f=(f&3)|(j->want==5?4:0);
            if(f==(armed&7)){hl_end();break;}   /* already in that mode */
        }
        if(j->want==6)f&=~2u;
        j->flags=(uint8_t)f;j->running=(uint8_t)!!running;
        hl_put(j->gen,hl_read_word(20));j->pattern=(uint8_t)hl_read_byte(24);
        j->step=j->want?HL_HEADER:HL_META;break;
    }
    /* The live pads: Buddy Grid publishes its note table's address at 0x3e0 (web/jacquard-record.js
       nativeNotes reads it too), and kit_pos[8] follows it by 67 bytes in its RAM (rhythm-companion/
       grid.c struct grid: note[16], then 22 bytes). So a module that kept its layout over a cable
       reconnect is left alone, and one reloaded on the same link is restored. */
    case HL_META:{
        const unsigned note=hl_read_byte(0)|hl_read_byte(1)<<8;
        if(note<0x100 || note+67+8>0x3d0){j->step=HL_HEADER;break;}   /* an older module: restore as before */
        j->live=(uint16_t)(note+67);j->same=1;j->step=HL_LIVE1;break;
    }
    case HL_LIVE1: case HL_LIVE2:{
        const unsigned block=(j->live&~31u)+(j->step==HL_LIVE2?32u:0u);
        for(unsigned k=0;k<8;k++){
            const unsigned a=j->live+k;
            if(a>=block && a<block+32 && hl_read_byte(a-block)!=j->pads[k])j->same=0;
        }
        if(j->step==HL_LIVE1 && (j->live&31u)+8>32){j->step=HL_LIVE2;break;}
        if(j->same){hl_end();hl_flags|=HL_PLACED;break;}   /* already in place: no write, no restart */
        j->step=HL_HEADER;break;
    }
    case HL_HEADER:{
        const uint32_t size=hl_read_word(4);
        if(hl_read_word(0)!=0x324d5243u || size<(j->want==HL_WTS?224u:96u) || size>13520){hl_end();break;}
        j->size=(uint16_t)size;hl_put(j->old,hl_read_word(8));
        j->step=HL_OLD1;break;
    }
    case HL_OLD1: case HL_OLD2:{
        const unsigned base=j->step==HL_OLD1?0:32;
        if(!base){for(unsigned i=0;i<8;i++)if(hl_read_byte(i)!=(uint8_t)hl_magic[i]){hl_end();return 1;}}
        uint32_t r=hl_get(j->reg);
        for(unsigned i=0;i<32;i++)r=hl_crc_byte(r,hl_read_byte(i)^hl_table(j,base+i));
        if(base && j->want==HL_WTS){hl_put(j->reg,r);j->step=HL_EXT;j->k=0;break;}
        if(base)for(unsigned i=96;i<j->size;i++)r=hl_crc_byte(r,0);
        hl_put(j->reg,r);
        if(base){hl_put(j->crc,hl_get(j->old)^r);j->step=HL_WRITE;j->at=(uint16_t)plat_ms();}
        else j->step=HL_OLD2;
        break;
    }
    case HL_EXT:{   /* WTS: the CRC change over bytes 96-223, then the image's zeros to its end */
        const unsigned o0=96u+32u*j->k;
        if(!j->k)for(unsigned i=0;i<8;i++)if(hl_read_byte(i)!=(uint8_t)hl_poly[i]){
            hl_end();direct_status("Update Buddy Grid for chord recording");return 1;
        }
        if(j->k==1){j->gates=1;for(unsigned i=0;i<8;i++)if(hl_read_byte(24+i)!=(uint8_t)hl_gate[i])j->gates=0;}
        uint32_t r=hl_get(j->reg);
        for(unsigned i=0;i<32;i++){const unsigned b=hl_read_byte(i);r=hl_crc_byte(r,hl_mine(j,o0+i)?b^hl_new(j,o0+i):0);}
        if(++j->k<4){hl_put(j->reg,r);break;}
        for(unsigned i=224;i<j->size;i++)r=hl_crc_byte(r,0);
        hl_put(j->crc,hl_get(j->old)^r);j->step=HL_WRITE;j->k=0;j->at=(uint16_t)plat_ms();
        break;
    }
    case HL_XCHK:{   /* WTS: the chord and gate tables read back */
        const unsigned o0=96u+32u*j->k;
        for(unsigned i=0;i<32;i++)if(hl_mine(j,o0+i) && hl_read_byte(i)!=hl_new(j,o0+i)){hl_fail(j);return 1;}
        if(++j->k>=(j->gates?4u:2u))j->step=HL_CHECK3;
        break;
    }
    case HL_RESULT:{   /* the module's status: 2 written, 3 refused (its own notes protected) */
        const unsigned result=hl_read_word(16)==0x3153514au?hl_read_byte(26):0;
        j->at=(uint16_t)plat_ms();
        if(result==2){hl_end();direct_status("Bar 1 is on track 7");}
        else if(result==3){hl_end();direct_status("The Rhythm refused this take");}
        else if(++j->k>=70){hl_end();direct_status("WTS write not confirmed");}
        break;
    }
    case HL_CHECK1: case HL_CHECK2:{
        const unsigned base=j->step==HL_CHECK1?0:32;
        for(unsigned i=0;i<32;i++)if(hl_read_byte(i)!=hl_table(j,base+i)){hl_fail(j);return 1;}
        if(j->step==HL_CHECK1)j->step=HL_CHECK2;
        else if(j->want==HL_WTS){j->step=HL_XCHK;j->k=0;}
        else j->step=HL_CHECK3;
        break;
    }
    case HL_CHECK3:
        if(hl_read_word(8)!=hl_get(j->crc)){hl_fail(j);break;}
        j->step=HL_RESTART;break;
    }
    return 1;
}
