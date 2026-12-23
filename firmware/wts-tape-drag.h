/* SPDX-License-Identifier: MPL-2.0 */
/* WTS Tape Drag on the FM-1 (#519). On the WTS page, press LFO while an FM-1 key (or its arp)
 * holds a note on the focused WTS lane: every note on that lane bends 300 cents down, like a
 * slowing tape, and glides back when LFO is released. Same depth and ~32 ms glide as the browser
 * (web/jacquard.js setTapeDrag). Only the wavetable read speed bends: envelopes, the sequencer,
 * tempo and the other lanes keep their clock. app.c cb_wts_drag_input() owns the LFO press, so
 * that press never opens the Visualizer; with no WTS key held, LFO works as before. */
#define WTS_DRAG_RATIO 0.84089642f  /* 2^(-300/1200) */
#define WTS_DRAG_GLIDE 0.00070838f  /* one pole, 1 - e^(-1 / (0.032 s * 44100)) */
static volatile uint8_t wts_drag_held, wts_drag_lane;  /* lane: 0 primary WTS (track 2), 1..6 assigned */
static float wts_drag = 1.f;

/* Once per output sample. Returns the read-speed factor for the dragged lane. */
static inline float wts_drag_step(void){
    const float goal = wts_drag_held ? WTS_DRAG_RATIO : 1.f;
    if(wts_drag != goal){
        wts_drag += (goal - wts_drag) * WTS_DRAG_GLIDE;
        if(fm_fabsf(wts_drag - goal) < .00001f) wts_drag = goal;
    }
    return wts_drag;
}

/* True while an FM-1 key or its arp holds a note on this WTS lane (wts_live is keyboard-only). */
static int wts_drag_lane_keyed(unsigned lane){
    if(lane > 6) return 0;
    for(unsigned p = 0; p < 75; p++) if(wts_live[lane][p]) return 1;
    return 0;
}
