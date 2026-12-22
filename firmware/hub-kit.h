/* SPDX-License-Identifier: MPL-2.0 */
/* The 16-sound Buddy kit on the hub (no laptop bridge), issue #753. Step 1: its sounds.

   Over the bridge, web/rhythm-kit.js syncFmKit reads each kit sound's WAV from the Rhythm's
   card, converts 48 kHz takes to the kit renderer's 44.1 kHz (147/160) and streams the PCM to
   the FM-1 (SysEx 55 retire, 56 allocate, 58 PCM), into fm1-kit.h's kit_pool. On the hub the
   FM-1 reads the WAVs itself over the Rhythm's file SysEx (direct-rhythm.h job DR_KIT_READ) and
   writes the same pool:
   - the kit's sounds 1-8 are the project's eight drum-track samples (direct.slot), each loaded
     once, in sample order, as the bridge does;
   - it starts when the idle kit is in front (AF 112 16) with the project's map read, the Rhythm
     stopped and no other card job, layout restore or parts save running, and goes one sound
     per read, so a pad tap or another job can still get in between;
   - 44.1 kHz takes are copied; 48 kHz ones are converted by linear interpolation at the same
     147/160 ratio and the same rounded length (the bridge uses a windowed sinc); other rates,
     or a sound that doesn't fit what is left of the pool, are skipped, as over the bridge;
   - a project or pack change clears the kit (kit_retire) and the next idle kit loads it again.

   Memory: two bytes of static RAM (the project loaded, the sounds tried); the read's state lives
   in a page leased from the Resample pool while it runs (hub-parts.h). The samples go into the
   renderer's existing pool (16,384 frames), the same room as over the bridge. */
struct hk_job {
    uint8_t sound, waiting, skip, wav48;
    uint16_t slot, frames, out, prev, in[2];   /* pool pages are 2-byte aligned */
};
_Static_assert(sizeof(struct hk_job) <= TRACK_BLOCK * 2, "the kit read fits one pool page");
static uint16_t hk_page = HP_NONE;
static uint8_t hk_project = 255;   /* the project whose kit is (being) loaded; 255 none */
static uint8_t hk_tried;           /* the drum tracks whose sounds were read (or skipped) */

static struct hk_job *hk_job(void){return hk_page==HP_NONE?0:(struct hk_job *)track_pcm[hk_page];}
static void hk_end(void){hp_give(hk_page);hk_page=HP_NONE;}
static uint32_t hk_in(const struct hk_job *j){return j->in[0]|(uint32_t)j->in[1]<<16;}
static unsigned hk_slot(void){const struct hk_job *j=hk_job();return j?j->slot:0;}
/* The track a sound belongs to was already read: the same sample on two tracks loads once. */
static int hk_loaded(unsigned slot){return slot<128 && kit_bank[slot].pcm;}
static void hk_drop(void);
static void hub_kit_forget(void){
    if(direct.job==DR_KIT_READ){direct_end();direct.quiet=plat_ms()+250;}
    if(hk_page!=HP_NONE)hk_drop();
    hk_end();hk_project=255;hk_tried=0;
}
/* One converted sample into the slot being loaded. Unlike kit_append_pcm (SysEx 58), the
   sound stays private until the file's CRC has checked out (hk_read_done). */
static void hk_put(int value){
    if(!kit_load_expected || kit_load_received>=kit_load_expected)return;
    kit_pool[kit_load_offset+kit_load_received++]=(int16_t)value;
}
/* A read that failed or was cut short: give back its reservation, which is still the pool's
   last one, so the next sound can use the room. Loaded sounds keep theirs. */
static void hk_drop(void){
    if(kit_load_pack==KIT_PACK_NONE || !kit_load_expected)return;
    if(kit_load_offset+kit_load_expected==kit_pool_cursor)kit_pool_cursor=kit_load_offset;
    kit_load_pack=KIT_PACK_NONE;kit_load_expected=0;kit_load_received=0;
}
/* direct-rhythm-wave.h: the WAV's rate, then each 16-bit sample as it streams in. */
static void hk_wave_format(struct direct_wave *w,uint32_t rate){
    struct hk_job *j=hk_job();
    if(!j || w!=&direct.wave || direct.job!=DR_KIT_READ)return;
    if(rate==48000u)j->wav48=1;
    else if(rate!=44100u)j->skip=1;   /* the renderer plays 44.1 kHz; the bridge skips the rest too */
}
static void hk_wave_sample(struct direct_wave *w,int value){
    struct hk_job *j=hk_job();
    if(!j || w!=&direct.wave || direct.job!=DR_KIT_READ || j->skip)return;
    const uint32_t i=hk_in(j);
    if(!i){
        const uint32_t count=w->frames,frames=j->wav48?(count*147u+80u)/160u:count;
        if(!frames || frames>KIT_POOL_FRAMES-kit_pool_cursor){j->skip=1;return;}
        kit_alloc_slot(kit_pack,j->slot,frames);
        if(!kit_load_expected){j->skip=1;return;}
        j->frames=(uint16_t)frames;
    }
    j->in[0]=(uint16_t)(i+1);j->in[1]=(uint16_t)((i+1)>>16);
    if(!j->wav48){hk_put(value);j->out++;return;}
    /* Output n sits at input n*160/147: emit each one once both samples around it are in. */
    while(j->out<j->frames && (uint32_t)j->out*160u/147u<i){
        const uint32_t at=(uint32_t)j->out*160u;
        const int prev=(int16_t)j->prev,frac=(int)(at%147u);
        hk_put(prev+(value-prev)*frac/147);
        j->out++;
    }
    j->prev=(uint16_t)value;
}
/* direct-rhythm.h: the WAV arrived whole. */
static void hk_read_done(void){
    struct hk_job *j=hk_job();
    if(!j)return;
    if(!j->skip)while(j->out<j->frames){hk_put((int16_t)j->prev);j->out++;}   /* the last sample's tail */
    if(!j->skip && kit_load_expected && kit_load_received==kit_load_expected && kit_load_slot==j->slot){
        kit_bank[kit_load_slot]=(struct kit_sample){&kit_pool[kit_load_offset],kit_load_expected};
        kit_load_pack=KIT_PACK_NONE;kit_load_expected=0;kit_load_received=0;
    }else hk_drop();
    j->waiting=0;
}
static void hk_next(struct hk_job *j);
static void hub_kit_poll(void){
    struct hk_job *j=hk_job();
    if(j){
        if(direct.job==DR_KIT_READ)return;
        if(j->waiting){j->waiting=0;hk_drop();}   /* the read failed: skip the sound, free its room */
        hk_tried|=(uint8_t)(1u<<j->sound);
        hk_end();
        if(!direct.wanted && cb_direct_kit && cb_page==CB_KIT)cb_dirty=1;
        return;
    }
    if(!direct.connected || !direct.have_map || direct.pack>=32)return;
    if(direct.project!=hk_project || kit_pack!=direct.pack){kit_retire(direct.pack);hk_project=(uint8_t)direct.project;hk_tried=0;}
    if(hk_tried==0xff || !(hl_flags&HL_KIT) || hl_page!=HP_NONE || cb_led_transport)return;
    if(direct.job!=DR_IDLE || direct.quiet || direct.close_pending || direct.kit_pending || hpf_busy())return;
    unsigned t=0,best=8;
    for(;t<8;t++){                     /* the lowest sample not yet read, as the bridge sorts them */
        if(hk_tried&(1u<<t))continue;
        if(hk_loaded(direct.slot[t]) || direct.slot[t]>=128){hk_tried|=(uint8_t)(1u<<t);continue;}
        if(best==8 || direct.slot[t]<direct.slot[best])best=t;
    }
    if(best==8)return;
    if((hk_page=hp_lease())==HP_NONE)return;
    j=hk_job();memset(j,0,sizeof *j);
    j->sound=(uint8_t)best;j->slot=direct.slot[best];
    hk_next(j);
}
static void hk_next(struct hk_job *j){j->waiting=1;direct_begin(DR_KIT_READ);}
/* Host test values (app_expect "hub_kit_..."): sounds loaded, and a drum track's frames. */
static int hk_probe(const char *what){
    if(hp_is(what,"sounds")){int n=0;for(unsigned s=0;s<128;s++)n+=!!kit_bank[s].pcm;return n;}
    if(hp_is(what,"pack"))return kit_pack==KIT_PACK_NONE?-1:(int)kit_pack;
    if(what[0]=='f' && what[1]=='r' && what[2]>='1' && what[2]<='8' && !what[3]){
        const unsigned s=direct.slot[what[2]-'1'];
        return s<128?(int)kit_bank[s].frames:-1;
    }
    if(what[0]=='s' && what[1]=='a' && what[2]>='1' && what[2]<='8' && what[3]=='_'){   /* sa1_N: track 1's Nth sample */
        const unsigned s=direct.slot[what[2]-'1'];
        unsigned n=0;for(const char *c=what+4;*c>='0' && *c<='9';c++)n=n*10u+(unsigned)(*c-'0');
        return s<128 && kit_bank[s].pcm && n<kit_bank[s].frames?kit_bank[s].pcm[n]:-99999;
    }
    return -1;
}
