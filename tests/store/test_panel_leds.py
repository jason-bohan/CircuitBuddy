"""Validate the FM-1 LED masks before connecting them to the live app."""
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
PROGRAM = r"""
#include <assert.h>
#include "panel-leds.h"

static uint32_t bright, keys, dim, mid = ~0u;
static int glow;

void plat_lights(uint32_t b, uint32_t k, uint32_t d, uint32_t dk, int g)
{
    bright = b;
    keys = k;
    dim = d;
    glow = g;
    mid = ~0u;          /* plat_lights_mid must follow every plat_lights */
    assert(dk == 0);
}

void plat_lights_mid(uint32_t b, uint32_t k)
{
    mid = b;
    assert(k == 0);
}

int main(void)
{
    const uint32_t play_red = 1u << B_PLAY, rec = 1u << B_REC;
    const uint32_t all = (1u << NB) - 1u;
    const uint32_t home = 1u << B_HOME, fx = 1u << B_FX;
    const uint32_t seq = 1u << B_SEQ, arp = 1u << B_ARP;
    const uint32_t never_lit = (1u << B_SEL) | (1u << B_ENV) | (1u << B_SAVE) |
                               (1u << B_OCTDN) | (1u << B_OCTUP);
    const uint32_t chord = (1u << 0) | (1u << 12) | (1u << 26);

    /* No transport confirmation: even stray Play/Rec bits do not light. Every
     * other button glows; Play stays fully dark while stopped. */
    cb_panel_leds(home | play_red | rec | LED_PLAY_GREEN, 0, 0, CB_REC_OFF);
    assert(bright == home && keys == 0 && glow == 2 && mid == 0);
    assert(dim == (all & ~(home | play_red)));
    assert((dim & never_lit) == never_lit && (dim & rec));

    /* Armed Rec takes the mid level, not the glow. Keys light as given. */
    cb_panel_leds(fx | arp, chord | (1u << 31), 0, CB_REC_ARMED);
    assert(bright == (fx | arp) && keys == chord);
    assert(mid == rec && !(dim & rec) && !(dim & play_red));
    assert(dim == (all & ~(fx | arp | rec | play_red)) && glow == 2);

    /* Page changes and lit keys remain independent of transport. */
    cb_panel_leds(seq | arp, chord & ~(1u << 12), 1, CB_REC_ACTIVE);
    assert(bright == (seq | arp | LED_PLAY_GREEN | rec));
    assert(keys == (chord & ~(1u << 12)) && mid == 0);
    assert(dim == (all & ~(seq | arp | rec | play_red)));
    cb_panel_leds(fx, 0, 1, CB_REC_OFF);
    assert(bright == (fx | LED_PLAY_GREEN) && keys == 0 && (dim & rec) && mid == 0);

    /* Stop or disconnect while still armed leaves Rec at the mid level. */
    cb_panel_leds(fx, 0, 0, CB_REC_ARMED);
    assert(bright == fx && mid == rec && !(dim & rec));
    cb_panel_leds(home, 0, 0, CB_REC_OFF);
    assert(bright == home && mid == 0 && (dim & never_lit) == never_lit);
}
"""


class PanelLEDs(unittest.TestCase):
    def test_modes_keys_transport_record_and_glow(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "panel-leds"
            subprocess.run(
                ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                 "-I", "firmware", "-I", "platform/fm1-base/include",
                 "-x", "c", "-", "-o", str(binary)],
                input=PROGRAM, text=True, cwd=ROOT, check=True,
            )
            subprocess.run([str(binary)], check=True)
