/* SPDX-License-Identifier: MPL-2.0
 * A durable title for one exact saved native file, not a song UUID or
 * whole-song publication. Stored in a reserved silent WAV (CB Title PP-GGGG).
 * The full content, not the filename or a write acknowledgement, binds it. */
#ifndef CB_SONG_TITLE_RECORD_H
#define CB_SONG_TITLE_RECORD_H
#include "song-name-editor.h"
enum { ST_CORE=12+SONG_NAME_MAX_BYTES, ST_PAYLOAD=ST_CORE+4, ST_FRAMES=2400, ST_DATA=44+ST_PAYLOAD,
       ST_SIZE=ST_DATA+8+2*ST_FRAMES };
/* Append only. Every generation needs a distinct PCM slot, so 128 is
 * the physical upper bound. Never choose between duplicates or skip gaps. */
struct st_history { uint8_t seen[16],count,latest,slot,bad; };
static inline void st_add(struct st_history *h,unsigned slot,unsigned gen){
    if(!gen || gen>128){h->bad=1;return;}
    unsigned at=(gen-1)/8,bit=1u<<((gen-1)%8);
    if(h->seen[at]&bit)h->bad=1;
    h->seen[at]|=(uint8_t)bit;h->count++;
    if(gen>h->latest){h->latest=(uint8_t)gen;h->slot=(uint8_t)slot;}
}
static inline int st_complete(const struct st_history *h){return !h->bad && h->count==h->latest;}
struct st_record { uint8_t body[ST_PAYLOAD]; };
struct st_observer { struct st_record record; char title[SONG_NAME_MAX_BYTES+1]; uint8_t bad,valid; };
_Static_assert(sizeof(struct st_observer)<=TRACK_BLOCK*2,"title observation fits one pool page");
static inline uint32_t st_crc(const struct st_record *r){
    uint32_t crc=~0u;for(unsigned i=0;i<ST_CORE;i++)crc=cb_crc32_byte(crc,r->body[i]);
    return ~crc;
}
static inline void st_init(struct st_record *r, unsigned pack, unsigned slot,
                           const uint8_t *crc,const char *name,unsigned n,unsigned gen){
    memset(r,0,sizeof *r);memcpy(r->body,gen==1?"CBN1":"CBN2",4);
    r->body[4]=(uint8_t)gen;r->body[5]=(uint8_t)pack;r->body[6]=(uint8_t)slot;r->body[7]=(uint8_t)n;
    memcpy(r->body+8,crc,4);memcpy(r->body+12,name,n);
    uint32_t sum=st_crc(r);
    for(unsigned i=0;i<4;i++)r->body[ST_CORE+i]=(uint8_t)(sum>>(8u*i));
}
static inline uint8_t st_le(unsigned n,unsigned at){return (uint8_t)(n>>(8u*at));}
static inline uint8_t st_byte(const struct st_record *r,unsigned pos){
    static const uint8_t fmt[]={1,0,1,0,0x80,0xbb,0,0,0,0x77,1,0,2,0,16,0};
    if(pos<4)return (uint8_t)"RIFF"[pos];
    if(pos<8)return st_le(ST_SIZE-8u,pos-4);
    if(pos<16)return (uint8_t)"WAVEfmt "[pos-8];
    if(pos<20)return st_le(16,pos-16);
    if(pos<36)return fmt[pos-20];
    if(pos<40)return (uint8_t)"cbnm"[pos-36];
    if(pos<44)return st_le(ST_PAYLOAD,pos-40);
    if(pos<ST_DATA)return r->body[pos-44];
    if(pos<ST_DATA+4)return (uint8_t)"data"[pos-ST_DATA];
    if(pos<ST_DATA+8)return st_le(ST_FRAMES*2u,pos-ST_DATA-4);
    return 0;
}
static inline void st_observe(struct st_observer *o,unsigned pos,uint8_t b){
    if(pos>=44 && pos<ST_DATA)o->record.body[pos-44]=b;
    else if(pos>=ST_SIZE || st_byte(&o->record,pos)!=b)o->bad=1;
}
static inline int st_finish(struct st_observer *o,unsigned size,
                            unsigned pack,unsigned slot,const uint8_t *crc,unsigned gen){
    const uint8_t *b=o->record.body;unsigned n=b[7];
    if(o->bad || size!=ST_SIZE || !gen || gen>128 || memcmp(b,gen==1?"CBN1":"CBN2",4) || b[4]!=gen ||
       b[5]!=pack || b[6]!=slot || memcmp(b+8,crc,4) ||
       !song_name_valid((const char *)b+12,n,1))return 0;
    uint32_t sum=st_crc(&o->record);
    for(unsigned i=0;i<4;i++)if(b[ST_CORE+i]!=(uint8_t)(sum>>(8u*i)))return 0;
    for(unsigned i=n;i<SONG_NAME_MAX_BYTES;i++)if(b[12+i])return 0;
    memcpy(o->title,b+12,n);o->title[n]=0;o->valid=1;return 1;
}
#endif
