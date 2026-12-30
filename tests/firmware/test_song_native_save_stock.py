"""Exercise the private Rhythm SAVE hooks with synthetic FatFs returns, no device."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[2]
STOCK = ROOT / "tools/rhythm-renode/native-save/stock_save.h"

STUBS = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
struct state { uint32_t stock_save[8], tok; };
static struct state guest;
static struct state *region(void) { return &guest; }
static uint32_t now, current, target, offset, short_write, write_error, sync_error, writes, syncs;
#define NS_TICK() now
enum { FIL = 42, STORE = 73, SLOT = 5, BTN_CELL = 123, CTRL_VT = 88 };
static uint32_t ss_permission(uint32_t flags, uint32_t project);
static uint32_t project_flags;
static uint32_t taps, armed_store, arm_error, session, open_on_arm;
static uint32_t ss_check(uint32_t pack, uint32_t slot, unsigned armed) {
    assert(pack == 7 && slot == SLOT);
    return armed ? arm_error : ss_permission(15, project_flags);
}
static uint32_t ss_store(uint32_t pack, uint32_t slot) {
    assert(pack == 7 && slot == SLOT);
    return taps ? armed_store : STORE;
}
static void STOCK_BUTTON(uint32_t ctx, uint32_t key, uint32_t down, uint32_t copy) {
    assert(ctx == 11 && copy == ctx && key == 25);
    if (!down) {
        ++taps;
        if (taps == 1 && open_on_arm) session = 1;
    }
}
static uint32_t link(uint32_t fil, uint32_t field) {
    if (fil == 0x20006de8u && field == 0) return session;
    if (fil == BTN_CELL && field == 4) return 11;
    if (fil == 11 && field == 0) return 12;
    if (fil == 12 && field == 0) return CTRL_VT;
    assert(fil == FIL && field == 0x14);
    return offset;
}
static uint32_t ss_stopped(uint32_t ctrl) {
    assert(ctrl == 12);
    return current;
}
static uint32_t ss_target(uint32_t fil, uint32_t slot) {
    return target && fil == FIL && slot == SLOT;
}
static uint32_t fake_write(uint32_t fil, uint32_t buf, uint32_t n, uint32_t *written) {
    assert(fil && buf && n);
    ++writes;
    *written = n - short_write;
    return write_error;
}
static uint32_t fake_sync(uint32_t fil) {
    assert(fil);
    ++syncs;
    return sync_error;
}
'''

CASES = r'''
static void begin(void) {
    memset(&guest, 0, sizeof guest);
    now = UINT32_MAX - 100;
    taps = arm_error = session = open_on_arm = 0;
    armed_store = STORE;
    assert(stock_start(7, SLOT) == 255 && taps == 2);
    assert(stock_start(7, SLOT) == 3 && taps == 2);
    current = target = 1;
    writes = syncs = offset = short_write = write_error = sync_error = 0;
}
static void locked(void) {
    assert(ss_permission(15, 0x6281c) == 0);
    assert(ss_permission(7, 0x6281d) == 1);
    assert(ss_permission(UINT32_MAX, 0x6281d) == 1);
    assert(ss_permission(15, UINT32_MAX) == 1);
    project_flags = 0x6281d;
    assert(stock_validate(7, SLOT) == 2);
    assert(stock_start(7, SLOT) == 2);
    assert(!taps && !writes && !syncs && guest.stock_save[SS_PHASE] == SS_IDLE);
}
static void arming(void) {
    for (unsigned i = 0; i < 3; ++i) {
        memset(&guest, 0, sizeof guest);
        taps = 0;
        arm_error = i == 0 ? 4 : 0;
        armed_store = i == 1 ? 0 : STORE + 1;
        assert(stock_start(7, SLOT) == (i == 0 ? 4u : 6u));
        assert(stock_start(7, SLOT) == 3 && taps == 1);
    }
}
static void project_write(void) {
    uint32_t written;
    assert(hook_save_write(FIL, STORE, SS_BYTES, &written) == write_error);
    assert(written == SS_BYTES - short_write);
}
static void borrowed(void) {
    /* The project checks still pass. Only the stock session flag changes. */
    armed_store = STORE;
    session = 1;
    assert(stock_validate(7, SLOT) == 3);
    assert(stock_start(7, SLOT) == 3 && taps == 0);
    session = 0x100; /* Only the low byte belongs to the session. */
    assert(stock_validate(7, SLOT) == 0);
    open_on_arm = 1;
    assert(stock_start(7, SLOT) == 3 && taps == 1);
    session = 0;
    assert(stock_validate(7, SLOT) == 3);
    for (unsigned stage = 0; stage < 3; ++stage) {
        begin();
        session = stage == 0;
        project_write();
        session = stage == 1;
        hook_save_sync(FIL);
        session = stage == 2;
        assert(stock_poll() == 6);
        session = 0;
        assert(stock_validate(7, SLOT) == 3 && writes == 1 && syncs == 1);
    }
}
static void synced(void) {
    begin();
    uint32_t written;
    hook_save_write(FIL + 1, STORE + 1, 8, &written);
    hook_save_sync(FIL);
    assert(stock_poll() == 255);
    project_write();
    hook_save_sync(FIL + 1);
    assert(stock_poll() == 255);
    guest.tok = 1;
    assert(hook_save_sync(FIL) == 0);
    assert(stock_poll() == 255);
    guest.tok = 0;
    assert(stock_poll() == 0 && stock_crc() == EXPECTED_CRC);
    assert(stock_poll() != 0 && writes == 2 && syncs == 3);
}
static void errors(void) {
    begin(); short_write = 1;
    project_write();
    hook_save_sync(FIL);
    assert(stock_poll() == 5 && stock_validate(7, SLOT) == 3);
    begin(); write_error = 2;
    project_write();
    assert(stock_poll() == 5);
    begin(); sync_error = 1;
    project_write();
    assert(hook_save_sync(FIL) == 1);
    sync_error = 0;
    hook_save_sync(FIL);
    assert(stock_poll() == 5);
}
static void changed(void) {
    begin(); offset = 1;
    project_write();
    hook_save_sync(FIL);
    assert(stock_poll() == 6 && stock_validate(7, SLOT) == 3);
    begin(); project_write();
    target = 0;
    hook_save_sync(FIL);
    target = 1;
    assert(stock_poll() == 6);
    begin(); project_write();
    current = 0;
    assert(stock_poll() == 255);
    current = 1;
    hook_save_sync(FIL);
    assert(stock_poll() == 6);
}
static void repeated(void) {
    for (unsigned after_sync = 0; after_sync < 2; ++after_sync) {
        begin();
        project_write();
        if (after_sync) hook_save_sync(FIL);
        uint32_t written;
        hook_save_write(FIL, STORE + 1, 8, &written);
        hook_save_sync(FIL);
        assert(writes == 2 && written == 8);
        assert(stock_poll() == 6 && stock_validate(7, SLOT) == 3);
    }
}
static void resync(void) {
    begin(); project_write();
    hook_save_sync(FIL);
    hook_save_sync(FIL);
    assert(stock_poll() == 0);
    begin(); project_write();
    hook_save_sync(FIL);
    sync_error = 1;
    hook_save_sync(FIL);
    assert(stock_poll() == 5 && stock_validate(7, SLOT) == 3);
}
static void late(void) {
    for (unsigned stage = 0; stage < 3; ++stage) {
        begin();
        if (stage >= 1) project_write();
        if (stage == 2) { hook_save_sync(FIL); guest.tok = 1; }
        now += 4999;
        assert(stock_poll() == 255);
        ++now;
        assert(stock_poll() == 5);
        guest.tok = 0;
        if (!stage) project_write();
        if (stage < 2) hook_save_sync(FIL);
        assert(writes == 1 && syncs == 1);
        assert(stock_poll() == 5 && guest.stock_save[SS_PHASE] == SS_EXPIRED);
    }
}
int main(int argc, char **argv) {
    assert(argc == 2);
    if (!strcmp(argv[1], "synced")) synced();
    else if (!strcmp(argv[1], "errors")) errors();
    else if (!strcmp(argv[1], "changed")) changed();
    else if (!strcmp(argv[1], "late")) late();
    else if (!strcmp(argv[1], "repeated")) repeated();
    else if (!strcmp(argv[1], "resync")) resync();
    else if (!strcmp(argv[1], "locked")) locked();
    else if (!strcmp(argv[1], "arming")) arming();
    else if (!strcmp(argv[1], "borrowed")) borrowed();
    else return 2;
    return 0;
}
'''


class StockSaveHooks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        source = Path(tmp.name, "stock.c")
        cls.binary = source.with_suffix("")
        # Compile the guest hook and poll bodies. Substitute only the two ROM
        # calls and the 32-bit project buffer address for this host process.
        stock = STOCK.read_text()
        constants = stock[:stock.index("static uint32_t ss_observe")]
        start = stock[stock.index("static uint32_t ss_file_busy"):stock.index("/* Stock may reuse")]
        hooks = stock[stock.index("static uint32_t ss_current"):]
        for old, new in (("((f_read_fn)0x080220fdu)", "fake_write"),
                         ("((f_obj_fn)0x080222bdu)", "fake_sync"),
                         ("(const volatile uint8_t *)buf", "project")):
            if hooks.count(old) != 1:
                raise AssertionError(old)
            hooks = hooks.replace(old, new)
        crc = zlib.crc32(bytes(0x29484))
        source.write_text(STUBS + constants + start + "static uint8_t project[SS_BYTES];\n" + hooks + CASES)
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                        f"-DEXPECTED_CRC={crc}u", str(source), "-o", str(cls.binary)], check=True)

    def test_save_lock_refuses_before_first_tap_and_invalid_observers_are_not_lock(self):
        subprocess.run([self.binary, "locked"], check=True)

    def test_arm_refused_or_project_store_changed(self):
        subprocess.run([self.binary, "arming"], check=True)

    def test_file_service_borrow_blocks_save_and_invalidates_inflight_completion(self):
        subprocess.run([self.binary, "borrowed"], check=True)

    def test_second_write_before_poll(self):
        subprocess.run([self.binary, "repeated"], check=True)

    def test_second_sync_before_poll(self):
        subprocess.run([self.binary, "resync"], check=True)

    def test_exact_write_matching_sync_and_idle_required(self):
        subprocess.run([self.binary, "synced"], check=True)

    def test_short_write_write_error_and_sync_failure(self):
        subprocess.run([self.binary, "errors"], check=True)

    def test_wrong_offset_target_or_context(self):
        subprocess.run([self.binary, "changed"], check=True)

    def test_late_completion_quarantined_across_tick_wrap(self):
        subprocess.run([self.binary, "late"], check=True)


if __name__ == "__main__":
    unittest.main()
