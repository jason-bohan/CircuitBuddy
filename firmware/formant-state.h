/* SPDX-License-Identifier: MPL-2.0 */
/* 104: open/update/close the Rhythm-owned view. 105: encoder or local exit. */
static uint8_t formant_preset,formant_morph,formant_attack,formant_saved;
static unsigned formant_remote_close,formant_available;

static int formant_message(const uint8_t *p,unsigned n){
    if(n==6 && p[4]==3 && p[5]<=1){formant_available=p[5];return 1;}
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

static void formant_control(unsigned control,int delta){
    if(!delta)return;
    uint8_t m[]={240,125,67,66,105,control,(uint8_t)cb_bound(64+delta,127),247};
    plat_sysex_send(m,sizeof m);
}
