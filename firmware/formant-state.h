/* SPDX-License-Identifier: MPL-2.0 */
/* 104: open/update/close the Rhythm-owned view; 104,4 carries Decay..Breath.
 * 105: encoder or local exit (control 0 preset, 1 vowel, 2 attack, 3 exit,
 * 4..9 Decay, Sustain, Release, Shift, Bandwidth, Breath = CC 23..28). */
static uint8_t formant_preset,formant_morph,formant_attack,formant_saved;
/* The six macros past Attack, as the bridge last observed them on track 8.
 * A clear bit in formant_known means the bridge has not seen that one yet. */
enum { FORMANT_DECAY, FORMANT_SUSTAIN, FORMANT_RELEASE, FORMANT_SHIFT, FORMANT_BANDWIDTH, FORMANT_BREATH };
static uint8_t formant_extra[6],formant_known;
static unsigned formant_remote_close,formant_available;

static int formant_message(const uint8_t *p,unsigned n){
    if(n==6 && p[4]==3 && p[5]<=1){formant_available=p[5];return 1;}
    if(n==12 && p[4]==4){
        if(p[5]>63)return 1;
        for(unsigned i=0;i<6;i++)if(p[6+i]>127)return 1;
        unsigned changed=formant_known!=p[5];
        for(unsigned i=0;i<6;i++){changed|=formant_extra[i]!=p[6+i];formant_extra[i]=p[6+i];}
        formant_known=p[5];
        if(changed && cb_page==CB_FORMANT)cb_dirty=1;
        return 1;
    }
    if(n==5 && p[4]==2){
        if(cb_page==CB_FORMANT){formant_remote_close=1;cb_enter(CB_SYNTH);formant_remote_close=0;}
        return 1;
    }
    if(n!=9 || p[4]>1 || (p[5]>=16 && p[5]!=127) ||
       p[6]>127 || p[7]>127 || p[8]>1)return 1;
    if(p[4]==1 && cb_page!=CB_FORMANT)return 1;
    unsigned changed=formant_preset!=p[5] || formant_morph!=p[6] ||
                     formant_attack!=p[7] || formant_saved!=p[8];
    formant_preset=p[5];formant_morph=p[6];formant_attack=p[7];formant_saved=p[8];
    if(cb_page!=CB_FORMANT)cb_enter(CB_FORMANT);
    if(changed)cb_dirty=1;
    return 1;
}

static int hub_formant_control(unsigned control,int delta);
static void formant_control(unsigned control,int delta){
    if(!delta)return;
    if(hub_formant_control(control,delta))return;   /* on the hub, the FM-1 sends Track 8's CCs itself */
    uint8_t m[]={240,125,67,66,105,control,(uint8_t)cb_bound(64+delta,127),247};
    plat_sysex_send(m,sizeof m);
}

/* The four Formant pages (cb_knob_page): K1 and K2 control numbers on each. */
#define FORMANT_PAGES 4
static const uint8_t formant_page_controls[FORMANT_PAGES][2]={
    {1,4+FORMANT_SHIFT},           /* Voice: Vowel, Shift */
    {2,4+FORMANT_DECAY},           /* Envelope: Attack, Decay */
    {4+FORMANT_SUSTAIN,4+FORMANT_RELEASE}, /* Tail/Tone: Sustain, Release */
    {4+FORMANT_BANDWIDTH,4+FORMANT_BREATH} /* Texture: Bandwidth, Breath */
};
/* SELECT turns the page here; SEL press steps the preset, wrapping after the 16th. */
static void formant_input(int sel,int k1,int k2,unsigned sel_pressed){
    if(sel){
        unsigned page=(unsigned)cb_bound((int)cb_knob_page+sel,FORMANT_PAGES-1);
        if(page!=cb_knob_page){cb_knob_page=page;cb_dirty=1;}
    }
    if(sel_pressed)formant_control(0,formant_preset==15?-15:1);
    unsigned page=cb_knob_page<FORMANT_PAGES?cb_knob_page:0;
    formant_control(formant_page_controls[page][0],k1);
    formant_control(formant_page_controls[page][1],k2);
}
