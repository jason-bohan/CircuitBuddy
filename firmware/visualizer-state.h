/* SPDX-License-Identifier: MPL-2.0 */
/* Visualizer state (Next playable slice 2; drawing in visualizer-panel.h).
 *
 * The Visualizer is a local screen choice, not a page and not a transport
 * mode (docs/ONE_INSTRUMENT_DESIGN.md). It is an overlay like the master
 * mixer: cb_page and every value of the page underneath stay as they are,
 * so LFO back returns to the exact page, Kick Trim markers included.
 *
 * Its position comes only from the MIDI clock the FM-1 already receives:
 * Start (FA) rewinds to bar 1, each clock pulse (F8) counts while transport
 * is confirmed running, Stop (FC) holds the position and Continue (FB)
 * resumes it. Idle clock while stopped does not move it. 24 pulses a beat,
 * 6 a sixteenth, 16 sixteenths a bar (4/4). */
static unsigned visualizer_open,visualizer_pulses;
#ifdef PLAT_HOST
static unsigned visualizer_blits,visualizer_px;   /* what the panel sent to the LCD since boot */
#endif
static void visualizer_clock(unsigned status,unsigned playing){
    if(status==250)visualizer_pulses=0;
    else if(status==248 && playing)visualizer_pulses++;
}
/* the sixteenth now sounding: the first pulse after Start is step 0 */
static unsigned visualizer_step(void){return visualizer_pulses?(visualizer_pulses-1)/6:0;}
/* LFO opens and closes it. No page uses LFO, so it steals no gesture. */
static unsigned visualizer_input(uint32_t push){
    if(push&(1u<<B_LFO)){visualizer_open=!visualizer_open;app_redraw();}
    return visualizer_open;
}
