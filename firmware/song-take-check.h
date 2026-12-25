/* SPDX-License-Identifier: MPL-2.0 */
/* The Parts writer retains at most two generations per project. Observe
 * both, using the same non-mutating parser as backup verification. Never
 * infer which generation would load. Conflicting slot bindings or more
 * candidates than the writer supports are explicitly unverified. */
struct song_take_plan {
    uint16_t generation[2],present;
    uint8_t slot[2],parts,overflow;
    uint8_t refs[12][TAKE_REF_BYTES],count,next,ok,bad;
};
_Static_assert(sizeof(struct song_take_plan)<=TRACK_BLOCK*2,"take plan fits one pool page");
static unsigned stp_generation(const struct song_take_plan *t,unsigned slot){
    if(t)for(unsigned i=0;i<t->parts;i++)if(t->slot[i]==slot)return t->generation[i];
    return 0;
}
static void stp_add_parts(struct song_take_plan *t,unsigned slot,unsigned gen){
    if(t->parts==2){t->overflow=1;return;}
    t->slot[t->parts]=(uint8_t)slot;t->generation[t->parts++]=(uint16_t)gen;
}
static void stp_refs(struct song_take_plan *t,const struct hpf_state *f,unsigned size,unsigned gen){
    if(!hpf_archive_valid(f,size,gen)){t->bad=1;return;}
    if(!(f->rd_flags&HPF_TAKES))return;
    for(unsigned i=0;i<6;i++){
        const uint8_t *r=f->rd_refs+i*TAKE_REF_BYTES;
        if(!r[0])continue;
        unsigned k;
        for(k=0;k<t->count;k++)if(t->refs[k][0]==r[0]){
            if(memcmp(t->refs[k],r,TAKE_REF_BYTES))t->bad=1;
            break;
        }
        if(k==t->count){
            if(t->count==12){t->bad=1;return;}
            memcpy(t->refs[t->count++],r,TAKE_REF_BYTES);
        }
    }
}
static unsigned stp_size(const uint8_t *r){return r[1]|(unsigned)r[2]<<8|(unsigned)r[3]<<16;}
