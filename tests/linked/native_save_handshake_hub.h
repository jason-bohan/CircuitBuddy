/* Test-only wiring for one in-place SAVE in an isolated linked host.
 * Exercise the existing Songs writer unchanged after post-SAVE readback.
 * Only a first title explicitly entered before the probe can be published.
 * No replay, full-song success or production routing. */
static struct sns_context ns_test_live(void){
    return (struct sns_context){1,direct.pack,direct.project,
        direct.connected && direct.have_pack && direct.known_project && !direct.parts_parked && sb_stopped()};
}
static uint32_t ns_test_lease(void){
    struct hpf_state *f=hpf(0);
    return f && hpf_snapshot(f) && ks_snapshot_pages() && bs_join_state==BS_PARTS?
        1u+f->save_page:0;
}

static void ns_test_drop(void){
    sns_cancel(&ns_test_gate);
    struct hpf_state *f=hpf(0);
    if(f && f->phase==HPF_SAVE_SETTINGS){
        f->phase=HPF_IDLE;f->load_pending=0;hpf_release();
        bp_store_drop_snapshot();bs_join_status(BS_REFUSED,"Native SAVE unverified");
    }
}
/* The name comes from the real editor. Keep a private copy across both
   verified writes, then use the guarded title writer exactly once. */
static struct song_name_editor ns_name;
static void ns_test_publish(void){
    struct sb_state *s=sb();
    if(!s || !s->joined || ns_test_gate.phase!=SNS_VERIFIED || !ns_name.length ||
       bs_join_state!=BS_DONE || direct.job!=DR_IDLE || direct.quiet)return;
    struct song_native_deps *d=sb_deps(s);
    if(!d || !sb_title_writable(d) || d->pack!=ns_test_gate.target.pack ||
       d->project!=ns_test_gate.target.slot || sb_title_ctx.history.count ||
       sb_title_ctx.history.bad){ns_name.length=0;return;}
    s->joined=0;
    for(unsigned i=0;i<4;i++)d->native_crc[i]=(uint8_t)(ns_test_gate.crc>>(8*i));
    sb_title_begin(s,d);
    if(!s->title_edit)return;
    memcpy(track_pcm[s->filter_page],&ns_name,sizeof ns_name);
    ns_name.length=0;
    sb_title_input(s,1u<<B_SAVE,0,0,0);
}
static void ns_test_poll(void){
    ns_test_publish();
    if(!sns_pending(&ns_test_gate))return;
    struct sns_context live=ns_test_live();
    if(!sns_poll(&ns_test_gate,&live,plat_ms()) ||
       (ns_test_gate.phase==SNS_READBACK && direct.job!=DR_SONG_PROJECT)){
        if(direct.job==DR_SONG_PROJECT)direct_end();
        ns_test_drop();
    }
}
static int ns_test_probe(void){
    struct sb_state *s=sb();
    if(!s || ns_test_gate.tx)return 0;
    if(s->title_edit){
        if(s->filter_page==HP_NONE || sb_title_ctx.history.count || sb_title_ctx.history.bad)return 0;
        memcpy(&ns_name,track_pcm[s->filter_page],sizeof ns_name);
        if(ns_name.intent!=SONG_NAME_SAVE || !song_name_valid(ns_name.text,ns_name.length,1))return 0;
        sb_filter_release(s);
    }
    uint8_t msg[SNS_SHORT];
    struct sns_context live=ns_test_live();
    unsigned n=sns_probe(&ns_test_gate,&live,1,plat_ms(),6000,msg);
    return n && cb_usb_midi_send_sysex(TO_USB,msg,n);
}
static void ns_test_confirm(void){
    uint8_t msg[SNS_SHORT];
    struct sns_context live=ns_test_live();
    unsigned n=sns_confirm(&ns_test_gate,&live,plat_ms(),ns_test_lease(),msg);
    if(!n || !cb_usb_midi_send_sysex(TO_USB,msg,n))ns_test_drop();
}

static void ns_test_frame(unsigned n){
    if((n!=SNS_SHORT-1 && n!=SNS_LONG-1) || !sns_pending(&ns_test_gate))return;
    uint8_t msg[SNS_LONG];memcpy(msg,direct.header,n);msg[n]=CB_SYSEX_END;
    struct sns_context live=ns_test_live();
    unsigned before=ns_test_gate.phase;
    sns_receive(&ns_test_gate,&live,plat_ms(),msg,n+1);
    if(!sns_pending(&ns_test_gate)){ns_test_drop();return;}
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
    direct_begin(DR_PART_SETTINGS);
    return 1;
}
