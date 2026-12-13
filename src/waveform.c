#include "waveform.h"

void cb_waveform_begin(cb_waveform *wave, uint32_t frames)
{
    *wave = (cb_waveform){0};
    wave->total_frames = frames;
    wave->columns = frames < CB_WAVE_COLUMNS ? (uint16_t)frames : CB_WAVE_COLUMNS;
    for (unsigned i = 0; i < wave->columns; ++i)
        wave->peaks[i] = (cb_peak){INT16_MAX, INT16_MIN};
}

bool cb_waveform_append(cb_waveform *wave, const int16_t *pcm, size_t frames)
{
    if ((frames && !pcm) || frames > wave->total_frames - wave->received)
        return false;

    for (size_t i = 0; i < frames; ++i) {
        size_t col = (uint64_t)wave->received * wave->columns / wave->total_frames;
        cb_peak *peak = &wave->peaks[col];
        if (pcm[i] < peak->low)
            peak->low = pcm[i];
        if (pcm[i] > peak->high)
            peak->high = pcm[i];
        ++wave->received;
    }
    return true;
}

bool cb_waveform_ready(const cb_waveform *wave)
{
    return wave->total_frames && wave->received == wave->total_frames;
}
