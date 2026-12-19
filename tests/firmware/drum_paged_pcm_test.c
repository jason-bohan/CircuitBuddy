/* SPDX-License-Identifier: MPL-2.0 */
#include <assert.h>
#include <string.h>
#define KIT_PAGED_PCM 1
#include "../../rhythm-companion/drum-engine.c"

enum { PAGES = 512, TEST_LEN = 19600 };
static const uint32_t lengths[] = {19404,14553,7938,12789};
static int16_t storage[PAGES][128];
static int16_t contiguous[4][19404];
static const int16_t *tables[4][152];
static unsigned occupied[PAGES], counts[4];
static int16_t original[TEST_LEN], paged[TEST_LEN];

static void setup(void) {
    unsigned next = 0;
    memset(storage, 0x3b, sizeof storage);
    for (unsigned sound = 0; sound < 4; ++sound) {
        for (uint32_t i = 0; i < lengths[sound]; ++i) {
            const uint32_t page = i / 128u;
            if (i % 128u == 0) {
                unsigned block = next++ * 73u % PAGES; /* noncontiguous, no repeats */
                assert(!occupied[block]);
                occupied[block] = 1;
                tables[sound][counts[sound]++] = storage[block];
            }
            int16_t v = (int16_t)((int)((i * 23797u + sound * 4567u) & 16383u) - 8192);
            contiguous[sound][i] = v;
            /* The page's last unused words stay poisoned. */
            ((int16_t *)tables[sound][page])[i % 128u] = v;
        }
    }
    assert(next == 429);
}
static void hit(unsigned mode, unsigned sound, unsigned velocity,
                unsigned start, unsigned cutoff, unsigned drive) {
    if (mode & (1u << sound))
        assert(kit_hit_pages(tables[sound], counts[sound], lengths[sound], velocity, start, cutoff, drive));
    else
        assert(enqueue_hit(contiguous[sound], lengths[sound], velocity, start, cutoff, drive));
}
static void render(unsigned mode, int16_t *out) {
    kit_clear();
    for (unsigned i = 0; i < 8; ++i)
        hit(mode,i%4,100+i,i%4==2?47:0,i%2==1?61:127,i%3==0?27:0);
    kit_render(out, 73);
    assert(kit_active() == 8);
    hit(mode,1,94,107,92,45); /* ninth hit steals the same old voice */
    unsigned p = 73;
    while (p < TEST_LEN) {
        const unsigned blocks[] = {1,17,32,127,129,513};
        unsigned n = blocks[p % 6];
        if (n > TEST_LEN-p) n = TEST_LEN-p;
        kit_render(out+p,n);
        p += n;
    }
    assert(kit_active() == 0 && out[TEST_LEN-1] == 0);
}
int main(void) {
    setup();
    assert(!kit_hit_pages(tables[0],counts[0]-1,lengths[0],127,0,127,0));
    assert(!kit_hit_pages(tables[0],counts[0],lengths[0],127,128,127,0));
    assert(!kit_hit_pages(NULL,counts[0],lengths[0],127,0,127,0));
    assert(!kit_hit_pages(tables[0],counts[0],0,127,0,127,0));
    assert(!kit_hit_pages(tables[0],counts[0],UINT32_MAX,127,0,127,0));
    render(0, original);
    render(15, paged);
    assert(!memcmp(original,paged,sizeof paged));
    render(5, paged); /* contiguous and paged voices may coexist */
    assert(!memcmp(original,paged,sizeof paged));

    const int16_t exact[128] = {[127]=300};
    const int16_t *const one[] = {exact};
    assert(kit_hit_pages(one,1,128,127,127,127,0));
    kit_render(paged, 2);
    assert(paged[0] == 300 && paged[1] == 0 && kit_active() == 0);

    for (unsigned i = 0; i < KIT_QUEUE; ++i)
        hit(i % 2 ? 15 : 0, i % 4, 100, 0, 127, 0);
    assert(!kit_hit_pages(one,1,128,127,0,127,0));
    assert(!kit_hit(exact,128,127));
    kit_render(paged, 1);
    assert(kit_active() == 8);
    kit_clear();

    /* Start can land in the final partial block: retire active and queued hits. */
    hit(15,2,110,127,127,0);
    kit_render(paged, 1);
    assert(kit_active() == 1 && paged[0] != 0);
    hit(15,0,120,0,127,0);
    kit_clear();
    memset(storage, 0x7c, sizeof storage); /* safe to recycle only after clear */
    kit_render(paged, TEST_LEN);
    assert(kit_active() == 0);
    for (unsigned i = 0; i < TEST_LEN; ++i) assert(!paged[i]);
    return 0;
}
