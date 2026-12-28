/* Original v5 receipt against the protected older native project's PCM.
 * All reads use the actual direct reader; no retroactive identity, no
 * sample restoration and no native audio data copied into RAM. */
enum { RP_BYTES=16+128*8,RP_APPLY=255 };
static unsigned rp_next_stage;

static unsigned rp_next_slot(unsigned slot){
    const uint8_t *r=ns_o.knob_bytes+76;
    while(slot<128 && !(r[slot/8]&(1u<<(slot%8))))slot++;
    return slot;
}
static int rp_context(void){
    if(rp_next_stage!=RP_APPLY)return rr_context();
    struct song_native_deps *d=sb_deps(sb());struct sb_manual_guide *g=sb_guide(d);
    return ns_o_bound(d,g) && rh_live(rh.target) && g->stage==SG_NATIVE;
}
static int rp_plan(void){
    const struct song_native_deps *d=&rh.deps;
    const uint8_t *r=ns_o.knob_bytes+76;uint8_t refs[16];
    if(ns_o.knob_bytes[48]!=5 || !snd_valid(d) || d->unknown_flips)return 0;
    memcpy(refs,d->flips,16);
    for(unsigned i=0;i<8;i++){
        if(d->base[i]>=128)return 0;
        refs[d->base[i]/8]|=(uint8_t)(1u<<(d->base[i]%8));
    }
    if(memcmp(refs,r,16))return 0;
    for(unsigned i=0;i<16;i++)if(refs[i]&~rp_rows[i])return 0;
    for(unsigned slot=0;slot<128;slot++){
        uint32_t size=ks_le32(r+16+slot*8),crc=ks_le32(r+20+slot*8);
        if(refs[slot/8]&(1u<<(slot%8))){if(size<44)return 0;}
        else if(size || crc)return 0;
    }
    return 1;
}
static int rp_start(unsigned next){
    rp_next_stage=next;
    if(!rp_context() || !rp_plan()){rr_fail();return 1;}
    rp_slot=rp_next_slot(0);rh.stage=RR_AUDIO;
    direct_end();direct.quiet=plat_ms()+250;return 1;
}
static int rp_done(void){
    if(rh.stage!=RR_AUDIO)return 0;
    unsigned slot=rp_slot;const uint8_t *r=ns_o.knob_bytes+76;
    if(!rp_context() || direct_slot()!=slot || direct_file_pack()!=rh.pack ||
       !spc_valid(&rp_check,direct.declared) || direct.declared!=ks_le32(r+16+slot*8) ||
       ~direct.crc!=ks_le32(r+20+slot*8)){rr_fail();return 1;}
    rp_slot=rp_next_slot(slot+1);direct_end();direct.quiet=plat_ms()+250;return 1;
}
static int rp_poll(void){
    if(!rp_context()){rr_fail();return 1;}
    if(direct.job==DR_SONG_PCM_READ)return 1;
    if(direct.job!=DR_IDLE){rr_fail();return 1;}
    if(direct.quiet || direct.close_pending)return 1;
    if(rp_slot>=128){
        rp_passes++;
        if(rp_next_stage==RP_APPLY){
            struct sb_state *s=sb();struct sb_manual_guide *g=sb_guide(sb_deps(s));
            nas_release(&rh.spool);sb_end_read();rh.stage=RH_APPLY;
            ns_o.state=NSO_READY;g->stage=SG_MATCH;s->phase=SB_READY;return 1;
        }
        return rr_ref_start(rp_next_stage);
    }
    memset(&rp_check,0,sizeof rp_check);direct_begin(DR_SONG_PCM_READ);return 1;
}
