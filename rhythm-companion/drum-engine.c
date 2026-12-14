/* CircuitBuddy Rhythm kit. One instance serves one logical kit. The caller
 * keeps PCM immutable from accepted enqueue until the voice finishes or clears.
 * Native tests and the WebAssembly AudioWorklet build use these same entry points. */
#include <stdint.h>
#include <stdatomic.h>

enum { KIT_VOICES = 8, KIT_QUEUE = 32 };
_Static_assert(ATOMIC_INT_LOCK_FREE == 2, "The audio queue needs lock-free unsigned atomics");
struct voice {
    const int16_t *pcm;
    uint32_t remaining;
    uint8_t velocity;
    uint16_t coeff;  /* one-pole low-pass in Q15; KIT_OPEN bypasses the filter */
    int32_t state;
};
/* Stable tone parameter IDs carried by a hit packet. Each hit resolves its own
 * values (the sound's base edit, or a lock on that one hit), so a voice never
 * reads shared state and an unlocked neighbour renders exactly as before. */
enum { KIT_START = 1, KIT_CUTOFF = 2, KIT_OPEN = 32768 };
static struct voice voices[KIT_VOICES];
static struct voice hits[KIT_QUEUE];
static atomic_uint write_pos, read_pos, active_voices;
/* Oldest to newest. Scanning eight entries keeps hit cost bounded even
 * after long sessions, and retired voices can be reused immediately. */
static uint8_t order[KIT_VOICES] = {0,1,2,3,4,5,6,7};

/* Consumer only, between blocks. Quiesce the producer before retiring a pack. */
void kit_clear(void) {
    unsigned end = atomic_load_explicit(&write_pos, memory_order_acquire);
    atomic_store_explicit(&read_pos, end, memory_order_release);
    atomic_store_explicit(&active_voices, 0, memory_order_relaxed);
    for (unsigned i = 0; i < KIT_VOICES; ++i) voices[i].remaining = 0;
}
unsigned kit_active(void) {
    return atomic_load_explicit(&active_voices, memory_order_relaxed);
}
/* start 0-127 skips that many 128ths of the sample; cutoff 127 is open (bit-exact
 * with the unfiltered path), lower values darken along a squared curve. */
int kit_hit_tone(const int16_t *pcm, uint32_t frames, unsigned velocity,
                 unsigned start, unsigned cutoff) {
    if (!pcm || !frames || !velocity || velocity > 127 || start > 127 || cutoff > 127) return 0;
    uint32_t skip = (frames >> 7) * start + (((frames & 127) * start) >> 7); /* floor(frames*start/128) */
    unsigned write = atomic_load_explicit(&write_pos, memory_order_relaxed);
    unsigned read = atomic_load_explicit(&read_pos, memory_order_acquire);
    if (write - read >= KIT_QUEUE) return 0;
    hits[write % KIT_QUEUE] = (struct voice){pcm + skip, frames - skip, (uint8_t)velocity,
                                             (uint16_t)((cutoff + 1) * (cutoff + 1) * 2), 0};
    atomic_store_explicit(&write_pos, write + 1, memory_order_release);
    return 1;
}
int kit_hit(const int16_t *pcm, uint32_t frames, unsigned velocity) {
    return kit_hit_tone(pcm, frames, velocity, 0, 127);
}

static void start_voice(struct voice hit) {
    unsigned i = 0;
    while (i < KIT_VOICES && voices[order[i]].remaining) ++i;
    if (i == KIT_VOICES) i = 0;
    unsigned index = order[i];
    for (; i + 1 < KIT_VOICES; ++i) order[i] = order[i+1];
    order[KIT_VOICES-1] = (uint8_t)index;
    voices[index] = hit;
}

/* The pack adapter supplies up to 128 resident or memory-mapped samples.
 * An empty entry is silent. Only a verified pack may supply this table. */
struct kit_sample { const int16_t *pcm; uint32_t frames; };
/* Renderer version 2: F0 7D 43 42 58 pack sample velocity [id value]... F7,
 * with at most one Start and one cutoff pair. Version 1 packets are 9 bytes. */
int kit_receive(const uint8_t *message, unsigned length, unsigned pack,
                const struct kit_sample bank[128]) {
    if (!message || !bank || length < 9 || length > 13 || !(length & 1) || pack >= 32 ||
        message[0] != 240 || message[1] != 125 || message[2] != 67 ||
        message[3] != 66 || message[4] != 88 || message[5] != pack ||
        message[6] >= 128 || message[length-1] != 247) return 0;
    unsigned tone[3] = {0, 0, 127}, seen = 0;
    for (unsigned i = 8; i + 1 < length; i += 2) {
        unsigned id = message[i];
        if ((id != KIT_START && id != KIT_CUTOFF) || (seen & (1u << id)) || message[i+1] > 127) return 0;
        seen |= 1u << id;
        tone[id] = message[i+1];
    }
    const struct kit_sample *s = &bank[message[6]];
    return kit_hit_tone(s->pcm, s->frames, message[7], tone[KIT_START], tone[KIT_CUTOFF]);
}
void kit_render(int16_t *output, unsigned frames) {
    if (!frames) return;
    unsigned read = atomic_load_explicit(&read_pos, memory_order_relaxed);
    const unsigned end = atomic_load_explicit(&write_pos, memory_order_acquire);
    while (read != end) {
        start_voice(hits[read % KIT_QUEUE]);
        ++read;
    }
    atomic_store_explicit(&read_pos, read, memory_order_release);
    for (unsigned frame = 0; frame < frames; ++frame) {
        int32_t sum = 0;
        for (unsigned i = 0; i < KIT_VOICES; ++i) {
            struct voice *v = &voices[i];
            if (v->remaining) {
                int32_t x = *v->pcm++;
                if (v->coeff != KIT_OPEN) {
                    /* |x - state| <= 65535 and coeff <= 32258, so the product fits in 32 bits. */
                    v->state += ((x - v->state) * (int32_t)v->coeff) >> 15;
                    x = v->state;
                }
                sum += x * (int32_t)v->velocity;
                --v->remaining;
            }
        }
        sum /= 127;
        output[frame] = (int16_t)(sum < -32768 ? -32768 : sum > 32767 ? 32767 : sum);
    }
    unsigned count = 0;
    for (unsigned i = 0; i < KIT_VOICES; ++i) count += voices[i].remaining != 0;
    atomic_store_explicit(&active_voices, count, memory_order_relaxed);
}
