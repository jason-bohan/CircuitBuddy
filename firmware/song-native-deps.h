/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_NATIVE_DEPS_H
#define CB_SONG_NATIVE_DEPS_H
/* A bounded RUSE v1 reference observer, not the live project map. The file
 * service must validate complete size, packet order and CRC before publishing.
 * Offsets follow tools/rhythm_project_format.py and web/song-file-evidence.js. */
enum { SND_PATTERN_AT=0x2e4, SND_PATTERN_STRIDE=0xa28, SND_PATTERN_COUNT=64 };
struct song_native_deps {
    uint8_t header[12],base[8],flips[16];
    uint8_t pack,project,ready,scroll,pattern,step,hit,native_ready;
    /* reserved marks referenced non-audio names OR same-project archive
     * rows. Nonreferenced, unrelated reserved names need no storage. */
    uint8_t listed[16],reserved[16],pcm_rows,pcm_count,pcm_last;
    char names[5][29];
    uint16_t flip_hits,unknown_flips,check_page,scan_page,guide_page,take_page;
    uint8_t focus,check_state,check_slot,check_crc[4],scan_mode,scan_error,native_crc[4],guide_error;
    uint8_t directory_crc[4],directory_rows,take_error;
};
_Static_assert(sizeof(struct song_native_deps)<=TRACK_BLOCK*2,"native references fit one pool page");
static void snd_byte(struct song_native_deps *d,unsigned pos,uint8_t b){
    if(pos<sizeof d->header)d->header[pos]=b;
    if(pos>=CB_RUSE_SAMPLE_SLOTS_OFF && pos<CB_RUSE_SAMPLE_SLOTS_END)
        d->base[pos-CB_RUSE_SAMPLE_SLOTS_OFF]=b;
    /* Visit the first 32 eight-byte cells of each of all 64 patterns.
     * Only low-six microstep hit bits count; FF inherits the base sample. */
    if(d->pattern>=SND_PATTERN_COUNT)return;
    unsigned cell=SND_PATTERN_AT+d->pattern*SND_PATTERN_STRIDE+d->step*8u;
    if(pos==cell+2u)d->hit=(uint8_t)(b&63u);
    if(pos!=cell+5u)return;
    if(d->hit && b!=255){
        d->flip_hits++;
        if(b<128)d->flips[b/8]|=(uint8_t)(1u<<(b%8));
        else d->unknown_flips++;
    }
    if(++d->step==32){d->step=0;d->pattern++;}
}
static int snd_valid(const struct song_native_deps *d){
    return d->pattern==SND_PATTERN_COUNT && !memcmp(d->header,"RUSE",4) &&
        direct_le32(d->header+4)==CB_RUSE_PROJECT_SIZE && direct_le32(d->header+8)==1;
}
static unsigned snd_count(const struct song_native_deps *d){
    unsigned n=8+!!d->unknown_flips;
    for(unsigned i=0;i<128;i++)if(d->flips[i/8]&(1u<<(i%8)))n++;
    return n;
}

/* 256 is the unsupported aggregate; 255 is empty/unobserved. */
static unsigned snd_row_slot(const struct song_native_deps *d,unsigned index){
    if(index<8)return d->base[index];
    unsigned rank=index-8;
    for(unsigned slot=0;slot<128;slot++)if(d->flips[slot/8]&(1u<<(slot%8))){
        if(!rank)return slot;
        rank--;
    }
    return 256;
}
/* Only an observed name, never proof that the PCM file is readable audio. */
static unsigned snd_pcm_state(const struct song_native_deps *d,unsigned slot){
    if(!d->ready || slot>=128)return 0;
    unsigned bit=1u<<(slot%8);
    if(!(d->listed[slot/8]&bit))return 1;
    return d->reserved[slot/8]&bit?3:2;
}

#endif
