/* Chord engine unit test (firmware/chord.h), standalone:
 * cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined tests/firmware/chord_test.c -lm -o /tmp/chord && /tmp/chord */
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static float cb_inc[75];
#include "../../firmware/chord.h"

static float render(unsigned frames, float *peak) {
    float energy = 0; *peak = 0;
    for (unsigned done = 0; done < frames; done += 64) {
        chord_block(64);
        for (unsigned i = 0; i < 64; i++) {
            float s = chord_sample();
            assert(s == s);   /* no NaN */
            energy += s * s; if (fabsf(s) > *peak) *peak = fabsf(s);
        }
    }
    return sqrtf(energy / frames);
}

static void test_chord_shapes(void) {
    struct chord_patch p = {0, 0, 0, 80};
    uint8_t n[4];
    assert(chord_notes(60, &p, n) == 3 && n[0] == 60 && n[1] == 64 && n[2] == 67);   /* C major */
    p.quality = 1; assert(chord_notes(60, &p, n) == 3 && n[1] == 63);              /* C minor */
    p.quality = 3; assert(chord_notes(60, &p, n) == 4 && n[3] == 71);              /* Cmaj7 */
    p.quality = 9; assert(chord_notes(60, &p, n) == 4 && n[3] == 74);              /* Cadd9 */
    p.quality = 3; p.voicing = 1; chord_notes(60, &p, n); assert(n[1] == 76);       /* Open: 3rd up an octave */
    p.voicing = 2; chord_notes(60, &p, n); assert(n[2] == 55);                      /* Drop 2: 5th down */
    p.voicing = 3; chord_notes(60, &p, n); assert(n[0] == 48 && n[3] == 83);        /* Wide */
    p.quality = 0; p.voicing = 3; chord_notes(30, &p, n); assert(n[0] >= 29);      /* folds into range */
    p.quality = 2; p.voicing = 0; chord_notes(100, &p, n); for (int i = 0; i < 4; i++) assert(n[i] <= 103);
    p.quality = 200; assert(chord_notes(60, &p, n) == 3);                           /* bad quality → Maj */
}

static void test_sound(void) {
    for (unsigned i = 0; i < 75; i++) cb_inc[i] = 128.0f * 440.0f / 44100.0f * powf(2.0f, ((int)i + 29 - 69) / 12.0f);
    float peak, rms;
    assert(render(4410, &peak) == 0);                         /* silence with nothing held */
    chord_lane[2].patch = (struct chord_patch){3, 0, 0, 90};  /* Maj7 */
    chord_note(2, 60, 100, 1);
    rms = render(8820, &peak);
    assert(rms > .01f && peak < 1.0f);                        /* audible, not clipping */
    assert(chord_active_count == 4);                          /* four notes, four voices */
    unsigned voices_before[CHORD_VOICES]; memcpy(voices_before, chord_active, sizeof voices_before);
    render(4410, &peak);
    assert(!memcmp(voices_before, chord_active, sizeof voices_before));   /* held notes keep their voices */
    chord_note(2, 67, 100, 1);                                /* a second chord: eight voices */
    render(4410, &peak);
    assert(chord_active_count == 8 && peak < 1.0f);
    chord_release(1);
    render(44100, &peak);                                     /* the release tail */
    render(4410, &peak);
    assert(peak < 1e-3f && chord_active_count == 0);          /* then silence, and the voices are free */
}

static void test_strum(void) {
    chord_lane[0].patch = (struct chord_patch){0, 0, 2, 90};  /* Slow up: 40 ms per note */
    chord_note(0, 60, 120, 1);
    chord_block(64);
    unsigned delays[3] = {0}, k = 0;
    for (unsigned i = 0; i < chord_active_count; i++)
        if (chord_voices[chord_active[i]].slot == 1) delays[k++] = chord_voices[chord_active[i]].delay;
    assert(k == 3);
    unsigned lo = delays[0] < delays[1] ? delays[0] : delays[1]; lo = lo < delays[2] ? lo : delays[2];
    unsigned hi = delays[0] > delays[1] ? delays[0] : delays[1]; hi = hi > delays[2] ? hi : delays[2];
    assert(lo == 0 && hi == 2 * 1764);                        /* notes start 0, 40 and 80 ms apart */
    chord_release(1);
}

int main(void) {
    assert(chord_slot == 6 && !strcmp(chord_quality_name[3], "Maj7") && !strcmp(chord_voicing_name[2], "Drop 2") && !strcmp(chord_strum_name[0], "Off"));
    test_chord_shapes();
    test_sound();
    test_strum();
    puts("Chord engine: shapes, voicings, sound, voice stability, release and strum passed.");
    return 0;
}
