"""Exercise the iPhone timing bookkeeping with real MIDI batches and synthetic times."""
from pathlib import Path
import subprocess
import tempfile
import unittest


APP = Path(__file__).resolve().parents[1] / "ios/CircuitBuddyDisplay"

HARNESS = r"""
#include "DisplayTiming.h"
#include <assert.h>

static CBLogicalState s;
static CBDisplayTiming t;
static bool song;
static void receive(const uint8_t *bytes, size_t count, double at) {
    if (cb_logical_receive(&s, bytes, count))
        cb_timing_decoded(&t, cb_timing_values(&s, song), (CBDecodeTimes){at, at + 1, at + 2});
}
static void draw(void) { cb_timing_did_draw(&t, cb_timing_values(&s, song)); }
#define MSG(cmd, ...) 0xf0, 0x7d, 'F', 'S', cmd, __VA_ARGS__, 0xf7

int main(void) {
    cb_logical_reset(&s);
    const uint8_t setup[] = {MSG(CB_MSG_HELLO,1,0), MSG(CB_MSG_ENGINE,0,0,0,0,0,0,0)};
    receive(setup, sizeof setup, 1);
    assert(!t.pending[CB_TIME_SCAN]);
    draw();
    uint8_t scan[] = {MSG(CB_MSG_ENGINE,10,0,0,0,0,0,0)};
    receive(scan, sizeof scan - 1, 5);
    assert(!t.pending[CB_TIME_SCAN]);
    receive(scan + sizeof scan - 1, 1, 10);
    receive(scan, sizeof scan, 20);  /* Same value applied again. */
    const uint8_t status[] = {MSG(CB_MSG_STATUS,2,0,0,0,0)};
    receive(status, sizeof status, 30);
    assert(t.pending[CB_TIME_SCAN] && t.times[CB_TIME_SCAN].received == 10);
    scan[5] = 11;
    receive(scan, sizeof scan, 40);
    assert(t.superseded[CB_TIME_SCAN] == 1 && t.times[CB_TIME_SCAN].received == 40);
    assert(t.times[CB_TIME_SCAN].decode_start == 41 && t.times[CB_TIME_SCAN].decode_end == 42);
    draw();
    assert(t.drawn.value[CB_TIME_SCAN] == 11 && !t.pending[CB_TIME_SCAN]);
    receive(scan, sizeof scan, 50);
    assert(!t.pending[CB_TIME_SCAN] && !t.superseded[CB_TIME_SCAN]);

    uint8_t page[] = {MSG(CB_MSG_PAGE,11,1,1,1,0)};
    receive(page, sizeof page, 60);
    assert(t.pending[CB_TIME_PAGE] && !t.pending[CB_TIME_PADS]);
    assert(t.decoded.value[CB_TIME_SCAN] == CB_TIME_HIDDEN);
    draw();
    uint8_t pads[] = {MSG(CB_MSG_KIT,1,0,0,0,1,2,3,4,5,6,7)};
    receive(pads, sizeof pads, 70);
    assert(t.pending[CB_TIME_PADS]);
    pads[5] = 0;
    receive(pads, sizeof pads, 80);
    assert(!t.pending[CB_TIME_PADS] && t.superseded[CB_TIME_PADS] == 1);
    draw();
    uint8_t tap[] = {MSG(CB_MSG_KIT,1,0,0,0,1,2,3,4,5,6,7),
                     MSG(CB_MSG_KIT,0,0,0,0,1,2,3,4,5,6,7)};
    receive(tap, sizeof tap, 90);  /* Only final state reaches UIKit. */
    assert(!t.pending[CB_TIME_PADS] && !t.superseded[CB_TIME_PADS]);

    song = true;
    t = (CBDisplayTiming){0};
    draw();
    uint8_t play[] = {MSG(CB_MSG_TRANSPORT,1,1,0,0,48,9,0)};
    receive(play, sizeof play, 100);
    assert(t.pending[CB_TIME_PLAYING] && t.decoded.value[CB_TIME_PAGE] == CB_TIME_HIDDEN);
    draw();
    assert(t.drawn.value[CB_TIME_PLAYING] == 1);
    t = (CBDisplayTiming){0};  /* Reconnection before the next draw. */
    play[5] = 0;
    receive(play, sizeof play, 110);
    assert(!t.pending[CB_TIME_PLAYING]);
}
"""


class DisplayTiming(unittest.TestCase):
    def test_logical_receive_to_first_draw(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "timing"
            subprocess.run(
                ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(APP),
                 "-x", "c", "-", str(APP / "LogicalState.c"), "-o", str(binary)],
                input=HARNESS, text=True, check=True,
            )
            subprocess.run([str(binary)], check=True)
