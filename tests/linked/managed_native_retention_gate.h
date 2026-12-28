/* SPDX-License-Identifier: MPL-2.0
 * Isolated host-only native retention before the second managed SAVE.
 * The 169092-byte retained buffer is deliberately NOT a device RAM design.
 * This is type-3 copy evidence, not native SAVE or a recovery-slot selector.
 */
enum { NSB_NONE, NSB_LIST, NSB_WRITE, NSB_AFTER, NSB_SOURCE, NSB_TARGET };
enum { NB_BEGIN, NB_HEADER, NB_STREAM, NB_BLOCK, NB_CRC, NB_NAME };
static struct {
    unsigned active,stage,queued,verified,n,bad,target,count,expected,rows,last;
    unsigned phase,block,pos,wire,wire_len,block_len,glen,gi;
    uint32_t crc;
    uint8_t map[8],prior[8],dir_crc[4],prior_crc[4],grp[7];
    char name[32];
    unsigned name_len;
    uint8_t raw[CB_RUSE_PROJECT_SIZE];
} ns_b;

static int ns_b_active(void){return ns_b.active;}
static void ns_b_fail(const char *why){
    ns_b.active=ns_b.verified=0;
    struct hpf_state *f=hpf(0);
    if(f)f->phase=HPF_SAVE_SETTINGS;
    if(direct.job!=DR_IDLE)direct_end();
    ns_r_refuse(why);
}
static void ns_b_queue(unsigned stage){
    direct_end();direct.quiet=plat_ms()+250;
    ns_b.stage=stage;ns_b.queued=1;ns_b.expected=255;ns_b.rows=ns_b.last=0;
    ns_b.n=ns_b.bad=0;
    memset(ns_b.map,0,8);memset(ns_b.dir_crc,255,4);
}
static unsigned ns_b_read_slot(unsigned fallback){
    if(ns_b.active && ns_b.stage==NSB_TARGET)return ns_b.target;
    if(ns_b.active && ns_b.stage==NSB_SOURCE)return ns_pf_target.slot;
    return fallback;
}
static int ns_b_byte(unsigned pos,uint8_t b){
    if(ns_r.active && ns_r.native_read){
        if(!pos)ns_b.n=ns_b.bad=0;
        if(pos!=ns_b.n || pos>=sizeof ns_b.raw)ns_b.bad=1;
        else{ns_b.raw[pos]=b;ns_b.n++;}
        return 0;   /* keep actual existing native parser */
    }
    if(!ns_b.active || (ns_b.stage!=NSB_SOURCE && ns_b.stage!=NSB_TARGET))return 0;
    if(pos!=ns_b.n || pos>=sizeof ns_b.raw || b!=ns_b.raw[pos])ns_b.bad=1;
    ns_b.n++;return 1;   /* no change to inspected live native data */
}
static int ns_b_start(void){
    struct pack_ref_guard *g=prg();
    if(!g || g->stage!=PRG_SEALED || g->owner!=PRG_PARTS ||
       ns_b.bad || ns_b.n!=sizeof ns_b.raw || ~direct.crc!=ns_r.native ||
       !prg_has(g->projects,ns_pf_target.slot)){
        ns_b_fail("Native retention source unverified");return 1;
    }
    unsigned target=0;while(target<64 && prg_has(g->projects,target))target++;
    if(target==64){ns_b_fail("No free native retention slot");return 1;}
    ns_b.target=target;ns_b.count=g->total;
    memcpy(ns_b.prior,g->projects,8);memcpy(ns_b.prior_crc,g->dir_crc,4);
    memcpy(ns_r.old_slot,ns_r.slot,sizeof ns_r.slot);
    ns_b.name[0]=(char)('0'+target/10);ns_b.name[1]=(char)('0'+target%10);
    const char stem[]="_CB Retained 00-0001.ncs";
    memcpy(ns_b.name+2,stem,sizeof stem);
    unsigned p=ns_pf_target.slot+1u;
    ns_b.name[15]=(char)('0'+p/10);ns_b.name[16]=(char)('0'+p%10);
    ns_b.name_len=2+sizeof stem-1;
    ns_r.active=ns_r.native_read=0;
    direct_end();prg_release(PRG_PARTS);
    ns_b.active=1;ns_b.verified=0;ns_b_queue(NSB_LIST);return 1;
}
static int ns_b_directory(const uint8_t *h,unsigned n){
    if(!ns_b.active || (ns_b.stage!=NSB_LIST && ns_b.stage!=NSB_AFTER))return 0;
    if(!ns_pf_match()){ns_b_fail("Native retention context changed");return 1;}
    if(n<10 || h[8]!=3 || h[9]!=ns_pf_target.pack)return 1;
    unsigned after=ns_b.stage==NSB_AFTER;
    if(h[7]==11){
        if(n!=12 || ns_b.expected!=255 || h[10]+128u*h[11]!=ns_b.count+after){
            ns_b_fail("Native retention directory changed");return 1;
        }
        ns_b.expected=h[10]+128u*h[11];
    }else if(h[7]==12){
        unsigned slot=h[10],end=n;
        while(end>11 && !h[end-1])end--;
        if(n<=11 || n>sizeof direct.header || slot>=64 || end==11 || end-11>48 ||
           ns_b.expected==255 || ns_b.rows>=ns_b.expected || (ns_b.rows && slot<=ns_b.last)){
            ns_b_fail("Invalid native retention directory");return 1;
        }
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){ns_b_fail("Invalid retention name");return 1;}
        ns_b.map[slot/8]|=(uint8_t)(1u<<(slot%8));ns_b.last=slot;ns_b.rows++;
        if(slot==ns_b.target){
            if(!after || end-11!=ns_b.name_len || memcmp(h+11,ns_b.name,ns_b.name_len)){
                ns_b_fail("Native retention target occupied or wrong");return 1;
            }
        }else{
            prg_crc_byte(ns_b.dir_crc,slot);prg_crc_byte(ns_b.dir_crc,end-11);
            for(unsigned i=11;i<end;i++)prg_crc_byte(ns_b.dir_crc,h[i]);
        }
    }else return 1;
    direct.deadline=plat_ms()+4000;
    if(ns_b.expected!=ns_b.rows)return 1;
    uint8_t wanted[8];memcpy(wanted,ns_b.prior,8);
    if(after)wanted[ns_b.target/8]|=(uint8_t)(1u<<(ns_b.target%8));
    if(memcmp(wanted,ns_b.map,8) || memcmp(ns_b.prior_crc,ns_b.dir_crc,4)){
        ns_b_fail("Native retention directory changed");return 1;
    }
    ns_b_queue(after?NSB_SOURCE:NSB_WRITE);return 1;
}

static int ns_b_header(void){
    uint8_t b[21];b[0]=1;hpf_digits(b+1,0);
    b[9]=3;b[10]=ns_pf_target.pack;b[11]=(uint8_t)ns_b.target;b[12]=1;
    hpf_digits(b+13,CB_RUSE_PROJECT_SIZE);return hpf_send(b,sizeof b);
}
static void ns_b_block(void){
    ns_b.block++;
    unsigned left=CB_RUSE_PROJECT_SIZE-ns_b.pos;
    ns_b.block_len=left<HPF_BLOCK?left:HPF_BLOCK;
    ns_b.wire=0;ns_b.wire_len=19u+ns_b.block_len+(ns_b.block_len+6u)/7u+1u;
    ns_b.glen=ns_b.gi=0;ns_b.phase=NB_STREAM;
}
static uint8_t ns_b_wire(void){
    unsigned i=ns_b.wire++;
    if(i<7)return direct_prefix[i];
    if(i==7)return 2;
    if(i<16){uint8_t d[8];hpf_digits(d,ns_b.block);return d[i-8];}
    if(i==16)return 3;
    if(i==17)return ns_pf_target.pack;
    if(i==18)return (uint8_t)ns_b.target;
    if(i+1u==ns_b.wire_len)return 247;
    if(ns_b.gi>ns_b.glen || !ns_b.glen){
        unsigned left=(ns_b.block-1u)*HPF_BLOCK+ns_b.block_len-ns_b.pos;
        ns_b.glen=left<7?left:7;ns_b.gi=1;
        uint8_t mask=0;
        for(unsigned j=0;j<ns_b.glen;j++){
            uint8_t b=ns_b.raw[ns_b.pos++];ns_b.grp[j]=b;
            mask|=(uint8_t)((b>>7)<<j);ns_b.crc=cb_crc32_byte(ns_b.crc,b);
        }
        return mask;
    }
    return ns_b.grp[ns_b.gi++-1u]&127u;
}
static int ns_b_crc(void){
    uint8_t b[20];b[0]=3;hpf_digits(b+1,ns_b.block+1u);
    b[9]=3;b[10]=ns_pf_target.pack;b[11]=(uint8_t)ns_b.target;
    hpf_digits(b+12,~ns_b.crc);return hpf_send(b,sizeof b);
}
static int ns_b_rename(void){
    uint8_t b[36]={7,3,ns_pf_target.pack,(uint8_t)ns_b.target};
    memcpy(b+4,ns_b.name,ns_b.name_len);
    return hpf_send(b,4+ns_b.name_len);
}
static int ns_b_reply(const uint8_t *h,unsigned n){
    if(!ns_b.active || ns_b.stage!=NSB_WRITE)return 0;
    if(!ns_pf_match() || h[7]==5){ns_b_fail("Native retention write unverified");return 1;}
    if(h[7]!=4 || ns_b.phase==NB_STREAM)return 1;
    if(ns_b.phase==NB_HEADER || ns_b.phase==NB_BLOCK || ns_b.phase==NB_CRC){
        unsigned want=ns_b.phase==NB_HEADER?0:ns_b.phase==NB_BLOCK?ns_b.block:ns_b.block+1u;
        uint8_t d[8];hpf_digits(d,want);
        if(n<19 || memcmp(h+8,d,8) || h[16]!=3 || h[17]!=ns_pf_target.pack || h[18]!=ns_b.target)return 1;
    }
    direct.deadline=plat_ms()+4000;
    switch(ns_b.phase){
    case NB_BEGIN:
        if(!ns_b_header()){ns_b_fail("Native retention header busy");return 1;}
        ns_b.phase=NB_HEADER;break;
    case NB_HEADER:
        ns_b.pos=ns_b.block=0;ns_b.crc=~0u;ns_b_block();break;
    case NB_BLOCK:
        if(ns_b.pos<CB_RUSE_PROJECT_SIZE){ns_b_block();break;}
        if(~ns_b.crc!=ns_r.native || !ns_b_crc()){ns_b_fail("Native retention CRC unverified");return 1;}
        ns_b.phase=NB_CRC;break;
    case NB_CRC:
        if(!ns_b_rename()){ns_b_fail("Native retention rename busy");return 1;}
        ns_b.phase=NB_NAME;break;
    case NB_NAME:
        ns_b_queue(NSB_AFTER);break;
    }
    return 1;
}
static int ns_b_read_done(void){
    if(!ns_b.active || (ns_b.stage!=NSB_SOURCE && ns_b.stage!=NSB_TARGET))return 0;
    if(!ns_pf_match() || ns_b.bad || ns_b.n!=CB_RUSE_PROJECT_SIZE ||
       direct.declared!=CB_RUSE_PROJECT_SIZE || ~direct.crc!=ns_r.native){
        ns_b_fail("Native retention reread differs");return 1;
    }
    if(ns_b.stage==NSB_SOURCE){ns_b_queue(NSB_TARGET);return 1;}
    ns_b.verified=1;ns_b.active=0;ns_r.pre_ok=1;ns_r_end_prior();
    return 1;
}
static int ns_b_poll(void){
    if(!ns_b.active)return 0;
    if(!ns_pf_match()){ns_b_fail("Native retention context changed");return 1;}
    enum direct_job job=ns_b.stage==NSB_LIST || ns_b.stage==NSB_AFTER?DR_SONG_PROJECTS:
                        ns_b.stage==NSB_WRITE?DR_PART_WRITE:DR_SONG_PROJECT;
    if(ns_b.queued){
        if(direct.job!=DR_IDLE){ns_b_fail("Native retention transport busy");return 1;}
        if(direct.quiet || direct.close_pending)return 1;
        ns_b.queued=0;ns_b.phase=NB_BEGIN;direct_begin(job);return 1;
    }
    if(direct.job!=job){ns_b_fail("Native retention interrupted");return 1;}
    if(ns_b.stage==NSB_WRITE && ns_b.phase==NB_STREAM){
        unsigned before=ns_b.wire;
        while(ns_b.wire<ns_b.wire_len && plat_midi_out_room(TO_USB)){
            unsigned left=ns_b.wire_len-ns_b.wire;
            uint8_t b0=ns_b_wire(),b1=left>1u?ns_b_wire():0,b2=left>2u?ns_b_wire():0;
            plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);
        }
        if(before!=ns_b.wire)direct.deadline=plat_ms()+4000;
        if(ns_b.wire==ns_b.wire_len)ns_b.phase=NB_BLOCK;
    }
    return 1;
}
