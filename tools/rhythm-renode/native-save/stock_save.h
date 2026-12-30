/* Renode bench ONLY. Stock 5706 / 7474 stopped same-slot SD save.
 * No file creation of our own. The two taps enter the stock UI dispatcher,
 * leaving admission, save lock and serialization to the original firmware.
 * Completion requires its exact project write and later successful f_sync.
 * CRC describes bytes offered to FatFs. Require independent USB readback. */
#define SS_BYTES 0x29484u
enum { SS_PHASE, SS_PACK, SS_SLOT, SS_STORE, SS_FIL, SS_CRC, SS_TIME, SS_ERROR };
enum { SS_IDLE, SS_AWAIT, SS_WRITING, SS_WROTE, SS_SYNCED, SS_FAILED, SS_EXPIRED };

/* In paired 5706 boots, Shift+Save toggles bit 0 of project field 2
 * (stock guard at 0804ed98). An unreadable observer also has bit 0 set. */
static uint32_t ss_permission(uint32_t flags, uint32_t project)
{
    if (flags == 0xffffffffu || !(flags & 8) || project == 0xffffffffu) return 1;
    return (project & 1) ? 2 : 0;
}

static uint32_t ss_observe(uint32_t obj, unsigned i)
{
    uint32_t p = link(obj, 12 + 4 * ((link(obj, 4) >> i) & 1u));
    if (p < SRAM_START || p > SRAM_END - 4 - i*4 || (p & 3)) return 0xffffffffu;
    return link(p, 4*i);
}

/* Same transport route as enginepack.c pk_transport(), including at boot. */
static uint32_t ss_stopped(uint32_t ctrl)
{
    uint32_t p = link(ctrl, 0x60);
    if (link(p, 0) != 0x08067cacu) return 0;
    p = link(p, 12);
    if (link(p, 0) != 0x08069030u) return 0;
    p = link(p, 4);
    if (link(p, 0) != 0x08066b80u) return 0;
    p = link(p, 8);
    return link(p, 0) == TRANSPORT_VT && !(link(p, 16) & 255);
}

static uint32_t ss_word(const volatile uint8_t *p)
{
    return p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}

/* enginepack.c ep_cfgpath: the stock pack's backing volume and root.
 * Refuse the internal NOR root before touching the stock controls. */
static uint32_t ss_sd_root(uint32_t active)
{
    uint32_t root = link(active, 0x3c);
    if (root < SRAM_START || root > SRAM_END - 15 || active > SRAM_END - 64) return 0;
    const volatile uint8_t *p = (const volatile uint8_t *)(root + 5);
    return ss_word(p) == 0x522f3a31u && ss_word(p+4) == 0x68747968u && p[8] == 'm' && !p[9];
}

static uint32_t ss_store(uint32_t pack, uint32_t slot)
{
    uint32_t p = link(link(link(link(DISP_PTR, 0), 0), 0x38), 0) - 4;
    uint32_t store = link(p, 0x14), active = link(0x20006e24u, 0);
    if (pack < 1 || pack > 31 || slot > 63 || (link(active, 0) & 255) != pack || !ss_sd_root(active) ||
        link(p, 0) != 0x08066f64u || (ss_observe(link(p, 0x44), 11) & 255) != slot ||
        link(store, SS_BYTES) != store || link(store, 0) != 0x45535552u ||
        link(store, 4) != SS_BYTES || link(store, 8) != 1) return 0;
    return store;
}

static uint32_t ss_check(uint32_t pack, uint32_t slot, unsigned armed)
{
    struct state *s = region();
    uint32_t ctrl = link(link(BTN_CELL, 4), 0), grid = link(ctrl, 0x3c), save = link(ctrl, 0x48);
    if (!s || link(BTN_CELL, 0) != BTN_LAMBDA || link(ctrl, 0) != CTRL_VT ||
        link(grid, 0) != GRID_VT || link(ctrl, 0x7c) != grid ||
        link(save, 0) != 0x08067b94u || s->mode || s->shift || s->tok ||
        fs_state() != 1 || !ss_stopped(ctrl)) return 3;
    if (!ss_store(pack, slot)) return 6;
    /* Mirror the guarded SAVE branch at 0804ed7a. Reject an already armed
     * SAVE, Shift, project operation, changed slot or unavailable action. */
    if ((ss_observe(link(save, 12), 0) & 255) != armed) return armed ? 4 : 3;
    if ((ss_observe(link(save, 0x1c), 0) & 255) ||
        (ss_observe(link(save, 0x14), 1) & 255)) return 3;
    if ((ss_observe(link(save, 0x18), 11) & 255) != slot) return 6;
    uint32_t flags = ss_observe(link(save, 0x24), 0);
    return ss_permission(flags, ss_observe(link(save, 0x18), 2));
}

/* Stock 5706 sets this byte at 0803fe7a and clears it at 0803fe94
 * after END restores the borrowed project RAM. A valid RUSE header
 * alone cannot prove that the file service has released the store. */
static uint32_t ss_file_busy(void)
{
    return link(0x20006de8u, 0) & 255;
}

static uint32_t stock_validate(uint32_t pack, uint32_t slot)
{
    struct state *s = region();
    if (!s || s->stock_save[SS_PHASE] != SS_IDLE || ss_file_busy()) return 3;
    return ss_check(pack, slot, 0);
}

static void ss_tap(uint32_t ctx)
{
    STOCK_BUTTON(ctx, 25, 1, ctx);
    STOCK_BUTTON(ctx, 25, 0, ctx);
}

static uint32_t stock_start(uint32_t pack, uint32_t slot)
{
    uint32_t error = stock_validate(pack, slot);
    if (error) return error;
    volatile uint32_t *q = region()->stock_save;
    if (q[SS_PHASE] != SS_IDLE) return 3;
    uint32_t ctx = link(BTN_CELL, 4), store = ss_store(pack, slot);
    if (!store) return 6;
    ss_tap(ctx);
    error = ss_file_busy() ? 3 : ss_check(pack, slot, 1);
    if (error || link(BTN_CELL, 4) != ctx || ss_store(pack, slot) != store) {
        /* The first tap may have armed SAVE. Never tap again to clean up. */
        q[SS_PHASE] = SS_EXPIRED;
        return error ? error : 6;
    }
    q[SS_PACK] = pack;
    q[SS_SLOT] = slot;
    q[SS_STORE] = store;
    q[SS_CRC] = q[SS_ERROR] = 0;
    q[SS_TIME] = NS_TICK();
    q[SS_PHASE] = SS_AWAIT;
    ss_tap(ctx);
    return 255;
}

/* Stock may reuse an already open FIL. Match the live object and retained
 * path: 1:/Rhythm/<active pack>/Sessions/NN_<name>.ncs. No string pool. */
static uint32_t ss_target(uint32_t fil, uint32_t slot)
{
    uint32_t f = link(0x20003750u, 0), pack = link(0x20006e24u, 0);
    if (link(f, 0) != 0x080685b0u || f > SRAM_END-140 || link(f, 4) != fil ||
        !(link(f, 12) & 255) || pack < SRAM_START || pack > SRAM_END-33) return 0;
    const volatile uint8_t *p = (const volatile uint8_t *)(f+13), *name = (const volatile uint8_t *)(pack+1);
    if (ss_word(p) != 0x522f3a31u || ss_word(p+4) != 0x68747968u || p[8] != 'm' || p[9] != '/') return 0;
    unsigned n = 0;
    while (n < 32 && name[n] && name[n] == p[10+n]) n++;
    if (!n || n == 32 || name[n]) return 0;
    p += 10+n;
    if (ss_word(p) != 0x7365532fu || ss_word(p+4) != 0x6e6f6973u || p[8] != 's' || p[9] != '/' ||
        p[10] != '0'+slot/10 || p[11] != '0'+slot%10 || p[12] != '_') return 0;
    for (unsigned i = 13; i < 72; ++i) {
        if (!p[i]) return i >= 18 && ss_word(p+i-4) == 0x73636e2eu;
        if (p[i] == '/') return 0;
    }
    return 0;
}

static uint32_t ss_current(volatile uint32_t *q)
{
    uint32_t ctrl = link(link(BTN_CELL, 4), 0);
    return !ss_file_busy() && link(ctrl, 0) == CTRL_VT && ss_stopped(ctrl) &&
           ss_store(q[SS_PACK], q[SS_SLOT]) == q[SS_STORE];
}

uint32_t hook_save_write(uint32_t fil, uint32_t buf, uint32_t n, uint32_t *written)
{
    struct state *s = region();
    volatile uint32_t *q = s ? s->stock_save : 0;
    int match = q && q[SS_PHASE] == SS_AWAIT && buf == q[SS_STORE] && n == SS_BYTES;
    /* A second write invalidates the observed CRC even if a later sync
     * succeeds. Forward all stock I/O but withhold completion authority. */
    if (q && q[SS_PHASE] >= SS_WRITING && q[SS_PHASE] <= SS_SYNCED &&
        fil == q[SS_FIL]) q[SS_ERROR] = 6;
    if (match) {
        q[SS_PHASE] = SS_WRITING;
        q[SS_FIL] = fil;
        if (link(fil, 0x14) || !ss_target(fil, q[SS_SLOT]) ||
            !ss_current(q)) q[SS_ERROR] = 6;
        uint32_t crc = 0xffffffffu;
        const volatile uint8_t *src = (const volatile uint8_t *)buf;
        for (uint32_t i = 0; i < n; i++) {
            crc ^= src[i];
            for (unsigned j = 0; j < 8; j++) crc = (crc>>1) ^ (0xedb88320u & (0u-(crc&1)));
        }
        q[SS_CRC] = ~crc;
    }
    uint32_t result = ((f_read_fn)0x080220fdu)(fil, buf, n, written);
    if (match && q[SS_PHASE] == SS_WRITING) {
        if (result || *written != n) q[SS_ERROR] = 5;
        q[SS_PHASE] = q[SS_ERROR] ? SS_FAILED : SS_WROTE;
    }
    return result;
}

uint32_t hook_save_sync(uint32_t fil)
{
    uint32_t result = ((f_obj_fn)0x080222bdu)(fil);
    struct state *s = region();
    volatile uint32_t *q = s ? s->stock_save : 0;
    if (q && (q[SS_PHASE] == SS_WROTE || q[SS_PHASE] == SS_SYNCED) && fil == q[SS_FIL]) {
        if (result) q[SS_ERROR] = 5;
        else if (!ss_target(fil, q[SS_SLOT]) || !ss_current(q)) q[SS_ERROR] = 6;
        q[SS_PHASE] = q[SS_ERROR] ? SS_FAILED : SS_SYNCED;
    }
    return result;
}

static uint32_t stock_poll(void)
{
    struct state *s = region();
    volatile uint32_t *q = s->stock_save;
    uint32_t phase = q[SS_PHASE];
    if (phase == SS_IDLE) return 1;
    if (!ss_current(q)) q[SS_ERROR] = 6;
    if (phase == SS_EXPIRED || (uint32_t)(NS_TICK() - q[SS_TIME]) >= 5000) {
        /* Unknown outcome after dispatch. Quarantine until a new guest boot
         * so that no late write can be attributed to a second request. */
        q[SS_PHASE] = SS_EXPIRED;
        return 5;
    }
    if (s->tok || (phase != SS_SYNCED && phase != SS_FAILED)) return 255;
    /* A failed write can leave outstanding stock work just like a timeout. */
    q[SS_PHASE] = q[SS_ERROR] ? SS_EXPIRED : SS_IDLE;
    return q[SS_ERROR];
}

static uint32_t stock_crc(void)
{
    return region()->stock_save[SS_CRC];
}
