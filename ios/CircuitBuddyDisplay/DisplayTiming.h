/* SPDX-License-Identifier: MPL-2.0 */
#pragma once
#include "LogicalState.h"

enum { CB_TIME_PAGE, CB_TIME_SCAN, CB_TIME_PADS, CB_TIME_PLAYING, CB_TIME_FIELDS };
enum { CB_TIME_HIDDEN = -1 };
typedef struct { int value[CB_TIME_FIELDS]; } CBTimingValues;

/* Use Song's explicit PLAYING/STOPPED label. The Live view exposes different
 * controls depending on the page. A hidden control cannot yield a draw sample. */
static inline CBTimingValues cb_timing_values(const CBLogicalState *s, bool song) {
    bool live = s->logical && !song;
    return (CBTimingValues){{
        live ? s->page : CB_TIME_HIDDEN,
        live && s->page == 0 && s->has_engine ? s->scan : CB_TIME_HIDDEN,
        live && s->page == 11 ? s->kit_held : CB_TIME_HIDDEN,
        s->logical && song ? (int)s->playing : CB_TIME_HIDDEN
    }};
}

typedef struct { double received, decode_start, decode_end; } CBDecodeTimes;
typedef struct {
    CBTimingValues drawn, decoded;
    bool baseline, pending[CB_TIME_FIELDS];
    unsigned superseded[CB_TIME_FIELDS];
    CBDecodeTimes times[CB_TIME_FIELDS];
} CBDisplayTiming;

static inline void cb_timing_decoded(CBDisplayTiming *t, CBTimingValues next, CBDecodeTimes times) {
    if (!t->baseline) return;
    for (unsigned i = 0; i < CB_TIME_FIELDS; i++) {
        int old = t->decoded.value[i], value = next.value[i];
        if (value == old) continue;
        if (t->pending[i]) t->superseded[i]++;
        t->pending[i] = value != CB_TIME_HIDDEN && old != CB_TIME_HIDDEN &&
            t->drawn.value[i] != CB_TIME_HIDDEN && t->drawn.value[i] != value;
        if (t->pending[i]) t->times[i] = times;
    }
    t->decoded = next;
}

/* A real draw establishes the baseline, including the first draw after a
 * reconnect or local Song/Live toggle. Consume each pending time only once. */
static inline void cb_timing_did_draw(CBDisplayTiming *t, CBTimingValues values) {
    *t = (CBDisplayTiming){.drawn = values, .decoded = values, .baseline = true};
}
