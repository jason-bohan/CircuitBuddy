/* SPDX-License-Identifier: MPL-2.0
 * Test-only pre-Parts probe of listed Knobs records for automatic recall.
 * Managed v4 is deliberately parked even if the title exists: actual
 * explicit verified Open is the only supported v4 application route.
 * The opt-in Parts-intent successor also probes Parts versions before
 * Knobs. Without that marker, absence of Knobs cannot distinguish legacy.
 */
#ifndef NS_TEST_PARTS_INTENT
#define NS_TEST_PARTS_INTENT 0
#endif
enum { NSA_IDLE, NSA_UNKNOWN, NSA_READING, NSA_LEGACY, NSA_PARKED };
static struct {
    unsigned state,pack,project,count,which,slot[2],gen[2],bad,n,rows;
    unsigned part_probe,part_count,part_which,part_slot[2],part_gen[2];
    uint8_t raw[8192];
} ns_a;

static int ns_a_bound(void){
    return direct.have_pack && direct.known_project && !direct.parts_parked &&
        direct.pack==ns_a.pack && direct.project==ns_a.project;
}
static void ns_a_project(void){
    memset(&ns_a,0,sizeof ns_a);
    if(direct.known_project){ns_a.state=NSA_UNKNOWN;ns_a.pack=direct.pack;ns_a.project=direct.project;}
}
static void ns_a_reset(void){memset(&ns_a,0,sizeof ns_a);}
static void ns_a_cancel(void){
    if(ns_a.state==NSA_READING)ns_a.state=NSA_UNKNOWN;
}
static int ns_a_block_buddy(void){
    return ns_a_bound() && !ns_o_open_active() &&
        !(ns_o.state==NSO_COMPLETE && ns_o.pack==ns_a.pack && ns_o.project==ns_a.project) &&
        (ns_a.state==NSA_UNKNOWN || ns_a.state==NSA_READING || ns_a.state==NSA_PARKED);
}
static int ns_a_parked(void){
    return ns_a_bound() && ns_a.state==NSA_PARKED && !ns_o_open_active();
}
static int ns_a_needs_probe(void){
    return ns_a_bound() && ns_a.state==NSA_UNKNOWN && bp_live();
}
static void ns_a_list(struct hpf_state *f){
    if(!f || f->phase!=HPF_LOAD_LIST || ns_o_open_active())return;
    memset(&ns_a,0,sizeof ns_a);
    ns_a.state=NSA_UNKNOWN;ns_a.pack=f->pack;ns_a.project=f->project;
}
static void ns_a_name(struct hpf_state *f,unsigned id,const uint8_t *s,unsigned len){
    if(!f || f->phase!=HPF_LOAD_LIST || ns_a.state!=NSA_UNKNOWN || ns_o_open_active())return;
    if(++ns_a.rows!=direct.row_count)ns_a.bad=1;
    unsigned gen=ks_name_gen(s,len,f->project+1u);
    if(!gen){
        /* A recognisable same-project knob family with a malformed locator
           cannot establish that this is ordinary legacy-only media. */
        unsigned at=0;while(at<len && lib_digit(s[at]))at++;
        if(at && at<len && s[at]=='_')at++;else at=0;
        if(len-at>=11 && lib_ci(s+at,"CB Knobs ",9) &&
           lib_digit(s[at+9]) && lib_digit(s[at+10]) &&
           (unsigned)((s[at+9]-'0')*10+s[at+10]-'0')==f->project+1u)ns_a.bad=1;
        return;
    }
    if(ns_a.count>=2 || (ns_a.count && (gen==ns_a.gen[0] || id==ns_a.slot[0]))){
        ns_a.bad=1;return;
    }
    ns_a.slot[ns_a.count]=id;ns_a.gen[ns_a.count++]=gen;
}
static void ns_a_park(struct hpf_state *f,const char *why){
    /* This is a refusal to apply Buddy archives, not a native project
       selection refusal. Never issue a PC, SAVE, delete or sample write. */
    ns_a.state=NSA_PARKED;
    if(f){f->load_pending=0;f->phase=HPF_IDLE;hpf_release();}
    if(direct.job==DR_PART_READ)direct_end();
    direct.quiet=plat_ms()+250;
    direct_status(why);
}
static void ns_a_read(void){
    ns_a.state=NSA_READING;ns_a.n=0;ns_a.bad=0;
    direct_begin(DR_PART_READ);
}
static int ns_a_begin(struct hpf_state *f){
    if(ns_o_open_active())return 0;   /* explicit #1241 proof already exists */
    if(!ns_a_bound() || ns_a.bad){ns_a_park(f,"Knob archive unverified");return 1;}
    if(NS_TEST_PARTS_INTENT && f->slot[0]!=HPF_NONE){
        /* Every retained Parts candidate must classify. An older marked
           candidate cannot be applied by silent legacy fallback. */
        if(!f->listed || f->listed>2 || (f->listed==2 &&
           (f->slot[1]==HPF_NONE || f->slot[1]==f->slot[0] || f->gen[0]==f->gen[1]))){
            ns_a_park(f,"Parts archive unverified");return 1;
        }
        ns_a.part_probe=1;ns_a.part_count=f->listed;ns_a.part_which=0;
        for(unsigned i=0;i<ns_a.part_count;i++){
            ns_a.part_slot[i]=f->slot[i];ns_a.part_gen[i]=f->gen[i];
        }
        ns_a_read();return 1;
    }
    if(!ns_a.count){ns_a.state=NSA_LEGACY;return 0;}
    ns_a.which=0;ns_a_read();return 1;
}
static int ns_a_reading(void){return ns_a.state==NSA_READING;}
static unsigned ns_a_slot(void){
    return ns_a.part_probe?ns_a.part_slot[ns_a.part_which]:ns_a.slot[ns_a.which];
}
static int ns_a_byte(unsigned pos,uint8_t b){
    if(!ns_a_reading())return 0;
    if(pos!=ns_a.n || pos>=(ns_a.part_probe?65535u:sizeof ns_a.raw)){ns_a.bad=1;return 1;}
    /* For the Parts version probe only the header is needed. The actual
       direct reader still checks the entire ordered file and its CRC. */
    if(pos<sizeof ns_a.raw)ns_a.raw[pos]=b;
    ns_a.n++;return 1;
}
/* A positive ordinary v1-v3 classification requires complete framing,
   generation, row uniqueness and valid pairing flags. Never interpret v4
   as legacy, nor fall back to another file merely because its read works. */
static int ns_a_legacy(void){
    const uint8_t *b=ns_a.raw;
    if(ns_a.bad || ns_a.n!=direct.declared || ns_a.n<60u+2u*KS_FRAMES ||
       memcmp(b,"RIFF",4) || ks_le32(b+4)!=ns_a.n-8u ||
       memcmp(b+8,"WAVEfmt ",8) || ks_le32(b+16)!=16 ||
       memcmp(b+20,ks_fmt,16) || memcmp(b+36,"cbks",4) ||
       memcmp(b+44,"CBK1",4))return 0;
    unsigned version=b[48],rows=b[49],gen=b[50]|(unsigned)b[51]<<8;
    if(version<1 || version>3 || rows>BP_NAMES || gen!=ns_a.gen[ns_a.which])return 0;
    unsigned head=ks_head(version),payload=head+KS_ROW*rows,end=44u+payload+(payload&1u);
    if(ks_le32(b+40)!=payload || ns_a.n!=end+8u+2u*KS_FRAMES ||
       memcmp(b+end,"data",4) || ks_le32(b+end+4)!=2u*KS_FRAMES ||
       (version>=2 && b[52]>(version==3?3u:1u)))return 0;
    for(unsigned i=0;i<rows;i++)for(unsigned j=0;j<i;j++)
        if(!memcmp(b+44u+head+KS_ROW*i,b+44u+head+KS_ROW*j,2))return 0;
    return 1;
}
static int ns_a_legacy_parts_header(void){
    const uint8_t *b=ns_a.raw;
    if(ns_a.bad || ns_a.n!=direct.declared || ns_a.n<60u+2u*HPF_FRAMES ||
       memcmp(b,"RIFF",4) || ks_le32(b+4)!=ns_a.n-8u ||
       memcmp(b+8,"WAVEfmt ",8) || ks_le32(b+16)!=16 ||
       memcmp(b+20,hpf_fmt,16) || memcmp(b+36,"cbpt",4) ||
       memcmp(b+44,"CBP1",4))return 0;
    unsigned version=b[48],flags=b[49],gen=b[50]|(unsigned)b[51]<<8;
    unsigned payload=ks_le32(b+40);
    return (version==1 || version==2) && !(flags&~HPF_FLAGS) &&
        gen==ns_a.part_gen[ns_a.part_which] && payload>=8 && payload<=ns_a.n-52u &&
        ns_a.n==52u+payload+(payload&1u)+2u*HPF_FRAMES;
}
static void ns_a_finish_legacy(struct hpf_state *f){
    ns_a.state=NSA_LEGACY;direct.quiet=plat_ms()+250;
    if(f->slot[0]==HPF_NONE){ks_parts_id.valid=0;f->phase=HPF_IDLE;hpf_release();return;}
    f->tried=0;f->load_pending=2;
}
static int ns_a_done(struct hpf_state *f){
    if(!ns_a_reading())return 0;
    if(!f || !ns_a_bound() || !hpf_same_project(f)){
        ns_a_cancel();direct_end();return 1;
    }
    if(lib_playing()){hpf_pause_recall(f);return 1;}
    if(ns_a.part_probe){
        if(!ns_a.bad && ns_a.n>=52 && !memcmp(ns_a.raw+44,"CBP1",4) && ns_a.raw[48]==3){
            ns_a_park(f,"Managed song - Open in Songs");return 1;
        }
        if(!ns_a_legacy_parts_header()){ns_a_park(f,"Parts archive unverified");return 1;}
        direct_end();
        if(++ns_a.part_which<ns_a.part_count){ns_a_read();return 1;}
        ns_a.part_probe=0;
        if(ns_a.count){ns_a.which=0;ns_a_read();return 1;}
        ns_a_finish_legacy(f);return 1;
    }
    /* Candidate media always parks, even if its title is intact. We have
       not verified the title, native binding or referenced Parts here. */
    if(!ns_a.bad && ns_a.n>=52 && !memcmp(ns_a.raw+44,"CBK1",4) && ns_a.raw[48]==4){
        ns_a_park(f,"Managed song - Open in Songs");return 1;
    }
    if(!ns_a_legacy()){ns_a_park(f,"Knob archive unverified");return 1;}
    direct_end();
    if(++ns_a.which<ns_a.count){ns_a_read();return 1;}
    ns_a_finish_legacy(f);return 1;
}
static int ns_a_failed(struct hpf_state *f){
    if(!ns_a_reading())return 0;
    if(!ns_a_bound() || !f || !hpf_same_project(f)){ns_a_cancel();return 0;}
    ns_a_park(f,ns_a.part_probe?"Parts archive unverified":"Knob archive unverified");return 1;
}
