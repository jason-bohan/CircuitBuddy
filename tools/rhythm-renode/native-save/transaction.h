/* Private Arrhythmia devkit-abi3 experiment, only in the synthetic guest.
 * Called after the devkit prefix and F7 checks in hook_sysex. The MIDI
 * callback never does file I/O. Main owns all stock calls and replies. */
enum { NS_IDLE, NS_PROBE, NS_READY, NS_START, NS_WAIT, NS_REVOKED, NS_CANCEL };
#ifndef NS_HOST_TEST
#define NS_TICK() (((uint32_t (*)(void))0x08024069u)())
#include "stock_save.h"

static void ns_send(uint8_t *frame, uint32_t len)
{
    uint32_t msg[2] = {(uint32_t)frame, len};
    TX_SYSEX(*(volatile uint32_t *)TX_PORT_PTR, 1, msg);
}
#endif

static void ns_request(struct state *s, const uint8_t *m, uint32_t len)
{
    if (len != 17 || m[7] != 1 || m[9] > 15 || !m[14] || m[14] > 31 || m[15] > 63)
        return;
    uint32_t tx = 0;
    for (unsigned i = 9; i < 14; ++i) {
        if (m[i] > 127) return;
        tx = (tx << 7) | m[i];
    }
    SUSPEND_ALL();
    unsigned pending = s->ns_phase == NS_READY || s->ns_phase == NS_REVOKED;
    if (m[8] == 0 && tx > s->ns_tx && (s->ns_phase == NS_IDLE || pending)) {
        s->ns_tx = tx;
        s->ns_pack = m[14];
        s->ns_slot = m[15];
        s->ns_phase = NS_PROBE;
    } else if (m[8] == 2 && pending && tx == s->ns_tx &&
               m[14] == s->ns_pack && m[15] == s->ns_slot) {
        s->ns_phase = s->ns_phase == NS_READY ? NS_START : NS_CANCEL;
    }
    RESUME_ALL();
}

static void ns_reply(struct state *s, uint32_t ready, uint32_t status, uint32_t crc)
{
    uint8_t r[23];
    header(r, 0x13);
    r[7] = 1;
    r[8] = ready ? 1 : 3;
    put7(r + 9, s->ns_tx, 5);
    r[14] = s->ns_pack;
    r[15] = s->ns_slot;
    r[16] = status;
    put7(r + 17, status ? 0 : crc, 5);
    uint32_t len = ready ? 17 : 23;
    r[len - 1] = 0xf7;
    s->ns_at = NS_TICK();
    s->ns_phase = ready ? NS_READY : NS_IDLE;
    ns_send(r, len);
}

static void ns_main(struct state *s)
{
    unsigned phase = s->ns_phase;
    if (phase == NS_IDLE) return;
    if (phase == NS_READY || phase == NS_REVOKED) {
        /* A transient project/transport change observed by Main consumes
         * READY even if the original destination returns before SAVE.
         * MIDI can replace the probe or confirm it during validation. */
        unsigned invalid = phase == NS_READY && stock_validate(s->ns_pack, s->ns_slot);
        SUSPEND_ALL();
        if (invalid && s->ns_phase == NS_START) s->ns_phase = NS_CANCEL;
        if (invalid && s->ns_phase == NS_READY) s->ns_phase = NS_REVOKED;
        if ((s->ns_phase == NS_READY || s->ns_phase == NS_REVOKED) && NS_TICK() - s->ns_at >= 2000)
            s->ns_phase = NS_IDLE;
        RESUME_ALL();
        return;
    }
    if (phase == NS_CANCEL) {
        ns_reply(s, 0, 4, 0);
        return;
    }
    if (phase == NS_WAIT) {
        uint32_t result = stock_poll();
        if (result != 255)
            ns_reply(s, 0, result, result ? 0 : stock_crc());
        return;
    }
    uint32_t error = stock_validate(s->ns_pack, s->ns_slot);
    if (!error && phase == NS_START && NS_TICK() - s->ns_at >= 2000)
        error = 4;
    if (error || phase == NS_PROBE) {
        ns_reply(s, !error, error, 0);
        return;
    }
    s->ns_phase = NS_WAIT;
    error = stock_start(s->ns_pack, s->ns_slot);
    if (error && error != 255) ns_reply(s, 0, error, 0);
}
