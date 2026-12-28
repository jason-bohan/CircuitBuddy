/* SPDX-License-Identifier: MPL-2.0
 * Fresh read-only verifier using actual writer files and a strict locator.
 * No MIDI, production reader or physical card; no attempt to apply state.
 */
#define main revision_peer_main
#include "song_revision_binding_peer.c"
#undef main
#include "retained_native_locator.h"

static unsigned generation(const struct bytes *b){return b->n>=52?b->p[50]+256u*b->p[51]:0;}

int main(int argc,char **argv){
    if(argc<8 || (argc-8)%3)return 2;
    unsigned pack=(unsigned)strtoul(argv[1],0,10),source=(unsigned)strtoul(argv[2],0,10);
    unsigned gen=(unsigned)strtoul(argv[3],0,10),parts_slot=(unsigned)strtoul(argv[4],0,10);
    struct bytes parts=read_bytes(argv[5]),knobs=read_bytes(argv[6]),title=read_bytes(argv[7]);
    unsigned matches=0,valid=0,selected=255;
    /* Header/locator generation, actual part address and title generation
       are checked independently. The cold production loader must also
       run the full Parts/Knobs record decoders before applying anything. */
    if(parts_slot<128 && gen>0 && gen<=127 && wave(&parts,"cbpt","CBP1") &&
       parts.p[48]==3 && generation(&parts)==gen && wave(&knobs,"cbks","CBK1") &&
       knobs.n>=76 && knobs.p[48]==4 && generation(&knobs)==gen &&
       srb_le32(knobs.p+40)==8u+SRB_PAIR4+19u*knobs.p[49] && title.n==ST_SIZE && title.p[48]==gen){
        const uint8_t *pair=knobs.p+52;
        struct srb_file pf={parts.n,crc(&parts),1};
        unsigned pairgen=pair[2]+256u*pair[3];
        if(pair[1]==parts_slot && pairgen==gen){
            for(int i=8;i<argc;i+=3){
                unsigned target=(unsigned)strtoul(argv[i],0,10);
                if(!rnl_match(argv[i+1],(unsigned)strlen(argv[i+1]),pack,source,gen,target,
                              srb_le32(pair+12),srb_le32(pair+20)))continue;
                matches++;
                struct bytes raw=read_bytes(argv[i+2]);
                struct srb_file native=native_file(&raw),t=title_file(&title,&native,pack,source);
                if(srb_check(4,pair,SRB_PAIR4,&native,&pf,&t)==SRB_COMPLETE){valid++;selected=target;}
                free(raw.p);
            }
        }
    }
    if(matches==1 && valid==1)printf("VERIFIED %u\n",selected);
    else printf("REFUSED\n");
    free(parts.p);free(knobs.p);free(title.p);return 0;
}
