/* SPDX-License-Identifier: MPL-2.0 */
#include "DisplayFrame.h"
#include <string.h>

static bool apply_fragment(CBDisplayFrame *f) {
    const uint8_t *p = f->message;
    const uint8_t header[] = {0xf0, 0x7d, 'F', 'S', 1};
    /* F7 is consumed by the stream parser. Validate every run before painting. */
    if (f->used < 13 || (f->used - 9) % 4 || memcmp(p, header, sizeof header)) return false;
    unsigned y = p[5] + 128u * p[6], x = p[7] + 128u * p[8], end = x;
    if (y >= CB_SIDE || x >= CB_SIDE) return false;
    for (size_t i = 9; i < f->used; i += 4) {
        end += p[i];
        if (!p[i] || p[i+3] > 3 || end > CB_SIDE) return false;
    }
    for (size_t i = 9; i < f->used; i += 4) {
        unsigned c = p[i+1] | (p[i+2] << 7) | (p[i+3] << 14);
        unsigned r = c >> 11, g = (c >> 5) & 63, b = c & 31;
        const uint8_t rgbx[4] = {(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2), 255};
        for (unsigned n = 0; n < p[i]; n++, x++) {
            memcpy(f->rgbx[y][x], rgbx, sizeof rgbx);
            uint8_t *seen = &f->received[y][x / 8], mask = 1u << (x % 8);
            if (!(*seen & mask)) { *seen |= mask; f->pixel_count++; }
        }
    }
    return true;
}

bool cb_display_receive(CBDisplayFrame *f, const uint8_t *bytes, size_t count) {
    bool changed = false;
    for (size_t i = 0; i < count; i++) {
        uint8_t b = bytes[i];
        if (b >= 0xf8) continue; /* MIDI real-time can interleave SysEx. */
        if (b == 0xf0) { f->used = 1; f->message[0] = b; }
        else if (b == 0xf7) { changed |= apply_fragment(f); f->used = 0; }
        else if ((b & 0x80) || f->used == sizeof f->message) f->used = 0;
        else if (f->used) f->message[f->used++] = b;
    }
    return changed;
}

CBDisplayLayout cb_display_layout(const CBDisplayFrame *f) {
    /* The pages in phone-display.h have different title inks. An unfamiliar
       header falls back to the complete square picture, including all its labels. */
    unsigned mint = 0, sky = 0, violet = 0;
    for (unsigned y = 0; y < 25; y++) for (unsigned x = 5; x < 210; x++) {
        const uint8_t *p = f->rgbx[y][x];
        if (p[0] == 115 && p[1] == 219 && p[2] == 189) mint++;
        if (p[0] == 123 && p[1] == 199 && p[2] == 247) sky++;
        if (p[0] == 214 && p[1] == 174 && p[2] == 255) violet++;
    }
    if (mint >= 8 && !sky && !violet) return CB_WAVEFORM;
    if (sky >= 8 && !mint && !violet) return CB_JACQUARD;
    if (violet >= 8 && !mint && !sky) return CB_PIANO_ROLL;
    return CB_SQUARE;
}

int cb_display_step(const CBDisplayFrame *frame) {
    for (int step = 0; step < 16; step++)
        if (frame->rgbx[205][8+14*step][0] > 200) return step;
    return -1;
}
