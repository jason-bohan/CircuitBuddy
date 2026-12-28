/* #1231 test-only guard of a genuine original v5 receipt before and after
 * a successor native SAVE. Do not derive historical identity from B. */
enum { PP_BYTES=16+128*8 };
static unsigned pp_post,pp_slot;
static uint8_t pp_plan[16];
static struct song_pcm_check pp_check;

static int pp_match(void){
    return ns_pf_match() && ns_r.enabled && ns_b.verified &&
        (!pp_post || prg_owner()==PRG_PARTS);
}
static void pp_fail(void){
    pp_active=0;ns_r_refuse("Prior native PCM unverified");
}
static unsigned pp_next(unsigned slot){
    while(slot<128 && !(pp_plan[slot/8]&(1u<<(slot%8))))slot++;
    return slot;
}
static int pp_start(unsigned post){
    pp_post=post;
    if(!pp_match()){pp_fail();return 1;}
    const uint8_t *receipt=ns_r.previous[1]+76;
    if(!post){
        struct song_native_deps d={0};
        nas_rewind(&ns_b.spool);
        for(unsigned i=0;i<CB_RUSE_PROJECT_SIZE;i++){
            uint8_t b;
            if(!nas_read(&ns_b.spool,&b)){pp_fail();return 1;}
            snd_byte(&d,i,b);
        }
        if(!nas_end(&ns_b.spool) || !snd_valid(&d) || d.unknown_flips){pp_fail();return 1;}
        memcpy(pp_plan,d.flips,16);
        for(unsigned i=0;i<8;i++){
            if(d.base[i]>=128){pp_fail();return 1;}
            pp_plan[d.base[i]/8]|=(uint8_t)(1u<<(d.base[i]%8));
        }
    }else if(!pp_pre_ok){pp_fail();return 1;}
    if(memcmp(receipt,pp_plan,16)){pp_fail();return 1;}
    for(unsigned i=0;i<16;i++)if(pp_plan[i]&~pp_rows[i]){pp_fail();return 1;}
    for(unsigned i=0;i<128;i++){
        uint32_t size=ks_le32(receipt+16+i*8),crc=ks_le32(receipt+20+i*8);
        if(pp_plan[i/8]&(1u<<(i%8))){if(size<44){pp_fail();return 1;}}
        else if(size || crc){pp_fail();return 1;}
    }
    ns_r.active=0;pp_active=1;pp_slot=pp_next(0);
    direct_end();direct.quiet=plat_ms()+250;return 1;
}
static unsigned pp_read_slot(unsigned fallback){return pp_active?pp_slot:fallback;}
static int pp_byte(unsigned pos,uint8_t b){
    if(!pp_active || direct.job!=DR_SONG_PCM_READ)return 0;
    spc_byte(&pp_check,pos,direct.declared,b);return 1;
}
static int pp_done(void){
    if(!pp_active)return 0;
    const uint8_t *r=ns_r.previous[1]+76;unsigned slot=pp_slot;
    if(!pp_match() || direct_slot()!=slot || direct_file_pack()!=ns_pf_target.pack ||
       !spc_valid(&pp_check,direct.declared) || direct.declared!=ks_le32(r+16+slot*8) ||
       ~direct.crc!=ks_le32(r+20+slot*8)){pp_fail();return 1;}
    pp_slot=pp_next(slot+1);direct_end();direct.quiet=plat_ms()+250;return 1;
}
static int pp_bad(void){if(!pp_active)return 0;pp_fail();return 1;}
static int pp_poll(void){
    if(!pp_active)return 0;
    if(!pp_match()){pp_fail();return 1;}
    if(direct.job==DR_SONG_PCM_READ)return 1;
    if(direct.job!=DR_IDLE){pp_fail();return 1;}
    if(direct.quiet || direct.close_pending)return 1;
    if(pp_slot>=128){
        pp_active=0;
        if(pp_post){pp_post_ok=1;ns_r.post_ok=1;ns_r_end_prior();return 1;}
        pp_pre_ok=1;return rnp_start();
    }
    memset(&pp_check,0,sizeof pp_check);
    direct_begin(DR_SONG_PCM_READ);return 1;
}
