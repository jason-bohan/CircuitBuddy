/* SPDX-License-Identifier: MPL-2.0 */
/* Rhythm kit mixer block cost (ROADMAP "M3 software: audio block budget with the full rig").
 *
 * The real mixer (rhythm-companion/drum-engine.c) with a 16-sound kit of long tails, eight
 * voices sounding, rendered in the Arrhythmia engine's 32-frame blocks at 48 kHz. Built by
 * tests/firmware/test_audio_budget.py with -O2 -ffp-contract=off like the FM-1 bench. Each block is
 * timed; per block index the fastest of the repeats is kept, then the mean and the worst block
 * are reported. Output: one JSON object on stdout.
 *
 *   cc -std=c11 -O2 -ffp-contract=off tests/firmware/kit_budget.c -o /tmp/kb && /tmp/kb */
#define _POSIX_C_SOURCE 199309L
#include <stdio.h>
#include <time.h>
#include "../../rhythm-companion/drum-engine.c"

#define KB_RATE 48000u
#define KB_BLOCK 32u
#define KB_BLOCKS 3000u          /* 2 s: every tail below is still sounding at the end */
#define KB_REPEATS 7u

static double kb_now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec*1e9+t.tv_nsec;}

/* Sixteen sounds; the cymbals, rides and open hats ring for seconds (the worst-case scene's kit). */
static const double kb_seconds[16]={.4,.3,2.4,1.2,2.0,.5,1.6,.3,2.4,.8,1.0,2.2,.6,1.8,.25,2.4};
static int16_t kb_pcm[16][24u*KB_RATE/10u];   /* 2.4 s, the longest */
static double kb_best[KB_BLOCKS];

static double kb_cycles_per_ns(void){
#if defined(__x86_64__)
    double best=0;
    for(unsigned rep=0;rep<10;rep++){
        unsigned long long x=3,y=1;const unsigned long long loops=500000;
        double t0=kb_now();
        for(unsigned long long i=0;i<loops;i++)
            __asm__ volatile("imul %1,%0\n\timul %1,%0\n\timul %1,%0\n\timul %1,%0\n\timul %1,%0\n\t"
                             "imul %1,%0\n\timul %1,%0\n\timul %1,%0\n\timul %1,%0\n\timul %1,%0":"+r"(x):"r"(y));
        double rate=(double)loops*30.0/(kb_now()-t0);
        if(rate>best)best=rate;
    }
    return best;
#else
    return 0;
#endif
}

/* hits: 0 (idle), 8 (the eight longest tails) or 16 (all sixteen sounds on one step: eight take
 * voices and eight more replace the oldest). filtered: every hit carries a cutoff lock, so each voice
 * runs its low-pass (the costlier path). */
static const unsigned kb_longest[8]={2,3,4,6,8,11,13,15};
static void kb_scenario(const char *name,unsigned hits,int filtered,int last){
    static int16_t out[KB_BLOCK];
    double clock=kb_cycles_per_ns();
    unsigned peak=0;
    for(unsigned b=0;b<KB_BLOCKS;b++)kb_best[b]=1e30;
    for(unsigned rep=0;rep<KB_REPEATS;rep++){
        kit_clear();
        for(unsigned s=0;s<hits;s++){
            unsigned sound=hits==8?kb_longest[s]:s;
            kit_hit_shaped(kb_pcm[sound],(uint32_t)(kb_seconds[sound]*KB_RATE),100,0,filtered?70:127);
        }
        for(unsigned b=0;b<KB_BLOCKS;b++){
            double t0=kb_now();
            kit_render(out,KB_BLOCK);
            double dt=kb_now()-t0;
            if(dt<kb_best[b])kb_best[b]=dt;
            if(b==KB_BLOCKS/2 && kit_active()>peak)peak=kit_active();
        }
    }
    clock=(clock+kb_cycles_per_ns())/2;
    double sum=0,worst=0;unsigned at=0;
    for(unsigned b=0;b<KB_BLOCKS;b++){sum+=kb_best[b];if(kb_best[b]>worst){worst=kb_best[b];at=b;}}
    printf("  \"%s\": {\"voices\": %u, \"mean_ns_frame\": %.2f, \"worst_ns_frame\": %.2f, \"worst_block\": %u, "
           "\"cycles_per_ns\": %.3f, \"mean_cycles_frame\": %.1f, \"worst_cycles_frame\": %.1f}%s\n",
           name,peak,sum/KB_BLOCKS/KB_BLOCK,worst/KB_BLOCK,at,clock,sum/KB_BLOCKS/KB_BLOCK*clock,worst/KB_BLOCK*clock,
           last?"":",");
}

int main(void){
    unsigned seed=1;
    for(unsigned s=0;s<16;s++)for(unsigned i=0;i<sizeof kb_pcm[s]/2;i++){
        seed=seed*1664525u+1013904223u;
        kb_pcm[s][i]=(int16_t)((int)(seed>>16)-32768);
    }
    printf("{\n \"block\": %u, \"rate\": %u, \"budget_ns_frame\": %.2f, \"voices_max\": %u,\n \"scenarios\": {\n",
           KB_BLOCK,KB_RATE,1e9/KB_RATE,KIT_VOICES);
    kb_scenario("kit_idle",0,0,0);
    kb_scenario("kit_8_tails",8,0,0);
    kb_scenario("kit_8_tails_filtered",8,1,0);
    kb_scenario("kit_16_hit_step_filtered",16,1,1);
    printf(" }\n}\n");
    return 0;
}
