#include "../../src/waveform.h"
#include <assert.h>

int main(void)
{
    cb_waveform wave;
    int16_t pcm[401] = {0};
    pcm[0] = INT16_MIN;
    pcm[2] = INT16_MAX;
    pcm[400] = -1234;
    cb_waveform_begin(&wave, 401);
    assert(cb_waveform_append(&wave, pcm, 1));
    assert(!cb_waveform_ready(&wave));
    assert(!cb_waveform_append(&wave, pcm, 401));
    assert(wave.received == 1);
    assert(cb_waveform_append(&wave, pcm + 1, 400));
    assert(cb_waveform_ready(&wave));
    assert(wave.columns == 200);
    assert(wave.peaks[0].low == INT16_MIN && wave.peaks[0].high == INT16_MAX);
    assert(wave.peaks[199].low == -1234 && wave.peaks[199].high == 0);

    cb_waveform_begin(&wave, 1);
    assert(!cb_waveform_append(&wave, NULL, 1));
    assert(cb_waveform_append(&wave, &pcm[400], 1));
    assert(wave.columns == 1 && cb_waveform_ready(&wave));
    assert(wave.peaks[0].low == -1234 && wave.peaks[0].high == -1234);

    cb_waveform_begin(&wave, 0);
    assert(cb_waveform_append(&wave, NULL, 0));
    assert(!cb_waveform_ready(&wave));
    return 0;
}
