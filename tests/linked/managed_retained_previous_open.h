/* SPDX-License-Identifier: MPL-2.0
 * Test-only explicit Previous of a changed-native managed revision.
 * The logical archive namespace is not the physical retained project slot.
 * Never issue an automatic Program Change or write to the retained slot.
 */
#include "retained_native_locator.h"
enum { RH_IDLE,RH_LIST,RH_READ,RH_WAIT,RH_CONFIRM,RH_APPLY };
static struct {
    unsigned stage,queued,pack,source,target,gen,expected,rows,last,matches,n,bad;
    uint32_t native,title;
    struct song_native_deps deps;
    uint8_t raw[CB_RUSE_PROJECT_SIZE]; /* temporary host only */
} rh;

static int rh_live(unsigned slot){
    return direct.connected && direct.have_pack && direct.known_project && !direct.parts_parked &&
           direct.pack==rh.pack && direct.project==slot && sb_stopped();
}
static void rh_refuse(void){rh.stage=rh.queued=RH_IDLE;ns_o_refuse();}
static unsigned rh_archive_project(unsigned physical){
    return rh.stage==RH_APPLY && ns_o.state==NSO_APPLY && physical==rh.target && rh_live(rh.target)?rh.source:physical;
}
static int rh_block_auto(void){
    if(!rh.stage)return 0;
    if(rh.stage==RH_APPLY){
        if(!direct.have_pack || !direct.known_project || direct.pack!=rh.pack || direct.project!=rh.target){
            rh.stage=RH_IDLE;return 0;
        }
        return ns_o.state!=NSO_APPLY;
    }
    return 1;
}
static int rh_save_block(void){
    if(rh.stage==RH_APPLY && (!direct.have_pack || !direct.known_project ||
       direct.pack!=rh.pack || direct.project!=rh.target)){rh.stage=RH_IDLE;return 0;}
    return rh.stage && direct.have_pack && direct.known_project && direct.pack==rh.pack;
}
static void rh_context_closed(void){
    if(rh.stage && rh.stage!=RH_APPLY){rh.stage=RH_IDLE;ns_o.state=NSO_REFUSED;}
}
static unsigned rh_native_slot(unsigned fallback){return rh.stage==RH_READ || rh.stage==RH_CONFIRM?rh.target:fallback;}
static void rh_queue(unsigned stage){
    sb_end_read();rh.stage=stage;rh.queued=1;rh.n=rh.bad=0;
    if(stage==RH_READ)memset(&rh.deps,0,sizeof rh.deps);
}
/* Old metadata is matched before the native scan, but the old file is
 * NOT considered verified until the actual retained slot is read. */
static int rh_begin(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    if(ns_o.gen!=1 || srb_le32(ns_o.pair+12)==ns_o.native)return 0;
    if(!ns_o_bound(d,g) || ns_o.pair[0]!=3 || ns_o.pair[1]!=ns_o.slot[0] || ns_o.pair[2]!=1 || ns_o.pair[3] ||
       !srb_exact(&ns_o.parts,srb_le32(ns_o.pair+4),srb_le32(ns_o.pair+8)) ||
       !srb_exact(&ns_o.title,srb_le32(ns_o.pair+16),srb_le32(ns_o.pair+20))){ns_o_refuse();return 1;}
    memset(&rh,0,sizeof rh);rh.pack=ns_o.pack;rh.source=ns_o.project;rh.gen=ns_o.gen;
    rh.native=srb_le32(ns_o.pair+12);rh.title=srb_le32(ns_o.pair+20);rh.expected=255;
    ns_o.state=NSO_HIST;s->phase=SB_WAIT;g->stage=SG_NATIVE;
    rh_queue(RH_LIST);direct_status("Checking retained native project");return 1;
}
static int rh_directory(const uint8_t *h,unsigned n){
    if(rh.stage!=RH_LIST || direct.job!=DR_SONG_PROJECTS)return 0;
    if(!rh_live(rh.source)){rh_refuse();return 1;}
    if(n<10 || h[8]!=3 || h[9]!=rh.pack)return 1;
    if(h[7]==11){
        if(n!=12 || rh.expected!=255 || h[10]+128u*h[11]>64){rh_refuse();return 1;}
        rh.expected=h[10]+128u*h[11];
    }else if(h[7]==12){
        unsigned slot=h[10],end=n;
        while(end>11 && !h[end-1])end--;
        if(n<=11 || n>sizeof direct.header || slot>=64 || rh.expected==255 ||
           rh.rows>=rh.expected || (rh.rows && slot<=rh.last) || end==11 || end-11>48){rh_refuse();return 1;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){rh_refuse();return 1;}
        rh.rows++;rh.last=slot;
        if(rnl_match((const char *)h+11,end-11,rh.pack,rh.source,rh.gen,slot,rh.native,rh.title)){
            rh.target=slot;rh.matches++;
        }
    }else return 1;
    direct.deadline=plat_ms()+4000;
    if(rh.expected==rh.rows){
        if(rh.matches!=1){rh_refuse();return 1;}
        rh_queue(RH_READ);
    }
    return 1;
}
static int rh_byte(unsigned pos,uint8_t b){
    if((rh.stage!=RH_READ && rh.stage!=RH_CONFIRM) || direct.job!=DR_SONG_PROJECT)return 0;
    if(!pos)rh.n=rh.bad=0;
    if(pos!=rh.n || pos>=sizeof rh.raw){rh.bad=1;return 1;}
    if(rh.stage==RH_READ){rh.raw[pos]=b;snd_byte(&rh.deps,pos,b);}
    else if(rh.raw[pos]!=b)rh.bad=1;
    rh.n++;return 1;
}
static int rh_native_done(void){
    if(rh.stage!=RH_READ && rh.stage!=RH_CONFIRM)return 0;
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_manual_guide *g=sb_guide(d);
    unsigned expected=rh.stage==RH_READ?rh.source:rh.target;
    if(!s || !d || !g || !rh_live(expected) || !rh.matches || rh.bad || rh.n!=CB_RUSE_PROJECT_SIZE ||
       direct.declared!=CB_RUSE_PROJECT_SIZE || ~direct.crc!=rh.native || direct_slot()!=rh.target ||
       direct_file_pack()!=rh.pack || !snd_valid(&rh.deps) || rh.deps.unknown_flips){rh_refuse();return 1;}
    if(rh.stage==RH_READ){
        struct srb_file native={CB_RUSE_PROJECT_SIZE,rh.native,1};
        /* Initial narrow path requires the same sample reference set. B's
         * guide checked the names, not historical sample identity. */
        if(memcmp(d->base,rh.deps.base,8) || memcmp(d->flips,rh.deps.flips,16) ||
           srb_check(4,ns_o.pair,SRB_PAIR4,&native,&ns_o.parts,&ns_o.title)!=SRB_COMPLETE){rh_refuse();return 1;}
        ns_o.native_file=native;ns_o.native=rh.native;ns_o.project=rh.target;
        d->project=(uint8_t)rh.target;
        for(unsigned i=0;i<4;i++)d->native_crc[i]=(uint8_t)(rh.native>>(8*i));
        sb_end_read();rh.stage=RH_WAIT;g->stage=SG_PROJECT;g->queued=g->busy=0;s->phase=SB_READY;
        direct_status("Select retained project on Rhythm");app_redraw();return 1;
    }
    if(!ns_o_bound(d,g) || g->stage!=SG_NATIVE){rh_refuse();return 1;}
    sb_end_read();rh.stage=RH_APPLY;ns_o.state=NSO_READY;g->stage=SG_MATCH;s->phase=SB_READY;return 1;
}
static int rh_poll(void){
    if(!rh.stage || rh.stage==RH_APPLY)return 0;
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_manual_guide *g=sb_guide(d);
    if(!s || !d || !g){rh.stage=RH_IDLE;ns_o.state=NSO_REFUSED;return 0;}
    if(rh.stage==RH_WAIT){if(g->stage!=SG_PROJECT){rh_refuse();return 1;}return 0;}
    if(rh.stage==RH_CONFIRM){if(!rh_live(rh.target)){rh_refuse();return 1;}return 0;}
    if(!ns_o_bound(d,g) || !rh_live(rh.source)){rh_refuse();return 1;}
    enum direct_job job=rh.stage==RH_LIST?DR_SONG_PROJECTS:DR_SONG_PROJECT;
    if(rh.queued){
        if(direct.job!=DR_IDLE){rh_refuse();return 1;}
        if(direct.close_pending || direct.quiet)return 1;
        rh.queued=0;direct_begin(job);return 1;
    }
    if(direct.job!=job){rh_refuse();return 1;}
    return 1;
}
static int rh_input(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,uint32_t push){
    if(rh.stage!=RH_WAIT)return 0;
    if(!(push&(1u<<B_SEL)))return 1; /* no auto Load on Rhythm in this prototype */
    if(!rh_live(rh.target) || g->queued || g->reported_slot!=rh.target || d->project!=rh.target){
        direct_status("Select retained project on Rhythm");app_redraw();return 1;
    }
    if(direct.job!=DR_IDLE || direct.quiet || direct.close_pending || direct.kit_pending || direct.wanted || hpf_busy() || ks_saving() || rs_busy()){
        direct_status("Rhythm busy - confirm again");app_redraw();return 1;
    }
    rh.stage=RH_CONFIRM;rh.n=rh.bad=0;g->stage=SG_RECHECK;
    s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();sb_poll();return 1;
}
