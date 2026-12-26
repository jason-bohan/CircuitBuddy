"""A linked card burst must not overrun the host's 64-packet raw FIFO."""
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import CB_FILES, CB_WAVE  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None


class HubPacketBudget(unittest.TestCase):
    def test_budget_spans_messages_and_resets_after_normal_host_run(self):
        c=Chain.__new__(Chain)
        c.hub=True;c.hub_log=[];c.fm1_ms=0;c._hub_packets_pending=0
        queued=[];delivered=[];runs=[]
        def cmd(line,until,replies=1):
            self.assertEqual(replies,1)
            if line.startswith("run "):
                runs.append(int(line.split()[1]))
                delivered.extend(queued);queued.clear()
                return ["ok 10"]
            self.assertTrue(line.startswith("usbh pkt "))
            self.assertLess(len(queued),64,"raw FIFO would silently lose this packet")
            queued.append(bytes.fromhex(line.split()[2]))
            return ["ok"]
        c.fm1_cmd=cmd
        c.read_fm1_midi=lambda:None
        # The card response is not the only source of back-to-back messages;
        # ordinary MIDI events must keep their exact order too.
        for i in range(100):
            c._hub_in([0x90,i,100])
        c.fm1_run(10)
        self.assertEqual(runs,[2,2,10])
        for i in range(48):
            c._hub_in([0x80,i,0])
        c.fm1_run(10)
        self.assertEqual(runs,[2,2,10,10])
        self.assertEqual(delivered,
                         [bytes((9,0x90,i,100)) for i in range(100)]+
                         [bytes((8,0x80,i,0)) for i in range(48)])

    def test_sysex_batches_keep_packet_order_and_drain_all_replies(self):
        c = Chain.__new__(Chain)
        c.hub_log, c.fm1_ms, c._hub_packets_pending = [], 0, 47
        # 51 packets with just one free admission. A diagnostic before
        # a failure must not count as a reply or shift the next command.
        c.fm1 = Mock()
        c.fm1.stdout = io.StringIO("ok\nok 2\n" + "ok\n" * 23 +
                                   "  usbh pkt: dropped\nfail usbh\n" + "ok\n" * 24 +
                                   "ok 4\nok\nok\nnext reply\n")
        msg = [0xf0] + [i % 128 for i in range(151)] + [0xf7]
        c._hub_in(msg)
        bursts = [call.args[0].splitlines() for call in c.fm1.stdin.write.call_args_list]
        self.assertEqual([len(b) for b in bursts], [1, 1, 48, 1, 2])
        self.assertEqual(bursts[1], ["run 2"])
        self.assertEqual(bursts[3], ["run 2"])
        packets = [bytes.fromhex(line.removeprefix("usbh pkt ")) for b in bursts[::2] for line in b]
        self.assertEqual([p[0] for p in packets], [4] * 50 + [7])
        self.assertEqual(b"".join(p[1:] for p in packets), bytes(msg))
        self.assertEqual(c._hub_packets_pending, 2)
        self.assertEqual(c.fm1.stdout.read(), "next reply\n")

    def test_host_exit_in_the_middle_of_a_burst_is_reported(self):
        c = Chain.__new__(Chain)
        c.hub_log, c.fm1_ms, c._hub_packets_pending = [], 0, 0
        c.fm1 = Mock()
        c.fm1.stdout = io.StringIO("ok\n")
        with self.assertRaisesRegex(AssertionError, "FM-1 host stopped"):
            c._hub_in([0xf0, 1, 2, 0xf7])


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubRingPacing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        original=shutil.copytree
        firmware=Path(__file__).resolve().parents[2]/"firmware"

        def with_probe(src,dst,*args,**kwargs):
            result=original(src,dst,*args,**kwargs)
            if Path(src).resolve()==firmware:
                app=Path(dst)/"app.c"
                source=app.read_text()
                needle='else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle)==1
                app.write_text(source.replace(needle,needle+'''
    else if(!strcmp(what,"ring_preview_count"))*got=cb_preview_frames;
    else if(!strcmp(what,"ring_sample_hash")){
        unsigned preview=cb_page==CB_FILES,count=preview?cb_preview_frames:cb_count;
        const int16_t *pcm=cb_samples[preview?1-cb_bank:cb_bank];
        unsigned hash=0;for(unsigned i=0;i<count;i++)hash=31u*hash+(uint16_t)pcm[i];
        *got=hash&0x7fffffffu;
    }'''))
            return result
        with patch("shutil.copytree",side_effect=with_probe):
            cls.host=build_serve_host(cls.folder.name,hub=True)

    def read(self,count,preview):
        pcm=[((i*329+71)%65536)-32768 for i in range(count)]
        rate=12000 if preview else 22050
        card={"name":"Disposable ring boundary","slots":[0]*8,
              "samples":[{"id":0,"name":"Boundary.wav","pcm":pcm,"rate":rate}]}
        c=Chain(self.host,{},card=card,hub=True)
        self.addCleanup(c.close)
        c.fm1_tap("EDIT");c.pump(500)
        c.fm1_tap("SEL");c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES)
        c.fm1_tap("PLAY" if preview else "SEL");c.pump(1500)
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES if preview else CB_WAVE,c.hub_log_text(30))
        self.assertEqual(c.fm1_value("ring_preview_count" if preview else "cb_count"),count,c.hub_log_text(30))
        expected=0
        for v in pcm:
            expected=(31*expected+(v&65535))&0x7fffffff
        self.assertEqual(c.fm1_value("ring_sample_hash"),expected)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes,[])

    def test_adjacent_sizes_across_raw_fifo_boundary(self):
        # 31 frames = 106 file bytes. The separate size header, one data
        # message and footer together overflow a 64-slot raw queue even
        # though none of the three messages alone exceeds the 48-packet
        # intra-message safety threshold. The 87-frame case adds a full
        # data block before the same-size tail.
        for count in (27,28,31,33,87):
            for preview in (True,False):
                with self.subTest(count=count,preview=preview):
                    self.read(count,preview)


if __name__=="__main__":
    unittest.main()
