/* Browser-rendering adapter. The DSP and gate ownership still come from firmware/bass.h. */
#include <stdint.h>
#include "fastmath.h"

static float cb_inc[75];
static uint64_t rendered_frames;
static unsigned plat_ms(void) { return (unsigned)(rendered_frames * 10u / 441u); }
#include "../firmware/bass.h"

#define RENDER_FRAMES 128u
static float output[RENDER_FRAMES];
static int ready;

/* Each WebAssembly instance has its own memory; init never clears a live gate. */
unsigned bass_web_init(void) {
    if (!ready) {
        for (unsigned i = 0; i < 75; i++)
            cb_inc[i] = 128.0f * 440.0f / BASS_RATE * fm_exp2f(((int)i + 29 - 69) / 12.0f);
        bass_load(BASS_TRACK_TWO_SLOT, (const uint8_t[]){62, 38, 0, 0}, 4);
        ready = 1;
    }
    return (unsigned)BASS_RATE;
}

unsigned bass_web_cutoff(void) {
    return bass_lane[BASS_TRACK_TWO_SLOT].patch.cutoff;
}

int bass_web_set_cutoff(unsigned cutoff) {
    if (!ready || cutoff > 127) return 0;
    bass_lane[BASS_TRACK_TWO_SLOT].patch.cutoff = (uint8_t)cutoff;
    return 1;
}

unsigned bass_web_resonance(void) {
    return bass_lane[BASS_TRACK_TWO_SLOT].patch.resonance;
}

int bass_web_set_resonance(unsigned resonance) {
    if (!ready || resonance > 127) return 0;
    bass_lane[BASS_TRACK_TWO_SLOT].patch.resonance = (uint8_t)resonance;
    return 1;
}

static int key_owner(unsigned pitch, unsigned owner) {
    return ready && pitch >= 29 && pitch <= 103 && owner && owner <= 128 && !(owner & (owner - 1));
}

int bass_web_note_on(unsigned pitch, unsigned velocity, unsigned owner) {
    if (!key_owner(pitch, owner) || !velocity || velocity > 127) return 0;
    bass_note(BASS_TRACK_TWO_SLOT, pitch, velocity, owner);
    return 1;
}

int bass_web_note_off(unsigned pitch, unsigned owner) {
    if (!key_owner(pitch, owner) || !(bass_lane[BASS_TRACK_TWO_SLOT].owners[pitch - 29] & owner)) return 0;
    bass_note(BASS_TRACK_TWO_SLOT, pitch, 0, owner);
    return 1;
}

float *bass_web_render(unsigned frames) {
    if (!ready || !frames || frames > RENDER_FRAMES) return 0;
    bass_block(frames);
    for (unsigned i = 0; i < frames; i++) output[i] = bass_sample();
    rendered_frames += frames;
    return output;
}
