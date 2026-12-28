/* SPDX-License-Identifier: MPL-2.0
 * Candidate cold check of the original writer's exact receipt: no SD writes,
 * no legacy claim based on a later sample scan. */
#define main revision_peer_main
#include "song_revision_binding_peer.c"
#undef main
#include "song-pcm-check.h"

enum { RECEIPT=16+128*8 };
int main(int argc,char **argv){
    if(argc<7 || (argc-7)%2)return 2;
    unsigned pack=(unsigned)strtoul(argv[1],0,10),slot=(unsigned)strtoul(argv[2],0,10);
    struct bytes raw=read_bytes(argv[3]),parts=read_bytes(argv[4]),knobs=read_bytes(argv[5]),title=read_bytes(argv[6]);
    struct srb_file n=native_file(&raw),p={parts.n,crc(&parts),1},t=title_file(&title,&n,pack,slot);
    unsigned good=wave(&parts,"cbpt","CBP1") && wave(&knobs,"cbks","CBK1") &&
        knobs.n>=80+RECEIPT && knobs.p[48]==5 && knobs.p[49]<=81 &&
        srb_le32(knobs.p+40)==32u+RECEIPT+4u+19u*knobs.p[49] &&
        parts.p[48]==3 && title.n==ST_SIZE && title.p[48]==knobs.p[50] &&
        !knobs.p[51] && parts.p[50]==knobs.p[50] && parts.p[51]==knobs.p[51] &&
        srb_check(4,knobs.p+52,SRB_PAIR4,&n,&p,&t)==SRB_COMPLETE;
    uint8_t plan[16]={0},seen[16]={0};
    const uint8_t *r=good?knobs.p+76:0;
    if(good){
        struct song_native_deps d={0};
        for(unsigned i=0;i<raw.n;i++)snd_byte(&d,i,raw.p[i]);
        memcpy(plan,d.flips,16);
        for(unsigned i=0;i<8;i++){
            if(d.base[i]>=128){good=0;break;}
            plan[d.base[i]/8]|=(uint8_t)(1u<<(d.base[i]%8));
        }
        struct bytes bind={knobs.p+52,24+RECEIPT};
        if(memcmp(r,plan,16) || srb_le32(r+RECEIPT)!=crc(&bind))good=0;
        for(unsigned i=0;i<128;i++){
            uint32_t size=srb_le32(r+16+i*8),sum=srb_le32(r+20+i*8);
            if(plan[i/8]&(1u<<(i%8))){if(size<44)good=0;}
            else if(size || sum)good=0;
        }
    }
    for(int i=7;i<argc && good;i+=2){
        unsigned id=(unsigned)strtoul(argv[i],0,10);
        if(id>=128 || !(plan[id/8]&(1u<<(id%8))) || (seen[id/8]&(1u<<(id%8)))){good=0;break;}
        struct bytes wav=read_bytes(argv[i+1]);struct song_pcm_check w={0};
        for(unsigned j=0;j<wav.n;j++){
            spc_byte(&w,j,wav.n,wav.p[j]);
            if(w.chunk==0x746e6263u)w.bad=1; /* candidate cbnt archive */
        }
        if(!spc_valid(&w,wav.n) || wav.n!=srb_le32(r+16+id*8) ||
           crc(&wav)!=srb_le32(r+20+id*8))good=0;
        seen[id/8]|=(uint8_t)(1u<<(id%8));free(wav.p);
    }
    puts(good && !memcmp(plan,seen,16)?"VERIFIED":"REFUSED");
    free(raw.p);free(parts.p);free(knobs.p);free(title.p);return 0;
}
