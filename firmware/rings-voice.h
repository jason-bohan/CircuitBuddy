#ifndef CB_RINGS_VOICE_H
#define CB_RINGS_VOICE_H

#include <math.h>
#include <stdbool.h>
#include <stdint.h>

/* Isolated 44.1 kHz Modal candidate. Calls belong to a single render owner.
 * This is not an engine route or a replacement for Rhythm's Track 8 Rings. */
enum { RINGS_RATE = 44100, RINGS_VOICES = 2, RINGS_PARTIALS = 4,
       RINGS_WINDOW = 256, RINGS_QUIET_WINDOWS = 8 };
#define RINGS_VOICE_PI 3.14159265358979323846f

typedef struct {
    float damping, position, brightness; /* 0 to 1, sampled at strike time */
} RingsTimbre;

typedef struct {
    float c, r2, y, previous;
} RingsPartial;

typedef struct {
    RingsPartial partial[RINGS_PARTIALS];
    uint32_t id; /* zero means free; a nonzero token identifies one strike */
    uint32_t release_frames;
    float gain, peak;
    uint8_t quiet_windows;
    bool held, gated;
} RingsVoice;

typedef struct { RingsVoice voice[RINGS_VOICES]; } RingsModal;

static inline bool rings_in_range(float x) {
    return x >= 0.f && x <= 1.f;
}

static inline bool rings_strike(RingsModal *m, uint32_t id, unsigned pitch,
                                unsigned velocity, RingsTimbre p) {
    static const float ratios[] = {1.f, 2.013f, 3.029f, 4.097f};
    static const float weights[] = {1.f, .35f, .18f, .1f};
    static const float decay[] = {1.f, .45f, .26f, .16f};
    if (!id || pitch > 127 || velocity == 0 || velocity > 127 ||
        !rings_in_range(p.damping) || !rings_in_range(p.position) ||
        !rings_in_range(p.brightness)) return false;
    RingsVoice *v = 0;
    for (unsigned i = 0; i < RINGS_VOICES; ++i) {
        if (m->voice[i].id == id) return false;
        if (!m->voice[i].id && !v) v = &m->voice[i];
    }
    if (!v) return false; /* Never displace an audible tail or a held note. */
    *v = (RingsVoice){.id = id, .gain = 1.f, .held = true};
    const float fundamental = 440.f * exp2f(((float)pitch - 69.f) / 12.f);
    const float rolloff = .2f + .8f * p.brightness;
    const float level = .22f * (float)velocity / 127.f;
    float brightness = 1.f;
    for (unsigned i = 0; i < RINGS_PARTIALS; ++i, brightness *= rolloff) {
        const float f = fundamental * ratios[i];
        if (f >= .46f * RINGS_RATE) continue;
        const float a = 2.f * RINGS_VOICE_PI * f / RINGS_RATE;
        const float radius = expf(-1.f / (RINGS_RATE * decay[i] *
                                          (.09f + .91f * (1.f - p.damping))));
        const float weight = level * weights[i] * brightness *
                             sinf(RINGS_VOICE_PI * (float)(i + 1) * p.position);
        v->partial[i] = (RingsPartial){2.f * radius * cosf(a), radius * radius,
                                      weight * radius * sinf(a), 0.f};
    }
    return true;
}

/* Live key-up lets the resonator ring. A sequenced gate applies a short ramp
 * to the addressed strike only; it can also damp a tail already released. */
static inline void rings_release(RingsModal *m, uint32_t id, bool damp) {
    if (!id) return;
    for (unsigned i = 0; i < RINGS_VOICES; ++i) {
        RingsVoice *v = &m->voice[i];
        if (v->id != id) continue;
        v->held = false;
        v->gated |= damp;
        return;
    }
}

static inline void rings_panic(RingsModal *m) {
    *m = (RingsModal){0};
}

/* Render mono (overwrite the destination). No allocation or coefficient
 * updates here. Quiet detection counts samples, not host render calls. */
static inline void rings_render(RingsModal *m, float *out, unsigned frames) {
    for (unsigned i = 0; i < frames; ++i) {
        float mix = 0.f;
        for (unsigned j = 0; j < RINGS_VOICES; ++j) {
            RingsVoice *v = &m->voice[j];
            if (!v->id) continue;
            float sum = 0.f;
            for (unsigned k = 0; k < RINGS_PARTIALS; ++k) {
                RingsPartial *r = &v->partial[k];
                const float y = r->y;
                sum += y;
                r->y = r->c * y - r->r2 * r->previous;
                r->previous = y;
            }
            if (v->gated) v->gain *= .99622786f;
            const float sample = sum * v->gain;
            mix += sample;
            if (v->held) continue;
            const float magnitude = fabsf(sample);
            if (magnitude > v->peak) v->peak = magnitude;
            if ((++v->release_frames & (RINGS_WINDOW - 1u)) == 0) {
                /* -80 dBFS for eight complete windows before reclaiming. */
                v->quiet_windows = v->peak < .0001f ? v->quiet_windows + 1 : 0;
                v->peak = 0.f;
            }
            if (v->quiet_windows >= RINGS_QUIET_WINDOWS ||
                v->release_frames >= 12u * RINGS_RATE || v->gain < 1.e-6f)
                v->id = 0;
        }
        out[i] = mix;
    }
}

#undef RINGS_VOICE_PI
#endif
