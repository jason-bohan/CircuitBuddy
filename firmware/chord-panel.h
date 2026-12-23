/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_CHORD_PANEL_H
#define CB_CHORD_PANEL_H

/* Chord: the notes of the chord on a two-octave keyboard; a dark dot marks the root. */
static void panel_chord(void){
    struct chord_patch p=chord_lane[chord_slot].patch;char slot[20]="LOCAL",title[24];
    if(chord_slot<6)panel_value(slot,"SLOT ",chord_slot+3,"");
    panel_header("ENGINE","CHORD",P_SKY,slot);
    static const char *const names[]={"C","C#","D","D#","E","F","F#","G","G#","A","A#","B"};
    unsigned root=60;
    for(unsigned k=0;k<75;k++)if(chord_lane[chord_slot].owners[k]){root=k+29;break;}
    uint8_t notes[4];unsigned n=chord_notes(root,&p,notes),low=root;
    for(unsigned i=0;i<n;i++)if(notes[i]<low)low=notes[i];
    unsigned base=low-low%12;
    unsigned q=p.quality<CHORD_QUALITIES?p.quality:0,v=p.voicing<CHORD_VOICINGS?p.voicing:0,st=p.strum<CHORD_STRUMS?p.strum:0;
    char *o=title;
    for(const char *c=names[root%12];*c;)*o++=*c++;
    *o++=' ';
    for(const char *c=chord_quality_name[q];*c;)*o++=*c++;
    *o=0;
    panel_title(title,"");
    panel_stage(70);
    static const uint8_t white[7]={0,2,4,5,7,9,11},black_at[5]={1,3,6,8,10},black_x[5]={11,27,59,75,91};
    for(unsigned oct=0;oct<2;oct++){
        for(unsigned w=0;w<7;w++){
            unsigned pitch=base+oct*12+white[w],lit=0;
            for(unsigned i=0;i<n;i++)if(notes[i]==pitch)lit=1+(pitch==root);
            cv_rect(oct*112+w*16,6,15,58,lit?P_SKY:RGB(200,206,212));
            if(lit==2)cv_rect(oct*112+w*16+4,52,7,7,C_BLACK);   /* the root */
        }
        for(unsigned b=0;b<5;b++){
            unsigned pitch=base+oct*12+black_at[b],lit=0;
            for(unsigned i=0;i<n;i++)if(notes[i]==pitch)lit=1+(pitch==root);
            cv_rect(oct*112+black_x[b],6,10,34,lit?P_SKY:RGB(30,36,42));
            if(lit==2)cv_rect(oct*112+black_x[b]+2,28,6,6,C_BLACK);
        }
    }
    for(unsigned i=0;i<n;i++)if(notes[i]>=base+24)cv_rect(220,6,3,58,P_SKY);  /* a note above the shown range */
    cv_blit(8,50);
    char strum[32]="STRUM  ";for(char *e=strum+7,*c=(char *)chord_strum_name[st];*c;)*e++=*c++,*e=0;
    draw_text_box(8,126,224,&FONT_XS,strum,st?P_SKY:P_GRAY,0);
    if(cb_knob_page){
        unsigned tone=p.tone>127?127:p.tone;char tn[12];cb_number(tone,tn);
        panel_control(0,"K1 Strum 2/2",chord_strum_name[st],st*127/(CHORD_STRUMS-1),P_SKY);
        panel_control(1,"K2 Tone",tn,tone,P_SKY);
    }else{
        panel_control(0,"K1 Quality 1/2",chord_quality_name[q],q*127/(CHORD_QUALITIES-1),P_SKY);
        panel_control(1,"K2 Voicing",chord_voicing_name[v],v*127/(CHORD_VOICINGS-1),P_SKY);
    }
    panel_keys(PK("SEL","Strum",0),PK("REC","Phrase",P_REC),PK("SEQ","Back",0));
}
#endif
