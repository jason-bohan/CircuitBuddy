/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_BROWSER_PANEL_H
#define CB_SONG_BROWSER_PANEL_H
#include "song-name-editor.h"

/* Display-only projection of one browser snapshot. The adapter owns the
 * strings, view ID and exact row keys. Never reconstruct a target from LCD text. */
enum song_list_state { SONG_LIST_IDLE, SONG_LIST_SCAN, SONG_LIST_READY,
                       SONG_LIST_FAILED, SONG_LIST_UNKNOWN_CARD };
enum song_check { SONG_UNVERIFIED, SONG_VERIFIED, SONG_INCOMPLETE, SONG_LEGACY,
                  SONG_AMBIGUOUS, SONG_MISSING, SONG_CHANGED, SONG_CORRUPT,
                  SONG_UNSUPPORTED, SONG_WRONG_BINDING };
struct song_list_row {
    const char *name;
    int pack_slot,project_slot; /* zero-based pack, one-based project, -1 if unknown */
    enum song_check state;
    int openable,newer_unverified;
};
struct song_dependency {
    const char *name;
    enum song_check state;
};

static inline const char *song_check_label(enum song_check state){
    switch(state){
    case SONG_VERIFIED:return "Verified";
    case SONG_INCOMPLETE:return "Incomplete";
    case SONG_LEGACY:return "Legacy";
    case SONG_AMBIGUOUS:return "Conflict";
    case SONG_MISSING:return "Missing";
    case SONG_CHANGED:return "Changed";
    case SONG_CORRUPT:return "Corrupt";
    case SONG_UNSUPPORTED:return "Unsupported";
    case SONG_WRONG_BINDING:return "Wrong target";
    default:return "Unverified";
    }
}

/* Render one fallback per unsupported scalar. Do not treat a title as a
 * filename (a literal .wav suffix can be part of a song name). */
static inline void song_list_text(int x,int y,int width,const felucca_font_t *font,
                                  const char *src,uint16_t ink){
    char out[100];
    unsigned bytes=0,n=0;
    while(src && bytes<96 && src[bytes])bytes++;
    for(unsigned i=0;i<bytes;){
        uint32_t cp;
        unsigned used=song_name_scalar(src+i,bytes-i,&cp);
        out[n++]=used && cp<=126?(char)cp:'?';
        i+=used?used:1;
    }
    out[n]=0;
    if(text_w(font,out)>width){
        int limit=width-text_w(font,"...");
        while(n && text_w(font,out)>limit)out[--n]=0;
        memcpy(out+n,"...",4);
    }
    cv_text(x,y,font,out,ink);
}

static inline int song_list_location(const struct song_list_row *row){
    return row->pack_slot>=0 && row->pack_slot<64 &&
           row->project_slot>=1 && row->project_slot<=64;
}
static inline void song_list_binding(int y,const struct song_list_row *row){
    char location[]="Pack 00 / Project 00";
    int known=song_list_location(row);
    if(known){
        unsigned pack=row->pack_slot+1,project=row->project_slot;
        location[5]+=(char)(pack/10);location[6]+=(char)(pack%10);
        location[18]+=(char)(project/10);location[19]+=(char)(project%10);
    }
    cv_text(14,y,&FONT_XS,known?location:"Location unknown",P_GRAY);
    const char *label=song_check_label(row->state);
    if(row->state==SONG_VERIFIED)
        label=!known?"Unverified":!row->openable?"View only":row->newer_unverified?"Older revision":"Verified";
    cv_text(229-text_w(&FONT_XS,label),y,&FONT_XS,label,
            row->state==SONG_VERIFIED && known && row->openable && !row->newer_unverified?P_MINT:P_WARN);
}

static inline void song_list_footer(const char *left,const char *right,uint16_t ink){
    cv_begin(240,32,C_BLACK);
    cv_rect(8,1,224,1,P_RULE);
    cv_text(8,9,&FONT_XS,left,P_GRAY);
    cv_text(232-text_w(&FONT_XS,right),9,&FONT_XS,right,ink);
    cv_blit(0,208);
}

/* A negative or stale cursor leaves every row unselected after a refresh. */
static inline void song_list_draw(enum song_list_state state,const char *filter,
        const struct song_list_row *rows,unsigned count,int cursor){
    if(state!=SONG_LIST_READY || !rows)count=0;
    int selected=cursor>=0 && (unsigned)cursor<count;
    unsigned first=selected?(unsigned)cursor/4*4:0;
    char total[24];
    if(selected){
        panel_value(total,"",(unsigned)cursor+1," / ");
        cb_number(count,total+panel_len(total));
    }else panel_value(total,"",count,count==1?" song":" songs");
    panel_header("SONGS","Browse",P_MINT,total);
    cv_begin(240,30,C_BLACK);
    cv_text(8,6,&FONT_XS,"FILTER",P_SKY);
    song_list_text(58,5,172,&FONT_B,filter && *filter?filter:"All songs",P_TEXT);
    cv_blit(0,18);
    const char *empty=state==SONG_LIST_SCAN?"Scanning card...":
        state==SONG_LIST_FAILED?"Scan failed":state==SONG_LIST_UNKNOWN_CARD?"Card unverified":
        state!=SONG_LIST_READY?"Waiting for card":filter && *filter?"No matches":"No songs";
    for(unsigned i=0;i<4;i++){
        unsigned at=first+i;
        cv_begin(240,40,C_BLACK);
        if(at<count){
            const struct song_list_row *row=&rows[at];
            int focus=selected && at==(unsigned)cursor;
            cv_rect(6,0,228,38,focus?panel_mix(P_STAGE,P_MINT,16):P_STAGE);
            if(focus)cv_rect(6,0,3,38,P_MINT);
            song_list_text(14,1,214,&FONT_B,row->name,P_TEXT);
            song_list_binding(19,row);
        }else if(!count && i==1){
            cv_text(120-text_w(&FONT_B,empty)/2,12,&FONT_B,empty,P_GRAY);
        }
        cv_blit(0,48+i*40);
    }
    song_list_footer(count?"SELECT  Browse":"",selected?"SEL  Details":"SEQ  Back",P_MINT);
}

/* Render the selected revision's files, never an aggregate across revisions.
 * revision is decimal text to retain all 53 bits of the model's safe integer. */
static inline void song_detail_draw(const struct song_list_row *row,const char *revision,
        const struct song_dependency *files,unsigned count,unsigned offset){
    if(!row){song_list_draw(SONG_LIST_IDLE,0,0,0,-1);return;}
    panel_header("SONGS","Dependencies",P_LILAC,"SEQ  Back");
    cv_begin(240,50,C_BLACK);
    song_list_text(14,4,213,&FONT_B,row->name,P_TEXT);
    song_list_binding(25,row);
    cv_blit(0,18);
    cv_begin(240,20,P_STAGE);
    cv_text(10,1,&FONT_XS,"Rev",P_LILAC);
    char position[20];
    int valid=files && count<=256 && offset<count;
    if(valid){
        panel_value(position,"",offset+1," / ");
        cb_number(count,position+panel_len(position));
        cv_text(230-text_w(&FONT_XS,position),1,&FONT_XS,position,P_GRAY);
    }
    song_list_text(40,1,130,&FONT_XS,revision?revision:"Unknown",P_TEXT);
    cv_blit(0,68);
    int ready=valid && row->openable && row->state==SONG_VERIFIED &&
              song_list_location(row) && revision && *revision;
    for(unsigned i=0;i<count && ready;i++)ready=files[i].state==SONG_VERIFIED;
    for(unsigned i=0;i<5;i++){
        cv_begin(240,24,C_BLACK);
        if(valid && i<count-offset){
            const struct song_dependency *file=&files[offset+i];
            const char *label=song_check_label(file->state);
            int x=231-text_w(&FONT_XS,label);
            uint16_t ink=file->state==SONG_VERIFIED?P_MINT:P_WARN;
            cv_rect(9,10,4,4,ink);
            song_list_text(19,3,x-24,&FONT_S,file->name,P_TEXT);
            cv_text(x,4,&FONT_XS,label,ink);
        }else if(!valid && i==2)cv_text(14,3,&FONT_S,"No verified file list",P_WARN);
        cv_blit(0,88+i*24);
    }
    song_list_footer(valid && count>5?"SELECT  Scroll":"",ready?"SEL  Open":"Open blocked",ready?P_MINT:P_WARN);
}
#endif
