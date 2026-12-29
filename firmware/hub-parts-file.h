/* SPDX-License-Identifier: MPL-2.0
 * Tracks 2-8 parts on the hub (hub-parts.h), kept with the Rhythm project on its SD card.
 *
 * Over the bridge, web/engine-slots.js keeps each project's parts in the browser and its SD
 * archive. On the hub the FM-1 writes them to the loaded pack, as it writes Buddy Play's
 * knobs (buddy-play-knob-file.h): a 48 kHz mono WAV of 50 ms silence (so it is still a
 * playable sample) carrying a `cbpt` chunk:
 *   "CBP1", version 2, flags (bit 0: the Fill section exists; bit 1: the kit layout follows the
 *   records), generation (16 bits),
 *   then 14 records, the Verse's Tracks 2-8 and then the Fill's: bars, note count (16 bits)
 *   and that many notes of 4 bytes (step, pitch, velocity, gate), as hub-parts.h holds them.
 *   Version 1 (before Track 2 had a part) has 12 records, Tracks 3-8; it still loads.
 *   Optional flag bit 2 extends every note in v2 with one byte of Scan:
 *   0 inherits the lane patch, 1..128 locks Scan at 0..127. Unlocked-only
 *   saves keep the old four-byte records exactly; flag readers reject unknown flags.
 *   Optional flag bit 4 adds a separate Track 2 Bass record after the 14
 *   Verse/Fill records, before layout/rack. Older v2 readers reject the
 *   unknown flag instead of mistaking the Bass take for WTS.
 *   Optional flag bit 6 adds the Buddy Play part (hub-parts.h HP_BUDDY, #1280) as one more
 *   record after the Bass record when there is one, else after the 14: the same bars, count
 *   and notes, whose pitches are Buddy Play's (5..103, never a Scan lock). Older readers
 *   reject the unknown flag.
 *   With flags bit 1, Buddy Grid's saved kit layout follows: 8 pad positions and the shape
 *   (hub-layout.h). SAVE on the Finger Drums page writes the file too, to keep the layout.
 *   With flags bit 3, the rack follows (after the layout when bit 1 is set too): 8 entries of
 *   11 bytes, an engine kind and its patch, for Track 2's Bass (kind 4 while Track 2 plays it,
 *   else 0), Track 2's WTS, then Tracks 3-8 (kinds as track_kind, 0 empty). The patch is the
 *   kind's own fields, the rest 0: WTS scan, chorus, tone; Bass its 10 fields; Chord and FM
 *   their 4; Organ registration and speed. WTS/Chord/FM/Organ use the last previously-zero
 *   patch byte for local ARP mode (0..3, old saves load Off; older firmware ignores it).
 *   The empty physical Track 8 entry may carry marker 8 in byte 9 and hosted
 *   Formant ARP order in byte 10; the kind stays 0, never a local assignment.
 *   Drum Kit and Resample none (a Resample take has
 *   its own SAVE). Every save writes the rack; loading a file with it sets the project's rack.
 *   Optional v2 flag bit 5 appends six 8-byte assigned-Resample references
 *   after the rack: slot+1 (0 absent), exact saved size LE24, WAV CRC LE32.
 *   A successful WAV readback creates the reference; explicit parts SAVE
 *   persists it, and only a confirmed project recalls those bytes. Older
 *   firmware refuses this new flag; back up packs before downgrading.
 * A full rack can pass 8 KB, so the write is the file service's multi-block order, as
 * resample-card-save.h writes a take: header with the size, 8 KB blocks each acknowledged,
 * the CRC, then the name.
 *
 * Each project keeps at most two such files, "CB Parts PP-GGGG.wav" (project PP from 01,
 * generation GGGG). Before overwriting either file, SAVE reads and verifies the other
 * without touching the edited parts. Keep the last Knobs-paired generation when
 * present, otherwise prefer the newest readable one. Loading reads the newest,
 * and the other if it fails.
 *
 * Explicit SAVE freezes rack/layout/references before file lookup; knob edits after
 *   the request stay live but need a new SAVE. The snapshot uses one temporary page.
 * A rename ACK alone never confirms SAVE: list the new generation in its exact
 * slot, then read the whole WAV and compare the original length and write CRC.
 * SAVE on the FM-1 (a Tracks 2-8 engine page or its roll) writes; nothing writes on its own.
 * When the Rhythm loads a project (its Program Change), the parts in RAM are cleared, since
 * they belonged to the old project, and the new project's file is read when a Tracks 2-8
 * slot is first brought to the front in Buddy Grid with the transport stopped (opening a file
 * session can stop the Rhythm's transport). With no confirmed
 * project nothing is saved or loaded.
 *
 * Memory: the save and load state lives in a page leased from the Resample pool while a job
 * runs, like the parts; the only static RAM is the page index. Pool pages are 2-byte
 * aligned, so the state holds no 32-bit fields.
 */
#define HPF_FRAMES 2400u
#define HPF_BLOCK 8192u
#define HPF_NONE 255u
#define HPF_RECORDS (2u*HP_PARTS)
#define HPF_RACK_ENTRY 11u
#define HPF_RACK (8u*HPF_RACK_ENTRY)
#define HPF_SCAN 4u
#define HPF_BASS 16u
#define HPF_TAKES 32u
#define HPF_BUDDY 64u
#define HPF_REFS (6u*TAKE_REF_BYTES)
#define HPF_FLAGS 0x7fu          /* bit 0 Fill, bit 1 kit layout, bit 2 Scan, bit 3 rack, bit 4 Bass, bit 5 takes, bit 6 Buddy Play */
enum { HPF_IDLE, HPF_LOAD_SETTINGS, HPF_LOAD_LIST, HPF_READING, HPF_SAVE_SETTINGS, HPF_SAVE_LIST,
       HPF_VERIFY, HPF_PAIR_CHECK, HPF_REF_SCAN, HPF_TAKE_CHECK, HPF_WRITE_SETTINGS, HPF_ALLOC_LIST, HPF_ROTATE_LIST, HPF_BEGIN, HPF_HEADER, HPF_STREAM, HPF_BLOCK_ACK, HPF_CRC, HPF_NAME,
       HPF_CONFIRM_SETTINGS, HPF_CONFIRM_LIST, HPF_CONFIRM_READ, HPF_FINAL_SETTINGS };
struct hpf_state {
    uint8_t phase, slot[2], tried, target, block, glen, gi, grp[7], keep;
    uint8_t load_pending, flags, pack, project, defer_notice, take_check;
    uint8_t listed;      /* this project's parts files in the last listing, all of them (slot[] keeps two) */
    uint8_t rd_rec, rd_hdr, rd_bad, rd_nb, rd_note[5], rd_flags, rd_parts, rd_bars, rd_layout[9], rd_rk, rd_rack[HPF_RACK], rd_ref_n, rd_refs[HPF_REFS]; /* rd_parts: records per section */
    uint16_t gen[2], newgen, readgen, size, pos, block_len, wire, wire_len, crc_lo, crc_hi;
    uint16_t rd_size, rd_left, rd_count;
    uint16_t cur_rec, cur_note, cur_sub, notes;   /* the write's cursor through the records */
    uint16_t save_page;  /* separate lease: verification reuses rd_rack/rd_refs */
};
_Static_assert(sizeof(struct hpf_state) <= TRACK_BLOCK * 2, "the parts file state fits one pool page");
/* The standalone writer can run without a Buddy Play selection. Its own
   listing and read determine which Parts archive a Knobs commit protects.
   Scratch lives with the frozen SAVE and never replaces live preset rows. */
struct hpf_knob_header {
    uint8_t chunk[4],size[4],magic[4],version,rows,gen[2];
    uint8_t paired,slot,parts_gen[2],parts_size[4],parts_crc[4];
};
_Static_assert(sizeof(struct hpf_knob_header)==16+KS_PAIR,"CBK1 v2 header");
struct hpf_pair {
    uint16_t gen[2];
    uint8_t slot[2],count,which,bad,paired;
    uint8_t rows,dir_crc[4],again_crc[4];
    struct hpf_knob_header header;
};
struct hpf_snapshot {
    struct hpf_pair pair;
    uint8_t rack[HPF_RACK], layout[9], refs[HPF_REFS];
};
_Static_assert(sizeof(struct hpf_snapshot)<=TRACK_BLOCK*2,"SAVE snapshot fits one leased page");
static uint16_t hpf_page = HP_NONE;
static int so_open_wants_recall(void);   /* song-open.h */
static void so_open_poll(void);
static void so_open_loaded(unsigned parts);
static int so_open_wants_previous(void);
static void so_open_no_previous(int tied);
/* The same direct file service also carries an explicitly staged Save As
   copy. Keep its independent state and buffer implementation below. */
static int sc_active(void);
static int sc_armed(void);
static void sc_name(unsigned id,const uint8_t *s,unsigned len);
static void sc_list_reset(void);
static void sc_list_done(void);
static unsigned sc_read_slot(void);
static int sc_read_size_valid(uint32_t size);
static void sc_read_byte(unsigned pos,uint8_t b);
static int sc_read_done(void);
static uint8_t sc_stream_byte(unsigned pos);
static int sc_copy_knobs(void);
static int sc_copy_title(void);
static void sc_settings_done(void);
static void sc_named(void);
static void sc_fail(void);
static void sc_cancel(void);
static void sc_reset(void);
static void sc_started_write(void);
static int sc_poll_guard(void);

static int hub_layout_in_front(void);
static int hub_layout_have(void);                    /* hub-layout.h: the saved kit layout */
static unsigned hub_layout_byte(unsigned i);
static void hub_layout_loaded(const uint8_t *l);
static void hub_layout_project(void);


/* ---- the rack (flags bit 3) ---- */
static int hpf_arp_kind(unsigned kind){return kind==2 || (kind>=5 && kind<=7);}
static unsigned hpf_rack_byte(unsigned i){
    unsigned e=i/HPF_RACK_ENTRY,k=i%HPF_RACK_ENTRY;
    uint8_t v[HPF_RACK_ENTRY]={0};
    if(e==0){
        v[0]=track_two_bass_armed?4:0;
        bass_fields(&bass_lane[BASS_TRACK_TWO_SLOT].patch,v+1);
    }else{
        unsigned kind=e==1?2u:track_kind[e-2];
        const struct track_wts_patch *w=&track_wts_patch[e-1];
        v[0]=(uint8_t)(kind<=7?kind:0);
        if(v[0]==2){v[1]=(uint8_t)w->scan;v[2]=(uint8_t)w->chorus;v[3]=(uint8_t)w->tone;}
        else if(v[0]==4)bass_fields(&bass_lane[e-2].patch,v+1);
        else if(v[0]==5){const struct chord_patch *c=&chord_lane[e-2].patch;v[1]=c->quality;v[2]=c->voicing;v[3]=c->strum;v[4]=c->tone;}
        else if(v[0]==6){const struct fm_patch *m=&fm_lane[e-2].patch;v[1]=m->ratio;v[2]=m->depth;v[3]=m->feedback;v[4]=m->decay;}
        else if(v[0]==7){v[1]=organ_registration[e-2];v[2]=organ_speed[e-2];}
        if(hpf_arp_kind(kind))v[10]=(uint8_t)synth_arp_mode(e,kind);
        if(e==7 && !kind && hf_arp_owner()){v[9]=8;v[10]=(uint8_t)synth_arp_mode(7,8);}
    }
    return v[k];
}
/* Test probe "hub_rack_N": byte N of the rack as SAVE would write it. */
static int hpf_rack_probe(const char *what){
    unsigned n=0;const char *c=what;
    for(;*c>='0' && *c<='9';c++)n=n*10u+(unsigned)(*c-'0');
    return c!=what && !*c && n<HPF_RACK?(int)hpf_rack_byte(n):-1;
}
static int hpf_refs_valid(const struct hpf_state *f){
    if(!(f->rd_flags&HPF_TAKES))return 1;
    if(!(f->rd_flags&8u) || f->rd_ref_n!=HPF_REFS)return 0;
    for(unsigned i=0;i<6;i++){
        const uint8_t *r=f->rd_refs+i*TAKE_REF_BYTES;
        if(!r[0]){for(unsigned k=1;k<TAKE_REF_BYTES;k++)if(r[k])return 0;continue;}
        unsigned size=r[1]|(unsigned)r[2]<<8|(unsigned)r[3]<<16;
        if(r[0]>128 || size<46 || size>44u+2u*(CB_FRAMES*320u/147u) ||
           (size&1u) || f->rd_rack[(i+2)*HPF_RACK_ENTRY]!=3)return 0;
    }
    return 1;
}
static int hpf_rack_valid(const uint8_t *r){
    for(unsigned i=0;i<HPF_RACK;i++)if(r[i]>127)return 0;
    if(r[0]!=0 && r[0]!=4)return 0;
    if(r[HPF_RACK_ENTRY]!=2)return 0;
    for(unsigned e=1;e<8;e++){
        const uint8_t *v=r+e*HPF_RACK_ENTRY;
        if(v[0]>7 || (hpf_arp_kind(v[0]) && v[10]>3))return 0;
        if(e==7 && !v[0] && v[9]==8 && v[10]>3)return 0;
    }
    return 1;
}
static void hpf_wts_load(unsigned i,const uint8_t *v){
    if(v[1]<=3)track_wts_patch[i]=(struct track_wts_patch){v[0],v[1],v[2]};
}
static void hpf_rack_loaded(const uint8_t *r){
    hub_release();
    for(unsigned slot=2;slot<8;slot++){
        const uint8_t *v=r+slot*HPF_RACK_ENTRY;unsigned kind=v[0],i=slot-2;
        if(slot==7 && !hub_track8_samples())kind=0;
        if(track_kind[i]!=kind)cb_assign_track(slot,kind);
        if(kind==2)hpf_wts_load(slot-1,v+1);
        else if(kind==4)bass_load(i,v+1,BASS_FIELDS);
        else if(kind==5)chord_lane[i].patch=(struct chord_patch){v[1],v[2],v[3],v[4]};
        else if(kind==6)fm_lane[i].patch=(struct fm_patch){v[1],v[2],v[3],v[4]};
        else if(kind==7 && v[1]<4)organ_settings(i,v[1],v[2]);
        if(hpf_arp_kind(kind)){
            /* Restore the mode, not a held chord or its clock phase. */
            synth_arp_reset(&synth_arps[slot-1]);synth_arp_set(slot,kind,v[10]);
        }
    }
    const uint8_t *hosted=r+7*HPF_RACK_ENTRY;
    hf_arp_recall(!hosted[0] && hosted[9]==8?hosted[10]:0);
    hpf_wts_load(0,r+HPF_RACK_ENTRY+1);
    synth_arp_reset(&synth_arps[0]);synth_arp_set(1,2,r[HPF_RACK_ENTRY+10]);
    bass_load(BASS_TRACK_TWO_SLOT,r+1,BASS_FIELDS);   /* the lane keeps its patch while WTS plays */
    if(r[0]==4 && !track_two_bass_armed){
        track_two_blocked_keys|=cb_held;cb_park_primary_wts();
        track_two_bass_session=plat_usb_session();track_two_bass_armed=1;
    }else if(r[0]!=4)track_two_bass_clear();
    if(hub_kind(hub_focus) && cb_page==CB_SLOT && cb_slot_number==hub_focus)cb_focus_slot(hub_focus,track_kind[hub_focus-2]);
    cb_dirty=1;
}

/* Confirmed project boundary: absent/legacy/unreadable parts cannot inherit
   the old project's engine choices or the hidden patches behind them. */
static void hpf_rack_forget(void){
    hub_release();
    track_two_bass_clear();
    synth_arp_reset(&synth_arps[0]);
    t2_pick_close();
    track_wts_patch[0]=(struct track_wts_patch){32,1,70};
    bass_load(BASS_TRACK_TWO_SLOT,(const uint8_t[]){62,38,0,0},4);
    for(unsigned i=0;i<6;i++){
        if(track_kind[i])cb_assign_track(i+2,0);
        track_wts_patch[i+1]=(struct track_wts_patch){32,1,70};
        bass_load(i,(const uint8_t[]){62,38,0,0},4);
        chord_lane[i].patch=(struct chord_patch){0,0,0,90};
        fm_lane[i].patch=(struct fm_patch){1,64,0,48};
        organ_settings(i,1,0);
    }
    if(hub_focus>=2 && hub_focus<=7 && cb_slot_number==hub_focus && cb_page!=CB_KIT &&
       !(hub_focus==7 && hub_formant_owns()))hub_open(hub_focus);   /* the Rhythm's Formant keeps its page */
    cb_dirty=1;
}

static struct hpf_state *hpf(int make){
    if(hpf_page==HP_NONE){
        if(!make || (hpf_page=hp_lease())==HP_NONE)return 0;
        memset(track_pcm[hpf_page],0,sizeof track_pcm[0]);
        struct hpf_state *f=(struct hpf_state *)track_pcm[hpf_page];
        f->slot[0]=f->slot[1]=HPF_NONE;f->save_page=HP_NONE;
    }
    return (struct hpf_state *)track_pcm[hpf_page];
}
static struct hpf_snapshot *hpf_snapshot(struct hpf_state *f){
    return f->save_page==HP_NONE?0:(struct hpf_snapshot *)track_pcm[f->save_page];
}
static void hpf_drop_snapshot(struct hpf_state *f){
    hp_give(f->save_page);f->save_page=HP_NONE;
}
/* Done with the job: give the state page back, unless a load still waits. */
static void hpf_release(void){
    prg_release(PRG_PARTS);
    struct hpf_state *f=hpf(0);
    if(!f)return;
    hpf_drop_snapshot(f);
    if(f->load_pending)return;
    hp_give(hpf_page);hpf_page=HP_NONE;
}
static int hpf_phase(void){struct hpf_state *f=hpf(0);return f?f->phase:-1;}
static int hpf_busy(void){struct hpf_state *f=hpf(0);return f && f->phase>=HPF_SAVE_SETTINGS;}
static int hpf_same_project(struct hpf_state *f){
    return direct.have_pack && direct.known_project && f->pack==direct.pack && f->project==direct.project;
}
static void hpf_digits(uint8_t *o,uint32_t v){cb_encode_u32_nibbles(o,v);}
static int hpf_newer(unsigned a,unsigned b){unsigned d=(a+9999u-b)%9999u;return d && d<5000u;}

/* r 0..6 Verse Tracks 2-8, 7..13 Fill, 14 optional Track 2 Bass, 15 optional Buddy Play. */
#define HPF_BUDDY_REC (HPF_RECORDS+1u)
static uint8_t hpf_buddy_recall;   /* REC on the Buddy Play page asked for this project's parts to be read */
/* Records in a file with these flags, and the r of the i-th one (Buddy Play's follows the Bass
   record, or the 14 when there is none). */
static unsigned hpf_records(unsigned flags){return HPF_RECORDS+!!(flags&HPF_BASS)+!!(flags&HPF_BUDDY);}
static unsigned hpf_rec_id(unsigned flags,unsigned i){return i<HPF_RECORDS || (flags&HPF_BASS)?i:i+1u;}
static struct hp_part *hpf_part(struct hp_dir *d,unsigned r){
    if(r==HPF_BUDDY_REC)return hp_buddy(0);
    if(r==HPF_RECORDS)return hp_bass(d,0);
    unsigned fill=r>=HP_PARTS,i=r%HP_PARTS;
    if(fill==d->live)return &d->parts[i];
    return d->other_page==HP_NONE?0:(struct hp_part *)track_pcm[d->other_page]+i;
}

static uint8_t hpf_knobs_listed;   /* the last Parts load listing showed a knob file */
/* ---- listing: "NN_CB Parts PP-GGGG.wav" for the loaded project ---- */
static void hpf_name(unsigned id,const uint8_t *s,unsigned len){
    if(sc_active()){sc_name(id,s,len);return;}
    struct hpf_state *f=hpf(0);
    if(!f || !direct.known_project || id>=128)return;
    unsigned confirming=f->phase==HPF_CONFIRM_LIST;
    if(confirming && id==f->target){
        if(f->tried==2)return;
        f->tried=2;   /* a target row must positively match the new name */
    }
    if(f->phase==HPF_SAVE_LIST || f->phase==HPF_ROTATE_LIST){
        struct hpf_pair *p=&hpf_snapshot(f)->pair;
        /* The direct reader counts only distinct PCM slot IDs. A second
           row for one ID could otherwise alias the backup and target. */
        if(++p->rows!=direct.row_count){p->bad=1;return;}
        uint8_t *crc=f->phase==HPF_ROTATE_LIST?p->again_crc:p->dir_crc;
        prg_crc_byte(crc,id);prg_crc_byte(crc,len);
        for(unsigned j=0;j<len;j++)prg_crc_byte(crc,s[j]);
        if(f->phase==HPF_ROTATE_LIST)return;
        unsigned gen=ks_name_gen(s,len,f->project+1u);
        if(gen){
            if(p->count>=2 || (p->count && gen==p->gen[0])){p->bad=1;return;}
            unsigned i=p->count++;
            if(i && ks_newer(gen,p->gen[0])){
                p->gen[1]=p->gen[0];p->slot[1]=p->slot[0];i=0;
            }
            p->gen[i]=(uint16_t)gen;p->slot[i]=(uint8_t)id;
            return;
        }
    }
    /* A joined SAVE counts the knob file's listed generations from this
       same fresh listing, to size its slot preflight (#1014). */
    if(!confirming && bs_join_state==BS_PARTS && bs_knob_files<2 && ks_name_gen(s,len,f->project+1u))bs_knob_files++;
    /* A load notes whether this project has a knob file, so Open can say
       the knobs went unchecked when no Buddy Play route loaded them. */
    if(f->phase==HPF_LOAD_LIST && ks_name_gen(s,len,f->project+1u))hpf_knobs_listed=1;
    unsigned i=0;
    while(i<len && s[i]>='0' && s[i]<='9')i++;
    if(i && i<len && s[i]=='_'){
        if(confirming){
            unsigned slot=0;
            if(i>3)return;
            for(unsigned j=0;j<i;j++)slot=10u*slot+s[j]-'0';
            if(slot!=id)return;
        }
        i++;
    }else i=0;
    while(len>i && !s[len-1])len--;
    static const char want[]="cb parts ";
    if(len-i!=20)return;
    for(unsigned j=0;j<9;j++)if((s[i+j]|32)!=(unsigned)want[j])return;
    const uint8_t *p=s+i+9;
    unsigned num[2]={0,0};
    for(unsigned j=0;j<7;j++){
        if(j==2){if(p[j]!='-')return;continue;}
        if(p[j]<'0' || p[j]>'9')return;
        num[j>2]=num[j>2]*10u+(p[j]-'0');
    }
    if(p[7]!='.' || (p[8]|32)!='w' || (p[9]|32)!='a' || (p[10]|32)!='v')return;
    if(num[0]!=direct.project+1u || !num[1])return;
    if(confirming){
        if(num[1]==f->newgen)f->tried=id==f->target?1:2;
        return;
    }
    if(f->listed<255)f->listed++;
    if(f->slot[0]==HPF_NONE || hpf_newer(num[1],f->gen[0])){
        f->slot[1]=f->slot[0];f->gen[1]=f->gen[0];
        f->slot[0]=(uint8_t)id;f->gen[0]=(uint16_t)num[1];
    }else if(f->slot[1]==HPF_NONE || hpf_newer(num[1],f->gen[1])){
        f->slot[1]=(uint8_t)id;f->gen[1]=(uint16_t)num[1];
    }
}
static void hpf_list_reset(void){
    if(sc_active()){sc_list_reset();return;}
    struct hpf_state *f=hpf(0);
    if(f){
        if(f->phase==HPF_ROTATE_LIST)return;   /* keep the verified slots */
        if(f->phase==HPF_CONFIRM_LIST)f->tried=0;
        else{f->slot[0]=f->slot[1]=HPF_NONE;f->gen[0]=f->gen[1]=0;f->listed=0;bs_knob_files=0;hpf_knobs_listed=0;}
    }
}
static const uint8_t *hpf_check_ref(struct hpf_state *f){
    struct hpf_snapshot *snap=f?hpf_snapshot(f):0;
    return snap && f->phase==HPF_TAKE_CHECK && f->take_check<6?
        snap->refs+f->take_check*TAKE_REF_BYTES:0;
}
static unsigned hpf_read_slot(void){
    if(sc_active())return sc_read_slot();
    struct hpf_state *f=hpf(0);
    if(f && f->phase==HPF_PAIR_CHECK){
        const struct hpf_pair *p=&hpf_snapshot(f)->pair;
        return p->slot[p->which];
    }
    const uint8_t *r=hpf_check_ref(f);
    return r?r[0]-1u:f?(f->phase==HPF_CONFIRM_READ?f->target:f->slot[f->tried]):0;
}
static int hpf_read_size_valid(uint32_t size){
    if(sc_active())return sc_read_size_valid(size);
    const uint8_t *r=hpf_check_ref(hpf(0));
    if(!r)return size>=44 && size<=65535u;
    unsigned expected=r[1]|(unsigned)r[2]<<8|(unsigned)r[3]<<16;
    return r[0] && r[0]<=128 && size==expected && size>=46 &&
        !(size&1u) && size<=44u+2u*(CB_FRAMES*320u/147u);
}

/* ---- load ---- */
static int hpf_recall_reading(void){
    struct hpf_state *f=hpf(0);
    return f && f->phase==HPF_READING && direct.job==DR_PART_READ;
}
/* A normal recall may be waiting, listing, or streaming unverified data.
   Close only its read session; discard partial parts and start from fresh
   settings/listing after the transport is known stopped. */
static void hpf_pause_recall(struct hpf_state *f){
    if(hpf_recall_reading())hp_clear();
    if(direct.job>=DR_PART_SETTINGS && direct.job<=DR_PART_READ)direct_end();
    f->phase=HPF_IDLE;f->load_pending=1;f->defer_notice=1;
    direct.quiet=plat_ms()+250;
    direct_status("Stop the Rhythm to load parts");
    if(cb_page==CB_ROLL && hp_plays(hub_focus))hp_show(hub_focus,127);
}
/* A local Play can arrange the file END before it sends any Start.
   Recall is automatic and can safely be deferred; an explicit SAVE,
   including backup verification and a queued SAVE, must not be cancelled
   by Play. A declined Play never becomes an automatic Start. */
static int hpf_prepare_play(void){
    struct hpf_state *f=hpf(0);
    if(!f)return 1;
    if(f->phase>=HPF_SAVE_SETTINGS){
        direct_status("Finish parts SAVE first");return 0;
    }
    if(f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING)hpf_pause_recall(f);
    return 1;
}
/* Called before the part sequencer interprets Start/clock. A partial
   decoded part must not sound even on the first pulse of a running beat. */
static void hpf_clock_gate(void){
    struct hpf_state *f=hpf(0);
    if(f && f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING && lib_playing())hpf_pause_recall(f);
}
/* Drawing/recording before deferred recall is a deliberate local edit.
   Keep it rather than surprise the player with a later automatic replace. */
static void hpf_cancel_deferred_recall(void){
    struct hpf_state *f=hpf(0);
    if(!f || f->phase>=HPF_SAVE_SETTINGS || hpf_recall_reading() || (!f->load_pending && f->phase==HPF_IDLE))return;
    if(direct.job>=DR_PART_SETTINGS && direct.job<=DR_PART_READ){direct_end();direct.quiet=plat_ms()+250;}
    f->load_pending=0;f->phase=HPF_IDLE;hpf_release();
    direct_status("Parts recall cancelled - keeping edit");
}
/* FM-1 REC on the Buddy Play page before this project's parts were read (08blunt.mod never
   brings a Tracks 2-8 slot to the front, which is what starts the read): recording now would
   cancel the read and a later SAVE would drop the saved synth parts. Read them first; 1 when
   REC must wait for that. */
static int hpf_buddy_recall_first(void){
    struct hpf_state *f=hpf(0);
    if(!f || !direct.known_project || (!f->load_pending && (f->phase<HPF_LOAD_SETTINGS || f->phase>HPF_READING)))return 0;
    if(f->phase>=HPF_SAVE_SETTINGS)return 0;
    hpf_buddy_recall=1;
    direct_status(lib_playing()?"Stop the Rhythm to load parts":"Loading saved parts - REC again");
    return 1;
}
/* The Rhythm loaded a project: the parts in RAM were the old project's. */
static void hpf_project(void){
    hpf_buddy_recall=0;
    if(prg_owner()==PRG_PARTS){
        if(prg_job() || (direct.job>=DR_PART_SETTINGS && direct.job<=DR_PART_WRITE))direct_end();
        direct.quiet=plat_ms()+250;
        struct hpf_state *old=hpf(0);if(old)old->load_pending=0;
        hpf_release();direct_status("Project changed - parts not saved");
    }
    if(direct.job==DR_PART_WRITE)direct_fail("Project changed - parts not saved");
    hp_clear();hpf_rack_forget();hub_layout_project();
    struct hpf_state *f=hpf(1);
    if(!f)return;
    if(f->load_pending==3){f->phase=HPF_IDLE;direct_status("Project changed - parts not saved");}
    if(f->phase<HPF_SAVE_SETTINGS || f->phase==HPF_VERIFY)f->phase=HPF_IDLE;
    if(f->phase==HPF_IDLE)hpf_drop_snapshot(f);
    f->load_pending=1;f->defer_notice=0;
}
static void hpf_start_read(struct hpf_state *f,unsigned which){
    if(f->phase!=HPF_VERIFY && lib_playing()){hpf_pause_recall(f);return;}
    f->tried=(uint8_t)which;f->rd_rec=0;f->rd_hdr=0;f->rd_bad=0;f->rd_nb=0;f->rd_size=0;f->rd_left=0;f->rd_flags=0;f->rd_parts=0;f->rd_rk=0;f->rd_ref_n=0;
    if(f->phase!=HPF_VERIFY){hp_clear();f->phase=HPF_READING;}
    direct_begin(DR_PART_READ);
}
/* HPF_VERIFY parses the same records without touching live notes or rack.
 * Song inspection may supply its own zeroed, leased verification state. */
static void hpf_parse_byte(struct hpf_state *f,unsigned pos,uint8_t b){
    if(!f || f->rd_bad || f->phase==HPF_CONFIRM_READ || f->phase==HPF_TAKE_CHECK)return;
    if(pos>=36 && pos<40){if(b!=(uint8_t)"cbpt"[pos-36])f->rd_bad=1;return;}
    if(pos>=40 && pos<44){
        if(pos==40)f->rd_size=0;
        if(pos>=42){if(b)f->rd_bad=1;return;}            /* well under 64 KB */
        f->rd_size|=(uint16_t)(b<<(8*(pos-40)));return;
    }
    if(pos<44 || pos>=44u+f->rd_size)return;
    unsigned p=pos-44;
    if(p<4){if(b!=(uint8_t)"CBP1"[p])f->rd_bad=1;return;}
    if(p==4){if(b!=1 && b!=2)f->rd_bad=1;f->rd_parts=(uint8_t)(b==1?HP_PARTS-1:HP_PARTS);return;}
    if(p==5){f->rd_flags=b;if(b&~HPF_FLAGS || ((b&(HPF_SCAN|HPF_BASS|HPF_TAKES|HPF_BUDDY)) && f->rd_parts!=HP_PARTS))f->rd_bad=1;return;}   /* bit 1: kit layout, bit 3: rack */
    if(p==6){f->readgen=b;return;}
    if(p==7){f->readgen|=(uint16_t)(b<<8);return;}
    unsigned records=2u*f->rd_parts+!!(f->rd_flags&HPF_BASS)+!!(f->rd_flags&HPF_BUDDY);
    if(f->rd_rec>=records && (f->rd_flags&2u) && f->rd_hdr<9){f->rd_layout[f->rd_hdr++]=b;return;}
    if(f->rd_rec>=records && (f->rd_flags&8u) && f->rd_rk<HPF_RACK){f->rd_rack[f->rd_rk++]=b;return;}
    if(f->rd_rec>=records && (f->rd_flags&HPF_TAKES) && f->rd_ref_n<HPF_REFS){f->rd_refs[f->rd_ref_n++]=b;return;}
    if(f->rd_rec>=records){f->rd_bad=1;return;}
    int verify=f->phase==HPF_VERIFY;
    struct hp_dir *d=verify?0:hp_table(1);
    if(!verify && !d){f->rd_bad=1;return;}
    /* The record as this build numbers it: v1 omits Track 2 in both sections. */
    unsigned r=f->rd_parts==HP_PARTS?hpf_rec_id(f->rd_flags,f->rd_rec):f->rd_rec/f->rd_parts*HP_PARTS+f->rd_rec%f->rd_parts+1u;
    if(!verify && r>=HP_PARTS && r<HPF_RECORDS && (f->rd_flags&1u) && d->other_page==HP_NONE){
        /* the Fill exists: an empty table, filled by the records that follow */
        uint16_t page=hp_lease();
        if(page==HP_NONE){f->rd_bad=1;return;}
        d->other_page=page;
        struct hp_part *o=(struct hp_part *)track_pcm[page];
        memset(o,0,sizeof(struct hp_part)*HP_PARTS);
        for(unsigned i=0;i<HP_PARTS;i++){for(unsigned k=0;k<HP_PAGES;k++)o[i].pages[k]=HP_NONE;o[i].bars=1;}
    }
    struct hp_part *part=verify?0:r==HPF_BUDDY_REC?hp_buddy(1):r==HPF_RECORDS?hp_bass(d,1):r<HP_PARTS?&d->parts[r]:(f->rd_flags&1u) && d->other_page!=HP_NONE?(struct hp_part *)track_pcm[d->other_page]+(r-HP_PARTS):0;
    if(!verify && r>=HPF_RECORDS && !part){f->rd_bad=1;return;}
    if(f->rd_hdr<3){
        if(f->rd_hdr==0){
            if(b<1 || b>HP_MAX_BARS){f->rd_bad=1;return;}
            f->rd_bars=b;
            if(part)part->bars=b;
        }else if(f->rd_hdr==1)f->rd_count=b;
        else f->rd_count|=(uint16_t)(b<<8);
        f->rd_hdr++;
        if(f->rd_hdr==3){
            if(f->rd_count>HP_PAGES*HP_NOTES_PAGE || (r>=HP_PARTS && r<HPF_RECORDS && !(f->rd_flags&1u) && f->rd_count)){f->rd_bad=1;return;}
            f->rd_left=f->rd_count;f->rd_nb=0;
            if(!f->rd_left){f->rd_rec++;f->rd_hdr=0;}
        }
        return;
    }
    f->rd_note[f->rd_nb++]=b;
    if(f->rd_nb<((f->rd_flags&HPF_SCAN)?5u:4u))return;
    f->rd_nb=0;
    struct hp_note n={f->rd_note[0],f->rd_note[1],f->rd_note[2],f->rd_note[3]};
    unsigned scan=(f->rd_flags&HPF_SCAN)?f->rd_note[4]:0;
    const unsigned low=r==HPF_BUDDY_REC?5u:29u;   /* Buddy Play's keyboard reaches two octaves lower */
    if(n.step>=f->rd_bars*16u || n.pitch<low || n.pitch>103 || !n.velocity || scan>128 || (r>=HPF_RECORDS && scan) ||
       (part && (!hp_add(part,n) || !hp_scan_put(part,part->count-1,scan))))f->rd_bad=1;
    if(!--f->rd_left){f->rd_rec++;f->rd_hdr=0;}
}
/* Only the direct reader owns ks_read_hashes. Check even unknown preset
   hashes, as in Buddy Play, without loading or changing any live rows. */
static void hpf_pair_byte(struct hpf_pair *p,unsigned pos,uint8_t b){
    /* The transport CRC covers whatever bytes remain on the card. A
       complete CBK1 record alone cannot prove the WAV survived a cut. */
    if(pos<36){
        uint8_t expected=pos<4?(uint8_t)"RIFF"[pos]:pos<8?ks_le(direct.declared-8u,pos-4):
            pos<16?(uint8_t)"WAVEfmt "[pos-8]:pos<20?ks_le(16,pos-16):ks_fmt[pos-20];
        if(b!=expected)p->bad=1;
        return;
    }
    if(direct.declared<60u+2u*KS_FRAMES){p->bad=1;return;}
    unsigned data=direct.declared-8u-2u*KS_FRAMES;
    if(pos>=data){
        unsigned i=pos-data;
        if(i<8 && b!=(i<4?(uint8_t)"data"[i]:ks_le(2u*KS_FRAMES,i-4)))p->bad=1;
        return;
    }
    if(pos-36<sizeof p->header)((uint8_t *)&p->header)[pos-36]=b;
    unsigned start=44u+ks_head(p->header.version);
    if(pos<start)return;
    unsigned i=(pos-start)/KS_ROW,at=(pos-start)%KS_ROW;
    if(i>=BP_NAMES || i>=p->header.rows)return;
    if(!at)ks_read_hashes[i]=b;
    if(at==1){
        ks_read_hashes[i]|=(uint16_t)b<<8;
        for(unsigned j=0;j<i;j++)if(ks_read_hashes[i]==ks_read_hashes[j])p->bad=1;
    }
}
static void hpf_read_byte(unsigned pos,uint8_t b){
    if(sc_active()){sc_read_byte(pos,b);return;}
    struct hpf_state *f=hpf(0);
    if(f && f->phase==HPF_PAIR_CHECK)hpf_pair_byte(&hpf_snapshot(f)->pair,pos,b);
    else hpf_parse_byte(f,pos,b);
}
static int hpf_archive_valid(const struct hpf_state *f,unsigned size,unsigned generation){
    return !f->rd_bad && f->rd_parts && f->rd_rec==2u*f->rd_parts+!!(f->rd_flags&HPF_BASS)+!!(f->rd_flags&HPF_BUDDY) &&
        f->readgen==generation && (!(f->rd_flags&2u) || f->rd_hdr==9) &&
        (!(f->rd_flags&8u) || (f->rd_rk==HPF_RACK && hpf_rack_valid(f->rd_rack))) &&
        hpf_refs_valid(f) && 44u+f->rd_size<=size;
}
static unsigned hpf_payload_of(unsigned notes,unsigned flags){return 8u+3u*hpf_records(flags)+((flags&HPF_SCAN)?5u:4u)*notes;}
static void hpf_start_write(struct hpf_state *f,unsigned target);
/* Before the first write header a SAVE can be abandoned without changing
   any card sample. Do not fall back to another backup or retry automatically. */
static void hpf_stop_save(void){
    struct hpf_state *f=hpf(0);
    if(f)f->load_pending=0;  /* a queued explicit SAVE must not reopen after Stop */
    if((direct.job>=DR_PART_SETTINGS && direct.job<=DR_PART_WRITE) || (prg_owner()==PRG_PARTS && prg_job()))direct_end();
    direct.quiet=plat_ms()+250;hpf_release();
    direct_status("Stop the Rhythm to save parts");
}
/* The old readable generation is still preserved. A failed verification
   must not claim the newly named generation survived, or retry a write. */
static void hpf_unverified(void){
    struct hpf_state *f=hpf(0);
    if(f){f->load_pending=0;f->phase=HPF_IDLE;}
    direct_end();direct.quiet=plat_ms()+250;hpf_release();
    direct_status("Parts SAVE not verified");cb_dirty=1;
}
static int hpf_confirm_valid(struct hpf_state *f){
    return hpf_same_project(f) && !direct.parts_parked && !lib_playing();
}
static void hpf_take_next(struct hpf_state *f);
static void hpf_verify_start(struct hpf_state *f);
static int hpf_pair_done(struct hpf_state *f){
    struct hpf_pair *p=&hpf_snapshot(f)->pair;
    const struct hpf_knob_header *h=&p->header;
    unsigned size=ks_head(h->version)+KS_ROW*h->rows;
    if(!hpf_confirm_valid(f) || p->bad || direct.declared!=52u+size+(size&1u)+2u*KS_FRAMES ||
       memcmp(h->chunk,"cbks",4) || ks_le32(h->size)!=size || memcmp(h->magic,"CBK1",4) ||
       h->version<1 || h->version>3 || h->rows>BP_NAMES ||
       (h->gen[0]|(unsigned)h->gen[1]<<8)!=p->gen[p->which] ||
       (h->version>=2 && h->paired>(h->version==3?3u:1u)))return 0;
    /* v3 flags: bit 0 paired, bit 1 the saved project's CRC follows the
       12 bytes this header keeps (#1014); only the Parts pairing counts here. */
    p->paired=h->version>=2 && (h->paired&1u);
    /* A newer standalone knob SAVE may have no pair. Check the older
       commit before deciding that normal Parts rotation is safe. */
    if(!p->paired && ++p->which<p->count){direct_begin(DR_PART_READ);return 1;}
    direct_end();hpf_verify_start(f);return 1;
}
static int hpf_read_done(void){
    if(sc_active())return sc_read_done();
    struct hpf_state *f=hpf(0);
    if(f && f->phase==HPF_PAIR_CHECK)return hpf_pair_done(f);
    if(f && f->phase==HPF_TAKE_CHECK){
        const uint8_t *r=hpf_check_ref(f);
        if(!r || !hpf_confirm_valid(f) || !hpf_read_size_valid(direct.declared) ||
           ~direct.crc!=(r[4]|(uint32_t)r[5]<<8|(uint32_t)r[6]<<16|(uint32_t)r[7]<<24)){
            direct_fail("Take differs - parts not saved");return 1;
        }
        f->take_check++;
        hpf_take_next(f);return 1;
    }
    if(f && f->phase==HPF_CONFIRM_READ){
        if(!hpf_confirm_valid(f) || direct.declared!=f->size ||
           direct.crc!=(f->crc_lo|(uint32_t)f->crc_hi<<16)){
            hpf_unverified();return 1;
        }
        ks_parts_seen(f->pack,f->project,f->target,f->newgen,f->size,~(f->crc_lo|(uint32_t)f->crc_hi<<16));
        /* Addressed bytes can remain readable after the active pack changes. */
        f->phase=HPF_FINAL_SETTINGS;
        direct_begin(DR_PART_SETTINGS);return 1;
    }
    struct hp_dir *d=hp_table(0);
    if(!f || !hpf_same_project(f) || direct.parts_parked || !hpf_archive_valid(f,direct.declared,f->gen[f->tried]))return 0;
    if(f->phase==HPF_VERIFY){
        /* The direct reader verified the CRC. Keep this readable generation;
           verification never leases part pages or replaces the edited notes. */
        const struct hpf_pair *p=&hpf_snapshot(f)->pair;
        /* Slot and generation are hints only. A copied pair can move.
           A mismatch tries the other generation through hpf_failed. */
        if(p->paired && (ks_le32(p->header.parts_size)!=direct.declared ||
                         ks_le32(p->header.parts_crc)!=~direct.crc))return 0;
        hpf_start_write(f,f->slot[1u-f->tried]);return 1;
    }
    if(lib_playing()){hpf_pause_recall(f);return 1;}
    if(!d)return 0;
    ks_parts_seen(f->pack,f->project,f->slot[f->tried],f->gen[f->tried],direct.declared,~direct.crc);
    f->phase=HPF_IDLE;
    direct_end();direct.quiet=plat_ms()+250;
    if(f->rd_flags&2u)hub_layout_loaded(f->rd_layout);
    if(f->rd_flags&8u)hpf_rack_loaded(f->rd_rack);
    if(f->rd_flags&HPF_TAKES)for(unsigned i=0;i<6;i++){
        const uint8_t *r=f->rd_refs+i*TAKE_REF_BYTES;
        if(track_kind[i]==3 && r[0] && !track_clips[i].frames){
            memcpy(track_clips[i].ref,r,TAKE_REF_BYTES);
            track_clips[i].ref[3]|=TAKE_REF_PENDING;
        }
    }
    direct_status(hp_total()?"Parts loaded":"No parts in this project");
    so_open_loaded(hp_total()?1:0);
    hpf_release();
    if(hp_plays(hub_focus) && cb_page==CB_ROLL)hp_show(hub_focus,127);
    return 1;
}

/* ---- save ---- */
static const uint8_t hpf_fmt[16]={1,0,1,0,0x80,0xbb,0,0,0,0x77,1,0,2,0,16,0};
static unsigned hpf_tail(struct hpf_state *f){return ((f->flags&2u)?9u:0u)+((f->flags&8u)?HPF_RACK:0u)+((f->flags&HPF_TAKES)?HPF_REFS:0u);}
static unsigned hpf_payload(struct hpf_state *f){return hpf_payload_of(f->notes,f->flags)+hpf_tail(f);}
static unsigned hpf_file_size(struct hpf_state *f){unsigned p=hpf_payload(f);return 44u+p+(p&1u)+8u+2u*HPF_FRAMES;}
static uint8_t hpf_le(uint32_t v,unsigned i){return (uint8_t)(v>>(8*i));}
/* The next payload byte past the 8-byte head, walking the records in order. */
static uint8_t hpf_record_byte(struct hpf_state *f,struct hp_dir *d){
    struct hp_part *part=d && f->cur_rec<hpf_records(f->flags)?hpf_part(d,hpf_rec_id(f->flags,f->cur_rec)):0;
    unsigned count=part?part->count:0,bars=part?part->bars:1;
    uint8_t v;
    if(f->cur_sub<3){
        v=f->cur_sub==0?(uint8_t)bars:hpf_le(count,f->cur_sub-1u);
        f->cur_sub++;
        if(f->cur_sub==3 && !count){f->cur_rec++;f->cur_sub=0;}
        return v;
    }
    struct hp_note n=*hp_at(part,f->cur_note);
    unsigned k=f->cur_sub-3u;
    v=k==0?n.step:k==1?n.pitch:k==2?n.velocity:k==3?n.gate:(uint8_t)hp_scan_get(part,f->cur_note);
    if(++f->cur_sub==((f->flags&HPF_SCAN)?8u:7u)){
        f->cur_sub=3;
        if(++f->cur_note>=count){f->cur_note=0;f->cur_sub=0;f->cur_rec++;}
    }
    return v;
}
static uint8_t hpf_file_byte(struct hpf_state *f,unsigned pos){
    if(sc_active())return sc_stream_byte(pos);
    struct hp_dir *d=hp_table(0);
    unsigned p=hpf_payload(f),total=hpf_file_size(f);
    if(pos<4)return (uint8_t)"RIFF"[pos];
    if(pos<8)return hpf_le(total-8u,pos-4);
    if(pos<16)return (uint8_t)"WAVEfmt "[pos-8];
    if(pos<20)return hpf_le(16,pos-16);
    if(pos<36)return hpf_fmt[pos-20];
    if(pos<40)return (uint8_t)"cbpt"[pos-36];
    if(pos<44)return hpf_le(p,pos-40);
    if(pos<44+p){
        unsigned q=pos-44;
        if(q<4)return (uint8_t)"CBP1"[q];
        if(q==4)return 2;
        if(q==5)return f->flags;
        if(q<8)return hpf_le(f->newgen,q-6);
        if(q>=p-hpf_tail(f)){
            unsigned t=q-(p-hpf_tail(f));
            const struct hpf_snapshot *snap=hpf_snapshot(f);
            if(f->flags&2u){if(t<9)return snap->layout[t];t-=9;}
            if(t<HPF_RACK)return snap->rack[t];
            return snap->refs[t-HPF_RACK];
        }
        return hpf_record_byte(f,d);   /* with no part table (a kit-layout save), empty records */
    }
    pos-=44+p;
    if(p&1u){if(!pos)return 0;pos--;}
    if(pos<4)return (uint8_t)"data"[pos];
    if(pos<8)return hpf_le(2u*HPF_FRAMES,pos-4);
    return 0;
}
static int hpf_send(const uint8_t *body,unsigned len){
    uint8_t msg[48];
    if(len+8u>sizeof msg)return 0;
    memcpy(msg,direct_prefix,7);memcpy(msg+7,body,len);msg[7+len]=247;
    return direct_usb_frame(msg,len+8u);
}
static int hpf_header(struct hpf_state *f){
    uint8_t b[1+8+3+1+8];
    b[0]=1;hpf_digits(b+1,0);b[9]=5;b[10]=f->pack;b[11]=f->target;b[12]=1;
    hpf_digits(b+13,f->size);
    return hpf_send(b,sizeof b);
}
static void hpf_start_block(struct hpf_state *f){
    f->block++;
    unsigned left=f->size-f->pos;
    f->block_len=(uint16_t)(left<HPF_BLOCK?left:HPF_BLOCK);
    f->wire=0;f->wire_len=(uint16_t)(19u+f->block_len+(f->block_len+6u)/7u+1u);
    f->glen=f->gi=0;
    f->phase=HPF_STREAM;
}
/* The next byte of the current block's message: prefix, 02, counter, file, 7-in-8 data, F7. */
static uint8_t hpf_wire_byte(struct hpf_state *f){
    unsigned i=f->wire++;
    if(i<7)return direct_prefix[i];
    if(i==7)return 2;
    if(i<16){uint8_t dg[8];hpf_digits(dg,f->block);return dg[i-8];}
    if(i==16)return 5;
    if(i==17)return f->pack;
    if(i==18)return f->target;
    if(i+1u>=f->wire_len)return 247;
    if(f->gi>f->glen || !f->glen){
        unsigned left=(f->block-1u)*HPF_BLOCK+f->block_len-f->pos;
        f->glen=(uint8_t)(left<7?left:7);f->gi=0;
        uint8_t mask=0;uint32_t crc=f->crc_lo|(uint32_t)f->crc_hi<<16;
        for(unsigned b=0;b<f->glen;b++){
            uint8_t v=hpf_file_byte(f,f->pos++);
            f->grp[b]=v;mask|=(uint8_t)((v>>7)<<b);
            crc=cb_crc32_byte(crc,v);
        }
        f->crc_lo=(uint16_t)crc;f->crc_hi=(uint16_t)(crc>>16);f->gi=1;
        return mask;
    }
    return f->grp[f->gi++ -1u]&127u;
}
static int hpf_crc_msg(struct hpf_state *f){
    uint8_t m[1+8+3+8];
    m[0]=3;hpf_digits(m+1,f->block+1u);m[9]=5;m[10]=f->pack;m[11]=f->target;
    hpf_digits(m+12,~(f->crc_lo|(uint32_t)f->crc_hi<<16));
    return hpf_send(m,sizeof m);
}
static int hpf_rename(struct hpf_state *f){
    /* "TT_CB Parts PP-GGGG.wav" */
    uint8_t m[4+24];
    const char *stem=sc_copy_title()?"_CB Title ":sc_copy_knobs()?"_CB Knobs ":"_CB Parts ";
    unsigned t=f->target,p=f->project+1u,g=f->newgen,o=4;
    m[0]=7;m[1]=5;m[2]=f->pack;m[3]=(uint8_t)t;
    if(t>=100)m[o++]=(uint8_t)('0'+t/100u);
    m[o++]=(uint8_t)('0'+t/10u%10u);m[o++]=(uint8_t)('0'+t%10u);
    for(unsigned i=0;stem[i];i++)m[o++]=(uint8_t)stem[i];
    m[o++]=(uint8_t)('0'+p/10u);m[o++]=(uint8_t)('0'+p%10u);m[o++]='-';
    m[o++]=(uint8_t)('0'+g/1000u);m[o++]=(uint8_t)('0'+g/100u%10u);m[o++]=(uint8_t)('0'+g/10u%10u);m[o++]=(uint8_t)('0'+g%10u);
    m[o++]='.';m[o++]='w';m[o++]='a';m[o++]='v';
    return hpf_send(m,o);
}
/* Freeze the exact request before directory reads or backup validation.
   Live knob edits may continue; the file never samples mutable rack fields.
   Part-note/section edits are already guarded while hpf_busy(). */
static int hpf_capture_snapshot(struct hpf_state *f){
    f->save_page=hp_lease();
    struct hpf_snapshot *snap=hpf_snapshot(f);
    if(!snap)return 0;
    memset(&snap->pair,0,sizeof snap->pair);
    struct hp_dir *d=hp_table(0);
    f->flags=(uint8_t)((d && d->other_page!=HP_NONE?1:0)|(hub_layout_have()?2:0)|8);
    if(d && d->scan_root!=HP_NONE)f->flags|=HPF_SCAN;
    if(d && hp_bass(d,0) && hp_bass(d,0)->count)f->flags|=HPF_BASS;
    if(hp_buddy(0) && hp_buddy(0)->count)f->flags|=HPF_BUDDY;
    for(unsigned i=0;i<HPF_RACK;i++)snap->rack[i]=(uint8_t)hpf_rack_byte(i);
    for(unsigned i=0;i<9;i++)snap->layout[i]=(uint8_t)hub_layout_byte(i);
    memset(snap->refs,0,sizeof snap->refs);
    for(unsigned i=0;i<6;i++)if(track_kind[i]==3 && track_clips[i].ref[0]){
        uint8_t *r=snap->refs+i*TAKE_REF_BYTES;
        memcpy(r,track_clips[i].ref,TAKE_REF_BYTES);r[3]&=127u;
        f->flags|=HPF_TAKES;
    }
    f->notes=0;
    if(d)for(unsigned i=0;i<hpf_records(f->flags);i++){
        struct hp_part *p=hpf_part(d,hpf_rec_id(f->flags,i));if(p)f->notes=(uint16_t)(f->notes+p->count);
    }
    return 1;
}
/* The referenced WAVs are independently checked against the frozen SAVE
   snapshot, without loading them into the working take or borrowing audio RAM.
   Do not open the write until all referenced bytes and a new pack observation
   agree. The directory-selected target survives direct_begin clearing seen[]. */
static void hpf_take_next(struct hpf_state *f){
    struct hpf_snapshot *snap=hpf_snapshot(f);
    if(!snap || !hpf_confirm_valid(f)){
        f->load_pending=0;f->phase=HPF_IDLE;hpf_release();
        direct_fail("Project changed - parts not saved");return;
    }
    while(f->take_check<6 && !snap->refs[f->take_check*TAKE_REF_BYTES])f->take_check++;
    if(f->take_check<6){
        f->phase=HPF_TAKE_CHECK;
        direct_status("Checking saved takes");
        direct_begin(DR_PART_READ);
    }else{
        f->phase=HPF_WRITE_SETTINGS;
        direct_begin(DR_PART_SETTINGS);
    }
}
static void hpf_start_write(struct hpf_state *f,unsigned target){
    if(lib_playing()){hpf_stop_save();return;}
    if(!hpf_snapshot(f)){f->phase=HPF_IDLE;hpf_release();direct_status("Parts snapshot lost");return;}
    f->target=(uint8_t)target;
    f->newgen=(uint16_t)(f->slot[0]==HPF_NONE?1u:f->gen[0]%9999u+1u);
    f->size=(uint16_t)hpf_file_size(f);
    f->cur_rec=f->cur_note=f->cur_sub=0;
    f->take_check=0;
    hpf_take_next(f);
}
/* Rotation verifies one readable generation and writes over the other.
   Normally it keeps the newest; when the last complete knob file names the
   older one (a SAVE interrupted before its knobs), keep that one and write
   over the newer, uncommitted Parts instead (#1014). */
static void hpf_verify_start(struct hpf_state *f){
    struct hpf_pair *p=&hpf_snapshot(f)->pair;
    if(f->slot[0]==f->slot[1] || f->listed!=2 || f->gen[0]==f->gen[1]){
        f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
        direct_status("Ambiguous pair - parts not saved");return;
    }
    /* A joined SAVE reaches here from its reference scan (ALLOC_LIST): it
       checks the card too, rather than trust an in-RAM pin that a changed
       card can leave stale (Pacdot, #1014 8080519937). */
    if(p->count && (f->phase==HPF_SAVE_LIST || f->phase==HPF_ALLOC_LIST)){
        f->phase=HPF_PAIR_CHECK;direct_status("Checking paired parts");
        direct_begin(DR_PART_READ);return;
    }
    f->keep=(uint8_t)(p->paired?p->header.slot==f->slot[1]:
        bs_join_state==BS_PARTS && ks_commit_pins(f->pack,f->project,f->slot[1],f->gen[1]));
    f->phase=HPF_VERIFY;f->tried=f->keep;f->load_pending=2;
    direct.quiet=plat_ms()+250;
}
/* The listing is complete: read the newest (load), or write over the older (save). */
static void hpf_list_done(void){
    if(sc_active()){sc_list_done();return;}
    struct hpf_state *f=hpf(0);
    direct_end();          /* no quiet time before a write: the Rhythm's replies would be dropped */
    if(!f)return;
    if(f->phase==HPF_ROTATE_LIST){
        const struct hpf_pair *p=&hpf_snapshot(f)->pair;
        if(!hpf_confirm_valid(f) || p->bad || memcmp(p->dir_crc,p->again_crc,4)){
            f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
            direct_status("Parts directory changed - save again");return;
        }
        f->phase=HPF_BEGIN;direct_status("Saving parts");
        direct_begin(DR_PART_WRITE);return;
    }
    if(f->phase==HPF_CONFIRM_LIST){
        if(f->tried!=1 || !hpf_confirm_valid(f)){hpf_unverified();return;}
        f->phase=HPF_CONFIRM_READ;
        direct_begin(DR_PART_READ);return;
    }
    if(f->phase==HPF_LOAD_LIST){
        if(!hpf_same_project(f) || direct.parts_parked){
            f->load_pending=0;f->phase=HPF_IDLE;hpf_release();
            direct.quiet=plat_ms()+250;direct_status("Project unknown - reload to recall parts");return;
        }
        if(lib_playing()){hpf_pause_recall(f);return;}
        direct.quiet=plat_ms()+250;
        if(so_open_wants_previous()){   /* Songs Open previous: the older generation, never the newest */
            /* Exactly two saves, whose generations are distinct and strictly ordered (wrap
               included). A tie, a gap past half the range, or a third file (SAVE keeps two)
               proves no single older one, so refuse rather than guess. */
            if(f->slot[1]==HPF_NONE || f->listed!=2 || !hpf_newer(f->gen[0],f->gen[1])){
                f->phase=HPF_IDLE;so_open_no_previous(f->slot[1]!=HPF_NONE);hpf_release();return;
            }
            f->tried=1;f->load_pending=2;return;
        }
        if(f->slot[0]==HPF_NONE){ks_parts_id.valid=0;f->phase=HPF_IDLE;so_open_loaded(2);hpf_release();return;}   /* nothing saved yet */
        f->tried=0;f->load_pending=2;               /* read from hpf_poll */
        return;
    }
    if(f->phase==HPF_ALLOC_LIST){
        struct pack_ref_guard *g=prg();
        const unsigned rotate=bs_parts_rotates;
        if(!g || g->owner!=PRG_PARTS || g->stage!=PRG_SEALED ||
           !hpf_confirm_valid(f) || (f->slot[1]!=HPF_NONE)!=rotate ||
           f->newgen!=(f->slot[0]==HPF_NONE?1u:f->gen[0]%9999u+1u)){
            f->load_pending=0;f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
            direct_status("Parts allocation changed - save again");return;
        }
        /* A joined SAVE whose knob file also needs a new slot reserves both
           from this one scan, or writes nothing (#1014). */
        const unsigned need=!rotate+(bs_join_state==BS_PARTS && bs_knobs_need_slot());
        unsigned safe=0;
        for(unsigned id=0;id<128;id++)safe+=!((direct.seen[id/8]|g->refs[id/8])&(1u<<(id%8)));
        if(bs_join_state==BS_PARTS && safe<need && (safe || rotate)){
            f->load_pending=0;f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
            bp_store_drop_snapshot();
            bs_join_status(BS_REFUSED,need==2?"Need 2 unreferenced slots: nothing saved":
                                              "No unreferenced slot for knobs: nothing saved");return;
        }
        if(bs_join_state==BS_PARTS)bs_proof_keep(g->refs,g->projects,g->dir_crc,g->total,f->pack,f->project);
        if(rotate){
            /* Parts overwrites its own older generation: verify it as usual. */
            prg_release(PRG_PARTS);
            hpf_verify_start(f);return;
        }
        for(unsigned id=0;id<128;id++){
            if((direct.seen[id/8]|g->refs[id/8])&(1u<<(id%8)))continue;
            f->target=(uint8_t)id;
            prg_release(PRG_PARTS);
            f->phase=HPF_BEGIN;direct_status("Saving parts");
            direct_begin(DR_PART_WRITE);return;
        }
        f->load_pending=0;f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
        direct_status("No unreferenced slot: parts not saved");return;
    }
    if(f->phase!=HPF_SAVE_LIST)return;
    if(lib_playing()){hpf_stop_save();return;}
    if(!hpf_same_project(f)){
        f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
        direct_status("Project changed - parts not saved");return;
    }
    /* A duplicate can hide the second generation entirely. Refuse before
       choosing either rotation or a newly allocated slot. */
    if(hpf_snapshot(f)->pair.bad){
        f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
        direct_status("Ambiguous pair - parts not saved");return;
    }
    bs_parts_rotates=f->slot[1]!=HPF_NONE;
    if(bs_parts_rotates && !(bs_join_state==BS_PARTS && bs_knobs_need_slot())){
        hpf_verify_start(f);return;
    }
    if(bs_parts_rotates){
        /* Joined SAVE: Parts rotates, but the knob file needs a new slot.
           Scan once now so a short card refuses before the rotation. */
        f->phase=HPF_REF_SCAN;
        if(prg_start(PRG_PARTS,f->pack))return;
        f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
        direct_status("Track RAM full - parts not saved");return;
    }
    for(unsigned id=0;id<128;id++)if(!(direct.seen[id/8]&(1u<<(id%8)))){
        /* This first directory is only a provisional capacity check. Keep the
         * frozen SAVE, scan all saved native refs, then select from fresh PCM
         * rows after take checks and a new settings observation. */
        f->phase=HPF_REF_SCAN;
        if(prg_start(PRG_PARTS,f->pack))return;
        f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
        direct_status("Track RAM full - parts not saved");return;
    }
    f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
    direct_status("No free slot: parts not saved");
}
static void hpf_settings_done(void){
    if(sc_active()){sc_settings_done();return;}
    struct hpf_state *f=hpf(0);
    if(f && f->phase==HPF_WRITE_SETTINGS){
        if(!hpf_confirm_valid(f)){direct_fail("Project changed - parts not saved");return;}
        if(prg_owner()==PRG_PARTS){f->phase=HPF_ALLOC_LIST;direct_begin(DR_PART_LIST);return;}
        /* Standalone rotation: the target may have changed owners while
           Knobs, Parts and the frozen take references were being read. */
        struct hpf_pair *p=&hpf_snapshot(f)->pair;
        if(p->rows){
            p->rows=0;f->phase=HPF_ROTATE_LIST;direct_begin(DR_PART_LIST);return;
        }
        f->phase=HPF_BEGIN;direct_status("Saving parts");
        direct_begin(DR_PART_WRITE);return;
    }
    if(f && f->phase==HPF_FINAL_SETTINGS){
        if(!hpf_confirm_valid(f)){hpf_unverified();return;}
        direct_end();direct.quiet=plat_ms()+250;hpf_release();
        if(bs_join_state==BS_PARTS || bs_join_state==BS_PARTS_STOPPED)bs_join_parts_done();
        else {direct_status("Parts saved to Rhythm");cb_dirty=1;}
        return;
    }
    if(f && f->phase==HPF_CONFIRM_SETTINGS){
        if(!hpf_confirm_valid(f)){hpf_unverified();return;}
        f->phase=HPF_CONFIRM_LIST;direct_begin(DR_PART_LIST);return;
    }
    if(!f || (f->phase!=HPF_LOAD_SETTINGS && f->phase!=HPF_SAVE_SETTINGS)){direct_end();return;}
    if(f->phase==HPF_SAVE_SETTINGS && lib_playing()){hpf_stop_save();return;}
    if(f->phase==HPF_LOAD_SETTINGS){
        /* The settings reply can reveal a new pack and invalidate the old
           applied slot before this callback. Never open that pack's file
           service until a new applied notice; first discovery is allowed. */
        if(!direct.known_project || direct.parts_parked || f->project!=direct.project){
            direct_fail("Project unknown - reload to recall parts");return;
        }
        if(lib_playing()){hpf_pause_recall(f);return;}
        f->pack=direct.pack;  /* bind the listing and read to this observation */
    }
    if(f->phase==HPF_SAVE_SETTINGS && !hpf_same_project(f)){
        direct_fail("Project changed - parts not saved");return;
    }
    if(!direct.pack){
        f->phase=HPF_IDLE;direct_end();hpf_release();
        direct_status("Load an SD pack on the Rhythm");return;
    }
    f->phase=f->phase==HPF_LOAD_SETTINGS?HPF_LOAD_LIST:HPF_SAVE_LIST;
    direct_begin(DR_PART_LIST);
}
static void hpf_reply(const uint8_t *h,unsigned n){
    struct hpf_state *f=hpf(0);
    if(!f)return;
    if(h[7]==5){direct_fail("Rhythm refused save");return;}
    if(h[7]!=4)return;
    const uint8_t file[3]={5,f->pack,f->target};
    uint8_t want[8];
    unsigned phase=f->phase;
    /* An ACK while the block is still streaming is not forward progress. */
    if(phase==HPF_STREAM)return;
    if(phase==HPF_HEADER || phase==HPF_BLOCK_ACK || phase==HPF_CRC){
        hpf_digits(want,phase==HPF_HEADER?0u:phase==HPF_BLOCK_ACK?f->block:f->block+1u);
        if(n<19 || memcmp(h+8,want,8) || memcmp(h+16,file,3))return;
    }
    /* Complete a packet already streaming to its original destination, but
       never begin another block, CRC or rename after project identity is lost. */
    if(phase!=HPF_NAME && !hpf_same_project(f)){
        direct_fail("Project changed - parts not saved");return;
    }
    direct.deadline=plat_ms()+4000;
    switch(phase){
    case HPF_BEGIN:
        if(lib_playing()){hpf_stop_save();return;}
        if(!hpf_header(f)){direct_fail("USB busy - parts not saved");return;}
        if(sc_active())sc_started_write();
        f->phase=HPF_HEADER;break;
    case HPF_HEADER:
        f->pos=0;f->block=0;f->crc_lo=f->crc_hi=0xffff;hpf_start_block(f);break;
    case HPF_BLOCK_ACK:
        if(f->pos<f->size){hpf_start_block(f);break;}
        if(!hpf_crc_msg(f)){direct_fail("USB busy - parts not saved");return;}
        f->phase=HPF_CRC;break;
    case HPF_CRC:
        if(!hpf_rename(f)){direct_fail("USB busy - parts not saved");return;}
        f->phase=HPF_NAME;break;
    case HPF_NAME:
        if(sc_active()){sc_named();return;}
        f->phase=HPF_CONFIRM_SETTINGS;
        if(!hpf_confirm_valid(f)){hpf_unverified();return;}
        direct_status("Verifying saved parts");cb_dirty=1;
        direct_begin(DR_PART_SETTINGS);
        break;
    default: break;
    }
}
/* Safe at a realtime edge: never streams write data or starts a new job. */
static int hpf_retire_clock_read(void){
    struct hpf_state *f=hpf(0);
    if(!f || !lib_playing())return 0;
    if(sc_active()){sc_cancel();return !sc_active();}
    bs_join_stop_pending();
    if(f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING){hpf_pause_recall(f);return 1;}
    if(f->phase>=HPF_SAVE_SETTINGS && f->phase<=HPF_BEGIN){hpf_stop_save();return 1;}
    if(f->phase>=HPF_CONFIRM_SETTINGS){hpf_unverified();return 1;}
    return 0;
}
static int sb_guide_active(void);
static int sb_title_busy(void);
/* Each frame: stream the current block, or start a load the project change left waiting. */
static void hpf_poll(void){
    so_open_poll();
    struct hpf_state *f=hpf(0);
    if(!f || hpf_retire_clock_read())return;
    if(sc_active() && sc_poll_guard())return;
    if(prg_owner()==PRG_PARTS && (!hpf_confirm_valid(f) || !hpf_snapshot(f))){
        if(prg_job() || (direct.job>=DR_PART_SETTINGS && direct.job<=DR_PART_WRITE))direct_end();
        f->load_pending=0;f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
        direct_status("Project changed - parts not saved");return;
    }
    if(f->phase==HPF_REF_SCAN){
        int state=prg_owner()==PRG_PARTS?prg_tick():-1;
        if(state<0 || (state==0 && direct.job!=DR_IDLE)){
            f->load_pending=0;f->phase=HPF_IDLE;hpf_release();direct.quiet=plat_ms()+250;
            direct_status("Pack references unverified - parts not saved");return;
        }
        if(state==0 && direct.job==DR_IDLE && !direct.quiet && !direct.close_pending)hpf_start_write(f,HPF_NONE);
        return;
    }
    if(direct.job==DR_PART_WRITE && f->phase==HPF_STREAM){
        unsigned before=f->wire;
        while(f->wire<f->wire_len && plat_midi_out_room(TO_USB)){
            unsigned left=f->wire_len-f->wire;
            uint8_t b0=hpf_wire_byte(f);
            uint8_t b1=left>1u?hpf_wire_byte(f):0u;
            uint8_t b2=left>2u?hpf_wire_byte(f):0u;
            plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);
        }
        if(f->wire!=before)direct.deadline=plat_ms()+4000;
        if(f->wire>=f->wire_len)f->phase=HPF_BLOCK_ACK;
        return;
    }
    if(sc_active())return;
    if(f->load_pending==3 && direct.job==DR_IDLE && !direct.quiet){
        f->load_pending=0;     /* explicit SAVE during the reply-drain quiet window */
        if(!hpf_same_project(f)){
            f->phase=HPF_IDLE;hpf_release();direct_status("Project changed - parts not saved");return;
        }
        direct_begin(DR_PART_SETTINGS);return;
    }
    if(f->phase==HPF_VERIFY && f->load_pending==2 && direct.job==DR_IDLE && !direct.quiet){
        f->load_pending=0;
        if(!hpf_same_project(f)){
            f->phase=HPF_IDLE;hpf_release();direct_status("Project changed - parts not saved");return;
        }
        hpf_start_read(f,f->tried);return;
    }
    /* A load waits for a stopped transport, a Tracks 2-8 slot or Kit in front.
       The idle Kit beacon can precede its focus message: let the first waveform
       lookup (or explicit Kit editor) establish the view before reading parts.
       A first Kit visit can have a layout on the card even without one in RAM. */
    /* A guide may see several applied notices before the owner confirms.
       Keep recall pending rather than restore repeatedly behind the guide.
       This is only the deferred live recall path, not a confirmed SAVE. */
    if(!f->load_pending && (f->phase<HPF_LOAD_SETTINGS || f->phase>HPF_READING))hpf_buddy_recall=0;
    if(!f->load_pending || sb_guide_active() || direct.job!=DR_IDLE || direct.quiet || direct.kit_pending || direct.wanted || !direct.known_project ||
       (!so_open_wants_recall() && !hpf_buddy_recall && (hub_focus<1 || hub_focus>7) &&
        !(hub_layout_in_front() && (cb_page==CB_KIT || direct.have_map))))return;
    if(lib_playing()){
        if(!f->defer_notice){f->defer_notice=1;direct_status("Stop the Rhythm to load parts");}
        return;
    }
    f->defer_notice=0;
    if(f->load_pending==2){
        f->load_pending=0;
        if(!hpf_same_project(f) || direct.parts_parked){
            f->phase=HPF_IDLE;hpf_release();direct_status("Project unknown - reload to recall parts");return;
        }
        hpf_start_read(f,f->tried);return;
    }
    f->load_pending=0;
    f->phase=HPF_LOAD_SETTINGS;f->pack=direct.pack;f->project=(uint8_t)direct.project;
    direct_begin(DR_PART_SETTINGS);
}
/* Another job (the kit page's waveform read) ends the card job mid-load: the load starts again
   once the card is free, instead of staying half done (#764). */
static void hpf_job_cut(void){
    struct hpf_state *f=hpf(0);
    if(!f || f->phase<HPF_LOAD_SETTINGS || f->phase>HPF_READING)return;
    if(hpf_recall_reading())hp_clear();
    f->load_pending=1;f->phase=HPF_IDLE;
}
static void hpf_failed(void){
    if(sc_active()){sc_fail();return;}
    struct hpf_state *f=hpf(0);
    if(!f)return;
    if(f->phase==HPF_VERIFY){
        if(hpf_same_project(f) && f->tried==f->keep && f->slot[1]!=HPF_NONE){f->tried=1u-f->keep;f->load_pending=2;return;}
        if(!hpf_same_project(f))direct_status("Project changed - parts not saved");
        else direct_status(hpf_snapshot(f)->pair.paired?"No paired backup: parts not saved":
                                                       "No readable backup: parts not saved");
        f->load_pending=0;
    }
    if(f->phase==HPF_PAIR_CHECK)direct_status("Knobs unverified - parts not saved");
    if(f->phase==HPF_TAKE_CHECK)direct_status("Take unverified - parts not saved");
    if(f->phase>=HPF_CONFIRM_SETTINGS)direct_status("Parts SAVE not verified");
    if(f->phase==HPF_READING){
        hp_clear();
        if(!f->tried && f->slot[1]!=HPF_NONE && direct.known_project){f->tried=1;f->load_pending=2;return;}
        direct_status(so_open_wants_previous()?"Previous version unreadable":"Parts file unreadable");
    }
    f->phase=HPF_IDLE;hpf_release();
}
/* Unplugged: forget the listing; the parts in RAM stay until the next project loads. */
static void hpf_reset(void){prg_release(PRG_PARTS);sc_reset();if(hpf_page!=HP_NONE){hpf_drop_snapshot(hpf(0));hp_give(hpf_page);hpf_page=HP_NONE;}}
/* Explicit SAVE from either face. The Rhythm's module emits its Save/exit
   word after queued edits drain; it saves the whole confirmed Buddy rack,
   not a native Rhythm project. Unlike the FM-1 page button it is independent
   of the FM-1 view, but uses identical project, transport and write guards. */
static int hpf_save_request(int rhythm){
    unsigned slot=cb_slot_number;
    const int kit=cb_page==CB_KIT && hub_layout_have();   /* the kit layout rides in the same file */
    if(!direct.connected)return 0;
    if(sc_armed() || sc_active()){direct_status(sc_copy_title()?"Finish song title first":"Finish Buddy copy first");return 1;}
    if(bs_join_state>=BS_PARTS && bs_join_state<=BS_KNOBS){direct_status("Buddy SAVE in progress");return 1;}
    /* The name editor's SAVE is RAM-only. A Rhythm Save/exit word must not
       start a separate card write behind that modal, or queue a later retry. */
    if(cb_song_owns_input() || sb_title_busy()){direct_status("Finish naming before SAVE");return 1;}
    if(!rhythm && !kit && (slot<1 || slot>7 || !hp_plays(slot)))return 0;
    if(!rhythm && !kit && cb_page!=CB_FORMANT && cb_page!=CB_ROLL && cb_page!=CB_BASS && cb_page!=CB_SYNTH && cb_page!=CB_CHORD && cb_page!=CB_FM && cb_page!=CB_ORGAN)return 0;
    struct hp_dir *d=hp_table(0);
    if(!direct.have_pack || !direct.known_project || direct.parts_parked){direct_status("Reload the Rhythm project to save");return 1;}
    if(hf_ext.ext&HF_EXT_ARP_PENDING){direct_status("Check Track 8 engine before SAVE");return 1;}
    if(cb_record || track_capture || (d && d->rec_state!=HP_IDLE)){direct_status("Finish recording first");return 1;}
    if(lib_playing()){direct_status("Stop the Rhythm to save parts");return 1;}
    if(direct.job!=DR_IDLE || direct.close_pending || hpf_busy() || rs_busy() || rs_picking() || ks_saving() || (hpf(0) && hpf(0)->load_pending)){direct_status("Rhythm busy - try again");return 1;}
    struct hpf_state *f=hpf(1);
    if(!f){direct_status("Track RAM full");return 1;}
    if(!hpf_capture_snapshot(f)){hpf_release();direct_status("Track RAM full - parts not saved");return 1;}
    f->phase=HPF_SAVE_SETTINGS;f->pack=direct.pack;f->project=(uint8_t)direct.project;
    direct_status("Saving parts");
    if(direct.quiet)f->load_pending=3;else direct_begin(DR_PART_SETTINGS);
    return 1;
}

/* A deliberate Songs SAVE is not native SAVE. Require an already loaded
   matching project and known knob rows; never synthesize missing take audio.
   Acquire both snapshots before opening either file writer. */
static void hpf_join_save(unsigned pack,unsigned project){
    if(bs_join_state>=BS_PARTS && bs_join_state<=BS_KNOBS)return;
    if(!direct.connected || !direct.have_pack || !direct.known_project || direct.parts_parked ||
       direct.pack!=pack || direct.project!=project){
        bs_join_status(BS_REFUSED,"Select the active Rhythm project");return;
    }
    if(!ks_same_project() || !ks_rows_observed || bp_sounding() || bp_tails()){
        bs_join_status(BS_REFUSED,"Load Buddy Play presets first");return;
    }
    if(lib_playing() || cb_record || track_capture || (hf_ext.ext&HF_EXT_ARP_PENDING) ||
       direct.job!=DR_IDLE || direct.close_pending || bp_ks.retry || hpf_busy() || rs_busy() || rs_picking() ||
       (hpf(0) && hpf(0)->load_pending)){
        bs_join_status(BS_REFUSED,"Stop and finish recall first");return;
    }
    struct hp_dir *d=hp_table(0);
    if(d && d->rec_state!=HP_IDLE){bs_join_status(BS_REFUSED,"Finish recording first");return;}
    for(unsigned i=0;i<6;i++)if(track_kind[i]==3 &&
        ((track_clips[i].frames && !track_clips[i].ref[0]) || (track_clips[i].ref[3]&TAKE_REF_PENDING))){
        bs_join_status(BS_REFUSED,"Save assigned takes first");return;
    }
    if(!ks_capture_snapshot()){bs_join_status(BS_REFUSED,"Not enough track RAM");return;}
    struct hpf_state *f=hpf(1);
    if(!f || !hpf_capture_snapshot(f)){
        if(f)hpf_release();
        bp_store_drop_snapshot();bs_join_status(BS_REFUSED,"Not enough track RAM");return;
    }
    f->phase=HPF_SAVE_SETTINGS;f->pack=(uint8_t)pack;f->project=(uint8_t)project;
    bs_join_status(BS_PARTS,"Saving frozen Buddy parts");
    if(direct.quiet)f->load_pending=3;else direct_begin(DR_PART_SETTINGS);
}
static int hpf_save_pressed(void){return hpf_save_request(0);}

#include "song-sidecar-copy.h"
