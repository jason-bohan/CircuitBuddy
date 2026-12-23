/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SAMPLE_EDITOR_PANEL_H
#define CB_SAMPLE_EDITOR_PANEL_H

static int cb_plot_x(unsigned mark){return ((int)mark-(int)cb_view_lo)*223/(int)(cb_view_hi-cb_view_lo);}
static void panel_sample_editor_plot(void){
    panel_stage(102);
    if(!cb_editor_frames){
        const char *status=cb_loading?"Loading audition":cb_message[0]?cb_message:"No audio in RAM";
        cv_text(10,30,&FONT_B,status,P_TEXT);cv_rect(10,62,204,3,P_RULE);
        if(cb_loading && cb_expected)cv_rect(10,62,204*cb_received/cb_expected,3,P_MINT);
        cv_blit(8,50);return;
    }
    int a=cb_plot_x(cb_trim_in),b=cb_plot_x(cb_trim_out);
    int l=cb_plot_x(cb_loop_in),r=cb_plot_x(cb_loop_out);
    if(cb_zoomed())cv_rect(a,6,b-a+1,90,RGB(17,33,39));
    if(cb_editor_loop)cv_rect(l,6,r-l+1,90,RGB(34,28,54));
    for(int x=28;x<224;x+=28)cv_rect(x,6,1,90,P_GRID);
    panel_wave(cb_plot_peaks(),224,102,a,b,P_WAVE);
    uint16_t trim=cb_editor_loop?panel_mix(P_STAGE,P_TRIM,45):P_TRIM;
    uint16_t loop=cb_editor_loop?P_LOOP:panel_mix(P_STAGE,P_LOOP,45);
    int tw=cb_editor_loop?1:2,lw=cb_editor_loop?2:1;
    cv_rect(a,3,tw,90,trim);cv_rect(b-tw+1,3,tw,90,trim);
    cv_rect(a,3,7,3,trim);cv_rect(b-6,3,7,3,trim);
    cv_rect(l,58,lw,38,loop);cv_rect(r-lw+1,58,lw,38,loop);cv_rect(l,95,r-l+1,1,loop);
    for(int k=0;k<6;k++){cv_rect(l+k,90+k,1,6-k,loop);cv_rect(r-k,90+k,1,6-k,loop);}
    unsigned cursor=cb_editor_cursor;
    if(cursor>=cb_view_lo && cursor<=cb_view_hi && cursor!=CB_MARK_MAX)cv_rect(cb_plot_x(cursor),6,1,90,P_TEXT);
    if(cb_zoomed()){
        cv_text(4,7,&FONT_XS,"ZOOM",P_GRAY);
        cv_rect(0,99,224,2,P_RULE);
        unsigned start=cb_view_lo*222/CB_MARK_MAX,end=cb_view_hi*222/CB_MARK_MAX;
        cv_rect(start,99,end-start+2,2,P_TEXT);
    }
    if(panel_fine){cv_rect(178,4,42,14,P_TEXT);cv_text(187,2,&FONT_XS,"FINE",C_BLACK);}
    cv_blit(8,50);
}
static void panel_sample_editor(void){
    char right[36],ms[18],value[24];
    unsigned duration=cb_editor_rate?cb_editor_frames*1000u/cb_editor_rate:0;
    panel_value(right,"PAD ",cb_drum_track+1,"");
    if(duration){unsigned len=panel_len(right);panel_value(right+len,"  /  ",duration," ms");}
    panel_header("SAMPLE",cb_editor_loop?"LOOP":"TRIM",P_MINT,right);panel_title(cb_drum_title,"");
    panel_sample_editor_plot();
    uint16_t active=cb_editor_loop?P_LOOP:P_TRIM;
    if(cb_dest_mode){
        cv_begin(224,49,C_BLACK);cv_rect(0,0,224,1,P_RULE);
        cv_text(0,1,&FONT_XS,cb_dest_mode==2?"Writing to SD":cb_editor_loop?"Save loop to":"Save trim to",active);
        panel_value(value,"Pad ",cb_destination+1,"");cv_text(0,14,&FONT_M,value,P_TEXT);
        for(unsigned i=0;i<8;i++){
            int x=122+(i%4)*26,y=3+(i/4)*14;uint16_t c=panel_pad[i];
            cv_rect(x,y,23,12,i==cb_destination?c:panel_mix(C_BLACK,c,20));
            panel_frame(x,y,23,12,i==cb_destination?P_TEXT:panel_mix(C_BLACK,c,70));
        }
        cv_blit(8,156);
        char warning[96]="Replaces ",name[96];const char *dst=cb_kit_names[cb_destination];
        if(cb_destination==cb_drum_track)dst=cb_drum_title;
        panel_filename(dst,name,164,&FONT_T);
        cb_copy(warning+9,sizeof warning-9,(const uint8_t*)(*name?name:value),85);
        draw_text_box(8,194,224,&FONT_T,warning,cb_destination==cb_drum_track?P_WARN:P_GRAY,0);
        if(cb_dest_mode==2)panel_keys(PK("SD","Verifying WAV",P_MINT),PN,PN);
        else panel_keys(PK("SELECT","Pad",0),PK("SEL","Write",P_MINT),PK("SEQ","Cancel",0));
    }else{
        unsigned pos[]={cb_editor_loop?cb_loop_in:cb_trim_in,cb_editor_loop?cb_loop_out:cb_trim_out};
        for(unsigned i=0;i<2;i++){
            panel_value(ms,"",(duration/CB_MARK_MAX)*pos[i]+(duration%CB_MARK_MAX)*pos[i]/CB_MARK_MAX," ms");
            panel_control(i,cb_editor_loop?(i?"K2 Loop out":"K1 Loop in"):(i?"K2 Out":"K1 In"),
                cb_editor_frames?ms:"--",cb_editor_frames?(int)(pos[i]*127/CB_MARK_MAX):-1,
                !panel_last_marker||panel_last_marker==i+1?active:panel_mix(active,P_GRAY,55));
        }
        if(cb_crop_status[0])draw_text_box(8,192,224,&FONT_XS,cb_crop_status,P_MINT,0);
        if(!cb_editor_frames)panel_keys(PK("PLAY","Load audition",P_MINT),PK("EDIT","Files",0),PN);
        else panel_keys(PK("SEL",cb_editor_loop?"Trim":"Loop",0),PK("PLAY","Fine",0),PK("SAVE","To pad",P_MINT));
    }
}
static void panel_sample_view(void){
    unsigned overview=cb_page==CB_OVERVIEW,drum=cb_page==CB_DRUM,slice=cb_page==CB_SLICE;
    const char *name=overview?cb_title:drum?cb_drum_title:cb_loaded_title;
    panel_header("SAMPLE",overview?"REGION":drum?"DRUM":slice?"SLICE":"WHOLE",P_MINT,"");
    panel_title(*name?name:"Sampler",drum && direct.connected && cb_drum_cached?(cb_drum_cached==1?"Checking":"Unchecked"):"");
    panel_stage(102);
    if(overview || drum || cb_count)panel_wave(overview?cb_pending_peaks:drum?cb_drum_peaks:cb_peaks,224,102,0,223,P_WAVE);
    else cv_text(8,36,&FONT_B,"Choose a sample",P_GRAY);
    unsigned a=overview?cb_region_in:cb_start,b=overview?cb_region_out:a+(127-a)*cb_length/127;
    if(overview||drum){cv_rect(a*223/127,3,2,94,P_TRIM);cv_rect(b*223/127,3,2,94,P_TRIM);}
    cv_blit(8,50);
    if(drum && direct.connected){
        panel_keys(PK("CR","Tap a row",P_MINT),PN,PK("HOME","Back",0));
        return;
    }
    if(overview||drum){
        char n[16];cb_number(a,n);panel_control(0,overview?"K1 In":"K1 Start",n,a,P_TRIM);
        unsigned v=overview?b:cb_length;cb_number(v,n);panel_control(1,overview?"K2 Out":"K2 Length",n,v,P_TRIM);
    }else panel_control(0,"Keys",slice?"16 slices":"Whole sample",-1,P_MINT);
    if(overview && *cb_message)draw_text_box(8,191,224,&FONT_XS,cb_message,P_TEXT,0);
    panel_keys(PK("EDIT","Files",0),PK("SEQ","Back",0),slice?PN:PK("SEL",overview?"Copy":drum?"Change":cb_choice?"Resample":"Slice",P_MINT));
}
/* The direct waveform's link or project has gone: say so instead of drawing it. */
static void panel_retired_wave(void){
    panel_header("SAMPLE","RHYTHM",P_SKY,"");
    unsigned waiting=direct.wanted && direct_wave_blocked();
    unsigned reading=direct_wave_job() && !direct.kit_loading;
    panel_title(!direct.connected?"Rhythm disconnected":waiting?"Waiting for Stop":reading?"Reading Rhythm sample":direct.known_project?"Project changed":"Project unknown","");
    panel_stage(102);
    cv_text(8,36,&FONT_T,!direct.connected?"Reconnect the Rhythm":waiting?"Stop the Rhythm to read":reading?"Checking sample":"Tap a row to read it",P_TEXT);
    cv_blit(8,50);
    panel_keys(PN,PN,PK("HOME","Back",0));
}
#endif
