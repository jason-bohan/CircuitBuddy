/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_FM1_KIT_H
#define CB_FM1_KIT_H

#ifdef __PI32V2__
#include <stdatomic.h>
#define atomic_uint volatile unsigned
#undef atomic_load_explicit
#undef atomic_store_explicit
#define atomic_load_explicit(ptr, order) \
    __extension__({ unsigned _v = *(ptr); __asm__ volatile("" ::: "memory"); _v; })
#define atomic_store_explicit(ptr, val, order) \
    do { __asm__ volatile("" ::: "memory"); *(ptr) = (val); } while (0)
#endif
#define CB_KIT_AUDITION_FX 1
#include "../rhythm-companion/drum-engine.c"
#undef CB_KIT_AUDITION_FX

#define KIT_POOL_FRAMES 16384u
#define KIT_PACK_NONE 32u

static int16_t kit_pool[KIT_POOL_FRAMES] PLAT_POOL;
static struct kit_sample kit_bank[128] PLAT_POOL;
static int16_t kit_block_buf[APP_BLOCK] PLAT_POOL;

static volatile unsigned kit_pack = KIT_PACK_NONE;
static uint32_t kit_pool_cursor;
static unsigned kit_load_pack = KIT_PACK_NONE;
static unsigned kit_load_slot;
static uint32_t kit_load_offset;
static uint32_t kit_load_expected;
static uint32_t kit_load_received;

static atomic_uint kit_clear_req;
static uint32_t kit_retire_pos;

static void kit_panic(void) {
    kit_retire_pos = atomic_load_explicit(&write_pos, memory_order_acquire);
    atomic_store_explicit(&kit_clear_req, 1, memory_order_release);
}

static void kit_retire(unsigned next_pack) {
    kit_pack = KIT_PACK_NONE;
    kit_load_pack = KIT_PACK_NONE;
    kit_load_expected = 0;
    kit_load_received = 0;
    memset(kit_bank, 0, sizeof kit_bank);
    kit_pool_cursor = 0;
    kit_retire_pos = atomic_load_explicit(&write_pos, memory_order_acquire);
    atomic_store_explicit(&kit_clear_req, 1, memory_order_release);
    if (next_pack < 32u) kit_pack = next_pack;
}

static void kit_alloc_slot(unsigned pack, unsigned slot, uint32_t frames) {
    if (pack >= 32u || pack != kit_pack || slot >= 128u) return;
    kit_bank[slot] = (struct kit_sample){NULL, 0};
    kit_load_pack = KIT_PACK_NONE;
    kit_load_expected = 0;
    kit_load_received = 0;
    if (!frames || frames > KIT_POOL_FRAMES - kit_pool_cursor) return;
    kit_load_pack = pack;
    kit_load_slot = slot;
    kit_load_offset = kit_pool_cursor;
    kit_load_expected = frames;
    kit_pool_cursor += frames;
}

static void kit_append_pcm(unsigned pack, unsigned slot, const uint8_t *pcm7, uint32_t bytes) {
    if (pack >= 32u || pack != kit_pack || pack != kit_load_pack ||
        slot != kit_load_slot || !kit_load_expected || !bytes || (bytes % 3u) != 0) return;
    uint32_t count = bytes / 3u;
    if (kit_load_received + count > kit_load_expected) return;
    for (uint32_t i = 0; i < bytes; i += 3u) {
        kit_pool[kit_load_offset + kit_load_received++] =
            (int16_t)(pcm7[i] | (pcm7[i + 1] << 7) | ((pcm7[i + 2] & 3u) << 14));
    }
    if (kit_load_received == kit_load_expected) {
        kit_bank[slot] = (struct kit_sample){&kit_pool[kit_load_offset], kit_load_expected};
        kit_load_pack = KIT_PACK_NONE;
        kit_load_expected = 0;
        kit_load_received = 0;
    }
}

static int kit_sysex_hit(const uint8_t *p, uint32_t n) {
    if (n != 7u && n != 9u && n != 10u) return 0;
    uint8_t msg[12];
    msg[0] = 240u;
    memcpy(msg + 1, p, n);
    msg[n + 1] = 247u;
    return kit_receive(msg, n + 2u, kit_pack, kit_bank);
}

static int kit_fx_audition(unsigned pack, unsigned sample, unsigned start,
                           unsigned drive, unsigned highpass, unsigned lowpass,unsigned trim){
    if(pack>=32u || pack!=kit_pack || sample>=128u || highpass>127u || trim>127u)return 0;
    const struct kit_sample *entry=&kit_bank[sample];
    return enqueue_hit(entry->pcm,entry->frames,96u,start,lowpass,drive,highpass,trim);
}

static void kit_block(uint32_t n) {
    if (atomic_load_explicit(&kit_clear_req, memory_order_acquire)) {
        unsigned end = atomic_load_explicit(&write_pos, memory_order_acquire);
        if (end == kit_retire_pos) {
            kit_clear();
        } else {
            unsigned read = atomic_load_explicit(&read_pos, memory_order_relaxed);
            if ((int)(kit_retire_pos - read) > 0) {
                atomic_store_explicit(&read_pos, kit_retire_pos, memory_order_release);
            }
            for (unsigned i = 0; i < KIT_VOICES; ++i) voices[i].remaining = 0;
            atomic_store_explicit(&active_voices, 0, memory_order_relaxed);
        }
        atomic_store_explicit(&kit_clear_req, 0, memory_order_release);
    }
    if (n > APP_BLOCK) n = APP_BLOCK;
    kit_render(kit_block_buf, n);
}

#endif
