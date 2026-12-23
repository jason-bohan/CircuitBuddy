/* SPDX-License-Identifier: MPL-2.0 */
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <string.h>
#include "../../firmware/kit-ram-lease.h"
#define KIT_PAGED_PCM 1
#include "../../rhythm-companion/drum-engine.c"

enum { DEMO_PAGES = KIT_RAM_PAGES - 83 };   /* 83 Resample pages left free */
static void fill_clips(uint8_t *occupied, unsigned count) {
    memset(occupied, 0, KIT_RAM_CLIP_PAGES);
    for (unsigned i = 0; i < count; ++i) occupied[(i * 73u + 19u) % KIT_RAM_CLIP_PAGES] = KIT_RAM_CLIP;
}
static void count_clear(void *context) {
    ++*(unsigned *)context;
}
static void finish(struct kit_ram_lease *lease, uint8_t *occupied) {
    unsigned clear = 0, generation = lease->generation;
    assert(kit_ram_begin_drain(lease, generation));
    assert(!kit_ram_can_hit(lease, generation));
    assert(!kit_ram_finish_drain(lease, occupied, generation));
    assert(kit_ram_drain_at_block(lease, count_clear, &clear) == generation && clear == 1);
    assert(!kit_ram_drain_at_block(lease, count_clear, &clear) && clear == 1);
    assert(kit_ram_finish_drain(lease, occupied, generation));
}

static void restore_order(unsigned restored_only, unsigned local, unsigned pending) {
    for (unsigned kit_first = 0; kit_first < 2; ++kit_first) {
        struct kit_ram_lease lease = {0};
        uint8_t occupied[KIT_RAM_CLIP_PAGES], before[KIT_RAM_CLIP_PAGES], seen[KIT_RAM_PAGES] = {0};
        fill_clips(occupied,local);
        if (kit_first) {
            memcpy(before, occupied, sizeof before);
            assert(kit_ram_acquire(&lease, occupied, DEMO_PAGES, 0, 0) == KIT_RAM_RESTORE_PENDING);
            assert(!memcmp(before, occupied, sizeof before) && lease.state == KIT_RAM_IDLE);
            assert(!kit_ram_can_hit(&lease, lease.generation));
        }
        /* Local and pending (zero published frames) occupy real pages too. */
        fill_clips(occupied,restored_only+local+pending);
        memcpy(before,occupied,sizeof before);
        enum kit_ram_result r = kit_ram_acquire(&lease, occupied, DEMO_PAGES, 0, 1);
        if (restored_only+local+pending > 83) {
            assert(r == KIT_RAM_FULL && lease.state == KIT_RAM_IDLE);
            assert(!memcmp(before,occupied,sizeof before));
            assert(!kit_ram_can_hit(&lease, lease.generation));
        } else {
            assert(r == KIT_RAM_OK && lease.state == KIT_RAM_LOADING);
            assert(!kit_ram_can_hit(&lease, lease.generation));
            assert(kit_ram_clip_space(occupied) == 83-restored_only-local-pending);
            for (unsigned i = 0; i < DEMO_PAGES; ++i) {
                unsigned page = kit_ram_page(&lease,lease.generation,i);
                assert(page < KIT_RAM_PAGES && !seen[page]);
                seen[page] = 1;
                if (page >= KIT_RAM_OWN_PAGES) {
                    assert(!before[page-KIT_RAM_OWN_PAGES]);
                    assert(occupied[page-KIT_RAM_OWN_PAGES] == KIT_RAM_LEASED);
                } else assert(page == i);
            }
            assert(kit_ram_page(&lease,lease.generation,DEMO_PAGES) == KIT_RAM_NO_PAGE);
            assert(!kit_ram_publish(&lease,lease.generation+1));
            assert(kit_ram_publish(&lease,lease.generation));
            assert(kit_ram_can_hit(&lease,lease.generation));
            assert(kit_ram_acquire(&lease,occupied,1,0,1) == KIT_RAM_BUSY);
            finish(&lease,occupied);
            assert(!memcmp(before,occupied,sizeof before));
        }
    }
}

struct render_test {
    struct kit_ram_lease *lease;
    unsigned token;
    atomic_uint inside, proceed;
};
static void blocked_clear(void *state) {
    struct render_test *t = state;
    atomic_store(&t->inside,1);
    while (!atomic_load(&t->proceed)) sched_yield();
}
static void *render_block(void *state) {
    struct render_test *t = state;
    assert(kit_ram_drain_at_block(t->lease,blocked_clear,t) == t->token);
    return NULL;
}
static void retire_in_two_threads(void) {
    struct kit_ram_lease lease = {0};
    uint8_t occupied[KIT_RAM_CLIP_PAGES];
    fill_clips(occupied,9);
    assert(kit_ram_acquire(&lease,occupied,DEMO_PAGES,0,1) == KIT_RAM_OK);
    unsigned token = lease.generation;
    assert(kit_ram_publish(&lease,token));
    assert(kit_ram_begin_drain(&lease,token));
    struct render_test t = {.lease=&lease,.token=token};
    pthread_t render;
    assert(!pthread_create(&render,NULL,render_block,&t));
    while (!atomic_load(&t.inside)) sched_yield();
    /* Entry is not acknowledgement: audio may still be dropping the last pointers. */
    assert(!kit_ram_finish_drain(&lease,occupied,token));
    assert(kit_ram_clip_space(occupied) == 74);
    assert(!kit_ram_begin_drain(&lease,token));
    assert(kit_ram_acquire(&lease,occupied,1,0,1) == KIT_RAM_BUSY);
    unsigned new_clip = 0;
    while (occupied[new_clip] != KIT_RAM_FREE) ++new_clip;
    occupied[new_clip] = KIT_RAM_CLIP; /* later recording uses still-free space */
    atomic_store(&t.proceed,1);
    assert(!pthread_join(render,NULL));
    assert(kit_ram_finish_drain(&lease,occupied,token));
    assert(kit_ram_acquire(&lease,occupied,DEMO_PAGES,0,1) == KIT_RAM_OK);
    assert(lease.generation != token);
    assert(kit_ram_begin_drain(&lease,lease.generation));
    assert(!kit_ram_finish_drain(&lease,occupied,token)); /* previous pack */
    assert(!kit_ram_finish_drain(&lease,occupied,lease.generation)); /* hasn't cleared */
    assert(kit_ram_clip_space(occupied) == 73);
    unsigned clear = 0;
    assert(kit_ram_drain_at_block(&lease,count_clear,&clear) == lease.generation);
    assert(kit_ram_finish_drain(&lease,occupied,lease.generation));
    assert(kit_ram_clip_space(occupied) == KIT_RAM_CLIP_PAGES - 10 && occupied[new_clip] == KIT_RAM_CLIP);
}
static void clear_mixer(void *context) {
    ++*(unsigned *)context;
    kit_clear();
}
static void retire_real_mixer(void) {
    struct kit_ram_lease lease = {0};
    uint8_t occupied[KIT_RAM_CLIP_PAGES];
    static int16_t pcm[KIT_RAM_PAGES][KIT_RAM_PAGE_FRAMES];
    const int16_t *table[KIT_RAM_OWN_PAGES+1];
    int16_t out[2];
    const unsigned pages = sizeof table/sizeof *table;
    fill_clips(occupied,32);
    assert(kit_ram_acquire(&lease,occupied,pages,0,1) == KIT_RAM_OK);
    for (unsigned i = 0; i < pages; ++i) {
        unsigned p = kit_ram_page(&lease,lease.generation,i);
        assert(p < KIT_RAM_PAGES);
        table[i] = pcm[p];
        for (unsigned j = 0; j < KIT_RAM_PAGE_FRAMES; ++j) pcm[p][j] = i+1;
    }
    assert(kit_ram_publish(&lease,lease.generation));
    assert(kit_hit_pages(table,pages,pages*128,127,127,127,0));
    kit_render(out,2);
    assert(out[0] == 128 && out[1] == 129 && kit_active() == 1);
    assert(kit_hit_pages(table,pages,pages*128,127,127,127,0));
    unsigned clear = 0, token = lease.generation;
    assert(kit_ram_begin_drain(&lease,token));
    assert(!kit_ram_finish_drain(&lease,occupied,token));
    assert(kit_ram_drain_at_block(&lease,clear_mixer,&clear) == token && clear == 1);
    assert(kit_ram_finish_drain(&lease,occupied,token));
    memset(pcm,0x17,sizeof pcm);
    kit_render(out,2);
    assert(out[0] == 0 && out[1] == 0 && kit_active() == 0);
}
int main(void) {
    restore_order(83,0,0);
    restore_order(84,0,0);
    restore_order(82,1,0);
    restore_order(83,1,0);
    restore_order(82,0,2);
    restore_order(60,1,3);
    struct kit_ram_lease lease = {0};
    uint8_t occupied[KIT_RAM_CLIP_PAGES] = {0};
    assert(kit_ram_acquire(&lease,occupied,0,0,1) == KIT_RAM_INVALID);
    assert(kit_ram_acquire(&lease,occupied,KIT_RAM_PAGES+1,0,1) == KIT_RAM_INVALID);
    assert(kit_ram_acquire(&lease,occupied,DEMO_PAGES,84,1) == KIT_RAM_FULL);
    assert(kit_ram_clip_space(occupied) == KIT_RAM_CLIP_PAGES);
    assert(kit_ram_acquire(&lease,occupied,DEMO_PAGES,83,1) == KIT_RAM_OK);
    assert(kit_ram_clip_space(occupied) == 83);
    finish(&lease,occupied); /* canceled loading uses the same retirement guard */
    fill_clips(occupied,KIT_RAM_CLIP_PAGES);
    assert(kit_ram_acquire(&lease,occupied,KIT_RAM_OWN_PAGES,83,1) == KIT_RAM_OK);
    finish(&lease,occupied); /* dedicated mode does not take existing space */
    assert(!kit_ram_clip_space(occupied));
    retire_in_two_threads();
    retire_real_mixer();
    return 0;
}
