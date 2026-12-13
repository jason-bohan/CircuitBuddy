#ifndef CIRCUITBUDDY_EDITOR_VIEW_H
#define CIRCUITBUDDY_EDITOR_VIEW_H

#include "waveform.h"

/* Logical pixels on the 240-square FM-1. Colours are 0xRRGGBB. */
typedef struct {
    void (*fill)(int x, int y, int width, int height, uint32_t colour);
    void (*text)(int x, int y, int pixel_size, const char *label, uint32_t colour);
} cb_display;

typedef struct {
    unsigned track, slot;       /* user-facing numbers */
    const char *name;           /* short display name fitted by the text backend */
    unsigned start, end;        /* permille of the full sample, 0..1000 */
    bool editing_end;
} cb_editor_view;

void cb_draw_editor(const cb_display *display, const cb_waveform *wave,
                    const cb_editor_view *view);
#endif
