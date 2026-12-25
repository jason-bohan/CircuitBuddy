/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_NAME_KEYBOARD_PANEL_H
#define CB_SONG_NAME_KEYBOARD_PANEL_H
#include "song-name-panel.h"
#include "song-name-keys.h"

/* Same semantic descriptors as the Rhythm pad event router. Short labels
   fit the 8 columns without shrinking the letter glyphs. */
static inline const char *song_keyboard_key_label(enum song_key_role role){
    switch(role){
    case SONG_KEY_SHIFT:return "Shft";
    case SONG_KEY_RIGHT:return "Rght";
    case SONG_KEY_SPACE:return "Spc";
    case SONG_KEY_BACKSPACE:return "Del";
    default:return song_key_label(role);
    }
}

/* Full alternate name screen, include after panel-ui.h. The caller passes
   whether the *destination* is occupied/ambiguous/unverified, not whether
   a display title already exists. The name editor remains read-only here;
   use song_panel_input for the FM-1 controls with the same destination gate.
   Physical pad and LED routing are separate from display state. */
static inline void song_keyboard_panel_draw(const struct song_name_editor *e,
        const struct song_name_keys *keys,uint32_t epoch,int destination_blocked,int grid_live){
    static const char *const actions[]={"Save","Rename","Save As","Duplicate"};
    static const char *const banks[]={"ABC","abc","123","Symbols"};
    if(!song_name_active(e,epoch))return;
    int valid_name=song_name_valid(e->text,e->length,1);
    int valid=valid_name && !destination_blocked;
    char remaining[20];
    panel_value(remaining,"",song_name_remaining(e)," bytes left");
    panel_header("SONG  K3",actions[e->intent],P_MINT,remaining);
    cv_begin(240,7,C_BLACK);cv_blit(0,18);
    song_panel_title(e);

    cv_begin(240,20,C_BLACK);
    cv_text(8,2,&FONT_XS,"K1 Cursor",P_GRAY);
    cv_text(92,2,&FONT_XS,"K2 Bank",P_GRAY);
    const char *bank=banks[e->bank];
    cv_text(232-text_w(&FONT_XS,bank),2,&FONT_XS,bank,P_SKY);
    cv_blit(0,63);

    uint32_t held=song_keys_highlight(keys,e,epoch);
    unsigned selected=(uint8_t)song_name_selected(e);
    for(unsigned r=0;r<4;r++){
        cv_begin(240,26,C_BLACK);
        for(unsigned c=0;c<8;c++){
            unsigned pad=r*8+c;
            struct song_key key=song_key_lookup(e->bank,pad);
            int x=8+(int)c*28;
            int down=(held>>pad)&1u;
            int chosen=(key.role==SONG_KEY_CHAR && key.character==selected) ||
                (key.role==SONG_KEY_SPACE && selected==' ');
            uint16_t bg=down?P_TEXT:key.role==SONG_KEY_CHAR?
                panel_mix(P_STAGE,P_MINT,18):panel_mix(P_STAGE,P_LILAC,23);
            uint16_t ink=down?C_BLACK:P_TEXT;
            cv_rect(x,0,26,24,bg);
            if(chosen)panel_frame(x,0,26,24,P_MINT);
            char glyph[2]={(char)key.character,0};
            const char *label=key.role==SONG_KEY_CHAR?glyph:song_keyboard_key_label(key.role);
            const felucca_font_t *font=key.role==SONG_KEY_CHAR?&FONT_B:&FONT_T;
            cv_text(x+(26-text_w(font,label))/2,key.role==SONG_KEY_CHAR?4:6,font,label,ink);
        }
        cv_blit(0,83+(int)r*26);
    }

    cv_begin(240,22,C_BLACK);
    cv_text(8,0,&FONT_T,"SELECT Browse",P_GRAY);
    cv_text(99,0,&FONT_T,"K4 Strip",P_SKY);
    char choice[]={"SEL: X"};
    choice[5]=(char)selected;
    const char *insert=selected==' '?"SEL: Space":choice;
    cv_text(232-text_w(&FONT_XS,insert),-2,&FONT_XS,insert,P_MINT);
    cv_text(8,11,&FONT_T,"SEQ Delete",P_GRAY);
    const char *hint=grid_live?"CR LIVE":"CR MIX+SAVE";
    cv_text(120-text_w(&FONT_T,hint)/2,11,&FONT_T,hint,grid_live?P_MINT:P_LILAC);
    cv_text(232-text_w(&FONT_T,"HOME Cancel"),11,&FONT_T,"HOME Cancel",P_GRAY);
    cv_blit(0,187);
    cv_begin(240,31,C_BLACK);
    cv_rect(8,3,224,26,valid?P_MINT:P_GRID);
    const char *save=destination_blocked?"Destination blocked":
        !e->length?"Enter a name":!valid_name?"Trim spaces":!song_name_remaining(e)?
        "SAVE  Name full":"SAVE  Confirm";
    cv_text(120-text_w(&FONT_B,save)/2,7,&FONT_B,save,valid?C_BLACK:P_WARN);
    cv_blit(0,209);
}
#endif
