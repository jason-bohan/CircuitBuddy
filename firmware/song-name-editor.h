/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_NAME_EDITOR_H
#define CB_SONG_NAME_EDITOR_H
#include <stdint.h>

/* SM3 core only. The caller owns one zero-initialized session and serializes
   FM-1/CR input. No globals, allocation, MIDI, persistence or song ID writes. */
#define SONG_NAME_MAX_BYTES 64u
enum song_name_intent { SONG_NAME_SAVE, SONG_NAME_RENAME, SONG_NAME_SAVE_AS, SONG_NAME_DUPLICATE };
enum song_name_bank_id { SONG_NAME_UPPER, SONG_NAME_LOWER, SONG_NAME_DIGITS, SONG_NAME_SYMBOLS, SONG_NAME_BANK_COUNT };
enum song_name_result { SONG_NAME_OK, SONG_NAME_INVALID, SONG_NAME_FULL, SONG_NAME_INACTIVE };
enum song_name_state { SONG_NAME_CLOSED, SONG_NAME_EDITING, SONG_NAME_CONFIRMED };
struct song_name_editor {
    uint32_t epoch;
    char text[SONG_NAME_MAX_BYTES+1];
    uint8_t length, cursor, bank, choice, intent, state;
};
struct song_name_proposal {
    char text[SONG_NAME_MAX_BYTES+1];
    uint8_t length, intent, new_id;
};

static inline int song_name_active(const struct song_name_editor *editor,uint32_t epoch){
    return editor->state==SONG_NAME_EDITING && editor->epoch==epoch && epoch!=0;
}
/* Decode exactly one Unicode scalar, reject noncanonical UTF-8, surrogates,
   out-of-range scalars, and ASCII control bytes (SM2 name contract). */
static inline unsigned song_name_scalar(const char *text,unsigned n,uint32_t *value){
    if(!n)return 0;
    unsigned b=(uint8_t)text[0],used=1,minimum=0;
    uint32_t cp=b;
    if(b>=0x80){
        if(b>=0xc2 && b<=0xdf){used=2;cp=b&31u;minimum=0x80;}
        else if(b>=0xe0 && b<=0xef){used=3;cp=b&15u;minimum=0x800;}
        else if(b>=0xf0 && b<=0xf4){
            used=4;cp=b&7u;
            minimum=65536u; /* Unicode U+10000, the first four-byte scalar. */
        }
        else return 0;
        if(n<used)return 0;
        for(unsigned i=1;i<used;i++){
            b=(uint8_t)text[i];
            if((b&0xc0u)!=0x80u)return 0;
            cp=(cp<<6)|(b&63u);
        }
        if(cp<minimum || cp>0x10ffffu || (cp>=0xd800u && cp<=0xdfffu))return 0;
    }
    if(cp<32 || cp==127)return 0;
    *value=cp;return used;
}
/* Match ECMAScript String.trim() whitespace for confirmed names; interior
   spaces remain legal, including Unicode inherited from an existing title. */
static inline int song_name_space(uint32_t cp){
    return cp==0x20 || cp==0xa0 || cp==0x1680 || (cp>=0x2000 && cp<=0x200a) ||
        cp==0x2028 || cp==0x2029 || cp==0x202f || cp==0x205f || cp==0x3000 || cp==0xfeff;
}
static inline int song_name_valid(const char *text,unsigned length,int confirmed){
    if(length>SONG_NAME_MAX_BYTES || (!text && length) || (confirmed && !length))return 0;
    unsigned at=0;uint32_t cp=0;
    while(at<length){
        unsigned bytes=song_name_scalar(text+at,length-at,&cp);
        if(!bytes || (confirmed && (!at || at+bytes==length) && song_name_space(cp)))return 0;
        at+=bytes;
    }
    return 1;
}
static inline void song_name_clear(struct song_name_editor *editor){
    for(unsigned i=0;i<=SONG_NAME_MAX_BYTES;i++)editor->text[i]=0;
    editor->length=0;editor->cursor=0;editor->bank=SONG_NAME_UPPER;editor->choice=0;editor->state=SONG_NAME_CLOSED;
}
static inline enum song_name_result song_name_begin(struct song_name_editor *editor,uint32_t epoch,
        enum song_name_intent intent,const char *text,unsigned length){
    if(editor->state!=SONG_NAME_CLOSED)return SONG_NAME_INACTIVE;
    /* A fresh monotonically increasing epoch retires delayed events. Initial
       caller must zero state; don't recycle epochs while input can be pending. */
    if(epoch<=editor->epoch || (unsigned)intent>SONG_NAME_DUPLICATE || !song_name_valid(text,length,0))
        return SONG_NAME_INVALID;
    // Copy before clearing the unused suffix so an in-buffer initial title is safe.
    for(unsigned i=0;i<length;i++)editor->text[i]=text[i];
    for(unsigned i=length;i<=SONG_NAME_MAX_BYTES;i++)editor->text[i]=0;
    editor->epoch=epoch;editor->intent=(uint8_t)intent;editor->length=(uint8_t)length;editor->cursor=(uint8_t)length;
    editor->bank=SONG_NAME_UPPER;editor->choice=0;editor->state=SONG_NAME_EDITING;
    return SONG_NAME_OK;
}
static inline const char *song_name_chars(unsigned bank){
    switch(bank){
    case SONG_NAME_UPPER:return "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    case SONG_NAME_LOWER:return "abcdefghijklmnopqrstuvwxyz";
    case SONG_NAME_DIGITS:return "0123456789";
    default:return " !\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~";
    }
}
static inline unsigned song_name_count(unsigned bank){
    const char *chars=song_name_chars(bank);unsigned count=0;
    while(chars[count])count++;
    return count;
}
static inline unsigned song_name_wrap(unsigned at,int delta,unsigned count){
    int next=(int)at+delta%(int)count;
    if(next<0)next+=(int)count;
    if(next>=(int)count)next-=(int)count;
    return (unsigned)next;
}
static inline char song_name_selected(const struct song_name_editor *editor){
    return song_name_chars(editor->bank)[editor->choice];
}
static inline unsigned song_name_remaining(const struct song_name_editor *editor){
    return SONG_NAME_MAX_BYTES-editor->length;
}
static inline enum song_name_result song_name_browse(struct song_name_editor *editor,uint32_t epoch,int delta){
    if(!song_name_active(editor,epoch))return SONG_NAME_INACTIVE;
    editor->choice=(uint8_t)song_name_wrap(editor->choice,delta,song_name_count(editor->bank));return SONG_NAME_OK;
}
static inline enum song_name_result song_name_bank(struct song_name_editor *editor,uint32_t epoch,int delta){
    if(!song_name_active(editor,epoch))return SONG_NAME_INACTIVE;
    unsigned bank=song_name_wrap(editor->bank,delta,SONG_NAME_BANK_COUNT);
    if(bank!=editor->bank){editor->bank=(uint8_t)bank;editor->choice=0;}
    return SONG_NAME_OK;
}
static inline unsigned song_name_previous(const struct song_name_editor *editor,unsigned cursor){
    if(!cursor)return 0;
    cursor--;
    while(cursor && ((uint8_t)editor->text[cursor]&0xc0u)==0x80u)cursor--;
    return cursor;
}
static inline enum song_name_result song_name_cursor(struct song_name_editor *editor,uint32_t epoch,int delta){
    if(!song_name_active(editor,epoch))return SONG_NAME_INACTIVE;
    unsigned pos=editor->cursor;
    while(delta<0 && pos){pos=song_name_previous(editor,pos);delta++;}
    while(delta>0 && pos<editor->length){
        uint32_t ignored=0;unsigned bytes=song_name_scalar(editor->text+pos,editor->length-pos,&ignored);
        if(!bytes)return SONG_NAME_INVALID;
        pos+=bytes;delta--;
    }
    editor->cursor=(uint8_t)pos;return SONG_NAME_OK;
}
/* CR pad and SEL both insert through this entry point. Full/invalid input
   leaves the existing name and cursor intact. */
static inline enum song_name_result song_name_insert(struct song_name_editor *editor,uint32_t epoch,unsigned ch){
    if(!song_name_active(editor,epoch))return SONG_NAME_INACTIVE;
    if(ch<32 || ch>126)return SONG_NAME_INVALID;
    if(editor->length==SONG_NAME_MAX_BYTES)return SONG_NAME_FULL;
    for(unsigned i=editor->length+1;i>editor->cursor;i--)editor->text[i]=editor->text[i-1];
    editor->text[editor->cursor++]=(char)ch;editor->length++;return SONG_NAME_OK;
}
static inline enum song_name_result song_name_insert_selected(struct song_name_editor *editor,uint32_t epoch){
    if(!song_name_active(editor,epoch))return SONG_NAME_INACTIVE;
    return song_name_insert(editor,epoch,(uint8_t)song_name_selected(editor));
}
static inline enum song_name_result song_name_backspace(struct song_name_editor *editor,uint32_t epoch){
    if(!song_name_active(editor,epoch))return SONG_NAME_INACTIVE;
    unsigned cursor=editor->cursor;
    if(!cursor)return SONG_NAME_OK;
    unsigned next=song_name_previous(editor,cursor),removed=cursor-next;
    for(unsigned i=cursor;i<=editor->length;i++)editor->text[i-removed]=editor->text[i];
    editor->length=(uint8_t)(editor->length-removed);editor->cursor=(uint8_t)next;
    for(unsigned i=editor->length+1;i<=SONG_NAME_MAX_BYTES;i++)editor->text[i]=0;
    return SONG_NAME_OK;
}
static inline enum song_name_result song_name_cancel(struct song_name_editor *editor,uint32_t epoch){
    if(editor->state==SONG_NAME_CLOSED || !epoch || editor->epoch!=epoch)return SONG_NAME_INACTIVE;
    song_name_clear(editor);return SONG_NAME_OK;
}
static inline enum song_name_result song_name_confirm(struct song_name_editor *editor,uint32_t epoch){
    if(!song_name_active(editor,epoch))return SONG_NAME_INACTIVE;
    if(!song_name_valid(editor->text,editor->length,1))return SONG_NAME_INVALID;
    editor->state=SONG_NAME_CONFIRMED;return SONG_NAME_OK;
}
/* Once-only proposal; the owner of SAVE checks identity/transport again,
   allocates a new ID only for copies, and publishes separately. */
static inline enum song_name_result song_name_take(struct song_name_editor *editor,uint32_t epoch,struct song_name_proposal *out){
    if(editor->state!=SONG_NAME_CONFIRMED || !epoch || editor->epoch!=epoch)return SONG_NAME_INACTIVE;
    if(!out)return SONG_NAME_INVALID;
    for(unsigned i=0;i<=SONG_NAME_MAX_BYTES;i++)out->text[i]=editor->text[i];
    out->length=editor->length;out->intent=editor->intent;
    out->new_id=(uint8_t)(editor->intent==SONG_NAME_SAVE_AS || editor->intent==SONG_NAME_DUPLICATE);
    song_name_clear(editor);return SONG_NAME_OK;
}
#endif
