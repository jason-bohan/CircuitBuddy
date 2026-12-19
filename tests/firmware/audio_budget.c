/* SPDX-License-Identifier: MPL-2.0 */
/* FM-1 audio block budget (ROADMAP "M3 software: audio block budget with the full rig").
 *
 * Built by tests/firmware/test_audio_budget.py with exactly the host simulator's command line
 * (-O2 -ffp-contract=off, the device's float model), with this file in place of
 * platform/fm1-base/host/plat_host.c. It includes that file, so the real firmware
 * (firmware/app.c, its app_render and its panels) is in this translation unit and every
 * engine's own state and entry points are reachable.
 *
 * For each scenario it holds the notes, renders APP_BLOCK-frame blocks through the real
 * app_render, releases, and renders the tails. Each block is timed. The run repeats REPEATS
 * times; per block index the fastest repeat is kept (that removes the host's own interrupts
 * and preemption, which the device does not have), and the scenario reports the mean and the
 * worst of those blocks. It also times a full panel repaint (app_redraw + app_frame) on every
 * engine page and the visualizer, and the host's cycles per nanosecond for the device estimate.
 *
 * Output: one JSON object on stdout. */
#define main cb_simulator_main
#include "plat_host.c"
#undef main

#define AB_BLOCKS 400u        /* 2.3 s held */
#define AB_TAIL 60u           /* 0.35 s of release tails, timed */
#define AB_SETTLE 200u        /* untimed: every tail and level in app_render dies away */
#define AB_REPEATS 7u

static double ab_best[AB_BLOCKS + AB_TAIL];

static void ab_quiet(void){
    app_panic();
    memset(bass_voices,0,sizeof bass_voices);bass_active_count=0;
    memset(fm_voices,0,sizeof fm_voices);fm_active_count=0;
    for(unsigned s=0;s<ORGAN_LANES;s++)organ_reset(s);
    memset(wts_live,0,sizeof wts_live);
    for(unsigned p=0;p<75;p++)cb_seq_velocity[p]=0;
    static int32_t blk[2*APP_BLOCK];
    for(unsigned b=0;b<AB_SETTLE;b++)app_render(blk,APP_BLOCK,4096u);
}

/* What can sound at once. Pitches are MIDI notes; every engine takes 29..103. */
struct ab_rig {
    unsigned wts, wts_lanes;        /* primary WTS voices; extra WTS lanes (each with `wts` voices) */
    unsigned bass;                  /* Bass Poly 4 voices on the standalone lane (0..4) */
    unsigned fm, chord_roots, organ_lanes, organ_voices, takes;
};

static void ab_hold(const struct ab_rig *r, unsigned velocity){
    for(unsigned i=0;i<r->wts;i++)cb_seq_velocity[40+3*i]=velocity;
    for(unsigned lane=0;lane<r->wts_lanes;lane++)
        for(unsigned i=0;i<r->wts;i++)track_wts[lane].voices[41+3*i].velocity=velocity;
    if(r->bass){
        struct bass_lane *l=&bass_lane[BASS_LOCAL_SLOT];
        /* The costliest path: saw-to-square morph, drive into the clipper, resonance and env mod up. */
        l->patch=(struct bass_patch){90,110,1,0,100,80,90,100,64,40};
        for(unsigned i=0;i<r->bass;i++)bass_note(BASS_LOCAL_SLOT,36+5*i,velocity,1);
    }
    if(r->fm){
        fm_lane[6].patch=(struct fm_patch){4,110,90,100};
        for(unsigned i=0;i<r->fm;i++)fm_note(6,48+4*i,velocity,1);
    }
    if(r->chord_roots){
        chord_lane[6].patch=(struct chord_patch){3,1,0,110};      /* Maj7: four notes a root */
        for(unsigned i=0;i<r->chord_roots;i++)chord_note(6,48+5*i,velocity,1);
    }
    for(unsigned lane=0;lane<r->organ_lanes;lane++){
        unsigned slot=lane==0?ORGAN_LOCAL:lane-1;
        organ_settings(slot,3,100);                               /* Full: every drawbar, fast rotor */
        for(unsigned i=0;i<r->organ_voices;i++)organ_key(slot,36+4*i,velocity,1);
    }
    for(unsigned s=0;s<r->takes && s<TRACK_COUNT;s++){
        struct track_clip *c=&track_clips[s];
        if(!c->frames){
            track_begin(s,(TRACK_POOL/TRACK_COUNT)*TRACK_BLOCK);c->frames=c->reserved*TRACK_BLOCK;
            for(unsigned f=0;f<c->frames;f++)*track_at(s,f)=(int16_t)((f*37u)%20000u)-10000;
        }
        if(velocity)track_trigger(s,60,velocity);
    }
}

static void ab_release(const struct ab_rig *r){
    struct ab_rig copy=*r;copy.takes=0;
    ab_hold(&copy,0);
    bass_release(1);fm_release(1);chord_release(1);organ_silence(1);
    for(unsigned lane=0;lane<r->wts_lanes;lane++)
        for(unsigned i=0;i<75;i++)track_wts[lane].voices[i].velocity=0;
}

/* Voices sounding right now, across every engine, for the report. */
static unsigned ab_voices(void){
    unsigned n=bass_active_count+fm_active_count+chord_active_count;
    for(unsigned p=0;p<75;p++)n+=cb_seq_velocity[p]!=0;
    for(unsigned lane=0;lane<6;lane++)n+=track_wts[lane].count;
    for(unsigned s=0;s<ORGAN_LANES;s++)for(unsigned v=0;v<ORGAN_VOICES;v++)
        n+=organ_lanes[s].voices[v].held || organ_lanes[s].voices[v].envelope>0;
    for(unsigned s=0;s<TRACK_COUNT;s++)n+=track_clips[s].playing!=0;
    return n;
}

static double ab_cycles_per_ns(void);
static unsigned ab_first=1;

/* One scenario, timed. capped 0 runs it with the voice budget off (what the rig asks for). */
static void ab_scenario(const char *name, struct ab_rig r, int capped){
    static int32_t blk[2*APP_BLOCK];
    const unsigned total=AB_BLOCKS+AB_TAIL;
    unsigned held_voices=0,cost=0,steals=0;double raw_max=0;
    double clock=ab_cycles_per_ns();
    vb_enabled=(unsigned)capped;
    for(unsigned b=0;b<total;b++)ab_best[b]=1e30;
    for(unsigned rep=0;rep<AB_REPEATS;rep++){
        ab_quiet();
        vb_steals=0;
        ab_hold(&r,100);
        for(unsigned b=0;b<total;b++){
            if(b==AB_BLOCKS)ab_release(&r);
            for(unsigned s=0;b<AB_BLOCKS && s<r.takes;s++)if(!track_clips[s].playing)track_trigger(s,60,100);
            double t0=now_ns();
            app_render(blk,APP_BLOCK,4096u);
            double dt=now_ns()-t0;
            if(dt<ab_best[b])ab_best[b]=dt;
            if(dt>raw_max)raw_max=dt;
            if(b==AB_BLOCKS-1){held_voices=ab_voices();cost=vb_cost_now;steals=vb_steals;}
        }
    }
    vb_enabled=1;
    clock=(clock+ab_cycles_per_ns())/2;
    double sum=0,worst=0;unsigned worst_at=0;
    for(unsigned b=0;b<total;b++){sum+=ab_best[b];if(ab_best[b]>worst){worst=ab_best[b];worst_at=b;}}
    printf("%s  \"%s\": {\"capped\": %d, \"voices\": %u, \"cost\": %u, \"steals\": %u, \"mean_ns_frame\": %.2f, "
           "\"worst_ns_frame\": %.2f, \"worst_block\": %u, \"raw_max_ns_frame\": %.2f, \"cycles_per_ns\": %.3f, "
           "\"mean_cycles_frame\": %.0f, \"worst_cycles_frame\": %.0f}", ab_first?"":",\n", name, capped, held_voices,
           cost, steals, sum/total/APP_BLOCK, worst/APP_BLOCK, worst_at, raw_max/APP_BLOCK, clock,
           sum/total/APP_BLOCK*clock, worst/APP_BLOCK*clock);
    ab_first=0;
}

/* The cap under the real budget. Organ on all seven lanes (eight voices each) is under it; six WTS
 * lanes of eight voices then push past it, so the oldest voices, the Organ's, are stolen. */
static void ab_steal_push(void){
    static int32_t blk[2*APP_BLOCK];
    const struct ab_rig organ7={0,0,0,0,0,7,8,0},wts6={8,6,0,0,0,0,0,0};
    vb_enabled=1;vb_budget=VB_BUDGET;ab_quiet();vb_steals=0;
    ab_hold(&organ7,100);
    for(unsigned b=0;b<40;b++)app_render(blk,APP_BLOCK,4096u);
    unsigned before=vb_cost_now,early=vb_steals;
    ab_hold(&wts6,100);
    app_render(blk,APP_BLOCK,4096u);
    unsigned wanted=vb_cost_now,stolen=vb_steals,fading=0,cut=0,frames=APP_BLOCK;
    float env[ORGAN_LANES][ORGAN_VOICES];
    for(unsigned s=0;s<ORGAN_LANES;s++)for(unsigned v=0;v<ORGAN_VOICES;v++){
        const OrganVoice *o=&organ_lanes[s].voices[v];
        env[s][v]=o->envelope;
        if(vb_organ_flags[s][v]&VB_STOLEN){fading+=o->envelope>0;cut+=o->envelope<=0;}
    }
    /* Each stolen voice falls by the Organ's own release step, frame by frame, to silence. */
    float worst_fall=0;unsigned sounding=fading;
    while(sounding && frames<44100u){
        app_render(blk,APP_BLOCK,4096u);frames+=APP_BLOCK;sounding=0;
        for(unsigned s=0;s<ORGAN_LANES;s++)for(unsigned v=0;v<ORGAN_VOICES;v++){
            const OrganVoice *o=&organ_lanes[s].voices[v];
            if(o->held)continue;
            float fall=(env[s][v]-o->envelope)/APP_BLOCK;if(fall>worst_fall)worst_fall=fall;
            env[s][v]=o->envelope;sounding+=o->envelope>0;
        }
    }
    for(unsigned b=0;b<40;b++)app_render(blk,APP_BLOCK,4096u);
    unsigned newest=0;
    for(unsigned l=0;l<6;l++)for(unsigned i=0;i<8;i++)newest+=track_wts[l].voices[41+3*i].velocity!=0;
    printf("  \"push\": {\"budget\": %u, \"cost_before\": %u, \"steals_before\": %u, \"cost_wanted\": %u, \"stolen\": %u, "
           "\"stolen_fading\": %u, \"stolen_cut\": %u, \"fade_ms\": %.1f, \"worst_fall_per_frame\": %.6f, "
           "\"release_per_frame\": %.6f, \"cost_after\": %u, \"steals_after\": %u, \"newest_held\": %u},\n",
           VB_BUDGET, before, early, wanted, stolen, fading, cut, frames/44.1, worst_fall,
           organ_lanes[ORGAN_LOCAL].release, vb_cost_now, vb_steals, newest);
}

/* No click: one Organ lane of four voices, the budget lowered so that one more WTS voice steals exactly
 * one of them. mode 0 renders with no steal (the reference), 1 with the budget's steal, 2 with the same
 * voice cut to silence at once. Each run is the same deterministic scene, so a run less the reference is
 * exactly what the steal took away: its largest frame-to-frame step is the click, if there is one. */
#define AB_CLICK_FRAMES (8u*APP_BLOCK)
static float ab_click_out[3][AB_CLICK_FRAMES];
static unsigned ab_click(int mode,unsigned preroll){
    static int32_t blk[2*APP_BLOCK];
    const struct ab_rig organ4={0,0,0,0,0,1,4,0};
    vb_enabled=1;vb_budget=VB_BUDGET;ab_quiet();vb_steals=0;
    ab_hold(&organ4,100);
    for(unsigned b=0;b<preroll;b++)app_render(blk,APP_BLOCK,4096u);
    vb_budget=mode?vb_cost_now+VB_WTS_LANE+VB_WTS_VOICE-1:~0u;
    track_wts[0].voices[41].velocity=100;
    if(mode==2){   /* the voice the budget takes (the oldest, the first in its scan), gone at once */
        vb_enabled=0;
        for(unsigned v=0;v<ORGAN_VOICES;v++)if(organ_lanes[ORGAN_LOCAL].voices[v].held){
            organ_lanes[ORGAN_LOCAL].voices[v].held=0;organ_lanes[ORGAN_LOCAL].voices[v].envelope=0;break;
        }
    }
    for(unsigned b=0;b<AB_CLICK_FRAMES/APP_BLOCK;b++){
        app_render(blk,APP_BLOCK,4096u);
        for(unsigned i=0;i<APP_BLOCK;i++)ab_click_out[mode][b*APP_BLOCK+i]=blk[2*i]/8200000.0f;
    }
    unsigned stolen=vb_steals;
    vb_enabled=1;vb_budget=VB_BUDGET;
    return stolen;
}
static void ab_click_report(void){
    /* The steal at twelve moments a block apart, so the cut meets the voice near its peak at least once. */
    unsigned none=0,stolen=0;
    double step[3]={0},peak=0;
    for(unsigned k=0;k<12;k++){
        none+=ab_click(0,60+k);stolen+=ab_click(1,60+k);ab_click(2,60+k);
        for(unsigned m=1;m<3;m++)for(unsigned i=0;i<AB_CLICK_FRAMES;i++){
            double d=ab_click_out[m][i]-ab_click_out[0][i],prev=i?ab_click_out[m][i-1]-ab_click_out[0][i-1]:0;
            if(fabs(d-prev)>step[m])step[m]=fabs(d-prev);
            if(m==2 && fabs(d)>peak)peak=fabs(d);
        }
    }
    printf("  \"click\": {\"trials\": 12, \"reference_steals\": %u, \"stolen\": %u, \"voice_peak\": %.5f, "
           "\"steal_step\": %.6f, \"cut_step\": %.6f}\n", none, stolen, peak, step[1], step[2]);
}

/* A full repaint of one page: what a page change, or the visualizer every frame, costs the main loop. */
static double ab_redraw(enum cb_page page, int visualizer, double *worst){
    cb_enter(page);vz.open=visualizer;
    double best=1e30;*worst=0;
    for(unsigned i=0;i<40;i++){
        app_redraw();
        double t0=now_ns();
        app_frame();
        double dt=now_ns()-t0;
        if(dt<best)best=dt;
        if(dt>*worst)*worst=dt;
    }
    vz.open=0;
    return best;
}

/* The host's core clock while it runs this, measured: a chain of dependent 64-bit integer
 * multiplies, each 3 cycles of latency on every x86-64 core since 2006 (an add chain can be
 * folded at rename on newer cores, a multiply cannot). */
static double ab_cycles_per_ns(void){
#if defined(__x86_64__)
    double best=0;
    for(unsigned rep=0;rep<20;rep++){
        uint64_t x=3,y=1;const uint64_t loops=1000000;
        double t0=now_ns();
        for(uint64_t i=0;i<loops;i++)
            __asm__ volatile("imul %1,%0\n\timul %1,%0\n\timul %1,%0\n\timul %1,%0\n\timul %1,%0\n\t"
                             "imul %1,%0\n\timul %1,%0\n\timul %1,%0\n\timul %1,%0\n\timul %1,%0":"+r"(x):"r"(y));
        double rate=(double)loops*30.0/(now_ns()-t0);
        if(rate>best)best=rate;
    }
    return best;
#else
    return 0;   /* unknown: no device estimate */
#endif
}


/* Exercise the real render with an older, held backing and eight optional detune pairs. */
static void ab_unison_state(const char *stage){
    unsigned organ=0,assigned=0;
    for(unsigned s=0;s<ORGAN_LANES;s++)for(unsigned v=0;v<ORGAN_VOICES;v++)
        organ+=!!organ_lanes[s].voices[v].held;
    for(unsigned p=17;p<34;p++)assigned+=!!track_wts[5].voices[p].velocity;
    printf("  \"%s\":{\"cost\":%u,\"pairs\":%u,\"steals\":%u,\"organ\":%u,\"assigned\":%u}",
           stage,vb_cost_now,wu_count,vb_steals,organ,assigned);
}
static void ab_unison_headroom(void){
    static int32_t blk[2*APP_BLOCK];
    const struct ab_rig organ={0,0,0,0,0,5,8,0}, primary={8,0,0,0,0,0,0,0};
    wu_control=WU_DEFAULT;vb_enabled=1;vb_budget=VB_BUDGET;
    ab_quiet();vb_steals=0;
    ab_hold(&organ,100);
    for(unsigned b=0;b<40;b++)app_render(blk,APP_BLOCK,4096u);
    ab_hold(&primary,100);
    for(unsigned p=17;p<34;p++)track_wts[5].voices[p].velocity=100;
    for(unsigned b=0;b<40;b++)app_render(blk,APP_BLOCK,4096u);
    const unsigned baseline=vb_cost_now;
    ab_unison_state("bypass");printf(",\n");
    wu_control=WU_DEFAULT|WU_ENABLED;
    app_render(blk,APP_BLOCK,4096u);
    ab_unison_state("constrained");printf(",\n");
    /* Tighten just to the original load; already-running pairs must also yield. */
    vb_budget=baseline;
    app_render(blk,APP_BLOCK,4096u);
    ab_unison_state("no_headroom");printf(",\n");
    /* Free the assigned notes and let their tails finish; full doubling comes back. */
    vb_budget=VB_BUDGET;
    for(unsigned p=17;p<34;p++)track_wts[5].voices[p].velocity=0;
    for(unsigned b=0;b<40;b++)app_render(blk,APP_BLOCK,4096u);
    ab_unison_state("recovered");printf(",\n");
    wu_control=WU_DEFAULT;
    for(unsigned b=0;b<40;b++)app_render(blk,APP_BLOCK,4096u);
    ab_unison_state("bypass_again");
}

int main(int argc, char **argv){
    (void)argc;(void)argv;
    plat_host_dir="/tmp";
    boot();
    const struct ab_rig wts8={8,0,0,0,0,0,0,0}, bass={0,0,4,0,0,0,0,0}, fm={0,0,0,6,0,0,0,0},
        chord={0,0,0,0,3,0,0,0}, organ={0,0,0,0,0,1,8,0},
        rig={8,0,4,6,3,1,8,0},                         /* M3: WTS, Bass Poly 4, FM 6, Chord 12, Organ 8 */
        rig_takes={8,0,4,6,3,1,8,7},
        organ2={8,0,4,6,3,2,8,0}, organ4={8,0,4,6,3,4,8,0}, organ7={8,0,4,6,3,7,8,0},
        wts_lanes={8,6,4,6,3,1,8,7},                   /* + 6 extra WTS lanes of 8 voices each */
        everything={16,6,4,6,3,7,8,7};
    printf("{\n \"block\": %u, \"rate\": 44100, \"budget_ns_frame\": %.2f,\n", APP_BLOCK, 1e9/44100.0);
    printf(" \"budget\": %u, \"scenarios\": {\n", VB_BUDGET);
    ab_scenario("idle",(struct ab_rig){0},1);
    ab_scenario("wts_8",wts8,1);
    ab_scenario("bass_poly4",bass,1);
    ab_scenario("fm_6",fm,1);
    ab_scenario("chord_12",chord,1);
    ab_scenario("organ_8",organ,1);
    ab_scenario("wts_1",(struct ab_rig){1,0,0,0,0,0,0,0},1);
    ab_scenario("wts_lane_1",(struct ab_rig){1,1,0,0,0,0,0,0},1);
    ab_scenario("wts_lane_8",(struct ab_rig){8,1,0,0,0,0,0,0},1);
    ab_scenario("organ_1",(struct ab_rig){0,0,0,0,0,1,1,0},1);
    ab_scenario("takes_7",(struct ab_rig){0,0,0,0,0,0,0,7},1);
    ab_scenario("full_rig",rig,1);
    ab_scenario("full_rig_7_takes",rig_takes,1);
    ab_scenario("rig_organ_2_lanes",organ2,1);
    ab_scenario("rig_organ_4_lanes",organ4,1);
    ab_scenario("rig_organ_7_lanes",organ7,1);
    ab_scenario("rig_wts_6_lanes",wts_lanes,1);
    ab_scenario("everything",everything,1);
    ab_scenario("rig_organ_7_lanes_uncapped",organ7,0);
    ab_scenario("rig_wts_6_lanes_uncapped",wts_lanes,0);
    ab_scenario("everything_uncapped",everything,0);
    printf("\n },\n \"steal\": {\n");
    ab_steal_push();
    ab_click_report();
    printf(" },\n \"unison\": {\n");
    ab_unison_headroom();
    printf(" },\n \"redraw_cycles_per_ns\": %.3f,\n \"redraw\": {\n",ab_cycles_per_ns());
    static const struct {const char *name;enum cb_page page;int vz;} pages[]={
        {"synth",CB_SYNTH,0},{"bass",CB_BASS,0},{"chord",CB_CHORD,0},{"fm",CB_FM,0},{"organ",CB_ORGAN,0},
        {"roll",CB_ROLL,0},{"drum",CB_DRUM,0},{"kit",CB_KIT,0},{"engines",CB_ENGINES,0},{"visualizer",CB_SYNTH,1}};
    for(unsigned i=0;i<sizeof pages/sizeof *pages;i++){
        double worst,best=ab_redraw(pages[i].page,pages[i].vz,&worst);
        printf("  \"%s\": {\"best_ns\": %.0f, \"raw_max_ns\": %.0f}%s\n",pages[i].name,best,worst,
               i+1<sizeof pages/sizeof *pages?",":"");
    }
    printf(" }\n}\n");
    return 0;
}
