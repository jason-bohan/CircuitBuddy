/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_KIT_RAM_LEASE_H
#define CB_KIT_RAM_LEASE_H

#include <stdint.h>
#include <stdatomic.h>

_Static_assert(ATOMIC_INT_LOCK_FREE == 2, "Kit retirement needs lock-free unsigned atomics");

enum {
    KIT_RAM_PAGE_FRAMES = 128, KIT_RAM_OWN_PAGES = 128, KIT_RAM_CLIP_PAGES = 384,
    KIT_RAM_PAGES = KIT_RAM_OWN_PAGES + KIT_RAM_CLIP_PAGES,
    KIT_RAM_FREE = 0, KIT_RAM_CLIP = 1, KIT_RAM_LEASED = 2,
    KIT_RAM_NO_PAGE = KIT_RAM_PAGES
};

enum kit_ram_state { KIT_RAM_IDLE, KIT_RAM_LOADING, KIT_RAM_LIVE, KIT_RAM_DRAINING };
enum kit_ram_result { KIT_RAM_OK, KIT_RAM_INVALID, KIT_RAM_RESTORE_PENDING, KIT_RAM_BUSY, KIT_RAM_FULL };

/* Control thread owns the bitmap, page map and state. Capture and clip hydration
 * must reserve in the same bitmap. Only the two atomic tokens cross to the
 * render callback; the callback never mutates allocation or UI state. */
struct kit_ram_lease {
    uint16_t borrowed[KIT_RAM_CLIP_PAGES];
    unsigned pages, generation;
    enum kit_ram_state state;
    atomic_uint drain_request, drain_done;
};

static inline unsigned kit_ram_clip_space(const uint8_t occupied[KIT_RAM_CLIP_PAGES]) {
    unsigned free = 0;
    for (unsigned i = 0; i < KIT_RAM_CLIP_PAGES; ++i) free += occupied[i] == KIT_RAM_FREE;
    return free;
}

/* Call only on the allocator/control thread. restore_ready means that all
 * saved takes were settled against a fresh device reservation snapshot;
 * visible frame counts alone are not enough. preserve_free is the number
 * of new recording pages the caller promised to leave when borrowing. */
static inline enum kit_ram_result kit_ram_acquire(
        struct kit_ram_lease *lease, uint8_t occupied[KIT_RAM_CLIP_PAGES],
        unsigned pages, unsigned preserve_free, int restore_ready) {
    if (!pages || pages > KIT_RAM_PAGES || preserve_free > KIT_RAM_CLIP_PAGES)
        return KIT_RAM_INVALID;
    if (lease->state != KIT_RAM_IDLE) return KIT_RAM_BUSY;
    if (!restore_ready) return KIT_RAM_RESTORE_PENDING;
    unsigned need = pages > KIT_RAM_OWN_PAGES ? pages - KIT_RAM_OWN_PAGES : 0;
    unsigned free = kit_ram_clip_space(occupied);
    if (need && (need > free || free - need < preserve_free)) return KIT_RAM_FULL;
    unsigned found = 0;
    for (unsigned i = 0; found < need; ++i) {
        if (occupied[i] == KIT_RAM_FREE) {
            lease->borrowed[found++] = (uint16_t)i;
            occupied[i] = KIT_RAM_LEASED;
        }
    }
    if (++lease->generation == 0) ++lease->generation;
    lease->pages = pages;
    lease->state = KIT_RAM_LOADING;
    return KIT_RAM_OK;
}

/* Physical page numbers below OWN_PAGES refer to dedicated kit PCM, and
 * numbers above it index the existing Resample pool after subtracting it. */
static inline unsigned kit_ram_page(const struct kit_ram_lease *lease,
                                    unsigned generation, unsigned logical) {
    if (generation != lease->generation || logical >= lease->pages ||
        (lease->state != KIT_RAM_LOADING && lease->state != KIT_RAM_LIVE)) return KIT_RAM_NO_PAGE;
    if (logical < KIT_RAM_OWN_PAGES) return logical;
    return KIT_RAM_OWN_PAGES + lease->borrowed[logical - KIT_RAM_OWN_PAGES];
}

/* Caller publishes after every required sample has been validated and copied. */
static inline int kit_ram_publish(struct kit_ram_lease *lease, unsigned generation) {
    if (lease->state != KIT_RAM_LOADING || generation != lease->generation) return 0;
    lease->state = KIT_RAM_LIVE;
    return 1;
}
static inline int kit_ram_can_hit(const struct kit_ram_lease *lease, unsigned generation) {
    return lease->state == KIT_RAM_LIVE && generation == lease->generation;
}

/* Control stops enqueuing before publishing this request. The renderer must
 * clear queued and sounding references before acknowledging a block boundary. */
static inline int kit_ram_begin_drain(struct kit_ram_lease *lease, unsigned generation) {
    if ((lease->state != KIT_RAM_LOADING && lease->state != KIT_RAM_LIVE) ||
        generation != lease->generation) return 0;
    lease->state = KIT_RAM_DRAINING;
    atomic_store_explicit(&lease->drain_request, generation, memory_order_release);
    return 1;
}

static inline unsigned kit_ram_drain_at_block(struct kit_ram_lease *lease,
                                             void (*clear_voices)(void *), void *context) {
    const unsigned request = atomic_load_explicit(&lease->drain_request, memory_order_acquire);
    if (!request || request == atomic_load_explicit(&lease->drain_done, memory_order_relaxed) ||
        !clear_voices) return 0;
    clear_voices(context);
    atomic_store_explicit(&lease->drain_done, request, memory_order_release);
    return request;
}

/* An absent, stale or timed-out acknowledgement never authorizes reuse. */
static inline int kit_ram_finish_drain(struct kit_ram_lease *lease,
                                      uint8_t occupied[KIT_RAM_CLIP_PAGES], unsigned generation) {
    if (lease->state != KIT_RAM_DRAINING || generation != lease->generation ||
        atomic_load_explicit(&lease->drain_done, memory_order_acquire) != generation) return 0;
    unsigned borrowed = lease->pages > KIT_RAM_OWN_PAGES ? lease->pages - KIT_RAM_OWN_PAGES : 0;
    for (unsigned i = 0; i < borrowed; ++i)
        if (occupied[lease->borrowed[i]] != KIT_RAM_LEASED) return 0;
    for (unsigned i = 0; i < borrowed; ++i) occupied[lease->borrowed[i]] = KIT_RAM_FREE;
    lease->pages = 0;
    lease->state = KIT_RAM_IDLE;
    return 1;
}

#endif
