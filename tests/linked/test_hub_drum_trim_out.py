"""FM-1 drum waveform knobs send safe live native trim on the powered hub."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from rhythm_card import FILE, project  # noqa: E402
from test_kit_chain import CARD, title_hash  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubDrumTrimOut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        original=shutil.copytree
        firmware=Path(__file__).resolve().parents[2]/"firmware"

        def with_probe(src,dst,*args,**kwargs):
            result=original(src,dst,*args,**kwargs)
            if Path(src).resolve()==firmware:
                app=Path(dst)/"app.c";source=app.read_text()
                needle='else if(!strcmp(what,"direct_slot"))*got=cb_drum_slot;'
                hook='#include "direct-rhythm.h"'
                assert source.count(needle)==source.count(hook)==1
                # Only the temporary host simulates restricted USB send room.
                source=source.replace(hook,'''static unsigned test_trim_room=64;
#define plat_midi_out_room(to) (test_trim_room)
#include "direct-rhythm.h"
#undef plat_midi_out_room''')
                app.write_text(source.replace(needle,needle+'''
    else if(!strcmp(what,"trim_start"))*got=cb_start;
    else if(!strcmp(what,"trim_length"))*got=cb_length;
    else if(!strcmp(what,"trim_ch1"))*got=direct.channels[0];
    else if(!strcmp(what,"trim_ch2"))*got=direct.channels[1];
    else if(!strcmp(what,"trim_row"))*got=cb_drum_track;
    else if(!strcmp(what,"trim_room1"))*got=test_trim_room=1;
    else if(!strcmp(what,"trim_room3"))*got=test_trim_room=3;
    else if(!strcmp(what,"trim_room64"))*got=test_trim_room=64;'''))
            return result
        with patch("shutil.copytree",side_effect=with_probe):
            cls.host=build_serve_host(cls.folder.name,hub=True)

    def setUp(self):
        self.c=Chain(self.host,{},card=CARD,hub=True)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.c.to_bridge("rhythm",[0xcf,5]);self.c.pump(100)
        self.tap_row(1)
        self.assertEqual(self.c.fm1_value("direct_view"),1,self.c.hub_log_text(30))
        self.assertEqual(self.c.fm1_value("direct_title"),title_hash("Snare.wav"))
        self.ch=self.c.fm1_value("trim_ch2")
        self.other=self.c.fm1_value("trim_ch1")
        self.assertNotEqual(self.ch,self.other)
        self.cc(self.ch,22,10);self.cc(self.ch,23,80)
        self.assertEqual(self.markers(),(10,80))

    def tap_row(self,row):
        c=self.c
        c.rhythm_tap(8);c.rhythm_tap(0)
        c.rhythm.pad(row*8);c.pump(60);c.rhythm.pad(row*8,0);c.pump(1500)

    def cc(self,channel,key,value):
        self.c.to_bridge("rhythm",[0xb0+channel,key,value]);self.c.pump(100)

    def markers(self):
        return tuple(self.c.fm1_value(x) for x in ("trim_start","trim_length"))

    def turns(self,k1=0,k2=0):
        before=len(self.c.hub_log)
        if k1:self.c.fm1_turn("K1",k1)
        if k2:self.c.fm1_turn("K2",k2)
        self.c.pump(100)
        return [m for _,way,m in self.c.hub_log[before:] if way=="F->R"
                and m[0]&0xf0==0xb0 and m[1] in (22,23,86,87)]

    def test_live_trim_matches_bridge_and_retains_each_fine_parameter(self):
        c=self.c;before=len(c.card.reads)
        params={22:10,86:37,23:80,87:24}
        recv=c.rhythm.receive
        def receive(msg):
            if msg[0]==0xb0+self.ch and msg[1] in params:
                params[msg[1]]=msg[2]
            return recv(msg)
        c.rhythm.receive=receive
        self.assertEqual(self.turns(k1=5),[[0xb0+self.ch,22,15],[0xb0+self.ch,86,0]])
        self.assertEqual(params,{22:15,86:0,23:80,87:24})
        self.assertEqual(self.markers(),(15,80))
        self.cc(self.ch,86,41);params[86]=41
        self.assertEqual(self.turns(k2=-7),[[0xb0+self.ch,23,73],[0xb0+self.ch,87,127]])
        self.assertEqual(params,{22:15,86:41,23:73,87:127})
        self.assertEqual(self.markers(),(15,73))
        self.assertEqual(c.card.reads[before:],[])
        self.tap_row(0);self.tap_row(1)
        self.assertEqual(self.markers(),(15,73))
        self.assertEqual(c.card.writes,[])

    def test_incomplete_send_room_does_not_move_markers_or_send_half_group(self):
        c=self.c
        c.fm1_value("trim_room1")
        self.assertEqual(self.turns(k1=1),[])
        self.assertEqual(self.markers(),(10,80))
        self.assertEqual(self.turns(k2=1),[])
        self.assertEqual(self.markers(),(10,80))
        c.fm1_value("trim_room3")
        self.assertEqual(self.turns(k1=2,k2=3),[])
        self.assertEqual(self.markers(),(10,80))
        c.fm1_value("trim_room64")
        self.assertEqual(self.turns(k1=2,k2=3),
                         [[0xb0+self.ch,22,12],[0xb0+self.ch,86,0],
                          [0xb0+self.ch,23,83],[0xb0+self.ch,87,127]])
        self.assertEqual(self.markers(),(12,83))
        self.assertEqual(c.card.writes,[])

    def test_stale_sample_and_changed_project_refuse_without_implicit_reads(self):
        c=self.c
        self.cc(self.ch,8,2)
        self.assertEqual(c.fm1_value("direct_view"),2)
        before=len(c.card.reads)
        self.assertEqual(self.turns(k1=5,k2=-5),[])
        self.assertEqual(c.card.reads[before:],[])
        c.card.projects[6]=("B",project("B",[0]*8,starts=[7,12]))
        c.to_bridge("rhythm",[0xcf,6]);c.pump(100)
        self.assertEqual(self.turns(k1=5,k2=-5),[])
        self.tap_row(1)
        self.assertEqual(self.markers(),(12,0))
        self.assertEqual(c.card.writes,[])

    def test_trim_while_playing_and_clamps_without_extra_ccs(self):
        c=self.c;before=len(c.card.reads)
        c.to_bridge("rhythm",[0xfa]);c.pump(100)
        self.assertEqual(self.turns(k1=3),[[0xb0+self.ch,22,13],[0xb0+self.ch,86,0]])
        self.assertEqual(self.markers(),(13,80))
        self.cc(self.ch,22,127);self.cc(self.ch,23,0)
        self.assertEqual(self.turns(k1=5,k2=-5),[])
        self.assertEqual(self.markers(),(127,0))
        self.assertEqual(c.card.reads[before:],[])
        c.to_bridge("rhythm",[0xfc]);c.pump(100)
        self.assertEqual(c.card.writes,[])

    def test_unverified_cached_wave_and_reserved_channel_refuse(self):
        c=self.c
        answer=c.card.answer
        held=[]
        def pause(msg):
            replies=answer(msg)
            if msg[:8]==[0xf0,*FILE,1] and msg[16:19]==[5,7,1]:
                held.extend(replies[1:])
                return replies[:1]  # size only; leave the check open
            return replies
        c.card.answer=pause
        c.to_bridge("rhythm",[0xaf,119,2]);c.pump(300)
        self.assertTrue(held,c.hub_log_text(30))
        self.assertEqual(c.fm1_value("direct_cached"),1)
        old=self.markers()
        self.assertEqual(self.turns(k1=5,k2=3),[])
        self.assertEqual(self.markers(),old)
        c.pump(4300)
        self.assertEqual(c.fm1_value("direct_cached"),2)
        self.assertEqual(self.turns(k1=5,k2=3),[])
        c.card.answer=answer
        channels=list(c.rhythm.channels);channels[1]=15;c.rhythm.channels=tuple(channels)
        self.tap_row(1)
        self.assertEqual(c.fm1_value("direct_cached"),0)
        self.assertEqual(c.fm1_value("trim_ch2"),15)
        old=self.markers()
        self.assertEqual(self.turns(k1=5,k2=3),[])
        self.assertEqual(self.markers(),old)
        self.assertEqual(c.card.writes,[])

    def test_shared_channel_and_reserved_track8_are_not_editable(self):
        c=self.c
        channels=list(c.rhythm.channels);channels[0]=channels[1]
        c.rhythm.channels=tuple(channels)
        self.tap_row(1)
        self.assertEqual(c.fm1_value("trim_ch1"),c.fm1_value("trim_ch2"))
        old=self.markers()
        self.assertEqual(self.turns(k1=5,k2=3),[])
        self.assertEqual(self.markers(),old)
        channels[0]=self.other;c.rhythm.channels=tuple(channels)
        c.to_bridge("rhythm",[0xaf,119,8]);c.pump(1500)
        self.assertEqual(c.fm1_value("trim_row"),7)
        old=self.markers()
        self.assertEqual(self.turns(k1=5,k2=3),[])
        self.assertEqual(self.markers(),old)
        self.assertEqual(c.card.writes,[])


if __name__=="__main__":
    unittest.main()
