/* Build instructions in docs/ORGAN_ENGINE.md. Buffers are planar. */
#include "../firmware/organ.h"
static Organ engine;
static float output[2][128];
void init(unsigned rate) { organ_init(&engine, rate); }
void patch(unsigned stops, unsigned speed) { organ_patch(&engine, stops, speed); }
void key_on(uint32_t token, unsigned note, unsigned velocity) { organ_on(&engine, token, note, velocity); }
void key_off(uint32_t token) { organ_off(&engine, token); }
float *render(unsigned frames) {
    if (frames > 128) frames = 128;
    for (unsigned i = 0; i < frames; ++i) organ_frame(&engine, &output[0][i], &output[1][i]);
    return output[0];
}
