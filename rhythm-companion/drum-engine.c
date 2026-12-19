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
    uint8_t velocity, cutoff, drive; /* cutoff 127 bypasses the low-pass */
    int32_t lp;               /* one-pole state, sample << 8 */
#ifdef CB_KIT_AUDITION_FX
    uint32_t hp_alpha;
    int32_t hp;
    uint8_t trim;             /* 127 is unity; 0 is silence */
#endif
#ifdef KIT_PAGED_PCM
    const int16_t *const *next_page;
    const int16_t *page_end;
#endif
};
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
/* A hit may carry its own sample start (0-127 of the length) and low-pass
 * cutoff (0-127; 127 is the unfiltered original). Each voice keeps its own
 * filter state, so a lock on one hit never colours an overlapping tail. */
static int enqueue_hit(const int16_t *pcm, uint32_t frames, unsigned velocity,
                       unsigned start, unsigned cutoff, unsigned drive
#ifdef CB_KIT_AUDITION_FX
                       , unsigned highpass, unsigned trim
#endif
                       ) {
    if (!pcm || !frames || !velocity || velocity > 127 || start > 127 || cutoff > 127 || drive > 127) return 0;
    uint32_t skip = (uint32_t)((uint64_t)frames * start / 128);
    unsigned write = atomic_load_explicit(&write_pos, memory_order_relaxed);
    unsigned read = atomic_load_explicit(&read_pos, memory_order_acquire);
    if (write - read >= KIT_QUEUE) return 0;
    hits[write % KIT_QUEUE] = (struct voice){
        .pcm=pcm+skip, .remaining=frames-skip, .velocity=(uint8_t)velocity,
        .cutoff=(uint8_t)cutoff, .drive=(uint8_t)drive,
#ifdef CB_KIT_AUDITION_FX
        .hp_alpha=highpass*highpass*4u, .trim=(uint8_t)trim,
#endif
    };
    atomic_store_explicit(&write_pos, write + 1, memory_order_release);
    return 1;
}

#ifdef KIT_PAGED_PCM
enum { KIT_PCM_PAGE_FRAMES = 128, KIT_PCM_PAGE_LIMIT = 512 };
/* The adapter validates the mapped blocks before publishing the slot. Each
 * pointer names a full PCM page. The table and pages must remain immutable
 * while queued or sounding. After the consumer clears, they can be reused. */
int kit_hit_pages(const int16_t *const *pages, unsigned count, uint32_t frames,
                  unsigned velocity, unsigned start, unsigned cutoff, unsigned drive) {
    if (!pages || !frames || !velocity || velocity > 127 || start > 127 || cutoff > 127 || drive > 127
        || count > KIT_PCM_PAGE_LIMIT || (frames - 1) / KIT_PCM_PAGE_FRAMES >= count) return 0;
    const uint32_t skip = (uint32_t)((uint64_t)frames * start / 128);
    const unsigned page = skip / KIT_PCM_PAGE_FRAMES;
    const int16_t *block = pages[page];
    if (!block) return 0;
    unsigned write = atomic_load_explicit(&write_pos, memory_order_relaxed);
    unsigned read = atomic_load_explicit(&read_pos, memory_order_acquire);
    if (write - read >= KIT_QUEUE) return 0;
    hits[write % KIT_QUEUE] = (struct voice){
        .pcm=block + skip % KIT_PCM_PAGE_FRAMES, .remaining=frames - skip,
        .velocity=(uint8_t)velocity, .cutoff=(uint8_t)cutoff, .drive=(uint8_t)drive,
        .next_page=pages + page + 1, .page_end=block + KIT_PCM_PAGE_FRAMES,
#ifdef CB_KIT_AUDITION_FX
        .trim=127u,
#endif
    };
    atomic_store_explicit(&write_pos, write + 1, memory_order_release);
    return 1;
}
#endif

int kit_hit_shaped(const int16_t *pcm, uint32_t frames, unsigned velocity,
                   unsigned start, unsigned cutoff) {
    return enqueue_hit(pcm, frames, velocity, start, cutoff, 0
#ifdef CB_KIT_AUDITION_FX
                       , 0, 127
#endif
    );
}
int kit_hit(const int16_t *pcm, uint32_t frames, unsigned velocity) {
    return kit_hit_shaped(pcm, frames, velocity, 0, 127);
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
int kit_receive(const uint8_t *message, unsigned length, unsigned pack,
                const struct kit_sample bank[128]) {
    /* 9 bytes plain, 11 with Start/Cutoff, 12 with additional voice Drive. */
    if (!message || !bank || (length != 9 && length != 11 && length != 12) || pack >= 32 ||
        message[0] != 240 || message[1] != 125 || message[2] != 67 ||
        message[3] != 66 || message[4] != 88 || message[5] != pack ||
        message[6] >= 128 || message[length-1] != 247) return 0;
    const struct kit_sample *s = &bank[message[6]];
    if (length >= 11) return enqueue_hit(s->pcm, s->frames, message[7], message[8], message[9],
                                         length == 12 ? message[10] : 0
#ifdef CB_KIT_AUDITION_FX
                                         , 0, 127
#endif
    );
    return kit_hit(s->pcm, s->frames, message[7]);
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
#ifdef KIT_PAGED_PCM
                /* Only cross to a fresh page when another PCM frame exists. */
                if (v->remaining > 1 && v->next_page && v->pcm == v->page_end) {
                    v->pcm = *v->next_page++;
                    v->page_end = v->pcm + KIT_PCM_PAGE_FRAMES;
                }
#endif
#ifdef CB_KIT_AUDITION_FX
                if (v->hp_alpha) {
                    /* High-pass = dry minus the per-voice low-pass. At zero the
                     * bypass is bit exact and existing performance voices are unchanged. */
                    v->hp += (int32_t)(((int64_t)(x * 256 - v->hp) * v->hp_alpha) >> 16);
                    x -= v->hp / 256;
                }
#endif
                if (v->cutoff < 127) {
                    /* Coefficient (c+1)^2/16384 of full scale: a quadratic sweep, dark at 0. */
                    int32_t alpha = (v->cutoff + 1) * (v->cutoff + 1) * 4;
                    v->lp += (int32_t)(((int64_t)(x * 256 - v->lp) * alpha) >> 16);
                    x = v->lp / 256;
                }
                if (v->drive) {
                    /* Parallel distortion per voice, after its filter and before velocity. */
                    int32_t wet = x * 4;
                    wet = wet < -32768 ? -32768 : wet > 32767 ? 32767 : wet;
                    x += (wet - x) * v->drive / 127;
                }
#ifdef CB_KIT_AUDITION_FX
                if(v->trim!=127u)x=x*(int32_t)v->trim/127;
#endif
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
