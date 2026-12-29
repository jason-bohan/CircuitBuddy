/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_ROLL_PANEL_H
#define CB_ROLL_PANEL_H

/* The green window is the Rhythm's four visible pitches. Mark every column
   with higher/lower attacks, even in overview and on occupied edge rows. */
static void panel_pitch_hint(unsigned step,unsigned pitch,unsigned first,unsigned columns,unsigned width){
    if(step<first || step>=first+columns || (pitch>=cb_roll_base && pitch<cb_roll_base+4u))return;
    int x=(step-first)*width+width/2,above=pitch>cb_roll_base;
    for(int y=0;y<3;y++)cv_rect(x-y,above?y:86-y,1+y*2,1,P_LILAC);
}
/* Keep REC visible when the player leaves the grid for the instrument. */
static void panel_record_header(void){
    if(!direct.connected || direct.parts_parked || !hub_focus || hub_focus>7 || hpf_recall_reading())return;
    if(cb_page!=CB_SYNTH && cb_page!=CB_BASS && cb_page!=CB_ORGAN &&
       cb_page!=CB_FM && cb_page!=CB_CHORD && cb_page!=CB_FORMANT)return;
    struct hp_dir *d=hp_table(0);
    if(!d || d->rec_slot!=hub_focus || d->rec_state==HP_IDLE)return;
    struct hp_part *p=hp_active(d,hub_focus);
    if(!p)return;
    unsigned bit=hp_modebit(hub_focus);
    char legend[18];panel_value(legend,hp_fixed&bit?"FIXED ":"GROW ",1+p->pos/96u,"/");
    cb_number(p->bars,legend+panel_len(legend));
    panel_header(d->rec_state==HP_ARMED?"ARMED":d->rec_state==HP_INPUT?"WAIT KEY":"REC",
        hp_replace&bit?"REPLACE":"OVERDUB",P_REC,legend);
}
static void panel_roll(void){
    unsigned selected=0,selectedPitch=0,selectedGate=0;
    unsigned detail=cb_roll_detail_active(&selected,&selectedPitch,&selectedGate);
    unsigned poly=cb_live_state && cb_poly_ready;
    unsigned first=cb_roll_zoom==2?(cb_roll_page&1)*8:0;
    unsigned columns=cb_roll_zoom==2?8:16;
    unsigned low=103,high=29;
    for(unsigned s=0;s<16;s++){
        unsigned pitch=cb_roll_notes[2*s];if(!pitch)continue;
        if(pitch<low)low=pitch;
        if(pitch>high)high=pitch;
    }
    if(poly){for(unsigned i=0;i<cb_segment_count;i++){unsigned p=cb_segments[i].pitch;if(p<low)low=p;if(p>high)high=p;}}
    if(cb_carry_gate){if(cb_carry_pitch<low)low=cb_carry_pitch;if(cb_carry_pitch>high)high=cb_carry_pitch;}
    if(cb_roll_zoom==2){low=cb_roll_base;high=low+3;}
    else if(high<low){low=cb_roll_base;high=low+3;}
    if(cb_roll_zoom==1){
        while(high-low<15 && (low>29 || high<103)){if(low>29)low--;if(high-low<15 && high<103)high++;}
    }
    while(high-low<3){if(low>29)low--;else high++;}
    uint16_t blue=P_SKY,white=P_TEXT;
    unsigned labels=1u+selected+(cb_live_state<<8)+(cb_live_mode<<11)+(cb_live_bar<<12)+(cb_roll_zoom<<16);
    if(detail)labels=(labels*16777619u ^ selectedPitch)*16777619u ^ selectedGate ^ (cb_detail_vel<<20);
    labels=labels*16777619u ^ (cb_organ_view(cb_page)?organ_speed[organ_slot]:cb_bass_view(cb_page)?bass_lane[bass_slot].patch.resonance:cb_scan);
    labels=(labels*16777619u ^ cb_roll_pin)*16777619u ^ cb_detail_scan ^ cb_roll_base ^ (cb_roll_page<<7);
    const unsigned held=detail && cb_roll_held();
    labels=labels*16777619u ^ held;
    unsigned slot=hp_roll_slot();
    struct hp_dir *dir=slot && !hpf_recall_reading()?hp_table(0):0;
    unsigned bars=dir?dir->parts[slot-1].bars:1;
    unsigned fixed=slot && (hp_fixed&hp_modebit(slot));
    labels=labels*16777619u ^ (dir && dir->running?1u<<12:0u) ^ (slot<<8) ^ (bars<<1) ^ fixed;
    unsigned refresh=labels!=cb_roll_labels;cb_roll_labels=labels;
    char heading[32];panel_value(heading,"BAR ",cb_live_bar+1,cb_live_state==3?"  REC":cb_roll_pin?"  PIN":"");
    if(refresh){
        if(slot){
            const char *engine=cb_organ_view(cb_page)?" ORGAN":cb_bass_view(cb_page)?" BASS":
                cb_fm_view(cb_page)?" FM":cb_chord_view(cb_page)?" CHORD":cb_formant_view(cb_page)?" FORMANT":
                cb_resample_roll(cb_page)?" SAMPLE":" WTS";
            char track[20];panel_value(track,"T",slot+1,engine);
            panel_value(heading,cb_roll_pin?"PIN ":"BAR ",cb_live_bar+1,"/");
            cb_number(bars,heading+panel_len(heading));
            const char *phase=cb_live_state==1?"ARMED":cb_live_state==2?"WAIT KEY":
                cb_live_state==3?"REC":dir && dir->running?"PLAY":"STOP";
            panel_header(track,phase,cb_live_state==3?P_REC:blue,heading);
        }else panel_header("GRID",cb_organ_view(cb_page)?"ORGAN":cb_bass_view(cb_page)?"BASS":"WTS",blue,heading);
        static const char *const zoom_names[3]={"16-Step","Wide 2-Oct","CR 8x4"};
        const char *title=zoom_names[cb_roll_zoom%3];
        if(detail && (selectedPitch<cb_roll_base || selectedPitch>cb_roll_base+3 || selected/8!=(cb_roll_page&1)))
            title=selected/8?"CR: Page 2":"CR: Page 1";
        if(slot){
            /* Match the controls left to right. The state, action and length
               stay visible during a pass and when a step has focus. */
            cv_begin(240,31,C_BLACK);
            cv_text(8,0,&FONT_T,held?"WRITE":"K3  WRITE",P_GRAY);
            cv_text(124,0,&FONT_T,"PRESETS  LENGTH",P_GRAY);
            cv_text(8,11,&FONT_B,cb_live_mode?"Replace":"Overdub",cb_live_mode?P_REC:P_MINT);
            cv_text(124,11,&FONT_B,fixed?"Fixed loop":"Growing take",P_SKY);
            cv_blit(0,19);
        }else panel_title(title,cb_live_mode?"REPLACE":"OVERDUB");
    }
    panel_stage(96);
    unsigned width=224/columns,rowHeight=80/(high-low+1);
    if(rowHeight>14)rowHeight=14;
    if(rowHeight<1)rowHeight=1;
    for(unsigned pitch=low;pitch<=high;pitch++){
        unsigned pc=pitch%12;
        if(pc==1||pc==3||pc==6||pc==8||pc==10)
            cv_rect(0,4+(high-pitch)*80/(high-low+1),224,rowHeight,RGB(14,22,29));
    }
    for(unsigned c=0;c<columns;c++)cv_rect(c*width,4,1,80,c%4?P_GRID:P_RULE);
    /* Show where the Circuit Rhythm's 8x4 pad window sits inside wider views. */
    if(columns==16 && cb_roll_base+3>=low && cb_roll_base<=high){
        unsigned cr_lo=cb_roll_base<low?low:cb_roll_base,cr_hi=cb_roll_base+3>high?high:cb_roll_base+3;
        unsigned vy=4+(high-cr_hi)*80/(high-low+1);
        unsigned vh=4+(high-cr_lo)*80/(high-low+1)+rowHeight-vy;
        unsigned vx=(cb_roll_page&1)*8*width;
        cv_rect(vx,vy,8*width,1,P_MINT);
        cv_rect(vx,vy+vh-1,8*width,1,P_MINT);
    }
    if(poly){
        for(unsigned i=0;i<cb_segment_count;i++){struct roll_segment n=cb_segments[i];
            if(n.pitch<low||n.pitch>high)continue;
            int x=(int)(n.start*width/6)-(int)(first*width);
            int end=(int)((n.start+n.length)*width+5)/6-(int)(first*width);
            int l=x<0?0:x,r=end>224?224:end;if(r<=l)continue;
            unsigned y=4+(high-n.pitch)*80/(high-low+1);
            cv_rect(l,y,r-l,rowHeight,detail&&n.pitch==selectedPitch&&n.start==selected*6?RGB(183,142,226):blue);
            if(n.attack&&x>=0){cv_rect(x,y,1,rowHeight,C_BLACK);if(r>x+1)cv_rect(x+1,y,1,rowHeight,white);}
        }
    }
    if(!poly && cb_live_state && cb_carry_gate && !detail){
        unsigned ticks=cb_carry_gate;
        for(unsigned i=0;i<16;i++)if(cb_roll_notes[2*i]){if(i*6<ticks)ticks=i*6;break;}
        if(ticks)cv_rect(0,4+(high-cb_carry_pitch)*80/(high-low+1),(ticks*width+5)/6,rowHeight,blue);
    }
    for(unsigned s=0;!poly && s<16;s++){
        unsigned pitch=cb_roll_notes[2*s],gate=cb_roll_notes[2*s+1];
        if(!pitch || pitch<low || pitch>high)continue;
        /* The legacy single-note snapshot ends a gate at the next onset. */
        for(unsigned d=1;d<16 && d*6<gate;d++)if(cb_roll_notes[((s+d)&15)*2]){gate=d*6;break;}
        int y=4+(high-pitch)*80/(high-low+1);
        for(int wrap=cb_live_state?0:-1;wrap<=0;wrap++){
            int start=((int)s+16*wrap-(int)first)*(int)width;
            int end=start+(int)((gate*width+5)/6);
            int left=start<0?0:start,right=end>224?224:end;
            if(right<=left)continue;
            cv_rect(left,y,right-left,rowHeight,detail && s==selected?RGB(183,142,226):blue);
            if(start>=0){cv_rect(start,y,1,rowHeight,C_BLACK);
                if(right>start+1)cv_rect(start+1,y,1,rowHeight,white);}
        }
    }
    if(cb_roll_cursor>=first && cb_roll_cursor<first+columns)
        cv_rect((cb_roll_cursor-first)*width,4,2,80,white);
    for(unsigned i=0;i<16;i++)cv_rect(1+i*14,88,12,4,i==cb_roll_cursor?white:cb_roll_notes[2*i]?blue:P_RULE);
    if(poly){
        for(unsigned i=0;i<cb_segment_count;i++)if(cb_segments[i].attack)
            panel_pitch_hint(cb_segments[i].start/6u,cb_segments[i].pitch,first,columns,width);
    }else for(unsigned s=first;s<first+columns;s++)if(cb_roll_notes[2*s])
        panel_pitch_hint(s,cb_roll_notes[2*s],first,columns,width);
    cv_blit(8,50);
    if(!refresh)return;
    char val[24];
    static const char *const names[]={"C","C#","D","D#","E","F","F#","G","G#","A","A#","B"};
    if(held){
        char note[24];panel_value(note,names[selectedPitch%12],selectedPitch/12-1," K1 Gate");
        panel_value(val,"",selectedGate," ticks");panel_control(0,note,val,selectedGate>127?127:(int)selectedGate,P_LILAC);
        cb_number(cb_detail_vel,val);panel_control(1,"K2 Vel",val,cb_detail_vel,P_LILAC);
    }else{
        /* Browsing: K1 left/right and K2 up/down pick a note; K4 keeps the overview knob. */
        const char *state=cb_live_state==1?"Armed":cb_live_state==2?"Wait input":cb_live_state==3?"Recording":cb_live_state==4?"Playback":"Overview";
        if(slot && cb_live_state==HP_IDLE)state=dir && dir->running?"Playing":"Stopped";
        if(detail){panel_value(val,names[selectedPitch%12],selectedPitch/12-1," Step ");char *at=val;while(*at)at++;cb_number(selected+1,at);}
        panel_control(0,"K1/K2 Move",detail?val:state,-1,detail?P_LILAC:blue);
        unsigned knob=cb_organ_view(cb_page)?organ_speed[organ_slot]:cb_bass_view(cb_page)?bass_lane[bass_slot].patch.resonance:cb_scan;
        cb_number(knob,val);panel_control(1,cb_organ_view(cb_page)?"K4 Rotor":cb_bass_view(cb_page)?"K4 Res":"K4 Scan",val,knob,blue);
    }
    if(slot){
        const char *rec=cb_live_state==3?"End":cb_live_state==1 || cb_live_state==2?"Cancel":"Arm";
        const char *sel=detail?(cb_detail_scan && !cb_organ_view(cb_page)?"Clear":"Go CR"):"Note";
        panel_keys(PK("EDIT",cb_roll_zoom==2?"8x4":cb_roll_zoom==1?"Wide":"16",0),PK("SEL",sel,P_SKY),PK("REC",rec,P_REC));
    }else if(detail && cb_detail_scan && !cb_organ_view(cb_page))panel_keys(PK("EDIT","Zoom",0),PK("SEL","Clear lock",P_LILAC),PK("REC","Arm",P_REC));
    else if(detail)panel_keys(PK("EDIT","Zoom",0),PK("SEL","Go CR",P_SKY),PK("REC","Arm",P_REC));
    else panel_keys(PK("EDIT","Zoom",0),PK("SEL","Note",0),PK("REC","Arm",P_REC));
}
#endif
