/* Host-only display driver. stdout is a list of drawing operations. */
#include "../src/editor_view.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

static void fill(int x, int y, int w, int h, uint32_t colour)
{
    printf("fill %d %d %d %d %06x\n", x, y, w, h, (unsigned)colour);
}

static void text(int x, int y, int size, const char *label, uint32_t colour)
{
    printf("text %d %d %d %06x %s\n", x, y, size, (unsigned)colour, label);
}

int main(int argc, char **argv)
{
    cb_display display = {fill, text};
    cb_editor_view view = {2, 12, "Pocket break", 125, 880, argc > 1 && !strcmp(argv[1], "end")};
    cb_waveform wave;
    /* Synthetic kick, snare and hats make this preview reproducible. */
    const int length = 16000;
    uint32_t noise = 1;
    cb_waveform_begin(&wave, length);
    for (int i = 0; i < length; ++i) {
        noise = noise * 1664525u + 1013904223u;
        int beat = i / 2000;
        double t = (i % 2000) / 8000.0;
        double hiss = 2.0 * (noise >> 8) / 16777216.0 - 1.0;
        double hit = beat % 2 ? hiss * (beat % 4 == 3 ? 0.68 : 0.30) * exp(-42*t)
                              : sin(t*340 + 4*sin(t*58)) * exp(-22*t);
        int16_t sample = (int16_t)(hit * 32000);
        if (!cb_waveform_append(&wave, &sample, 1)) return 1;
    }
    cb_draw_editor(&display, &wave, &view);
    return 0;
}
