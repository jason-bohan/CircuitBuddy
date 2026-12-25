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
 *     its 100 peak columns come from direct-rhythm-wave.h, and the audio is low-pass filtered and downsampled to
 *     the bridge's rate (at most 24 kHz, 12 kHz for a one-second preview, and never more than
 *     32,768 frames), straight into the sampler's pending buffer (reply 33, then 35).
 *   - Overview reads verified full-file peaks only; Copy streams the selected interval into
 *     the pending PCM bank at 22.05 kHz, then publishes only after the file CRC matches
 *     the verified Overview read. A different file generation needs a fresh Overview.
 *     Downsampling averages the source frames; upsampling repeats them (not the browser
 *     band-limited resampler). A long interval is refused, never silently shortened.
 * Saved assigned takes: after applied-project parts recall, stream a bound WAV
 * into the pending buffer, verify exact size and CRC, publish only to the
 * still-empty assigned lane. No browser page, playback, or card write.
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
enum { LIB_WINDOW = 16, LIB_WAIT = 1, LIB_OVERVIEW = 2, LIB_FIR_HALF = 31, LIB_FIR_TAPS = 63, LIB_TAKE_RECALL = 7 };
struct lib_state {
    uint8_t kind, pack, slot, page, last, unordered, waiting, in, end, track, too_long;
    uint16_t token, seq, total, rows, rate, target, frames, out, n;
    uint16_t revision;uint8_t project;
    uint16_t first[2], limit[2], src[2], acc[2], sum[2], crc[2];   /* 32-bit values as two halves */
    uint8_t seen[16];
    uint8_t fir_pos, fir_bank;
    int16_t fir_history[LIB_FIR_TAPS], fir_last;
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
static int lib_recall_valid(struct lib_state *f){
    return f->track<6 && track_kind[f->track]==3 &&
        direct.have_pack && direct.known_project && !direct.parts_parked &&
        direct.pack==f->pack && direct.project==f->project &&
        track_clips[f->track].revision==f->revision && !track_clips[f->track].frames &&
        track_clips[f->track].ref[0]==f->slot+1u &&
        (track_clips[f->track].ref[3]&TAKE_REF_PENDING);
}
static void lib_failed(const char *s){
    struct lib_state *f=hl();
    if(!f)return;
    if(f->kind==LIB_TAKE_RECALL){
        if(lib_recall_valid(f)){
            track_clips[f->track].ref[3]&=127u;
            direct_status("Saved take missing/changed - choose WAV");
        }
        lib_release();return;
    }
    unsigned len=0;while(s[len] && len<79)len++;
    lib_send(f,36,(const uint8_t *)s,len);
    if(f->kind!=CB_COPY_REGION || !lib_keep_overview(f))lib_release();
}
static void lib_reset(void){lib_release();}
static int lib_playing(void){
    /* A live Buddy Grid kit also publishes its playing bit in AF 112.
       Without realtime MIDI (e.g. Clock Tx off), the LED may be stopped. */
    /* Shared with FM-1 Play and every SD client. Unknown F8 and FA/FB
       remain unsafe until a Stop on this link; LED and clock timeouts
       cannot prove Stop. After Stop, idle F8 is not Start. Local clock
       leadership and a still-pending local Stop are unsafe too. */
    return direct.transport_wait || hub_transport_lead() || cb_led_transport ||
        (!direct.bp_mask && (cb_kit_flags&8u));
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
static void lib_prepare_play(void){
    struct lib_state *f=hl();
    if(f && f->kind==LIB_TAKE_RECALL)lib_cancel();
}
static int lib_recall_blocked(void){
    /* The pending bank is also the library audition/editor buffer. */
    return cb_loading || cb_record || cb_preview_frames || cb_editor_frames ||
        cb_page==CB_PACKS || cb_page==CB_FILES || cb_page==CB_OVERVIEW || lib_playing();
}
static void lib_poll(void){
    struct lib_state *f=hl();
    if(!f){
        if(!direct.connected || !direct.have_pack || !direct.known_project || direct.parts_parked ||
           direct.job!=DR_IDLE || direct.quiet || direct.close_pending || direct.kit_pending || direct.wanted ||
           lib_recall_blocked() || hpf_busy())return;
        for(unsigned i=0;i<6;i++){
            struct track_clip *c=&track_clips[i];uint8_t *r=c->ref;
            if(track_kind[i]!=3 || c->frames || !r[0] || !(r[3]&TAKE_REF_PENDING))continue;
            if((lib_page=hp_lease())==HP_NONE){direct_status("Track RAM full - choose WAV");r[3]&=127u;return;}
            f=hl();memset(f,0,sizeof *f);
            f->kind=LIB_TAKE_RECALL;f->track=(uint8_t)i;f->slot=r[0]-1u;
            f->pack=direct.pack;f->project=direct.project;f->revision=c->revision;
            f->in=0;f->end=127;lib_start(f);return;
        }
        return;
    }
    if(f->kind==LIB_TAKE_RECALL){
        if(!lib_recall_valid(f) || lib_recall_blocked() || !lib_job())lib_cancel();
        return;
    }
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
/* Match the reserved state filenames exactly (web/rhythm-state-names.js).
   Never filter the raw SD listing used to find occupied slots for saves. */
static int lib_digit(unsigned c){return c>='0' && c<='9';}
static int lib_ci(const uint8_t *s,const char *literal,unsigned n){
    for(unsigned i=0;i<n;i++)if((s[i]|32u)!=((unsigned)literal[i]|32u))return 0;
    return 1;
}
static int lib_state_name(const uint8_t *s,unsigned n){
    unsigned i=0;
    while(i<n && lib_digit(s[i]))i++;
    if(i && i<n && s[i]=='_'){s+=i+1;n-=i+1;}
    if(n<4 || !lib_ci(s+n-4,".wav",4))return 0;
    n-=4;
    if(n==16 && (lib_ci(s,"CB Parts ",9)||lib_ci(s,"CB Knobs ",9)||lib_ci(s,"CB Title ",9))){
        if(!lib_digit(s[9]) || !lib_digit(s[10]) || s[11]!='-')return 0;
        unsigned project=(s[9]-'0')*10u+s[10]-'0',gen=0;
        for(i=12;i<16;i++){
            if(!lib_digit(s[i]))return 0;
            gen=gen*10u+s[i]-'0';
        }
        return project>=1 && project<=64 && gen!=0;
    }
    if(n<5 || !lib_ci(s,"JQ",2) || s[2]<'1' || s[2]>'9')return 0;
    i=3;unsigned project=s[2]-'0';
    if(i<n && lib_digit(s[i]))project=project*10u+s[i++]-'0';
    if(project>64 || i>=n || s[i++]!='-' || n-i<1 || n-i>13)return 0;
    for(;i<n;i++){
        unsigned c=s[i]|32u;
        if(!lib_digit(c) && !(c>='a' && c<='z'))return 0;
    }
    return 1;
}
static void lib_list_done(struct lib_state *f){
    unsigned pages=f->total?(f->total+LIB_WINDOW-1u)/LIB_WINDOW:1u;
    if(f->page>=pages){                                /* the list shrank: read the last page instead */
        unsigned kind=f->kind;
        f->page=(uint8_t)(pages-1);f->rows=f->out=f->last=f->unordered=0;f->total=0xffff;memset(f->seen,0,sizeof f->seen);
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
        f->rows++;   /* even hidden state files count toward the wire directory */
        unsigned end=n;while(end>at+1 && !h[end-1])end--;
        if(packs || !lib_state_name(h+at+1,end-at-1)){
            unsigned rank=f->out++,first=f->page*LIB_WINDOW;
            if(rank>=first && rank<first+LIB_WINDOW){
                cb_ids[rank-first]=(uint8_t)id;
                cb_copy(cb_names[rank-first],sizeof cb_names[0],h+at+1,end-at-1);
            }
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(f->total==0xffff || f->rows!=f->total)return;
    if(f->unordered){direct_fail("Rhythm listed out of order");return;}
    f->total=f->out;   /* visible count, native ids unchanged */
    lib_list_done(f);
}

/* ---- loading a sample: band-limit the audition before decimating ----
 * 63-tap symmetric Hamming-windowed sinc, Q14, unity DC gain. For bank b,
 * cutoff = 0.45*(b+4)/24 of source Fs; select floor(24*target/source)-4.
 * The first 31 coefficients are symmetric pairs and the last is the centre.
 * h[n] = 2*fc*sinc(2*fc*(n-31))*(0.54-0.46*cos(2*pi*n/62)),
 * normalized by sum(h) before quantization; centre corrects Q14 sum.
 * The bank rounds cutoff down, not up, to avoid folding high content.
 * All coefficients are constant flash; the history occupies the existing
 * leased page. Compute only on output ticks. Centre the filter by delaying
 * emission by 31 input frames and extend the first/last sample at edges.
 * Copy Region retains its original exact interval conversion.
 */
static const int16_t lib_fir_coeff[20][32] = {
    {12, 14, 14, 11, 4, -9, -24, -39, -50, -49, -33, 0, 47, 99, 142, 160, 138, 70, -41, -178, -313, -408, -423, -328, -103, 246, 694, 1192, 1678, 2086, 2358, 2450},
    {-7, -13, -16, -13, -4, 11, 28, 42, 42, 23, -14, -62, -103, -114, -80, 0, 109, 210, 258, 216, 69, -157, -397, -560, -552, -306, 192, 890, 1673, 2392, 2897, 3076},
    {1, 10, 16, 15, 5, -13, -31, -39, -26, 10, 56, 88, 79, 19, -75, -160, -181, -103, 61, 246, 350, 288, 37, -328, -643, -709, -375, 387, 1448, 2546, 3372, 3682},
    {6, -5, -15, -17, -6, 14, 33, 34, 6, -40, -74, -62, 4, 94, 143, 99, -38, -194, -253, -138, 122, 378, 433, 173, -324, -776, -818, -197, 1055, 2578, 3825, 4304},
    {-11, 0, 13, 18, 7, -16, -34, -24, 16, 58, 60, 0, -84, -117, -45, 99, 196, 133, -81, -289, -285, 0, 385, 531, 205, -469, -982, -738, 526, 2456, 4208, 4912},
    {13, 5, -10, -19, -8, 18, 33, 13, -34, -60, -20, 62, 100, 29, -106, -160, -38, 173, 246, 48, -276, -377, -56, 452, 601, 63, -817, -1118, -67, 2201, 4537, 5528},
    {-12, -10, 6, 19, 9, -20, -31, 0, 47, 43, -28, -88, -40, 87, 133, 0, -181, -161, 101, 304, 135, -289, -440, 0, 613, 565, -377, -1257, -652, 1829, 4812, 6150},
    {8, 13, -2, -19, -9, 21, 28, -13, -50, -14, 64, 62, -51, -119, -6, 160, 109, -147, -238, 48, 349, 156, -373, -451, 229, 794, 191, -1117, -1154, 1348, 5001, 6748},
    {-2, -14, -3, 18, 10, -22, -24, 24, 45, -19, -73, 0, 103, 38, -129, -99, 139, 184, -119, -290, 55, 409, 75, -532, -301, 646, 696, -739, -1518, 799, 5144, 7382},
    {-5, 13, 7, -17, -11, 24, 19, -34, -31, 47, 50, -62, -77, 80, 113, -99, -163, 119, 229, -138, -320, 156, 446, -173, -637, 186, 963, -196, -1689, 203, 5196, 7986},
    {10, -10, -10, 15, 12, -25, -13, 39, 12, -61, -6, 88, -8, -122, 34, 160, -75, -202, 137, 246, -229, -289, 362, 328, -565, -362, 908, 388, -1654, -404, 5186, 8604},
    {-13, 5, 13, -13, -13, 26, 7, -42, 10, 57, -41, -62, 87, 47, -142, 0, 192, -87, -219, 215, 196, -378, -93, 559, -129, -737, 546, 888, -1416, -989, 5106, 9224},
    {13, 0, -15, 11, 13, -26, 0, 39, -30, -36, 70, 0, -99, 72, 85, -160, 0, 216, -154, -179, 335, 0, -452, 328, 389, -758, 0, 1193, -999, -1517, 4944, 9818},
    {-9, -5, 16, -9, -14, 27, -7, -34, 44, 5, -69, 62, 36, -123, 71, 99, -192, 53, 207, -271, -14, 378, -350, -173, 658, -417, -546, 1241, -462, -1966, 4729, 10454},
    {3, 10, -16, 6, 15, -27, 13, 24, -50, 28, 38, -88, 54, 56, -144, 99, 75, -224, 171, 94, -342, 289, 111, -531, 503, 125, -907, 1015, 133, -2300, 4433, 11052},
    {4, -13, 14, -3, -15, 28, -19, -13, 47, -52, 9, 62, -104, 64, 50, -160, 163, -18, -193, 300, -172, -156, 458, -452, 26, 607, -964, 570, 713, -2512, 4087, 11672},
    {-10, 14, -11, 0, 16, -28, 24, 0, -36, 61, -52, 0, 74, -123, 102, 0, -139, 227, -186, 0, 249, -409, 337, 0, -469, 798, -695, 0, 1204, -2584, 3680, 12296},
    {13, -13, 8, 3, -17, 28, -28, 13, 17, -52, 73, -62, 12, 64, -135, 160, -109, -18, 178, -300, 307, -156, -129, 452, -661, 606, -192, -569, 1544, -2510, 3219, 12892},
    {-13, 10, -4, -6, 17, -27, 31, -24, 4, 28, -63, 88, -89, 56, 11, -99, 181, -224, 200, -94, -82, 289, -463, 532, -431, 125, 376, -1016, 1698, -2303, 2721, 13526},
    {10, -5, -1, 9, -18, 27, -33, 34, -25, 5, 25, -62, 98, -123, 126, -99, 38, 53, -163, 271, -352, 377, -323, 173, 78, -416, 817, -1239, 1637, -1963, 2177, 14118},
};
static int lib_filtering(const struct lib_state *f){
    return (f->kind==CB_LOAD || f->kind==CB_PREVIEW) && f->target<f->rate && f->frames;
}
static void lib_fir_feed(struct lib_state *f,uint32_t index,int16_t value){
    if(!index){
        unsigned bank=24u*f->target/f->rate;
        f->fir_bank=(uint8_t)(bank<4?0:bank>23?19:bank-4);
        lib_set(f->acc,f->rate/2u);  /* match the rounded published frame count */
        for(unsigned i=0;i<LIB_FIR_TAPS;i++)f->fir_history[i]=value;
    }
    f->fir_last=value;
    unsigned pos=f->fir_pos;
    f->fir_history[pos]=value;
    if(++pos==LIB_FIR_TAPS)pos=0;
    f->fir_pos=(uint8_t)pos;
    if(index<LIB_FIR_HALF || f->out>=f->frames)return;
    uint32_t acc=lib_get(f->acc)+f->target;
    if(acc>=f->rate){
        acc-=f->rate;
        const int16_t *coef=lib_fir_coeff[f->fir_bank];
        unsigned lo=pos,hi=pos?pos-1:LIB_FIR_TAPS-1;
        int32_t sum=0;
        for(unsigned i=0;i<LIB_FIR_HALF;i++){
            sum+=((int32_t)f->fir_history[lo]+f->fir_history[hi])*coef[i];
            if(++lo==LIB_FIR_TAPS)lo=0;
            hi=hi?hi-1:LIB_FIR_TAPS-1;
        }
        sum+=(int32_t)f->fir_history[lo]*coef[LIB_FIR_HALF];
        int32_t pcm=(sum+(sum<0?-8192:8192))/16384;
        if(pcm<-32768)pcm=-32768;
        if(pcm>32767)pcm=32767;
        cb_samples[1-cb_bank][f->out++]=(int16_t)pcm;
    }
    lib_set(f->acc,acc);
}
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
        else if(f->kind==CB_COPY_REGION || f->kind==LIB_TAKE_RECALL){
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
    if(f->kind!=LIB_TAKE_RECALL && (src&8191u)==8191u){uint8_t ka[6]={0x7d,0x43,0x42,18,(uint8_t)(f->token&127),(uint8_t)(f->token>>7)};app_sysex(ka,6);}
    if(src<lib_get(f->first) || src>=lib_get(f->limit) || f->out>=f->frames)return;
    if(lib_filtering(f)){lib_fir_feed(f,src,(int16_t)value);return;}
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
    if(f->kind==LIB_TAKE_RECALL){
        if(!lib_recall_valid(f) || lib_recall_blocked()){lib_cancel();return;}
        struct track_clip *c=&track_clips[f->track];uint8_t *r=c->ref;
        uint32_t size=r[1]|(uint32_t)r[2]<<8|(uint32_t)(r[3]&127u)<<16;
        uint32_t crc=r[4]|(uint32_t)r[5]<<8|(uint32_t)r[6]<<16|(uint32_t)r[7]<<24;
        if(size!=direct.declared || crc!=~direct.crc || f->rate!=48000 ||
           f->too_long || !f->frames){direct_fail("Saved take changed");return;}
        if(track_free(f->track)<f->frames){direct_fail("Track RAM full");return;}
        if(f->n && f->out<f->frames)cb_samples[1-cb_bank][f->out++]=(int16_t)((int32_t)lib_get(f->sum)/(int32_t)f->n);
        while(f->out<f->frames){cb_samples[1-cb_bank][f->out]=f->out?cb_samples[1-cb_bank][f->out-1]:0;f->out++;}
        uint8_t ref[TAKE_REF_BYTES];memcpy(ref,r,sizeof ref);ref[3]&=127u;
        track_begin(f->track,f->frames);
        for(unsigned i=0;i<f->frames;i++)*track_at(f->track,i)=cb_samples[1-cb_bank][i];
        memcpy(c->ref,ref,sizeof ref);c->frames=f->frames;
        direct_end();direct.quiet=plat_ms()+250;lib_release();
        direct_status("Saved take recalled");cb_dirty=1;return;
    }
    if(!cb_loading || cb_token!=f->token){lib_cancel();return;}
    if(lib_playing()){direct_fail("Stop the Rhythm to browse packs");return;}
    if(!f->rate){direct_fail("Unsupported Rhythm WAV");return;}
    if(f->kind==CB_COPY_REGION){
        if(!lib_identity(f)){direct_fail("Rhythm view changed");return;}
        if(lib_get(f->crc)!=~direct.crc){direct_fail("Sample changed - SEQ back, reopen");return;}
        if(f->too_long){direct_fail("Shorten selection");return;}
        if(f->n && f->out<f->frames)cb_samples[1-cb_bank][f->out++]=(int16_t)((int32_t)lib_get(f->sum)/(int32_t)f->n);
    }
    if(lib_filtering(f)){
        uint32_t limit=lib_get(f->limit);
        for(unsigned i=0;i<LIB_FIR_HALF;i++)lib_fir_feed(f,limit+i,f->fir_last);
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
