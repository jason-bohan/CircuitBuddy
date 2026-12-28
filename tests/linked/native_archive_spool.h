/* SPDX-License-Identifier: MPL-2.0
 * Isolated streaming RLE spool candidate for native restoration.
 * Shares the actual free track pages; never evicts audio/notes.
 * Worst-case data may not fit, so fail before any media write.
 */
#ifndef CB_TEST_NATIVE_ARCHIVE_SPOOL_H
#define CB_TEST_NATIVE_ARCHIVE_SPOOL_H
enum { NAS_PAYLOAD=TRACK_BLOCK*2-2, NAS_LITERAL=128 };
struct nas_spool {
    uint32_t raw_count,encoded_count,crc,read_count,encoded_read;
    uint16_t head,tail,pages,read_page,read_offset;
    uint8_t literal[NAS_LITERAL],literal_n,run_value,run_n,bad,sealed;
    uint8_t read_run,read_left,read_value,initialized;
};
_Static_assert(sizeof(struct nas_spool)<=TRACK_BLOCK*2,"native spool state fits one lease");

static inline uint16_t nas_next(unsigned p){return (uint16_t)track_pcm[p][0];}
static void nas_release(struct nas_spool *s){
    unsigned p=s->initialized?s->head:HP_NONE;
    while(p!=HP_NONE){
        unsigned next=nas_next(p);hp_give((uint16_t)p);p=next;
    }
    memset(s,0,sizeof *s);s->head=s->tail=s->read_page=HP_NONE;
}
static void nas_init(struct nas_spool *s){
    memset(s,0,sizeof *s);s->head=s->tail=s->read_page=HP_NONE;s->crc=~0u;s->initialized=1;
}
static int nas_fail(struct nas_spool *s){nas_release(s);s->bad=1;return 0;}
static int nas_emit(struct nas_spool *s,uint8_t b){
    if(s->bad || s->sealed)return 0;
    unsigned off=s->encoded_count%NAS_PAYLOAD;
    if(!off){
        uint16_t p=hp_lease();
        if(p==HP_NONE)return nas_fail(s);
        track_pcm[p][0]=(int16_t)HP_NONE;
        if(s->tail==HP_NONE)s->head=p;else track_pcm[s->tail][0]=(int16_t)p;
        s->tail=p;s->pages++;
    }
    ((uint8_t *)track_pcm[s->tail])[2+off]=b;s->encoded_count++;return 1;
}
static int nas_flush_literal(struct nas_spool *s){
    if(!s->literal_n)return 1;
    unsigned n=s->literal_n;
    if(!nas_emit(s,(uint8_t)(n-1)))return 0;
    for(unsigned i=0;i<n;i++)if(!nas_emit(s,s->literal[i]))return 0;
    s->literal_n=0;return 1;
}
static int nas_flush_run(struct nas_spool *s){
    unsigned n=s->run_n;
    if(n>=3){
        if(!nas_flush_literal(s) || !nas_emit(s,(uint8_t)(0x80u|(n-1))) || !nas_emit(s,s->run_value))return 0;
    }else for(unsigned i=0;i<n;i++){
        s->literal[s->literal_n++]=s->run_value;
        if(s->literal_n==NAS_LITERAL && !nas_flush_literal(s))return 0;
    }
    s->run_n=0;return 1;
}
static int nas_append(struct nas_spool *s,uint8_t b){
    if(s->bad)return 0;
    if(s->sealed || s->raw_count>=CB_RUSE_PROJECT_SIZE)return nas_fail(s);
    if(s->run_n && (b!=s->run_value || s->run_n==128) && !nas_flush_run(s))return 0;
    if(!s->run_n)s->run_value=b;
    s->run_n++;s->raw_count++;s->crc=cb_crc32_byte(s->crc,b);return 1;
}
static int nas_seal(struct nas_spool *s,uint32_t crc){
    if(s->bad || s->sealed || s->raw_count!=CB_RUSE_PROJECT_SIZE || ~s->crc!=crc ||
       !nas_flush_run(s) || !nas_flush_literal(s))return nas_fail(s);
    s->sealed=1;return 1;
}
static void nas_rewind(struct nas_spool *s){
    s->read_count=s->encoded_read=s->read_offset=s->read_left=s->read_run=0;s->read_page=s->head;
}
static int nas_take(struct nas_spool *s,uint8_t *b){
    if(s->encoded_read>=s->encoded_count || s->read_page==HP_NONE)return 0;
    *b=((const uint8_t *)track_pcm[s->read_page])[2+s->read_offset++];
    s->encoded_read++;
    if(s->read_offset==NAS_PAYLOAD){s->read_page=nas_next(s->read_page);s->read_offset=0;}
    return 1;
}
static int nas_read(struct nas_spool *s,uint8_t *b){
    if(!s->sealed || s->bad || !b || s->read_count>=s->raw_count)return 0;
    if(!s->read_left){
        uint8_t token;
        if(!nas_take(s,&token))return 0;
        s->read_left=(token&127)+1;s->read_run=token>>7;
        if(s->read_left>s->raw_count-s->read_count)return 0;
        if(s->read_run && !nas_take(s,&s->read_value))return 0;
    }
    if(s->read_run)*b=s->read_value;
    else if(!nas_take(s,b))return 0;
    s->read_left--;s->read_count++;return 1;
}
static int nas_end(const struct nas_spool *s){
    return s->sealed && !s->bad && s->read_count==s->raw_count && !s->read_left && s->encoded_read==s->encoded_count;
}
#endif
