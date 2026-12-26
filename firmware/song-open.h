/* song-open.h: one-step Open at the end of the Songs manual guide
 * (SM7, #1016; docs/SONG_OPEN.md).
 *
 * The manual guide (hub-song-browser.h) ends with the owner's own
 * selection confirmed: the reported pack and slot match and the saved
 * native file reads back with the same CRC. Before this, the player then
 * had to leave Songs and bring a Tracks 2-8 slot or the Kit to the front
 * before the deferred Buddy recall (hub-parts-file.h) would run. SEL Open
 * runs that same recall at once for the exact pack and project the guide
 * checked: rack, parts, kit layout, then the CRC-bound takes that follow
 * it (hub-library.h).
 *
 * It is not a new loader and not an applied-state proof. Open itself
 * sends nothing to the Rhythm (no Program Change, transport or write; the
 * guide's Load on Rhythm, at the end of this file, is the only Program
 * Change, after two owner SELs); the recall keeps
 * its own guards (stopped transport, bound pack/project, CRC, backup).
 * If no recall is waiting, the parts in RAM already belong to this
 * project (or are the player's own edits), and Open keeps them.
 *
 * With Buddy Play tracks chosen in 08blunt.mod, Open also finds the
 * presets and reads the opened project's CB Knobs file, as the first
 * PRESETS turn would (buddy-play-direct.h), instead of waiting for one.
 * Song opened then waits for those knobs. */

static struct { uint8_t pending, pack, project, diff, differs, parts, knobs, load, load_slot, load_same, load_base; uint32_t knobs_until, load_until, native; } so_open;   /* pending: 1 parts, 2 takes, 3 Buddy Play knobs; diff: the What differs view; differs: items an Open anyway accepted; parts 3: kept; load: SO_LOAD_* */

/* Leaving Songs, a context change or a new guide drops the open list
 * and any load request, so neither can arm the next guide's first SEL. */
/* Previous version (SM5 #1014, docs/SONG_OPEN.md): each project keeps two
 * Parts generations, and Open reads the newest. On a clean guide result EDIT
 * picks the older one instead (pick), and SEL asks once more before it
 * replaces the parts in RAM (armed). open: the recall in flight is for it,
 * so hpf_list_done reads the older generation with no fall back to the newest. */
static uint8_t so_prev_pick, so_prev_armed, so_prev_open;
static void so_open_forget(void){so_open.diff=0;so_open.load=0;so_prev_pick=so_prev_armed=0;}
/* Native sample references Inspect could not back with a sample file:
 * a slot with no file on the card (state 1), or one whose name is a
 * Parts/Knobs archive or other non-audio file (state 3). The Rhythm
 * plays nothing useful for either, so Open says so (#1016 missing
 * media). Bit set in out[16]; returns the count. */
static unsigned so_missing_refs(const struct song_native_deps *d,uint8_t out[16]){
    uint8_t refs[16];memcpy(refs,d->flips,sizeof refs);
    for(unsigned i=0;i<8;i++)if(d->base[i]<128)sps_add(refs,d->base[i]);
    unsigned n=0;memset(out,0,16);
    for(unsigned slot=0;slot<128;slot++){
        unsigned state=sps_has(refs,slot)?snd_pcm_state(d,slot):0;
        if(state==1 || state==3){sps_add(out,slot);n++;}
    }
    return n+!!d->unknown_flips;
}
/* Everything the guide's result screen shows must be a match: the native
 * CRC, every sample the project names present, and, when the optional
 * scan ran, every PCM, archive and take. */
static int so_guide_clean(struct song_native_deps *d,const struct sb_manual_guide *g){
    if(!d || !g || g->stage!=SG_MATCH || g->prior_scan_failed)return 0;
    uint8_t missing[16];
    if(so_missing_refs(d,missing))return 0;
    const struct song_pcm_scan *scan=sb_scan(d);
    if(!scan)return 1;
    if(scan->ok!=scan->total || scan->archive_ok!=scan->archive_total || d->take_error)return 0;
    const struct song_take_plan *t=sb_takes(d);
    return !t || (!t->bad && t->next==t->count && t->ok==t->count);
}
/* The live observation must still be the guide's target. */
static int so_guide_current(const struct song_native_deps *d,const struct sb_manual_guide *g){
    return sb_stopped() && !g->queued && g->reported_slot==d->project && direct.known_project &&
        direct.pack==d->pack && direct.project==d->project && !direct.parts_parked;
}
static int so_guide_can_open(struct song_native_deps *d,const struct sb_manual_guide *g){
    return so_guide_clean(d,g) && so_guide_current(d,g);
}
static unsigned so_diff_count(struct song_native_deps *d,const struct sb_manual_guide *g);
/* Buddy Play tracks are chosen but this project's knobs aren't loaded
 * (a project notice retires them): ask for the same preset find a track
 * choice starts, so the knob file is read without a PRESETS turn.
 * Returns 1 when Open should wait for it. */
static int so_open_knobs(void){
    if(!bp_live() || direct.bp_ready==2 || direct.bp_auto==3)return 0;
    if(!direct.bp_auto)direct.bp_auto=1;
    return 1;
}
#define SO_KNOBS_MS 10000u
static void so_open_knobs_wait(void){
    so_open.pending=3;so_open.knobs_until=plat_ms()+SO_KNOBS_MS;
    direct_status("Opening song - loading knobs");
}
/* SEL on a clean guide result, or on the What differs list (Open anyway,
 * Jason's choice 2026-12-25). Returns 1 when the press was taken. */
static int so_open_previous_from_guide(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g);
static int so_open_from_guide(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    if(so_prev_pick)return so_open_previous_from_guide(s,d,g);
    unsigned differs=0;
    if(!so_guide_clean(d,g)){
        differs=so_diff_count(d,g);
        if(!differs)return 0;
        if(!so_open.diff){so_open.diff=1;app_redraw();return 1;}   /* first SEL shows the list */
    }
    if(!so_guide_current(d,g)){direct_status("Project changed - inspect again");return 1;}
    if(direct.job!=DR_IDLE || direct.kit_pending || direct.wanted || hpf_busy() || ks_saving() || rs_busy()){
        g->busy=1;app_redraw();return 1;
    }
    unsigned pack=d->pack,project=d->project;
    struct hpf_state *f=hpf(0);
    const int waiting=f && (f->load_pending || (f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING));
    sb_context_changed();          /* leaves Songs; releases the guide's pages */
    so_open.diff=0;
    so_open.knobs=so_open_knobs();
    if(!waiting && !so_open.knobs){direct_status(differs?"Song open - parts kept, differs":"Song open - parts kept");return 1;}
    so_open.pack=(uint8_t)pack;so_open.project=(uint8_t)project;so_open.differs=(uint8_t)(differs>255?255:differs);
    so_open.native=direct_le32(d->native_crc);   /* the Rhythm project the guide read */
    if(!waiting){so_open.parts=3;so_open_knobs_wait();return 1;}
    so_open.pending=1;
    direct_status("Opening song");
    return 1;
}
/* SEL with Previous picked: only on a clean result (no Open anyway). The
 * first SEL says what will be lost, the second starts a fresh recall that
 * hpf_list_done points at the older generation. Knobs follow the verified
 * Parts bytes, never the order of their generation numbers. */
static int so_open_previous_from_guide(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    (void)s;
    if(!so_guide_clean(d,g))return 0;
    if(!so_guide_current(d,g)){direct_status("Project changed - inspect again");return 1;}
    struct hpf_state *f=hpf(0);
    if(direct.job!=DR_IDLE || direct.kit_pending || direct.wanted || hpf_busy() || ks_saving() || rs_busy() ||
       (f && f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING)){
        g->busy=1;app_redraw();return 1;
    }
    if(!so_prev_armed){
        so_prev_armed=1;
        direct_status(bp_live()?"Replace parts and recall knobs?":"Parts in RAM will be replaced");
        app_redraw();return 1;
    }
    unsigned pack=d->pack,project=d->project;
    so_open.native=direct_le32(d->native_crc);
    sb_context_changed();          /* leaves Songs; releases the guide's pages */
    f=hpf(1);
    if(!f){direct_status("Track RAM full - not opened");return 1;}
    f->phase=HPF_IDLE;f->load_pending=1;f->defer_notice=0;
    so_open.diff=0;so_open.knobs=0;so_open.differs=0;
    so_open.pack=(uint8_t)pack;so_open.project=(uint8_t)project;
    so_open.pending=1;so_prev_open=1;
    direct_status("Opening previous version");
    return 1;
}
/* hpf_list_done: the Open in flight wants the older generation. */
static int so_open_wants_previous(void){return so_open.pending==1 && so_prev_open;}
static void so_open_no_previous(int tied){
    so_open.pending=0;so_prev_open=0;
    direct_status(tied?"Saves not ordered - nothing changed":"No previous version - nothing changed");
}
/* hpf_poll: may the waiting recall start without a track in front? */
static int so_open_wants_recall(void){
    if(so_open.pending!=1)return 0;
    if(!direct.connected || !direct.known_project || direct.parts_parked ||
       direct.pack!=so_open.pack || direct.project!=so_open.project){
        so_open.pending=0;so_prev_open=0;direct_status("Project changed - song not opened");return 0;
    }
    return 1;
}
/* Takes the parts file named that are still waiting for their CRC-checked
 * read (hub-library.h), and takes whose read was refused. */
static unsigned so_takes_waiting(void){
    unsigned n=0;
    for(unsigned i=0;i<6;i++){const uint8_t *r=track_clips[i].ref;
        if(track_kind[i]==3 && r[0] && !track_clips[i].frames && (r[3]&TAKE_REF_PENDING))n++;}
    return n;
}
static unsigned so_takes_missing(void){
    unsigned n=0;
    for(unsigned i=0;i<6;i++){const uint8_t *r=track_clips[i].ref;
        if(track_kind[i]==3 && r[0] && !track_clips[i].frames && !(r[3]&TAKE_REF_PENDING))n++;}
    return n;
}
/* Called before Buddy Play exposes a recalled file. Only Previous requires
 * a positive match. Ordinary Open keeps its legacy and partial warnings. */
static int so_previous_knobs_match(void){
    if(!so_prev_open || so_open.pending!=3)return 1;
    const uint8_t *r=ks_pr.prec;
    return ks_same_project() && bp_ks.pack==so_open.pack && bp_ks.project==so_open.project &&
        ks_parts_id.valid && ks_parts_id.pack==so_open.pack && ks_parts_id.project==so_open.project &&
        ks_pr.pver==3 && r[0]==3 && ks_le32(r+4)==ks_parts_id.size &&
        ks_le32(r+8)==ks_parts_id.crc && ks_le32(r+12)==so_open.native &&
        direct.declared==52u+bp_ks.size+(bp_ks.size&1u)+2u*KS_FRAMES;
}
/* The final line, once the parts, every take and the knobs have been checked. */
static void so_open_finish(void){
    static char line[40];
    unsigned missing=so_takes_missing();
    if(so_prev_open && so_open.pending!=3 && hpf_knobs_listed && bp_live() && direct.bp_auto!=3){
        /* Even a warm session can still hold the newest revision. Force a
           new listing after the previous Parts and takes have finished. */
        bp_ks.loaded=2;direct.bp_ready=0;direct.bp_auto=1;
        so_open.knobs=1;
    }
    if(so_open.knobs && so_open.pending!=3){so_open_knobs_wait();return;}
    so_open.pending=0;
    if(so_prev_open){
        const int restored=so_open.knobs && direct.bp_ready==2 && ks_pr.state==2 &&
            !ks_pair_state(so_open.pack,so_open.project) && !ks_native_state(so_open.native);
        if(so_open.knobs && direct.bp_ready!=2){
            /* A delayed preset listing must not start a normal, unfiltered
               load after Previous has reported a partial recall. */
            if(direct.job==DR_PLAY_SETTINGS || direct.job==DR_PLAY_NAMES)direct_end();
            if(direct.bp_auto!=3)direct.bp_auto=0;
            bp_store_cancel_recall();
        }
        so_prev_open=0;so_open.differs=0;so_open.knobs=0;
        if(missing && hpf_knobs_listed && !restored)direct_status("Previous parts - check WAVs and knobs");
        else if(missing){panel_value(line,"Previous opened - ",missing,missing==1?" take needs WAV":" takes need WAV");direct_status(line);}
        else if(hpf_knobs_listed && !restored)direct_status("Previous parts - knobs not restored");
        else direct_status("Previous version opened");
        return;
    }
    /* Knobs and parts are one revision only when the knob file's v2
       record names the parts file just opened (#1014, Jason's choice). */
    const unsigned knobs_in=bp_live() && direct.bp_ready==2;
    const unsigned pair=so_open.parts==1 && knobs_in?ks_pair_state(so_open.pack,so_open.project):0;
    /* A paired, loaded knob file also names the Rhythm project it was saved
       with (v3): compare it with the one the guide read (#1014, Jason's choice). */
    const unsigned native=so_open.parts==1 && knobs_in && !pair && ks_pr.state==2?ks_native_state(so_open.native):0;
    if(so_open.knobs && direct.bp_ready!=2)direct_status("Song opened - knobs not loaded");
    else if(pair==3)direct_status("Song opened - knobs not verified");
    else if(so_open.parts==1 && !knobs_in && hpf_knobs_listed)direct_status("Song opened - knobs not checked");
    else if(pair==1)direct_status("Song opened - knobs from an earlier save");
    else if(pair==2)direct_status("Song opened - knobs not paired");
    else if(native==1)direct_status("Song opened - Rhythm project changed since save");
    else if(native==2)direct_status("Song opened - Rhythm project not verified");
    else if(missing){panel_value(line,"Song opened - ",missing,missing==1?" take needs WAV":" takes need WAV");direct_status(line);}
    else if(so_open.differs){panel_value(line,"Song opened - ",so_open.differs,so_open.differs==1?" item differs":" items differ");direct_status(line);}
    else if(so_open.parts==3)direct_status("Song open - parts kept");
    else direct_status(so_open.parts==2?"Song opened - no Buddy parts":so_open.parts?"Song opened":"Song opened - no parts");
    so_open.differs=0;so_open.knobs=0;
}
/* The parts file was read (or there was none). Song opened waits for
 * the takes it names to pass their own size and CRC check (#1016: an
 * early cue was reported from the SM8 rehearsal). */
static void so_open_loaded(unsigned parts){
    if(so_open.pending!=1)return;
    so_open.parts=(uint8_t)parts;
    if(so_takes_waiting()){so_open.pending=2;direct_status("Opening song - checking takes");return;}
    so_open_finish();
}
/* Each frame from hpf_poll: once no recall is waiting the Open is over;
 * after the parts, once no take is waiting. */
static void so_open_poll(void){
    if(!so_open.pending)return;
    if(so_open.pending==3){
        if(!direct.connected || !direct.known_project || direct.pack!=so_open.pack || direct.project!=so_open.project){
            so_prev_open=0;so_open.pending=0;so_open.differs=0;so_open.knobs=0;direct_status("Project changed - song not opened");return;
        }
        /* Done when the knobs are in, or when Buddy Play can't load them:
           tracks deselected, or no answer in time (its own status stays). */
        if(direct.bp_ready==2 || !bp_live() || (int32_t)(plat_ms()-so_open.knobs_until)>=0)so_open_finish();
        return;
    }
    if(so_open.pending==2){
        if(!direct.connected || !direct.known_project || direct.pack!=so_open.pack || direct.project!=so_open.project){
            so_prev_open=0;so_open.pending=0;so_open.differs=0;return;   /* the take recall reports its own cancel */
        }
        if(!so_takes_waiting())so_open_finish();
        return;
    }
    struct hpf_state *f=hpf(0);
    if(f && (f->load_pending || (f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING)))return;
    so_open.pending=0;so_open.differs=0;so_open.knobs=0;so_prev_open=0;
}
/* ---- What differs (slice 2) ----
 * A guide result that isn't clean lists what didn't match, from the
 * guide's own second pass: a changed saved project, a changed sample or
 * archive name list, each native PCM or Parts/Knobs archive slot whose
 * bytes differ, and takes that differ or weren't checked. Nothing is
 * repaired here: the fix is the owner's (restore the file from a backup,
 * then inspect again). SEL on the list is Open anyway: the same recall,
 * whose own checks still leave a changed take empty, and a status that
 * says how many items differed. */
static int so_guide_result(const struct sb_manual_guide *g){
    return g && (g->stage==SG_MATCH || g->stage==SG_CHANGED || g->stage==SG_NAMES_CHANGED);
}
/* Item i of what differs into out (32 bytes); returns the item count. */
static void so_copy(char *out,const char *text){while((*out++=*text++)!=0){}}
static unsigned so_diff_item(struct song_native_deps *d,const struct sb_manual_guide *g,unsigned want,char *out){
    unsigned n=0;
    out[0]=0;
    if(g->stage==SG_CHANGED){if(want==n)so_copy(out,"Saved project file changed");return 1;}
    if(g->stage==SG_NAMES_CHANGED){if(want==n)so_copy(out,"Sample / archive names changed");return 1;}
    uint8_t missing[16];
    so_missing_refs(d,missing);
    for(unsigned slot=0;slot<128;slot++)if(sps_has(missing,slot)){
        if(want==n)panel_value(out,"PCM ",slot,snd_pcm_state(d,slot)==1?" missing":" not audio");
        n++;
    }
    if(d->unknown_flips){if(want==n)so_copy(out,"Unknown sample references");n++;}
    const struct song_pcm_scan *scan=sb_scan(d);
    if(!scan){
        if(g->prior_scan_failed){
            for(unsigned slot=0;slot<128;slot++)if(sps_has(g->prior_scan_bad,slot) && !sps_has(missing,slot)){
                if(want==n)panel_value(out,sps_has(g->prior_scan_archives,slot)?"Archive slot ":"PCM ",slot," check failed");
                n++;
            }
            /* No failed slot may be known if the scan could not finish.
               Existing missing-reference items already describe skipped files. */
            if(!n){if(want==n)so_copy(out,"Media checks incomplete");n++;}
        }
        return n;
    }
    for(unsigned slot=0;slot<128;slot++)if(sps_has(scan->bad,slot)){
        if(want==n)panel_value(out,sps_has(scan->archives,slot)?"Archive slot ":"PCM ",slot," changed");
        n++;
    }
    const struct song_take_plan *t=sb_takes(d);
    if(d->take_error || (t && (t->bad || t->next!=t->count))){
        if(want==n)so_copy(out,"Take references unchecked");
        n++;
    }else if(t && t->ok!=t->count){
        if(want==n)panel_value(out,"Takes differ: ",t->count-t->ok,"");
        n++;
    }
    return n;
}
static unsigned so_diff_count(struct song_native_deps *d,const struct sb_manual_guide *g){
    char scratch[32];
    return so_guide_result(g) && !so_guide_clean(d,g)?so_diff_item(d,g,255,scratch):0;
}
/* EDIT on a result with differences toggles the list. */
static int so_diff_input(struct song_native_deps *d,const struct sb_manual_guide *g,uint32_t push){
    if((push&(1u<<B_EDIT)) && g && g->stage==SG_MATCH && so_guide_clean(d,(struct sb_manual_guide *)g)){
        so_prev_pick=!so_prev_pick;so_prev_armed=0;app_redraw();return 1;   /* Previous version */
    }
    if(!(push&(1u<<B_EDIT)) || !so_diff_count(d,g))return 0;
    so_open.diff=!so_open.diff;app_redraw();return 1;
}
/* The guide's result rows, replaced while the list is open. */
static int so_diff_draw(struct song_native_deps *d,const struct sb_manual_guide *g){
    unsigned count=so_diff_count(d,g);
    if(!count){so_open.diff=0;return 0;}
    if(!so_open.diff)return 0;
    for(unsigned i=0;i<5;i++){
        char line[32];const char *msg=line;uint16_t ink=P_WARN;
        line[0]=0;
        if(i<4 && (i<count))so_diff_item(d,g,i,line);
        else if(i==4 && count>4)panel_value(line,"+",count-4," more");
        else if(count<=4 && i==count){
            uint8_t missing[16];
            msg=so_missing_refs(d,missing)?"Put the sample back, re-inspect":"Restore from backup, re-inspect";ink=P_TEXT;
        }
        cv_begin(240,24,C_BLACK);
        if(msg[0])cv_text(12,3,&FONT_XS,msg,ink);
        cv_blit(0,88+i*24);
    }
    if(so_guide_current(d,g))song_list_footer("EDIT Back","SEL Open anyway",P_WARN);
    else song_list_footer("EDIT Back","Open blocked",P_WARN);
    return 1;
}
/* The result screen's footer: Open, the list, or blocked. */
static void so_guide_footer(const struct sb_state *s,struct song_native_deps *d,const struct sb_manual_guide *g,const char *left){
    if(s->phase==SB_READY && so_guide_can_open(d,g))
        song_list_footer(so_prev_pick?"EDIT Newest":left,so_prev_pick?(so_prev_armed?"SEL Replace parts":"SEL Open previous"):"SEL Open",so_prev_pick?P_WARN:P_MINT);
    else if(s->phase==SB_READY && so_diff_count(d,g))song_list_footer(left,"SEL What differs",P_WARN);
    else song_list_footer(left,"Open blocked",P_WARN);
}
/* ---- Load the saved project on the Rhythm (#1016 native restore) ----
 * Jason chose (2026-12-25) that Open brings back the Rhythm's own
 * project too. The stock Rhythm loads a saved project when it receives a
 * Program Change on channel 16: 0-63 loads that slot at once, 64-127
 * queues it (Novation's Circuit Rhythm programmer's reference v5.2;
 * needs Program Change Rx, Setup pad 29, on by default). The Program
 * Change names only a slot, never a pack, and there is no stock MIDI
 * pack select: the pack is the owner's.
 *
 * On the guide's project step SEL arms the load and warns that unsaved
 * Rhythm edits are lost (a load discards them, as any project change on
 * the Rhythm does). A second SEL:
 *  1. waits (briefly) for a Buddy Grid AF 67 value as the baseline;
 *  2. asks the Rhythm for its settings, and sends nothing unless that
 *     fresh reply names the guide's pack (the owner may have changed
 *     packs on the Rhythm since the pack step, unseen: Pacdot's review);
 *  3. sends the instant Program Change for the song's slot at once.
 * The request itself proves nothing. On the Renode 7474 (2026-12-25)
 * the load count moved for every Program Change, also for loads the
 * Rhythm rejected, while the stock slot word moved only when a load
 * succeeded, and the Rhythm sent no Program Change back. So the only
 * proof is an AF 67 value that changed from the baseline and names the
 * song's slot. Then the guide goes on as if the owner had confirmed: the
 * saved file is re-read and checked, and the result offers SEL Open.
 * A reload of the slot the baseline already named can't be told from a
 * rejected request, so it is never confirmed here: the owner checks the
 * Rhythm and presses SEL Confirm. Without Buddy Grid nothing confirms.
 * Nothing is written. */
enum { SO_LOAD_ARMED=1, SO_LOAD_BASELINE, SO_LOAD_PACK, SO_LOAD_SENT };
#define SO_LOAD_BASELINE_MS 1500u   /* Buddy Grid repeats AF 67 about once a second */
#define SO_LOAD_PROOF_MS 3000u
static int so_load_step(const struct sb_state *s,const struct sb_manual_guide *g){
    return s && g && g->stage==SG_PROJECT &&
        (s->phase==SB_READY || (so_open.load==SO_LOAD_PACK && (s->phase==SB_WAIT || s->phase==SB_READING)));
}
static unsigned so_guide_seen(const struct sb_manual_guide *g){return g->reported_slot|(g->queued?128u:0u);}
/* Step 2: the Rhythm's settings, through the guide's own read. */
static void so_load_check_pack(struct sb_state *s){
    so_open.load=SO_LOAD_PACK;
    s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();
}
/* SEL on the project step while the owner hasn't selected the target. */
static int so_load_input(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,uint32_t push){
    if(!(push&(1u<<B_SEL)) || !so_load_step(s,g))return 0;
    if(so_open.load>=SO_LOAD_BASELINE)return 1;                    /* already on its way */
    if(!so_open.load && g->reported_slot==d->project && !g->queued)return 0;   /* SEL Confirm */
    if(d->project>=64 || g->queued){direct_status("Wait for the queued project");return 1;}
    if(!sb_stopped()){direct_status("Stop the Rhythm first");return 1;}
    if(direct.job!=DR_IDLE || direct.kit_pending || direct.wanted || hpf_busy() || ks_saving() || rs_busy()){
        g->busy=1;app_redraw();return 1;
    }
    g->busy=0;
    if(!so_open.load){   /* remember what the guide showed: any new notice drops the arm */
        so_open.load=SO_LOAD_ARMED;so_open.load_slot=(uint8_t)so_guide_seen(g);
        app_redraw();return 1;
    }
    direct_status("Loading project on Rhythm");
    if(direct.beacon){so_load_check_pack(s);sb_poll();return 1;}
    so_open.load=SO_LOAD_BASELINE;so_open.load_until=plat_ms()+SO_LOAD_BASELINE_MS;
    app_redraw();return 1;
}
/* Step 3, from the guide's settings reply (sb_guide_settings_done).
 * Returns 1 when the reply was this load's. */
static int so_load_settings(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g,unsigned pack){
    if(so_open.load!=SO_LOAD_PACK || g->stage!=SG_PROJECT)return 0;
    sb_end_read();s->phase=SB_READY;app_redraw();
    if(pack!=d->pack || g->queued || so_guide_seen(g)!=so_open.load_slot || !direct.connected || !sb_stopped() ||
       !plat_midi_out_room(TO_USB)){
        so_open.load=0;direct_status(pack!=d->pack?"Pack changed - nothing loaded":"Not loaded - SEL to retry");
        return 1;
    }
    so_open.load_base=direct.beacon;
    so_open.load_same=!direct.beacon || (direct.beacon&63u)==d->project;   /* nothing to tell it by */
    plat_midi_send(0x0cu|(0xcfu<<8)|((unsigned)d->project<<16),TO_USB);
    so_open.load=SO_LOAD_SENT;so_open.load_until=plat_ms()+SO_LOAD_PROOF_MS;
    return 1;
}
/* Each frame from sb_poll. */
static void so_load_poll(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    if(!so_open.load)return;
    if(!so_load_step(s,g) || !direct.connected){so_open.load=0;return;}
    if(so_open.load==SO_LOAD_ARMED){
        /* A new project notice meanwhile (the owner loading it by hand,
           or anything else) drops the arm: the warning was about the
           state shown then. On the target, SEL is SEL Confirm, no reload. */
        if(so_guide_seen(g)!=so_open.load_slot){so_open.load=0;app_redraw();}
        return;
    }
    const int late=(int32_t)(plat_ms()-so_open.load_until)>=0;
    if(so_open.load==SO_LOAD_BASELINE){
        if(direct.beacon || late)so_load_check_pack(s);
        return;
    }
    if(so_open.load!=SO_LOAD_SENT)return;
    const int proven=direct.beacon && direct.beacon!=so_open.load_base && (direct.beacon&63u)==d->project;
    if(proven && g->reported_slot==d->project && !g->queued && direct.known_project && direct.project==d->project){
        if(so_open.load_same){so_open.load=0;direct_status("Reload sent - check Rhythm, SEL");app_redraw();return;}   /* SEL Confirm */
        if(direct.job!=DR_IDLE || direct.kit_pending || hpf_busy() || ks_saving() || rs_busy()){
            /* Another read is finishing: wait, or leave SEL Confirm. */
            if(late){so_open.load=0;direct_status("Project loaded - SEL Confirm");app_redraw();}
            return;
        }
        so_open.load=0;
        direct_status("Project loaded on Rhythm");
        g->stage=SG_RECHECK;s->phase=SB_WAIT;s->wait_at=(uint16_t)plat_ms();app_redraw();
        return;
    }
    if(late){so_open.load=0;direct_status("No load seen - Program Change Rx?");app_redraw();}
}
/* The project step's guidance while a load is armed or on its way:
 * returns the second line, or 0 for the guide's own. */
static const char *so_load_line(uint16_t *ink){
    if(so_open.load==SO_LOAD_ARMED){*ink=P_WARN;return "Unsaved Rhythm edits lost: SEL";}
    if(so_open.load){*ink=P_TEXT;return "Loading on Rhythm...";}
    return 0;
}
static const char *so_load_footer(const struct song_native_deps *d,const struct sb_manual_guide *g){
    if(so_open.load==SO_LOAD_ARMED)return "SEL Load now";
    if(so_open.load)return "Loading";
    return d->project<64 && !g->queued?"SEL Load on Rhythm":0;
}
