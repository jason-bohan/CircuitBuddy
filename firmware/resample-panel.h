/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_RESAMPLE_PANEL_H
#define CB_RESAMPLE_PANEL_H

static void panel_resample_stage(void){
    unsigned frames=cb_take_count,capacity=cb_record?track_clips[track_focus].reserved*TRACK_BLOCK:track_free(track_focus);
    if(!capacity)capacity=1;
    unsigned filled=frames*223/capacity;
    panel_stage(80);cv_rect(0,40,224,1,P_RULE);
    if(cb_record){
        // Use the published prefix of this take; the audio callback appends after it.
        for(unsigned x=0;x<filled;x++){
            unsigned start=x*capacity/224,end=(x+1)*capacity/224;int lo=0,hi=0;
            for(unsigned j=start;j<end && j<frames;j++){
                int v=*track_at(track_focus,j);if(v<lo)lo=v;if(v>hi)hi=v;
            }
            cv_rect(x,40-hi*36/32768,1,1+(hi-lo)*36/32768,P_REC);
        }
        cv_rect(filled,4,2,72,P_TEXT);
    }else if(frames){cb_take_waveform();panel_wave(cb_take_peaks,224,80,0,223,P_WAVE);}
    else cv_text(10,25,&FONT_B,"No take recorded",P_GRAY);
    cv_blit(8,50);
    cv_begin(224,20,C_BLACK);cv_rect(0,0,224,4,P_RULE);cv_rect(0,0,filled,4,P_REC);
    char time[40];panel_value(time,"",frames*1000/22050," / ");panel_value(time+panel_len(time),"",capacity*1000/22050," ms");
    cv_text(0,4,&FONT_T,time,P_GRAY);cv_text(148,4,&FONT_T,"Internal mix",P_GRAY);cv_blit(8,136);
}
static void panel_resample(void){
    char slot[20]="LOCAL";if(track_focus<TRACK_LOCAL)panel_value(slot,"SLOT ",track_focus+3,"");
    panel_header("RESAMPLE",slot,P_REC,"22.05 kHz");
    panel_title(cb_record?"Recording":cb_take_count?"Current take":"Resample","");
    if(cb_record){cv_begin(20,20,C_BLACK);for(int y=-8;y<=8;y++)for(int x=-8;x<=8;x++)if(x*x+y*y<=64)cv_rect(x+9,y+9,1,1,P_REC);cv_blit(206,24);}
    panel_resample_stage();
    panel_control(0,"Source","Internal mix",-1,P_REC);
    if(!cb_record && cb_take_count)panel_control(1,"SEL","Use take",-1,P_MINT);
    if(cb_save_status[0])draw_text_box(8,192,224,&FONT_XS,cb_save_status,P_TEXT,0);
    if(rs_picking())panel_keys(PK("SEL","Turn: pick",0),PK("SAVE","Write",P_REC),PK("SEQ","Cancel",0));
    else if(cb_assigned_resample())
        panel_keys(PK("ENV",cb_record?"Stop":"Capture",P_REC),PK("REC","Phrase",P_REC),PK("SAVE","To SD",P_MINT));
    else panel_keys(PK("REC",cb_record?"Stop":"Capture",P_REC),PK("PLAY","Hear",0),PK("SAVE","To SD",P_MINT));
}
#endif
