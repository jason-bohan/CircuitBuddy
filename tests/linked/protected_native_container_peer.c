/* SPDX-License-Identifier: MPL-2.0
 * Cold read-only candidate resolver. No MIDI or production SD mutations.
 */
#define main revision_peer_main
#include "song_revision_binding_peer.c"
#undef main

enum { PNC_RECORD=20+CB_RUSE_PROJECT_SIZE, PNC_DATA=44+PNC_RECORD, PNC_SIZE=PNC_DATA+8+4800 };

static struct bytes read_container(const char *path){
    struct bytes b={0};FILE *f=fopen(path,"rb");
    if(!f)return b;
    b.p=malloc(PNC_SIZE);
    if(b.p && fread(b.p,1,PNC_SIZE,f)==PNC_SIZE && fgetc(f)==EOF && !ferror(f))b.n=PNC_SIZE;
    fclose(f);return b;
}

static int canonical_name(const char *s,unsigned slot,unsigned source,unsigned gen){
    char expected[40];
    int n=snprintf(expected,sizeof expected,"%02u_CB Native %02u-%04u.wav",slot,source+1u,gen);
    return slot<128 && n>0 && (unsigned)n<sizeof expected && !strcmp(s,expected);
}

/* Require a canonical envelope, not merely a filename or native CRC.
 * The title CRC binds the old generation, not the current editable pad.
 */
static struct srb_file protected_native(const struct bytes *b,unsigned pack,unsigned slot,
                                       unsigned gen,uint32_t nc,uint32_t tc){
    static const uint8_t fmt[16]={1,0,1,0,0x80,0xbb,0,0,0,0x77,1,0,2,0,16,0};
    const uint8_t *p=b->p;
    if(b->n!=PNC_SIZE || memcmp(p,"RIFF",4) || srb_le32(p+4)!=PNC_SIZE-8 ||
       memcmp(p+8,"WAVEfmt ",8) || srb_le32(p+16)!=16 || memcmp(p+20,fmt,16) ||
       memcmp(p+36,"cbnt",4) || srb_le32(p+40)!=PNC_RECORD || memcmp(p+44,"CBNR",4) ||
       p[48]!=1 || p[49]!=pack || p[50]!=slot || p[51]!=gen ||
       srb_le32(p+52)!=CB_RUSE_PROJECT_SIZE || srb_le32(p+56)!=nc || srb_le32(p+60)!=tc ||
       memcmp(p+PNC_DATA,"data",4) || srb_le32(p+PNC_DATA+4)!=4800)return (struct srb_file){0};
    for(unsigned i=PNC_DATA+8;i<PNC_SIZE;i++)if(p[i])return (struct srb_file){0};
    struct bytes raw={b->p+64,CB_RUSE_PROJECT_SIZE};
    struct srb_file native=native_file(&raw);
    native.verified=native.verified && native.crc==nc;
    return native;
}

static unsigned generation(const struct bytes *b){return b->n>=52?b->p[50]+256u*b->p[51]:0;}

int main(int argc,char **argv){
    if(argc<8 || (argc-8)%3)return 2;
    unsigned pack=(unsigned)strtoul(argv[1],0,10),source=(unsigned)strtoul(argv[2],0,10);
    unsigned gen=(unsigned)strtoul(argv[3],0,10),parts_slot=(unsigned)strtoul(argv[4],0,10);
    struct bytes parts=read_bytes(argv[5]),knobs=read_bytes(argv[6]),title=read_bytes(argv[7]);
    unsigned matches=0,valid=0,selected=255;
    if(pack>0 && pack<32 && source<64 && parts_slot<128 && gen>0 && gen<=127 &&
       wave(&parts,"cbpt","CBP1") && parts.p[48]==3 && generation(&parts)==gen &&
       wave(&knobs,"cbks","CBK1") && knobs.n>=76 && knobs.p[48]==4 && generation(&knobs)==gen &&
       srb_le32(knobs.p+40)==8u+SRB_PAIR4+19u*knobs.p[49] && title.n==ST_SIZE && title.p[48]==gen){
        const uint8_t *pair=knobs.p+52;
        struct srb_file pf={parts.n,crc(&parts),1};
        unsigned pairgen=pair[2]+256u*pair[3];
        if(pair[1]==parts_slot && pairgen==gen){
            for(int i=8;i<argc;i+=3){
                unsigned target=(unsigned)strtoul(argv[i],0,10);
                if(!canonical_name(argv[i+1],target,source,gen))continue;
                matches++;
                struct bytes b=read_container(argv[i+2]);
                struct srb_file native=protected_native(&b,pack,source,gen,srb_le32(pair+12),srb_le32(pair+20));
                struct srb_file t=title_file(&title,&native,pack,source);
                if(srb_check(4,pair,SRB_PAIR4,&native,&pf,&t)==SRB_COMPLETE){valid++;selected=target;}
                free(b.p);
            }
        }
    }
    if(matches==1 && valid==1)printf("VERIFIED %u\n",selected);
    else printf("REFUSED\n");
    free(parts.p);free(knobs.p);free(title.p);return 0;
}
