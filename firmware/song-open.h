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

static struct { uint8_t pending, pack, project, diff, differs, parts, knobs, load, load_slot; uint32_t knobs_until, load_until; } so_open;   /* pending: 1 parts, 2 takes, 3 Buddy Play knobs; diff: the What differs view; differs: items an Open anyway accepted; parts 3: kept; load: SO_LOAD_* */

/* Leaving Songs, a context change or a new guide drops the open list
 * and any load request, so neither can arm the next guide's first SEL. */
static void so_open_forget(void){so_open.diff=0;so_open.load=0;}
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
    if(!d || !g || g->stage!=SG_MATCH)return 0;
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
static int so_open_from_guide(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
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
    if(!waiting){so_open.parts=3;so_open_knobs_wait();return 1;}
    so_open.pending=1;
    direct_status("Opening song");
    return 1;
}
/* hpf_poll: may the waiting recall start without a track in front? */
static int so_open_wants_recall(void){
    if(so_open.pending!=1)return 0;
    if(!direct.connected || !direct.known_project || direct.parts_parked ||
       direct.pack!=so_open.pack || direct.project!=so_open.project){
        so_open.pending=0;direct_status("Project changed - song not opened");return 0;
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
/* The final line, once the parts, every take and the knobs have been checked. */
static void so_open_finish(void){
    static char line[32];
    unsigned missing=so_takes_missing();
    if(so_open.knobs && so_open.pending!=3){so_open_knobs_wait();return;}
    so_open.pending=0;
    if(so_open.knobs && direct.bp_ready!=2)direct_status("Song opened - knobs not loaded");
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
            so_open.pending=0;so_open.differs=0;so_open.knobs=0;direct_status("Project changed - song not opened");return;
        }
        /* Done when the knobs are in, or when Buddy Play can't load them:
           tracks deselected, or no answer in time (its own status stays). */
        if(direct.bp_ready==2 || !bp_live() || (int32_t)(plat_ms()-so_open.knobs_until)>=0)so_open_finish();
        return;
    }
    if(so_open.pending==2){
        if(!direct.connected || !direct.known_project || direct.pack!=so_open.pack || direct.project!=so_open.project){
            so_open.pending=0;so_open.differs=0;return;   /* the take recall reports its own cancel */
        }
        if(!so_takes_waiting())so_open_finish();
        return;
    }
    struct hpf_state *f=hpf(0);
    if(f && (f->load_pending || (f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING)))return;
    so_open.pending=0;so_open.differs=0;so_open.knobs=0;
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
    if(!scan)return n;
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
    if(s->phase==SB_READY && so_guide_can_open(d,g))song_list_footer(left,"SEL Open",P_MINT);
    else if(s->phase==SB_READY && so_diff_count(d,g))song_list_footer(left,"SEL What differs",P_WARN);
    else song_list_footer(left,"Open blocked",P_WARN);
}
/* ---- Load the saved project on the Rhythm (#1016 native restore) ----
 * Jason chose (2026-12-25) that Open brings back the Rhythm's own
 * project too. The stock Rhythm loads a saved project when it receives a
 * Program Change on channel 16: 0-63 loads that slot at once, 64-127
 * queues it (Novation's Circuit Rhythm programmer's reference v5.2;
 * needs Program Change Rx, Setup pad 29, on by default). The pack is
 * still the owner's: there is no stock MIDI pack select.
 *
 * On the guide's project step SEL arms the load and warns that unsaved
 * Rhythm edits are lost (a load discards them, as any project change on
 * the Rhythm does); a second SEL sends the instant Program Change for
 * the song's slot. The request itself proves nothing. The load counts
 * only when the Rhythm says so: a Buddy Grid AF 67 value whose load
 * count moved from the baseline seen before the send (whatever slot it
 * carries; see so_load_key), or a low Program Change from the Rhythm. So the send waits (briefly) for a baseline
 * beacon first. Then the guide goes on as if the owner had confirmed:
 * the saved file is re-read and checked, and the result offers SEL Open.
 * Nothing is written. */
enum { SO_LOAD_ARMED=1, SO_LOAD_BASELINE, SO_LOAD_SENT };
#define SO_LOAD_BASELINE_MS 1500u   /* Buddy Grid repeats AF 67 about once a second */
#define SO_LOAD_PROOF_MS 3000u
static int so_load_step(const struct sb_state *s,const struct sb_manual_guide *g){
    return s && g && s->phase==SB_READY && g->stage==SG_PROJECT;
}
static int so_load_send(unsigned slot){
    if(!plat_midi_out_room(TO_USB))return 0;
    plat_midi_send(0x0cu|(0xcfu<<8)|((slot&63u)<<16),TO_USB);
    so_open.load=SO_LOAD_SENT;so_open.load_slot=(uint8_t)(slot&63u);so_open.load_until=plat_ms()+SO_LOAD_PROOF_MS;
    direct_status("Loading project on Rhythm");app_redraw();
    return 1;
}
/* A Buddy Grid AF 67 edge (its load count moved from the baseline)
 * while our Program Change is out is that load. On the Renode 7474 the
 * load count moved for every Program Change but the stock slot word
 * moved only for some loads (chips thread, 2026-12-25), so the slot the
 * beacon carries is not trusted here: the load is the slot we asked
 * for. A first beacon (no baseline) proves nothing. */
static unsigned so_load_key(unsigned key,unsigned first_beacon){
    return so_open.load==SO_LOAD_SENT && !first_beacon?so_open.load_slot:key;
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
    if(!so_open.load){so_open.load=SO_LOAD_ARMED;app_redraw();return 1;}
    g->reported_slot=255;
    so_open.load=SO_LOAD_BASELINE;so_open.load_until=plat_ms()+SO_LOAD_BASELINE_MS;
    if(direct.beacon)so_load_send(d->project);
    else direct_status("Loading project on Rhythm");
    return 1;
}
/* Each frame from sb_poll. */
static void so_load_poll(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    if(!so_open.load)return;
    if(!so_load_step(s,g) || !direct.connected){so_open.load=0;return;}
    if(so_open.load==SO_LOAD_ARMED){
        /* The owner loaded it by hand meanwhile: SEL Confirm, no reload. */
        if(g->reported_slot==d->project && !g->queued){so_open.load=0;app_redraw();}
        return;
    }
    const int late=(int32_t)(plat_ms()-so_open.load_until)>=0;
    if(so_open.load==SO_LOAD_BASELINE){
        /* No beacon (Buddy Grid not open): send anyway; only a low
           Program Change back from the Rhythm can then confirm it. */
        if(direct.beacon || late)so_load_send(d->project);
        return;
    }
    if(so_open.load!=SO_LOAD_SENT)return;
    if(g->reported_slot==d->project && !g->queued && direct.known_project && direct.project==d->project){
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
