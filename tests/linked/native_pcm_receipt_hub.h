
/* Candidate capture from the original native result, before Buddy publication.
 * A second complete read just before title publication refuses changed PCM.
 * This experiment does not yet certify assigned Buddy takes. */
static uint8_t ns_pcm_wire(unsigned pos){
    if(pos<NPR_BYTES)return npr_byte(&ns_pcm,pos);
    if(pos<NPR_BYTES+4)return (uint8_t)(ns_pcm_binding>>(8*(pos-NPR_BYTES)));
    return 0;
}
static int ns_pcm_context(void){
    struct sns_context live=ns_test_live();struct sb_state *s=sb();
    return s && s->joined && s->detail && live.stopped &&
        live.pack==ns_pf_target.pack && live.slot==ns_pf_target.slot &&
        ns_test_gate.phase==SNS_VERIFIED &&
        (ns_pcm_verify?bs_join_state==BS_DONE:ns_pf_match());
}
static void ns_pcm_failure(void){
    unsigned verify=ns_pcm_verify;ns_pcm_active=0;ns_pcm_verified=0;
    npr_release(&ns_pcm);
    if(direct.job==DR_SONG_PCM_READ)direct_end();
    if(verify){ns_m_fail();bs_join_status(BS_PARTS_ONLY,"PCM changed; title not saved");}
    else ns_pf_fail("Native PCM unverified");
}
static int ns_pcm_start(unsigned verify){
    struct song_native_deps *d=sb_deps(sb());
    ns_pcm_verify=verify;ns_pcm_verified=0;
    if(!ns_pcm_context() || !d){ns_pcm_failure();return 0;}
    if(!verify){
        if(!npr_init(&ns_pcm,d)){ns_pcm_failure();return 0;}
        for(unsigned i=0;i<16;i++)if(ns_pcm.plan[i]&~ns_pcm_listed[i]){
            ns_pcm_failure();return 0;
        }
        ns_pcm_slot=npr_next(&ns_pcm);
    }else{
        if(!npr_complete(&ns_pcm)){ns_pcm_failure();return 0;}
        ns_pcm_slot=0;
        while(ns_pcm_slot<128 && !(ns_pcm.plan[ns_pcm_slot/8]&(1u<<(ns_pcm_slot%8))))ns_pcm_slot++;
    }
    ns_pcm_active=1;return 1;
}
static unsigned ns_pcm_read_slot(unsigned fallback){return ns_pcm_active?ns_pcm_slot:fallback;}
static int ns_pcm_byte(unsigned pos,uint8_t b){
    if(!ns_pcm_active || direct.job!=DR_SONG_PCM_READ)return 0;
    spc_byte(&ns_pcm_check,pos,direct.declared,b);return 1;
}
static int ns_pcm_bad(void){if(!ns_pcm_active)return 0;ns_pcm_failure();return 1;}
static int ns_pcm_done(void){
    if(!ns_pcm_active)return 0;
    if(!ns_pcm_context() || direct_slot()!=ns_pcm_slot || direct_file_pack()!=ns_pf_target.pack ||
       !spc_valid(&ns_pcm_check,direct.declared)){ns_pcm_failure();return 1;}
    uint32_t size=direct.declared,crc=~direct.crc;unsigned slot=ns_pcm_slot;
    if(!ns_pcm_verify){
        if(!npr_record(&ns_pcm,slot,size,crc)){ns_pcm_failure();return 1;}
        ns_pcm_slot=npr_next(&ns_pcm);
    }else{
        for(unsigned i=0;i<4;i++)if(npr_byte(&ns_pcm,16+slot*8+i)!=(uint8_t)(size>>(i*8)) ||
            npr_byte(&ns_pcm,20+slot*8+i)!=(uint8_t)(crc>>(i*8))){ns_pcm_failure();return 1;}
        ns_pcm_slot++;
        while(ns_pcm_slot<128 && !(ns_pcm.plan[ns_pcm_slot/8]&(1u<<(ns_pcm_slot%8))))ns_pcm_slot++;
    }
    direct_end();direct.quiet=plat_ms()+250;return 1;
}
static int ns_pcm_poll(void){
    if(!ns_pcm_active)return 0;
    if(!ns_pcm_context()){ns_pcm_failure();return 1;}
    if(direct.job==DR_SONG_PCM_READ)return 1;
    if(direct.job!=DR_IDLE){ns_pcm_failure();return 1;}
    if(direct.quiet || direct.close_pending)return 1;
    if(ns_pcm_slot>=128){
        ns_pcm_active=0;
        if(ns_pcm_verify){ns_pcm_verified=1;return 0;}
        if(!npr_complete(&ns_pcm)){ns_pcm_failure();return 1;}
        ns_pf_final=1;direct_begin(DR_PART_SETTINGS);return 1;
    }
    memset(&ns_pcm_check,0,sizeof ns_pcm_check);
    direct_begin(DR_SONG_PCM_READ);return 1;
}
