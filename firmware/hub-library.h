/* SPDX-License-Identifier: MPL-2.0
 * The FM-1's Packs browser on the hub (hub roadmap item 11): EDIT lists the Rhythm's packs,
 * SEL on a pack lists its samples, and SEL on a sample loads it into the sampler, as the
 * laptop bridge does over its library protocol (web/fm1-bridge.js, SysEx 16 and replies 32-37).
 *
 * With the Rhythm plugged into the FM-1's host port there is no bridge to answer SysEx 16,
 * so app.c's cb_fetch hands the request here. The answer is read from the Rhythm's card with
 * the file service (direct-rhythm.h jobs DR_LIB_PACKS, DR_LIB_FILES and DR_LIB_READ) and is
 * given to app_sysex as the same replies the bridge sends, so the browser pages, the waveform
 * and the sampler behave as they do over the bridge:
 *   - pack list: directory type 2; sample list: directory type 5 of the chosen pack. Both are
 *     paged sixteen names at a time (reply 37, then 32 per name, then 35). The file service
 *     lists ids in order; a list that arrives out of order is refused rather than misnumbered.
 *   - load and preview: the WAV is read whole (16-bit mono, as the Rhythm stores samples),
 *     its 100 peak columns come from direct-rhythm-wave.h, and the audio is averaged down to
 *     the bridge's rate (at most 24 kHz, 12 kHz for a one-second preview, and never more than
 *     32,768 frames), straight into the sampler's pending buffer (reply 33, then 35).
 *   - region select and copy (the Overview page) still need the bridge.
 * A file session can stop the Rhythm's transport. Refuse received realtime Play
 * and the compiled kit's known playing state, including when no realtime leaves
 * the Rhythm. An unknown transport outside the kit is not physical proof of Stop.
 * A cancelled UI token returns the lease and closes/drains the old file stream
 * before an explicit replacement starts.
 *
 * Memory: the job's state lives in a page leased from the Resample pool (as hub-parts.h does)
 * and is given back when the job ends. Pool pages are 2-byte aligned: no 32-bit fields.
 */
enum { LIB_WINDOW = 16 };
struct lib_state {
    uint8_t kind, pack, slot, page, last, unordered, waiting;
    uint16_t token, seq, total, rows, rate, target, frames, out, n;
    uint16_t limit[2], src[2], acc[2], sum[2];   /* 32-bit values as two halves */
    uint8_t seen[16];
};
_Static_assert(sizeof(struct lib_state) <= TRACK_BLOCK * 2, "the library state fits one pool page");
static uint16_t lib_page = HP_NONE;

static uint32_t lib_get(const uint16_t *v){return v[0]|((uint32_t)v[1]<<16);}
static void lib_set(uint16_t *v,uint32_t x){v[0]=(uint16_t)x;v[1]=(uint16_t)(x>>16);}
static struct lib_state *hl(void){return lib_page==HP_NONE?0:(struct lib_state *)track_pcm[lib_page];}
static void lib_release(void){if(lib_page!=HP_NONE){hp_give(lib_page);lib_page=HP_NONE;}}
static int lib_job(void){return direct.job>=DR_LIB_PACKS && direct.job<=DR_LIB_READ;}
static unsigned lib_pack(void){struct lib_state *f=hl();return f?f->pack:0;}
static unsigned lib_slot(void){struct lib_state *f=hl();return f?f->slot:0;}

/* One bridge reply (app.c's library handler checks the token and the order). */
static void lib_reply(unsigned token,unsigned seq,unsigned cmd,const uint8_t *d,unsigned len){
    uint8_t m[8+206]={0x7d,0x43,0x42,(uint8_t)cmd,(uint8_t)(token&127),(uint8_t)(token>>7),(uint8_t)(seq&127),(uint8_t)(seq>>7)};
    if(len>206)len=206;
    memcpy(m+8,d,len);
    app_sysex(m,8+len);
}
static void lib_send(struct lib_state *f,unsigned cmd,const uint8_t *d,unsigned len){lib_reply(f->token,f->seq++,cmd,d,len);}
static void lib_say(unsigned token,const char *s){
    unsigned len=0;while(s[len] && len<79)len++;
    lib_reply(token,0,36,(const uint8_t *)s,len);
}
static void lib_failed(const char *s){
    struct lib_state *f=hl();
    if(!f)return;
    unsigned len=0;while(s[len] && len<79)len++;
    lib_send(f,36,(const uint8_t *)s,len);
    lib_release();
}
static void lib_reset(void){lib_release();}
static int lib_playing(void){
    /* A live Buddy Grid kit also publishes its playing bit in AF 112.
       Without realtime MIDI (e.g. Clock Tx off), the LED may be stopped. */
    return cb_led_transport || (!direct.bp_mask && (cb_kit_flags&8u));
}
static void lib_cancel(void){
    /* Retire before accepting any queued reply. Drain the old file stream
       using the same quiet window as a cancelled direct waveform read. */
    if(lib_job()){direct_end();direct.quiet=plat_ms()+250;}
    lib_release();
}
static void lib_start(struct lib_state *f){
    unsigned job=f->kind==CB_PACK_LIST?DR_LIB_PACKS:f->kind==CB_FILE_LIST?DR_LIB_FILES:DR_LIB_READ;
    f->waiting=0;
    direct_begin(job);
}
static void lib_poll(void){
    struct lib_state *f=hl();
    if(!f)return;
    if(!cb_loading || cb_token!=f->token){lib_cancel();return;}
    if(lib_playing()){
        unsigned token=f->token;
        lib_cancel();lib_say(token,"Stop the Rhythm to browse packs");return;
    }
    if(lib_job())return;
    /* Another direct route can end our file session without going through
       lib_fetch (e.g. kit focus). Return the lease even in that case. */
    if(!f->waiting){unsigned token=f->token;lib_release();lib_say(token,"Rhythm view changed");return;}
    if(direct.job!=DR_IDLE || hpf_busy() || direct.kit_pending){
        unsigned token=f->token;lib_release();lib_say(token,"Rhythm busy - try again");return;
    }
    if(!direct.quiet && !direct.close_pending)lib_start(f);
}

/* SysEx 16 on the hub; 1 when answered here. */
static int lib_fetch(unsigned kind){
    if(!direct.connected)return 0;
    cb_bridge_pages=1;                                 /* answered in pages, as the bridge does */
    if(hl() || lib_job())lib_cancel();                  /* a newer request replaces the last one */
    if(kind!=CB_PACK_LIST && kind!=CB_FILE_LIST && kind!=CB_LOAD && kind!=CB_PREVIEW){
        lib_say(cb_token,"Region copy needs the laptop bridge");return 1;
    }
    if(lib_playing()){lib_say(cb_token,"Stop the Rhythm to browse packs");return 1;}
    if(direct.job!=DR_IDLE || hpf_busy() || direct.kit_pending){lib_say(cb_token,"Rhythm busy - try again");return 1;}
    if((lib_page=hp_lease())==HP_NONE){lib_say(cb_token,"Track RAM full");return 1;}
    struct lib_state *f=hl();
    memset(f,0,sizeof *f);
    f->kind=(uint8_t)kind;f->pack=cb_pack;f->slot=cb_slot;f->token=(uint16_t)cb_token;
    f->page=(uint8_t)(cb_list_base/LIB_WINDOW);f->total=0xffff;
    /* An explicit replacement waits for CLOSE and the quiet drain instead
       of returning a misleading busy error or accepting old same-slot data. */
    f->waiting=1;
    if(!direct.quiet && !direct.close_pending)lib_start(f);
    return 1;
}

/* ---- the pack and sample lists ---- */
static void lib_list_done(struct lib_state *f){
    unsigned pages=f->total?(f->total+LIB_WINDOW-1u)/LIB_WINDOW:1u;
    if(f->page>=pages){                                /* the list shrank: read the last page instead */
        unsigned kind=f->kind;
        f->page=(uint8_t)(pages-1);f->rows=f->last=f->unordered=0;f->total=0xffff;memset(f->seen,0,sizeof f->seen);
        direct_begin(kind==CB_PACK_LIST?DR_LIB_PACKS:DR_LIB_FILES);
        return;
    }
    direct_end();
    uint8_t head[3]={(uint8_t)(f->total&127),(uint8_t)(f->total>>7),f->page};
    lib_send(f,37,head,3);
    unsigned first=f->page*LIB_WINDOW;
    for(unsigned r=first;r<f->total && r<first+LIB_WINDOW;r++){
        uint8_t row[96];unsigned len=1;
        row[0]=cb_ids[r-first];
        for(const char *s=cb_names[r-first];*s && len<96;s++)row[len++]=(uint8_t)*s;
        lib_send(f,32,row,len);
    }
    lib_send(f,35,0,0);
    lib_release();
}
static void lib_directory(const uint8_t *h,unsigned n){
    struct lib_state *f=hl();
    if(!f || n<10)return;
    unsigned packs=direct.job==DR_LIB_PACKS,limit=packs?32u:128u,at=packs?9u:10u;
    if(h[8]!=(packs?2:5) || (!packs && h[9]!=f->pack))return;
    if(h[7]==11 && n>=at+(packs?1u:2u)){
        f->total=(uint16_t)(packs?h[9]:h[10]+128u*h[11]);
        if(f->total>limit){direct_fail("Invalid SD directory");return;}
    }else if(h[7]==12 && n>at+1){
        unsigned id=h[at];
        if(id>=limit || (f->seen[id/8]&(1u<<(id%8))))return;
        f->seen[id/8]|=(uint8_t)(1u<<(id%8));
        if(f->rows && id<f->last)f->unordered=1;
        f->last=(uint8_t)id;
        unsigned rank=f->rows++,first=f->page*LIB_WINDOW;
        if(rank>=first && rank<first+LIB_WINDOW){
            unsigned end=n;while(end>at+1 && !h[end-1])end--;
            cb_ids[rank-first]=(uint8_t)id;
            cb_copy(cb_names[rank-first],sizeof cb_names[0],h+at+1,end-at-1);
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(f->total==0xffff || f->rows!=f->total)return;
    if(f->unordered){direct_fail("Rhythm listed out of order");return;}
    lib_list_done(f);
}

/* ---- loading a sample: averaged down as it streams in ---- */
static void lib_wave_format(struct direct_wave *w,uint32_t rate){
    struct lib_state *f=hl();
    if(!f || w!=&direct.wave || direct.job!=DR_LIB_READ)return;
    if(rate<1000 || rate>48000)w->invalid=1;          /* the sampler plays at most 48 kHz */
    else f->rate=(uint16_t)rate;
}
static void lib_wave_sample(struct direct_wave *w,int value){
    struct lib_state *f=hl();
    if(!f || w!=&direct.wave || direct.job!=DR_LIB_READ || !f->rate)return;
    uint32_t src=lib_get(f->src),rate=f->rate;
    if(!src){
        uint32_t count=w->frames,limit=f->kind==CB_PREVIEW && count>rate?rate:count;
        uint32_t target=rate,cap=f->kind==CB_PREVIEW?12000u:24000u,fit=limit?32768u*rate/limit:rate;
        if(target>cap)target=cap;
        if(target>fit)target=fit;
        uint32_t frames=target>=8000u?(limit*target+rate/2u)/rate:0;
        f->target=(uint16_t)target;f->frames=(uint16_t)(frames>CB_FRAMES?CB_FRAMES:frames);
        lib_set(f->limit,limit);
    }
    lib_set(f->src,src+1);
    if((src&8191u)==8191u){uint8_t ka[6]={0x7d,0x43,0x42,18,(uint8_t)(f->token&127),(uint8_t)(f->token>>7)};app_sysex(ka,6);}
    if(src>=lib_get(f->limit) || f->out>=f->frames)return;
    int32_t sum=(int32_t)lib_get(f->sum)+value;
    uint32_t acc=lib_get(f->acc)+f->target;
    f->n++;
    if(acc>=rate){
        acc-=rate;
        cb_samples[1-cb_bank][f->out++]=(int16_t)(sum/(int32_t)f->n);
        sum=0;f->n=0;
    }
    lib_set(f->sum,(uint32_t)sum);lib_set(f->acc,acc);
}
static void lib_read_done(void){
    struct lib_state *f=hl();
    if(!f){direct_end();return;}
    if(!f->rate){direct_fail("Unsupported Rhythm WAV");return;}
    while(f->out<f->frames){cb_samples[1-cb_bank][f->out]=f->out?cb_samples[1-cb_bank][f->out-1]:0;f->out++;}
    direct_end();
    uint8_t head[206];
    unsigned frames=f->frames,target=f->target;
    head[0]=frames&127;head[1]=(frames>>7)&127;head[2]=(frames>>14)&127;
    head[3]=target&127;head[4]=(target>>7)&127;head[5]=(target>>14)&127;
    for(unsigned i=0;i<100;i++){
        unsigned k=direct.wave.columns?i*direct.wave.columns/100:0;
        head[6+2*i]=(uint8_t)(((direct.wave.low[k]+32768)*127+32767)/65535);
        head[7+2*i]=(uint8_t)(((direct.wave.high[k]+32768)*127+32767)/65535);
    }
    lib_send(f,33,head,sizeof head);
    cb_received=frames;                                /* the samples are already in the pending buffer */
    lib_send(f,35,0,0);
    lib_release();
}
