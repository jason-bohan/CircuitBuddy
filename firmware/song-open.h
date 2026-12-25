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
 * It is not a new loader and not an applied-state proof. Nothing is sent
 * to the Rhythm (no Program Change, transport or write); the recall keeps
 * its own guards (stopped transport, bound pack/project, CRC, backup).
 * If no recall is waiting, the parts in RAM already belong to this
 * project (or are the player's own edits), and Open keeps them. */

static struct { uint8_t pending, pack, project; } so_open;

/* Everything the guide's result screen shows must be a match: the native
 * CRC and, when the optional scan ran, every PCM, archive and take. */
static int so_guide_clean(struct song_native_deps *d,const struct sb_manual_guide *g){
    if(!d || !g || g->stage!=SG_MATCH)return 0;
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
/* SEL on a clean guide result. Returns 1 when the press was taken. */
static int so_open_from_guide(struct sb_state *s,struct song_native_deps *d,struct sb_manual_guide *g){
    if(!so_guide_clean(d,g))return 0;
    if(!so_guide_current(d,g)){direct_status("Project changed - inspect again");return 1;}
    if(direct.job!=DR_IDLE || direct.kit_pending || direct.wanted || hpf_busy() || ks_saving() || rs_busy()){
        g->busy=1;app_redraw();return 1;
    }
    unsigned pack=d->pack,project=d->project;
    struct hpf_state *f=hpf(0);
    const int waiting=f && (f->load_pending || (f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING));
    sb_context_changed();          /* leaves Songs; releases the guide's pages */
    if(!waiting){direct_status("Song open - parts kept");return 1;}
    so_open.pending=1;so_open.pack=(uint8_t)pack;so_open.project=(uint8_t)project;
    direct_status("Opening song");
    return 1;
}
/* hpf_poll: may the waiting recall start without a track in front? */
static int so_open_wants_recall(void){
    if(!so_open.pending)return 0;
    if(!direct.connected || !direct.known_project || direct.parts_parked ||
       direct.pack!=so_open.pack || direct.project!=so_open.project){
        so_open.pending=0;direct_status("Project changed - song not opened");return 0;
    }
    return 1;
}
/* The recall's own result. Its failures keep their own message. */
static void so_open_loaded(unsigned parts){
    if(!so_open.pending)return;
    so_open.pending=0;
    direct_status(parts==2?"Song opened - no Buddy parts":parts?"Song opened":"Song opened - no parts");
}
/* Each frame from hpf_poll: once no recall is waiting the Open is over. */
static void so_open_poll(void){
    if(!so_open.pending)return;
    struct hpf_state *f=hpf(0);
    if(f && (f->load_pending || (f->phase>=HPF_LOAD_SETTINGS && f->phase<=HPF_READING)))return;
    so_open.pending=0;
}
