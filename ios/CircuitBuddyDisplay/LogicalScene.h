/* SPDX-License-Identifier: MPL-2.0 */
#pragma once
#include "LogicalState.h"

/* Landscape design coordinates; labels are single-line, fitted to width. */
enum { CB_SCENE_W = 844, CB_SCENE_H = 390 };
typedef struct {
    void *ctx;
    void (*box)(void *, float x, float y, float w, float h, float radius, unsigned rgb);
    void (*label)(void *, float x, float y, float width, float size, unsigned rgb, const char *text);
    void (*arc)(void *, float cx, float cy, float radius, float from, float to, unsigned rgb);
    void (*polygon)(void *, const float *xy, unsigned count, unsigned rgb);
    float (*text_width)(void *, float size, const char *text);
    void (*stroke)(void *, const float *xy, unsigned count, float width, unsigned rgb);
} CBCanvas;

void cb_draw_scene(const CBCanvas *canvas, const CBLogicalState *state, bool song);
