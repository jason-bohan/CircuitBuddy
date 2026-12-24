"""Compile the shared song naming keyboard and exercise logical pad edges."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "song-name-keys.h"

static struct song_name_editor e;
static struct song_name_keys keys;
static uint32_t epoch;

static void begin(const char *name, uint32_t held) {
    epoch++;
    assert(song_name_begin(&e, epoch, SONG_NAME_SAVE_AS, name, strlen(name)) == SONG_NAME_OK);
    assert(song_keys_begin(&keys, &e, epoch, held) == SONG_NAME_OK);
}
static void press(unsigned pad) {
    assert(song_keys_event(&keys, &e, epoch, pad, 1) == SONG_NAME_OK);
}
static void release(unsigned pad) {
    assert(song_keys_event(&keys, &e, epoch, pad, 0) == SONG_NAME_OK);
}
static void tap(unsigned pad) {
    press(pad);
    release(pad);
}
static void finish(void) {
    song_keys_retire(&keys, epoch);
    assert(song_name_cancel(&e, epoch) == SONG_NAME_OK);
}
static void all_keys(void) {
    const char *maps[] = {
        "QWERTYUIASDFGHJKZXCVBNMLOP",
        "qwertyuiasdfghjkzxcvbnmlop",
        "1234567890!@#$%^&*()-_=+[]",
        "\"',./:;<>?\\`{|}~1234567890"
    };
    const enum song_key_role roles[] = {
        SONG_KEY_SHIFT, SONG_KEY_NUMBERS, SONG_KEY_LEFT,
        SONG_KEY_RIGHT, SONG_KEY_SPACE, SONG_KEY_BACKSPACE
    };
    unsigned seen[127] = {0};
    for (unsigned bank=0; bank<SONG_NAME_BANK_COUNT; bank++) {
        begin("", 0);
        assert(song_name_bank(&e,epoch,(int)bank)==SONG_NAME_OK);
        for (unsigned pad=0; pad<26; pad++) {
            struct song_key key=song_key_lookup(e.bank,pad);
            assert(key.role==SONG_KEY_CHAR && key.character==(unsigned char)maps[bank][pad]);
            seen[key.character]++;
            tap(pad);
            assert(e.text[pad]==key.character && e.length==pad+1);
        }
        for (unsigned pad=26; pad<32; pad++) {
            struct song_key key=song_key_lookup(e.bank,pad);
            assert(key.role==roles[pad-26]);
            assert(song_key_label(key.role)[0]);
        }
        tap(30);seen[' ']++;
        assert(e.text[26]==' ');
        tap(31);assert(e.length==26);
        tap(28);assert(e.cursor==25);
        tap(29);assert(e.cursor==26);
        finish();
    }
    for (unsigned c=32;c<=126;c++)assert(seen[c]);
    assert(song_key_lookup(99,0).role==SONG_KEY_INVALID);
    assert(song_key_lookup(0,32).role==SONG_KEY_INVALID);
    // Check every starting bank's two switch keys, including the return to ABC.
    for (unsigned bank=0;bank<SONG_NAME_BANK_COUNT;bank++) {
        begin("",0);
        assert(song_name_bank(&e,epoch,(int)bank)==SONG_NAME_OK);
        tap(26);
        assert(e.bank==(bank==SONG_NAME_UPPER?SONG_NAME_LOWER:SONG_NAME_UPPER));
        assert(song_name_bank(&e,epoch,(int)bank-e.bank)==SONG_NAME_OK);
        tap(27);
        assert(e.bank==(bank==SONG_NAME_DIGITS?SONG_NAME_SYMBOLS:
            bank==SONG_NAME_SYMBOLS?SONG_NAME_UPPER:SONG_NAME_DIGITS));
        assert(e.length==0);
        finish();
    }
}
static void mixed_and_banks(void) {
    begin("A\xc3\xa9" "B",0);
    tap(28); // before B
    tap(31); // remove one Unicode scalar
    assert(strcmp(e.text,"AB")==0 && e.cursor==1);
    tap(0);  // Q
    assert(song_name_browse(&e,epoch,25)==SONG_NAME_OK);
    assert(song_name_insert_selected(&e,epoch)==SONG_NAME_OK);
    tap(26);assert(e.bank==SONG_NAME_LOWER);
    tap(1);tap(26);assert(e.bank==SONG_NAME_UPPER);
    tap(27);assert(e.bank==SONG_NAME_DIGITS);
    tap(0);
    tap(27);assert(e.bank==SONG_NAME_SYMBOLS);
    tap(1);
    // K2 uses the same editor bank, so the next key must follow it.
    assert(song_name_bank(&e,epoch,-2)==SONG_NAME_OK && e.bank==SONG_NAME_LOWER);
    tap(2);
    assert(strcmp(e.text,"AQZw1'eB")==0);
    tap(29);tap(30);
    assert(song_name_confirm(&e,epoch)==SONG_NAME_INVALID); // trailing space
    tap(31);
    assert(song_name_confirm(&e,epoch)==SONG_NAME_OK);
    assert(song_keys_event(&keys,&e,epoch,0,1)==SONG_NAME_INACTIVE);
    struct song_name_proposal p;
    assert(song_name_take(&e,epoch,&p)==SONG_NAME_OK);
    assert(!strcmp(p.text,"AQZw1'eB") && p.new_id);
    song_keys_retire(&keys,epoch);
}
static void edge_lifecycle(void) {
    begin("",(UINT32_C(1)<<0)|(UINT32_C(1)<<31));
    assert(song_keys_highlight(&keys,&e,epoch)==0);
    press(0);press(31);assert(e.length==0);
    // A held key at entry is quarantined until its real release.
    release(0);press(0);press(0);assert(!strcmp(e.text,"Q"));
    assert(song_keys_highlight(&keys,&e,epoch)==1);
    press(26);press(26);assert(e.bank==SONG_NAME_LOWER);
    press(0);assert(!strcmp(e.text,"Q")); // no second insertion on a bank change
    assert(song_keys_begin(&keys,&e,epoch,0)==SONG_NAME_INACTIVE);
    release(0);tap(0);assert(!strcmp(e.text,"Qq"));
    release(26);release(31);
    press(31);press(31);assert(!strcmp(e.text,"Q"));
    const uint32_t old=epoch;
    assert(song_keys_retire(&keys,epoch)==(UINT32_C(1)<<31));
    assert(song_keys_highlight(&keys,&e,epoch)==0);
    assert(song_keys_event(&keys,&e,epoch,0,1)==SONG_NAME_INACTIVE);
    assert(song_name_cancel(&e,epoch)==SONG_NAME_OK);
    begin("Next",UINT32_C(1)<<31);
    press(31);assert(!strcmp(e.text,"Next"));
    assert(song_keys_event(&keys,&e,old,31,0)==SONG_NAME_INACTIVE);
    press(31);assert(!strcmp(e.text,"Next")); // stale release cannot unquarantine
    assert(song_keys_retire(&keys,old)==0);
    release(31);tap(31);assert(!strcmp(e.text,"Nex"));
    assert(song_keys_event(&keys,&e,epoch,32,1)==SONG_NAME_INVALID);
    assert(song_keys_event(&keys,&e,epoch,0,2)==SONG_NAME_INVALID);
    assert(song_keys_highlight(&keys,&e,epoch)==0);
    finish();
}
static void full_name(void) {
    char name[65];memset(name,'X',64);name[64]=0;
    begin(name,0);
    assert(song_keys_event(&keys,&e,epoch,0,1)==SONG_NAME_FULL);
    assert(!strcmp(e.text,name));
    tap(31);
    press(0);assert(e.length==63); // still held; no repeat after room is made
    release(0);tap(0);assert(e.length==64 && e.text[63]=='Q');
    finish();
}
int main(void) {
    assert(sizeof keys<=16);
    all_keys();mixed_and_banks();edge_lifecycle();full_name();
    return 0;
}
'''


class SongNameKeys(unittest.TestCase):
    def test_compiled_pad_map_and_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "song-keys.c")
            binary = Path(folder, "song-keys")
            source.write_text(HARNESS, encoding="utf-8")
            build = subprocess.run(
                [os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                 "-fsanitize=undefined", "-fno-sanitize-recover=all",
                 "-I", str(ROOT / "firmware"), str(source), "-o", str(binary)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
