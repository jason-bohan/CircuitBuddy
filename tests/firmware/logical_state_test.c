/* Laptop tests for the second screen's decoder (ios/CircuitBuddyDisplay/LogicalState.c).
 * cc -std=c11 -Wall -Wextra -Werror -I ios/CircuitBuddyDisplay ios/CircuitBuddyDisplay/LogicalState.c tests/firmware/logical_state_test.c */
#include "LogicalState.h"
#include "DisplayRequests.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static CBLogicalState st;

static size_t msg(uint8_t *out, uint8_t cmd, const uint8_t *payload, size_t n) {
    size_t k = 0;
    out[k++] = 0xF0; out[k++] = 0x7D; out[k++] = 0x46; out[k++] = 0x53; out[k++] = cmd;
    memcpy(out + k, payload, n); k += n; out[k++] = 0xF7;
    assert(k <= 58); /* one BLE fragment, as the pixel rows */
    return k;
}
static unsigned feed(uint8_t cmd, const uint8_t *payload, size_t n) {
    uint8_t m[64]; size_t k = msg(m, cmd, payload, n);
    return cb_logical_receive(&st, m, k);
}

static void test_request_and_hello(void) {
    for (unsigned t=0;t<64;t+=2) {
        assert(cb_display_request(t,false,false)==CB_LOGICAL_REQUEST);
        assert(cb_display_request(t,true,true)==CB_LOGICAL_REQUEST);
        assert(cb_display_request(t+1,true,true)==-1);
        assert(cb_display_request(t+1,false,false)==(t%4==0));
        assert(cb_display_request(t+1,false,true)==(t%60==0));
    }
    assert(cb_logical_request[4] == CB_LOGICAL_REQUEST && cb_logical_request[5] == 0xF7);
    assert(!st.logical);
    assert(feed(CB_MSG_HELLO, (uint8_t[]){1, 3}, 2) == 1);
    assert(st.logical && st.version == 1);
}

static void test_logical_feed_watchdog(void) {
    CBLogicalState saved = st;
    cb_logical_reset(&st);
    assert(feed(CB_MSG_HELLO, (uint8_t[]){1, 3}, 2));
    assert(feed(CB_MSG_PAGE, (uint8_t[]){8, 3, 1, 7, 0}, 5));
    double last = 10.0;
    /* A quiet logical page receives periodic STATUS even with no edits.
       Feed readiness is independent from whether outbound sends succeed. */
    for (unsigned second = 11; second <= 30; second++) {
        assert(!cb_display_feed_lost(true, st.logical, last, second));
        if (feed(CB_MSG_STATUS, (uint8_t[]){42, 0, 0, 0, 0}, 5)) last = second;
    }
    /* Playback MIDI and diagnostics cannot prolong that decoded feed. */
    uint8_t notes[] = {0x90, 60, 100, 0xf8, 0x80, 60, 0};
    assert(!cb_logical_receive(&st, notes, sizeof notes));
    uint8_t diag[7] = {1, 0, 0, 0, 0, 0, 0};
    assert(!feed(CB_MSG_DIAG, diag, sizeof diag));
    assert(!feed(CB_MSG_STATUS, (uint8_t[]){42}, 1));
    assert(!cb_display_feed_lost(true, st.logical, last, 36.999));
    assert(cb_display_feed_lost(true, st.logical, last, 37.0));
    assert(cb_display_feed_lost(true, st.logical, last, 100.0));
    /* Still negotiating or using legacy pixels: do not apply the logical
       STATUS cadence; the old pixel refresh schedule remains unchanged. */
    assert(!cb_display_feed_lost(false, true, last, 100.0));
    assert(!cb_display_feed_lost(true, false, last, 100.0));
    assert(cb_display_request(61, false, true) == 1);
    /* A fresh logical session establishes a new receipt time. */
    cb_logical_reset(&st);
    assert(feed(CB_MSG_HELLO, (uint8_t[]){1, 3}, 2));
    assert(feed(CB_MSG_PAGE, (uint8_t[]){10, 4, 4, 8, 0}, 5));
    last = 105.0;
    assert(!cb_display_feed_lost(true, st.logical, last, 111.0));
    assert(cb_display_feed_lost(true, st.logical, last, 112.0));
    st = saved;
}

static void test_split_bytes_and_pixel_rows_ignored(void) {
    uint8_t m[64]; size_t k = msg(m, CB_MSG_CURSOR, (uint8_t[]){0x10, 0x20}, 2);
    for (size_t i = 0; i < k; i++) {
        cb_logical_receive(&st, m + i, 1);
        cb_logical_receive(&st, (uint8_t[]){0xf8}, 1);
    }
    assert(st.cursor == (0x10 | 0x20 << 7));
    uint8_t row[] = {0xF0, 0x7D, 0x46, 0x53, 0x01, 5, 0, 0, 0, 3, 1, 2, 3, 0xF7};
    unsigned before = st.updates;
    assert(cb_logical_receive(&st, row, sizeof row) == 0 && st.updates == before);
    /* A full four-event diagnostic frame must not alter the normal display.
       It shares the wire namespace but is decoded only by the trace viewer. */
    uint8_t diag[47] = {1, 0, 0, 0, 0, 0, 4};
    for (unsigned i=0;i<4;i++) diag[7 + 10*i + 5] = 3;
    assert(feed(CB_MSG_DIAG, diag, sizeof diag) == 0);
    assert(st.updates == before && st.cursor == (0x10 | 0x20 << 7));
    assert(feed(CB_MSG_CURSOR, (uint8_t[]){0x01, 0x02}, 2) == 1);
    assert(st.updates == before + 1 && st.cursor == (0x01 | 0x02 << 7));
}

static void test_page_title_markers(void) {
    assert(feed(CB_MSG_PAGE, (uint8_t[]){8, 3, 1, 7, 0}, 5));
    const char *a = "10_LO-FI TOM MID.WAV";
    uint8_t t[41] = {0}; memcpy(t + 1, a, strlen(a));
    assert(feed(CB_MSG_TITLE, t, 1 + strlen(a)));
    assert(!strcmp(st.title, a));
    uint16_t ti = 0, to = 14089, li = 2457, lo = 9011;
    uint8_t m[11] = {ti & 127, ti >> 7, to & 127, to >> 7, li & 127, li >> 7, lo & 127, lo >> 7, 1 | 2, 474 & 127, 474 >> 7};
    assert(feed(CB_MSG_MARKERS, m, 11));
    assert(st.trim_out == to && st.loop_in == li && st.active_pair == 1 && st.fine && st.duration_ms == 474);
    /* Out before In is refused. */
    uint8_t bad[11] = {0, 100, 0, 1, 0, 0, 0, 1, 0, 0, 0};
    assert(!feed(CB_MSG_MARKERS, bad, 11));
    assert(st.trim_out == to && st.loop_in == li && st.duration_ms == 474);
}

static void test_peaks_in_order_and_gaps(void) {
    uint8_t p[41]; p[0] = 0;
    for (int i = 0; i < 20; i++) { p[1 + 2 * i] = (uint8_t)(64 - i); p[2 + 2 * i] = (uint8_t)(64 + i); }
    assert(feed(CB_MSG_PEAKS, p, 41) && st.peaks_known == 20);
    p[0] = 60; /* skips 20-59: refused until they arrive */
    assert(!feed(CB_MSG_PEAKS, p, 41) && st.peaks_known == 20);
    for (int first = 20; first < 100; first += 20) { p[0] = (uint8_t)first; assert(feed(CB_MSG_PEAKS, p, 41)); }
    assert(st.peaks_known == 100 && st.peaks[99][1] == 64 + 19);
}

static void test_new_page_clears_its_data(void) {
    assert(st.peaks_known == 100);
    assert(!feed(CB_MSG_VIEW, (uint8_t[]){30, 1, 10, 1}, 4) && st.peaks_known == 100);
    assert(feed(CB_MSG_VIEW, (uint8_t[]){10, 1, 30, 1}, 4) && !st.peaks_known);
    assert(st.view_in == 138 && st.view_out == 158);
    assert(feed(CB_MSG_KNOBS, (uint8_t[]){7, 64, 100, 1, 8, 90, 50, 2}, 8) && st.k1_number == 228);
    assert(feed(CB_MSG_PAGE, (uint8_t[]){10, 4, 4, 8, 0}, 5));
    /* A page without knobs shows none, as web/logical-state.js does. */
    assert(!st.k1_label && !st.k1_value && !st.k1_number && !st.k2_label && !st.k2_value && !st.k2_number);
    assert(st.view_in == 0 && st.view_out == 16383);
    assert(st.peaks_known == 0 && st.title[0] == 0 && st.cursor == CB_CURSOR_NONE);
}

static void test_phrase_bars_replace(void) {
    /* track 4, 8 bars, bar 0: two notes */
    uint8_t b0[3 + 14] = {4, 8, 0, 0, 0, 18, 0, 40, 100, 1, 24, 0, 12, 0, 43, 90, 1};
    assert(feed(CB_MSG_PHRASE, b0, sizeof b0) && st.note_count == 2);
    /* bar 2: one note at tick 192 */
    uint8_t b2[3 + 7] = {4, 8, 2, 192 & 127, 192 >> 7, 48, 0, 52, 80, 3};
    assert(feed(CB_MSG_PHRASE, b2, sizeof b2) && st.note_count == 3);
    /* bar 0 resent with one note: bar 2 kept */
    uint8_t b0b[3 + 7] = {4, 8, 0, 0, 0, 6, 0, 40, 100, 1};
    assert(feed(CB_MSG_PHRASE, b0b, sizeof b0b) && st.note_count == 2);
    /* a note outside its bar, or out of range, is skipped */
    uint8_t odd[3 + 7] = {4, 8, 1, 0, 0, 6, 0, 40, 100, 1};
    assert(feed(CB_MSG_PHRASE, odd, sizeof odd) && st.note_count == 2);
    /* a busy bar spans messages: bit 6 appends instead of replacing */
    uint8_t c0[3 + 7] = {4, 8, 0, 0, 0, 6, 0, 41, 100, 1};
    uint8_t c1[3 + 7] = {4, 8, 0 | 64, 12, 0, 6, 0, 42, 100, 1};
    assert(feed(CB_MSG_PHRASE, c0, sizeof c0) && feed(CB_MSG_PHRASE, c1, sizeof c1));
    assert(st.note_count == 3); /* bar 0: two notes, bar 2: one */
    uint8_t growing[] = {4, 9, 8};
    assert(feed(CB_MSG_PHRASE,growing,3) && st.note_count==3);
    /* another track starts fresh */
    uint8_t t6[3 + 7] = {6, 4, 0, 0, 0, 6, 0, 60, 100, 1};
    assert(feed(CB_MSG_PHRASE, t6, sizeof t6) && st.note_count == 1 && st.phrase_track == 6);
}

static void test_transport_rack_kit(void) {
    assert(feed(CB_MSG_STATUS, (uint8_t[]){37, 2, 1, 0, 0}, 5) && st.cpu_pct == 37 && st.xruns == 130);
    assert(feed(CB_MSG_STATUS, (uint8_t[]){38, 3, 1, 0, 0, 2, 39, 7, 0, 0, 3, 0}, 12) && st.cpu_pct == 38 && st.xruns == 131);
    assert(st.wave_read_phase == 2 && st.wave_read_ms == 935 && st.wave_read_misses == 3);
    assert(feed(CB_MSG_STATUS, (uint8_t[]){38, 3, 1, 0, 0, 3, 39, 7, 0, 0, 3, 0}, 12));
    assert(st.wave_read_phase == 3 && !st.wave_read_ms && !st.wave_read_misses);
    assert(feed(CB_MSG_STATUS, (uint8_t[]){38, 3, 1, 0, 0}, 5) && !st.wave_read_phase);
    assert(feed(CB_MSG_TRANSPORT, (uint8_t[]){1 | 2 << 1, 3, 5, 40, 1000 & 127, 1000 >> 7, 0}, 7));
    assert(st.playing && st.record_mode == 2 && st.bar == 3 && st.bpm_x10 == 1000);
    assert(!feed(CB_MSG_TRANSPORT, (uint8_t[]){1, 3, 5, 96, 0, 8, 0}, 7)); /* tick 96 is not in a bar */
    assert(st.tick == 40 && st.bpm_x10 == 1000 && st.record_mode == 2);
    uint8_t r[24] = {0};
    r[3 * 3] = 4; r[3 * 3 + 1] = 8; r[3 * 3 + 2] = CB_TRACK_SELECTED;
    r[3 * 4 + 2] = CB_TRACK_MUTED;
    assert(feed(CB_MSG_RACK, r, 24) && st.rack[3].bars == 8 && st.rack[3].state == CB_TRACK_SELECTED && st.rack[4].state == CB_TRACK_MUTED);
    uint8_t k[11] = {0x01, 0x01 | 0 << 1, 2, 0, 1, 2, 3, 4, 5, 6, 7};
    assert(feed(CB_MSG_KIT, k, 11) && st.kit_held == 0x81 && st.kit_selected == 2);
    k[2] = 9; assert(!feed(CB_MSG_KIT, k, 11));
}

static void test_engine(void) {
    assert(!st.has_engine);
    assert(feed(CB_MSG_ENGINE, (uint8_t[]){48, 2, 70, 62, 38, 1, 1}, 7));
    assert(st.has_engine && st.scan == 48 && st.chorus == 2 && st.tone == 70 && st.cutoff == 62 && st.resonance == 38 && st.poly == 1 && st.arp == 1);
    assert(!feed(CB_MSG_ENGINE, (uint8_t[]){48, 4, 70, 62, 38, 1, 1}, 7)); /* chorus mode 4 does not exist */
    assert(!feed(CB_MSG_ENGINE, (uint8_t[]){48, 2, 70, 62, 38, 2, 1}, 7)); /* Poly is 0 or 1 */
    assert(st.chorus == 2 && st.cutoff == 62 && st.resonance == 38);        /* refused messages change nothing */
    assert(!st.has_chord);                                                   /* a 7-byte ENGINE carries no chord */
    assert(feed(CB_MSG_ENGINE, (uint8_t[]){48, 2, 70, 62, 38, 1, 1, 3, 2, 1, 60}, 11));
    assert(st.has_chord && st.chord_quality == 3 && st.chord_voicing == 2 && st.chord_strum == 1 && st.chord_root == 60);
    assert(feed(CB_MSG_ENGINE, (uint8_t[]){48, 2, 70, 62, 38, 1, 1, 12, 2, 1, 60}, 11) && !st.has_chord); /* bad chord bytes: ignored */
    assert(!st.has_fm);                                                      /* 11 bytes carry no FM */
    assert(feed(CB_MSG_ENGINE, (uint8_t[]){48, 2, 70, 62, 38, 1, 1, 3, 2, 1, 60, 2, 90, 32, 48}, 15));
    assert(st.has_chord && st.has_fm && st.fm_ratio == 2 && st.fm_depth == 90 && st.fm_feedback == 32 && st.fm_decay == 48);
    assert(feed(CB_MSG_ENGINE, (uint8_t[]){48, 2, 70, 62, 38, 1, 1, 3, 2, 1, 60, 8, 90, 32, 48}, 15) && !st.has_fm); /* ratio 8 does not exist */
    /* Bass 303 fields (bytes 17-23) count only on the Bass engine, and only all seven valid. */
    uint8_t bass[24] = {48, 2, 70, 62, 38, 0, 1, 3, 2, 1, 60, 2, 90, 32, 48, 0, 0, 80, 52, 96, 24, 0, 64, 0};
    assert(feed(CB_MSG_PAGE, (uint8_t[]){15, 4, 6, 9, 0}, 5));
    assert(feed(CB_MSG_ENGINE, bass, 24) && !st.has_bass);                  /* page engine is FM, not Bass */
    assert(feed(CB_MSG_PAGE, (uint8_t[]){13, 4, 4, 10, 0}, 5) && !st.has_bass);
    assert(feed(CB_MSG_ENGINE, bass, 17) && st.has_engine && !st.has_bass);  /* an older 17-byte ENGINE */
    assert(feed(CB_MSG_ENGINE, bass, 23) && !st.has_bass);                  /* one byte short */
    assert(feed(CB_MSG_ENGINE, bass, 24) && st.has_bass && st.has_fm && st.cutoff == 62 && st.resonance == 38);
    assert(st.bass_envmod == 80 && st.bass_decay == 52 && st.bass_accent == 96 && st.bass_drive == 24);
    assert(st.bass_wave == 0 && st.bass_slide == 64 && st.bass_preset == 0);
    bass[3] = 101; bass[4] = 95; bass[23] = 16;                              /* K1 Cutoff + K2 Resonance off preset: Custom */
    assert(feed(CB_MSG_ENGINE, bass, 24) && st.has_bass && st.cutoff == 101 && st.resonance == 95 && st.bass_preset == 16);
    bass[23] = 17; assert(feed(CB_MSG_ENGINE, bass, 24) && !st.has_bass && st.cutoff == 101 && st.resonance == 95); /* no preset 17 */
    bass[23] = 3; bass[19] = 127; assert(feed(CB_MSG_ENGINE, bass, 24) && st.has_bass && st.bass_accent == 127 && st.bass_preset == 3);
    assert(feed(CB_MSG_PAGE, (uint8_t[]){15, 4, 6, 11, 0}, 5) && !st.has_bass);  /* another page drops it */
}

int main(void) {
    cb_logical_reset(&st);
    test_request_and_hello();
    test_logical_feed_watchdog();
    test_split_bytes_and_pixel_rows_ignored();
    test_page_title_markers();
    test_peaks_in_order_and_gaps();
    test_new_page_clears_its_data();
    test_phrase_bars_replace();
    test_transport_rack_kit();
    test_engine();
    puts("Logical second-screen decoder: 8 groups passed.");
    return 0;
}
