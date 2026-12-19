#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../firmware/rings-voice.h"

enum { TAIL_START = 10099, TAIL_END = 15744 };
static const RingsTimbre standard = {.35f, .31f, .6f};
static const double pi = 3.14159265358979323846;

static void bounded(const float *out, unsigned n) {
    for (unsigned i = 0; i < n; ++i)
        assert(isfinite(out[i]) && fabsf(out[i]) < 1.f);
}

static double amplitude(const float *out, unsigned n, double hz) {
    double re = 0., im = 0., weight = 0.;
    for (unsigned i = 0; i < n; ++i) {
        const double w = .5 - .5 * cos(2 * pi * i / (n - 1));
        const double t = 2 * pi * hz * i / RINGS_RATE;
        re += w * out[i] * cos(t);
        im += w * out[i] * sin(t);
        weight += w;
    }
    return 2 * hypot(re, im) / weight;
}

static double db(double v) {
    return 20. * log10(fmax(v, 1.e-12));
}

static void render_scene(float *out, bool c, bool f, bool gate, RingsTimbre p) {
    RingsModal modal = {0};
    if (c) assert(rings_strike(&modal, 1, 60, 100, p));
    rings_render(&modal, out, 2822);
    if (c) rings_release(&modal, 1, gate);
    rings_render(&modal, out+2822, 2823);
    if (f) assert(rings_strike(&modal, 2, 66, 100, p));
    rings_render(&modal, out+5645, 2822);
    if (f) rings_release(&modal, 2, false);
    rings_render(&modal, out+8467, TAIL_END-8467);
    bounded(out, TAIL_END);
}

static void overlap_and_damping(void) {
    static float c[TAIL_END], f[TAIL_END], pair[TAIL_END], damped[TAIL_END], again[TAIL_END];
    render_scene(c,true,false,false,standard);
    render_scene(f,false,true,false,standard);
    render_scene(pair,true,true,false,standard);
    render_scene(damped,true,true,true,standard);
    render_scene(again,true,true,false,standard);
    assert(memcmp(again,pair,sizeof pair) == 0);
    const double c4 = 261.625565, fs4 = 369.994423;
    const unsigned n = TAIL_END - TAIL_START;
    const double c_bin = db(amplitude(pair+TAIL_START,n,c4));
    const double f_bin = db(amplitude(pair+TAIL_START,n,fs4));
    const double c_gated = db(amplitude(damped+TAIL_START,n,c4));
    const double f_gated = db(amplitude(damped+TAIL_START,n,fs4));
    assert(c_bin > -65. && f_bin > -65.);
    assert(fabs(c_bin-db(amplitude(c+TAIL_START,n,c4))) < .1);
    assert(fabs(f_bin-db(amplitude(f+TAIL_START,n,fs4))) < .1);
    assert(c_bin-db(amplitude(f+TAIL_START,n,c4)) > 12.);
    assert(f_bin-db(amplitude(c+TAIL_START,n,fs4)) > 12.);
    assert(c_bin-c_gated > 20. && fabs(f_bin-f_gated) < .1);
    RingsTimbre high_damping = standard;
    high_damping.damping = .85f;
    render_scene(again,true,false,false,high_damping);
    assert(c_bin-db(amplitude(again+TAIL_START,n,c4)) > 4.);
    printf("Released C4/F#4 %.2f/%.2f dBFS; C-only gate %.2f/%.2f dBFS.\n",
           c_bin,f_bin,c_gated,f_gated);
}

static unsigned retire_at(RingsModal *m, unsigned stride) {
    float out[RINGS_WINDOW];
    for (unsigned at = 0; at < 2u*RINGS_RATE; at += stride) {
        rings_render(m, out, stride);
        bounded(out,stride);
        if (!m->voice[0].id) return at + stride;
    }
    return 0;
}

static void reuse(void) {
    RingsModal two = {0}, solo = {0};
    RingsTimbre quick = standard, long_tail = standard;
    quick.damping = .96f;
    long_tail.damping = .15f;
    assert(rings_strike(&two,1,60,100,quick));
    assert(rings_strike(&two,2,66,100,long_tail));
    assert(rings_strike(&solo,2,66,100,long_tail));
    assert(!rings_strike(&two,3,69,100,standard));
    rings_release(&two,1,false);
    rings_release(&two,2,false);
    rings_release(&solo,2,false);
    assert(!rings_strike(&two,3,69,100,standard));
    RingsModal chunked = two;
    const unsigned at = retire_at(&two,1);
    const unsigned coarse = retire_at(&chunked,211);
    assert(at >= RINGS_QUIET_WINDOWS*RINGS_WINDOW && at <= RINGS_RATE);
    assert(coarse >= at && coarse-at < 211);
    assert(two.voice[1].id == 2);
    float a[RINGS_WINDOW], b[RINGS_WINDOW];
    for (unsigned i = 0; i < at; ) {
        unsigned n = at-i < 129 ? at-i : 129;
        rings_render(&solo,b,n);
        i += n;
    }
    rings_render(&two,a,RINGS_WINDOW);
    rings_render(&solo,b,RINGS_WINDOW);
    assert(memcmp(a,b,sizeof a) == 0);
    assert(rings_strike(&two,3,69,100,standard));
    assert(two.voice[0].id == 3 && two.voice[1].id == 2);

    RingsModal held = {0};
    assert(rings_strike(&held,1,60,100,quick));
    assert(!retire_at(&held,RINGS_WINDOW));
    assert(held.voice[0].id == 1 && held.voice[0].held);
    rings_release(&held,1,false);
    assert(retire_at(&held,1) == RINGS_QUIET_WINDOWS*RINGS_WINDOW);
    rings_panic(&two);
    for (unsigned i = 0; i < RINGS_WINDOW; ++i) a[i] = 1.f;
    rings_render(&two,a,RINGS_WINDOW);
    for (unsigned i = 0; i < RINGS_WINDOW; ++i) assert(a[i] == 0.f);
    printf("Released voice reclaimed at %.1f ms; neighboring PCM unchanged; %zu host bytes.\n",
           1000. * at / RINGS_RATE, sizeof two);
}

static void tuning_and_timbre(void) {
    static float a[8820], b[8820];
    const unsigned n = sizeof a / sizeof a[0];
    for (unsigned pitch = 45; pitch <= 81; pitch += 12) {
        RingsModal m = {0};
        assert(rings_strike(&m,1,pitch,100,standard));
        rings_render(&m,a,n);
        const double f = 440. * exp2(((double)pitch-69.)/12.);
        assert(amplitude(a,n,f) > 5.*amplitude(a,n,f*.92));
        assert(amplitude(a,n,f) > 5.*amplitude(a,n,f*1.08));
    }
    RingsModal dark = {0}, bright = {0}, center = {0}, soft = {0};
    const RingsTimbre low = {.35f,.31f,0.f}, high = {.35f,.31f,1.f};
    const RingsTimbre middle = {.35f,.5f,1.f};
    assert(rings_strike(&dark,1,69,100,low));
    assert(rings_strike(&bright,1,69,100,high));
    rings_render(&dark,a,n);
    rings_render(&bright,b,n);
    const double overtone = 440.*2.013;
    assert(amplitude(b,n,overtone) > 4.*amplitude(a,n,overtone));
    assert(fabs(amplitude(a,n,440.)-amplitude(b,n,440.)) < .001);
    assert(rings_strike(&center,1,69,100,middle));
    rings_render(&center,a,n);
    assert(amplitude(b,n,overtone) > 20.*amplitude(a,n,overtone));
    assert(rings_strike(&soft,1,69,50,high));
    rings_render(&soft,a,n);
    const double ratio = amplitude(a,n,440.)/amplitude(b,n,440.);
    assert(ratio > .49 && ratio < .51);
}

static void edges(void) {
    RingsModal m = {0};
    const RingsTimbre bad = {NAN,.31f,.6f};
    assert(!rings_strike(&m,0,60,100,standard));
    assert(!rings_strike(&m,1,128,100,standard));
    assert(!rings_strike(&m,1,60,0,standard));
    assert(!rings_strike(&m,1,60,128,standard));
    assert(!rings_strike(&m,1,60,100,bad));
    for (unsigned pass = 0; pass < 32; ++pass) {
        float block[RINGS_WINDOW];
        assert(rings_strike(&m,1,0,127,(RingsTimbre){0.f,.31f,1.f}));
        assert(!rings_strike(&m,1,60,100,standard));
        assert(rings_strike(&m,2,127,127,(RingsTimbre){0.f,.31f,1.f}));
        assert(m.voice[1].partial[1].r2 == 0.f);
        for (unsigned j = 0; j < 16; ++j) {
            rings_render(&m,block,RINGS_WINDOW);
            bounded(block,RINGS_WINDOW);
        }
        rings_panic(&m);
    }
}

int main(void) {
    overlap_and_damping();
    reuse();
    tuning_and_timbre();
    edges();
    return 0;
}
