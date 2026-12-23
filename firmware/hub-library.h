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
 *   - Overview reads verified full-file peaks only; Copy streams the selected interval into
 *     the pending PCM bank at 22.05 kHz, then publishes only after the file CRC matches
 *     the verified Overview read. A different file generation needs a fresh Overview.
 *     Downsampling averages the source frames; upsampling repeats them (not the browser
 *     band-limited resampler). A long interval is refused, never silently shortened.
 * A file session can stop the Rhythm's transport. Refuse received realtime Play
 * and the compiled kit's known playing state, including when no realtime leaves
 * the Rhythm. An unknown transport outside the kit is not physical proof of Stop.
 * A cancelled UI token returns the lease and closes/drains the old file stream
 * before an explicit replacement starts.
 *
 * Memory: the job's state lives in a page leased from the Resample pool (as hub-parts.h does).
 * Overview keeps that one page for its CRC until Copy or navigation; no SD session stays open.
 * Pool pages are 2-byte aligned: no 32-bit fields.
 */
enum { LIB_WINDOW = 16, LIB_WAIT = 1, LIB_OVERVIEW = 2 };
struct lib_state {
    uint8_t kind, pack, slot, page, last, unordered, waiting, in, end, track, too_long;
    uint16_t token, seq, total, rows, rate, target, frames, out, n;
    uint16_t first[2], limit[2], src[2], acc[2], sum[2], crc[2];   /* 32-bit values as two halves */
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
static int lib_identity(struct lib_state *f){
    return f && f->pack==cb_pack && f->slot==cb_slot && f->track==track_focus;
}
static int lib_keep_overview(struct lib_state *f){
    if(cb_page!=CB_OVERVIEW || cb_loading || cb_token!=f->token || !lib_identity(f))return 0;
    f->kind=CB_SELECT_REGION;f->waiting=LIB_OVERVIEW;return 1;
}
static void lib_failed(const char *s){
    struct lib_state *f=hl();
    if(!f)return;
    unsigned len=0;while(s[len] && len<79)len++;
    lib_send(f,36,(const uint8_t *)s,len);
    if(f->kind!=CB_COPY_REGION || !lib_keep_overview(f))lib_release();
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
    if(f->waiting==LIB_OVERVIEW){
        if(!lib_keep_overview(f))lib_release();
        return;
    }
    if(!cb_loading || cb_token!=f->token){lib_cancel();return;}
    if(lib_playing()){
        if(f->kind==CB_COPY_REGION){
            if(lib_job()){direct_end();direct.quiet=plat_ms()+250;}
            lib_failed("Stop the Rhythm to browse packs");
        }else{unsigned token=f->token;lib_cancel();lib_say(token,"Stop the Rhythm to browse packs");}
        return;
    }
    if(lib_job())return;
    /* Another direct route can end our file session without going through
       lib_fetch (e.g. kit focus). Return the lease even in that case. */
    if(!f->waiting){lib_failed("Rhythm view changed");return;}
    if(direct.job!=DR_IDLE || hpf_busy() || direct.kit_pending){lib_failed("Rhythm busy - try again");return;}
    if(!direct.quiet && !direct.close_pending)lib_start(f);
}

/* SysEx 16 on the hub; 1 when answered here. */
static int lib_fetch(unsigned kind){
    if(!direct.connected)return 0;
    cb_bridge_pages=1;                                 /* answered in pages, as the bridge does */
    struct lib_state *f=hl();
    uint32_t crc=0;
    /* cb_fetch advanced the token and changed the panel to Files. Only reuse
       a completed Overview for this immediately following Copy request. */
    if(kind==CB_COPY_REGION){
        if(!lib_identity(f) || f->waiting!=LIB_OVERVIEW || cb_token!=f->token%16383u+1u){
            if(f || lib_job())lib_cancel();
            lib_say(cb_token,"SEQ back - reopen sample");return 1;
        }
        crc=lib_get(f->crc);f->token=(uint16_t)cb_token;
    }else if(f || lib_job()){lib_cancel();f=0;}
    if(kind>CB_COPY_REGION){lib_say(cb_token,"Sample editor needs the laptop bridge");return 1;}
    if(kind==CB_COPY_REGION && (cb_region_in>=cb_region_out || cb_region_out>127)){
        lib_say(cb_token,"Invalid selection");return 1;
    }
    if(lib_playing()){lib_say(cb_token,"Stop the Rhythm to browse packs");return 1;}
    if(direct.job!=DR_IDLE || hpf_busy() || direct.kit_pending){lib_say(cb_token,"Rhythm busy - try again");return 1;}
    if(!f){
        if((lib_page=hp_lease())==HP_NONE){lib_say(cb_token,"Track RAM full");return 1;}
        f=hl();
    }
    memset(f,0,sizeof *f);lib_set(f->crc,crc);
    f->kind=(uint8_t)kind;f->pack=cb_pack;f->slot=cb_slot;f->token=(uint16_t)cb_token;
    f->page=(uint8_t)(cb_list_base/LIB_WINDOW);f->total=0xffff;
    f->in=(uint8_t)cb_region_in;f->end=(uint8_t)cb_region_out;f->track=(uint8_t)track_focus;
    /* An explicit replacement waits for CLOSE and the quiet drain instead
       of returning a misleading busy error or accepting old same-slot data. */
    f->waiting=LIB_WAIT;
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
        if(f->kind==CB_SELECT_REGION)f->target=(uint16_t)rate;  /* peaks only */
        else if(f->kind==CB_COPY_REGION){
            /* The file protocol caps the WAV at 12 MiB. Products by 127 fit
               u32. Check the output limit before multiplying by 22050. */
            uint32_t first=count*f->in/127u,last=(count*f->end+126u)/127u;
            uint32_t size=last-first,target=22050u;
            f->target=(uint16_t)target;lib_set(f->first,first);lib_set(f->limit,last);
            if(size>((CB_FRAMES+1u)*rate-1u-rate/2u)/target)f->too_long=1;
            else{
                uint32_t frames=(size*target+rate/2u)/rate;
                f->frames=(uint16_t)(frames?frames:1u);
            }
        }else{
            uint32_t target=rate,cap=f->kind==CB_PREVIEW?12000u:24000u,fit=limit?32768u*rate/limit:rate;
            if(target>cap)target=cap;
            if(target>fit)target=fit;
            uint32_t frames=target>=8000u?(limit*target+rate/2u)/rate:0;
            f->target=(uint16_t)target;f->frames=(uint16_t)(frames>CB_FRAMES?CB_FRAMES:frames);
            lib_set(f->limit,limit);
        }
    }
    lib_set(f->src,src+1);
    if((src&8191u)==8191u){uint8_t ka[6]={0x7d,0x43,0x42,18,(uint8_t)(f->token&127),(uint8_t)(f->token>>7)};app_sysex(ka,6);}
    if(src<lib_get(f->first) || src>=lib_get(f->limit) || f->out>=f->frames)return;
    int32_t sum=(int32_t)lib_get(f->sum)+value;
    uint32_t acc=lib_get(f->acc)+f->target;
    if(f->target>rate){  /* Copy can upsample; emit every output frame owed. */
        while(acc>=rate && f->out<f->frames){acc-=rate;cb_samples[1-cb_bank][f->out++]=(int16_t)value;}
        lib_set(f->acc,acc);return;
    }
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
    if(!cb_loading || cb_token!=f->token){lib_cancel();return;}
    if(lib_playing()){direct_fail("Stop the Rhythm to browse packs");return;}
    if(!f->rate){direct_fail("Unsupported Rhythm WAV");return;}
    if(f->kind==CB_COPY_REGION){
        if(!lib_identity(f)){direct_fail("Rhythm view changed");return;}
        if(lib_get(f->crc)!=~direct.crc){direct_fail("Sample changed - SEQ back, reopen");return;}
        if(f->too_long){direct_fail("Shorten selection");return;}
        if(f->n && f->out<f->frames)cb_samples[1-cb_bank][f->out++]=(int16_t)((int32_t)lib_get(f->sum)/(int32_t)f->n);
    }
    while(f->out<f->frames){cb_samples[1-cb_bank][f->out]=f->out?cb_samples[1-cb_bank][f->out-1]:0;f->out++;}
    if(f->kind==CB_SELECT_REGION)lib_set(f->crc,~direct.crc);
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
    if((f->kind!=CB_SELECT_REGION && f->kind!=CB_COPY_REGION) || !lib_keep_overview(f))lib_release();
}
