/* SPDX-License-Identifier: MPL-2.0 */
/* Dock diagnostics ring (#1274): a bounded event log in the top of module ITCM
 * (0x3E00..0x3F0F), shared by every CircuitBuddy Rhythm module. Arrhythmia's pattern write
 * keeps request blocks below 0x3E00 (pwrite.c: "the top 512 B stay free"), and a
 * module start zeroes only module RAM (0x100..0x3FF), so the ring survives a switch
 * between Buddy Grid and Blunt. Read it back with SysEx 7D (read-only, Main task):
 * tools/rhythm_dock_log.py. Nothing here touches the SD card.
 *
 * Written only from frame() (Main, scheduler suspended): never from clock() or
 * input(), never from the audio path. A frame logs at most one entry.
 *
 * Header, 16 B at 0x3E00: magic 0x3E01 (format 1), seq (entries ever written), last (the
 * last state word logged), frame (the host's frame number at the last module
 * frame: frames since boot, ~10.6 ms each). Then 32 entries of 8 B: frame (bit 31 =
 * a module started), state word. Entry n lives in slot n % 32. The reader turns
 * changes between consecutive words into named events (MOD_START, TRANSPORT,
 * PROJECT, BP_MASK, SAVE). A new ring (bad magic) restarts at seq 0. Overflow: a reader that sees seq advance by more than 32 since its
 * last read reports the lost entries as DROP; the writer never blocks.
 */
#ifndef CB_DOCK_LOG_H
#define CB_DOCK_LOG_H
#include <stdint.h>
#define DL_BASE 0x3e00u
#define DL_MAGIC (DL_BASE + 1u) /* format 1; derived from the base register, saves a constant */
#define DL_SLOTS 32u /* a power of two: a mask, not a division */
struct dl { uint32_t magic, seq, last, frame; uint32_t e[DL_SLOTS][2]; };
_Static_assert(sizeof(struct dl) <= 0x200u, "dock log fits the top of ITCM");
#define DL ((volatile struct dl *)DL_BASE)

/* Once per frame, with the host's frame number. state: byte 0 module id, 1 flags
 * (bit 0 transport runs, bit 1 Projects exit, bit 2 SAVE exit), 2 applied project
 * (128 | slot | parity << 6, 0 unknown), 3 Buddy Play track mask. Logs the whole
 * word when it changes. The host counts frames since boot and runs a module on
 * every one of them, so a frame number that doesn't follow the last one means a
 * module (re)started: that entry is logged even if the word is unchanged, with
 * bit 31 of its frame set. The reader can't interleave: frame() runs with the
 * scheduler suspended and 7D is served by the Main task, so plain stores suffice. */
static __attribute__((noinline)) void dl_frame(uint32_t frame_no, uint32_t state) {
    struct dl *d = (struct dl *)DL_BASE;
    __asm__("" : "+r"(d)); /* one base register, fields by offset */
    uint32_t start = frame_no != d->frame + 1, n = d->seq;
    if (d->magic != (uint32_t)d + 1u) { d->magic = (uint32_t)d + 1u; n = 0; start = 1; }
    d->frame = frame_no;
    if (start || state != d->last) {
        uint32_t *e = d->e[n & (DL_SLOTS - 1u)];
        e[0] = frame_no | start << 31; e[1] = state;
        d->seq = n + 1; d->last = state;
    }
}
#endif
