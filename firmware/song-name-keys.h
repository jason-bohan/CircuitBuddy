/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_NAME_KEYS_H
#define CB_SONG_NAME_KEYS_H
#include "song-name-editor.h"

/* Logical SM4 map: row-major 0..31, not MIDI notes or physical LED indices.
   Both the mirror and input adapter must use this lookup, never separate
   keyboard layouts. The shared editor is the only authority on bank/caret. */
enum song_key_role {
    SONG_KEY_INVALID, SONG_KEY_CHAR, SONG_KEY_SHIFT, SONG_KEY_NUMBERS,
    SONG_KEY_LEFT, SONG_KEY_RIGHT, SONG_KEY_SPACE, SONG_KEY_BACKSPACE
};
struct song_key {
    enum song_key_role role;
    uint8_t character;
};

static inline struct song_key song_key_lookup(unsigned bank,unsigned pad){
    if(bank>=SONG_NAME_BANK_COUNT || pad>=32)return (struct song_key){SONG_KEY_INVALID,0};
    if(pad>=26)return (struct song_key){(enum song_key_role)(SONG_KEY_SHIFT+pad-26),0};
    const char *map;
    switch(bank){
    case SONG_NAME_UPPER:map="QWERTYUIASDFGHJKZXCVBNMLOP";break;
    case SONG_NAME_LOWER:map="qwertyuiasdfghjkzxcvbnmlop";break;
    // 26 text positions cannot fit all punctuation and digits on one page.
    case SONG_NAME_DIGITS:map="1234567890!@#$%^&*()-_=+[]";break;
    default:map="\"',./:;<>?\\`{|}~1234567890";break;
    }
    return (struct song_key){SONG_KEY_CHAR,(uint8_t)map[pad]};
}

/* For SONG_KEY_CHAR draw the character from the descriptor instead. */
static inline const char *song_key_label(enum song_key_role role){
    switch(role){
    case SONG_KEY_SHIFT:return "Shift";
    case SONG_KEY_NUMBERS:return "123";
    case SONG_KEY_LEFT:return "Left";
    case SONG_KEY_RIGHT:return "Right";
    case SONG_KEY_SPACE:return "Space";
    case SONG_KEY_BACKSPACE:return "Back";
    default:return "";
    }
}

/* Caller-owned, zero-initialized edge state. Entry needs the actual pad-down
   snapshot, not a guessed empty mask. Existing held pads are quarantined
   until release; mode changes must not synthesize musical triggers. */
struct song_name_keys {
    uint32_t epoch, held, quarantined;
    uint8_t active;
};

static inline int song_keys_active(const struct song_name_keys *keys,
        const struct song_name_editor *editor,uint32_t epoch){
    return keys->active && keys->epoch==epoch && song_name_active(editor,epoch);
}
static inline enum song_name_result song_keys_begin(struct song_name_keys *keys,
        const struct song_name_editor *editor,uint32_t epoch,uint32_t already_held){
    if(!song_name_active(editor,epoch) || keys->active || epoch<=keys->epoch)return SONG_NAME_INACTIVE;
    keys->epoch=epoch;keys->held=already_held;keys->quarantined=already_held;keys->active=1;
    return SONG_NAME_OK;
}
/* White/held indication only for presses actually made in this session. */
static inline uint32_t song_keys_highlight(const struct song_name_keys *keys,
        const struct song_name_editor *editor,uint32_t epoch){
    return song_keys_active(keys,editor,epoch)?keys->held&~keys->quarantined:0;
}
/* Retire on confirm, cancel, project changes or disconnect. Return physical
   held bitmap for caller's normal-mode suppression until release. Never let
   an old retirement clear a newer session. The caller still owns pad state. */
static inline uint32_t song_keys_retire(struct song_name_keys *keys,uint32_t epoch){
    if(!keys->active || keys->epoch!=epoch)return 0;
    uint32_t held=keys->held;
    keys->held=0;keys->quarantined=0;keys->active=0;
    return held;
}
static inline enum song_name_result song_keys_event(struct song_name_keys *keys,
        struct song_name_editor *editor,uint32_t epoch,unsigned pad,int down){
    if(!song_keys_active(keys,editor,epoch))return SONG_NAME_INACTIVE;
    struct song_key key=song_key_lookup(editor->bank,pad);
    if(key.role==SONG_KEY_INVALID || (down!=0 && down!=1))return SONG_NAME_INVALID;
    uint32_t bit=UINT32_C(1)<<pad;
    if(!down){keys->held&=~bit;keys->quarantined&=~bit;return SONG_NAME_OK;}
    if(keys->held&bit)return SONG_NAME_OK;
    keys->held|=bit; // Even a full name consumes the edge; no latent repeat.
    switch(key.role){
    case SONG_KEY_CHAR:return song_name_insert(editor,epoch,key.character);
    case SONG_KEY_SHIFT:
        return song_name_bank(editor,epoch,editor->bank==SONG_NAME_UPPER?1:-(int)editor->bank);
    case SONG_KEY_NUMBERS:
        return song_name_bank(editor,epoch,editor->bank==SONG_NAME_DIGITS?1:
            editor->bank==SONG_NAME_SYMBOLS?-(int)editor->bank:(int)SONG_NAME_DIGITS-editor->bank);
    case SONG_KEY_LEFT:return song_name_cursor(editor,epoch,-1);
    case SONG_KEY_RIGHT:return song_name_cursor(editor,epoch,1);
    case SONG_KEY_SPACE:return song_name_insert(editor,epoch,' ');
    case SONG_KEY_BACKSPACE:return song_name_backspace(editor,epoch);
    default:return SONG_NAME_INVALID;
    }
}
#endif
