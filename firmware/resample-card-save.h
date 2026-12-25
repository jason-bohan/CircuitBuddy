/* SPDX-License-Identifier: MPL-2.0
 * Resample takes saved straight to the Rhythm card, over a take saved before (#669).
 *
 * With the Rhythm plugged into the FM-1's USB host port, SAVE on the Resample page
 * writes the current take into the Rhythm's loaded SD pack without the laptop. The
 * take is 22.05 kHz in RAM; the pack holds 48 kHz mono 16-bit WAVs, so each output
 * sample is a 4-point cubic between the take's samples, made as the file streams.
 *
 * The owner chose that only CircuitBuddy's own takes can be replaced: files named
 * "CB Take NN.wav". Every other sample in the pack is left alone. SAVE reads the pack
 * listing and offers "New slot" (the first empty slot, the next CB Take number) and
 * each CB Take in the pack. Assigned Resample lanes default to New slot, because a
 * previous Parts generation may refer to the exact bytes of any existing take.
 * An unchanged assigned take with a verified binding instead offers a read-only
 * recheck of its exact stored WAV by default; another copy is a SELECT choice.
 * If the pack is full, turn SEL explicitly before an overwrite. The standalone
 * sampler keeps the last verified local-take redo shortcut (REC, SAVE, SAVE).
 * Turn SEL to pick; SAVE again writes; any other button cancels.
 * Replacing keeps the slot and name, so every Rhythm pad or saved project that
 * uses the slot may be affected (in-place rewrite: bench result on #662).
 *
 * Before opening the write session, re-list the selected destination in the
 * verified pack. A changed destination or captured take requires a new pick.
 * A successful rename ACK only starts verification: list the original slot and
 * stream its WAV back, comparing the size and CRC of the bytes written.
 * The write is the file service's usual order: header with the size, 8 KB blocks
 * each acknowledged, the CRC, then the name. The CRC is kept as the bytes stream, so
 * nothing is buffered beyond one 7-byte group. REC is ignored while it writes; if the
 * take changes anyway the write stops (the slot may then hold a partial file).
 */
#define RS_UNPICKED 255u          /* a full pack needs an explicit replacement choice */
#define RS_MAX 16u                 /* CB Takes offered per pack */
#define RS_BLOCK 8192u
enum { RS_IDLE, RS_READING, RS_PICK, RS_BEGIN, RS_HEADER, RS_STREAM, RS_BLOCK_ACK, RS_CRC, RS_NAME, RS_VERIFY_NAMES, RS_VERIFY_READ, RS_FINAL_SETTINGS };
static struct {
    uint8_t phase,count,pick,empty,newnum,target,targetnum,track,pack,project;
    uint8_t slot[RS_MAX],num[RS_MAX];
    uint8_t last_pack,last_slot,last_num_plus1; /* 0: no verified local redo */
    uint8_t grp[7],glen,gi,maxnum,pending;
    uint8_t target_new,target_match; /* second listing: 0 absent, 1 matches, 2 refused */
    uint8_t block,reuse; /* 1 picker offers verified binding, 2 checking it */
    uint16_t revision;
    uint32_t frames,size;
    /* Directory-only bitmap of all 00..99 take numbers. It shares
       the writer's cursors, which are reinitialized before streaming. */
    union {
        uint8_t used_num[13];
        struct {
            uint16_t block_len,wire,wire_len;
            int16_t cached;
            uint32_t pos,crc,cached_at;
        };
    };
} rs PLAT_POOL;

#include "song-native-deps.h"
enum { RSG_LIST=1,RSG_NATIVE,RSG_RELIST,RSG_SEALED };
struct rs_pack_guard {
    uint16_t scratch;
    uint8_t refs[16],projects[8],again[8],dir_crc[4],again_crc[4];
    uint8_t stage,reading,expected,rows,last,project,checked,total;
};
_Static_assert(sizeof(struct rs_pack_guard)<=TRACK_BLOCK*2,"take pack guard fits one page");
static uint16_t rs_guard_page=HP_NONE;
static struct rs_pack_guard *rs_guard(void){return rs_guard_page==HP_NONE?0:(struct rs_pack_guard *)track_pcm[rs_guard_page];}
static void rs_guard_release(void){
    struct rs_pack_guard *g=rs_guard();
    if(!g)return;
    if(g->scratch!=HP_NONE)hp_give(g->scratch);
    hp_give(rs_guard_page);rs_guard_page=HP_NONE;
}
static int rs_busy(void){return rs.phase>=RS_BEGIN;}
static int rs_picking(void){return rs.phase==RS_PICK;}
static int rs_reading(void){return rs.phase==RS_READING;}
static int rs_verifying(void){return rs.phase>=RS_VERIFY_NAMES;}
static unsigned rs_verify_slot(void){return rs.target;}
static unsigned rs_verify_size(void){return rs.size;}
static int rs_take_unchanged(void){
    const struct track_clip *c=&track_clips[rs.track];
    return rs.frames && c->revision==rs.revision && c->frames==rs.frames;
}

/* A verified assigned take already has its exact saved WAV identity.
   Rechecking must not serialize the RAM PCM again (especially after a
   downsampled recall), or change the saved binding. */
static int rs_ref_available(void){
    if(rs.track>=TRACK_LOCAL || track_kind[rs.track]!=3 || !rs_take_unchanged() ||
       !rs.project || !direct.known_project || direct.parts_parked || rs.project!=direct.project+1u)return 0;
    const uint8_t *r=track_clips[rs.track].ref;
    return r[0] && r[0]<=128 && !(r[3]&TAKE_REF_PENDING);
}
static uint32_t rs_ref_size(const uint8_t *r){return r[1]|(uint32_t)r[2]<<8|(uint32_t)r[3]<<16;}
static uint32_t rs_ref_crc(const uint8_t *r){return r[4]|(uint32_t)r[5]<<8|(uint32_t)r[6]<<16|(uint32_t)r[7]<<24;}
static int rs_recheck_valid(void){
    if(!rs_ref_available())return 0;
    const uint8_t *r=track_clips[rs.track].ref;
    return r[0]==rs.target+1u && rs.size==rs_ref_size(r) && rs.crc==~rs_ref_crc(r);
}

/* A slot can be occupied by a different named CB Take between saves.
   The implicit local redo is for the last verified pack/slot/number,
   not whichever new occupant happens to be offered in that slot. */
static int rs_last_matches(unsigned id,unsigned num){
    return rs.track==TRACK_LOCAL && rs.last_pack==rs.pack &&
        id==rs.last_slot && rs.last_num_plus1==num+1u;
}

/* ---- listing: "NN_CB Take MM.wav" ---- */
static int rs_number(const uint8_t *s,unsigned len){
    unsigned i=0;
    while(i<len && s[i]>='0' && s[i]<='9')i++;
    if(i && i<len && s[i]=='_')i++;else i=0;
    while(len>i && !s[len-1])len--;
    static const char want[]="cb take ";
    if(len-i!=14)return -1;
    const uint8_t *p=s+i;
    for(unsigned j=0;j<8;j++)if((p[j]|32)!=(unsigned)want[j] && !(want[j]==' ' && p[j]==' '))return -1;
    if(p[8]<'0' || p[8]>'9' || p[9]<'0' || p[9]>'9')return -1;
    if(p[10]!='.' || (p[11]|32)!='w' || (p[12]|32)!='a' || (p[13]|32)!='v')return -1;
    return (p[8]-'0')*10+(p[9]-'0');
}
static void rs_name(unsigned id,const uint8_t *s,unsigned len){
    if(id>=128)return;
    int num=rs_number(s,len);
    if(rs.phase==RS_VERIFY_NAMES){
        if(id==rs.target){
            if(num!=rs.targetnum)rs.target_match=2;
            else if(rs.target_match!=2)rs.target_match=1;
        }
        return;
    }
    if(rs.pending==2){
        /* A full second directory read must still prove the selected slot.
           Never substitute another slot, or accept an occupied new slot. */
        if(id==rs.target){
            if(rs.target_new || num!=rs.targetnum)rs.target_match=2;
            else if(rs.target_match!=2)rs.target_match=1;
        }else if(rs.target_new && num==rs.targetnum)rs.target_match=2;
        return;
    }
    if(num<0 || rs.phase!=RS_READING)return;
    rs.used_num[num/8]|=(uint8_t)(1u<<(num%8));
    if((unsigned)num>rs.maxnum)rs.maxnum=(uint8_t)num;
    /* A bounded display list must not hide numbers from New slot.
       Keep the verified local redo entry even if it is past that list. */
    unsigned k=rs.count;
    if(k<RS_MAX)rs.count++;
    else if(rs_last_matches(id,(unsigned)num))k=RS_MAX-1;
    else return;
    rs.slot[k]=(uint8_t)id;rs.num[k]=(uint8_t)num;
}
/* What SAVE would do with the current pick, for the Resample page. */
static void rs_describe(void){
    char *o=cb_save_status;unsigned n=0;
    const char *verb;unsigned slot,num;
    if(rs.pick==RS_UNPICKED){
        const char *reason=rs.newnum?"Pack full - turn SEL to replace":"Take names full - turn SEL to replace";
        cb_copy(o,sizeof cb_save_status,(const uint8_t *)reason,sizeof cb_save_status-1);cb_dirty=1;return;
    }
    if(rs.reuse==1 && rs.pick==0){
        if(!rs_ref_available()){
            cb_copy(o,sizeof cb_save_status,(const uint8_t *)"Take changed - press SAVE again",32);cb_dirty=1;return;
        }
        slot=track_clips[rs.track].ref[0]-1u;
        for(const char *c="Verify saved slot ";*c;c++)o[n++]=*c;
        if(slot>=100)o[n++]=(char)('0'+slot/100);
        o[n++]=(char)('0'+slot/10%10);o[n++]=(char)('0'+slot%10);
        for(const char *c=" - SEL other, SAVE checks";*c;c++)o[n++]=*c;
        o[n]=0;cb_dirty=1;return;
    }
    unsigned pick=rs.pick-(rs.reuse==1);
    if(pick==0 && rs.empty<128){verb="New slot ";slot=rs.empty;num=rs.newnum;}
    else{unsigned k=pick-(rs.empty<128);verb="Replace ";slot=rs.slot[k];num=rs.num[k];}
    for(const char *c=verb;*c;c++)o[n++]=*c;
    if(slot>=100)o[n++]=(char)('0'+slot/100);
    o[n++]=(char)('0'+slot/10%10);o[n++]=(char)('0'+slot%10);
    for(const char *c="_CB Take ";*c;c++)o[n++]=*c;
    o[n++]=(char)('0'+num/10);o[n++]=(char)('0'+num%10);
    for(const char *c=" - SEL turn picks, SAVE writes";*c;c++)o[n++]=*c;
    o[n]=0;cb_dirty=1;
}
static unsigned rs_choices(void){return rs.count+(rs.empty<128)+(rs.reuse==1);}
/* The picker is fast and provisional. Only a confirmed New slot leases
 * this bounded scan, never verified readback or explicit replacement.
 * After observing every saved native file, repeat the directory and the
 * existing settings/PCM preflight. Unobservable concurrent edits and
 * unsaved native RAM are not claimed as verified. */
static void rs_guard_wait(struct rs_pack_guard *g,unsigned stage){
    direct_end();direct.quiet=plat_ms()+250;
    g->stage=(uint8_t)stage;g->reading=0;
}
static void rs_guard_start(void){
    if((rs_guard_page=hp_lease())==HP_NONE){direct_fail("Track RAM full - keep take");return;}
    struct rs_pack_guard *g=rs_guard();
    memset(g,0,sizeof *g);g->scratch=hp_lease();g->expected=255;
    if(g->scratch==HP_NONE){direct_fail("Track RAM full - keep take");return;}
    memset(g->dir_crc,255,4);memset(g->again_crc,255,4);
    rs_guard_wait(g,RSG_LIST);
    cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)"Checking pack sample references",sizeof cb_save_status-1);cb_dirty=1;
}
static int rs_guard_has(const uint8_t *map,unsigned slot){return !!(map[slot/8]&(1u<<(slot%8)));}
static void rs_guard_next(struct rs_pack_guard *g){
    while(g->project<64 && !rs_guard_has(g->projects,g->project))g->project++;
    if(g->project==64){
        hp_give(g->scratch);g->scratch=HP_NONE;
        g->expected=255;g->rows=g->last=0;rs_guard_wait(g,RSG_RELIST);return;
    }
    memset(track_pcm[g->scratch],0,sizeof(struct song_native_deps));
    char *o=cb_save_status;unsigned n=0,a=g->checked+1u,b=g->total;
    for(const char *c="Checking project refs ";*c;c++)o[n++]=*c;
    o[n++]=(char)('0'+a/10u);o[n++]=(char)('0'+a%10u);o[n++]='/';
    o[n++]=(char)('0'+b/10u);o[n++]=(char)('0'+b%10u);o[n]=0;cb_dirty=1;
    rs_guard_wait(g,RSG_NATIVE);
}
static void rs_guard_crc_byte(uint8_t *crc,unsigned b){
    uint32_t v=cb_crc32_byte(direct_le32(crc),(uint8_t)b);
    for(unsigned i=0;i<4;i++)crc[i]=(uint8_t)(v>>(8*i));
}
static void rs_guard_directory(const uint8_t *h,unsigned n){
    struct rs_pack_guard *g=rs_guard();
    if(!g || (g->stage!=RSG_LIST && g->stage!=RSG_RELIST)){direct_fail("Pack references unavailable");return;}
    if(n<10 || h[8]!=3 || h[9]!=rs.pack)return;
    unsigned again=g->stage==RSG_RELIST;
    if(h[7]==11){
        if(n!=12 || g->expected!=255 || h[10]+128u*h[11]>64){direct_fail("Invalid project directory");return;}
        g->expected=(uint8_t)(h[10]+128u*h[11]);
    }else if(h[7]==12){
        if(n<=11 || n>sizeof direct.header || g->expected==255 || g->rows>=g->expected){direct_fail("Invalid project directory");return;}
        unsigned slot=h[10],end=n;
        while(end>11 && !h[end-1])end--;
        if(slot>=64 || (g->rows && slot<=g->last) || end==11 || end-11>48){direct_fail("Invalid project directory");return;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){direct_fail("Invalid project directory");return;}
        uint8_t *map=again?g->again:g->projects,*crc=again?g->again_crc:g->dir_crc;
        map[slot/8]|=(uint8_t)(1u<<(slot%8));g->last=(uint8_t)slot;g->rows++;
        rs_guard_crc_byte(crc,slot);rs_guard_crc_byte(crc,end-11);
        for(unsigned i=11;i<end;i++)rs_guard_crc_byte(crc,h[i]);
    }else return;
    direct.deadline=plat_ms()+4000;
    if(g->expected!=g->rows)return;
    if(again){
        if(g->checked!=g->total || g->rows!=g->total || memcmp(g->projects,g->again,8) || memcmp(g->dir_crc,g->again_crc,4)){
            direct_fail("Project directory changed");return;
        }
        rs_guard_wait(g,RSG_SEALED);rs.pending=1;return;
    }
    g->total=g->rows;g->project=0;rs_guard_next(g);
}
static unsigned rs_guard_slot(void){struct rs_pack_guard *g=rs_guard();return g?g->project:255;}
static void rs_guard_byte(unsigned pos,uint8_t b){
    struct rs_pack_guard *g=rs_guard();
    if(g && g->stage==RSG_NATIVE && g->scratch!=HP_NONE)snd_byte((struct song_native_deps *)track_pcm[g->scratch],pos,b);
}
static int rs_guard_native_done(void){
    struct rs_pack_guard *g=rs_guard();
    if(!g || g->stage!=RSG_NATIVE || g->scratch==HP_NONE)return 0;
    struct song_native_deps *d=(struct song_native_deps *)track_pcm[g->scratch];
    if(!snd_valid(d) || d->unknown_flips)return 0;
    for(unsigned i=0;i<8;i++){
        unsigned slot=d->base[i];
        if(slot>=128 && slot!=255)return 0;
        if(slot<128)g->refs[slot/8]|=(uint8_t)(1u<<(slot%8));
    }
    for(unsigned i=0;i<16;i++)g->refs[i]|=d->flips[i];
    g->checked++;g->project++;rs_guard_next(g);return 1;
}
static void rs_stop(const char *why);
static int rs_guard_poll(void){
    struct rs_pack_guard *g=rs_guard();
    if(!g)return 0;
    if(!direct.connected || !direct.have_pack || direct.pack!=rs.pack || !rs_take_unchanged() ||
       (rs.track!=TRACK_LOCAL && rs.project!=(direct.known_project && !direct.parts_parked?direct.project+1u:0u))){
        if(rs_guard_job() || direct.job==DR_TAKE_SETTINGS || direct.job==DR_TAKE_LIST)direct_fail("Take or project changed");
        else rs_stop("Take or project changed");
        return 1;
    }
    if(g->stage==RSG_SEALED)return 0;
    if(g->reading){
        if(!rs_guard_job())rs_stop("Reference read interrupted");
        return 1;
    }
    if(direct.job!=DR_IDLE){rs_stop("Rhythm busy - keep take");return 1;}
    if(direct.quiet || direct.close_pending)return 1;
    g->reading=1;
    direct_begin(g->stage==RSG_NATIVE?DR_TAKE_REF_READ:DR_TAKE_REF_LIST);
    return 1;
}
static void rs_list_done(void){
    if(rs.phase==RS_VERIFY_NAMES){
        if(rs.target_match!=1 || !direct.have_pack || direct.pack!=rs.pack || lib_playing()){
            direct_fail("Take name not verified");return;
        }
        rs.phase=RS_VERIFY_READ;
        direct_begin(DR_TAKE_VERIFY);
        if(direct.job!=DR_TAKE_VERIFY && rs.phase!=RS_IDLE)rs_failed();
        return;
    }
    if(rs.pending==2){
        unsigned ok=rs.target_new ? rs.target_match==0 && !(direct.seen[rs.target/8]&(1u<<(rs.target%8))) : rs.target_match==1;
        if(!ok || !direct.have_pack || direct.pack!=rs.pack){direct_fail("Save slot changed - press SAVE again");return;}
        if(!rs_take_unchanged() || (rs.track!=TRACK_LOCAL && rs.project!=(direct.known_project && !direct.parts_parked?direct.project+1u:0u))){direct_fail("Take changed - press SAVE again");return;}
        if(lib_playing()){direct_fail("Stop the Rhythm to save a take");return;}
        if(rs.target_new){
            struct rs_pack_guard *g=rs_guard();
            if(!g){rs_guard_start();return;}
            if(g->stage!=RSG_SEALED){direct_fail("Pack references unverified");return;}
            if(rs_guard_has(g->refs,rs.target)){
                rs.empty=255;
                for(unsigned id=0;id<128;id++)
                    if(!((g->refs[id/8]|direct.seen[id/8])&(1u<<(id%8)))){rs.empty=(uint8_t)id;break;}
                direct_end();direct.quiet=plat_ms()+250;rs_guard_release();rs.pending=0;
                if(!rs_choices()){rs_stop("No unreferenced slot - keep take");return;}
                rs.pick=rs.empty<128?0:RS_UNPICKED;rs.phase=RS_PICK;
                rs_describe();direct_status("Referenced slot - confirm new choice");return;
            }
            rs_guard_release();
        }
        rs.pending=0;
        direct.bp_listed=0;   /* the write may replace a Buddy WAV: list the pack again */
        direct_begin(DR_TAKE_WRITE);
        if(direct.job!=DR_TAKE_WRITE)rs_failed();
        return;
    }
    direct_end();direct.quiet=plat_ms()+250;
    if(rs.phase!=RS_READING)return;   /* cancelled while the listing came in */
    rs.empty=255;
    for(unsigned id=0;id<128 && rs.empty==255;id++)
        if(!(direct.seen[id/8]&(1u<<(id%8))))rs.empty=(uint8_t)id;
    rs.reuse=(uint8_t)!!rs_ref_available();
    if(!rs_choices()){
        rs.phase=RS_IDLE;
        cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)"Pack full: no empty slot or CB Take",35);cb_dirty=1;
        return;
    }
    /* Count through the entire pack, not just the 16 displayed choices.
       If 01..99 are all used, a physical empty slot is not a New choice. */
    unsigned num=rs.maxnum;
    rs.newnum=0;
    for(unsigned tries=0;tries<99;tries++){
        num=num%99u+1u;
        if(!(rs.used_num[num/8]&(1u<<(num%8)))){rs.newnum=(uint8_t)num;break;}
    }
    if(!rs.newnum)rs.empty=255;
    rs.pick=rs.reuse || rs.empty<128?0:RS_UNPICKED;
    /* An assigned take can be referenced by saved projects other than this
       one (including either backup generation). Never default to replacing
       one. Only an explicitly verified local sampler write enables redo. */
    for(unsigned k=0;k<rs.count;k++)if(rs_last_matches(rs.slot[k],rs.num[k]))
        rs.pick=(uint8_t)(k+(rs.empty<128));
    rs.phase=RS_PICK;rs_describe();
}

/* ---- the file: 44-byte header, then the take at 48 kHz ---- */
static int16_t rs_take(int i){
    if(i<0)i=0;
    if((uint32_t)i>=rs.frames)i=(int)rs.frames-1;
    return *track_at(rs.track,(unsigned)i);
}
static int16_t rs_sample(uint32_t j){
    uint32_t p=j*147u;int i=(int)(p/320u);float t=(float)(p%320u)*(1.0f/320.0f);
    float a=rs_take(i-1),b=rs_take(i),c=rs_take(i+1),d=rs_take(i+2);
    float v=b+.5f*t*(c-a+t*(2.f*a-5.f*b+4.f*c-d+t*(3.f*(b-c)+d-a)));
    return (int16_t)(v>32767.f?32767:v<-32768.f?-32768:(int)v);
}
static uint8_t rs_file_byte(uint32_t pos){
    static const uint8_t fmt[16]={1,0,1,0,0x80,0xbb,0,0,0,0x77,1,0,2,0,16,0};
    if(pos<4)return (uint8_t)"RIFF"[pos];
    if(pos<8)return (uint8_t)((rs.size-8u)>>(8*(pos-4)));
    if(pos<16)return (uint8_t)"WAVEfmt "[pos-8];
    if(pos<20)return pos==16?16:0;
    if(pos<36)return fmt[pos-20];
    if(pos<40)return (uint8_t)"data"[pos-36];
    if(pos<44)return (uint8_t)((rs.size-44u)>>(8*(pos-40)));
    uint32_t j=(pos-44u)/2u;
    if(rs.cached_at!=j+1u){rs.cached=rs_sample(j);rs.cached_at=j+1u;}
    return (uint8_t)((uint16_t)rs.cached>>(8*((pos-44u)&1u)));
}
/* ---- wire ---- */
static int rs_send(const uint8_t *body,unsigned len){
    uint8_t msg[48];
    if(len+8u>sizeof msg)return 0;
    memcpy(msg,direct_prefix,7);memcpy(msg+7,body,len);msg[7+len]=247;
    return direct_usb_frame(msg,len+8u);
}
static void rs_digits(uint8_t *o,uint32_t v){cb_encode_u32_nibbles(o,v);}
static int rs_header(void){
    uint8_t b[1+8+3+1+8];
    b[0]=1;rs_digits(b+1,0);b[9]=5;b[10]=rs.pack;b[11]=rs.target;b[12]=1;
    rs_digits(b+13,rs.size);
    return rs_send(b,sizeof b);
}
static void rs_start_block(void){
    rs.block++;
    rs.block_len=(uint16_t)(rs.size-rs.pos<RS_BLOCK?rs.size-rs.pos:RS_BLOCK);
    rs.wire=0;rs.wire_len=(uint16_t)(19u+rs.block_len+(rs.block_len+6u)/7u+1u);
    rs.glen=rs.gi=0;
    rs.phase=RS_STREAM;
}
/* The next byte of the current block's message: prefix, 02, counter, file, 7-in-8 data, F7. */
static uint8_t rs_wire_byte(void){
    unsigned i=rs.wire++;
    if(i<7)return direct_prefix[i];
    if(i==7)return 2;
    if(i<16){uint8_t d[8];rs_digits(d,rs.block);return d[i-8];}
    if(i==16)return 5;
    if(i==17)return rs.pack;
    if(i==18)return rs.target;
    if(i+1u>=rs.wire_len)return 247;
    if(rs.gi>rs.glen || !rs.glen){
        uint32_t left=(rs.block-1u)*RS_BLOCK+rs.block_len-rs.pos;
        rs.glen=(uint8_t)(left<7?left:7);rs.gi=0;
        uint8_t mask=0;uint32_t crc=rs.crc;
        for(unsigned b=0;b<rs.glen;b++){
            uint8_t v=rs_file_byte(rs.pos++);
            rs.grp[b]=v;mask|=(uint8_t)((v>>7)<<b);
            crc=cb_crc32_byte(crc,v);
        }
        rs.crc=crc;rs.gi=1;
        return mask;
    }
    return rs.grp[rs.gi++ -1u]&127u;
}
static int rs_crc_msg(void){
    uint8_t m[1+8+3+8];
    m[0]=3;rs_digits(m+1,rs.block+1u);m[9]=5;m[10]=rs.pack;m[11]=rs.target;rs_digits(m+12,~rs.crc);
    return rs_send(m,sizeof m);
}
static int rs_rename(void){
    /* "TT_CB Take NN.wav" */
    uint8_t m[4+18];
    unsigned t=rs.target,o=4;
    m[0]=7;m[1]=5;m[2]=rs.pack;m[3]=(uint8_t)t;
    if(t>=100)m[o++]=(uint8_t)('0'+t/100u);
    m[o++]=(uint8_t)('0'+t/10u%10u);m[o++]=(uint8_t)('0'+t%10u);
    for(const char *c="_CB Take ";*c;c++)m[o++]=(uint8_t)*c;
    m[o++]=(uint8_t)('0'+rs.targetnum/10u);m[o++]=(uint8_t)('0'+rs.targetnum%10u);
    for(const char *c=".wav";*c;c++)m[o++]=(uint8_t)*c;
    return rs_send(m,o);
}
static void rs_progress(void){
    char *o=cb_save_status;unsigned n=0,pct=(unsigned)(rs.pos/(rs.size/100u+1u));
    for(const char *c="Writing take to Rhythm ";*c;c++)o[n++]=*c;
    if(pct>=100)o[n++]='1';
    if(pct>=10)o[n++]=(char)('0'+pct/10%10);
    o[n++]=(char)('0'+pct%10);o[n++]='%';o[n]=0;cb_dirty=1;
}
static void rs_stop(const char *why){
    rs_guard_release();rs.pending=0;rs.phase=RS_IDLE;
    cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)why,sizeof cb_save_status-1);cb_dirty=1;
}
static void rs_reply(const uint8_t *h,unsigned n){
    if(h[7]==5){direct_fail("Rhythm refused the take");return;}
    if(h[7]!=4)return;
    const uint8_t file[3]={5,rs.pack,rs.target};
    uint8_t want[8];
    unsigned phase=rs.phase;
    if(phase==RS_STREAM)return;  /* an unfinished block cannot be acknowledged */
    if(phase==RS_HEADER || phase==RS_BLOCK_ACK || phase==RS_CRC){
        rs_digits(want,phase==RS_HEADER?0u:phase==RS_BLOCK_ACK?rs.block:rs.block+1u);
        if(n<19 || memcmp(h+8,want,8) || memcmp(h+16,file,3))return;
    }
    direct.deadline=plat_ms()+4000;
    switch(phase){
    case RS_BEGIN:
        if(!direct.have_pack || direct.pack!=rs.pack){direct_fail("Rhythm changed - press SAVE again");return;}
        if(lib_playing()){direct_fail("Stop the Rhythm to save a take");return;}
        if(!rs_take_unchanged() || (rs.track!=TRACK_LOCAL && rs.project!=(direct.known_project && !direct.parts_parked?direct.project+1u:0u))){direct_fail("Take changed - press SAVE again");return;}
        if(!rs_header()){direct_fail("USB busy - take not saved");return;}
        rs.phase=RS_HEADER;break;
    case RS_HEADER:
        rs.pos=0;rs.block=0;rs.crc=~0u;rs.cached_at=0;rs_start_block();break;
    case RS_BLOCK_ACK:
        if(rs.pos<rs.size){rs_start_block();rs_progress();break;}
        if(!rs_crc_msg()){direct_fail("USB busy - take not finished");return;}
        rs.phase=RS_CRC;break;
    case RS_CRC:
        if(!rs_rename()){direct_fail("USB busy - take not named");return;}
        rs.phase=RS_NAME;break;
    case RS_NAME:
        /* Rename ACK is not persistence proof. Read the actual named WAV back. */
        rs.phase=RS_VERIFY_NAMES;rs.target_match=0;
        if(!direct.have_pack || direct.pack!=rs.pack || lib_playing()){
            direct_fail("Take save not verified");return;
        }
        cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)"Verifying saved take",20);cb_dirty=1;
        direct_begin(DR_TAKE_LIST);
        if(direct.job!=DR_TAKE_LIST && rs.phase!=RS_IDLE)rs_failed();
        break;
    default: break;
    }
}
/* Generic file reader checked framing, counters and returned checksum.
   Compare against the exact size and CRC of the bytes we wrote. */
static int rs_verify_done(void){
    if(rs.phase!=RS_VERIFY_READ || !direct.have_pack || direct.pack!=rs.pack || lib_playing() ||
       direct.declared!=rs.size || direct.crc!=rs.crc)return 0;
    if(rs.reuse==2 && !rs_recheck_valid())return 0;
    rs.phase=RS_FINAL_SETTINGS;
    direct_begin(DR_TAKE_SETTINGS);
    if(direct.job!=DR_TAKE_SETTINGS && rs.phase!=RS_IDLE)rs_failed();
    return 1;
}
static int rs_verify_publish(void){
    if(rs.phase!=RS_FINAL_SETTINGS || !direct.have_pack || direct.pack!=rs.pack || lib_playing())return 0;
    if(rs.reuse==2){
        if(!rs_recheck_valid())return 0;
        direct_end();direct.quiet=plat_ms()+250;
        rs.phase=RS_IDLE;rs.reuse=0;
        cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)"Saved slot verified",20);
        direct_status("Saved take verified");cb_dirty=1;return 1;
    }
    rs.last_pack=rs.pack;rs.last_slot=rs.target;
    rs.last_num_plus1=rs.track==TRACK_LOCAL?(uint8_t)(rs.targetnum+1u):0;
    /* Bind only the exact verified bytes of this current assigned take,
       with an applied project at confirmation AND verification. */
    if(rs.track<6 && track_kind[rs.track]==3 && rs_take_unchanged() &&
       rs.project && direct.known_project && !direct.parts_parked &&
       rs.project==direct.project+1u){
        uint8_t *r=track_clips[rs.track].ref;
        r[0]=(uint8_t)(rs.target+1u);
        for(unsigned k=0;k<3;k++)r[1+k]=(uint8_t)(rs.size>>(8*k));
        for(unsigned k=0;k<4;k++)r[4+k]=(uint8_t)(~rs.crc>>(8*k));
    }
    direct_end();direct.quiet=plat_ms()+250;
    rs.phase=RS_IDLE;
    char *o=cb_save_status;unsigned k=0,t=rs.target;
    for(const char *c="Saved ";*c;c++)o[k++]=*c;
    if(t>=100)o[k++]=(char)('0'+t/100);
    o[k++]=(char)('0'+t/10%10);o[k++]=(char)('0'+t%10);
    for(const char *c="_CB Take ";*c;c++)o[k++]=*c;
    o[k++]=(char)('0'+rs.targetnum/10);o[k++]=(char)('0'+rs.targetnum%10);o[k]=0;
    direct_status("Take saved to Rhythm");cb_dirty=1;
    return 1;
}
/* Cancel reads and unopened writes without advancing the active write stream. */
static int rs_clock_gate(void){
    if(rs_verifying() && (!direct.have_pack || direct.pack!=rs.pack || lib_playing() ||
       (rs.reuse==2 && !rs_recheck_valid()))){
        direct_fail("Take save not verified");return 1;
    }
    /* Do not start or continue a pre-write read when the Rhythm is playing.
       Once the write header has been sent, preserve its explicit destination. */
    if((rs.phase==RS_READING || rs.pending || (rs.phase==RS_BEGIN && direct.job==DR_TAKE_WRITE)) && lib_playing()){
        if((direct.job>=DR_TAKE_SETTINGS && direct.job<=DR_TAKE_WRITE) || rs_guard_job())direct_fail("Stop the Rhythm to save a take");
        else{rs.pending=0;rs_stop("Stop the Rhythm to save a take");}
        return 1;
    }
    return 0;
}
/* Each frame: stream the current block as room allows. */
static void rs_poll(void){
    if(rs_verifying() && direct.job!=(rs.phase==RS_VERIFY_NAMES?DR_TAKE_LIST:rs.phase==RS_FINAL_SETTINGS?DR_TAKE_SETTINGS:DR_TAKE_VERIFY)){
        rs_failed();return;   /* an interrupted read can never prove the write */
    }
    if(rs_clock_gate() || rs_guard_poll())return;
    if(rs.pending==1){
        if(direct.job!=DR_IDLE || direct.quiet)return;
        /* The picker can be open long enough to miss a pack change. Verify
           its listing's pack again before opening a write session. */
        direct_begin(DR_TAKE_SETTINGS);
        if(direct.job!=DR_TAKE_SETTINGS)rs_failed();
        return;
    }
    if(direct.job!=DR_TAKE_WRITE || rs.phase!=RS_STREAM)return;
    struct track_clip *c=&track_clips[rs.track];
    if(c->revision!=rs.revision || c->frames!=rs.frames){direct_fail("Take changed - slot may be partial");return;}
    unsigned before=rs.wire;
    while(rs.wire<rs.wire_len && plat_midi_out_room(TO_USB)){
        unsigned left=rs.wire_len-rs.wire;
        uint8_t b0=rs_wire_byte();
        uint8_t b1=left>1u?rs_wire_byte():0u;
        uint8_t b2=left>2u?rs_wire_byte():0u;
        plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);
    }
    if(rs.wire!=before)direct.deadline=plat_ms()+4000;
    if(rs.wire>=rs.wire_len)rs.phase=RS_BLOCK_ACK;
}
static void rs_failed(void){
    rs_guard_release();
    unsigned unverified=rs.phase>=RS_HEADER;
    rs.pending=0;rs.phase=RS_IDLE;
    if(rs.reuse==2){
        rs.reuse=0;
        cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)"Saved slot unverified - keep take",34);
        direct_status("Saved take not verified");
    }else if(unverified){
        /* A write may already have committed. Name the candidate; don't imply
           that the old WAV survived, or encourage another blind SAVE. */
        char *o=cb_save_status;unsigned k=0,t=rs.target;
        for(const char *c="Slot ";*c;c++)o[k++]=*c;
        if(t>=100)o[k++]=(char)('0'+t/100);
        o[k++]=(char)('0'+t/10%10);o[k++]=(char)('0'+t%10);
        for(const char *c=" unverified - keep take";*c;c++)o[k++]=*c;
        o[k]=0;
    }else cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)direct.status,sizeof cb_save_status-1);
    cb_dirty=1;
}
/* Unplugged: forget everything, the next Rhythm may hold another card. */
static void rs_reset(void){
    rs_guard_release();
    if(rs.phase>=RS_HEADER)rs_failed();
    else if(rs.phase!=RS_IDLE){cb_save_status[0]=0;cb_dirty=1;}
    memset(&rs,0,sizeof rs);
}
/* The pack or the link changed under a pick: start again from SAVE. */
static void rs_cancel(void){
    if(rs.phase==RS_PICK || rs.phase==RS_READING){rs.phase=RS_IDLE;cb_save_status[0]=0;cb_dirty=1;}
    if(rs.pending){rs.pending=0;rs_stop("Rhythm changed - press SAVE again");}
}

/* The first SAVE merely reads destinations. A local Play can cancel this
 * without losing the take, but file END must be queued before Start.
 * Confirmed SAVE is handled by rs_busy() in the transport guard. */
static void rs_prepare_play(void){
    if(rs.phase==RS_READING &&
       (direct.job==DR_TAKE_SETTINGS || direct.job==DR_TAKE_LIST))
        direct_fail("Stop the Rhythm to save a take");
}

/* SAVE on the Resample (or Wave) page. Without the Rhythm on the FM-1's USB host
   port, the laptop bridge names and saves the take as before. */
static void rs_save_pressed(void){
    if(!direct.connected){cb_offer_take();return;}
    if(cb_record || !cb_take_count)return;
    if((rs.phase==RS_PICK || rs.phase==RS_IDLE) && lib_playing()){
        rs_stop("Stop the Rhythm to save a take");return;
    }
    if(rs.phase==RS_PICK){
        if(rs.track!=track_focus || !rs_take_unchanged() ||
           (rs.track!=TRACK_LOCAL && rs.project!=(direct.known_project && !direct.parts_parked?direct.project+1u:0u))){
            rs_stop("Take changed - press SAVE again");return;
        }
        if(rs.pick==RS_UNPICKED){rs_describe();return;}
        if(rs.reuse==1 && rs.pick==0){
            if(!rs_ref_available()){rs_stop("Take changed - press SAVE again");return;}
            const uint8_t *r=track_clips[rs.track].ref;
            rs.target=r[0]-1u;rs.size=rs_ref_size(r);rs.crc=~rs_ref_crc(r);
            rs.reuse=2;rs.phase=RS_BEGIN;rs.pending=1;
            cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)"Verifying saved take",20);cb_dirty=1;
            return;
        }
        unsigned k=rs.pick-(rs.reuse==1);
        rs.reuse=0;
        rs.target_new=(uint8_t)(k==0 && rs.empty<128);
        if(k==0 && rs.empty<128){rs.target=rs.empty;rs.targetnum=rs.newnum;}
        else{k-=rs.empty<128;rs.target=rs.slot[k];rs.targetnum=rs.num[k];}
        uint32_t out=rs.frames*320u/147u;   /* the take at 48 kHz */
        rs.size=44u+2u*(out?out:1u);
        /* Starts from rs_poll once the link is quiet after the listing. */
        rs.phase=RS_BEGIN;rs.pending=1;rs.pos=0;rs_progress();
        return;
    }
    if(rs.phase!=RS_IDLE)return;
    if(direct.job!=DR_IDLE || direct.quiet){rs_stop("Rhythm busy - press SAVE again");return;}
    rs_stop("Reading the Rhythm pack");
    struct track_clip *c=&track_clips[track_focus];
    rs.track=(uint8_t)track_focus;rs.revision=c->revision;rs.frames=c->frames;
    rs.project=direct.known_project && !direct.parts_parked?(uint8_t)(direct.project+1u):0;
    rs.count=0;rs.maxnum=0;rs.reuse=0;memset(rs.used_num,0,sizeof rs.used_num);rs.phase=RS_READING;
    direct_begin(DR_TAKE_SETTINGS);
}
/* The Rhythm told us its pack: list it, unless it is the factory pack (no SD). */
static void rs_settings_done(void){
    if(rs.phase==RS_FINAL_SETTINGS){
        if(!rs_verify_publish())direct_fail("Take save not verified");
        return;
    }
    if(rs.pending){
        if(direct.pack!=rs.pack){direct_fail("Rhythm changed - press SAVE again");return;}
        if(lib_playing()){direct_fail("Stop the Rhythm to save a take");return;}
        if(rs.reuse==2){
            if(!rs_recheck_valid()){direct_fail("Take changed - press SAVE again");return;}
            rs.pending=0;rs.phase=RS_VERIFY_READ;
            direct_begin(DR_TAKE_VERIFY);
            if(direct.job!=DR_TAKE_VERIFY && rs.phase!=RS_IDLE)rs_failed();
            return;
        }
        rs.pending=2;rs.target_match=0;
        direct_begin(DR_TAKE_LIST);
        if(direct.job!=DR_TAKE_LIST)rs_failed();
        return;
    }
    if(rs.phase!=RS_READING){direct_end();return;}
    /* The settings reply can follow external Start in the same USB drain. */
    if(lib_playing()){direct_fail("Stop the Rhythm to save a take");return;}
    if(!direct.pack){direct_fail("Load an SD pack on the Rhythm");return;}
    rs.pack=direct.pack;
    direct_begin(DR_TAKE_LIST);
}
/* Resample page input while picking or writing: 1 when it was consumed. */
static int rs_input(unsigned push,int sel){
    if(rs_busy()){
        /* No new take while this one streams; navigation is fine. */
        return (push&((1u<<B_REC)|(1u<<B_SAVE)))!=0;
    }
    if(rs.phase!=RS_PICK)return 0;
    if(cb_page!=CB_RESAMPLE && cb_page!=CB_WAVE){rs_cancel();return 0;}
    if(sel){
        int n=(int)rs_choices(),p=(rs.pick==RS_UNPICKED?(sel>0?sel-1:sel):(int)rs.pick+sel)%n;
        rs.pick=(uint8_t)(p<0?p+n:p);rs_describe();return 1;
    }
    if(push&(1u<<B_SAVE))return 0;   /* the SAVE handler confirms */
    if(push){rs_cancel();return 1;}
    return 0;
}
