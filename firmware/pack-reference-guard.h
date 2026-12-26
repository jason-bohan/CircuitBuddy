/* SPDX-License-Identifier: MPL-2.0 */
/* Shared, bounded native pack reference observer. Each explicit writer owns
 * one scan, validates its own context and retires the lease before writing. */
#include "song-native-deps.h"
enum { PRG_LIST=1,PRG_NATIVE,PRG_RELIST,PRG_SEALED };
struct pack_ref_guard {
    uint16_t scratch;
    uint8_t refs[16],projects[8],again[8],dir_crc[4],again_crc[4];
    uint8_t stage,reading,expected,rows,last,project,checked,total,owner,pack;
};
_Static_assert(sizeof(struct pack_ref_guard)<=TRACK_BLOCK*2,"pack reference guard fits one page");
static uint16_t prg_page=HP_NONE;
static struct pack_ref_guard *prg(void){return prg_page==HP_NONE?0:(struct pack_ref_guard *)track_pcm[prg_page];}
static unsigned prg_owner(void){struct pack_ref_guard *g=prg();return g?g->owner:PRG_NONE;}
static int prg_available(unsigned owner,unsigned slot){
    struct pack_ref_guard *g=prg();
    return g && g->owner==owner && g->stage==PRG_SEALED && slot<128 &&
        !(g->refs[slot/8]&(1u<<(slot%8)));
}
static unsigned prg_pack(void){struct pack_ref_guard *g=prg();return g?g->pack:255;}
static void prg_release(unsigned owner){
    struct pack_ref_guard *g=prg();
    if(!g || g->owner!=owner)return;
    if(g->scratch!=HP_NONE)hp_give(g->scratch);
    hp_give(prg_page);prg_page=HP_NONE;
}

static void prg_wait(struct pack_ref_guard *g,unsigned stage){
    direct_end();direct.quiet=plat_ms()+250;
    g->stage=(uint8_t)stage;g->reading=0;
}
static int prg_start(unsigned owner,unsigned pack){
    if(prg() || (prg_page=hp_lease())==HP_NONE)return 0;
    struct pack_ref_guard *g=prg();
    memset(g,0,sizeof *g);g->scratch=hp_lease();g->expected=255;
    g->owner=(uint8_t)owner;g->pack=(uint8_t)pack;
    if(g->scratch==HP_NONE){prg_release(owner);return 0;}
    memset(g->dir_crc,255,4);memset(g->again_crc,255,4);
    prg_wait(g,PRG_LIST);
    if(owner==PRG_TAKE){cb_copy(cb_save_status,sizeof cb_save_status,(const uint8_t *)"Checking pack sample references",sizeof cb_save_status-1);cb_dirty=1;}
    else direct_status("Checking pack sample references");
    return 1;
}
/* A joined SAVE's second writer: no payload rescan. Seed the refs and the
   project directory the first writer sealed, and require a strict relist
   of that directory to match before allocation (#1014). */
static int prg_start_relist(unsigned owner,unsigned pack,const uint8_t *refs,
                            const uint8_t *projects,const uint8_t *dir_crc,unsigned total){
    if(prg() || (prg_page=hp_lease())==HP_NONE)return 0;
    struct pack_ref_guard *g=prg();
    memset(g,0,sizeof *g);g->scratch=HP_NONE;g->expected=255;
    g->owner=(uint8_t)owner;g->pack=(uint8_t)pack;
    memcpy(g->refs,refs,16);memcpy(g->projects,projects,8);memcpy(g->dir_crc,dir_crc,4);
    memset(g->again_crc,255,4);
    g->total=g->checked=(uint8_t)total;
    prg_wait(g,PRG_RELIST);
    direct_status("Checking saved project list");
    return 1;
}
static int prg_has(const uint8_t *map,unsigned slot){return !!(map[slot/8]&(1u<<(slot%8)));}
static void prg_next(struct pack_ref_guard *g){
    while(g->project<64 && !prg_has(g->projects,g->project))g->project++;
    if(g->project==64){
        hp_give(g->scratch);g->scratch=HP_NONE;
        g->expected=255;g->rows=g->last=0;prg_wait(g,PRG_RELIST);return;
    }
    memset(track_pcm[g->scratch],0,sizeof(struct song_native_deps));
    if(g->owner==PRG_TAKE){
        char *o=cb_save_status;unsigned n=0,a=g->checked+1u,b=g->total;
        for(const char *c="Checking project refs ";*c;c++)o[n++]=*c;
        o[n++]=(char)('0'+a/10u);o[n++]=(char)('0'+a%10u);o[n++]='/';
        o[n++]=(char)('0'+b/10u);o[n++]=(char)('0'+b%10u);o[n]=0;cb_dirty=1;
    }else direct_status("Checking saved project references");
    prg_wait(g,PRG_NATIVE);
}
static void prg_crc_byte(uint8_t *crc,unsigned b){
    uint32_t v=cb_crc32_byte(direct_le32(crc),(uint8_t)b);
    for(unsigned i=0;i<4;i++)crc[i]=(uint8_t)(v>>(8*i));
}
static void prg_directory(const uint8_t *h,unsigned n){
    struct pack_ref_guard *g=prg();
    if(!g || (g->stage!=PRG_LIST && g->stage!=PRG_RELIST)){direct_fail("Pack references unavailable");return;}
    if(n<10 || h[8]!=3 || h[9]!=g->pack)return;
    unsigned again=g->stage==PRG_RELIST;
    if(h[7]==11){
        if(n!=12 || g->expected!=255 || h[10]+128u*h[11]>64){direct_fail("Invalid project directory");return;}
        g->expected=(uint8_t)(h[10]+128u*h[11]);
    }else if(h[7]==12){
        if(n<=11 || n>sizeof direct.header || g->expected==255 || g->rows>=g->expected){direct_fail("Invalid project directory");return;}
        unsigned slot=h[10],end=n;
        while(end>11 && !h[end-1])end--;
        if(slot>=64 || (g->rows && slot<=g->last) || end==11 || end-11>48){direct_fail("Invalid project directory");return;}
        for(unsigned i=11;i<end;i++)if(h[i]<32 || h[i]>=127){direct_fail("Invalid project directory");return;}
        uint8_t *map=again?g->again:g->projects,*crc=again?g->again_crc:g->dir_crc;
        map[slot/8]|=(uint8_t)(1u<<(slot%8));g->last=(uint8_t)slot;g->rows++;
        prg_crc_byte(crc,slot);prg_crc_byte(crc,end-11);
        for(unsigned i=11;i<end;i++)prg_crc_byte(crc,h[i]);
    }else return;
    direct.deadline=plat_ms()+4000;
    if(g->expected!=g->rows)return;
    if(again){
        if(g->checked!=g->total || g->rows!=g->total || memcmp(g->projects,g->again,8) || memcmp(g->dir_crc,g->again_crc,4)){
            direct_fail("Project directory changed");return;
        }
        prg_wait(g,PRG_SEALED);return;
    }
    g->total=g->rows;g->project=0;prg_next(g);
}
static unsigned prg_slot(void){struct pack_ref_guard *g=prg();return g?g->project:255;}
static void prg_byte(unsigned pos,uint8_t b){
    struct pack_ref_guard *g=prg();
    if(g && g->stage==PRG_NATIVE && g->scratch!=HP_NONE)snd_byte((struct song_native_deps *)track_pcm[g->scratch],pos,b);
}
static int prg_native_done(void){
    struct pack_ref_guard *g=prg();
    if(!g || g->stage!=PRG_NATIVE || g->scratch==HP_NONE)return 0;
    struct song_native_deps *d=(struct song_native_deps *)track_pcm[g->scratch];
    if(!snd_valid(d) || d->unknown_flips)return 0;
    for(unsigned i=0;i<8;i++){
        unsigned slot=d->base[i];
        if(slot>=128 && slot!=255)return 0;
        if(slot<128)g->refs[slot/8]|=(uint8_t)(1u<<(slot%8));
    }
    for(unsigned i=0;i<16;i++)g->refs[i]|=d->flips[i];
    g->checked++;g->project++;prg_next(g);return 1;
}
/* -1 = interrupted, 0 = sealed, 1 = pending. No cached proof is reused. */
static int prg_tick(void){
    struct pack_ref_guard *g=prg();
    if(!g)return -1;
    if(g->stage==PRG_SEALED)return 0;
    if(g->reading)return prg_job()?1:-1;
    if(direct.job!=DR_IDLE)return -1;
    if(direct.quiet || direct.close_pending)return 1;
    g->reading=1;
    direct_begin(g->stage==PRG_NATIVE?DR_PACK_REF_READ:DR_PACK_REF_LIST);
    return 1;
}
