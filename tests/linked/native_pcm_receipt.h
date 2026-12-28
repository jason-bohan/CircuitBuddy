/* SPDX-License-Identifier: MPL-2.0 */
/* Candidate original-publication PCM receipt. Fixed-width canonical records
 * (size + CRC, both LE32) for each of the 128 possible PCM slots.
 * The bitmap distinguishes a valid zero CRC from absent evidence. Five
 * leased 256-byte pages, not a large unaccounted-for device buffer. */
enum { NPR_BYTES=16+128*8, NPR_PAGE=TRACK_BLOCK*2,
       NPR_PAGES=(NPR_BYTES+NPR_PAGE-1)/NPR_PAGE };
struct npr_receipt {
    uint16_t pages[NPR_PAGES];
    uint8_t count,plan[16],seen[16];
};
static void npr_release(struct npr_receipt *r){
    while(r->count)hp_give(r->pages[--r->count]);
    memset(r->plan,0,16);memset(r->seen,0,16);
}
static uint8_t *npr_ptr(const struct npr_receipt *r,unsigned pos){
    return (uint8_t *)track_pcm[r->pages[pos/NPR_PAGE]]+pos%NPR_PAGE;
}
static int npr_init(struct npr_receipt *r,const struct song_native_deps *d){
    npr_release(r);
    if(!snd_valid(d) || d->unknown_flips)return 0;
    memcpy(r->plan,d->flips,16);
    for(unsigned i=0;i<8;i++){
        if(d->base[i]>=128){npr_release(r);return 0;}
        r->plan[d->base[i]/8]|=(uint8_t)(1u<<(d->base[i]%8));
    }
    while(r->count<NPR_PAGES){
        unsigned p=hp_lease();
        if(p==HP_NONE){npr_release(r);return 0;}
        r->pages[r->count++]=(uint16_t)p;
        memset(track_pcm[p],0,NPR_PAGE);
    }
    for(unsigned i=0;i<16;i++)*npr_ptr(r,i)=r->plan[i];
    return 1;
}
static unsigned npr_next(const struct npr_receipt *r){
    for(unsigned i=0;i<128;i++)
        if((r->plan[i/8]&~r->seen[i/8])&(1u<<(i%8)))return i;
    return 128;
}
static int npr_record(struct npr_receipt *r,unsigned slot,uint32_t size,uint32_t crc){
    if(r->count!=NPR_PAGES || slot!=npr_next(r) || slot>=128 || size<44)return 0;
    for(unsigned i=0;i<4;i++){
        *npr_ptr(r,16+slot*8+i)=(uint8_t)(size>>(i*8));
        *npr_ptr(r,20+slot*8+i)=(uint8_t)(crc>>(i*8));
    }
    r->seen[slot/8]|=(uint8_t)(1u<<(slot%8));return 1;
}
static int npr_complete(const struct npr_receipt *r){
    return r->count==NPR_PAGES && !memcmp(r->plan,r->seen,16);
}
static uint8_t npr_byte(const struct npr_receipt *r,unsigned pos){
    return r->count==NPR_PAGES && pos<NPR_BYTES?*npr_ptr(r,pos):0;
}
