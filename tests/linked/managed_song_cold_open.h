/* SPDX-License-Identifier: MPL-2.0
 * Test-only first-managed-revision Open gate on synthetic media. No shipping
 * route, history selection, assigned takes or concurrent editor contract. */
#include "song_revision_binding.h"
enum { NSO_IDLE, NSO_PARTS, NSO_KNOBS, NSO_TITLE, NSO_READY, NSO_APPLY, NSO_REFUSED, NSO_COMPLETE, NSO_NATIVE };
static struct {
    unsigned state,target,pack,project,native,slot[3],count[3],bad,bytes;
    struct srb_file parts,title,native_file;
    uint8_t pair[SRB_PAIR4];
    uint8_t raw[65536],parts_bytes[65536],knob_bytes[8192];
    uint32_t knobs_crc;
    unsigned title_pending,title_recheck,parts_replayed;
    unsigned knob_size,parts_read,knob_read,parts_bad,knob_bad,knob_replay,apply_bad;
} ns_o;
static struct hpf_state ns_o_parts;
static struct st_observer ns_o_title;
static int so_guide_can_open(struct song_native_deps *,const struct sb_manual_guide *);
static int so_open_from_guide(struct sb_state *,struct song_native_deps *,struct sb_manual_guide *);
static int sb_project_archive(const struct song_native_deps *,const uint8_t *,unsigned);
static int ns_o_open_active(void);

static void ns_o_directory(struct song_native_deps *d){
    memset(&ns_o,0,sizeof ns_o);
    ns_o.target=1;ns_o.pack=d->pack;ns_o.project=d->project;
}
static int ns_o_block_auto(void){
    return ns_o.target && direct.have_pack && direct.known_project &&
        direct.pack==ns_o.pack && direct.project==ns_o.project &&
        ns_o.state!=NSO_APPLY && ns_o.state!=NSO_COMPLETE;
}
static void ns_o_row(struct song_native_deps *d,unsigned slot,const uint8_t *name,unsigned n){
    unsigned kind=3;
    if(st_locator(slot,name,n,d->project)){
        kind=2;if(st_locator(slot,name,n,d->project)!=1)ns_o.bad=1;
    }else if(sb_project_archive(d,name,n)){
        unsigned skip=0;while(skip<n && lib_digit(name[skip]))skip++;
        if(skip && skip<n && name[skip]=='_'){name+=skip+1;n-=skip+1;}
        kind=lib_ci(name,"CB Parts ",9)?0:1;
        if(n!=20 || memcmp(name+12,"0001",4))ns_o.bad=1;
    }else if(sc_archive_project(name,n,1)==d->project+1u)ns_o.bad=1;
    if(kind<3){ns_o.count[kind]++;ns_o.slot[kind]=slot;}
}
static int ns_o_bound(struct song_native_deps *d,struct sb_manual_guide *g){
    return d && g && direct.connected && sb_stopped() && !g->queued &&
        direct.have_pack && direct.known_project && !direct.parts_parked &&
        direct.pack==ns_o.pack && direct.project==ns_o.project &&
        d->pack==ns_o.pack && d->project==ns_o.project &&
        direct_le32(d->native_crc)==ns_o.native && g->reported_slot==ns_o.project;
}
/* A late Knobs error must not leave just the new notes playable. Only
   discard the Parts loaded by this Open, never another project's pages. */
static void ns_o_drop_partial(void){
    if(!ns_o.parts_replayed || !ks_parts_id.valid || direct.pack!=ns_o.pack ||
       direct.project!=ns_o.project || ks_parts_id.pack!=ns_o.pack ||
       ks_parts_id.project!=ns_o.project || ks_parts_id.slot!=ns_o.slot[0] ||
       ks_parts_id.size!=ns_o.parts.size || ks_parts_id.crc!=ns_o.parts.crc)return;
    hp_clear();ks_parts_id.valid=0;ns_o.parts_replayed=0;
}
static void ns_o_refuse(void){
    if(ns_o.state==NSO_APPLY)ns_o_drop_partial();
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_manual_guide *g=sb_guide(d);
    ns_o.state=NSO_REFUSED;
    if(s && d && g){
        sb_end_read();d->check_state=0;
        if(g->stage==SG_PCM || g->stage==SG_NATIVE)g->stage=SG_MATCH;
        s->phase=SB_READY;
    }
    direct_status("Managed song incomplete");app_redraw();
}
static void ns_o_queue(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,unsigned state){
    ns_o.state=state;ns_o.bytes=0;ns_o.bad=0;
    memset(&ns_o_parts,0,sizeof ns_o_parts);ns_o_parts.phase=HPF_VERIFY;
    memset(&ns_o_title,0,sizeof ns_o_title);
    d->check_slot=(uint8_t)ns_o.slot[state-NSO_PARTS];d->check_state=1;
    g->stage=SG_PCM;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();
}
static int ns_o_gate(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    if(ns_o.state==NSO_APPLY)return 0;
    if(!g || (g->stage!=SG_MATCH && g->stage!=SG_CHANGED && g->stage!=SG_NAMES_CHANGED))return 0;
    if(ns_o.state==NSO_REFUSED){direct_status("Managed song incomplete");return 1;}
    ns_o.pack=d->pack;ns_o.project=d->project;ns_o.native=direct_le32(d->native_crc);
    if(!so_guide_can_open(d,g) || ns_o.bad || ns_o.count[0]!=1 ||
       ns_o.count[1]!=1 || ns_o.count[2]!=1){
        ns_o_refuse();return 1;
    }
    ns_o.native_file=(struct srb_file){CB_RUSE_PROJECT_SIZE,ns_o.native,1};
    ns_o.title_pending=ns_o.title_recheck=ns_o.parts_replayed=0;
    ns_o_queue(s,d,g,NSO_PARTS);return 1;
}
static int ns_o_read_byte(unsigned pos,uint8_t b){
    if(ns_o.state<NSO_PARTS || ns_o.state>NSO_TITLE)return 0;
    if(pos>=sizeof ns_o.raw || pos!=ns_o.bytes){ns_o.bad=1;return 1;}
    if(ns_o.title_recheck){
        if(pos>=ns_o.title.size || b!=ns_o.raw[pos])ns_o.bad=1;
        ns_o.bytes++;return 1;
    }
    ns_o.raw[pos]=b;ns_o.bytes++;
    if(ns_o.state==NSO_PARTS)hpf_parse_byte(&ns_o_parts,pos,b);
    if(ns_o.state==NSO_TITLE)st_observe(&ns_o_title,pos,b);
    return 1;
}
static int ns_o_wave(const char *chunk,unsigned payload){
    const uint8_t *b=ns_o.raw;
    unsigned end=44u+payload+(payload&1u);
    if(ns_o.bytes<52 || end>ns_o.bytes-8u ||
       memcmp(b,"RIFF",4) || ks_le32(b+4)!=ns_o.bytes-8u ||
       memcmp(b+8,"WAVEfmt ",8) || ks_le32(b+16)!=16 ||
       memcmp(b+20,ks_fmt,16) || memcmp(b+36,chunk,4) ||
       ks_le32(b+40)!=payload || memcmp(b+end,"data",4) ||
       ks_le32(b+end+4)!=2u*KS_FRAMES || ns_o.bytes!=end+8u+2u*KS_FRAMES)return 0;
    for(unsigned i=44+payload;i<end;i++)if(b[i])return 0;
    for(unsigned i=end+8;i<ns_o.bytes;i++)if(b[i])return 0;
    return 1;
}
static int ns_o_knobs(void){
    const uint8_t *b=ns_o.raw;
    if(ns_o.bytes<76 || memcmp(b+44,"CBK1",4) || b[48]!=4 || b[49]>BP_NAMES ||
       b[50]!=1 || b[51] || !ns_o_wave("cbks",32u+KS_ROW*b[49]))return 0;
    for(unsigned i=0;i<b[49];i++)
        for(unsigned j=0;j<i;j++)
            if(!memcmp(b+76u+KS_ROW*i,b+76u+KS_ROW*j,2))return 0;
    memcpy(ns_o.pair,b+52,SRB_PAIR4);
    return ns_o.pair[1]==ns_o.slot[0] && ns_o.pair[2]==1 && !ns_o.pair[3];
}
static int ns_o_read_done(void){
    if(ns_o.state<NSO_PARTS || ns_o.state>NSO_TITLE)return 0;
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_manual_guide *g=sb_guide(d);
    if(!ns_o_bound(d,g) || ns_o.bad || ns_o.bytes!=direct.declared){ns_o_refuse();return 1;}
    if(ns_o.title_recheck){
        if(ns_o.bytes!=ns_o.title.size || direct_slot()!=ns_o.slot[2] ||
           direct_file_pack()!=ns_o.pack){ns_o_refuse();return 1;}
        sb_end_read();ns_o.title_recheck=0;d->check_state=0;
        ns_o.state=NSO_READY;g->stage=SG_MATCH;s->phase=SB_READY;
        return 1;
    }
    if(ns_o.state==NSO_PARTS){
        if(!ns_o_wave("cbpt",ns_o_parts.rd_size) ||
           !hpf_archive_valid(&ns_o_parts,ns_o.bytes,1)){ns_o_refuse();return 1;}
        /* Assigned WAVs require a separate verified take plan. Refuse them
           in this narrow first-revision experiment, not as a product limit. */
        for(unsigned i=0;i<6;i++)if(ns_o_parts.rd_refs[i*TAKE_REF_BYTES]){ns_o_refuse();return 1;}
        ns_o.parts=(struct srb_file){ns_o.bytes,~direct.crc,1};
        memcpy(ns_o.parts_bytes,ns_o.raw,ns_o.bytes);
    }else if(ns_o.state==NSO_KNOBS){
        if(ns_o.bytes>sizeof ns_o.knob_bytes || !ns_o_knobs()){ns_o_refuse();return 1;}
        ns_o.knob_size=ns_o.bytes;ns_o.knobs_crc=~direct.crc;
        memcpy(ns_o.knob_bytes,ns_o.raw,ns_o.bytes);
    }else{
        if(!st_finish(&ns_o_title,ns_o.bytes,d->pack,d->project,d->native_crc,1)){
            ns_o_refuse();return 1;
        }
        ns_o.title=(struct srb_file){ns_o.bytes,st_crc(&ns_o_title.record),1};
        if(srb_check(4,ns_o.pair,SRB_PAIR4,&ns_o.native_file,&ns_o.parts,&ns_o.title)!=SRB_COMPLETE){
            ns_o_refuse();return 1;
        }
    }
    sb_end_read();
    if(ns_o.state!=NSO_TITLE){ns_o_queue(s,d,g,ns_o.state+1);return 1;}
    /* Re-read native once after the archive proof, before releasing the
       guide. The direct reader verifies complete ordered bytes and CRC. */
    ns_o.state=NSO_NATIVE;d->check_state=0;g->stage=SG_NATIVE;
    s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();return 1;
}
static int ns_o_native_done(void){
    if(ns_o.state!=NSO_NATIVE)return 0;
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_manual_guide *g=sb_guide(d);
    if(!ns_o_bound(d,g) || direct.declared!=CB_RUSE_PROJECT_SIZE || ~direct.crc!=ns_o.native){
        ns_o_refuse();return 1;
    }
    /* Native and PCM verification may outlive a disappearing commit
       marker. The last archive in raw is still the exact approved Title. */
    ns_o.title_pending=1;
    sb_end_read();ns_o.state=NSO_READY;g->stage=SG_MATCH;s->phase=SB_READY;return 1;
}
static int ns_o_poll(void){
    if(ns_o.state==NSO_APPLY && !ns_o_open_active()){
        ns_o_refuse();return 1;
    }
    if((ns_o.state>=NSO_PARTS && ns_o.state<=NSO_TITLE) || ns_o.state==NSO_NATIVE){
        struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
        if(!ns_o_bound(d,sb_guide(d))){ns_o_refuse();return 1;}
        return 0;
    }
    if(ns_o.state!=NSO_READY)return 0;
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    struct sb_manual_guide *g=sb_guide(d);
    if(!ns_o_bound(d,g)){ns_o_refuse();return 1;}
    if(direct.job!=DR_IDLE || direct.quiet || direct.close_pending)return 1;
    if(ns_o.title_pending){
        ns_o.title_pending=0;ns_o.title_recheck=1;
        ns_o_queue(s,d,g,NSO_TITLE);return 1;
    }
    ns_o.state=NSO_APPLY;
    so_open_from_guide(s,d,g);
    return 1;
}
static int ns_o_allow_knobs(void){
    return ns_o.state==NSO_APPLY && ns_o_open_active() && bp_ks.pack==ns_o.pack &&
        bp_ks.project==ns_o.project && bp_ks.slot[bp_ks.tried]==ns_o.slot[1] && ks_same_project();
}
/* The recall reads again after the guide releases. Compare EVERY byte to the
   validated preflight copy before feeding the actual live parsers, so an
   intervening replacement cannot inject a different performance. The
   existing Parts loader still clears its old live pages at read start:
   preserving those pages across a late I/O failure is separate work. */
static int ns_o_part_target(struct hpf_state *f){
    return ns_o.state==NSO_APPLY && ns_o_open_active() && f && f->phase==HPF_READING &&
        f->pack==ns_o.pack && f->project==ns_o.project;
}
static int ns_o_part_byte(struct hpf_state *f,unsigned pos,uint8_t b){
    if(!ns_o_part_target(f))return 0;
    if(!pos){ns_o.parts_read=0;ns_o.parts_bad=0;}
    if(pos!=ns_o.parts_read || pos>=ns_o.parts.size || b!=ns_o.parts_bytes[pos])ns_o.parts_bad=1;
    ns_o.parts_read++;return 1;
}
static int ns_o_part_replay(struct hpf_state *f){
    if(!ns_o_part_target(f))return 1;
    if(ns_o.parts_bad || ns_o.parts_read!=ns_o.parts.size || direct.declared!=ns_o.parts.size ||
       ~direct.crc!=ns_o.parts.crc || f->slot[f->tried]!=ns_o.slot[0] || f->gen[f->tried]!=1){
        ns_o.apply_bad=1;return 0;
    }
    ns_o.parts_replayed=1;
    for(unsigned i=0;i<ns_o.parts.size;i++)hpf_parse_byte(f,i,ns_o.parts_bytes[i]);
    return 1;
}
static int ns_o_knob_target(void){
    return ns_o.state==NSO_APPLY && ns_o_open_active() && !bp_ks.verify &&
        bp_ks.pack==ns_o.pack && bp_ks.project==ns_o.project;
}
static int ns_o_knob_byte(unsigned pos,uint8_t b){
    if(ns_o.knob_replay || !ns_o_knob_target())return 0;
    if(!pos){ns_o.knob_read=0;ns_o.knob_bad=0;}
    if(pos!=ns_o.knob_read || pos>=ns_o.knob_size || b!=ns_o.knob_bytes[pos])ns_o.knob_bad=1;
    ns_o.knob_read++;return 1;
}
static int ns_o_knob_replay(void){
    if(!ns_o_knob_target())return 1;
    if(ns_o.apply_bad || ns_o.knob_bad || ns_o.knob_read!=ns_o.knob_size || direct.declared!=ns_o.knob_size ||
       ~direct.crc!=ns_o.knobs_crc || !ns_o_allow_knobs()){
        ns_o.apply_bad=1;return 0;
    }
    ns_o.knob_replay=1;
    for(unsigned i=0;i<ns_o.knob_size;i++)bp_store_read_byte(i,ns_o.knob_bytes[i]);
    ns_o.knob_replay=0;return 1;
}

static void ns_o_finish(unsigned parts,unsigned missing){
    if(ns_o.state!=NSO_APPLY)return;
    if(!ns_o.apply_bad && parts==1 && !missing && ks_parts_id.valid &&
       ks_parts_id.pack==ns_o.pack && ks_parts_id.project==ns_o.project &&
       ks_parts_id.slot==ns_o.slot[0] && ks_parts_id.gen==1 &&
       ks_parts_id.size==ns_o.parts.size && ks_parts_id.crc==ns_o.parts.crc &&
       ks_pr.state==2 && ks_pr.version==4 && !memcmp(ks_pr.rpair,ns_o.pair,SRB_PAIR4) &&
       direct.bp_ready==2 && direct.pack==ns_o.pack && direct.project==ns_o.project){
        ns_o.state=NSO_COMPLETE;
    }else{
        ns_o_drop_partial();
        ns_o.state=NSO_REFUSED;direct_status("Managed song incomplete");
    }
}
