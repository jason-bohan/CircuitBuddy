/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_NAME_PANEL_H
#define CB_SONG_NAME_PANEL_H
#include "song-name-editor.h"

/* Include after panel-ui.h. The owner serializes CR events and supplies the
 * current index collision result. Never confirm a name changed in this tick. */
static inline enum song_name_result song_panel_input(struct song_name_editor *e,
        uint32_t epoch,int sel,int k1,int k2,unsigned push,int collision){
    if(!song_name_active(e,epoch))return SONG_NAME_INACTIVE;
    if(push&(1u<<B_HOME))return song_name_cancel(e,epoch);
    if(k2)song_name_bank(e,epoch,k2);
    if(sel)song_name_browse(e,epoch,sel);
    if(k1)song_name_cursor(e,epoch,k1);
    if(push&(1u<<B_SEQ))return song_name_backspace(e,epoch);
    if(push&(1u<<B_SEL))return song_name_insert_selected(e,epoch);
    if(push&(1u<<B_SAVE))return collision?SONG_NAME_INVALID:song_name_confirm(e,epoch);
    return SONG_NAME_OK;
}

/* Convert only for display. Keep the insertion point visible, even after
 * scrolling past a multibyte scalar unsupported by the panel font. */
static inline void song_panel_title(const struct song_name_editor *e){
    char s[SONG_NAME_MAX_BYTES+1];
    unsigned n=0,caret=0;
    for(unsigned i=0;i<e->length;){
        uint32_t cp;
        unsigned bytes=song_name_scalar(e->text+i,e->length-i,&cp);
        if(!bytes)break;
        s[n++]=cp<=126?(char)cp:'?';
        i+=bytes;
        if(i<=e->cursor)caret=n;
    }
    s[n]=0;
    unsigned start=0,end=n;
    char saved=s[caret];s[caret]=0;
    while(text_w(&FONT_M,s+start)>176)start++;
    int x=20+text_w(&FONT_M,s+start);
    cv_begin(240,38,C_BLACK);
    cv_rect(8,0,224,38,P_STAGE);
    if(start)cv_text(10,10,&FONT_XS,"<",P_GRAY);
    cv_text(20,5,&FONT_M,s+start,P_TEXT);
    cv_rect(x+1,7,2,24,P_MINT);
    s[caret]=saved;
    while(text_w(&FONT_M,s+caret)>215-x)s[--end]=0;
    if(end<n)cv_text(222,10,&FONT_XS,">",P_GRAY);
    cv_text(x+5,5,&FONT_M,s+caret,P_TEXT);
    if(!n)cv_text(26,5,&FONT_M,"Song name",P_DIM);
    cv_blit(0,25);
}

static inline void song_panel_draw(const struct song_name_editor *e,int collision){
    static const char *const actions[]={"Save","Rename","Save As","Duplicate"};
    static const char *const banks[]={"ABC","abc","123","Symbols"};
    if(e->state!=SONG_NAME_EDITING)return;
    int valid=song_name_valid(e->text,e->length,1) && !collision;
    char space[20];
    panel_value(space,"",song_name_remaining(e)," bytes left");
    panel_header("SONG  K3",actions[e->intent],P_MINT,space);
    cv_begin(240,7,C_BLACK);cv_blit(0,18);
    song_panel_title(e);
    cv_begin(240,32,C_BLACK);
    const char *warning=collision?"Name in use":!valid && e->length?"Trim spaces":
                        !song_name_remaining(e)?"Name full":0;
    cv_text(8,6,&FONT_XS,warning?warning:"K1  Cursor",warning?P_WARN:P_GRAY);
    const char *bank=banks[e->bank];
    cv_text(232-text_w(&FONT_XS,bank),6,&FONT_XS,bank,P_SKY);
    cv_text(125,6,&FONT_XS,"K2  Bank",P_GRAY);
    cv_blit(0,63);

    unsigned count=song_name_count(e->bank);
    cv_begin(240,42,C_BLACK);
    for(int i=-3;i<=3;i++){
        int x=120+i*32;
        char glyph[]={song_name_chars(e->bank)[song_name_wrap(e->choice,i,count)],0};
        uint16_t ink=i?(i==-3 || i==3?P_GRAY:P_TEXT):C_BLACK;
        cv_rect(x-15,0,30,42,i?P_STAGE:P_MINT);
        if(*glyph==' '){
            cv_rect(x-7,26,14,2,ink);
            cv_rect(x-7,22,2,4,ink);cv_rect(x+5,22,2,4,ink);
        }else cv_text(x-text_w(&FONT_M,glyph)/2,7,&FONT_M,glyph,ink);
    }
    cv_blit(0,95);
    cv_begin(240,34,C_BLACK);
    cv_text(8,8,&FONT_XS,"SELECT  Browse",P_GRAY);
    cv_text(103,9,&FONT_T,"K4 Map",P_SKY);
    const char *insert=song_name_selected(e)==' '?"SEL  Space":"SEL  Insert";
    cv_text(232-text_w(&FONT_XS,insert),8,&FONT_XS,insert,P_MINT);
    cv_blit(0,137);
    cv_begin(240,35,C_BLACK);
    cv_rect(8,2,224,1,P_RULE);
    cv_text(8,11,&FONT_XS,"SEQ  Backspace",P_TEXT);
    cv_text(232-text_w(&FONT_XS,"HOME  Cancel"),11,&FONT_XS,"HOME  Cancel",P_TEXT);
    cv_blit(0,171);
    cv_begin(240,34,C_BLACK);
    cv_rect(8,0,224,28,valid?P_MINT:P_GRID);
    const char *save=valid?"SAVE   Confirm":!e->length?"Enter a name":"SAVE   Unavailable";
    cv_text(120-text_w(&FONT_B,save)/2,4,&FONT_B,save,valid?C_BLACK:P_GRAY);
    cv_blit(0,206);
}
#endif
