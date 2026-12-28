/* SPDX-License-Identifier: MPL-2.0
 * Temporary compiled historical restore, not production device RAM/ABI.
 * Read protected A, explicit confirmation, fresh native slot only, then
 * independently reread source and target before the older Buddy applies.
 */
enum { RR_PCM=6,RR_READ,RR_PROJECTS,RR_APPROVE,RR_RECHECK,RR_FRESH,RR_WRITE,RR_AFTER,RR_TARGET,RR_POST,RR_VERIFY_PCM,RR_FINAL_PCM };
_Static_assert((unsigned)RR_TARGET==(unsigned)RR_TARGET_SLOT_STATE,"restore native read slot");
enum { RR_BEGIN,RR_HEADER,RR_STREAM,RR_BLOCK,RR_CRC,RR_NAME };
enum { RR_RECORD=20+CB_RUSE_PROJECT_SIZE,RR_DATA=44+RR_RECORD,RR_SIZE=RR_DATA+8+4800 };
static struct {
    unsigned failed_stage,failed_n,failed_bad,failed_line,failed_job,failed_phase,failed_pos,pcm,count,phase,block,pos,wire,wire_len,block_len,glen,gi,name_len,complete;
    uint32_t crc;
    uint8_t prior[8],map[8],prior_crc[4],dir_crc[4],grp[7];
    char name[32];
} rr;
static void rr_failure(unsigned line){rr.failed_line=line;rr.failed_job=direct.job;rr.failed_phase=rr.phase;rr.failed_pos=rr.pos;rr.failed_stage=rh.stage;rr.failed_n=rh.n;rr.failed_bad=rh.bad;if(direct.job!=DR_IDLE)direct_end();rr.complete=0;rh_refuse();}
#define rr_fail() rr_failure(__LINE__)
static void rr_queue(unsigned stage){
    if(direct.job!=DR_IDLE)direct_end();
    direct.quiet=plat_ms()+250;
    rh.stage=stage;rh.queued=1;rh.n=rh.bad=rh.rows=rh.last=0;rh.expected=255;
    if(stage==RR_PCM || stage==RR_VERIFY_PCM || stage==RR_FINAL_PCM)rh.matches=0;
    memset(rr.map,0,8);memset(rr.dir_crc,255,4);
}
static void rr_abort(void){
    if(rh.stage==RR_WRITE && direct.job==DR_PART_WRITE){direct_end();direct.quiet=plat_ms()+250;}
    if(rh.stage>=RR_PCM)rr.complete=0;
}
static void rr_begin(void){memset(&rr,0,sizeof rr);rh.matches=0;rr_queue(RR_PCM);}
static unsigned rr_pcm_slot(unsigned fallback){
    return rh.stage==RR_READ || rh.stage==RR_RECHECK || rh.stage==RR_POST?rr.pcm:fallback;
}
static unsigned rr_pcm_name(char *name,unsigned id){
    unsigned n=0,p=rh.source+1u;
    if(id>=100)name[n++]=(char)('0'+id/100u);
    name[n++]=(char)('0'+id/10u%10u);name[n++]=(char)('0'+id%10u);
    memcpy(name+n,"_CB Native ",11);n+=11;
    name[n++]=(char)('0'+p/10u);name[n++]=(char)('0'+p%10u);name[n++]='-';
    for(unsigned d=1000;d;d/=10)name[n++]=(char)('0'+rh.gen/d%10u);
    memcpy(name+n,".wav",4);return n+4;
}
static int rr_context(void){
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);struct sb_manual_guide *g=sb_guide(d);
    return s && d && g && rh_live(rh.source) && ns_o_bound(d,g);
}
static int rr_directory(const uint8_t *h,unsigned n){
    unsigned stage=rh.stage;
    if(stage!=RR_PCM && stage!=RR_VERIFY_PCM && stage!=RR_FINAL_PCM && stage!=RR_PROJECTS && stage!=RR_FRESH && stage!=RR_AFTER)return 0;
    if(!rr_context()){rr_fail();return 1;}
    unsigned pcm=stage==RR_PCM || stage==RR_VERIFY_PCM || stage==RR_FINAL_PCM,cap=pcm?128u:64u;
    if(n<10 || h[8]!=(pcm?5:3) || h[9]!=rh.pack)return 1;
    if(h[7]==11){
        if(n!=12 || rh.expected!=255 || h[10]+128u*h[11]>cap){rr_fail();return 1;}
        rh.expected=h[10]+128u*h[11];
    }else if(h[7]==12){
        unsigned slot=h[10],end=n;while(end>11 && !h[end-1])end--;
        if(n<=11 || n>sizeof direct.header || slot>=cap || end==11 || rh.expected==255 ||
           rh.rows>=rh.expected || (rh.rows && slot<=rh.last)){rr_fail();return 1;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){rr_fail();return 1;}
        rh.rows++;rh.last=slot;
        if(pcm){
            char name[32];unsigned len=rr_pcm_name(name,slot);
            if(len==end-11 && !memcmp(name,h+11,len)){
                if(stage!=RR_PCM && slot!=rr.pcm){rr_fail();return 1;}
                rr.pcm=slot;rh.matches++;
            }
        }else{
            rr.map[slot/8]|=(uint8_t)(1u<<(slot%8));
            if(stage==RR_AFTER && slot==rh.target){
                if(end-11!=rr.name_len || memcmp(h+11,rr.name,rr.name_len)){rr_fail();return 1;}
            }else{
                prg_crc_byte(rr.dir_crc,slot);prg_crc_byte(rr.dir_crc,end-11);
                for(unsigned i=11;i<end;i++)prg_crc_byte(rr.dir_crc,h[i]);
            }
        }
    }else return 1;
    direct.deadline=plat_ms()+4000;
    if(rh.rows!=rh.expected)return 1;
    if(pcm){
        if(rh.matches!=1){rr_fail();return 1;}
        rr_queue(stage==RR_PCM?RR_READ:stage==RR_VERIFY_PCM?RR_RECHECK:RR_POST);return 1;
    }
    if(stage==RR_PROJECTS){
        if(!prg_has(rr.map,rh.source)){rr_fail();return 1;}
        unsigned i=0;while(i<64 && prg_has(rr.map,i))i++;
        if(i==64){rr_fail();return 1;}
        rh.target=i;rr.count=rh.rows;memcpy(rr.prior,rr.map,8);memcpy(rr.prior_crc,rr.dir_crc,4);
        rr.name[0]=(char)('0'+i/10);rr.name[1]=(char)('0'+i%10);
        memcpy(rr.name+2,"_CB Audition.ncs",16);rr.name_len=18;
        struct sb_state *s=sb();struct sb_manual_guide *g=sb_guide(sb_deps(s));
        sb_end_read();rh.stage=RR_APPROVE;g->stage=SG_PROJECT;g->queued=g->busy=0;s->phase=SB_READY;
        direct_status("SEL: recover to empty pad");app_redraw();return 1;
    }
    uint8_t want[8];memcpy(want,rr.prior,8);
    if(stage==RR_AFTER)want[rh.target/8]|=(uint8_t)(1u<<(rh.target%8));
    if(rh.rows!=rr.count+(stage==RR_AFTER) || memcmp(want,rr.map,8) || memcmp(rr.prior_crc,rr.dir_crc,4)){rr_fail();return 1;}
    rr_queue(stage==RR_FRESH?RR_WRITE:RR_TARGET);return 1;
}
static uint8_t rr_le(uint32_t u,unsigned i){return (uint8_t)(u>>(8u*i));}
static uint8_t rr_byte_at(unsigned pos){
    if(pos<4)return (uint8_t)"RIFF"[pos];
    if(pos<8)return rr_le(RR_SIZE-8,pos-4);
    if(pos<16)return (uint8_t)"WAVEfmt "[pos-8];
    if(pos<20)return rr_le(16,pos-16);
    if(pos<36)return ks_fmt[pos-20];
    if(pos<40)return (uint8_t)"cbnt"[pos-36];
    if(pos<44)return rr_le(RR_RECORD,pos-40);
    if(pos<48)return (uint8_t)"CBNR"[pos-44];
    if(pos==48)return 1;
    if(pos==49)return (uint8_t)rh.pack;
    if(pos==50)return (uint8_t)rh.source;
    if(pos==51)return (uint8_t)rh.gen;
    if(pos<56)return rr_le(CB_RUSE_PROJECT_SIZE,pos-52);
    if(pos<60)return rr_le(rh.native,pos-56);
    if(pos<64)return rr_le(rh.title,pos-60);
    if(pos<RR_DATA)return rh.raw[pos-64];
    if(pos<RR_DATA+4)return (uint8_t)"data"[pos-RR_DATA];
    if(pos<RR_DATA+8)return rr_le(4800,pos-RR_DATA-4);
    return 0;
}
static int rr_pcm_byte(unsigned pos,uint8_t b){
    if(rh.stage!=RR_READ && rh.stage!=RR_RECHECK && rh.stage!=RR_POST)return 0;
    if(pos!=rh.n || pos>=RR_SIZE)rh.bad=1;
    else if(rh.stage==RR_READ && pos>=64 && pos<RR_DATA){
        rh.raw[pos-64]=b;snd_byte(&rh.deps,pos-64,b);
    }else if(b!=rr_byte_at(pos))rh.bad=1;
    rh.n++;return 1;
}
static int rr_pcm_done(void){
    unsigned stage=rh.stage;
    if(stage!=RR_READ && stage!=RR_RECHECK && stage!=RR_POST)return 0;
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);struct sb_manual_guide *g=sb_guide(d);
    if(!rr_context() || rh.bad || rh.n!=RR_SIZE || direct.declared!=RR_SIZE || direct_slot()!=rr.pcm ||
       direct_file_pack()!=rh.pack || !snd_valid(&rh.deps) || rh.deps.unknown_flips){rr_fail();return 1;}
    uint32_t crc=~0u;for(unsigned i=0;i<sizeof rh.raw;i++)crc=cb_crc32_byte(crc,rh.raw[i]);
    struct srb_file native={CB_RUSE_PROJECT_SIZE,~crc,1};
    if(~crc!=rh.native || memcmp(d->base,rh.deps.base,8) || memcmp(d->flips,rh.deps.flips,16) ||
       srb_check(4,ns_o.pair,SRB_PAIR4,&native,&ns_o.parts,&ns_o.title)!=SRB_COMPLETE){rr_fail();return 1;}
    if(stage==RR_READ){rr_queue(RR_PROJECTS);return 1;}
    if(stage==RR_RECHECK){rr_queue(RR_FRESH);return 1;}
    rr.complete=1;ns_o.native_file=native;ns_o.native=rh.native;ns_o.project=rh.target;d->project=(uint8_t)rh.target;
    for(unsigned i=0;i<4;i++)d->native_crc[i]=rr_le(rh.native,i);
    sb_end_read();rh.stage=RH_WAIT;g->stage=SG_PROJECT;g->queued=g->busy=0;s->phase=SB_READY;
    direct_status("Select recovered project on Rhythm");app_redraw();return 1;
}
static int rr_native_byte(unsigned pos,uint8_t b){
    if(rh.stage!=RR_TARGET)return 0;
    if(pos!=rh.n || pos>=sizeof rh.raw || b!=rh.raw[pos])rh.bad=1;
    rh.n++;return 1;
}
static int rr_native_done(void){
    if(rh.stage!=RR_TARGET)return 0;
    if(!rr_context() || rh.bad || rh.n!=sizeof rh.raw || direct.declared!=sizeof rh.raw ||
       ~direct.crc!=rh.native || direct_slot()!=rh.target){rr_fail();return 1;}
    rr_queue(RR_FINAL_PCM);return 1;
}
static int rr_header(void){
    uint8_t b[21];b[0]=1;hpf_digits(b+1,0);b[9]=3;b[10]=rh.pack;b[11]=rh.target;b[12]=1;
    hpf_digits(b+13,CB_RUSE_PROJECT_SIZE);return hpf_send(b,sizeof b);
}
static void rr_block(void){
    rr.block++;unsigned left=CB_RUSE_PROJECT_SIZE-rr.pos;rr.block_len=left<HPF_BLOCK?left:HPF_BLOCK;
    rr.wire=0;rr.wire_len=19u+rr.block_len+(rr.block_len+6u)/7u+1u;rr.glen=rr.gi=0;rr.phase=RR_STREAM;
}
static uint8_t rr_wire(void){
    unsigned i=rr.wire++;
    if(i<7)return direct_prefix[i];
    if(i==7)return 2;
    if(i<16){uint8_t d[8];hpf_digits(d,rr.block);return d[i-8];}
    if(i==16)return 3;
    if(i==17)return (uint8_t)rh.pack;
    if(i==18)return (uint8_t)rh.target;
    if(i+1u==rr.wire_len)return 247;
    if(rr.gi>rr.glen || !rr.glen){
        unsigned left=(rr.block-1u)*HPF_BLOCK+rr.block_len-rr.pos;
        rr.glen=left<7?left:7;rr.gi=1;uint8_t mask=0;
        for(unsigned j=0;j<rr.glen;j++){uint8_t b=rh.raw[rr.pos++];rr.grp[j]=b;mask|=(uint8_t)((b>>7)<<j);rr.crc=cb_crc32_byte(rr.crc,b);}
        return mask;
    }
    return rr.grp[rr.gi++-1u]&127u;
}
static int rr_reply(const uint8_t *h,unsigned n){
    if(rh.stage!=RR_WRITE)return 0;
    if(!rr_context() || h[7]==5){rr_fail();return 1;}
    if(h[7]!=4 || rr.phase==RR_STREAM)return 1;
    if(rr.phase==RR_HEADER || rr.phase==RR_BLOCK || rr.phase==RR_CRC){
        unsigned want=rr.phase==RR_HEADER?0:rr.phase==RR_BLOCK?rr.block:rr.block+1u;
        uint8_t d[8];hpf_digits(d,want);
        if(n<19 || memcmp(h+8,d,8) || h[16]!=3 || h[17]!=rh.pack || h[18]!=rh.target)return 1;
    }
    direct.deadline=plat_ms()+4000;
    switch(rr.phase){
    case RR_BEGIN:if(!rr_header()){rr_fail();return 1;}rr.phase=RR_HEADER;break;
    case RR_HEADER:rr.pos=rr.block=0;rr.crc=~0u;rr_block();break;
    case RR_BLOCK:{
        if(rr.pos<CB_RUSE_PROJECT_SIZE){rr_block();break;}
        uint8_t b[20];b[0]=3;hpf_digits(b+1,rr.block+1u);b[9]=3;b[10]=rh.pack;b[11]=rh.target;
        hpf_digits(b+12,~rr.crc);
        if(~rr.crc!=rh.native || !hpf_send(b,sizeof b)){rr_fail();return 1;}rr.phase=RR_CRC;break;}
    case RR_CRC:{
        uint8_t b[36]={7,3,(uint8_t)rh.pack,(uint8_t)rh.target};memcpy(b+4,rr.name,rr.name_len);
        if(!hpf_send(b,4+rr.name_len)){rr_fail();return 1;}rr.phase=RR_NAME;break;}
    case RR_NAME:rr_queue(RR_AFTER);break;
    }
    return 1;
}
static int rr_poll(void){
    if(rh.stage<RR_PCM)return 0;
    if(!rr_context()){rr_fail();return 1;}
    if(rh.stage==RR_APPROVE)return 0;
    enum direct_job job=(rh.stage==RR_PCM || rh.stage==RR_VERIFY_PCM || rh.stage==RR_FINAL_PCM)?DR_SONG_PCM:
        (rh.stage==RR_READ || rh.stage==RR_RECHECK || rh.stage==RR_POST)?DR_SONG_PCM_READ:
        rh.stage==RR_WRITE?DR_PART_WRITE:rh.stage==RR_TARGET?DR_SONG_PROJECT:DR_SONG_PROJECTS;
    if(rh.queued){
        if(direct.job!=DR_IDLE){rr_fail();return 1;}
        if(direct.close_pending || direct.quiet)return 1;
        rh.queued=0;rr.phase=RR_BEGIN;direct_begin(job);return 1;
    }
    if(direct.job!=job){rr_fail();return 1;}
    if(rh.stage==RR_WRITE && rr.phase==RR_STREAM){
        unsigned before=rr.wire;
        while(rr.wire<rr.wire_len && plat_midi_out_room(TO_USB)){
            unsigned left=rr.wire_len-rr.wire;
            uint8_t b0=rr_wire(),b1=left>1?rr_wire():0,b2=left>2?rr_wire():0;
            plat_midi_send(cb_usb_midi_sysex_packet(left,b0,b1,b2),TO_USB);
        }
        if(before!=rr.wire)direct.deadline=plat_ms()+4000;
        if(rr.wire==rr.wire_len)rr.phase=RR_BLOCK;
    }
    return 1;
}
static int rr_input(struct sb_state *s,struct sb_manual_guide *g,uint32_t push){
    if(rh.stage!=RR_APPROVE)return 0;
    if(!(push&(1u<<B_SEL)))return 1;
    if(!rr_context() || direct.job!=DR_IDLE || direct.quiet || direct.close_pending){rr_fail();return 1;}
    g->stage=SG_NATIVE;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();rr_queue(RR_VERIFY_PCM);return 1;
}
