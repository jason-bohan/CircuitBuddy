/* SPDX-License-Identifier: MPL-2.0 */
/* Read-only container observer. No samples/peaks are captured or played;
 * the USB file service supplies size, exact packet order and CRC. The leased
 * page is only two-byte aligned, so wider scratch fields are packed. */
struct __attribute__((packed)) song_pcm_check {
    uint32_t next,length,chunk;
    uint8_t header[16],fmt,data,bad;
};
_Static_assert(sizeof(struct song_pcm_check)<=TRACK_BLOCK*2,"PCM check fits one pool page");

static void spc_byte(struct song_pcm_check *w,uint32_t pos,uint32_t size,uint8_t b){
    if(w->bad)return;
    if(pos<12){
        w->header[pos]=b;
        if(pos==11){
            uint32_t riff=direct_le32(w->header+4);
            w->bad=memcmp(w->header,"RIFF",4)||memcmp(w->header+8,"WAVE",4)||(riff && riff!=size-8);
            w->next=12;
        }
        return;
    }
    uint32_t rel=pos-w->next;
    if(rel<8){
        w->header[rel]=b;
        if(rel!=7)return;
        w->chunk=direct_le32(w->header);
        w->length=direct_le32(w->header+4);
        unsigned left=size-pos-1u;
        if(w->length>left || w->length+(w->length&1u)>left){w->bad=1;return;}
        if(!memcmp(w->header,"cbpt",4)||!memcmp(w->header,"cbks",4)||
           !memcmp(w->header,"cbSQ",4)||!memcmp(w->header,"cbnm",4)){
            w->bad=1;return;
        }
        if(w->chunk==0x20746d66u && (w->length<16 || w->fmt)){w->bad=1;return;}
        if(w->chunk==0x61746164u){
            if(!w->fmt || w->data || !w->length || (w->length&1u)){w->bad=1;return;}
            w->data=1;
        }
    }else if(w->chunk==0x20746d66u && rel-8u<16 && rel-8u<w->length){
        w->header[rel-8u]=b;
        if(rel==23){
            uint32_t rate=direct_le32(w->header+4);
            w->fmt=w->header[0]==1 && !w->header[1] && w->header[2]==1 && !w->header[3] &&
                rate && rate<=0x7fffffffu && direct_le32(w->header+8)==rate*2u &&
                w->header[12]==2 && !w->header[13] && w->header[14]==16 && !w->header[15];
            if(!w->fmt)w->bad=1;
        }
    }
    if(rel+1u==8u+w->length+(w->length&1u))w->next=pos+1;
}
static int spc_valid(const struct song_pcm_check *w,uint32_t size){
    return !w->bad && w->fmt && w->data && w->next==size;
}
