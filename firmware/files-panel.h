/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_FILES_PANEL_H
#define CB_FILES_PANEL_H

static void panel_preview_wave(unsigned frames){
    if(!frames)return;
    const int16_t *pcm=cb_samples[1-cb_bank];
    for(unsigned x=0;x<100;x++){
        unsigned start=x*frames/100,end=(x+1)*frames/100;
        int lo=pcm[start],hi=lo;
        for(unsigned i=start+1;i<end;i++){if(pcm[i]<lo)lo=pcm[i];if(pcm[i]>hi)hi=pcm[i];}
        panel_preview_peaks[2*x]=(lo+32768)/512;panel_preview_peaks[2*x+1]=(hi+32768)/512;
    }
}
static void panel_preview_strip(void){
    cv_begin(224,40,C_BLACK);
    if(cb_preview_frames && cb_page==CB_FILES && cb_ids[cb_sel-cb_list_base]==cb_slot && cb_preview_rate){
        panel_wave(panel_preview_peaks,224,40,0,223,P_MINT);
        unsigned duration=cb_preview_frames*1000/cb_preview_rate,elapsed=plat_ms()-panel_preview_since;
        if(duration && elapsed<duration)cv_rect(elapsed*223/duration,0,1,40,P_TEXT);
    }else if(*cb_message && cb_rows)cv_text(4,6,&FONT_XS,cb_message,P_GRAY);
    cv_blit(8,160);
}
static void panel_files(void){
    char section[24],right[36]="",title[96];
    panel_value(section,"PACK ",cb_pack+1,"");
    if(cb_rows && !cb_loading){panel_value(right,"",cb_sel+1," / ");cb_number(cb_rows,right+panel_len(right));}
    panel_header(cb_page==CB_PACKS?"RHYTHM":section,cb_page==CB_PACKS?"PACKS":"SAMPLES",P_MINT,right);
    const char *name=cb_page==CB_PACKS?"Sample library":*panel_pack_name?panel_pack_name:section;
    panel_title(name,cb_replacing?"CHANGE SAMPLE":"");
    cv_begin(224,105,C_BLACK);
    unsigned end=cb_list_base+CB_NAME_WINDOW;if(end>cb_rows)end=cb_rows;
    int first=(int)cb_sel-2;if(first>(int)end-5)first=(int)end-5;if(first<(int)cb_list_base)first=cb_list_base;
    if(!cb_rows || (cb_loading && cb_kind!=CB_PREVIEW)){
        cv_text(8,32,&FONT_B,*cb_message?cb_message:"Folder empty",P_GRAY);
    }else for(unsigned j=0;j<5 && first+j<end;j++){
        unsigned index=first+j;int y=21*j;unsigned active=index==cb_sel;
        if(active){cv_rect(0,y,224,20,panel_mix(C_BLACK,P_MINT,22));cv_rect(0,y,3,20,P_MINT);}
        const felucca_font_t *f=active?&FONT_B:&FONT_S;
        panel_filename(cb_names[index-cb_list_base],title,207,f);cv_text(8,y-1,f,title,active?P_TEXT:P_GRAY);
    }
    cv_blit(8,50);
    panel_preview_strip();
    if(cb_page==CB_PACKS)panel_keys(PK("SEL","Open",P_MINT),PK("SEQ","Back",0),PN);
    else panel_keys(PK("PLAY","Preview",0),PK("SEL",cb_replacing?"Assign":"Load",P_MINT),PK("SEQ","Back",0));
}
#endif
