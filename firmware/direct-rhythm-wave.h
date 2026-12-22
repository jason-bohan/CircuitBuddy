/* SPDX-License-Identifier: MPL-2.0 */
/* One pass over a Rhythm WAV. Skip unknown RIFF chunks (including padding)
   and keep extrema for 100 columns, independent of file length. */
struct direct_wave {
    uint8_t header[16],lo,fmt_ok,data_ok,invalid;
    uint32_t size,offset,begin,length,frames,chunk;
    int16_t low[100],high[100];
    unsigned bin,columns,next;
};
static void lib_wave_format(struct direct_wave *w,uint32_t rate);   /* hub-library.h: the Packs browser's load */
static void lib_wave_sample(struct direct_wave *w,int value);
static void hk_wave_format(struct direct_wave *w,uint32_t rate);   /* hub-kit.h: the Buddy kit's sounds */
static void hk_wave_sample(struct direct_wave *w,int value);
static uint32_t direct_le32(const uint8_t *p){
    return p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
static void direct_wave_byte(struct direct_wave *w,uint8_t b){
    uint32_t pos=w->offset++;
    if(w->invalid)return;
    if(pos<12){
        w->header[pos]=b;
        if(pos==11){
            uint32_t riff=direct_le32(w->header+4);
            w->invalid=memcmp(w->header,"RIFF",4)||memcmp(w->header+8,"WAVE",4)||(riff && riff!=w->size-8);
            w->begin=12;
        }
        return;
    }
    uint32_t rel=pos-w->begin;
    if(rel<8){
        w->header[rel]=b;
        if(rel!=7)return;
        w->chunk=direct_le32(w->header);
        w->length=direct_le32(w->header+4);
        if(w->length>w->size-pos-1 || w->length+(w->length&1)>w->size-pos-1){w->invalid=1;return;}
        if(w->chunk==0x20746d66u && (w->length<16 || w->fmt_ok))w->invalid=1;
        if(w->chunk==0x61746164u){
            if(!w->fmt_ok || w->data_ok || !w->length || (w->length&1)){w->invalid=1;return;}
            w->data_ok=1;w->frames=w->length/2;w->columns=w->frames<100?w->frames:100;
            w->next=w->frames/w->columns;
        }
    }else if(rel-8<w->length){
        unsigned i=rel-8;
        if(w->chunk==0x20746d66u && i<16){
            w->header[i]=b;
            if(i==15){
                w->fmt_ok=w->header[0]==1 && !w->header[1] && w->header[2]==1 && !w->header[3] &&
                    direct_le32(w->header+4) && w->header[12]==2 && !w->header[13] && w->header[14]==16 && !w->header[15];
                if(!w->fmt_ok)w->invalid=1;
                else{lib_wave_format(w,direct_le32(w->header+4));hk_wave_format(w,direct_le32(w->header+4));}
            }
        }else if(w->chunk==0x61746164u){
            if(!(i&1))w->lo=b;
            else{
                int value=(int16_t)((unsigned)b*256+w->lo);
                lib_wave_sample(w,value);hk_wave_sample(w,value);
                unsigned frame=i/2,k=w->bin;
                if(!frame || frame==w->next){
                    if(frame){k=++w->bin;w->next=(k+1)*w->frames/w->columns;}
                    w->low[k]=w->high[k]=value;
                }else{
                    if(value<w->low[k])w->low[k]=value;
                    if(value>w->high[k])w->high[k]=value;
                }
            }
        }
    }
    if(rel+1==8+w->length+(w->length&1))w->begin=pos+1;
}
