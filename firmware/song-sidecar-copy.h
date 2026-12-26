/* SPDX-License-Identifier: MPL-2.0
 * Same-pack Buddy Save As copy, entered only after the separate native guide.
 * No native writes or implied applied-song proof. Source PCM is immutable:
 * retain both validated archives in leased pages before opening a write.
 * A/B may share the exact verified take WAVs in this pack. */
#include "song-title-record.h"
enum { SC_OFF, SC_ARM, SC_SETTINGS, SC_LIST, SC_SOURCE, SC_TAKE,
       SC_PREWRITE_SETTINGS, SC_PREWRITE_DIR, SC_PREWRITE_LIST, SC_OPEN_SETTINGS, SC_WRITE,
       SC_VERIFY_SETTINGS, SC_VERIFY_LIST, SC_READBACK, SC_FINAL,
       SC_DONE, SC_REFUSED, SC_PARTIAL };
#define SC_PAGE_BYTES (TRACK_BLOCK*2u-2u)
struct sc_file {
    uint16_t head,tail,size,gen;
    uint8_t source,target;
    uint32_t crc;
};
static struct {
    uint8_t stage,pack,source,dest,which,take,bad,cancelled,confirmed,started,sealing,title;
    uint8_t src_id[2],src_count[2],dst_id[2],dst_count[2];
    uint16_t src_gen[2],dst_gen[2],cursor;
    struct sc_file file[2];
    struct st_history titles;
    uint8_t refs[HPF_REFS];
    /* Keep the sealed native directory observation even after reusing refs
       for the source take records. A new listing is required before each
       allocation; it is not a proof against silent same-name rewrites. */
    uint8_t project_crc[4],project_count,dir_crc[4],dir_expected,dir_rows,dir_last;
} sc;
static int sc_active(void){return sc.stage>=SC_SETTINGS && sc.stage<=SC_FINAL;}
static int sc_armed(void){return sc.stage==SC_ARM;}
static int sc_binding(void){
    return direct.connected && direct.have_pack && direct.pack==sc.pack &&
        direct.known_project && direct.project==sc.dest && !direct.parts_parked &&
        direct.explicit_stop && !lib_playing();
}
static void sc_status(unsigned stage,const char *msg){
    sc.stage=(uint8_t)stage;direct_status(msg);cb_dirty=1;
}
static uint16_t sc_next(unsigned page){return (uint16_t)track_pcm[page][0];}
static void sc_clear_pages(void){
    for(unsigned i=0;i<2;i++){
        uint16_t p=sc.file[i].head;
        while(p!=HP_NONE){uint16_t next=sc.title?HP_NONE:sc_next(p);hp_give(p);p=next;}
        sc.file[i].head=sc.file[i].tail=HP_NONE;
    }
}
static void sc_reset(void){
    if(sc_active())sc_clear_pages();
    sc.stage=SC_OFF;
}
static void sc_finish(unsigned stage,const char *msg){
    struct hpf_state *f=hpf(0);
    if((direct.job>=DR_PART_SETTINGS && direct.job<=DR_PART_WRITE) ||
       (sc.stage==SC_PREWRITE_DIR && direct.job==DR_SONG_PROJECTS))direct_end();
    direct.quiet=plat_ms()+250;
    sc_clear_pages();
    if(f){f->phase=HPF_IDLE;hpf_release();}
    sc_status(stage,msg);
}
static void sc_fail(void){
    if(sc.title){sc_finish(sc.started?SC_PARTIAL:SC_REFUSED,sc.started?"Title write unverified":"Title save refused");return;}
    sc_finish(sc.started?SC_PARTIAL:SC_REFUSED,sc.confirmed==2?
        "Buddy pair not verified":sc.confirmed?"Parts copied; knobs unverified":
        sc.started?"Buddy copy unverified":"Buddy copy refused");
}
static void sc_cancel(void){
    if(!sc_active()){if(sc.stage==SC_ARM)sc_status(SC_REFUSED,"Buddy copy cancelled");return;}
    struct hpf_state *f=hpf(0);
    if(sc.stage==SC_WRITE && f && f->phase>=HPF_HEADER && f->phase<=HPF_NAME){
        sc.cancelled=1;return;       /* drain an already-open destination */
    }
    sc_fail();
}
static void sc_arm(unsigned pack,unsigned a,unsigned b){
    if(sc_active())return;
    memset(&sc,0,sizeof sc);sc.pack=(uint8_t)pack;sc.source=(uint8_t)a;sc.dest=(uint8_t)b;
    for(unsigned i=0;i<2;i++)sc.file[i].head=sc.file[i].tail=HP_NONE;
    if(!pack || a>=64 || b>=64 || a==b || !sc_binding()){sc_status(SC_REFUSED,"Confirm native destination first");return;}
    sc_status(SC_ARM,"Copy saved Buddy files?");
}
static void sc_begin(const uint8_t *excluded,const uint8_t *project_crc,unsigned count){
    if(sc.stage!=SC_ARM)return;
    if(!sc_binding()){sc_status(SC_REFUSED,"Rhythm project changed");return;}
    if(direct.job!=DR_IDLE || direct.quiet || direct.close_pending || hpf_busy() ||
       ks_saving() || rs_busy()){sc_status(SC_ARM,"Rhythm busy - SEL retry");return;}
    struct hpf_state *f=hpf(1);
    if(!f){sc_status(SC_REFUSED,"Track RAM full");return;}
    memcpy(sc.refs,excluded,16); /* temporary allocation bitmap, not take records */
    memcpy(sc.project_crc,project_crc,4);sc.project_count=(uint8_t)count;
    f->phase=HPF_SAVE_SETTINGS;f->pack=sc.pack;f->project=sc.dest;
    sc_status(SC_SETTINGS,"Checking Buddy copy pack");direct_begin(DR_PART_SETTINGS);
}
static void sc_list_reset(void){
    memset(&sc.titles,0,sizeof sc.titles);
    for(unsigned i=0;i<2;i++){
        sc.src_id[i]=sc.dst_id[i]=255;
        sc.src_count[i]=sc.dst_count[i]=0;
        sc.src_gen[i]=sc.dst_gen[i]=0;
    }
    sc.bad=0;
}
static int sc_ci(const uint8_t *s,const char *literal,unsigned n){
    for(unsigned i=0;i<n;i++)if((s[i]|32u)!=((uint8_t)literal[i]|32u))return 0;
    return 1;
}
static int sc_digit(uint8_t c){return c>='0' && c<='9';}
/* Match this project's title family. A malformed locator is still a conflict. */
static unsigned st_locator(unsigned id,const uint8_t *s,unsigned len,unsigned project){
    while(len && !s[len-1])len--;
    unsigned i=0,prefix=0;
    while(i<len && sc_digit(s[i])){if(i<4)prefix=prefix*10u+s[i]-'0';i++;}
    unsigned bad=0;
    if(i && i<len && s[i]=='_'){bad=i>3 || prefix!=id;s+=i+1;len-=i+1;}
    if(len<11 || !sc_ci(s,"CB Title ",9) || !sc_digit(s[9]) || !sc_digit(s[10]) ||
       (s[9]-'0')*10u+s[10]-'0'!=project+1u)return 0;
    if(bad || len!=20 || s[11]!='-' || !sc_ci(s+16,".wav",4))return 255;
    unsigned gen=0;
    for(i=12;i<16;i++){
        if(!sc_digit(s[i]))return 255;
        gen=gen*10u+s[i]-'0';
    }
    return gen && gen<=128?gen:255;
}
/* Projects with existing reserved state are not clean Save As targets.
 * Count even a malformed member of a known family; its body need not be
 * readable. During copy only our own Parts/Knobs pair may become present. */
static unsigned sc_archive_project(const uint8_t *s,unsigned len,int include_pair){
    while(len && !s[len-1])len--;
    unsigned i=0;while(i<len && sc_digit(s[i]))i++;
    if(i && i<len && s[i]=='_'){s+=i+1;len-=i+1;}
    unsigned p=0;
    if(len>=11 && (sc_ci(s,"CB Title ",9) || (include_pair &&
       (sc_ci(s,"CB Parts ",9) || sc_ci(s,"CB Knobs ",9)))) && sc_digit(s[9]) && sc_digit(s[10]))
        p=(s[9]-'0')*10u+s[10]-'0';
    else if(len>=4 && sc_ci(s,"JQ",2) && s[2]>='1' && s[2]<='9'){
        i=3;p=s[2]-'0';
        if(i<len && sc_digit(s[i]))p=p*10u+s[i++]-'0';
        if(i>=len || s[i]!='-')return 0;
    }
    return p<=64?p:0;
}
static void sc_name(unsigned id,const uint8_t *s,unsigned len){
    if(sc.title){
        unsigned match=st_locator(id,s,len,sc.dest);
        if(match){
            st_add(&sc.titles,id,match);
            if(match+1==sc.file[0].gen && id!=sc.file[0].source)sc.bad=1;
        }
        return;
    }
    if(sc_archive_project(s,len,0)==sc.dest+1u){sc.bad=1;return;}
    while(len && !s[len-1])len--;
    unsigned i=0,prefix=0;
    while(i<len && sc_digit(s[i])){if(i<4)prefix=prefix*10u+s[i]-'0';i++;}
    unsigned prefix_bad=0;
    if(i && i<len && s[i]=='_'){
        prefix_bad=i>3 || prefix!=id;
        s+=i+1;len-=i+1;
    }
    if(len<11)return;
    unsigned kind=sc_ci(s,"CB Parts ",9)?0:sc_ci(s,"CB Knobs ",9)?1:2;
    if(kind>1 || !sc_digit(s[9]) || !sc_digit(s[10]))return;
    unsigned project=(s[9]-'0')*10u+s[10]-'0';
    if(project!=sc.source+1u && project!=sc.dest+1u)return;
    if(prefix_bad || len!=20 || s[11]!='-' || !sc_ci(s+16,".wav",4)){sc.bad=1;return;}
    unsigned gen=0;
    for(i=12;i<16;i++){if(!sc_digit(s[i])){sc.bad=1;return;}gen=gen*10u+s[i]-'0';}
    if(!gen){sc.bad=1;return;}
    if(project==sc.dest+1u){
        if(++sc.dst_count[kind]>1)sc.bad=1;
        sc.dst_id[kind]=(uint8_t)id;sc.dst_gen[kind]=(uint16_t)gen;return;
    }
    if(++sc.src_count[kind]>2 || sc.src_gen[kind]==gen){sc.bad=1;return;}
    if(sc.src_id[kind]==255 || hpf_newer(gen,sc.src_gen[kind])){
        sc.src_id[kind]=(uint8_t)id;sc.src_gen[kind]=(uint16_t)gen;
    }
}
static int sc_list_valid(unsigned committed){
    if(sc.bad || !sc_binding())return 0;
    for(unsigned i=0;i<2;i++){
        if(!sc.src_count[i] || sc.src_id[i]!=sc.file[i].source || sc.src_gen[i]!=sc.file[i].gen)return 0;
        unsigned t=sc.file[i].target,seen=direct.seen[t/8]&(1u<<(t%8));
        if(i<committed){
            if(!seen || sc.dst_count[i]!=1 || sc.dst_id[i]!=t || sc.dst_gen[i]!=sc.file[i].gen)return 0;
        }else if(seen || sc.dst_count[i])return 0;
    }
    return 1;
}
static void sc_start_source(unsigned i){
    struct hpf_state *f=hpf(0);
    sc.which=(uint8_t)i;sc.bad=0;f->phase=HPF_VERIFY;
    f->rd_rec=f->rd_hdr=f->rd_bad=f->rd_nb=f->rd_flags=f->rd_parts=f->rd_rk=f->rd_ref_n=0;
    f->rd_size=f->rd_left=0;f->readgen=0;
    sc_status(SC_SOURCE,i?"Reading source knobs":"Reading source parts");
    direct_begin(DR_PART_READ);
}
static void sc_start_write(void){
    struct hpf_state *f=hpf(0);
    f->target=sc.file[sc.which].target;f->newgen=sc.file[sc.which].gen;
    f->size=sc.file[sc.which].size;f->phase=HPF_BEGIN;
    sc_status(SC_WRITE,sc.title?"Saving song title":sc.which?"Copying Buddy knobs":"Copying Buddy parts");
    direct_begin(DR_PART_WRITE);
}
static void sc_list_done(void){
    if(sc.title){
        unsigned slot=sc.file[0].target;
        unsigned expected=sc.file[0].gen-(sc.stage!=SC_VERIFY_LIST);
        if(sc.bad || !sc_binding() || !st_complete(&sc.titles) || sc.titles.latest!=expected){sc_fail();return;}
        if(sc.stage==SC_LIST){
            for(slot=0;slot<128 && ((direct.seen[slot/8]|sc.refs[slot/8])&(1u<<(slot%8)));slot++){}
            if(slot>=128){sc_fail();return;}
            sc.file[0].target=(uint8_t)slot;
            if(sc.file[0].gen>1){
                sc_status(SC_SOURCE,"Checking previous title");
                direct_begin(DR_PART_READ);return;
            }
            sc.stage=SC_PREWRITE_SETTINGS;direct_begin(DR_PART_SETTINGS);return;
        }
        if(sc.stage==SC_PREWRITE_LIST && !(direct.seen[slot/8]&(1u<<(slot%8)))){
            sc.stage=SC_OPEN_SETTINGS;direct_begin(DR_PART_SETTINGS);return;
        }
        if(sc.stage==SC_VERIFY_LIST && sc.titles.slot==slot){
            sc_status(SC_READBACK,"Verifying saved title");direct_begin(DR_PART_READ);return;
        }
        sc_fail();return;
    }
    if(sc.stage==SC_LIST){
        if(sc.bad || !sc_binding() || !sc.src_count[0] || !sc.src_count[1] || sc.dst_count[0] || sc.dst_count[1]){sc_fail();return;}
        unsigned slot=0;
        for(unsigned i=0;i<2;i++){
            while(slot<128 && ((direct.seen[slot/8]|sc.refs[slot/8])&(1u<<(slot%8))))slot++;
            if(slot==128){sc_fail();return;}
            sc.file[i].target=(uint8_t)slot++;sc.file[i].source=sc.src_id[i];sc.file[i].gen=sc.src_gen[i];
        }
        memset(sc.refs,0,sizeof sc.refs); /* reuse for validated source take records */
        sc_start_source(0);return;
    }
    if(sc.stage==SC_PREWRITE_LIST){
        if(!sc_list_valid(sc.confirmed)){sc_fail();return;}
        sc.stage=SC_OPEN_SETTINGS;direct_begin(DR_PART_SETTINGS);return;
    }
    if(sc.stage==SC_VERIFY_LIST){
        if(!sc_list_valid(sc.sealing?2u:sc.confirmed+1u)){sc_fail();return;}
        sc.bad=0;
        sc_status(SC_READBACK,"Verifying copied bytes");
        direct_begin(DR_PART_READ);return;
    }
    sc_fail();
}
static void sc_take_next(void);
static void sb_directory_row(uint8_t *crc,unsigned slot,const uint8_t *name,unsigned n);
static void sc_project_relist(void){
    memset(sc.dir_crc,255,sizeof sc.dir_crc);sc.dir_expected=255;sc.dir_rows=sc.dir_last=0;
    sc.stage=SC_PREWRITE_DIR;direct_status("Rechecking project directory");
    direct_begin(DR_SONG_PROJECTS);
}
static void sc_project_directory(const uint8_t *h,unsigned n){
    if(sc.stage!=SC_PREWRITE_DIR || !sc_binding() || sc.cancelled){sc_fail();return;}
    if(n<10 || h[8]!=3 || h[9]!=sc.pack)return;
    if(h[7]==11){
        if(n!=12 || sc.dir_expected!=255 || h[10]+128u*h[11]!=sc.project_count){
            sc_fail();return;
        }
        sc.dir_expected=sc.project_count;
    }else if(h[7]==12){
        if(n<=11 || n>sizeof direct.header || sc.dir_expected==255 || sc.dir_rows>=sc.dir_expected){
            sc_fail();return;
        }
        unsigned slot=h[10],end=n;while(end>11 && !h[end-1])end--;
        if(slot>=64 || (sc.dir_rows && slot<=sc.dir_last) || end==11 || end-11>48){sc_fail();return;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){sc_fail();return;}
        sb_directory_row(sc.dir_crc,slot,h+11,end-11);
        sc.dir_last=(uint8_t)slot;sc.dir_rows++;
    }else return;
    direct.deadline=plat_ms()+4000;
    if(sc.dir_expected!=sc.dir_rows)return;
    if(memcmp(sc.project_crc,sc.dir_crc,4)){sc_fail();return;}
    sc.stage=SC_PREWRITE_LIST;direct_begin(DR_PART_LIST);
}
static void sc_settings_done(void){
    if(!sc_binding() || sc.cancelled){sc_fail();return;}
    switch(sc.stage){
    case SC_SETTINGS:sc.stage=SC_LIST;direct_begin(DR_PART_LIST);return;
    case SC_PREWRITE_SETTINGS:sc_project_relist();return;
    case SC_OPEN_SETTINGS:sc_start_write();return;
    case SC_VERIFY_SETTINGS:sc.stage=SC_VERIFY_LIST;direct_begin(DR_PART_LIST);return;
    case SC_FINAL:
        if(sc.title){sc_finish(SC_DONE,"Song title saved");return;}
        if(sc.sealing){
            if(sc.which==1){sc_finish(SC_DONE,"Buddy parts + knobs copied");return;}
            sc.which=1;sc.stage=SC_VERIFY_SETTINGS;direct_begin(DR_PART_SETTINGS);return;
        }
        sc.confirmed++;
        if(sc.confirmed==2){
            /* Once both writes are complete, recheck the shared take PCM
               and both destination files as one stored pair. */
            sc.sealing=1;sc.take=0;sc_take_next();return;
        }
        sc.which=1;sc.stage=SC_PREWRITE_SETTINGS;direct_begin(DR_PART_SETTINGS);return;
    default:sc_fail();return;
    }
}
static unsigned sc_read_slot(void){
    if(sc.stage==SC_SOURCE)return sc.file[sc.which].source;
    if(sc.stage==SC_TAKE)return sc.refs[sc.take*TAKE_REF_BYTES]-1u;
    return sc.file[sc.which].target;
}
static uint32_t sc_ref_size(void){
    const uint8_t *r=sc.refs+sc.take*TAKE_REF_BYTES;
    return r[1]|(uint32_t)r[2]<<8|(uint32_t)r[3]<<16;
}
static int sc_read_size_valid(uint32_t n){
    if(sc.title && sc.stage==SC_SOURCE)return n==ST_SIZE;
    if(sc.stage==SC_SOURCE)return n>=52 && n<=(sc.which?8192u:65535u);
    if(sc.stage==SC_TAKE)return n==sc_ref_size();
    return sc.stage==SC_READBACK && n==sc.file[sc.which].size;
}
static int sc_append(struct sc_file *v,unsigned pos,uint8_t b){
    if(!(pos%SC_PAGE_BYTES)){
        uint16_t p=hp_lease();
        if(p==HP_NONE)return 0;
        track_pcm[p][0]=(int16_t)HP_NONE;
        if(v->tail!=HP_NONE)track_pcm[v->tail][0]=(int16_t)p;else v->head=p;
        v->tail=p;
    }
    ((uint8_t *)track_pcm[v->tail])[2+pos%SC_PAGE_BYTES]=b;
    return 1;
}
static uint8_t sc_at(const struct sc_file *v,unsigned pos){
    uint16_t p=v->head;
    while(pos>=SC_PAGE_BYTES && p!=HP_NONE){pos-=SC_PAGE_BYTES;p=sc_next(p);}
    return p==HP_NONE?0:((uint8_t *)track_pcm[p])[pos+2u];
}
static uint32_t sc_u32(const struct sc_file *v,unsigned pos){
    uint32_t n=0;for(unsigned i=0;i<4;i++)n|=(uint32_t)sc_at(v,pos+i)<<(i*8u);return n;
}
static uint8_t sc_stream_byte(unsigned pos){
    if(sc.title)return st_byte((const struct st_record *)track_pcm[sc.file[0].head],pos);
    if(!pos)sc.cursor=sc.file[sc.which].head;
    else if(!(pos%SC_PAGE_BYTES))sc.cursor=sc_next(sc.cursor);
    return ((uint8_t *)track_pcm[sc.cursor])[2+pos%SC_PAGE_BYTES];
}
static void sc_read_byte(unsigned pos,uint8_t b){
    if(sc.bad)return;
    if(sc.title && sc.stage==SC_SOURCE){
        const struct st_record *records=(const struct st_record *)track_pcm[sc.file[0].head];
        if(b!=st_byte(&records[1],pos))sc.bad=1;
        return;
    }
    if(sc.stage==SC_SOURCE){
        if(!sc_append(&sc.file[sc.which],pos,b)){sc.bad=1;return;}
        if(!sc.which)hpf_parse_byte(hpf(0),pos,b);
    }else if(sc.stage==SC_READBACK && b!=sc_stream_byte(pos))sc.bad=1;
}
static int sc_word(const struct sc_file *v,unsigned pos,const char *literal,unsigned n){
    for(unsigned i=0;i<n;i++)if(sc_at(v,pos+i)!=(uint8_t)literal[i])return 0;
    return 1;
}
static int sc_valid_file(struct sc_file *v){
    if(!sc_word(v,0,"RIFF",4) || sc_u32(v,4)!=v->size-8u ||
       !sc_word(v,8,"WAVEfmt ",8) || sc_u32(v,16)!=16 ||
       !sc_word(v,36,sc.which?"cbks":"cbpt",4))return 0;
    for(unsigned i=0;i<sizeof hpf_fmt;i++)if(sc_at(v,20+i)!=hpf_fmt[i])return 0;
    uint32_t p=sc_u32(v,40);
    if(p<8 || p>v->size-52u)return 0;
    unsigned data=44u+p+(p&1u);
    if(data+8u>v->size || !sc_word(v,data,"data",4) || sc_u32(v,data+4)!=v->size-data-8u ||
       sc_u32(v,data+4)!=2u*HPF_FRAMES)return 0;
    if(!sc.which)return hpf_archive_valid(hpf(0),v->size,v->gen);
    unsigned rows=sc_at(v,49),version=sc_at(v,48),head=ks_head(version);   /* v2 carries the Parts pairing record */
    if(!sc_word(v,44,"CBK1",4) || (version!=1 && version!=2) || p!=head+KS_ROW*rows ||
       rows>BP_NAMES || (sc_at(v,50)|((unsigned)sc_at(v,51)<<8))!=v->gen)return 0;
    /* The offline Song Manager rejects ambiguous preset hashes too.
       Compare the frozen rows, even for a preset unknown to this build.
       Do not bless a last-row-wins copy simply because its bytes match. */
    for(unsigned i=0;i<rows;i++){
        unsigned at=44u+head+i*KS_ROW;
        unsigned hash=sc_at(v,at)|((unsigned)sc_at(v,at+1u)<<8);
        for(unsigned j=0;j<i;j++){
            unsigned earlier=44u+head+j*KS_ROW;
            if(hash==(sc_at(v,earlier)|((unsigned)sc_at(v,earlier+1u)<<8)))return 0;
        }
    }
    return 1;
}
static void sc_take_next(void){
    while(sc.take<6 && !sc.refs[sc.take*TAKE_REF_BYTES])sc.take++;
    if(sc.take==6){
        sc.which=0;sc.stage=sc.sealing?SC_VERIFY_SETTINGS:SC_PREWRITE_SETTINGS;direct_begin(DR_PART_SETTINGS);return;
    }
    unsigned id=sc.refs[sc.take*TAKE_REF_BYTES]-1u;
    if(id==sc.file[0].source || id==sc.file[1].source || id==sc.file[0].target || id==sc.file[1].target){sc_fail();return;}
    sc_status(SC_TAKE,"Checking shared take bytes");direct_begin(DR_PART_READ);
}
static int sc_read_done(void){
    if(sc.bad || !sc_binding() || sc.cancelled){sc_fail();return 1;}
    if(sc.title && sc.stage==SC_SOURCE){
        if(direct.declared!=ST_SIZE){sc_fail();return 1;}
        sc.stage=SC_PREWRITE_SETTINGS;direct_begin(DR_PART_SETTINGS);return 1;
    }
    if(sc.stage==SC_SOURCE){
        struct sc_file *v=&sc.file[sc.which];
        v->size=(uint16_t)direct.declared;v->crc=~direct.crc;
        if(!sc_valid_file(v)){sc_fail();return 1;}
        if(!sc.which){
            struct hpf_state *f=hpf(0);
            if(f->rd_flags&HPF_TAKES)memcpy(sc.refs,f->rd_refs,sizeof sc.refs);
            sc_start_source(1);return 1;
        }
        sc.take=0;sc_take_next();return 1;
    }
    if(sc.stage==SC_TAKE){
        const uint8_t *r=sc.refs+sc.take*TAKE_REF_BYTES;
        uint32_t crc=r[4]|(uint32_t)r[5]<<8|(uint32_t)r[6]<<16|(uint32_t)r[7]<<24;
        if(direct.declared!=sc_ref_size() || ~direct.crc!=crc){sc_fail();return 1;}
        sc.take++;sc_take_next();return 1;
    }
    if(sc.stage==SC_READBACK && direct.declared==sc.file[sc.which].size && ~direct.crc==sc.file[sc.which].crc){
        sc.stage=SC_FINAL;direct_begin(DR_PART_SETTINGS);return 1;
    }
    sc_fail();return 1;
}
static void sc_named(void){
    if(sc.cancelled || !sc_binding()){sc_fail();return;}
    sc.stage=SC_VERIFY_SETTINGS;direct_begin(DR_PART_SETTINGS);
}

static int sc_copy_knobs(void){return sc_active() && !sc.title && sc.which==1;}
static int sc_copy_title(void){return sc_active() && sc.title;}
/* The caller froze a title and exact native CRC after inspection. No occupied
 * marker is replaced. All write stages share the existing copy lease. */
static int sc_title_start(unsigned pack,unsigned project,const uint8_t *crc,const uint8_t *refs,
                          const uint8_t *project_crc,unsigned count,const struct st_observer *draft,const struct st_history *prior){
    const char *name=draft->title;
    unsigned n=0;while(n<sizeof draft->title && name[n])n++;
    if(!st_complete(prior) || prior->latest>=128)return 0;
    if(sc_active() || !pack || project>=64 || !song_name_valid(name,n,1))return 0;
    memset(&sc,0,sizeof sc);sc.title=1;sc.pack=(uint8_t)pack;sc.dest=(uint8_t)project;
    for(unsigned i=0;i<2;i++)sc.file[i].head=sc.file[i].tail=HP_NONE;
    if(!sc_binding() || direct.job!=DR_IDLE || direct.quiet || direct.close_pending ||
       hpf_busy() || ks_saving() || rs_busy())return 0;
    struct hpf_state *f=hpf(1);
    if(!f)return 0;
    uint16_t p=hp_lease();
    if(p==HP_NONE){f->phase=HPF_IDLE;hpf_release();return 0;}
    sc.file[0].head=sc.file[0].tail=p;
    /* The single record page does not use sc's linked-page prefix. Release
       it specially; the byte generator keeps the other 4.8 KiB silent. */
    _Static_assert(2*sizeof(struct st_record)<=TRACK_BLOCK*2,"both title records fit one page");
    struct st_record *r=(struct st_record *)track_pcm[p];
    if(prior->latest)r[1]=draft->record;
    sc.file[0].source=prior->slot;
    st_init(r,pack,project,crc,name,n,prior->latest+1u);
    sc.file[0].gen=prior->latest+1u;sc.file[0].size=ST_SIZE;
    memcpy(sc.refs,refs,16);  /* do not fill a missing native sample reference */
    memcpy(sc.project_crc,project_crc,4);sc.project_count=(uint8_t)count;
    uint32_t sum=~0u;for(unsigned i=0;i<ST_SIZE;i++)sum=cb_crc32_byte(sum,st_byte(r,i));
    sc.file[0].crc=~sum;
    f->phase=HPF_SAVE_SETTINGS;f->pack=sc.pack;f->project=sc.dest;
    sc_status(SC_SETTINGS,"Checking title destination");direct_begin(DR_PART_SETTINGS);return 1;
}
static void sc_started_write(void){sc.started=1;}
static int sc_poll_guard(void){
    if((direct.job<DR_PART_SETTINGS || direct.job>DR_PART_WRITE) &&
       !(sc.stage==SC_PREWRITE_DIR && direct.job==DR_SONG_PROJECTS)){sc_fail();return 1;}
    if(!sc_binding()){
        sc_cancel();
        if(!sc_active())return 1;
    }
    return 0;
}
