"""Bounded native compression with real device page dimensions, no media writes."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("cc"), "C compiler unavailable")
class NativeArchiveSpool(unittest.TestCase):
    def test_exact_native_stream_and_full_pool_refusal(self):
        root = Path(__file__).resolve().parents[2]
        source = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "cb-protocol.h"
enum { HP_NONE=65535, TRACK_BLOCK=128, TRACK_POOL=383, HP_LEASED=2 };
static int16_t track_pcm[TRACK_POOL][TRACK_BLOCK];
static uint8_t track_used[TRACK_POOL];
static uint16_t hp_lease(void){
    for(unsigned i=0;i<TRACK_POOL;i++)if(!track_used[i]){track_used[i]=HP_LEASED;return (uint16_t)i;}
    return HP_NONE;
}
static void hp_give(uint16_t p){assert(p<TRACK_POOL && track_used[p]==HP_LEASED);track_used[p]=0;}
static uint32_t cb_crc32_byte(uint32_t c,uint8_t b){
    c^=b;for(unsigned i=0;i<8;i++)c=(c>>1)^((c&1u)?0xedb88320u:0);return c;
}
#include "native_archive_spool.h"

static uint8_t sample(unsigned i){
    /* Split across literal/run/page boundaries. Ends with a literal. */
    unsigned phase=i%997;
    return phase<743?0:phase<889?255:(uint8_t)(i*17u+3u);
}
static unsigned count(void){unsigned n=0;for(unsigned i=0;i<TRACK_POOL;i++)n+=!!track_used[i];return n;}
int main(void){
    struct nas_spool s;
    /* Simulated occupied take pages: protect all bytes, not just flags. */
    for(unsigned i=0;i<200;i++){track_used[i]=1;memset(track_pcm[i],i, sizeof track_pcm[i]);}
    nas_init(&s);uint32_t crc=~0u;
    for(unsigned i=0;i<CB_RUSE_PROJECT_SIZE;i++){uint8_t b=sample(i);crc=cb_crc32_byte(crc,b);assert(nas_append(&s,b));}
    assert(nas_seal(&s,~crc));assert(s.pages<TRACK_POOL-200);
    for(unsigned round=0;round<3;round++){
        nas_rewind(&s);
        for(unsigned i=0;i<CB_RUSE_PROJECT_SIZE;i++){uint8_t b=0;assert(nas_read(&s,&b));assert(b==sample(i));}
        assert(nas_end(&s));uint8_t b;assert(!nas_read(&s,&b));
    }
    nas_release(&s);assert(count()==200);
    for(unsigned i=0;i<200;i++)for(unsigned j=0;j<sizeof track_pcm[i];j++)assert(((uint8_t *)track_pcm[i])[j]==(uint8_t)i);

    /* An incompressible stream cannot fit even if every other page is free.
       Failure releases all its own pages, never one of the occupied takes. */
    nas_init(&s);unsigned at=0;
    while(at<CB_RUSE_PROJECT_SIZE && nas_append(&s,(uint8_t)(at*17u)))at++;
    assert(at<CB_RUSE_PROJECT_SIZE && s.bad && !s.pages && count()==200);
    for(unsigned i=0;i<200;i++)for(unsigned j=0;j<sizeof track_pcm[i];j++)assert(((uint8_t *)track_pcm[i])[j]==(uint8_t)i);
    nas_release(&s);assert(count()==200);
    /* Worst-case fails even in an entirely empty real-sized allocator. */
    for(unsigned i=0;i<200;i++)track_used[i]=0;
    nas_init(&s);at=0;
    while(at<CB_RUSE_PROJECT_SIZE && nas_append(&s,(uint8_t)(at*17u)))at++;
    assert(at<CB_RUSE_PROJECT_SIZE && s.bad && !s.pages && count()==0);
    for(unsigned i=0;i<200;i++){track_used[i]=1;memset(track_pcm[i],i,sizeof track_pcm[i]);}

    /* Incomplete source or bad CRC refuses and releases, even though data fits. */
    nas_init(&s);assert(nas_append(&s,7));assert(!nas_seal(&s,0));assert(count()==200);
    nas_init(&s);crc=~0u;
    for(unsigned i=0;i<CB_RUSE_PROJECT_SIZE;i++){assert(nas_append(&s,0));crc=cb_crc32_byte(crc,0);}
    assert(!nas_seal(&s,~crc^1u));assert(count()==200);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            (p / "spool.c").write_text(source)
            output = p / "spool"
            subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-I", str(root / "firmware"), "-I", str(root / "tests/linked"),
                            str(p / "spool.c"), "-o", str(output)], check=True)
            subprocess.run([str(output)], check=True)


if __name__ == "__main__":
    unittest.main()
