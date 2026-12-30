/* Test-only wiring for one in-place SAVE in an isolated linked host.
 * Exercise the existing Songs writer after post-SAVE readback, with an
 * opt-in candidate title binding in the managed temporary host only.
 * Only a first title explicitly confirmed at SAVE can be published.
 * No production routing or whole-song hardware proof. */
static uint32_t ns_link_epoch=1;
static struct sns_context ns_test_live(void){
    return (struct sns_context){ns_link_epoch,direct.pack,direct.project,
        direct.connected && direct.have_pack && direct.known_project && !direct.parts_parked && sb_stopped()};
}
static uint32_t ns_test_lease(void){
    struct hpf_state *f=hpf(0);
    return f && hpf_snapshot(f) && ks_snapshot_pages() && bs_join_state==BS_PARTS?
        1u+f->save_page:0;
}

/* Opt-in successor experiment. Keep the historical real-guest proof's
   wiring unchanged: its known live-store disturbance is still unresolved.
   These extra read-only sessions run only in a deterministic test host. */
enum { NSP_IDLE, NSP_PRE_SCAN, NSP_PRE_LIST, NSP_PRE_DRAIN, NSP_READY,
       NSP_POST_SCAN, NSP_POST_LIST, NSP_POST_DRAIN };
static uint8_t ns_pf_phase,ns_pf_prior,ns_pf_refused,ns_pf_final;
static struct sns_context ns_pf_target;
static uint32_t ns_pf_lease;
static int ns_pf_match(void){
    struct sns_context live=ns_test_live();struct sb_state *s=sb();
    return s && s->joined && s->detail && live.stopped && live.epoch==ns_pf_target.epoch &&
        live.pack==ns_pf_target.pack && live.slot==ns_pf_target.slot &&
        ns_test_lease()==ns_pf_lease && ns_pf_lease;
}
/* The name comes from the real editor. Keep a private copy across both
   verified writes, then use the guarded title writer exactly once. */
static struct song_name_editor ns_name;
static void ns_test_drop(void){
    ns_name.length=0;
    unsigned pf=ns_pf_phase;
    if(pf && (prg_owner()==PRG_PARTS || direct.job==DR_PART_LIST))direct_end();
    ns_pf_phase=NSP_IDLE;ns_pf_final=0;
    if(pf)prg_release(PRG_PARTS);
    sns_cancel(&ns_test_gate);
    struct hpf_state *f=hpf(0);
    if(f && f->phase==HPF_SAVE_SETTINGS){
        f->phase=HPF_IDLE;f->load_pending=0;hpf_release();
        bp_store_drop_snapshot();bs_join_status(BS_REFUSED,"Native SAVE unverified");
    }else if(pf){bp_store_drop_snapshot();bs_join_status(BS_REFUSED,"Native SAVE unverified");}
}
/* Candidate title-binding publication, isolated to the opt-in host. Knobs
   remains uncommitted until the actual title writer verifies every byte. */
enum { NSM_IDLE, NSM_PENDING, NSM_COMPLETE, NSM_PARTIAL };
static unsigned ns_m_state;
/* The disconnected host skips hpf_poll. Retire the lease while the old
   pages are still owned, retaining the transaction ID and its outcome. */
static void ns_test_disconnect(void){
    if(++ns_link_epoch==0)++ns_link_epoch;
    if(sns_pending(&ns_test_gate) || ns_pf_phase || ns_name.length)ns_test_drop();
    if(ns_m_state==NSM_PENDING)ns_m_state=NSM_PARTIAL;
}
#if NS_TEST_MANAGED
static int ns_m_prepare(void){
    if(!ns_name.length)return 1;
    if(ns_m_state==NSM_PENDING || ns_test_gate.phase!=SNS_VERIFIED ||
       !ks_pr.native_ok || ks_pr.native!=ns_test_gate.crc ||
       ks_pr.wpair[0]!=3 || bp_ks.pack!=ns_test_gate.target.pack ||
       bp_ks.project!=ns_test_gate.target.slot || bp_ks.newgen!=1){
        ns_m_state=NSM_PARTIAL;return 0;
    }
    struct st_record title;uint8_t native[4];
    for(unsigned i=0;i<4;i++)native[i]=(uint8_t)(ns_test_gate.crc>>(8*i));
    st_init(&title,bp_ks.pack,bp_ks.project,native,ns_name.text,ns_name.length,1);
    uint32_t sum=st_crc(&title);
    for(unsigned i=0;i<4;i++){ks_pr.wpair[16+i]=st_le(ST_SIZE,i);ks_pr.wpair[20+i]=st_le(sum,i);}
    ns_m_version=4;ns_m_state=NSM_PENDING;return 1;
}
static void ns_m_fail(void){
    if(ns_m_state==NSM_PENDING || ns_m_state==NSM_PARTIAL){
        ns_m_state=NSM_PARTIAL;ns_name.length=0;
    }
}
static int ns_m_confirm(void){
    if(ns_m_version==3)return ks_pr.pver==3;
    if(ns_m_state==NSM_PENDING && ks_pr.pver==4 && !memcmp(ks_pr.prec,ks_pr.wpair,24))return 1;
    ns_m_state=NSM_PARTIAL;return 0;
}
static void ns_m_title_done(unsigned *stage,const char **msg){
    if(ns_m_state!=NSM_PENDING || !sc.title)return;
    /* SC_DONE is reachable only after the existing writer compared the
       whole readback byte for byte and rechecked final settings. Verify the
       frozen record's semantic CRC too, not the whole-WAV CRC residue. */
    if(*stage==SC_DONE && sc.file[0].head!=HP_NONE && sc.file[0].size==ST_SIZE &&
       sc.file[0].gen==1 && sc.pack==ns_test_gate.target.pack &&
       sc.dest==ns_test_gate.target.slot && ks_pr.version==4 &&
       bp_ks.pack==sc.pack && bp_ks.project==sc.dest &&
       ks_pr.rpair[0]==3 && ks_le32(ks_pr.rpair+12)==ns_test_gate.crc &&
       ks_parts_id.valid && ks_parts_id.pack==sc.pack && ks_parts_id.project==sc.dest &&
       ks_pr.rpair[1]==ks_parts_id.slot &&
       (unsigned)(ks_pr.rpair[2]|ks_pr.rpair[3]<<8)==ks_parts_id.gen &&
       ks_le32(ks_pr.rpair+4)==ks_parts_id.size && ks_le32(ks_pr.rpair+8)==ks_parts_id.crc &&
       ks_le32(ks_pr.rpair+16)==ST_SIZE &&
       ks_le32(ks_pr.rpair+20)==st_crc((const struct st_record *)track_pcm[sc.file[0].head])){
        ns_m_state=NSM_COMPLETE;ks_pr.state=2;ks_commit_from(ks_pr.rpair,4);
    }else {
        ns_m_state=NSM_PARTIAL;*stage=SC_PARTIAL;*msg="Managed SAVE incomplete";
    }
}
#endif
static void ns_pf_fail(const char *why){
    unsigned post=ns_test_gate.phase==SNS_VERIFIED;
    ns_pf_refused=1;ns_test_drop();
    bs_join_status(BS_REFUSED,post?"Native saved; Buddy preflight refused":why);
}
static int ns_pf_start(unsigned post){
    ns_pf_phase=post?NSP_POST_SCAN:NSP_PRE_SCAN;ns_pf_prior=0;
    if(!ns_pf_match() || direct.job!=DR_IDLE || direct.close_pending ||
       !prg_start(PRG_PARTS,ns_pf_target.pack)){
        ns_pf_fail(post?"Native saved; Buddy preflight refused":"SAVE preflight refused");return 0;
    }
    return 1;
}
static void ns_pf_row(unsigned id,const uint8_t *name,unsigned len){
    if((ns_pf_phase==NSP_PRE_LIST || ns_pf_phase==NSP_POST_LIST || ns_pf_final) &&
       (st_locator(id,name,len,ns_pf_target.slot) ||
        sc_archive_project(name,len,1)==ns_pf_target.slot+1u))ns_pf_prior=1;
}
/* Use the actual strict PCM listing and sealed pack-reference scan. No
   speculative reuse or deletion of previous archives in this first-revision
   experiment. A referenced but absent sample is NOT a new free slot. */
static int ns_pf_list_done(void){
    unsigned phase=ns_pf_phase;struct hpf_state *f=hpf(0);
    const unsigned final=ns_pf_final && f && f->phase==HPF_ALLOC_LIST;
    if(phase!=NSP_PRE_LIST && phase!=NSP_POST_LIST && !final)return 0;
    struct pack_ref_guard *g=prg();
    unsigned safe=0;
    if(g && g->stage==PRG_SEALED && g->owner==PRG_PARTS && ns_pf_match())
        for(unsigned i=0;i<128;i++)safe+=!((direct.seen[i/8]|g->refs[i/8])&(1u<<(i%8)));
    if(safe<3 || !f || f->listed || bs_knob_files || ns_pf_prior){
        /* A third row can disappear after post-SAVE preflight. Refuse at
           the existing writer's final allocation too, before its first write. */
        if(final){direct_end();f->phase=HPF_IDLE;f->load_pending=0;hpf_release();bp_store_drop_snapshot();}
        ns_pf_fail(phase==NSP_POST_LIST?"Native saved; Buddy preflight refused":"Need 3 safe slots; nothing saved");return 1;
    }
    if(final){ns_pf_final=0;return 0;}   /* ordinary writer now owns the lease */
    direct_end();prg_release(PRG_PARTS);direct.quiet=plat_ms()+250;
    ns_pf_phase=phase==NSP_PRE_LIST?NSP_PRE_DRAIN:NSP_POST_DRAIN;return 1;
}
static int ns_test_fresh_probe(void){
    struct sns_context live=ns_test_live();uint8_t msg[SNS_SHORT];
    unsigned n=sns_probe(&ns_test_gate,&live,ns_test_gate.tx+1u,plat_ms(),6000,msg);
    return n && cb_usb_midi_send_sysex(TO_USB,msg,n);
}
static int ns_test_send_confirm(void){
    struct sns_context live=ns_test_live();uint8_t msg[SNS_SHORT];
    unsigned n=sns_confirm(&ns_test_gate,&live,plat_ms(),ns_test_lease(),msg);
    return n && cb_usb_midi_send_sysex(TO_USB,msg,n);
}
static int ns_pf_poll(void){
    if(!ns_pf_phase)return 0;
    if(!ns_pf_match()){ns_pf_fail("SAVE identity or snapshot changed");return 1;}
    if(ns_pf_phase==NSP_PRE_SCAN || ns_pf_phase==NSP_POST_SCAN){
        int state=prg_owner()==PRG_PARTS?prg_tick():-1;
        if(state<0){ns_pf_fail("SAVE references unverified");return 1;}
        if(!state && direct.job==DR_IDLE && !direct.quiet && !direct.close_pending){
            ns_pf_phase=ns_pf_phase==NSP_PRE_SCAN?NSP_PRE_LIST:NSP_POST_LIST;
            direct_begin(DR_PART_LIST);
        }
    }else if((ns_pf_phase==NSP_PRE_LIST || ns_pf_phase==NSP_POST_LIST) &&
             (direct.job!=DR_PART_LIST || prg_owner()!=PRG_PARTS)){
        ns_pf_fail("SAVE directory unverified");
    }else if(ns_pf_phase==NSP_PRE_DRAIN && direct.job==DR_IDLE && !direct.quiet && !direct.close_pending){
        ns_pf_phase=NSP_READY;
        if(!ns_test_fresh_probe())ns_pf_fail("SAVE probe refused");
    }else if(ns_pf_phase==NSP_READY){
        struct sns_context live=ns_test_live();
        if(!sns_poll(&ns_test_gate,&live,plat_ms()))ns_pf_fail("SAVE readiness unverified");
        else if(ns_test_gate.phase==SNS_READY){
            if(!ns_test_send_confirm())ns_pf_fail("SAVE request refused");
            else ns_pf_phase=NSP_IDLE;
        }
    }else if(ns_pf_phase==NSP_POST_DRAIN && direct.job==DR_IDLE && !direct.quiet && !direct.close_pending){
        ns_pf_phase=NSP_IDLE;ns_pf_final=1;direct_begin(DR_PART_SETTINGS);
    }
    return 1;
}
static void ns_test_publish(void){
    struct sb_state *s=sb();
    if(!s || !s->joined || ns_test_gate.phase!=SNS_VERIFIED || !ns_name.length ||
       bs_join_state!=BS_DONE || direct.job!=DR_IDLE || direct.quiet)return;
    struct song_native_deps *d=sb_deps(s);
    if(!d || !sb_title_writable(d) || d->pack!=ns_test_gate.target.pack ||
       d->project!=ns_test_gate.target.slot || sb_title_ctx.history.count ||
       sb_title_ctx.history.bad){
        if(NS_TEST_MANAGED)ns_m_state=NSM_PARTIAL;
        ns_name.length=0;return;
    }
    if(NS_TEST_MANAGED && (ns_m_state!=NSM_PENDING || ks_pr.version!=4)){
        ns_m_state=NSM_PARTIAL;ns_name.length=0;
        bs_join_status(BS_PARTS_ONLY,"Managed SAVE incomplete");return;
    }
    s->joined=0;
    for(unsigned i=0;i<4;i++)d->native_crc[i]=(uint8_t)(ns_test_gate.crc>>(8*i));
    sb_title_begin(s,d);
    if(!s->title_edit){
        if(NS_TEST_MANAGED){ns_m_state=NSM_PARTIAL;ns_name.length=0;}
        return;
    }
    memcpy(track_pcm[s->filter_page],&ns_name,sizeof ns_name);
    ns_name.length=0;
    sb_title_input(s,1u<<B_SAVE,0,0,0);
}
static int ns_test_poll(void){
    if(ns_pf_poll())return 1;
    if(NS_TEST_MANAGED && ns_m_state==NSM_PENDING && ns_name.length &&
       bs_join_state!=BS_PARTS && bs_join_state!=BS_KNOBS && bs_join_state!=BS_DONE){
        ns_m_state=NSM_PARTIAL;ns_name.length=0;
    }
    ns_test_publish();
    if(!sns_pending(&ns_test_gate))return 0;
    struct sns_context live=ns_test_live();
    if(!sns_poll(&ns_test_gate,&live,plat_ms()) ||
       (ns_test_gate.phase==SNS_READBACK && direct.job!=DR_SONG_PROJECT)){
        if(direct.job==DR_SONG_PROJECT)direct_end();
        ns_test_drop();
    }
    return 0;
}
/* A probe is read-only. Keep the live editor until SAVE so a timeout
   cannot discard a draft and the snapshot includes edits after READY. */
static int ns_test_probe(void){
    struct sb_state *s=sb();
    if(!s || (ns_test_gate.tx && (ns_test_gate.phase!=SNS_REFUSED || ns_test_gate.snapshot)))return 0;
    if(s->title_edit && (s->filter_page==HP_NONE || sb_title_ctx.history.count || sb_title_ctx.history.bad))return 0;
    uint8_t msg[SNS_SHORT];
    struct sns_context live=ns_test_live();
    unsigned n=sns_probe(&ns_test_gate,&live,ns_test_gate.tx+1u,plat_ms(),6000,msg);
    if(!n)return 0;
    if(cb_usb_midi_send_sysex(TO_USB,msg,n))return 1;
    sns_cancel(&ns_test_gate);return 0;
}
static int ns_test_take_title(void){
    struct sb_state *s=sb();
    if(!s || !s->title_edit || s->filter_page==HP_NONE || s->phase!=SB_READY ||
       !s->detail || s->joined || s->copy || cb_song_recording_busy())return 0;
    struct song_native_deps *d=sb_deps(s);
    struct sns_context live=ns_test_live();
    if(!d || !d->ready || d->scan_mode || !sb_save_binding(d,sb_guard_current(s,d)) ||
       d->pack!=live.pack || d->project!=live.slot || sb_title_ctx.history.count ||
       sb_title_ctx.history.bad || ns_test_gate.phase!=SNS_READY ||
       !sns_poll(&ns_test_gate,&live,plat_ms()))return 0;
    struct song_name_editor e;
    memcpy(&e,track_pcm[s->filter_page],sizeof e);
    if(e.intent!=SONG_NAME_SAVE || !song_name_valid(e.text,e.length,1))return 0;
    ns_name=e;sb_filter_release(s);return 1;
}
static void ns_test_confirm(void){
    if(NS_TEST_PREFLIGHT && ns_name.length){
        ns_pf_target=ns_test_live();ns_pf_lease=ns_test_lease();ns_pf_refused=0;
        /* The editor's earlier READY is only capability evidence. The long
           read-only scan cannot spend that lease. Freeze, then negotiate a
           new transaction after all preflight reads have closed. */
        sns_cancel(&ns_test_gate);ns_pf_start(0);return;
    }
    if(!ns_test_send_confirm())ns_test_drop();
}

static void ns_test_frame(unsigned n){
    if((n!=SNS_SHORT-1 && n!=SNS_LONG-1) || !sns_pending(&ns_test_gate))return;
    uint8_t msg[SNS_LONG];memcpy(msg,direct.header,n);msg[n]=CB_SYSEX_END;
    struct sns_context live=ns_test_live();
    unsigned before=ns_test_gate.phase;
    sns_receive(&ns_test_gate,&live,plat_ms(),msg,n+1);
    if(!sns_pending(&ns_test_gate)){
        if(ns_pf_phase)ns_pf_fail("SAVE readiness unverified");else ns_test_drop();
        /* Only an explicit, validated refusal establishes Save Lock. */
        if(ns_test_gate.phase==SNS_REFUSED && ns_test_gate.status==SNS_LOCKED)
            direct_status("Rhythm Save Lock");
        return;
    }
    if(before!=SNS_SENT || ns_test_gate.phase!=SNS_READBACK)return;
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    if(!s || !s->joined || !d || !ns_test_lease() || direct.job!=DR_IDLE ||
       d->pack!=live.pack || d->project!=live.slot){ns_test_drop();return;}
    d->pattern=d->step=d->hit=0;d->flip_hits=d->unknown_flips=0;
    memset(d->flips,0,sizeof d->flips);
    s->phase=SB_READING;direct_begin(DR_SONG_PROJECT);
}
/* Entered only after direct-rhythm.h accepted the complete ordered file
   and validated the device's CRC. The existing reader populated d. */
static int ns_test_read_done(void){
    struct sb_state *s=sb();struct song_native_deps *d=sb_deps(s);
    if(!s || !d){direct_end();ns_test_drop();return 1;}
    struct sns_context live=ns_test_live();
    struct sns_readback r={ns_test_gate.tx,direct.declared,~direct.crc,
                           direct_file_pack(),direct_slot(),snd_valid(d) && !d->unknown_flips};
    direct_end();s->phase=SB_READY;
    if(!sns_finish(&ns_test_gate,&live,plat_ms(),ns_test_lease(),&r)){ns_test_drop();return 1;}
    bs_native.crc=r.crc;bs_native.valid=1;
    if(NS_TEST_PREFLIGHT && ns_name.length){ns_pf_start(1);return 1;}
    direct_begin(DR_PART_SETTINGS);
    return 1;
}
