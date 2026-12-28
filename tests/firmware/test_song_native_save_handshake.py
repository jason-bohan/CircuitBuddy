"""#1231. Compile the FM-1 native SAVE gate with its real USB framer and RUSE observer.

The CR transaction loop uses a fake clock and stock callbacks. No MIDI device, native writer or physical storage.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[2]

HARNESS = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "song-native-save-handshake.h"

static unsigned room, sent;
static uint32_t packets[6];
static unsigned plat_midi_out_room(unsigned port) {assert(port == 1); return room;}
static void plat_midi_send(uint32_t packet, unsigned port) {
    assert(port == 1 && sent < room);
    packets[sent++] = packet;
}
#include "cb-wire.h"
#define TRACK_BLOCK 128u
static uint32_t direct_le32(const uint8_t *b) {
    return b[0] | (uint32_t)b[1]<<8 | (uint32_t)b[2]<<16 | (uint32_t)b[3]<<24;
}
#include "song-native-deps.h"

static const uint32_t tx = 0x89abcdefu;
static const struct sns_context live = {4, 2, 0, 1};
static const uint8_t ready[] = {0xf0,0,0x20,0x29,0,0x60,0x13,1,1,8,0x4d,0x2f,0x1b,0x6f,2,0,0xf7};
/* The CRC is from the 7474 disposable guest's saved project (rhythm-save-7474.json).
   The terminal event itself is synthetic. Unmodified 7474 did not emit it. */
static const uint8_t result[] = {0xf0,0,0x20,0x29,0,0x60,0x13,1,3,8,0x4d,0x2f,0x1b,0x6f,2,0,
                                0,9,0x15,0x45,0x74,0x12,0xf7};
static const struct sns_readback file = {0x89abcdefu,CB_RUSE_PROJECT_SIZE,0x92b17a12u,2,0,1};
static uint8_t out[SNS_SHORT];

static struct sns_gate begin(void) {
    struct sns_gate g = {0};
    assert(sns_probe(&g, &live, tx, 10, 1000, out) == 17);
    assert(out[8] == 0);
    out[8] = 1;
    assert(!memcmp(out, ready, 17));
    assert(!sns_probe(&g, &live, tx + 1, 11, 1000, out));
    assert(!sns_confirm(&g, &live, 12, 7, out));
    return g;
}
static struct sns_gate issue(void) {
    struct sns_gate g = begin();
    sns_receive(&g, &live, 13, ready, sizeof ready);
    assert(sns_confirm(&g, &live, 14, 7, out) == 17);
    assert(out[8] == 2 && !memcmp(out, ready, 8) && !memcmp(out + 9, ready + 9, 8));
    assert(!sns_confirm(&g, &live, 15, 7, out));
    return g;
}
static struct sns_gate reported(void) {
    struct sns_gate g = issue();
    sns_receive(&g, &live, 17, result, sizeof result);
    assert(g.phase == SNS_READBACK && g.crc == file.crc);
    return g;
}

static void transfer(void) {
    struct sns_gate g = reported();
    room = 5;
    assert(!cb_usb_midi_send_sysex(1, out, sizeof out) && !sent);
    room = 6;
    assert(cb_usb_midi_send_sysex(1, out, sizeof out) && sent == 6);
    assert(packets[0] == 0x2000f004 && packets[2] == 0x02011304 && packets[5] == 0x00f70006);
    /* Repeated events do not create a second handoff. */
    sns_receive(&g, &live, 18, result, sizeof result);
    assert(sns_finish(&g, &live, 19, 7, &file));
    assert(!sns_finish(&g, &live, 20, 7, &file));
    sns_receive(&g, &live, 21, result, sizeof result);
    assert(!sns_confirm(&g, &live, 22, 7, out));
    assert(!sns_probe(&g, &live, tx, 23, 1000, out));
    assert(sns_probe(&g, &live, tx + 1, 24, 1000, out));
    sns_receive(&g, &live, 25, ready, sizeof ready);
    assert(!sns_confirm(&g, &live, 26, 7, out));
}

static void invalid(void) {
    struct sns_gate g = {0};
    const struct sns_context bad[] = {{0,2,0,1},{4,0,0,1},{4,32,0,1},{4,2,64,1},{4,2,0,0}};
    for(unsigned i=0; i<sizeof bad / sizeof bad[0]; i++)
        assert(!sns_probe(&g, bad+i, 1, 0, 100, out));
    assert(!sns_probe(&g, &live, 0, 0, 100, out));
    assert(!sns_probe(&g, &live, 1, 0, 0, out));
    assert(!sns_probe(&g, &live, 1, 0, UINT32_MAX, out));
    g=begin();
    sns_receive(&g, &live, 15, result, sizeof result);
    assert(g.phase == SNS_PROBING);
    sns_receive(&g, &live, 16, ready, sizeof ready);
    assert(!sns_confirm(&g, &live, 17, 0, out)); /* missing frozen lease */
    assert(!sns_confirm(&g, &live, 18, 7, out));
    for(unsigned i=0; i<sizeof result; i++) {
        struct sns_gate test=issue();
        sns_receive(&test, &live, 16, result, i);
        assert(test.phase == SNS_SENT);
        uint8_t broken[sizeof result];
        memcpy(broken, result, sizeof result);
        broken[i] ^= 128;
        sns_receive(&test, &live, 17, broken, sizeof broken);
        assert(!sns_finish(&test, &live, 18, 7, &file));
    }
    for(unsigned i=0; i<=17; i++) {
        uint8_t other[sizeof result];
        memcpy(other, result, sizeof result);
        other[i] ^= i==9 || i==17 ? 16 : 1;
        struct sns_gate test=issue();
        sns_receive(&test, &live, 18, other, sizeof other);
        assert(test.phase != SNS_READBACK);
    }
}

static void aborts(void) {
    for(unsigned status=1; status<=6; status++) {
        struct sns_gate g=issue();
        uint8_t error[sizeof result];
        memcpy(error, result, sizeof result);
        error[16]=(uint8_t)status;
        memset(error+17, 0, 5);
        struct sns_gate probe=begin();
        sns_receive(&probe, &live, 19, error, sizeof error);
        assert(probe.phase == SNS_REFUSED && probe.status == status);
        assert(!sns_confirm(&probe, &live, 20, 7, out));
        sns_receive(&g, &live, 19, error, sizeof error);
        assert(g.status == status && !sns_pending(&g));
        assert(g.phase == (status >= SNS_IO_ERROR ? SNS_UNKNOWN : SNS_REFUSED));
        sns_receive(&g, &live, 20, result, sizeof result);
        assert(!sns_finish(&g, &live, 21, 7, &file));
    }
    const struct sns_context other[] = {{5,2,0,1},{4,1,0,1},{4,2,1,1},{4,2,0,0}};
    for(unsigned i=0; i<=sizeof other / sizeof other[0]; i++) {
        const struct sns_context *now=i==4 ? NULL : other+i;
        struct sns_gate g=issue();
        sns_receive(&g, now, 22, result, sizeof result);
        assert(g.phase == SNS_UNKNOWN);
        g=reported();
        assert(!sns_finish(&g, now, 23, 7, &file) && g.phase == SNS_UNVERIFIED);
        g=begin();
        sns_receive(&g, now, 24, ready, sizeof ready);
        assert(g.phase == SNS_REFUSED);
    }
    struct sns_gate g=issue();
    sns_cancel(&g);
    assert(g.phase == SNS_UNKNOWN);
    sns_receive(&g, &live, 25, result, sizeof result);
    assert(!sns_finish(&g, &live, 26, 7, &file));
}

static void timeout(void) {
    const uint8_t grid[]={0xaf,0x4b,1};
    struct sns_gate expiry={0};
    assert(sns_probe(&expiry, &live, tx, 0, 60000, out));
    sns_receive(&expiry, &live, 100, ready, sizeof ready);
    assert(!sns_confirm(&expiry, &live, 2000, 7, out) && expiry.phase == SNS_REFUSED);
    struct sns_gate g=begin();
    sns_receive(&g, &live, 15, grid, sizeof grid);
    assert(!sns_poll(&g, &live, 1010) && g.phase == SNS_REFUSED);
    g=issue();
    sns_receive(&g, &live, 1009, grid, sizeof grid);
    sns_receive(&g, &live, 1010, result, sizeof result);
    assert(g.phase == SNS_UNKNOWN && !sns_confirm(&g, &live, 1011, 7, out));
    g=reported();
    assert(!sns_finish(&g, &live, 1010, 7, &file) && g.phase == SNS_UNVERIFIED);
    assert(sns_probe(&g, &live, UINT32_MAX, UINT32_MAX-2, 5, out));
    assert(sns_poll(&g, &live, 1) && !sns_poll(&g, &live, 2));
    assert(!sns_probe(&g, &live, 1, 3, 5, out)); /* no TX wrap */
}

static void readback(void) {
    for(unsigned i=0; i<7; i++) {
        struct sns_gate g=reported();
        struct sns_readback r=file;
        if(i==0)r.tx--;
        if(i==1)r.size--;
        if(i==2)r.crc++;
        if(i==3)r.pack++;
        if(i==4)r.slot++;
        if(i==5)r.valid=0;
        assert(!sns_finish(&g, &live, 30, i==6 ? 8 : 7, &r));
        assert(!sns_finish(&g, &live, 31, 7, &file));
    }
    /* Drive the actual streaming project observer and file CRC. Same native
       bytes may legitimately accompany several distinct Buddy revisions. */
    for(unsigned wrong_version=0; wrong_version<2; wrong_version++){
        struct song_native_deps d={0};
        uint8_t header[12]={'R','U','S','E',0x84,0x94,2,0,1};
        header[8]+=wrong_version;
        uint32_t sum=~0u;
        for(unsigned i=0; i<CB_RUSE_PROJECT_SIZE; i++){
            uint8_t b=i<12 ? header[i] : 0;
            snd_byte(&d,i,b);
            sum=cb_crc32_byte(sum,b);
        }
        struct sns_readback r=file;
        r.crc=~sum;
        r.valid=snd_valid(&d);
        uint8_t reply[sizeof result];
        memcpy(reply, result, sizeof result);
        for(unsigned i=0; i<5; i++)reply[21-i]=(r.crc>>(7*i))&127;
        struct sns_gate g=issue();
        assert(!sns_finish(&g, &live, 19, 7, &r));
        sns_receive(&g, &live, 20, reply, sizeof reply);
        assert(sns_finish(&g, &live, 21, 7, &r) == !wrong_version);
    }
}

/* Exercise the CR loop without invoking stock firmware or USB. Inject
   MIDI in stock_validate to interleave the callback with Main. */
#define NS_HOST_TEST
#define NS_TICK() tick
#define SUSPEND_ALL() assert(!locked++)
#define RESUME_ALL() assert(locked-- == 1)
static struct state {
    uint32_t ns_tx, ns_at;
    uint8_t ns_pack, ns_slot;
    volatile uint8_t ns_phase;
} cr;
static uint32_t tick, busy, starts, completion, replies, locked;
static uint8_t interrupt[SNS_SHORT], reply[SNS_LONG];
static void ns_request(struct state *, const uint8_t *, uint32_t);
static uint32_t stock_validate(uint32_t pack, uint32_t slot) {
    assert(!locked && pack == 2 && slot == 0);
    if(interrupt[0]){
        ns_request(&cr, interrupt, sizeof interrupt);
        interrupt[0]=0;
    }
    return busy;
}
static uint32_t stock_start(uint32_t pack, uint32_t slot) {
    assert(!stock_validate(pack,slot));
    starts++;
    return 255;
}
static uint32_t stock_poll(void) {return completion;}
static uint32_t stock_crc(void) {return file.crc;}
static void header(uint8_t *r, unsigned cmd) {memcpy(r,ready,6); r[6]=cmd;}
static void put7(uint8_t *p, uint32_t v, unsigned n) {
    while(n){p[--n]=v&127; v>>=7;}
}
static void ns_send(uint8_t *r, uint32_t n) {
    assert(!locked && n == (r[8]==1 ? SNS_SHORT : SNS_LONG) && r[n-1]==0xf7);
    memcpy(reply,r,n);
    replies++;
}
#include "transaction.h"

static void request(unsigned op, uint32_t id) {
    struct sns_gate g={.tx=id, .target=live};
    sns_frame(&g,op,out);
    ns_request(&cr,out,sizeof out);
}
static void guest(void) {
    struct sns_gate g={.tx=tx, .target=live};
    tick=UINT32_MAX-1000;
    request(SNS_PROBE,tx); ns_main(&cr);
    assert(replies==1 && !memcmp(reply,ready,sizeof ready));
    /* Returning to the same project cannot revive the old READY. */
    busy=SNS_CHANGED; ns_main(&cr); busy=0;
    request(SNS_SAVE,tx); ns_main(&cr);
    assert(!starts && replies==2 && reply[16]==SNS_CANCELLED && !sns_u32(reply+17));
    request(SNS_PROBE,++g.tx); ns_main(&cr);
    sns_frame(&g,SNS_SAVE,interrupt);
    busy=SNS_BUSY; ns_main(&cr); busy=0; ns_main(&cr);
    assert(!starts && replies==4 && reply[16]==SNS_CANCELLED);
    /* A new probe racing invalidation must survive, never inherit its lease. */
    request(SNS_PROBE,++g.tx); ns_main(&cr);
    ++g.tx; sns_frame(&g,SNS_PROBE,interrupt);
    busy=SNS_BUSY; ns_main(&cr); busy=0; ns_main(&cr);
    assert(replies==6 && reply[8]==SNS_READY_REPLY && sns_u32(reply+9)==g.tx);
    tick+=2000;
    request(SNS_SAVE,g.tx); ns_main(&cr);
    assert(!starts && replies==7 && reply[16]==SNS_CANCELLED);
    /* Duplicate and superseded traffic cannot start a second stock job. */
    request(SNS_PROBE,++g.tx); ns_main(&cr);
    request(SNS_SAVE,g.tx-1); ns_main(&cr);
    assert(!starts && replies==8);
    request(SNS_SAVE,g.tx); ns_main(&cr);
    completion=255;
    request(SNS_PROBE,g.tx+1); request(SNS_SAVE,g.tx); ns_main(&cr);
    assert(starts==1 && replies==8);
    completion=0; ns_main(&cr);
    request(SNS_PROBE,g.tx); request(SNS_SAVE,g.tx); ns_main(&cr);
    assert(starts==1 && replies==9 && reply[8]==SNS_RESULT && reply[16]==SNS_OK);
    assert(sns_u32(reply+9)==g.tx && sns_u32(reply+17)==file.crc);
}

int main(int argc,char **argv) {
    assert(argc==2);
    if(!strcmp(argv[1],"transfer"))transfer();
    else if(!strcmp(argv[1],"invalid"))invalid();
    else if(!strcmp(argv[1],"aborts"))aborts();
    else if(!strcmp(argv[1],"timeout"))timeout();
    else if(!strcmp(argv[1],"readback"))readback();
    else if(!strcmp(argv[1],"guest"))guest();
    else return 2;
    return 0;
}
'''


class NativeSaveHandshake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        source = Path(folder.name, "gate.c")
        cls.binary = source.with_suffix("")
        source.write_text(HARNESS)
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-function", "-I", str(ROOT / "firmware"),
                        "-I", str(ROOT / "tools/rhythm-renode/native-save"), str(source),
                        "-o", str(cls.binary)], check=True)

    def test_cr_ready_revocation_races_expiry_and_replay(self):
        subprocess.run([self.binary, "guest"], check=True)

    def test_guest_peer(self):
        peer = self.binary.with_name("peer")
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-function", "-I", str(ROOT / "firmware"),
                        str(Path(__file__).with_name("native_save_peer.c")), "-o", str(peer)], check=True)
        project = peer.with_name("probe.ncs")
        project.write_bytes(bytes.fromhex("525553458494020001000000") + bytes(0x29484 - 12))
        crc = zlib.crc32(project.read_bytes())
        encoded = bytes((crc >> shift) & 127 for shift in (28, 21, 14, 7, 0)).hex()
        prefix, tail = "f000202900601301", "084d2f1b6f0200"
        ready = f"{prefix}01{tail}f7"
        result = f"{prefix}03{tail}00{encoded}f7"
        for expected in ("VERIFIED", "UNVERIFIED"):
            run = subprocess.run([peer], input=f"{ready}\n{result}\n{project}\n",
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, int(expected != "VERIFIED"))
            verdict = f"VERIFIED {crc:08x}" if expected == "VERIFIED" else expected
            self.assertEqual(run.stdout.splitlines(), [f"{prefix}00{tail}f7", f"{prefix}02{tail}f7",
                                                       "READ 2 0", verdict])
            project.write_bytes(project.read_bytes()[:-1] + b"X")

    def test_frame_and_single_handoff(self):
        subprocess.run([self.binary, "transfer"], check=True)

    def test_malformed_frames_and_inputs(self):
        subprocess.run([self.binary, "invalid"], check=True)

    def test_cancellation_rejection_and_context_changes(self):
        subprocess.run([self.binary, "aborts"], check=True)

    def test_deadline_including_clock_wrap(self):
        subprocess.run([self.binary, "timeout"], check=True)

    def test_independent_ruse_readback_and_snapshot_identity(self):
        subprocess.run([self.binary, "readback"], check=True)


if __name__ == "__main__":
    unittest.main()
