/* SPDX-License-Identifier: MPL-2.0
 * Isolated authoritative native backup in a silent unreferenced PCM WAV.
 * A native project slot used for audition is not the sole retained source.
 * Temporary host buffer and candidate format only, not device RAM/ABI.
 */
enum { RNP_NONE,RNP_LIST,RNP_WRITE,RNP_AFTER,RNP_READ,RNP_DRAIN };
enum { RNP_BEGIN,RNP_HEADER,RNP_STREAM,RNP_BLOCK,RNP_CRC,RNP_NAME };
enum { RNP_RECORD=20+CB_RUSE_PROJECT_SIZE,RNP_DATA=44+RNP_RECORD,RNP_SIZE=RNP_DATA+8+4800 };
static struct {
    unsigned active,stage,queued,post,verified,post_verified,reserved,target,count,expected,rows,last,bad;
    unsigned phase,block,pos,wire,wire_len,block_len,glen,gi,n,name_len;
    uint32_t crc,expected_crc,result_crc;
    uint8_t prior[16],map[16],prior_crc[4],dir_crc[4],grp[7];
    char name[32];
} rnp;

static void rnp_reset(void){memset(&rnp,0,sizeof rnp);memset(rnp.prior_crc,255,4);}
static void rnp_row(unsigned slot,const uint8_t *name,unsigned n){
    if(slot>=128 || (rnp.count && slot<=rnp.last) || !n){rnp.bad=1;return;}
    rnp.prior[slot/8]|=(uint8_t)(1u<<(slot%8));rnp.last=slot;rnp.count++;
    prg_crc_byte(rnp.prior_crc,slot);prg_crc_byte(rnp.prior_crc,n);
    for(unsigned i=0;i<n;i++)prg_crc_byte(rnp.prior_crc,name[i]);
}
static int rnp_reserve(unsigned safe){
    struct pack_ref_guard *g=prg();
    if(safe<4 || !g || g->owner!=PRG_PARTS || g->stage!=PRG_SEALED || rnp.bad ||
       rnp.count!=direct.row_count || memcmp(rnp.prior,direct.seen,16))return 0;
    for(unsigned i=0;i<128;i++)if(!((g->refs[i/8]|rnp.prior[i/8])&(1u<<(i%8)))){
        rnp.target=i;rnp.reserved=1;return 1;
    }
    return 0;
}
static void rnp_fail(const char *why){
    rnp.active=rnp.verified=rnp.post_verified=0;
    if(direct.job!=DR_IDLE)direct_end();
    ns_r_refuse(why);
}
static void rnp_named(void){
    unsigned n=0,t=rnp.target,p=ns_pf_target.slot+1u,gen=ns_r.old_title.body[4];
    if(t>=100)rnp.name[n++]=(char)('0'+t/100u);
    rnp.name[n++]=(char)('0'+(t/10u)%10u);rnp.name[n++]=(char)('0'+t%10u);
    memcpy(rnp.name+n,"_CB Native ",11);n+=11;
    rnp.name[n++]=(char)('0'+p/10u);rnp.name[n++]=(char)('0'+p%10u);rnp.name[n++]='-';
    for(unsigned d=1000;d;d/=10)rnp.name[n++]=(char)('0'+(gen/d)%10u);
    memcpy(rnp.name+n,".wav",5);rnp.name_len=n+4;
}
static uint8_t rnp_byte_at(unsigned pos){
    if(pos<4)return (uint8_t)"RIFF"[pos];
    if(pos<8)return st_le(RNP_SIZE-8u,pos-4);
    if(pos<16)return (uint8_t)"WAVEfmt "[pos-8];
    if(pos<20)return st_le(16,pos-16);
    if(pos<36)return ks_fmt[pos-20];
    if(pos<40)return (uint8_t)"cbnt"[pos-36];
    if(pos<44)return st_le(RNP_RECORD,pos-40);
    if(pos<48)return (uint8_t)"CBNR"[pos-44];
    if(pos==48)return 1;
    if(pos==49)return ns_pf_target.pack;
    if(pos==50)return ns_pf_target.slot;
    if(pos==51)return ns_r.old_title.body[4];
    if(pos<56)return st_le(CB_RUSE_PROJECT_SIZE,pos-52);
    if(pos<60)return st_le(ns_r.native,pos-56);
    if(pos<64)return st_le(st_crc(&ns_r.old_title),pos-60);
    if(pos<RNP_DATA)return ns_b.raw[pos-64];
    if(pos<RNP_DATA+4)return (uint8_t)"data"[pos-RNP_DATA];
    if(pos<RNP_DATA+8)return st_le(4800,pos-RNP_DATA-4);
    return 0;
}
static void rnp_queue(unsigned stage){
    if(direct.job!=DR_IDLE)direct_end();
    direct.quiet=plat_ms()+250;rnp.stage=stage;rnp.queued=1;rnp.expected=255;
    rnp.rows=rnp.last=rnp.n=rnp.bad=0;memset(rnp.map,0,16);memset(rnp.dir_crc,255,4);
}
static int rnp_start(void){
    if(!rnp.reserved || !ns_b.verified || !ns_pf_match()){rnp_fail("Native container unverified");return 1;}
    rnp_named();uint32_t crc=~0u;
    for(unsigned i=0;i<RNP_SIZE;i++)crc=cb_crc32_byte(crc,rnp_byte_at(i));
    rnp.expected_crc=~crc;rnp.active=1;rnp_queue(RNP_LIST);return 1;
}
static int rnp_post_ready(void){return rnp.post_verified && rnp.result_crc==ns_test_gate.crc;}
static int rnp_post_start(uint32_t native){
    if(!rnp.verified || !ns_pf_match()){rnp_fail("Native container unverified after SAVE");return 0;}
    rnp.result_crc=native;rnp.active=rnp.post=1;rnp_queue(RNP_AFTER);return 1;
}
static int rnp_directory(const uint8_t *h,unsigned n){
    if(!rnp.active || (rnp.stage!=RNP_LIST && rnp.stage!=RNP_AFTER))return 0;
    if(!ns_pf_match()){rnp_fail("Native container context changed");return 1;}
    if(n<10 || h[8]!=5 || h[9]!=ns_pf_target.pack)return 1;
    unsigned after=rnp.stage==RNP_AFTER;
    if(h[7]==11){
        if(n!=12 || rnp.expected!=255 || h[10]+128u*h[11]!=rnp.count+after){rnp_fail("Native container directory changed");return 1;}
        rnp.expected=h[10]+128u*h[11];
    }else if(h[7]==12){
        unsigned slot=h[10],end=n;while(end>11 && !h[end-1])end--;
        if(n<=11 || n>sizeof direct.header || slot>=128 || rnp.expected==255 ||
           rnp.rows>=rnp.expected || (rnp.rows && slot<=rnp.last) || end==11){rnp_fail("Native container directory invalid");return 1;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){rnp_fail("Native container directory invalid");return 1;}
        rnp.map[slot/8]|=(uint8_t)(1u<<(slot%8));rnp.rows++;rnp.last=slot;
        if(slot==rnp.target){
            if(!after || end-11!=rnp.name_len || memcmp(h+11,rnp.name,rnp.name_len)){
                rnp_fail("Native container target occupied or wrong");return 1;
            }
        }else{
            prg_crc_byte(rnp.dir_crc,slot);prg_crc_byte(rnp.dir_crc,end-11);
            for(unsigned i=11;i<end;i++)prg_crc_byte(rnp.dir_crc,h[i]);
        }
    }else return 1;
    direct.deadline=plat_ms()+4000;
    if(rnp.rows==rnp.expected){
        uint8_t want[16];memcpy(want,rnp.prior,16);
        if(after)want[rnp.target/8]|=(uint8_t)(1u<<(rnp.target%8));
        if(memcmp(want,rnp.map,16) || memcmp(rnp.prior_crc,rnp.dir_crc,4)){
            rnp_fail("Native container inventory changed");return 1;
        }
        rnp_queue(after?RNP_READ:RNP_WRITE);
    }
    return 1;
}
static int rnp_header(void){
    uint8_t b[21];b[0]=1;hpf_digits(b+1,0);b[9]=5;b[10]=ns_pf_target.pack;b[11]=(uint8_t)rnp.target;b[12]=1;
    hpf_digits(b+13,RNP_SIZE);return hpf_send(b,sizeof b);
}
static void rnp_block(void){
    rnp.block++;unsigned left=RNP_SIZE-rnp.pos;rnp.block_len=left<HPF_BLOCK?left:HPF_BLOCK;
    rnp.wire=0;rnp.wire_len=19u+rnp.block_len+(rnp.block_len+6u)/7u+1u;rnp.glen=rnp.gi=0;rnp.phase=RNP_STREAM;
}
static uint8_t rnp_wire(void){
    unsigned i=rnp.wire++;
    if(i<7)return direct_prefix[i];
    if(i==7)return 2;
    if(i<16){uint8_t d[8];hpf_digits(d,rnp.block);return d[i-8];}
    if(i==16)return 5;
    if(i==17)return ns_pf_target.pack;
    if(i==18)return (uint8_t)rnp.target;
    if(i+1u==rnp.wire_len)return 247;
    if(rnp.gi>rnp.glen || !rnp.glen){
        unsigned left=(rnp.block-1u)*HPF_BLOCK+rnp.block_len-rnp.pos;
        rnp.glen=left<7?left:7;rnp.gi=1;uint8_t mask=0;
        for(unsigned j=0;j<rnp.glen;j++){
            uint8_t b=rnp_byte_at(rnp.pos++);rnp.grp[j]=b;mask|=(uint8_t)((b>>7)<<j);rnp.crc=cb_crc32_byte(rnp.crc,b);
        }
        return mask;
    }
    return rnp.grp[rnp.gi++-1u]&127u;
}
static int rnp_send_crc(void){
    uint8_t b[20];b[0]=3;hpf_digits(b+1,rnp.block+1u);b[9]=5;b[10]=ns_pf_target.pack;b[11]=(uint8_t)rnp.target;
    hpf_digits(b+12,~rnp.crc);return hpf_send(b,sizeof b);
}
static int rnp_rename(void){
    uint8_t b[36]={7,5,ns_pf_target.pack,(uint8_t)rnp.target};
    memcpy(b+4,rnp.name,rnp.name_len);return hpf_send(b,4+rnp.name_len);
}
static int rnp_reply(const uint8_t *h,unsigned n){
    if(!rnp.active || rnp.stage!=RNP_WRITE)return 0;
    if(!ns_pf_match() || h[7]==5){rnp_fail("Native container write unverified");return 1;}
    if(h[7]!=4 || rnp.phase==RNP_STREAM)return 1;
    if(rnp.phase==RNP_HEADER || rnp.phase==RNP_BLOCK || rnp.phase==RNP_CRC){
        unsigned want=rnp.phase==RNP_HEADER?0:rnp.phase==RNP_BLOCK?rnp.block:rnp.block+1u;
        uint8_t d[8];hpf_digits(d,want);
        if(n<19 || memcmp(h+8,d,8) || h[16]!=5 || h[17]!=ns_pf_target.pack || h[18]!=rnp.target)return 1;
    }
    direct.deadline=plat_ms()+4000;
    switch(rnp.phase){
    case RNP_BEGIN:if(!rnp_header()){rnp_fail("Native container header busy");return 1;}rnp.phase=RNP_HEADER;break;
    case RNP_HEADER:rnp.pos=rnp.block=0;rnp.crc=~0u;rnp_block();break;
    case RNP_BLOCK:
        if(rnp.pos<RNP_SIZE){rnp_block();break;}
        if(~rnp.crc!=rnp.expected_crc || !rnp_send_crc()){rnp_fail("Native container CRC unverified");return 1;}
        rnp.phase=RNP_CRC;break;
    case RNP_CRC:if(!rnp_rename()){rnp_fail("Native container rename busy");return 1;}rnp.phase=RNP_NAME;break;
    case RNP_NAME:rnp_queue(RNP_AFTER);break;
    }
    return 1;
}
static unsigned rnp_slot(unsigned fallback){return rnp.active && rnp.stage==RNP_READ?rnp.target:fallback;}
static int rnp_read_byte(unsigned pos,uint8_t b){
    if(!rnp.active || rnp.stage!=RNP_READ)return 0;
    if(pos!=rnp.n || pos>=RNP_SIZE || b!=rnp_byte_at(pos))rnp.bad=1;
    rnp.n++;return 1;
}
static int rnp_read_done(void){
    if(!rnp.active || rnp.stage!=RNP_READ)return 0;
    if(!ns_pf_match() || rnp.bad || rnp.n!=RNP_SIZE || direct.declared!=RNP_SIZE || ~direct.crc!=rnp.expected_crc){
        rnp_fail("Native container readback differs");return 1;
    }
    rnp_queue(RNP_DRAIN);return 1;
}
static int rnp_poll(void){
    if(!rnp.active)return 0;
    if(!ns_pf_match()){rnp_fail("Native container context changed");return 1;}
    if(rnp.stage==RNP_DRAIN){
        if(direct.job!=DR_IDLE){rnp_fail("Native container transport busy");return 1;}
        if(direct.quiet || direct.close_pending)return 1;
        rnp.active=rnp.queued=0;
        if(rnp.post){rnp.post_verified=1;bs_native.crc=rnp.result_crc;bs_native.valid=1;ns_pf_start(1);}
        else{rnp.verified=1;ns_r_end_prior();}
        return 1;
    }
    enum direct_job job=rnp.stage==RNP_LIST || rnp.stage==RNP_AFTER?DR_SONG_PCM:
                        rnp.stage==RNP_WRITE?DR_PART_WRITE:DR_SONG_PCM_READ;
    if(rnp.queued){
        if(direct.job!=DR_IDLE){rnp_fail("Native container transport busy");return 1;}
        if(direct.quiet || direct.close_pending)return 1;
        rnp.queued=0;rnp.phase=RNP_BEGIN;direct_begin(job);return 1;
    }
    if(direct.job!=job){rnp_fail("Native container interrupted");return 1;}
    if(rnp.stage==RNP_WRITE && rnp.phase==RNP_STREAM){
        unsigned before=rnp.wire;
        while(rnp.wire<rnp.wire_len && plat_midi_out_room(TO_USB)){
            unsigned left=rnp.wire_len-rnp.wire;
            uint8_t b0=rnp_wire(),b1=left>1u?rnp_wire():0,b2=left>2u?rnp_wire():0;
            plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);
        }
        if(before!=rnp.wire)direct.deadline=plat_ms()+4000;
        if(rnp.wire==rnp.wire_len)rnp.phase=RNP_BLOCK;
    }
    return 1;
}
