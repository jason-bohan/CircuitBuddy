/* SPDX-License-Identifier: MPL-2.0 */
/* Bounded current-byte read plan, not a saved-revision certificate.
 * Preserve all logical rows; deduplicate exact native PCM and, with a
 * complete native plan, target-project archive slots. Separate counters
 * distinguish readable archive bytes from structurally valid audio.
 * Two leased pages hold 64 full CRCs apiece, including bit 31. */
struct song_pcm_scan {
    uint16_t crc_page[2],parts_parser;
    uint8_t plan[16],good[16],bad[16],archives[16];
    uint8_t total,done,ok,missing,reserved,unknown,active,scroll,focus,archive_total,archive_done,archive_ok,take_mode;
    struct song_pcm_check checker;
};
_Static_assert(sizeof(struct song_pcm_scan)<=TRACK_BLOCK*2,"PCM scan fits one pool page");
static int sps_has(const uint8_t *bits,unsigned slot){
    return !!(bits[slot/8]&(1u<<(slot%8)));
}
static void sps_add(uint8_t *bits,unsigned slot){
    bits[slot/8]|=(uint8_t)(1u<<(slot%8));
}
static void sps_plan(struct song_pcm_scan *scan,const struct song_native_deps *d){
    uint8_t refs[16];memcpy(refs,d->flips,sizeof refs);
    scan->unknown=!!d->unknown_flips;
    for(unsigned i=0;i<8;i++){
        if(d->base[i]<128)sps_add(refs,d->base[i]);
        else scan->unknown=1;
    }
    for(unsigned slot=0;slot<128;slot++)if(sps_has(refs,slot)){
        unsigned state=snd_pcm_state(d,slot);
        if(state==2){sps_add(scan->plan,slot);scan->total++;}
        else if(state==1)scan->missing++;
        else if(state==3)scan->reserved++;
        else scan->unknown=1;
    }
    /* An archive name on a native PCM reference is a conflict, not
     * audio. Incomplete native plans stay native-only. Every unreferenced
     * reserved bit is a same-project Parts/Knobs archive candidate. */
    if(!scan->missing && !scan->reserved && !scan->unknown)
        for(unsigned slot=0;slot<128;slot++)if(sps_has(d->reserved,slot)&&!sps_has(refs,slot)){
            sps_add(scan->plan,slot);sps_add(scan->archives,slot);scan->archive_total++;
        }
}
static unsigned sps_next(const struct song_pcm_scan *scan){
    for(unsigned slot=0;slot<128;slot++)
        if(sps_has(scan->plan,slot)&&!sps_has(scan->good,slot)&&!sps_has(scan->bad,slot))return slot;
    return 128;
}
static uint8_t *sps_crc(const struct song_pcm_scan *scan,unsigned slot){
    return (uint8_t *)track_pcm[scan->crc_page[slot/64]]+(slot%64)*4u;
}
