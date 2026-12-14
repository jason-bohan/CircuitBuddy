/* SPDX-License-Identifier: MPL-2.0 */
#pragma once
#include <stdint.h>

/* The UI enables capture only for the mixer. The audio callback owns the
 * envelopes and publishes both sides together in one aligned 32-bit word. */
static volatile uint32_t meter_enabled, meter_stereo;

static float meter_envelope(float held, uint32_t peak, float release){
    float falling=held*release;
    return falling>peak?falling:(float)peak;
}

static void meter_capture(const int32_t *pcm,unsigned frames){
    static float left,right;
    if(!meter_enabled){
        left=right=0;
        meter_stereo=0;
        return;
    }
    uint32_t peak[2]={0,0};
    for(unsigned i=0;i<frames;i++){
        for(unsigned ch=0;ch<2;ch++){
            int32_t sample=*pcm++;
            uint32_t magnitude=sample<0?0u-(uint32_t)sample:(uint32_t)sample;
            if(magnitude>peak[ch])peak[ch]=magnitude;
        }
    }
    /* Immediate attack, about 36 dB per second of fall at 44.1 kHz. */
    float release=1.0f-frames*(4.14f/44100.0f);
    if(release<0)release=0;
    left=meter_envelope(left,peak[0],release);
    right=meter_envelope(right,peak[1],release);
    /* Signed 24-bit PCM -> unsigned peak at 15-bit precision. */
    unsigned l=left>=8388608.f?32768u:(unsigned)left>>8;
    unsigned r=right>=8388608.f?32768u:(unsigned)right>>8;
    meter_stereo=l|(r<<16);
}
