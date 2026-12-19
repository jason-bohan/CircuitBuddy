/* SPDX-License-Identifier: MPL-2.0 */
/* Standalone test for the FM engine module (firmware/fm.h).
 *
 * The firmware supplies three things the module leans on, and this file stands
 * in for all three so the header builds on its own:
 *   cb_inc[75]      phase increment per pitch, 128 = one cycle at 44.1 kHz
 *   fm_exp2f()      the firmware's 2^x (fastmath.h: the device links no libm)
 *   fm_sin_turns()  the firmware's sine of a phase in turns
 *
 *   cc -std=c11 -Wall -Wextra -Werror -lm tests/firmware/fm_test.c -o /tmp/cb_fm && /tmp/cb_fm
 *
 * There is no <math.h> here on purpose: the device links no libm, so the test
 * carries the double-precision sine and 2^x it needs as a reference (checked
 * against known values first). Linking -lm is then harmless either side of the
 * file name.
 *
 * Asserts: a held note is audible, finite and bounded; depth 0 is a near-pure
 * sine; depth up adds harmonics; release ends in exact silence; and no pitch,
 * ratio, depth or feedback makes a NaN. */
#include <stdint.h>
#include <stdio.h>

static float cb_inc[75];
static float fm_exp2f(float x);
static float fm_sin_turns(float ph);
#include "../../firmware/fm.h"

#define BLOCK 256u
#define RATE 44100u
#define TEST_PI 3.141592653589793

/* --- the two reference functions, in double, good to about 1e-10 ---------- */
static double test_abs(double x){return x<0?-x:x;}
static double test_sin(double x){
    double turns=x/6.283185307179586;
    double k=(double)(long long)(turns+(turns>=0?0.5:-0.5));
    double r=x-k*6.283185307179586;                       /* to (-pi, pi] */
    if(r>1.5707963267948966)r=TEST_PI-r;
    else if(r<-1.5707963267948966)r=-TEST_PI-r;           /* sin(pi-r) = sin r */
    double z=r*r;
    return r*(1.0+z*(-1.0/6.0+z*(1.0/120.0+z*(-1.0/5040.0+z*(1.0/362880.0+
           z*(-1.0/39916800.0+z*(1.0/6227020800.0)))))));
}
static double test_exp2(double x){
    double whole=(double)(long long)(x+(x>=0?0.5:-0.5));
    double f=(x-whole)*0.6931471805599453, term=1.0, sum=1.0;
    for(int i=1;i<14;i++){term*=f/(double)i;sum+=term;}
    int n=(int)whole;
    while(n>0){sum*=2.0;n--;}while(n<0){sum*=0.5;n++;}
    return sum;
}
static double test_sqrt(double x){
    if(x<=0)return 0;
    double y=x>1?x:1;
    for(int i=0;i<12;i++)y=.5*(y+x/y);
    return y;
}
/* The firmware's two maths functions, as this test's stand-ins. */
static float fm_exp2f(float x){return (float)test_exp2((double)x);}
static float fm_sin_turns(float ph){return (float)test_sin(6.283185307179586*(double)ph);}

static int failures;
static unsigned non_finite;
static void check(int ok,const char *what){
    printf("%s %s\n",ok?"ok  ":"FAIL",what);
    if(!ok)failures++;
}
static int finite(float s){return s==s && s<1e30f && s>-1e30f;}

/* Runs the engine the way app_render does: one fm_block per 256 frames, then
   one fm_sample per frame. */
static void render(float *out,unsigned n){
    unsigned i=0;
    while(i<n){
        unsigned block=n-i<BLOCK?n-i:BLOCK;
        fm_block(block);
        for(unsigned j=0;j<block;j++){
            float sample=fm_sample();
            if(!finite(sample))non_finite++;
            out[i++]=sample;
        }
    }
}
static float peak_of(const float *y,unsigned n){
    float peak=0;
    for(unsigned i=0;i<n;i++){
        float a=y[i]<0?-y[i]:y[i];
        if(a>peak)peak=a;
    }
    return peak;
}
static double rms_of(const float *y,unsigned n){
    double sum=0;
    for(unsigned i=0;i<n;i++)sum+=(double)y[i]*(double)y[i];
    return test_sqrt(sum/(double)(n?n:1));
}
/* Least-squares fit of a sine and a cosine at `turns` per sample to y[0..n),
   whose first sample sits `start` frames after note-on. Returns the share of
   the energy the fit cannot explain: about 0 for a pure sine, large when the
   signal has harmonics. */
static double residual_share(const float *y,unsigned n,double turns,unsigned start){
    double ss=0,cc=0,sc=0,ys=0,yc=0,energy=0;
    for(unsigned i=0;i<n;i++){
        double angle=6.283185307179586*turns*(double)(start+i+1);
        double s=test_sin(angle),c=test_sin(angle+1.5707963267948966);
        ss+=s*s;cc+=c*c;sc+=s*c;
        ys+=(double)y[i]*s;yc+=(double)y[i]*c;
        energy+=(double)y[i]*(double)y[i];
    }
    double det=ss*cc-sc*sc,fitted=0;
    if(det>0&&energy>0){
        double a=(ys*cc-yc*sc)/det,b=(yc*ss-ys*sc)/det;
        fitted=a*ys+b*yc;
    }
    return energy>0?1.0-fitted/energy:1.0;
}
/* Lets every note go and runs until the voices have faded out. */
static void silence(void){
    fm_release(1);
    static float sink[BLOCK];
    for(unsigned i=0;i<4*RATE/BLOCK && fm_active_count;i++)render(sink,BLOCK);
}

int main(void){
    /* A4 is exact; the rest of cb_inc comes from semitone steps, which is all
       the module needs to see. */
    cb_inc[40]=(float)(128.0*440.0/44100.0);
    for(unsigned i=41;i<75;i++)cb_inc[i]=(float)((double)cb_inc[i-1]*1.0594630943592953);
    for(unsigned i=40;i-->0;)cb_inc[i]=(float)((double)cb_inc[i+1]/1.0594630943592953);

    check(test_abs(test_sin(TEST_PI/6.0)-0.5)<1e-9,"the test's sine is right at pi/6");
    check(test_abs(test_sin(TEST_PI/2.0)-1.0)<1e-9,"the test's sine is right at pi/2");
    check(test_abs(test_exp2(-5.64)-0.020054)<1e-6,"the test's 2^x is right at 2^-5.64");
    printf("ratios:");
    for(unsigned r=0;r<FM_RATIOS;r++)printf(" %s",fm_ratio_name[r]);
    printf("\n");

    /* The modulator envelope's two ends: 20 ms and about 3 s. */
    check(fm_decay_tau(0)>.015f && fm_decay_tau(0)<.03f,"decay 0 is about 20 ms");
    check(fm_decay_tau(127)>2.5f && fm_decay_tau(127)<3.5f,"decay 127 is about 3 s");

    /* 1. A held note is audible, bounded and made of numbers. */
    fm_lane[fm_slot].patch=(struct fm_patch){1,72,32,64};
    fm_note(fm_slot,60,100,1);
    static float held[2*RATE];
    render(held,2*RATE);
    float held_peak=peak_of(held,2*RATE);
    double held_rms=rms_of(held,2*RATE);
    printf("held: peak %.4f, rms %.4f\n",(double)held_peak,held_rms);
    check(held_peak>.02f,"a held note is not silent");
    check(held_peak<=1.0f,"a held note stays inside full scale");
    check(held_rms>.005,"a held note has real level");

    /* 2. Depth 0 leaves the carrier alone: a pure sine at the note's pitch. */
    silence();
    fm_lane[fm_slot].patch=(struct fm_patch){1,0,0,0};
    fm_note(fm_slot,69,127,1);
    static float pure[3*RATE];
    render(pure,3*RATE);
    double turns=(double)cb_inc[69-29]/128.0;
    double pure_residual=residual_share(pure+16384,4096,turns,16384);
    printf("depth 0: %u samples, unexplained energy %.6f, peak %.4f\n",
           4096u,pure_residual,(double)peak_of(pure+16384,4096));
    check(pure_residual<1e-4,"depth 0 is a near-pure sine");
    check(peak_of(pure+16384,4096)<=1.0f,"the sine stays bounded");

    /* 3. Depth up moves the carrier's phase: the spectrum is no longer one sine. */
    silence();
    fm_lane[fm_slot].patch=(struct fm_patch){1,100,40,110};
    fm_note(fm_slot,69,127,1);
    static float rich[2*RATE];
    render(rich,2*RATE);
    double rich_residual=residual_share(rich+4096,4096,turns,4096);
    printf("depth 100: unexplained energy %.6f, peak %.4f\n",
           rich_residual,(double)peak_of(rich+4096,4096));
    check(rich_residual>.05,"depth up adds harmonics");
    check(peak_of(rich,2*RATE)<=1.0f,"the modulated voice stays bounded");

    /* 4. Release fades to exact silence and frees the voice. */
    silence();
    fm_lane[fm_slot].patch=(struct fm_patch){4,90,50,40};
    fm_note(fm_slot,55,110,1);
    static float before[RATE];
    render(before,RATE);
    check(peak_of(before,RATE)>.02f,"the note sounds before the release");
    fm_release(1);
    static float after[BLOCK];
    unsigned silent_at=0;
    for(unsigned i=0;i<RATE/BLOCK;i++){
        render(after,BLOCK);
        if(!fm_active_count){silent_at=(i+1)*BLOCK;break;}
    }
    printf("released: silent after %u frames, final peak %.6f\n",
           silent_at,(double)peak_of(after,BLOCK));
    check(silent_at && silent_at<RATE,"release decays inside a second");
    check(peak_of(after,BLOCK)==0.0f,"a released voice reaches exact silence");
    fm_sample();
    check(fm_sample()==0.0f,"no voices means no output");

    /* 5. Every ratio, the widest patch, six notes at once: still bounded, still
          finite, and the extremes of the keyboard too. */
    static float stress[4096];
    for(unsigned r=0;r<FM_RATIOS;r++){
        silence();
        fm_lane[fm_slot].patch=(struct fm_patch){(uint8_t)r,127,127,127};
        fm_note(fm_slot,29,127,1);
        fm_note(fm_slot,48,127,1);
        fm_note(fm_slot,55,100,1);
        fm_note(fm_slot,62,90,1);
        fm_note(fm_slot,67,80,1);
        fm_note(fm_slot,103,127,1);
        render(stress,sizeof stress/sizeof stress[0]);
        float peak=peak_of(stress,sizeof stress/sizeof stress[0]);
        printf("ratio %s, six voices: peak %.4f\n",fm_ratio_name[r],(double)peak);
        check(peak<=1.0f,"a full patch stays inside full scale");
        check(peak>.01f,"a full patch still sounds");
    }
    silence();

    check(non_finite==0,"no NaN or infinity anywhere");
    if(failures)printf("%d check(s) failed\n",failures);
    else printf("all FM engine checks passed\n");
    return failures?1:0;
}
