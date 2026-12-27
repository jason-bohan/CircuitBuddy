/* SPDX-License-Identifier: MPL-2.0
 * First append to a previously complete managed song, unchanged native only.
 * Dedicated temporary host; no production format, rotation or third revision.
 */
#include "song_revision_binding.h"
static struct {
    unsigned enabled,active,post,which,rows[3],slot[3],old_slot[3],bad,n;
    unsigned pre_ok,post_ok,native_read;
    uint32_t native;
    unsigned size[3];
    struct st_record old_title;
    struct st_observer title;
    struct hpf_state parser;
    struct srb_file parts,marker;
    uint8_t pair[SRB_PAIR4];
    uint8_t raw[65536],previous[3][65536];
} ns_r;

static unsigned ns_r_gen(void){return ns_r.enabled?2u:1u;}
static int ns_r_history(void){
    if(sb_title_ctx.history.bad)return 0;
    if(!sb_title_ctx.history.count)return !ns_r.enabled;
    struct song_native_deps *d=sb_deps(sb());
    const struct st_observer *t=sb_title(d);
    return sb_title_ctx.history.count==1 && st_complete(&sb_title_ctx.history) &&
        sb_title_ctx.state==ST_VALID && t && t->valid &&
        (!ns_r.enabled || !memcmp(&t->record,&ns_r.old_title,sizeof ns_r.old_title));
}
static int ns_r_capture(struct song_native_deps *d,const struct song_name_editor *e){
    if(!ns_r_history())return 0;
    if(!sb_title_ctx.history.count)return e->intent==SONG_NAME_SAVE;
    if(e->intent!=SONG_NAME_RENAME || sb_unchanged_name(e,sb_title(d)))return 0;
    memset(&ns_r,0,sizeof ns_r);ns_r.enabled=1;
    ns_r.old_title=sb_title(d)->record;ns_r.native=direct_le32(d->native_crc);
    return 1;
}
static void ns_r_reset_list(void){
    if(ns_r.enabled && (ns_pf_phase==NSP_PRE_LIST || ns_pf_phase==NSP_POST_LIST || ns_pf_final)){
        memset(ns_r.rows,0,sizeof ns_r.rows);ns_r.bad=0;
    }
}
static void ns_r_row(unsigned id,const uint8_t *name,unsigned len){
    if(!ns_r.enabled || (ns_pf_phase!=NSP_PRE_LIST && ns_pf_phase!=NSP_POST_LIST && !ns_pf_final))return;
    unsigned kind=3,gen=st_locator(id,name,len,ns_pf_target.slot);
    if(gen)kind=2;
    else if(sc_archive_project(name,len,1)==ns_pf_target.slot+1u){
        unsigned skip=0;while(skip<len && lib_digit(name[skip]))skip++;
        if(skip && skip<len && name[skip]=='_'){name+=skip+1;len-=skip+1;}
        if(len==20 && lib_ci(name,"CB Parts ",9)){kind=0;gen=sb_parts_generation(name,len);}
        else if(len==20 && lib_ci(name,"CB Knobs ",9)){kind=1;gen=ks_name_gen(name,len,ns_pf_target.slot+1u);}
        else ns_r.bad=1;
    }
    if(kind<3){
        if(gen!=1 || ns_r.rows[kind]++)ns_r.bad=1;
        ns_r.slot[kind]=id;
    }
}
static void ns_r_refuse(const char *why){
    ns_r.active=ns_r.native_read=0;
    ns_pf_fail(why);
}
static void ns_r_read(void){
    ns_r.n=0;ns_r.bad=0;
    memset(&ns_r.parser,0,sizeof ns_r.parser);ns_r.parser.phase=HPF_VERIFY;
    memset(&ns_r.title,0,sizeof ns_r.title);
    direct_begin(DR_PART_READ);
}
static int ns_r_list_done(struct hpf_state *f,unsigned safe,unsigned final){
    /* Exact one existing generation in every family. Never rotate old
       state or guess by an archive name. Keep the three new slots free. */
    if(safe<3 || !f || ns_r.bad || f->listed!=1 || bs_knob_files!=1 ||
       ns_r.rows[0]!=1 || ns_r.rows[1]!=1 || ns_r.rows[2]!=1 ||
       ns_r.slot[0]!=f->slot[0] || ns_r.slot[2]!=sb_title_ctx.history.slot){
        if(final){direct_end();f->phase=HPF_IDLE;f->load_pending=0;hpf_release();bp_store_drop_snapshot();}
        ns_r_refuse("Prior revision or space unverified");return 1;
    }
    if(ns_r.pre_ok && memcmp(ns_r.slot,ns_r.old_slot,sizeof ns_r.slot)){
        if(final){direct_end();f->phase=HPF_IDLE;f->load_pending=0;hpf_release();bp_store_drop_snapshot();}
        ns_r_refuse("Prior revision locator changed");return 1;
    }
    if(final){
        if(!ns_r.pre_ok || !ns_r.post_ok){
            direct_end();f->phase=HPF_IDLE;f->load_pending=0;hpf_release();bp_store_drop_snapshot();
            ns_r_refuse("Prior revision unverified");return 1;
        }
        ns_pf_final=0;return 0;   /* existing fresh-slot writer */
    }
    ns_r.post=ns_pf_phase==NSP_POST_LIST;
    ns_r.active=1;ns_r.which=0;
    direct_end();ns_r_read();return 1;
}
static int ns_r_poll(void){
    if(!ns_r.active)return 0;
    if(!ns_pf_match() || prg_owner()!=PRG_PARTS ||
       direct.job!=(ns_r.native_read?DR_SONG_PROJECT:DR_PART_READ))
        ns_r_refuse("Prior revision read unverified");
    return 1;   /* no other preflight phase can consume the read */
}
static int ns_r_reading(void){return ns_r.active && !ns_r.native_read;}
static unsigned ns_r_slot(void){return ns_r.slot[ns_r.which];}
static int ns_r_part_parser(struct hpf_state *f){return ns_r_reading() && ns_r.which==0 && f==&ns_r.parser;}
static int ns_r_byte(unsigned pos,uint8_t b){
    if(!ns_r_reading())return 0;
    if(pos!=ns_r.n || pos>=sizeof ns_r.raw){ns_r.bad=1;return 1;}
    ns_r.raw[pos]=b;ns_r.n++;
    if(ns_r.which==0)hpf_parse_byte(&ns_r.parser,pos,b);
    if(ns_r.which==2)st_observe(&ns_r.title,pos,b);
    return 1;
}
static int ns_r_wave(const char *chunk,unsigned payload){
    const uint8_t *b=ns_r.raw;unsigned end=44u+payload+(payload&1u);
    if(ns_r.n<52 || end>ns_r.n-8 || memcmp(b,"RIFF",4) || ks_le32(b+4)!=ns_r.n-8 ||
       memcmp(b+8,"WAVEfmt ",8) || ks_le32(b+16)!=16 || memcmp(b+20,ks_fmt,16) ||
       memcmp(b+36,chunk,4) || ks_le32(b+40)!=payload || memcmp(b+end,"data",4) ||
       ks_le32(b+end+4)!=2u*KS_FRAMES || ns_r.n!=end+8u+2u*KS_FRAMES)return 0;
    for(unsigned i=44+payload;i<end;i++)if(b[i])return 0;
    for(unsigned i=end+8;i<ns_r.n;i++)if(b[i])return 0;
    return 1;
}
static int ns_r_knobs(void){
    const uint8_t *b=ns_r.raw;
    if(ns_r.n<76 || ns_r.n>8192 || memcmp(b+44,"CBK1",4) || b[48]!=4 ||
       b[49]>BP_NAMES || b[50]!=1 || b[51] || !ns_r_wave("cbks",32u+KS_ROW*b[49]))return 0;
    for(unsigned i=0;i<b[49];i++)for(unsigned j=0;j<i;j++)
        if(!memcmp(b+76u+KS_ROW*i,b+76u+KS_ROW*j,2))return 0;
    memcpy(ns_r.pair,b+52,SRB_PAIR4);
    return ns_r.pair[1]==ns_r.slot[0] && ns_r.pair[2]==1 && !ns_r.pair[3];
}
static void ns_r_end_prior(void){
    ns_r.active=ns_r.native_read=0;direct_end();prg_release(PRG_PARTS);direct.quiet=plat_ms()+250;
    ns_pf_phase=ns_r.post?NSP_POST_DRAIN:NSP_PRE_DRAIN;
}
static int ns_r_done(void){
    if(!ns_r_reading())return 0;
    struct song_native_deps *d=sb_deps(sb());
    if(!d || !ns_pf_match() || ns_r.bad || ns_r.n!=direct.declared){ns_r_refuse("Prior archive unverified");return 1;}
    if(ns_r.post && (ns_r.size[ns_r.which]!=ns_r.n ||
       memcmp(ns_r.previous[ns_r.which],ns_r.raw,ns_r.n))){
        ns_r_refuse("Prior archive changed");return 1;
    }
    if(ns_r.which==0){
        if(ns_r.raw[48]!=3 || !ns_r_wave("cbpt",ns_r.parser.rd_size) ||
           !hpf_archive_valid(&ns_r.parser,ns_r.n,1)){ns_r_refuse("Prior Parts unverified");return 1;}
        for(unsigned i=0;i<6;i++)if(ns_r.parser.rd_refs[i*TAKE_REF_BYTES]){
            ns_r_refuse("Prior assigned takes unsupported");return 1;
        }
        ns_r.parts=(struct srb_file){ns_r.n,~direct.crc,1};
    }else if(ns_r.which==1){
        if(!ns_r_knobs()){ns_r_refuse("Prior Knobs unverified");return 1;}
    }else{
        if(!st_finish(&ns_r.title,ns_r.n,d->pack,d->project,d->native_crc,1) ||
           memcmp(&ns_r.title.record,&ns_r.old_title,sizeof ns_r.old_title)){
            ns_r_refuse("Prior title unverified");return 1;
        }
        ns_r.marker=(struct srb_file){ns_r.n,st_crc(&ns_r.title.record),1};
        struct srb_file native={CB_RUSE_PROJECT_SIZE,ns_r.native,1};
        if(srb_check(4,ns_r.pair,SRB_PAIR4,&native,&ns_r.parts,&ns_r.marker)!=SRB_COMPLETE){
            ns_r_refuse("Prior revision not bound");return 1;
        }
    }
    if(!ns_r.post){ns_r.size[ns_r.which]=ns_r.n;memcpy(ns_r.previous[ns_r.which],ns_r.raw,ns_r.n);}
    direct_end();
    if(++ns_r.which<3){ns_r_read();return 1;}
    if(!ns_r.post){
        /* Last read before fresh native READY: establish unchanged native
           bytes independently of the earlier inspection and READY. */
        ns_r.native_read=1;direct_begin(DR_SONG_PROJECT);return 1;
    }
    ns_r.post_ok=1;ns_r_end_prior();return 1;
}
static int ns_r_native_done(void){
    if(!ns_r.active || !ns_r.native_read)return 0;
    if(!ns_pf_match() || direct.declared!=CB_RUSE_PROJECT_SIZE || ~direct.crc!=ns_r.native){
        ns_r_refuse("Prior native project changed");return 1;
    }
    memcpy(ns_r.old_slot,ns_r.slot,sizeof ns_r.slot);ns_r.pre_ok=1;ns_r_end_prior();return 1;
}
static int ns_r_after_native(uint32_t crc){
    if(!ns_r.enabled || (ns_r.pre_ok && crc==ns_r.native))return 1;
    ns_r_refuse("Native changed; previous revision not retained");return 0;
}
