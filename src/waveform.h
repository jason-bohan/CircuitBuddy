#ifndef CIRCUITBUDDY_WAVEFORM_H
#define CIRCUITBUDDY_WAVEFORM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define CB_WAVE_COLUMNS 200

typedef struct {
    int16_t low;
    int16_t high;
} cb_peak;

typedef struct {
    cb_peak peaks[CB_WAVE_COLUMNS];
    uint32_t total_frames;
    uint32_t received;
    uint16_t columns;
} cb_waveform;

void cb_waveform_begin(cb_waveform *wave, uint32_t frames);
/* Accept a whole block or reject it without changing the preview. */
bool cb_waveform_append(cb_waveform *wave, const int16_t *pcm, size_t frames);
bool cb_waveform_ready(const cb_waveform *wave);

#endif
