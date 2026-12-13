#include "editor_view.h"
#include <stdio.h>

enum { BLACK = 0x090c0e, WHITE = 0xf3f1e8, GREY = 0xaab1b1, DIM = 0x596366,
       DARK = 0x313a3c, BLUE = 0x50bcff, GREEN = 0x53e6aa };

static int marker_x(unsigned position)
{
    return 10 + (int)(219 * position / 1000);
}

void cb_draw_editor(const cb_display *d, const cb_waveform *wave,
                    const cb_editor_view *v)
{
    char label[24];
    d->fill(0, 0, 240, 240, BLACK);
    snprintf(label, sizeof label, "TRACK %02u", v->track);
    d->text(10, 8, 14, label, GREY);
    snprintf(label, sizeof label, "SLOT %03u", v->slot);
    d->text(150, 8, 14, label, GREY);
    d->text(9, 30, 29, v->name, WHITE);

    if (!cb_waveform_ready(wave)) {
        d->text(10, 98, 20, "Waiting for sample", GREY);
        return;
    }
    const int start = marker_x(v->start), end = marker_x(v->end);
    const unsigned focus = v->editing_end ? v->end : v->start;
    const uint32_t accent = v->editing_end ? GREEN : BLUE;
    const int mid = 108;
    d->fill(10, mid, 220, 1, DARK);
    for (int x = 0; x < 220; ++x) {
        cb_peak p = wave->peaks[x * wave->columns / 220];
        int top = mid - (int32_t)p.high * 37 / 32768;
        int bottom = mid - (int32_t)p.low * 37 / 32768;
        int sx = 10 + x;
        d->fill(sx, top, 1, bottom - top + 1, sx >= start && sx <= end ? WHITE : DIM);
    }
    d->fill(start, 66, 2, 83, BLUE);
    d->fill(start, 66, 7, 3, BLUE);
    d->fill(end - 1, 66, 2, 83, GREEN);
    d->fill(end - 6, 66, 7, 3, GREEN);
    d->fill(10, 151, 220, 1, DARK);
    for (int tick = 0; tick <= 16; ++tick)
        d->fill(10 + tick * 219 / 16, 151, 1, tick % 4 ? 3 : 6, DIM);
    d->fill(start, 150, end - start + 1, 2, accent);
    d->text(10, 169, 18, v->editing_end ? "END" : "START", accent);
    snprintf(label, sizeof label, "%u.%u%%", focus / 10, focus % 10);
    d->text(101, 161, 30, label, WHITE);
    d->fill(10, 202, 220, 1, DARK);

    /* The labels follow the physical white keys in order, left to right. */
    const char *keys[] = {"C", "D", "E", "F", "G"};
    const char *actions[] = {"Start", "End", "-", "+", "Play"};
    const uint32_t colours[] = {BLUE, GREEN, GREY, GREY, WHITE};
    for (int i = 0; i < 5; ++i) {
        int x = 10 + i * 45;
        d->text(x, 207, 11, keys[i], colours[i]);
        d->text(x, 221, 14, actions[i], colours[i]);
    }
}
