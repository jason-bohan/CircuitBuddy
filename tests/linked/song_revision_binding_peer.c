/* SPDX-License-Identifier: MPL-2.0
 * Test-only verifier of the proposed v4 title binding using actual saved
 * legacy writer bytes. Never connected to MIDI or a real SD card. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "song_revision_binding.h"
#define TRACK_BLOCK 128u
static unsigned plat_midi_out_room(unsigned port){(void)port;return 0;}
static void plat_midi_send(uint32_t packet,unsigned port){(void)packet;(void)port;}
#include "cb-wire.h"
static uint32_t direct_le32(const uint8_t *p){return srb_le32(p);}
#include "song-native-deps.h"
#include "song-title-record.h"

struct bytes {uint8_t *p;unsigned n;};
static struct bytes read_bytes(const char *path){
    struct bytes b={0};FILE *f=fopen(path,"rb");
    if(!f)return b;
    if(!fseek(f,0,SEEK_END)){
        long n=ftell(f);
        if(n>0 && n<=CB_RUSE_PROJECT_SIZE && !fseek(f,0,SEEK_SET)){
            b.p=malloc((size_t)n);
            if(b.p && fread(b.p,1,(size_t)n,f)==(size_t)n)b.n=(unsigned)n;
        }
    }
    fclose(f);return b;
}
static uint32_t crc(const struct bytes *b){
    uint32_t v=~0u;for(unsigned i=0;i<b->n;i++)v=cb_crc32_byte(v,b->p[i]);return ~v;
}
static struct srb_file native_file(const struct bytes *b){
    struct song_native_deps d={0};
    for(unsigned i=0;i<b->n;i++)snd_byte(&d,i,b->p[i]);
    return (struct srb_file){b->n,crc(b),b->n==CB_RUSE_PROJECT_SIZE && snd_valid(&d) && !d.unknown_flips};
}
static struct srb_file title_file(const struct bytes *b,const struct srb_file *native,unsigned pack,unsigned slot){
    struct st_observer t={0};uint8_t bin[4];
    for(unsigned i=0;i<4;i++)bin[i]=(uint8_t)(native->crc>>(8u*i));
    for(unsigned i=0;i<b->n;i++)st_observe(&t,i,b->p[i]);
    return (struct srb_file){b->n,st_crc(&t.record),native->verified && b->n==ST_SIZE &&
        st_finish(&t,b->n,pack,slot,bin,t.record.body[4])};
}
/* The actual legacy writer verified these Parts files. The peer checks the
   WAV/archive framing and exact hash; it does not replace the production
   Parts decoder's full record validation. */
static int wave(const struct bytes *b,const char *chunk,const char *magic){
    if(b->n<56 || memcmp(b->p,"RIFF",4) || srb_le32(b->p+4)!=b->n-8 ||
       memcmp(b->p+8,"WAVEfmt ",8) || srb_le32(b->p+16)!=16 ||
       memcmp(b->p+36,chunk,4) || memcmp(b->p+44,magic,4))return 0;
    uint32_t n=srb_le32(b->p+40);
    if(n<8 || n>b->n-52)return 0;
    unsigned end=44+n+(n&1u);
    return end+8<=b->n && !memcmp(b->p+end,"data",4) && srb_le32(b->p+end+4)==b->n-end-8;
}
static enum srb_state revision(const struct srb_file *native,unsigned pack,unsigned slot,
                               const char *part_path,const char *knob_path,const char *title_path){
    struct bytes parts=read_bytes(part_path),knobs=read_bytes(knob_path),title=read_bytes(title_path);
    enum srb_state state=SRB_UNVERIFIED;
    if(wave(&parts,"cbpt","CBP1") && wave(&knobs,"cbks","CBK1")){
        unsigned version=knobs.p[48],rows=knobs.p[49],len=version==4?SRB_PAIR4:version==3?SRB_PAIR3:version==2?12u:0;
        unsigned gen=knobs.p[50]+256u*knobs.p[51];
        if(gen && gen<=9999 && srb_le32(knobs.p+40)==8u+len+19u*rows){
            struct srb_file p={parts.n,crc(&parts),1},t=title_file(&title,native,pack,slot);
            state=srb_check(version,knobs.p+52,len,native,&p,&t);
        }
    }
    free(parts.p);free(knobs.p);free(title.p);return state;
}
int main(int argc,char **argv){
    if(argc!=10)return 2;
    unsigned pack=(unsigned)strtoul(argv[1],0,10),slot=(unsigned)strtoul(argv[2],0,10);
    struct bytes native=read_bytes(argv[3]);struct srb_file n=native_file(&native);
    enum srb_state newest=revision(&n,pack,slot,argv[4],argv[5],argv[6]);
    enum srb_state previous=revision(&n,pack,slot,argv[7],argv[8],argv[9]);
    printf("%u %u %u\n",newest,previous,srb_choose(newest,previous));free(native.p);return 0;
}
