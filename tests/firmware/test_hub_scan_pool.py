"""Compile the same optional Scan pool helper with an intentionally tiny pool."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("cc"), "C compiler unavailable")
class HubScanPool(unittest.TestCase):
    def test_full_pool_refuses_without_touching_other_locks_and_releases_empty_pages(self):
        root=Path(__file__).resolve().parents[2]
        source=r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
enum { HP_NONE=65535, HP_NOTES_PAGE=64, TRACK_BLOCK=128, TRACK_POOL=6 };
struct hp_note { uint8_t step,pitch,velocity,gate; };
struct hp_part { uint16_t pages[4],count; };
struct hp_dir { uint16_t scan_root; };
static struct hp_dir table={HP_NONE};
static int16_t track_pcm[TRACK_POOL][TRACK_BLOCK];
static uint8_t used[TRACK_POOL]={1,1,1,1,1,0};
static struct hp_dir *hp_table(int make){(void)make;return &table;}
static uint16_t hp_lease(void){
    for(unsigned i=0;i<TRACK_POOL;i++)if(!used[i]){used[i]=1;return (uint16_t)i;}
    return HP_NONE;
}
static void hp_give(uint16_t page){assert(used[page]);used[page]=0;}
static struct hp_note *hp_at(struct hp_part *p,unsigned i){
    return (struct hp_note *)track_pcm[p->pages[i/HP_NOTES_PAGE]]+i%HP_NOTES_PAGE;
}
#include "hub-scan-locks.h"
int main(void){
    struct hp_part p={{0,1,2,3},256}, other={{4,HP_NONE,HP_NONE,HP_NONE},64};
    assert(hp_scan_index(&p,hp_at(&p,200))==200);
    assert(hp_scan_put(&p,0,128));
    assert(hp_scan_put(&p,64,1));
    assert(hp_scan_put(&p,128,99));
    unsigned page=table.scan_root;
    assert(page==5 && used[5]);
    assert(!hp_scan_put(&p,192,80)); /* fourth note-page block, no pool page */
    assert(hp_scan_get(&p,0)==128 && hp_scan_get(&p,64)==1 && hp_scan_get(&p,128)==99);
    assert(!hp_scan_get(&p,192) && !hp_scan_get(&other,0));
    assert(hp_scan_put(&p,64,0));
    assert(hp_scan_put(&other,0,54)); /* freed block reused, no extra page */
    assert(!hp_scan_get(&p,64) && hp_scan_get(&other,0)==54);
    assert(hp_scan_put(&p,0,0) && hp_scan_put(&p,128,0) && hp_scan_put(&other,0,0));
    assert(table.scan_root==HP_NONE && !used[5]);
    assert(hp_scan_put(&p,192,47));
    hp_scan_clear();
    assert(table.scan_root==HP_NONE && !used[5]);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"pool.c").write_text(source)
            exe=p/"pool"
            subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",
                            "-I",str(root/"firmware"),str(p/"pool.c"),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)


if __name__=="__main__":
    unittest.main()
