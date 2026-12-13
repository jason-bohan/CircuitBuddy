/* Read a raw MIDI byte stream on stdin, run it through the second screen's decoder,
 * print the decoded state as JSON. Used by tools/second_screen_preview.py. */
#include "LogicalState.h"
#include <stdio.h>

static CBLogicalState st;

int main(void) {
    cb_logical_reset(&st);
    uint8_t buf[4096]; size_t n; unsigned applied = 0;
    while ((n = fread(buf, 1, sizeof buf, stdin)) > 0) applied += cb_logical_receive(&st, buf, n);
    printf("{\"applied\":%u,\"logical\":%d,\"page\":%u,\"track\":%u,\"engine\":%u,\"title\":\"", applied, st.logical, st.page, st.track, st.engine);
    for (const char *c = st.title; *c; c++) if (*c != '"' && *c != '\\') putchar(*c);
    printf("\",\"k1\":[%u,%u,%u],\"k2\":[%u,%u,%u]", st.k1_label, st.k1_value, st.k1_number, st.k2_label, st.k2_value, st.k2_number);
    printf(",\"cpu_pct\":%u,\"xruns\":%u", st.cpu_pct, st.xruns);
    if (st.has_engine) printf(",\"synth\":{\"scan\":%u,\"chorus\":%u,\"tone\":%u,\"cutoff\":%u,\"resonance\":%u,\"poly\":%u,\"arp\":%u}",
                              st.scan, st.chorus, st.tone, st.cutoff, st.resonance, st.poly, st.arp);
    else printf(",\"synth\":null");
    printf(",\"playing\":%d,\"record_mode\":%u,\"bar\":%u,\"step\":%u,\"tick\":%u,\"bpm_x10\":%u", st.playing, st.record_mode, st.bar, st.step, st.tick, st.bpm_x10);
    printf(",\"trim\":[%u,%u],\"loop\":[%u,%u],\"active_pair\":%u,\"fine\":%d,\"duration_ms\":%u,\"cursor\":%u",
           st.trim_in, st.trim_out, st.loop_in, st.loop_out, st.active_pair, st.fine, st.duration_ms, st.cursor);
    printf(",\"view\":[%u,%u],\"peaks\":[", st.view_in, st.view_out);
    for (unsigned i = 0; i < st.peaks_known; i++) printf("%s[%u,%u]", i ? "," : "", st.peaks[i][0], st.peaks[i][1]);
    printf("],\"phrase_track\":%u,\"phrase_bars\":%u,\"notes\":[", st.phrase_track, st.phrase_bars);
    for (unsigned i = 0; i < st.note_count; i++) {
        CBNote m = st.notes[i];
        printf("%s[%u,%u,%u,%u,%u]", i ? "," : "", m.start, m.length, m.pitch, m.velocity, m.flags);
    }
    printf("],\"rack\":[");
    for (unsigned t = 0; t < CB_TRACKS; t++) printf("%s[%u,%u,%u]", t ? "," : "", st.rack[t].engine, st.rack[t].bars, st.rack[t].state);
    printf("],\"kit_held\":%u,\"kit_hit\":%u,\"kit_selected\":%u}\n", st.kit_held, st.kit_hit, st.kit_selected);
    return 0;
}
