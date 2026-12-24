/* firmware/hub-transport.h alone, with the USB queue under the test's control (#729, PR 757 review):
   a Stop the queue refuses is kept and sent once there is room; unplugging drops it. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#define TO_USB 1u
static unsigned room = 64, now_ms = 1000, wire[256], wired, local[256], locals;
static uint32_t plat_midi_out_room(uint32_t to) { (void)to; return room; }
static void plat_midi_send(uint32_t pkt, uint32_t to) { (void)to; if (room) { room--; wire[wired++ & 255] = pkt >> 8 & 255; } }
static uint32_t plat_ms(void) { return now_ms; }
enum { DR_IDLE, DR_PLAY_NAMES, DR_KNOB_READ };
static struct { int connected, close_pending, explicit_stop, transport_wait, job; } direct = {1, 0, 0, 0, 0};
static struct { int verify; } bp_ks;
static unsigned wave_read, deferred;
static int direct_wave_job(void) { return wave_read != 0; }
/* Model direct_end's 9-byte USB-MIDI file END. A full queue retains the
   close instead of pretending the session ended; actual framing is tested
   through the compiled full hub in test_hub_wave_read_clock.py. */
static void direct_wave_defer(void) {
    wave_read = 0; deferred++;
    if (room < 3) direct.close_pending = 1;
    else { room -= 3; wire[wired++ & 255] = 65; }
}
static void direct_play_defer(void) { direct.job = DR_IDLE; direct_wave_defer(); }
static void bp_store_defer_read(void) { direct.job = DR_IDLE; direct_wave_defer(); }
static unsigned cb_led_transport;
static uint32_t cb_led_last_transport;
static float bass_period = 5512.5f;
static const char *said;
static unsigned kit_playing;   /* Buddy Grid's AF 112 playing bit */
static int hub_transport_lead(void);
static int lib_playing(void) { return direct.transport_wait || hub_transport_lead() || cb_led_transport || kit_playing; }
static void direct_status(const char *s) { said = s; }
/* Model the parts file arbitration result at the transport boundary.
   Compiled-hub tests drive the real recall/save state machine. */
static unsigned parts_save, parts_read;
static unsigned knob_save, take_save, take_read, bound_read;
static int ks_saving(void){return knob_save!=0;}
static int rs_busy(void){return take_save!=0;}
static void rs_prepare_play(void) {
    if (take_read) { take_read = 0; direct_wave_defer(); }
}
static void lib_prepare_play(void) {
    if (bound_read) { bound_read = 0; direct_wave_defer(); }
}
static int hpf_prepare_play(void) {
    if (parts_save) { direct_status("Finish parts SAVE first"); return 0; }
    if (parts_read) {
        parts_read = 0;
        if (room < 3) direct.close_pending = 1;
        else { room -= 3; wire[wired++ & 255] = 65; }
    }
    return 1;
}
static void cb_led_realtime(unsigned s) { local[locals++ & 255] = s; if (s >= 248 && s != 252) cb_led_last_transport = now_ms; if (s == 250) cb_led_transport = 1; if (s == 252) cb_led_transport = 0; }
static void bass_clock(unsigned s) { (void)s; }
static void vz_clock(unsigned s) { (void)s; }
static void hp_clock(unsigned s) { (void)s; }
static void hub_layout_clock(unsigned s) { (void)s; }
#include "../../firmware/hub-transport.h"

/* Test double for direct_event plus the subsequent MIDI dispatch. The full
   compiled-hub tests exercise the real evidence latch and SD gate. */
static void rhythm_realtime(unsigned status) {
    if (status == 252) { direct.explicit_stop = 1; direct.transport_wait = 0; }
    else if (!hub_transport_lead()) {
        if (status == 250 || status == 251) { direct.explicit_stop = 0; direct.transport_wait = 1; }
        else if (status == 248 && !direct.explicit_stop) direct.transport_wait = 1;
    }
    if (!hub_transport_in(status)) cb_led_realtime(status);
}

static unsigned count(const unsigned *log, unsigned n, unsigned s) { unsigned c = 0; for (unsigned i = 0; i < n; i++) c += log[i] == s; return c; }
static void run(unsigned ms) { for (unsigned i = 0; i < ms; i++) { now_ms++; hub_transport_poll(); } }
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); exit(1); } } while (0)

int main(void) {
    /* Stop with a full queue: kept, no more clocks, local Stop once, sent when room returns. */
    CHECK(hub_transport_play() == 1);
    run(100);
    CHECK(count(wire, wired, 250) == 1 && count(wire, wired, 248) >= 4);
    unsigned clocks = count(wire, wired, 248);
    room = 0;
    hub_transport_play();
    CHECK(hub_transport_lead() == HT_STOPPING && lib_playing());
    CHECK(!direct.explicit_stop);
    CHECK(count(local, locals, 252) == 1 && !cb_led_transport);
    run(50);
    CHECK(count(wire, wired, 252) == 0 && count(wire, wired, 248) == clocks);
    said = 0;
    CHECK(hub_transport_play() == 1 && said && count(wire, wired, 250) == 1);   /* no new Start meanwhile */
    room = 64;
    run(10);
    CHECK(count(wire, wired, 252) == 1 && hub_transport_lead() == HT_IDLE);
    CHECK(direct.explicit_stop && !lib_playing());
    CHECK(count(wire, wired, 248) == clocks && count(local, locals, 252) == 1);
    run(100);
    CHECK(count(wire, wired, 252) == 1);

    /* A pending Stop is dropped on unplug, and nothing goes out on the next connection. */
    CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD);
    room = 0;
    hub_transport_play();
    CHECK(hub_transport_lead() == HT_STOPPING);
    direct.connected = 0;
    run(10);
    CHECK(hub_transport_lead() == HT_IDLE);
    unsigned sent = wired;
    room = 64; direct.connected = 1; direct.explicit_stop = direct.transport_wait = 0;
    run(100);
    CHECK(wired == sent);
    /* While a Stop waits, the Rhythm's realtime is dropped, and its own Stop settles it. */
    CHECK(hub_transport_play() == 1);
    room = 0;
    hub_transport_play();
    rhythm_realtime(248); CHECK(hub_transport_lead() == HT_STOPPING);
    rhythm_realtime(252); CHECK(hub_transport_lead() == HT_IDLE && direct.explicit_stop);
    rhythm_realtime(248); CHECK(!lib_playing());
    room = 64;
    /* A link reset that is up again before the next poll: the lead ends there, no clock goes out. */
    run(1000);
    CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD);
    run(20);
    hub_transport_forget();
    CHECK(hub_transport_lead() == HT_IDLE && !cb_led_transport);
    sent = wired;
    run(100);
    CHECK(wired == sent);

    /* Unknown F8 on a fresh link: neither fresh clocks nor their silence
       authorize takeover. A confirmed Stop followed by idle clock does. */
    direct.explicit_stop = direct.transport_wait = 0;
    run(1000); rhythm_realtime(248); run(100);
    sent = wired; said = 0;
    CHECK(hub_transport_play() == 1 && said && wired == sent && hub_transport_lead() == HT_IDLE);
    run(2300); said = 0;
    CHECK(hub_transport_play() == 1 && said && wired == sent && hub_transport_lead() == HT_IDLE);
    rhythm_realtime(252); rhythm_realtime(248);
    CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD);
    rhythm_realtime(250); rhythm_realtime(248); /* these are our echoes */
    CHECK(!direct.transport_wait);
    hub_transport_play();          /* successfully queue local Stop, no echo */
    CHECK(direct.explicit_stop && !lib_playing());
    rhythm_realtime(248);
    CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD);
    hub_transport_play();
    run(1000);

    /* Genuine external Start/Continue after confirmed Stop still refuse. */
    rhythm_realtime(250);
    for (int i = 0; i < 10; i++) { run(20); rhythm_realtime(248); }
    sent = wired; said = 0;
    CHECK(hub_transport_play() == 1 && said && wired == sent);
    rhythm_realtime(252); rhythm_realtime(251);
    CHECK(hub_transport_play() == 1 && wired == sent);
    rhythm_realtime(252);
    rhythm_realtime(248);
    CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD);
    hub_transport_play();
    run(1000);

    /* Buddy Grid says it plays (Clock Tx off: no Start or clocks): PLAY sends nothing. */
    kit_playing = 1; sent = wired; said = 0;
    CHECK(hub_transport_play() == 1 && said && wired == sent && hub_transport_lead() == HT_IDLE);
    kit_playing = 0;

    /* A tempo observed at 90 BPM: about 36 clocks a second. */
    bass_period = 7350.0f;
    unsigned before = count(wire, wired, 248);
    CHECK(hub_transport_play() == 1);
    run(1000);
    unsigned got = count(wire, wired, 248) - before;
    CHECK(got >= 35 && got <= 37);
    hub_transport_play();
    /* Ordinary file END must precede Start, and a refused close must gate
       even a later Play until the file service has sent the pending END. */
    room = 64; wave_read = 1; sent = wired;
    CHECK(hub_transport_play() == 1 && deferred == 1 && hub_transport_lead() == HT_LEAD);
    CHECK(wire[sent] == 65 && wire[sent + 1] == 250);
    hub_transport_play();
    room = 2; wave_read = 1; sent = wired; said = 0;
    CHECK(hub_transport_play() == 1 && deferred == 2 && direct.close_pending);
    CHECK(wired == sent && said && hub_transport_lead() == HT_IDLE);
    room = 64; said = 0;
    CHECK(hub_transport_play() == 1 && said && wired == sent);
    /* The direct file poll succeeds independently, then a fresh Play starts. */
    room -= 3; wire[wired++ & 255] = 65; direct.close_pending = 0;
    CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD);
    CHECK(wire[sent] == 65 && wire[sent + 1] == 250);
    hub_transport_play();
    /* Explicit parts SAVE owns its session; a normal recall can close
       before Start. A refused close must never allow Start to overtake it. */
    room = 64; wired = locals = 0; parts_save = 1; said = 0;
    CHECK(hub_transport_play() == 1 && said && parts_save && wired == 0 && hub_transport_lead() == HT_IDLE);
    parts_save = 0;
    parts_read = 1; sent = wired;
    CHECK(hub_transport_play() == 1 && !parts_read && hub_transport_lead() == HT_LEAD);
    CHECK(wire[sent] == 65 && wire[sent + 1] == 250);
    hub_transport_play();
    parts_read = 1; room = 2; sent = wired;
    CHECK(hub_transport_play() == 1 && !parts_read && direct.close_pending && hub_transport_lead() == HT_IDLE);
    CHECK(wired == sent);
    room = 64; direct.close_pending = 0;  /* file poll has now sent END */
    run(100);
    CHECK(wired == sent);   /* no automatic Start */
    /* Confirmed sample saves are independent of the currently visible
       screen. Refuse Play, leave the save active, and never defer Start. */
    room = 64; wired = locals = 0;
    knob_save = 1; said = 0;
    CHECK(hub_transport_play() == 1 && said && knob_save && wired == 0 && hub_transport_lead() == HT_IDLE);
    knob_save = 0; run(100); CHECK(wired == 0);
    take_save = 1; said = 0;
    CHECK(hub_transport_play() == 1 && said && take_save && wired == 0 && hub_transport_lead() == HT_IDLE);
    take_save = 0; run(100); CHECK(wired == 0);
    CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD && wire[0] == 250);
    hub_transport_play();
    /* Automatic Buddy Play reads retire before Start, even with room for
       a realtime byte but not a complete END. */
    for (int job = DR_PLAY_NAMES; job <= DR_KNOB_READ; job++) {
        room = 64; direct.job = job; wired = locals = 0;
        CHECK(hub_transport_play() == 1 && direct.job == DR_IDLE && hub_transport_lead() == HT_LEAD);
        run(100);
        CHECK(wire[0] == 65 && wire[1] == 250 && wire[2] == 248);
        hub_transport_play();
        room = 1; direct.job = job; sent = wired;
        CHECK(hub_transport_play() == 1 && direct.job == DR_IDLE && direct.close_pending);
        CHECK(wired == sent && hub_transport_lead() == HT_IDLE);
        room = 64; direct.close_pending = 0; /* file poll sends END */
        run(100); CHECK(wired == sent);
        CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD);
        hub_transport_play();
    }
    /* First SAVE only reads the chooser. Cancel the read before Start;
       refusing the END must not queue a deferred Start. */
    room = 64; take_read = 1; wired = locals = 0;
    CHECK(hub_transport_play() == 1 && !take_read && hub_transport_lead() == HT_LEAD);
    run(100);
    CHECK(wire[0] == 65 && wire[1] == 250 && wire[2] == 248);
    hub_transport_play();
    room = 1; take_read = 1; sent = wired;
    CHECK(hub_transport_play() == 1 && !take_read && direct.close_pending);
    CHECK(wired == sent && hub_transport_lead() == HT_IDLE);
    room = 64; direct.close_pending = 0; /* file poll sends END */
    run(100); CHECK(wired == sent);
    CHECK(hub_transport_play() == 1 && hub_transport_lead() == HT_LEAD);
    hub_transport_play();
    /* Bound-take automatic recall is a read, never an explicit SAVE. */
    room = 64; bound_read = 1; wired = locals = 0;
    CHECK(hub_transport_play() == 1 && !bound_read && hub_transport_lead() == HT_LEAD);
    CHECK(wire[0] == 65 && wire[1] == 250);
    hub_transport_play();
    room = 1; bound_read = 1; sent = wired;
    CHECK(hub_transport_play() == 1 && !bound_read && direct.close_pending);
    CHECK(wired == sent && hub_transport_lead() == HT_IDLE);
    room = 64; direct.close_pending = 0;
    run(100); CHECK(wired == sent);
    puts("hub transport: ok");
    return 0;
}
