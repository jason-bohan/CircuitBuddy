/* SPDX-License-Identifier: MPL-2.0
 * Buddy Play's knob settings, kept with the Rhythm project on its SD card (#662).
 *
 * The owner chose one small CircuitBuddy file in the loaded pack per project. The
 * file is a 48 kHz mono WAV of 50 ms silence carrying a `cbks` chunk: "CBK1",
 * version 1, the number of rows, a generation, then one row per preset whose knobs
 * were turned: a 16-bit hash of the preset's name and its 17-byte session row
 * (buddy-play-knobs.h). Matching by name keeps a preset's knobs when its sample
 * moves to another slot.
 *
 * Version 2 (#1014) adds a 12-byte record after the generation, before the
 * rows, naming the Parts archive this knob file was saved with: flags (bit 0:
 * paired), the Parts slot, its generation (16-bit), then its whole-file size
 * and standard CRC-32 (32-bit each, little-endian). Readers match on size
 * and CRC, which survive a byte copy to another slot or project. The knob
 * file is the joined SAVE's last write, so a v2 file that names the Parts
 * file in front of it is the commit point of that song revision. Version 1
 * files have no record and are read as before, but never count as paired.
 *
 * Version 3 (#1014, Jason's choice) is what the FM-1 writes now: the same
 * record plus a fourth 32-bit word, the standard CRC-32 of the saved Rhythm
 * project file read just before the knob file was written (flags bit 1: set
 * when that read succeeded). Open compares it with the project the Songs
 * guide read, and says when the Rhythm project changed since the SAVE.
 *
 * Each project keeps at most two such files, named "CB Knobs PP-GGGG.wav" (project
 * PP from 01, generation GGGG). Before rewriting either copy, a save verifies
 * the other one is readable. It prefers keeping the newest, but keeps the older
 * one instead if that's the only readable copy. The rename is the last
 * write step, after the Rhythm has acknowledged the whole file and its CRC.
 * SAVE success requires a fresh settings/list/read verification. Loading reads
 * the newest; if that read fails it reads the other.
 *
 * SAVE on the Buddy Play page freezes the session rows in temporary pool pages;
 * nothing writes on its own. Later edits stay live for another SAVE. Before writing, a
 * fresh listing of the pack picks the slot: one of this project's two files, or a
 * slot the listing shows empty. With no confirmed project (no Program Change from
 * the Rhythm since connecting) nothing is saved or loaded and the session's values
 * stay as they are.
 */
#define KS_FRAMES 2400u            /* 50 ms of silence: the file is still a playable WAV */
#define KS_ROW 19u                 /* hash (2) + session row (BP_SESSION_BYTES) */
#define KS_NONE 255u
#define KS_PAIR 12u                /* v2 pairing record (see above) */
#define KS_PAIR3 16u               /* v3: the v2 record + the Rhythm project's CRC-32 */
/* The Parts archive last read or verified-written for a project, as the
   knob writer's pairing record names it and as Open compares it. */
/* CBK1 v2 Parts pairing record: the one read, and the one frozen for a
   write. Plain RAM, not PLAT_POOL with bp_ks, to keep the pool reserve. */
static struct { uint8_t version,state,pver,native_ok,rpair[KS_PAIR3],prec[KS_PAIR3],wpair[KS_PAIR3]; uint32_t native; } ks_pr;
/* A joined SAVE armed from an inspected Songs detail freezes that detail's
   project CRC: the knob commit must find the same project (Pacdot, PR 1221). */
static struct { uint8_t valid; uint32_t crc; } bs_native;
/* ks_pr.state: what the last knob recall for bp_ks.pack/project found.
   0 = not read or unreadable (defaults in use), 1 = confirmed no knob file,
   2 = a knob file loaded. Only 1 counts as nothing to pair. version and
   rpair are the loaded (or just written) file's; pver/prec are parse scratch,
   so SAVE's backup reads never change what Open compares. */
static struct { uint8_t valid,pack,project,slot; uint16_t gen; uint32_t size,crc; } ks_parts_id;
static void ks_parts_seen(unsigned pack,unsigned project,unsigned slot,unsigned gen,uint32_t size,uint32_t crc){
    ks_parts_id.valid=1;ks_parts_id.pack=(uint8_t)pack;ks_parts_id.project=(uint8_t)project;
    ks_parts_id.slot=(uint8_t)slot;ks_parts_id.gen=(uint16_t)gen;ks_parts_id.size=size;ks_parts_id.crc=crc;
}
static uint32_t ks_le32(const uint8_t *b){return b[0]|(uint32_t)b[1]<<8|(uint32_t)b[2]<<16|(uint32_t)b[3]<<24;}
/* The knob file just read against the project's Parts archive:
   0 saved together, 1 saved with other Parts, 2 no pairing record. */
/* The Parts generation the last complete revision's knob file names: from
   the knob file loaded for this project, or the one this FM-1 just wrote
   and read back. Parts rotation keeps it (#1014, Pacdot 8079686209). */
static struct { uint8_t valid,pack,project,slot; uint16_t gen; } ks_commit;
static void ks_commit_from(const uint8_t *rec,unsigned version){
    ks_commit.valid=version>=2 && (rec[0]&1u);
    ks_commit.pack=bp_ks.pack;ks_commit.project=bp_ks.project;
    ks_commit.slot=rec[1];ks_commit.gen=(uint16_t)(rec[2]|rec[3]<<8);
}
/* 1 if Parts generation `gen` in `slot` is the pinned commit for this project. */
static int ks_commit_pins(unsigned pack,unsigned project,unsigned slot,unsigned gen){
    return ks_commit.valid && ks_commit.pack==pack && ks_commit.project==project &&
           ks_commit.slot==slot && ks_commit.gen==gen;
}
/* 0 paired or no knob file, 1 names other Parts, 2 not paired (v1),
   3 knob file not read or unreadable (Pacdot, PR 1209). */
static unsigned ks_pair_state(unsigned pack,unsigned project){
    if(bp_ks.pack!=pack || bp_ks.project!=project || !ks_pr.state)return 3;
    if(ks_pr.state==1)return 0;                  /* confirmed no knob file: nothing to pair */
    if(ks_pr.version<2 || !(ks_pr.rpair[0]&1u))return 2;
    if(!ks_parts_id.valid || ks_parts_id.pack!=pack || ks_parts_id.project!=project)return 1;
    return ks_le32(ks_pr.rpair+4)==ks_parts_id.size && ks_le32(ks_pr.rpair+8)==ks_parts_id.crc?0:1;
}
/* For a loaded, paired knob file: 0 the Rhythm project read at Open is the
   one the SAVE recorded, 1 it changed since, 2 no project CRC recorded
   (version 1/2 file, or the SAVE couldn't read the project). */
static unsigned ks_native_state(uint32_t native_crc){
    if(ks_pr.version<3 || !(ks_pr.rpair[0]&2u))return 2;
    return ks_le32(ks_pr.rpair+12)==native_crc?0:1;
}
_Static_assert(KS_ROW==2u+BP_SESSION_BYTES,"Update the knob file row");

static unsigned ks_hash(unsigned k){
    uint32_t h=2166136261u;
    for(const char *c=bp_names[k];*c;c++){
        unsigned ch=(uint8_t)*c;
        if(ch>='A' && ch<='Z')ch+='a'-'A';
        h=(h^ch)*16777619u;
    }
    return (h>>16)^(h&0xffffu);
}
static int ks_newer(unsigned a,unsigned b){
    unsigned d=(a+9999u-b)%9999u;
    return d && d<5000u;
}
enum { KS_BEGIN, KS_HEADER, KS_STREAM, KS_BLOCK, KS_CRC, KS_NAME, KS_CONFIRM_SETTINGS, KS_CONFIRM_LIST,
       KS_SAVE_SETTINGS, KS_SAVE_LIST, KS_WRITE_SETTINGS, KS_FINAL_SETTINGS,
       KS_REF_SCAN, KS_ALLOC_SETTINGS, KS_ALLOC_LIST, KS_NATIVE };
#define KS_CONFIRM 2u
static int ks_busy(void){return direct.job>=DR_KNOB_READ;}
/* SAVE preflight, transfer and its backup check/queued retry are deliberate
   operations. A normal knob recall (verify=0) is not a SAVE. */
static int ks_saving(void){
    return prg_owner()==PRG_KNOBS || direct.job==DR_KNOB_LIST || direct.job==DR_KNOB_WRITE || direct.job==DR_KNOB_NATIVE ||
        (bp_ks.verify && (direct.job==DR_KNOB_READ || bp_ks.retry));
}
/* The read parser never uses its row scratch while verifying a backup.
   Reuse that scratch for page indices while a frozen SAVE is pending;
   rowpos is then tagged with its high bit (normal parse positions are 0..19).
   This preserves the fixed 8 KiB pool reserve and avoids a static row copy. */
#define KS_SNAPSHOT_BYTES (BP_NAMES*BP_SESSION_BYTES)
#define KS_SNAPSHOT_PAGE (TRACK_BLOCK*2u)
#define KS_SNAPSHOT_PAGES ((KS_SNAPSHOT_BYTES+KS_SNAPSHOT_PAGE-1u)/KS_SNAPSHOT_PAGE)
_Static_assert(KS_SNAPSHOT_PAGES*2u<=sizeof bp_ks.row,"snapshot indices fit read scratch");
static unsigned ks_snapshot_pages(void){return bp_ks.rowpos&128u?bp_ks.rowpos&127u:0u;}
static unsigned ks_snapshot_page(unsigned i){return bp_ks.row[i*2u]|(unsigned)bp_ks.row[i*2u+1u]<<8;}
static void bp_store_drop_snapshot(void){
    if(prg_owner()==PRG_KNOBS){
        if(prg_job()){direct_end();direct.quiet=plat_ms()+250;}
        prg_release(PRG_KNOBS);
    }
    if(!(bp_ks.rowpos&128u))return;
    while(ks_snapshot_pages()){bp_ks.rowpos--;hp_give(ks_snapshot_page(ks_snapshot_pages()));}
    bp_ks.rowpos=0;
}
static int ks_capture_snapshot(void){
    bp_store_drop_snapshot();
    bp_ks.rowpos=128u;
    const uint8_t *rows=(const uint8_t *)bp_session_knobs;
    for(unsigned i=0;i<KS_SNAPSHOT_PAGES;i++){
        unsigned page=hp_lease();
        if(page==HP_NONE){bp_store_drop_snapshot();return 0;}
        bp_ks.row[i*2u]=(uint8_t)page;bp_ks.row[i*2u+1u]=(uint8_t)(page>>8);
        bp_ks.rowpos++;
        unsigned remain=KS_SNAPSHOT_BYTES-i*KS_SNAPSHOT_PAGE;
        memcpy(track_pcm[page],rows+i*KS_SNAPSHOT_PAGE,remain<KS_SNAPSHOT_PAGE?remain:KS_SNAPSHOT_PAGE);
    }
    return 1;
}
static uint8_t ks_snapshot_byte(unsigned k,unsigned b){
    unsigned pos=k*BP_SESSION_BYTES+b,i=pos/KS_SNAPSHOT_PAGE;
    return i<ks_snapshot_pages()?((const uint8_t *)track_pcm[ks_snapshot_page(i)])[pos%KS_SNAPSHOT_PAGE]:0;
}
/* Explicit Songs SAVE shares the existing two verified writers. Only the
   coordinator's small state is permanent; both snapshots lease pool pages. */
enum { BS_NONE, BS_PARTS, BS_PARTS_STOPPED, BS_WAIT_KNOBS, BS_KNOBS,
       BS_DONE, BS_PARTS_ONLY, BS_FAILED, BS_REFUSED };
static uint8_t bs_join_state,ks_rows_observed;
/* Playback readiness is cleared when leaving Buddy Play, but the rows
   still belong to the bound project. Track independent recall evidence. */
/* Joined SAVE slot proof (#1014). When Parts needs a new slot it runs the
   one pack-reference scan for the whole SAVE and keeps the sealed result
   here, bound to this transaction's pack and project. Knobs then picks
   from a fresh strict PCM listing against this proof instead of scanning
   all saved projects a second time. It is never kept across requests:
   any state outside an active joined SAVE drops it. It proves only the
   references observed during that scan, not that no native file was
   silently rewritten in place afterwards. */
static int ks_same_project(void);
static int prg_start_relist(unsigned owner,unsigned pack,const uint8_t *refs,
                            const uint8_t *projects,const uint8_t *dir_crc,unsigned total);
static struct { uint8_t refs[16],projects[8],dir_crc[4],total,valid,pack,project; } bs_proof;
static uint8_t bs_knob_files,bs_parts_rotates;
static void bs_join_status(unsigned state,const char *status){
    bs_join_state=(uint8_t)state;direct_status(status);cb_dirty=1;
    if(state<BS_PARTS || state>BS_KNOBS)bs_proof.valid=bs_native.valid=0;
}
static void bs_proof_keep(const uint8_t *refs,const uint8_t *projects,const uint8_t *dir_crc,
                          unsigned total,unsigned pack,unsigned project){
    memcpy(bs_proof.refs,refs,16);memcpy(bs_proof.projects,projects,8);
    memcpy(bs_proof.dir_crc,dir_crc,4);bs_proof.total=(uint8_t)total;
    bs_proof.pack=(uint8_t)pack;bs_proof.project=(uint8_t)project;
    bs_proof.valid=1;
}
static int bs_proof_current(void){
    return bs_proof.valid && bs_join_state==BS_KNOBS && ks_same_project() &&
        bs_proof.pack==direct.pack && bs_proof.project==direct.project;
}
/* Will the knob writer need a new slot? Counted from the Parts writer's
   own fresh listing (bs_knob_files), not from an older knob listing. */
static int bs_knobs_need_slot(void){return bs_knob_files<2;}
static void bs_join_stop_pending(void){
    if(bs_join_state==BS_PARTS){
        bp_store_drop_snapshot();bs_join_status(BS_PARTS_STOPPED,"Buddy SAVE stopping after parts");
    }else if(bs_join_state==BS_WAIT_KNOBS){
        bp_store_drop_snapshot();bs_join_status(BS_PARTS_ONLY,"Parts saved; knobs not saved");
    }
}
static void bs_join_parts_done(void){
    if(bs_join_state==BS_PARTS)bs_join_status(BS_WAIT_KNOBS,"Parts saved; checking knobs");
    else if(bs_join_state==BS_PARTS_STOPPED)bs_join_status(BS_PARTS_ONLY,"Parts saved; knobs not saved");
}
static int ks_row_set(unsigned k){return (ks_snapshot_byte(k,BP_SESSION_CORE_BYTES-1)&128u)!=0;}

/* ---- listing: "NN_CB Knobs PP-GGGG.wav" for the loaded project ---- */
/* The generation of "NN_CB Knobs PP-GGGG.wav" for project number `number`, or 0. */
static unsigned ks_name_gen(const uint8_t *s,unsigned len,unsigned number){
    unsigned i=0;
    while(i<len && s[i]>='0' && s[i]<='9')i++;
    if(i && i<len && s[i]=='_')i++;else i=0;
    while(len>i && !s[len-1])len--;
    static const char want[]="cb knobs ";
    if(len-i!=20)return 0;
    for(unsigned j=0;j<9;j++)if((s[i+j]|32)!=(unsigned)want[j] && !(want[j]==' ' && s[i+j]==' '))return 0;
    const uint8_t *p=s+i+9;
    unsigned num[2]={0,0};
    for(unsigned j=0;j<7;j++){
        if(j==2){if(p[j]!='-')return 0;continue;}
        if(p[j]<'0' || p[j]>'9')return 0;
        num[j>2]=num[j>2]*10u+(p[j]-'0');
    }
    if((p[7]|0)!='.' || (p[8]|32)!='w' || (p[9]|32)!='a' || (p[10]|32)!='v')return 0;
    if(num[0]!=number || !num[1])return 0;
    return num[1];
}
static void bp_store_name(unsigned id,const uint8_t *s,unsigned len){
    if(!direct.known_project || id>=128)return;
    unsigned num[2]={0,ks_name_gen(s,len,direct.project+1u)};
    if(!num[1])return;
    /* Keep the two newest: slot[0] newest, slot[1] the other. */
    if(bp_ks.slot[0]==KS_NONE || ks_newer(num[1],bp_ks.gen[0])){
        bp_ks.slot[1]=bp_ks.slot[0];bp_ks.gen[1]=bp_ks.gen[0];
        bp_ks.slot[0]=(uint8_t)id;bp_ks.gen[0]=(uint16_t)num[1];
    }else if(bp_ks.slot[1]==KS_NONE || ks_newer(num[1],bp_ks.gen[1])){
        bp_ks.slot[1]=(uint8_t)id;bp_ks.gen[1]=(uint16_t)num[1];
    }
}

/* ---- load ---- */
static int ks_same_project(void){
    return direct.known_project && bp_ks.loaded==1 && bp_ks.project==direct.project && bp_ks.pack==direct.pack;
}
static void ks_start_write(unsigned target);
static void ks_open_write(void);
static void ks_stop_save(void);
/* A pending SAVE owns only its listing/backup read or unopened write. Do
   not fall back to another backup or keep a queued write after Start/clock. */
static void ks_unverified(void){
    bp_store_drop_snapshot();
    bp_ks.verify=bp_ks.retry=0;bp_ks.phase=KS_BEGIN;
    direct_end();direct.quiet=plat_ms()+250;
    direct_status("Knob SAVE not verified");cb_dirty=1;
}
static int bp_store_settings_pending(void){
    return (bp_ks.verify==KS_CONFIRM && bp_ks.phase==KS_CONFIRM_SETTINGS) ||
        bp_ks.phase==KS_SAVE_SETTINGS || bp_ks.phase==KS_WRITE_SETTINGS || bp_ks.phase==KS_ALLOC_SETTINGS ||
        bp_ks.phase==KS_FINAL_SETTINGS;
}
static void bp_store_settings_done(void){
    if(bp_ks.phase==KS_FINAL_SETTINGS){
        /* Pack retirement can clear verify before this settings callback. */
        if(bp_ks.verify!=KS_CONFIRM || !ks_same_project() || lib_playing()){ks_unverified();return;}
        bp_ks.verify=bp_ks.retry=0;bp_ks.phase=KS_BEGIN;
        direct_end();direct.quiet=plat_ms()+250;
        ks_rows_observed=1;
        if(bs_join_state==BS_KNOBS)bs_join_status(BS_DONE,"Buddy parts + knobs saved");
        else {direct_status("Knobs saved to Rhythm");cb_dirty=1;}
        return;
    }
    if(!ks_same_project()){
        if(bp_ks.verify==KS_CONFIRM)ks_unverified();
        else {bp_store_drop_snapshot();direct_end();direct.quiet=plat_ms()+250;direct_status("Reload the Rhythm project to save");}
        return;
    }
    if(lib_playing()){ks_stop_save();return;}
    if(bp_ks.phase==KS_WRITE_SETTINGS){ks_open_write();return;}
    if(bp_ks.phase==KS_ALLOC_SETTINGS){bp_ks.phase=KS_ALLOC_LIST;direct_begin(DR_KNOB_LIST);return;}
    bp_ks.phase=bp_ks.verify==KS_CONFIRM?KS_CONFIRM_LIST:KS_SAVE_LIST;
    direct_begin(DR_KNOB_LIST);
}
static void ks_stop_save(void){
    if(bp_ks.verify==KS_CONFIRM || bp_ks.phase==KS_FINAL_SETTINGS){ks_unverified();return;}
    bp_store_drop_snapshot();bp_ks.verify=bp_ks.retry=0;
    if(direct.job==DR_KNOB_LIST || direct.job==DR_KNOB_READ || direct.job==DR_KNOB_WRITE)direct_end();
    direct.quiet=plat_ms()+250;
    direct_status("Stop the Rhythm to save knobs");cb_dirty=1;
}
/* A normal recall is not a SAVE verification. Never expose partially
   decoded rows or fall back to defaults just because transport started. */
static void bp_store_defer_read(void){
    direct_end();direct.quiet=plat_ms()+250;
    memset(bp_session_knobs,0,sizeof bp_session_knobs);ks_rows_observed=0;
    direct.bp_ready=0;bp_ks.retry=2;
    direct_status("Stop Rhythm to load knobs");cb_dirty=1;
}
static void bp_store_cancel_recall(void){
    if(bp_ks.verify || (direct.job!=DR_KNOB_READ && !bp_ks.retry))return;
    if(direct.job==DR_KNOB_READ){direct_end();direct.quiet=plat_ms()+250;}
    bp_ks.retry=0;bp_ks.loaded=2;ks_pr.state=0;
    memset(bp_session_knobs,0,sizeof bp_session_knobs);
}
static void ks_start_read(unsigned which){
    bp_ks.tried=(uint8_t)which;bp_ks.bad=0;if(!ks_snapshot_pages())bp_ks.rowpos=0;bp_ks.rows=0;bp_ks.size=0;bp_ks.readgen=0;ks_pr.pver=0;
    if(!bp_ks.verify)ks_pr.state=0;
    if(!bp_ks.verify)memset(bp_session_knobs,0,sizeof bp_session_knobs);
    direct_begin(DR_KNOB_READ);
}
/* PRESETS found the pack's presets. Load this project's knobs if they aren't loaded
 * yet: 1 if a read started (bp_ready follows it), 0 to go on as before. */
static int bp_store_names_done(void){
    if(ks_snapshot_pages()){bp_store_drop_snapshot();bp_ks.verify=bp_ks.retry=0;}
    if(!direct.known_project){
        if(bp_ks.loaded==2){
            /* Do not reuse the previous project, pack or link's knobs while
               unknown. An initially unbound session can still edit and play. */
            memset(bp_session_knobs,0,sizeof bp_session_knobs);
            bp_ks.loaded=0;
        }
        return 0;
    }
    if(bp_ks.loaded==1 && bp_ks.pack==direct.pack && bp_ks.project==direct.project)return 0;
    bp_ks.pack=direct.pack;bp_ks.project=direct.project;bp_ks.loaded=1;bp_ks.verify=bp_ks.retry=0;ks_rows_observed=0;
    if(bp_ks.slot[0]==KS_NONE){
        memset(bp_session_knobs,0,sizeof bp_session_knobs);ks_rows_observed=1;ks_pr.version=0;ks_pr.state=1;   /* confirmed absent */
        ks_commit.valid=0;
        return 0;
    }
    bp_ks.retry=1;bp_ks.tried=0;   /* started from bp_store_poll, once the link is quiet */
    return 1;
}
static unsigned ks_head(unsigned version){return version==3?8u+KS_PAIR3:version==2?8u+KS_PAIR:8u;}
/* One bounded list of hashes per incoming archive, including presets this
   firmware does not know. Rows arrive in order; the current row overwrites
   its entry before comparing it, so a retry never inherits an earlier read.
   Small ordinary RAM scratch leaves the frozen SAVE rows and guaranteed
   audio pool reserve alone. */
static uint16_t ks_read_hashes[BP_NAMES];
static void bp_store_read_byte(unsigned pos,uint8_t b){
    static const char head[]="cbks";
    if(bp_ks.bad)return;
    if(pos>=36 && pos<40){if(b!=(uint8_t)head[pos-36])bp_ks.bad=1;return;}
    if(pos>=40 && pos<44){if(pos==40)bp_ks.size=0;bp_ks.size|=(uint32_t)b<<(8*(pos-40));return;}
    if(pos<44 || pos>=44+bp_ks.size)return;
    unsigned p=pos-44;
    if(p<4){if(b!=(uint8_t)"CBK1"[p])bp_ks.bad=1;return;}
    if(p==4){if(b<1 || b>3)bp_ks.bad=1;ks_pr.pver=b;memset(ks_pr.prec,0,KS_PAIR3);return;}
    if(p==5){bp_ks.rows=b;if(b>BP_NAMES || ks_head(ks_pr.pver)+KS_ROW*b>bp_ks.size)bp_ks.bad=1;return;}
    if(p==6){bp_ks.readgen=b;return;}
    if(p==7){bp_ks.readgen|=(uint16_t)b<<8;return;}
    unsigned hd=ks_head(ks_pr.pver);
    if(p<hd){ks_pr.prec[p-8]=b;return;}
    if(p>=hd+KS_ROW*bp_ks.rows)return;
    unsigned i=(p-hd)/KS_ROW, at=(p-hd)%KS_ROW;
    if(!at)ks_read_hashes[i]=b;
    else if(at==1){
        ks_read_hashes[i]|=(uint16_t)b<<8;
        for(unsigned j=0;j<i;j++)if(ks_read_hashes[j]==ks_read_hashes[i]){
            bp_ks.bad=1;return;
        }
    }
    /* Backup verification also rejects duplicate hashes, without touching
       the live rows or the snapshot page indices in bp_ks.row. */
    if(bp_ks.verify)return;
    bp_ks.row[bp_ks.rowpos++]=b;
    if(bp_ks.rowpos<KS_ROW)return;
    bp_ks.rowpos=0;
    unsigned hash=bp_ks.row[0]|(unsigned)bp_ks.row[1]<<8;
    for(unsigned k=0;k<BP_NAMES;k++)if(ks_hash(k)==hash){
        memcpy(bp_session_knobs[k],bp_ks.row+2,BP_SESSION_BYTES);
        bp_session_knobs[k][BP_SESSION_CORE_BYTES-1]|=128u;
        break;
    }
}
static int so_previous_knobs_match(void);  /* song-open.h */
static int bp_store_read_done(void){
    if(bp_ks.verify==KS_CONFIRM){
        if(!ks_same_project() || lib_playing() || bp_ks.bad || bp_ks.readgen!=bp_ks.newgen ||
           bp_ks.out_len!=direct.declared || bp_ks.crc!=direct.crc ||
           bp_ks.size!=ks_head(ks_pr.pver)+KS_ROW*bp_ks.rows){ks_unverified();return 1;}
        /* DR_KNOB_LIST also serves settings-only queries, but its opener
           resets directory candidates. The final query is not a new list:
           retain the verified generation and its backup for the next SAVE. */
        ks_pr.version=3;memcpy(ks_pr.rpair,ks_pr.wpair,KS_PAIR3);ks_pr.state=2;
        ks_commit_from(ks_pr.wpair,3);   /* this revision is now complete */
        uint8_t slot0=bp_ks.slot[0],slot1=bp_ks.slot[1];
        uint16_t gen0=bp_ks.gen[0],gen1=bp_ks.gen[1];
        bp_ks.phase=KS_FINAL_SETTINGS;
        direct_begin(DR_KNOB_LIST);
        if(direct.job==DR_KNOB_LIST && bp_ks.phase==KS_FINAL_SETTINGS){
            bp_ks.slot[0]=slot0;bp_ks.slot[1]=slot1;
            bp_ks.gen[0]=gen0;bp_ks.gen[1]=gen1;
        }
        return 1;
    }
    if(bp_ks.bad || bp_ks.size!=ks_head(ks_pr.pver)+KS_ROW*bp_ks.rows || 44u+bp_ks.size>direct.declared ||
       bp_ks.readgen!=bp_ks.gen[bp_ks.tried])return 0;
    if(bp_ks.verify){
        /* The footer was checked by direct-rhythm: preserve this copy, write the other. */
        bp_ks.verify=0;
        if(ks_same_project())ks_start_write(bp_ks.slot[1u-bp_ks.tried]);
        else {bp_store_drop_snapshot();direct_end();direct_status("Project changed - knobs not saved");}
        return 1;
    }
    /* The normal read failure path clears staged rows and tries the other
       listed file. Never make a mismatched row playable, even briefly. */
    if(!so_previous_knobs_match())return 0;
    direct_end();
    direct.bp_ready=1;ks_rows_observed=1;
    ks_pr.version=ks_pr.pver;memcpy(ks_pr.rpair,ks_pr.prec,KS_PAIR3);ks_pr.state=2;
    ks_commit_from(ks_pr.rpair,ks_pr.version);
    /* A record naming other Parts than the ones loaded: say so (#1014). */
    direct_status(ks_pair_state(bp_ks.pack,bp_ks.project)==1?"Knobs from an earlier save":"Saved knobs loaded");
    return 1;
}

/* ---- save ---- */
static const uint8_t ks_fmt[16]={1,0,1,0,0x80,0xbb,0,0,0,0x77,1,0,2,0,16,0};
static unsigned ks_payload(void){return 8u+KS_PAIR3+KS_ROW*bp_ks.rows;}
static unsigned ks_file_size(void){unsigned p=ks_payload();return 44u+p+(p&1u)+8u+2u*KS_FRAMES;}
static uint8_t ks_le(uint32_t v,unsigned i){return (uint8_t)(v>>(8*i));}
/* The r-th turned preset, walked in order; the last answer is kept, so a sequential
   pass costs one step a byte. */
static unsigned ks_nth_row(unsigned r){
    if(r<bp_ks.cache_r){bp_ks.cache_r=0;bp_ks.cache_k=0;}
    unsigned k=bp_ks.cache_k,n=bp_ks.cache_r;
    for(;;k++){
        while(k<BP_NAMES && !ks_row_set(k))k++;
        if(n==r || k>=BP_NAMES)break;
        n++;
    }
    bp_ks.cache_r=(uint16_t)n;bp_ks.cache_k=(uint16_t)k;
    return k;
}
static uint8_t ks_file_byte(unsigned pos){
    unsigned p=ks_payload(),total=ks_file_size();
    if(pos<4)return (uint8_t)"RIFF"[pos];
    if(pos<8)return ks_le(total-8u,pos-4);
    if(pos<16)return (uint8_t)"WAVEfmt "[pos-8];
    if(pos<20)return ks_le(16,pos-16);
    if(pos<36)return ks_fmt[pos-20];
    if(pos<40)return (uint8_t)"cbks"[pos-36];
    if(pos<44)return ks_le(p,pos-40);
    if(pos<44+p){
        unsigned q=pos-44;
        if(q<4)return (uint8_t)"CBK1"[q];
        if(q==4)return 3;
        if(q==5)return bp_ks.rows;
        if(q<8)return ks_le(bp_ks.newgen,q-6);
        if(q<8u+KS_PAIR3)return ks_pr.wpair[q-8];
        unsigned r=(q-8u-KS_PAIR3)/KS_ROW,o=(q-8u-KS_PAIR3)%KS_ROW,k=ks_nth_row(r);
        if(k>=BP_NAMES)return 0;
        if(o<2)return ks_le(ks_hash(k),o);
        return ks_snapshot_byte(k,o-2);
    }
    pos-=44+p+(p&1u);
    if(pos<4)return (uint8_t)"data"[pos];
    if(pos<8)return ks_le(2u*KS_FRAMES,pos-4);
    return 0;
}
static void ks_digits(uint8_t *o,uint32_t v){cb_encode_u32_nibbles(o,v);}
/* Write routing stays on the pack/project captured by the verified listing,
   even if an applied project or pack message arrives during the upload. */
/* The write session's one data block (the whole file fits in 8 KB), as the bytes of
   its SysEx message: prefix, 02, counter 1, file, 7-in-8 data, F7. */
static unsigned ks_block_len(void){unsigned n=ks_file_size();return 7u+1u+8u+3u+n+(n+6u)/7u+1u;}
static uint8_t ks_block_byte(unsigned i){
    if(i<7)return direct_prefix[i];
    if(i==7)return 2;
    if(i<16){uint8_t d[8];ks_digits(d,1);return d[i-8];}
    if(i==16)return 5;
    if(i==17)return bp_ks.pack;
    if(i==18)return bp_ks.target;
    unsigned e=i-19,n=ks_file_size(),enc=n+(n+6u)/7u;
    if(e>=enc)return 247;
    unsigned g=e/8u,j=e%8u,first=g*7u;
    if(j)return ks_file_byte(first+j-1u)&127u;
    uint8_t mask=0;
    for(unsigned b=0;b<7 && first+b<n;b++)mask|=(uint8_t)((ks_file_byte(first+b)>>7)<<b);
    return mask;
}
static int ks_send(const uint8_t *body,unsigned len){
    uint8_t msg[48];
    if(len+8u>sizeof msg)return 0;
    memcpy(msg,direct_prefix,7);memcpy(msg+7,body,len);msg[7+len]=247;
    return direct_usb_frame(msg,len+8u);
}
static int ks_header(void){
    uint8_t b[1+8+3+1+8];
    b[0]=1;ks_digits(b+1,0);b[9]=5;b[10]=bp_ks.pack;b[11]=bp_ks.target;b[12]=1;
    ks_digits(b+13,ks_file_size());
    return ks_send(b,sizeof b);
}
static int ks_crc_msg(void){
    uint32_t crc=~0u;
    unsigned n=ks_file_size();
    bp_ks.cache_r=bp_ks.cache_k=0;
    for(unsigned i=0;i<n;i++)crc=cb_crc32_byte(crc,ks_file_byte(i));
    uint8_t m[1+8+3+8];
    bp_ks.crc=crc;bp_ks.out_len=n;
    m[0]=3;ks_digits(m+1,2);m[9]=5;m[10]=bp_ks.pack;m[11]=bp_ks.target;ks_digits(m+12,~crc);
    return ks_send(m,sizeof m);
}
static int ks_rename(void){
    /* "TT_CB Knobs PP-GGGG.wav" */
    uint8_t m[4+23];
    static const char stem[]="_CB Knobs ";
    unsigned t=bp_ks.target,p=bp_ks.project+1u,g=bp_ks.newgen,o=4;
    m[0]=7;m[1]=5;m[2]=bp_ks.pack;m[3]=(uint8_t)t;
    m[o++]=(uint8_t)('0'+t/10u%10u);m[o++]=(uint8_t)('0'+t%10u);
    if(t>=100){m[4]=(uint8_t)('0'+t/100u);m[5]=(uint8_t)('0'+t/10u%10u);m[o++]=(uint8_t)('0'+t%10u);}
    for(unsigned i=0;stem[i];i++)m[o++]=(uint8_t)stem[i];
    m[o++]=(uint8_t)('0'+p/10u);m[o++]=(uint8_t)('0'+p%10u);m[o++]='-';
    m[o++]=(uint8_t)('0'+g/1000u);m[o++]=(uint8_t)('0'+g/100u%10u);m[o++]=(uint8_t)('0'+g/10u%10u);m[o++]=(uint8_t)('0'+g%10u);
    m[o++]='.';m[o++]='w';m[o++]='a';m[o++]='v';
    return ks_send(m,o);
}
static void ks_write_settings(void);
static void ks_start_write(unsigned target){
    if(lib_playing()){ks_stop_save();return;}
    bp_ks.target=(uint8_t)target;
    /* Read the saved Rhythm project once, for the record's project CRC
       (v3, #1014). If it doesn't read, the knob file isn't written. */
    ks_pr.native_ok=0;
    bp_ks.phase=KS_NATIVE;
    direct_begin(DR_KNOB_NATIVE);
}
/* The project read ended: ok with its standard CRC, or failed. */
static void ks_native_done(int ok,uint32_t crc){
    if(bp_ks.phase!=KS_NATIVE)return;
    ks_pr.native_ok=(uint8_t)!!ok;ks_pr.native=crc;
    if(bs_join_state==BS_KNOBS && bs_native.valid && crc!=bs_native.crc){
        bp_store_drop_snapshot();bp_ks.phase=KS_BEGIN;direct_end();direct.quiet=plat_ms()+250;
        bs_join_status(BS_PARTS_ONLY,"Parts saved; Rhythm project changed");return;
    }
    if(!ks_same_project()){bp_store_drop_snapshot();direct_end();direct.quiet=plat_ms()+250;direct_status("Project changed - knobs not saved");return;}
    if(lib_playing()){ks_stop_save();return;}
    ks_write_settings();
}
static void ks_write_settings(void){
    /* Freeze the pairing record: the Parts archive last read or verified
       for this project (in a joined SAVE, the one just written). */
    memset(ks_pr.wpair,0,KS_PAIR3);
    if(ks_pr.native_ok){
        ks_pr.wpair[0]=2;
        for(unsigned i=0;i<4;i++)ks_pr.wpair[12+i]=(uint8_t)(ks_pr.native>>(8*i));
    }
    if(ks_parts_id.valid && ks_parts_id.pack==bp_ks.pack && ks_parts_id.project==bp_ks.project){
        ks_pr.wpair[0]|=1;ks_pr.wpair[1]=ks_parts_id.slot;
        ks_pr.wpair[2]=(uint8_t)ks_parts_id.gen;ks_pr.wpair[3]=(uint8_t)(ks_parts_id.gen>>8);
        for(unsigned i=0;i<4;i++){ks_pr.wpair[4+i]=(uint8_t)(ks_parts_id.size>>(8*i));ks_pr.wpair[8+i]=(uint8_t)(ks_parts_id.crc>>(8*i));}
    }
    bp_ks.newgen=(uint16_t)(bp_ks.slot[0]==KS_NONE?1u:bp_ks.gen[0]%9999u+1u);
    /* Directory/backup reads may take time. Check the active pack again
       immediately before starting the first write; target/generation are
       frozen from that listing, never recomputed against a different pack. */
    bp_ks.phase=KS_WRITE_SETTINGS;
    direct_begin(DR_KNOB_LIST);
}
static void ks_open_write(void){
    if(ks_snapshot_pages()!=KS_SNAPSHOT_PAGES){direct_fail("Knob snapshot lost - not saved");return;}
    bp_ks.rows=0;
    for(unsigned k=0;k<BP_NAMES;k++)bp_ks.rows+=ks_row_set(k);
    bp_ks.phase=KS_BEGIN;bp_ks.cache_r=bp_ks.cache_k=0;
    direct_begin(DR_KNOB_WRITE);
}
/* With two files, filename order is not proof that either copy is usable. */
static void bp_store_list_done(void){
    if(bp_ks.verify==KS_CONFIRM){
        if(!ks_same_project() || lib_playing() || bp_ks.slot[0]!=bp_ks.target ||
           bp_ks.gen[0]!=bp_ks.newgen || bp_ks.gen[1]==bp_ks.newgen){ks_unverified();return;}
        direct_status("Verifying saved knobs");ks_start_read(0);return;
    }
    direct_end();
    if(!ks_same_project()){bp_store_drop_snapshot();direct_status("Project changed - knobs not saved");return;}
    if(lib_playing()){ks_stop_save();return;}
    if(bp_ks.phase==KS_ALLOC_LIST){
        if(bp_ks.slot[1]!=KS_NONE || bp_ks.newgen!=(bp_ks.slot[0]==KS_NONE?1u:bp_ks.gen[0]%9999u+1u)){
            bp_store_drop_snapshot();direct_status("Knob allocation changed - save again");return;
        }
        for(unsigned id=0;id<128;id++){
            if((direct.seen[id/8]&(1u<<(id%8))) || !prg_available(PRG_KNOBS,id))continue;
            prg_release(PRG_KNOBS);ks_start_write(id);return;
        }
        bp_store_drop_snapshot();direct_status("No unreferenced slot: knobs not saved");direct.quiet=plat_ms()+250;return;
    }
    if(bp_ks.slot[1]!=KS_NONE){
        bp_ks.verify=1;bp_ks.tried=0;bp_ks.retry=1;
        return;
    }
    for(unsigned id=0;id<128;id++)
        if(!(direct.seen[id/8]&(1u<<(id%8)))){
            bp_ks.newgen=(uint16_t)(bp_ks.slot[0]==KS_NONE?1u:bp_ks.gen[0]%9999u+1u);
            bp_ks.phase=KS_REF_SCAN;
            /* The joined SAVE already read every saved project: relist only
               the project directory and require it unchanged, then fresh
               settings and a strict PCM relist before allocating. */
            if(bs_proof_current()?prg_start_relist(PRG_KNOBS,bp_ks.pack,bs_proof.refs,bs_proof.projects,
                                                   bs_proof.dir_crc,bs_proof.total):
               prg_start(PRG_KNOBS,bp_ks.pack))return;
            bp_store_drop_snapshot();direct_status("Track RAM full - knobs not saved");direct.quiet=plat_ms()+250;return;
        }
    bp_store_drop_snapshot();direct_status("No free slot: knobs not saved");direct.quiet=plat_ms()+250;
}
static void bp_store_reply(const uint8_t *h,unsigned n){
    if(h[7]==5){direct_fail("Rhythm refused save");return;}
    if(h[7]!=4)return;
    const uint8_t file[3]={5,bp_ks.pack,bp_ks.target};
    uint8_t want[8];
    unsigned phase=bp_ks.phase;
    if(phase==KS_STREAM)return;  /* an unfinished block cannot be acknowledged */
    if(phase==KS_HEADER || phase==KS_BLOCK || phase==KS_CRC){
        ks_digits(want,phase==KS_HEADER?0u:phase==KS_BLOCK?1u:2u);
        if(n<19 || memcmp(h+8,want,8) || memcmp(h+16,file,3))return;
    }
    direct.deadline=plat_ms()+4000;
    switch(phase){
    case KS_BEGIN:
        if(!ks_same_project()){direct_fail("Project changed - knobs not saved");return;}
        if(lib_playing()){ks_stop_save();return;}
        if(!ks_header()){direct_fail("USB busy - knobs not saved");return;}
        bp_ks.phase=KS_HEADER;break;
    case KS_HEADER:
        bp_ks.out=0;bp_ks.out_len=ks_block_len();bp_ks.cache_r=bp_ks.cache_k=0;
        bp_ks.phase=KS_STREAM;break;
    case KS_BLOCK:
        if(!ks_crc_msg()){direct_fail("USB busy - knobs not saved");return;}
        bp_store_drop_snapshot();bp_ks.phase=KS_CRC;break;
    case KS_CRC:
        if(!ks_rename()){direct_fail("USB busy - knobs not saved");return;}
        bp_ks.phase=KS_NAME;break;
    case KS_NAME:{
        /* A rename ACK is not durable-byte proof. Reconfirm the pack,
           find the newly named generation, and read it without loading rows. */
        bp_ks.verify=KS_CONFIRM;bp_ks.phase=KS_CONFIRM_SETTINGS;
        if(!ks_same_project() || lib_playing()){ks_unverified();return;}
        direct_status("Verifying saved knobs");cb_dirty=1;
        direct_begin(DR_KNOB_LIST);
        break;}
    default: break;
    }
}
/* This gate can run at a realtime edge without advancing a write. */
static int bp_store_clock_gate(void){
    if(lib_playing())bs_join_stop_pending();
    if((prg_owner()==PRG_KNOBS || direct.job==DR_KNOB_LIST || direct.job==DR_KNOB_NATIVE || (direct.job==DR_KNOB_READ && bp_ks.verify) ||
       (direct.job==DR_IDLE && bp_ks.retry && bp_ks.verify) ||
       (direct.job==DR_KNOB_WRITE && bp_ks.phase==KS_BEGIN)) && lib_playing()){
        ks_stop_save();return 1;
    }
    return 0;
}
/* Each frame: stream the data block as room allows, or start a pending read. */
static void bp_store_poll(void){
    if(bs_join_state==BS_PARTS || bs_join_state==BS_PARTS_STOPPED){
        if(bs_join_state==BS_PARTS && (!ks_same_project() || lib_playing() || !ks_snapshot_pages()))
            bs_join_stop_pending();
        if(hpf_busy())return;
        bp_store_drop_snapshot();bs_join_status(BS_FAILED,"Buddy SAVE: parts unverified");
    }else if(bs_join_state==BS_WAIT_KNOBS){
        if(!ks_same_project() || lib_playing() || !ks_snapshot_pages() || direct.job!=DR_IDLE){
            bp_store_drop_snapshot();bs_join_status(BS_PARTS_ONLY,"Parts saved; knobs not saved");return;
        }
        if(direct.quiet || direct.close_pending)return;
        bs_join_status(BS_KNOBS,"Saving frozen Buddy knobs");
        bp_ks.verify=0;bp_ks.phase=KS_SAVE_SETTINGS;
        direct_begin(DR_KNOB_LIST);return;
    }else if(bs_join_state==BS_KNOBS && !ks_saving() && !bp_ks.retry){
        bs_join_status(BS_PARTS_ONLY,"Parts saved; knobs unverified");
    }
    if(prg_owner()==PRG_KNOBS){
        if(bp_store_clock_gate())return;
        if(!ks_same_project() || !ks_snapshot_pages()){
            bp_store_drop_snapshot();direct_status("Project changed - knobs not saved");return;
        }
        if(bp_ks.phase==KS_REF_SCAN){
            int state=prg_tick();
            if(state<0 || (!state && direct.job!=DR_IDLE)){bp_store_drop_snapshot();direct_status("Pack references unverified");}
            else if(!state && !direct.quiet && !direct.close_pending){bp_ks.phase=KS_ALLOC_SETTINGS;direct_begin(DR_KNOB_LIST);}
            return;
        }
        if(direct.job!=DR_KNOB_LIST){bp_store_drop_snapshot();direct_status("Knob SAVE cancelled");return;}
    }
    if(ks_snapshot_pages() && direct.job!=DR_KNOB_LIST && direct.job!=DR_KNOB_WRITE && direct.job!=DR_KNOB_NATIVE &&
       !(bp_ks.verify && (direct.job==DR_KNOB_READ || (direct.job==DR_IDLE && bp_ks.retry)))){
        bp_store_drop_snapshot();bp_ks.verify=bp_ks.retry=0;
        direct_status("Knob SAVE cancelled");cb_dirty=1;
    }
    if((bp_ks.verify==KS_CONFIRM || bp_ks.phase==KS_FINAL_SETTINGS) &&
       direct.job!=DR_KNOB_LIST && direct.job!=DR_KNOB_READ){
        /* A different direct job retired the confirmation. Do not claim
           success or end that other job, and never queue another write. */
        bp_ks.verify=bp_ks.retry=0;bp_ks.phase=KS_BEGIN;
        direct_status("Knob SAVE not verified");cb_dirty=1;
    }
    if(bp_store_clock_gate())return;
    if(direct.job==DR_KNOB_WRITE && bp_ks.phase==KS_STREAM){
        unsigned before=bp_ks.out;
        while(bp_ks.out<bp_ks.out_len && plat_midi_out_room(TO_USB)){
            unsigned left=bp_ks.out_len-bp_ks.out;
            uint8_t b0=ks_block_byte(bp_ks.out);
            uint8_t b1=left>1u?ks_block_byte(bp_ks.out+1):0u;
            uint8_t b2=left>2u?ks_block_byte(bp_ks.out+2):0u;
            plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);
            bp_ks.out+=left>3?3:left;
        }
        if(bp_ks.out!=before)direct.deadline=plat_ms()+4000;
        if(bp_ks.out>=bp_ks.out_len)bp_ks.phase=KS_BLOCK;
        return;
    }
    if(direct.job==DR_IDLE && bp_ks.retry && !direct.quiet){
        if(!bp_ks.verify){
            if(!direct.bp_mask){bp_store_cancel_recall();return;}
            if(lib_playing()){
                if(bp_ks.retry!=2)bp_store_defer_read();
                return;
            }
            if(bp_ks.retry==2 && !direct.explicit_stop)return;
        }
        bp_ks.retry=0;
        if(!ks_same_project()){
            bp_store_drop_snapshot();bp_ks.verify=0;return;
        }
        ks_start_read(bp_ks.tried);
    }
}
static void bp_store_failed(enum direct_job job){
    if(bp_ks.verify==KS_CONFIRM || bp_ks.phase==KS_FINAL_SETTINGS){ks_unverified();return;}
    if(job==DR_KNOB_READ){
        if(bp_ks.loaded==2){bp_store_drop_snapshot();return;}  /* old read cannot become ready */
        if(bp_ks.verify){
            if(ks_same_project() && !bp_ks.tried){bp_ks.tried=1;bp_ks.retry=1;return;}
            bp_store_drop_snapshot();bp_ks.verify=0;
            direct_status(ks_same_project()?"No readable backup: knobs not saved":"Project changed - knobs not saved");
            return;
        }
        bp_store_drop_snapshot();
        /* The newest didn't read: try the other once, else start from the defaults. */
        memset(bp_session_knobs,0,sizeof bp_session_knobs);
        if(!bp_ks.tried && bp_ks.slot[1]!=KS_NONE){bp_ks.tried=1;bp_ks.retry=1;return;}
        direct.bp_ready=1;
        ks_rows_observed=0;direct_status("Knob file unreadable: defaults");
    }else bp_store_drop_snapshot();
}
/* SAVE on the Buddy Play page. */
static void bp_store_save(void){
    if(bs_join_state>=BS_PARTS && bs_join_state<=BS_KNOBS){direct_status("Buddy SAVE in progress");return;}
    if(!direct.connected || direct.bp_ready!=2){direct_status("Turn PRESETS first");return;}
    if(!ks_same_project()){
        direct_status("Reload the Rhythm project to save");return;
    }
    if(direct.job!=DR_IDLE || direct.quiet || bp_ks.retry || ks_saving()){direct_status("Rhythm busy - try again");return;}
    if(lib_playing()){direct_status("Stop the Rhythm to save knobs");return;}
    if(!ks_capture_snapshot()){direct_status("Track RAM full - knobs not saved");return;}
    bp_ks.verify=0;bp_ks.phase=KS_SAVE_SETTINGS;
    direct_status("Checking Rhythm for SAVE");
    direct_begin(DR_KNOB_LIST);
}
