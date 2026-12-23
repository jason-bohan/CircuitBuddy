"""A stopped Rhythm may supply clock; an unknown running link must not open SD."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CB_DRUM, CB_FILES, CB_PACKS
from rhythm_card import FILE

try:
    import unicorn
except ImportError:
    unicorn=None

PREFIX=[0xf0,*FILE]
CARD={"name":"Clock guard scratch","slots":[0,1,0,0,0,0,0,0],
      "samples":[{"id":0,"name":"First.wav","pcm":[1000,-1000]*2400,"rate":48000},
                 {"id":1,"name":"Second.wav","pcm":[12000,-12000]*300,"rate":22050}]}


@unittest.skipIf(unicorn is None,"unicorn is not installed")
class HubClockReadGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        original=shutil.copytree
        firmware=Path(__file__).resolve().parents[2]/"firmware"
        def probe(src,dst,*args,**kwargs):
            result=original(src,dst,*args,**kwargs)
            if Path(src).resolve()==firmware:
                app=Path(dst)/"app.c";source=app.read_text()
                needle='else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle)==1
                app.write_text(source.replace(needle,needle+'''
    else if(!strcmp(what,"guard_lease"))*got=lib_page!=HP_NONE;
    else if(!strcmp(what,"guard_preview"))*got=cb_preview_frames;
    else if(!strcmp(what,"guard_channel"))*got=direct.channels[1];'''))
            return result
        with patch("shutil.copytree",side_effect=probe):
            cls.host=build_serve_host(cls.folder.name,hub=True)

    def setUp(self):
        self.c=Chain(self.host,{},card=CARD,hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(300)

    def event(self,status):
        self.c.to_bridge("rhythm",[status]);self.c.pump(10)

    def sessions(self,start,cmd):
        return sum(m==PREFIX+[cmd,0xf7] for _,way,m in self.c.hub_log[start:] if way=="F->R")

    def open_files(self):
        c=self.c
        c.fm1_tap("EDIT");c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"),CB_PACKS)
        self.assertGreater(c.fm1_value("cb_rows"),0)
        c.fm1_tap("SEL");c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES)
        self.assertEqual(c.fm1_value("cb_rows"),2)

    def test_unknown_recent_clock_refuses_then_explicit_stop_allows_even_with_clock(self):
        c=self.c
        self.event(0xf8)
        start=len(c.hub_log)
        c.fm1_tap("EDIT");c.pump(500)
        self.assertEqual(self.sessions(start,0x40),0,c.hub_log_text(30))
        self.assertFalse(c.card.session)
        self.event(0xfc);self.event(0xf8)
        start=len(c.hub_log)
        c.fm1_tap("EDIT");c.pump(500)
        self.assertEqual(self.sessions(start,0x40),1)
        self.assertEqual(c.fm1_value("cb_rows"),1)
        # A real Start is stronger than the previous Stop.
        self.event(0xfa)
        start=len(c.hub_log)
        c.fm1_tap("SEL");c.pump(300)
        self.assertEqual(self.sessions(start,0x40),0)
        self.assertEqual(c.card.writes,[])

    def test_silence_before_first_library_request_still_requires_stop(self):
        # A timeout in the transport lamp is not evidence that Rhythm stopped.
        for status in (0xf8, 0xfa, 0xfb):
            with self.subTest(status=status):
                c = Chain(self.host, {}, card=CARD, hub=True)
                try:
                    c.pump(300)
                    c.to_bridge("rhythm", [status])
                    c.pump(2300)
                    start = len(c.hub_log)
                    c.fm1_tap("EDIT"); c.pump(300)
                    self.assertEqual(sum(m == PREFIX + [64, 247]
                                         for _, way, m in c.hub_log[start:] if way == "F->R"), 0)
                    self.assertFalse(c.card.session)
                    c.to_bridge("rhythm", [0xfc]); c.pump(20)
                    c.to_bridge("rhythm", [0xf8]); c.pump(20)
                    c.fm1_tap("EDIT"); c.pump(500)
                    self.assertEqual(c.fm1_value("cb_rows"), 1)
                    self.assertEqual(c.card.writes, [])
                finally:
                    c.close()

    def test_pending_local_stop_blocks_card_until_sent(self):
        c = self.c
        c.fm1_tap("PLAY"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 1)
        c.fm1_cmd("usbh room 0", lambda t: t.startswith(("ok", "fail")))
        c.fm1_tap("PLAY"); c.pump(2300)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 2)
        start = len(c.hub_log)
        c.fm1_tap("EDIT"); c.pump(100)
        self.assertEqual(self.sessions(start, 64), 0)
        # The file service hasn't even started, rather than trying a command
        # that the zero-capacity queue merely drops.
        self.assertEqual(c.fm1_value("direct_job"), 0)
        c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))
        c.pump(100)
        self.assertEqual(c.fm1_value("hub_transport_lead"), 0)
        sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        self.assertEqual(sent.count([0xfc]), 1)
        self.event(0xf8)  # no FC echo back from Rhythm
        c.fm1_tap("EDIT"); c.pump(500)
        self.assertEqual(self.sessions(start, 64), 1)
        self.assertEqual(c.fm1_value("cb_rows"), 1)
        self.assertEqual(c.card.writes, [])

    def test_reconnect_does_not_carry_old_link_playing_evidence(self):
        for msg in ([0xf8], [0xfa], [0xaf, 112, 8]):
            with self.subTest(msg=msg):
                c = Chain(self.host, {}, card=CARD, hub=True)
                try:
                    c.pump(300)
                    c.to_bridge("rhythm", msg); c.pump(50)
                    c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
                    c.pump(150)
                    c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
                    c.pump(400)
                    start = len(c.hub_log)
                    c.fm1_tap("EDIT"); c.pump(500)
                    self.assertEqual(sum(m == PREFIX + [64, 247]
                                         for _, way, m in c.hub_log[start:] if way == "F->R"), 1)
                    self.assertEqual(c.fm1_value("cb_rows"), 1)
                finally:
                    c.close()

    def test_library_replies_in_same_drain_as_external_clock_cancel(self):
        for view, op, job in (("packs", 64, 19), ("packs", 11, 19),
                              ("files", 64, 20), ("files", 11, 20),
                              ("preview", 64, 21)):
            for status, stopped, short_pulse in ((0xfa, False, False), (0xfb, False, False),
                                                 (0xf8, False, False), (0xf8, True, False),
                                                 (0xfa, False, True)):
                with self.subTest(view=view, op=op, status=status, stopped=stopped,
                                  short_pulse=short_pulse):
                    c = Chain(self.host, {}, card=CARD, hub=True)
                    self.addCleanup(c.close)
                    c.pump(300)
                    if view in ("files", "preview"):
                        c.fm1_tap("EDIT"); c.pump(500)
                        self.assertEqual(c.fm1_value("cb_page"), CB_PACKS)
                    if view == "preview":
                        c.fm1_tap("SEL"); c.pump(500)
                        self.assertEqual(c.fm1_value("cb_page"), CB_FILES)
                    if stopped:
                        c._hub_in([0xfc]); c.pump(20)
                    held = []
                    answer = c.card.answer
                    before = dict(c.card.samples)
                    reads = len(c.card.reads)

                    def delay(msg, answer=answer, op=op, held=held):
                        replies = answer(msg)
                        if msg[:8] == PREFIX + [op] and not held:
                            held.extend(replies or [])
                            return []
                        return replies

                    c.card.answer = delay
                    c.fm1_tap({"packs": "EDIT", "files": "SEL", "preview": "PLAY"}[view])
                    for _ in range(25):
                        c.pump(80)
                        if held:
                            break
                    self.assertTrue(held, c.hub_log_text(30))
                    self.assertEqual(c.fm1_value("direct_job"), job)
                    self.assertTrue(c.card.session)
                    self.assertEqual(c.fm1_value("guard_lease"), 1)
                    c.card.answer = answer
                    start = len(c.hub_log)
                    c._hub_in([status])
                    if short_pulse:
                        c._hub_in([0xfc])  # both realtime bytes and old reply in this drain
                    for packet in held:
                        c._hub_in(packet)
                    c.pump(500)
                    wire = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
                    self.assertFalse(c.card.session)
                    self.assertEqual(c.fm1_value("guard_lease"), 0)
                    self.assertEqual(c.fm1_value("direct_job"), 0)
                    if not stopped:
                        self.assertFalse(any(m[:8] in (PREFIX + [11], PREFIX + [1])
                                             for m in wire), wire)
                        self.assertEqual(wire.count(PREFIX + [65, 247]), 1)
                        self.assertEqual(c.fm1_value("cb_rows"), 2 if view == "preview" else 0)
                        self.assertEqual(c.fm1_value("guard_preview"), 0)
                        self.assertEqual(len(c.card.reads), reads)
                        c.pump(1000)
                        self.assertEqual(len(c.card.reads), reads)
                        self.assertFalse(c.card.session)
                        if not short_pulse:
                            c._hub_in([0xfc]); c.pump(50)
                        c._hub_in([0xf8]); c.pump(50)
                        # Explicitly reopen, rather than trusting a canceled list.
                        c.fm1_tap("EDIT"); c.pump(500)
                        self.assertEqual(c.fm1_value("cb_rows"), 1)
                        if view in ("files", "preview"):
                            c.fm1_tap("SEL"); c.pump(500)
                        if view == "preview":
                            c.fm1_tap("PLAY"); c.pump(500)
                    self.assertEqual(c.fm1_value("cb_rows"), 1 if view == "packs" else 2)
                    self.assertEqual(len(c.card.reads), reads + (view == "preview"))
                    self.assertFalse(c.card.session)
                    self.assertEqual(c.card.writes, [])
                    self.assertEqual(c.card.samples, before)
                    c.close()

    def test_queued_pack_browse_retires_at_unsafe_transport_edge(self):
        for i,(status,stop_first,pulse) in enumerate(((0xfa,False,False),
                                                     (0xfa,False,True),
                                                     (0xf8,True,False))):
            with self.subTest(status=status,stop_first=stop_first,pulse=pulse):
                if i:self.setUp()
                c=self.c;self.open_files()
                if stop_first:self.event(0xfc)
                original=c.card.answer;held=[]
                def defer(msg,original=original,held=held):
                    replies=original(msg)
                    if msg[:8]==PREFIX+[64] and not held:
                        held.extend(replies or [])
                        return []
                    return replies
                c.card.answer=defer
                c.fm1_tap("PLAY");c.pump(80)
                self.assertTrue(held,c.hub_log_text(20))
                self.assertEqual(c.fm1_value("direct_job"),21)
                c.card.answer=original
                c.fm1_tap("EDIT")  # replacement Packs request waits for quiet
                self.assertEqual(c.fm1_value("cb_page"),CB_PACKS)
                self.assertEqual(c.fm1_value("direct_job"),0)
                self.assertEqual(c.fm1_value("guard_lease"),1)
                self.assertFalse(c.card.session)
                start=len(c.hub_log)
                before=dict(c.card.samples)
                c._hub_in([status])
                if pulse:c._hub_in([0xfc])
                for reply in held:c._hub_in(reply)
                c.pump(1000)
                if not stop_first:
                    self.assertEqual(self.sessions(start,64),0)
                    self.assertEqual(c.fm1_value("guard_lease"),0)
                    self.assertEqual(c.fm1_value("cb_rows"),0)
                    self.assertEqual(c.fm1_value("guard_preview"),0)
                    self.assertFalse(c.card.session)
                    if not pulse:self.event(0xfc)
                    self.event(0xf8)
                    c.fm1_tap("EDIT");c.pump(500)
                self.assertEqual(self.sessions(start,64),1)
                self.assertEqual(c.fm1_value("cb_rows"),1)
                self.assertEqual(c.fm1_value("guard_lease"),0)
                self.assertFalse(c.card.session)
                self.assertEqual(c.card.samples,before)
                self.assertEqual(c.card.writes,[])
                c.close()

    def test_clock_only_arriving_mid_preview_cancels_lease_and_late_data(self):
        c=self.c;self.open_files()
        answer=c.card.answer;held=[]
        def pause(msg):
            replies=answer(msg)
            if msg[:8]==PREFIX+[1] and msg[16:19]==[5,7,0]:
                held.extend(replies[2:])
                c.card.answer=answer
                return replies[:2]
            return replies
        c.card.answer=pause
        c.fm1_tap("PLAY");c.pump(100)
        self.assertTrue(held,c.hub_log_text(30))
        self.assertTrue(c.card.session)
        start=len(c.hub_log);self.event(0xf8);c.pump(120)
        self.assertEqual(c.fm1_value("direct_job"),0)
        self.assertEqual(c.fm1_value("guard_lease"),0)
        self.assertEqual(self.sessions(start,0x41),1)
        c._hub_in(held[0]);c._hub_in(held[-1]);c.pump(150)
        self.assertEqual(c.fm1_value("guard_preview"),0)
        self.assertEqual(c.card.writes,[])

    def test_explicitly_stopped_picker_can_assign_even_if_idle_clock_continues(self):
        c=self.c
        c.to_bridge("rhythm",[0xcf,5]);c.pump(100)
        c.rhythm_tap(8);c.rhythm_tap(0);c.rhythm.pad(8);c.pump(60);c.rhythm.pad(8,0);c.pump(1500)
        self.assertEqual(c.fm1_value("direct_view"),1)
        self.event(0xfc);self.event(0xf8)
        c.fm1_tap("SEL");c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES,c.hub_log_text(40))
        ch=c.fm1_value("guard_channel")
        self.event(0xf8);start=len(c.hub_log)
        c.fm1_tap("SEL");c.pump(1500)
        sent=[m for _,way,m in c.hub_log[start:] if way=="F->R" and m[0]&0xf0==0xb0 and m[1]==8]
        self.assertEqual(sent,[[0xb0+ch,8,0]])
        self.assertEqual(c.fm1_value("cb_page"),CB_DRUM)
        self.assertEqual(c.fm1_value("direct_slot"),0)
        self.assertEqual(c.card.writes,[])

    def test_reconnect_forgets_old_stop_evidence(self):
        c=self.c
        self.event(0xfc);self.event(0xf8)
        c.fm1_cmd("usbh unplug",lambda t:t.startswith(("ok","fail")));c.pump(150)
        c.fm1_cmd("usbh plug Circuit_Rhythm",lambda t:t.startswith(("ok","fail")));c.pump(400)
        self.assertEqual(c.fm1_value("direct_connected"),1)
        self.event(0xf8);start=len(c.hub_log)
        c.fm1_tap("EDIT");c.pump(300)
        self.assertEqual(self.sessions(start,0x40),0,c.hub_log_text(30))
        self.assertEqual(c.card.writes,[])

    def test_compiled_kit_playing_overrides_previous_explicit_stop(self):
        c=self.c;self.event(0xfc)
        c.rhythm_tap(8);c.rhythm_tap(0);c.pump(1100)
        for m in c.rhythm.clock(1):c.to_bridge("rhythm",m)
        for pulse in range(4):
            for m in c.rhythm.clock(2,pulse):c.to_bridge("rhythm",m)
            c.pump(20)
        self.assertEqual(c.fm1_value("kit_flags")&8,8)
        c.fm1_tap("HOME");c.pump(50);start=len(c.hub_log)
        c.fm1_tap("EDIT");c.pump(300)
        self.assertEqual(self.sessions(start,0x40),0,c.hub_log_text(30))
        self.assertEqual(c.card.writes,[])


if __name__=="__main__":
    unittest.main()
