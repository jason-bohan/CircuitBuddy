"""Host-compiled tests of the independent FM-1/CR name editor core (SM3)."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = r'''
#include <assert.h>
#include <limits.h>
#include <stdint.h>
#include <string.h>
#include "song-name-editor.h"

static struct song_name_editor editor;
static struct song_name_proposal proposed;
static const uint32_t token = 11;

static void begin(const char *text, enum song_name_intent intent) {
    memset(&editor, 0, sizeof editor);
    assert(song_name_begin(&editor, token, intent, text, strlen(text)) == SONG_NAME_OK);
}
static void expect(const char *text, unsigned cursor) {
    assert(strcmp(editor.text, text) == 0);
    assert(editor.length == strlen(text) && editor.cursor == cursor);
}
static void mixed_input(void) {
    begin("AB", SONG_NAME_RENAME);
    assert(song_name_cursor(&editor, token, -1) == SONG_NAME_OK);
    assert(song_name_selected(&editor) == 'A');
    assert(song_name_browse(&editor, token, -1) == SONG_NAME_OK);
    assert(song_name_selected(&editor) == 'Z');
    assert(song_name_insert_selected(&editor, token) == SONG_NAME_OK);
    expect("AZB", 2);
    assert(song_name_insert(&editor, token, '7') == SONG_NAME_OK);
    expect("AZ7B", 3);
    assert(song_name_backspace(&editor, token) == SONG_NAME_OK);
    expect("AZB", 2);
    assert(song_name_bank(&editor, token, 2) == SONG_NAME_OK);
    assert(song_name_selected(&editor) == '0');
    assert(song_name_browse(&editor, token, -1) == SONG_NAME_OK);
    assert(song_name_selected(&editor) == '9');
    assert(song_name_insert_selected(&editor, token) == SONG_NAME_OK);
    expect("AZ9B", 3);
    assert(song_name_bank(&editor, token, -3) == SONG_NAME_OK);
    assert(editor.bank == SONG_NAME_SYMBOLS);
    assert(song_name_browse(&editor, token, INT_MIN) == SONG_NAME_OK);
    assert(song_name_browse(&editor, token, INT_MAX) == SONG_NAME_OK);
    assert(song_name_cursor(&editor, token, INT_MIN) == SONG_NAME_OK);
    expect("AZ9B", 0);
    assert(song_name_cursor(&editor, token, INT_MAX) == SONG_NAME_OK);
    expect("AZ9B", 4);
}
static void unicode_cursor(void) {
    begin("A\xc3\xa9\xf0\x9f\x8e\xb9" "B", SONG_NAME_SAVE);
    expect("A\xc3\xa9\xf0\x9f\x8e\xb9" "B", 8);
    song_name_cursor(&editor, token, -1);
    assert(editor.cursor == 7);
    song_name_cursor(&editor, token, -1);
    assert(editor.cursor == 3);
    assert(song_name_backspace(&editor, token) == SONG_NAME_OK);
    expect("A\xf0\x9f\x8e\xb9" "B", 1);
    assert(song_name_cursor(&editor, token, 1) == SONG_NAME_OK);
    assert(song_name_backspace(&editor, token) == SONG_NAME_OK);
    expect("AB", 1);
}
static void length_and_invalid(void) {
    char text[65]; memset(text, 'x', 64);text[64]=0;
    begin(text, SONG_NAME_SAVE_AS);
    assert(song_name_remaining(&editor) == 0);
    assert(song_name_insert(&editor, token, 'Q') == SONG_NAME_FULL);
    expect(text, 64);
    struct song_name_editor saved=editor;
    assert(song_name_begin(&editor, token+1, SONG_NAME_SAVE, "different", 9)==SONG_NAME_INACTIVE);
    assert(memcmp(&saved,&editor,sizeof editor)==0);
    assert(song_name_backspace(&editor, token)==SONG_NAME_OK);
    assert(song_name_insert(&editor, token, 0x7f)==SONG_NAME_INVALID);
    assert(song_name_insert(&editor, token, '\0')==SONG_NAME_INVALID);
    assert(song_name_insert(&editor, token, 0xc3)==SONG_NAME_INVALID);
    assert(song_name_remaining(&editor)==1);
    assert(song_name_insert(&editor, token, 'Y')==SONG_NAME_OK);
    assert(editor.text[63]=='Y' && editor.text[64]==0);
    assert(song_name_confirm(&editor, token)==SONG_NAME_OK);
    assert(song_name_take(&editor, token, &proposed)==SONG_NAME_OK);
    assert(proposed.intent==SONG_NAME_SAVE_AS && proposed.new_id && proposed.length==64);
    assert(song_name_take(&editor, token, &proposed)==SONG_NAME_INACTIVE);
}
static void invalid_start_and_trim(void) {
    memset(&editor,0,sizeof editor);
    const char *bad[]={"\xc0\x80","\xe0\x80\xaf","\xed\xa0\x80","\xf4\x90\x80\x80","\xc3","\x80","\x01"};
    for(unsigned i=0;i<sizeof bad/sizeof bad[0];i++)
        assert(song_name_begin(&editor,token,SONG_NAME_RENAME,bad[i],strlen(bad[i]))==SONG_NAME_INVALID);
    assert(song_name_begin(&editor,token,SONG_NAME_SAVE,"a",65)==SONG_NAME_INVALID);
    assert(song_name_begin(&editor,0,SONG_NAME_SAVE,"a",1)==SONG_NAME_INVALID);
    begin("", SONG_NAME_DUPLICATE);
    assert(song_name_confirm(&editor, token)==SONG_NAME_INVALID);
    song_name_insert(&editor, token, ' ');
    song_name_insert(&editor, token, 'A');
    assert(song_name_confirm(&editor, token)==SONG_NAME_INVALID);
    song_name_cursor(&editor, token,-1);
    song_name_backspace(&editor, token);
    assert(song_name_confirm(&editor, token)==SONG_NAME_OK);
    assert(song_name_take(&editor, token, &proposed)==SONG_NAME_OK && proposed.new_id);
    begin("A\xc2\xa0", SONG_NAME_SAVE);
    assert(song_name_confirm(&editor, token)==SONG_NAME_INVALID);
    song_name_backspace(&editor, token);
    assert(song_name_confirm(&editor, token)==SONG_NAME_OK);
    assert(song_name_take(&editor, token, &proposed)==SONG_NAME_OK && !proposed.new_id);
}
static void cancel_and_generation(void) {
    char original[]="First";
    begin(original, SONG_NAME_RENAME);
    assert(song_name_insert(&editor, token+1, 'X')==SONG_NAME_INACTIVE);
    assert(song_name_cancel(&editor,token+1)==SONG_NAME_INACTIVE);
    assert(song_name_insert(&editor,token,'!')==SONG_NAME_OK);
    assert(song_name_cancel(&editor,token)==SONG_NAME_OK);
    assert(strcmp(original,"First")==0 && editor.length==0);
    assert(song_name_confirm(&editor, token)==SONG_NAME_INACTIVE);
    assert(song_name_take(&editor, token, &proposed)==SONG_NAME_INACTIVE);
    assert(song_name_begin(&editor,token,SONG_NAME_RENAME,original,5)==SONG_NAME_INVALID);
    assert(song_name_begin(&editor,token+1,SONG_NAME_RENAME,original,5)==SONG_NAME_OK);
    assert(song_name_insert(&editor,token,'Z')==SONG_NAME_INACTIVE);
    expect("First",5);
    assert(song_name_confirm(&editor,token+1)==SONG_NAME_OK);
    assert(song_name_insert(&editor,token+1,'Z')==SONG_NAME_INACTIVE);
    assert(song_name_confirm(&editor,token+1)==SONG_NAME_INACTIVE);
    assert(song_name_take(&editor,token+1,&proposed)==SONG_NAME_OK);
    assert(proposed.intent==SONG_NAME_RENAME && !proposed.new_id && !strcmp(proposed.text,"First"));
    assert(song_name_take(&editor,token+1,&proposed)==SONG_NAME_INACTIVE);
    assert(song_name_begin(&editor,token+2,SONG_NAME_DUPLICATE,original,5)==SONG_NAME_OK);
    assert(song_name_confirm(&editor,token+2)==SONG_NAME_OK);
    // Cancel/invalidate between confirmation and consumption: no stale SAVE.
    assert(song_name_cancel(&editor,token+2)==SONG_NAME_OK);
    assert(song_name_take(&editor,token+2,&proposed)==SONG_NAME_INACTIVE);
}
static void keyboard_banks(void) {
    unsigned seen[127]={0};
    for(unsigned bank=0;bank<SONG_NAME_BANK_COUNT;bank++){
        const char *chars=song_name_chars(bank);
        for(unsigned i=0;i<song_name_count(bank);i++)seen[(uint8_t)chars[i]]++;
    }
    for(unsigned i=32;i<=126;i++)assert(seen[i]==1);
}
int main(void) {
    assert(sizeof editor <= 80);
    mixed_input(); unicode_cursor(); length_and_invalid(); invalid_start_and_trim(); cancel_and_generation(); keyboard_banks();
    return 0;
}
'''


class SongNameEditor(unittest.TestCase):
    def test_compiled_core(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "song-name.c")
            binary = Path(folder, "song-name")
            source.write_text(HARNESS, encoding="utf-8")
            build = subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                                    "-I", str(ROOT / "firmware"), str(source), "-o", str(binary)],
                                   capture_output=True, text=True, check=False)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
