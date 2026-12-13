/* CircuitBuddy tonewheel organ. One state per instance. No heap or libm.
 * Key tokens identify attacks so overlapping sources can release independently. */
#ifndef CIRCUITBUDDY_ORGAN_H
#define CIRCUITBUDDY_ORGAN_H
#include <stdint.h>

#ifndef ORGAN_DELAY
#define ORGAN_DELAY 256
#endif
enum { ORGAN_VOICES = 8, ORGAN_STOPS = 5 };
static float organ_sine[257];
/* 16', 8', 4', 2 2/3', 2'. The phase accumulator runs at 16'. */
static const unsigned organ_ratios[ORGAN_STOPS] = {1, 2, 4, 6, 8};
static const uint8_t organ_stops[4][ORGAN_STOPS] = {
    {0, 8, 0, 0, 0}, {4, 8, 5, 0, 0}, {6, 8, 6, 4, 1}, {6, 8, 7, 6, 5}
};
typedef struct {
    uint32_t phase, increment, token;
    float envelope, level, last_sample, steal_tail;
    uint8_t held, partials;
} OrganVoice;
typedef struct {
    OrganVoice voices[ORGAN_VOICES];
    float delay[ORGAN_DELAY], gain[ORGAN_STOPS], target[ORGAN_STOPS];
    float rate, inv_rate, attack, release, glide, rotor_phase, rotor_hz, target_hz, motor, tail_decay;
    unsigned write_index;
} Organ;

static void organ_patch(Organ *o, unsigned stops, unsigned speed) {
    if (stops > 3) stops = 3;
    if (speed > 127) speed = 127;
    unsigned sum = 0;
    for (unsigned i = 0; i < ORGAN_STOPS; ++i) sum += organ_stops[stops][i];
    for (unsigned i = 0; i < ORGAN_STOPS; ++i)
        o->target[i] = (float)organ_stops[stops][i] / (float)sum;
    o->target_hz = 0.7f + 6.0f * speed / 127.0f;
}
static void organ_init(Organ *o, unsigned rate) {
    *o = (Organ){0};
    o->rate = (float)(rate >= 8000 && rate <= 192000 ? rate : 44100);
    o->inv_rate = 1.0f / o->rate;
    o->attack = 1.0f / (.004f * o->rate);
    o->release = 1.0f / (.018f * o->rate);
    o->glide = 1.0f / (.006f * o->rate);
    o->motor = 1.0f / (.32f * o->rate);
    o->tail_decay = 1.0f - 1.0f / (.0006f * o->rate);
    /* A table shared by the eight voices. One turn in 256 increments. */
    if (organ_sine[64] == 0) {
        float x = 1.0f, y = 0.0f;
        for (unsigned i = 0; i < 256; ++i) {
            organ_sine[i] = y;
            float next_x = .999698819f * x - .024541229f * y;
            y = .024541229f * x + .999698819f * y;
            x = next_x;
        }
    }
    organ_patch(o, 1, 0);
    for (unsigned i = 0; i < ORGAN_STOPS; ++i) o->gain[i] = o->target[i];
    o->rotor_hz = o->target_hz;
}
static void organ_off(Organ *o, uint32_t token) {
    for (unsigned i = 0; i < ORGAN_VOICES; ++i)
        if (o->voices[i].token == token) o->voices[i].held = 0;
}
static void organ_on(Organ *o, uint32_t token, unsigned note, unsigned velocity) {
    if (!velocity) { organ_off(o, token); return; }
    if (note > 127 || velocity > 127) return;
    static const float octave_zero[12] = {
        8.175799f,8.661957f,9.177024f,9.722718f,10.300861f,10.913383f,
        11.562326f,12.249857f,12.978272f,13.750000f,14.567618f,15.433853f
    };
    OrganVoice *pick = &o->voices[0];
    for (unsigned i = 0; i < ORGAN_VOICES; ++i) {
        OrganVoice *v = &o->voices[i];
        if (v->held && v->token == token) { pick = v; break; }
        if (v->held < pick->held || (v->held == pick->held && v->envelope < pick->envelope))
            pick = v;
    }
    float base = .5f * octave_zero[note % 12] * (1u << (note / 12));
    unsigned count = 0;
    while (count < ORGAN_STOPS && base * organ_ratios[count] < o->rate * .49f) ++count;
    if (!count) return;
    float tail = pick->last_sample;
    *pick = (OrganVoice){.increment=(uint32_t)(base * (4294967296.0f / o->rate)),
        .steal_tail=tail, .last_sample=tail,
        .token=token, .level=.12f * (.65f + .35f * velocity / 127.0f),
        .held=1, .partials=(uint8_t)count};
}
static float organ_wheel(uint32_t phase) {
    unsigned i = phase >> 24;
    float f = ((phase >> 8) & 65535u) / 65536.0f;
    return organ_sine[i] + f * (organ_sine[i+1] - organ_sine[i]);
}
static float organ_tap(const Organ *o, float lag) {
    unsigned whole = (unsigned)lag;
    unsigned i = (o->write_index - whole) & (ORGAN_DELAY - 1);
    return o->delay[i] + (lag - whole) * (o->delay[(i-1) & (ORGAN_DELAY-1)] - o->delay[i]);
}
static void organ_frame(Organ *o, float *left, float *right) {
    float mix = 0;
    for (unsigned k = 0; k < ORGAN_STOPS; ++k)
        o->gain[k] += o->glide * (o->target[k] - o->gain[k]);
    for (unsigned i = 0; i < ORGAN_VOICES; ++i) {
        OrganVoice *v = &o->voices[i];
        if (v->held) {
            v->envelope += o->attack;
            if (v->envelope > 1) v->envelope = 1;
        } else {
            if (v->envelope <= 0) continue;
            v->envelope -= o->release;
            if (v->envelope < 0) v->envelope = 0;
        }
        float tone = 0;
        for (unsigned k = 0; k < v->partials; ++k)
            tone += o->gain[k] * organ_wheel(v->phase * organ_ratios[k]);
        v->last_sample = tone * v->level * v->envelope + v->steal_tail;
        mix += v->last_sample;
        if (v->steal_tail > -.000001f && v->steal_tail < .000001f) v->steal_tail = 0;
        else v->steal_tail *= o->tail_decay;
        v->phase += v->increment;
    }
    o->rotor_hz += o->motor * (o->target_hz - o->rotor_hz);
    o->rotor_phase += o->rotor_hz * o->inv_rate;
    if (o->rotor_phase >= 1) o->rotor_phase -= 1;
    float position = o->rotor_phase * 256.0f;
    unsigned index = (unsigned)position;
    float pan = organ_sine[index] + (position-index) * (organ_sine[index+1]-organ_sine[index]);
    o->delay[o->write_index] = mix;
    float depth = .00028f * o->rate;
    *left  = .58f*mix + (.32f+.10f*pan) * organ_tap(o, depth*(2+pan));
    *right = .58f*mix + (.32f-.10f*pan) * organ_tap(o, depth*(2-pan));
    o->write_index = (o->write_index+1) & (ORGAN_DELAY-1);
}
#endif
