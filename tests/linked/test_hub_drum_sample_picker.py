"""Standalone Change Sample previews locally, then commits only a verified native row."""
import array
import math
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import CB_FILES, CB_DRUM  # noqa: E402
from rhythm_card import project  # noqa: E402
from test_kit_chain import CARD, title_hash  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn=None

SAMPLES=dict(CARD,samples=[*CARD["samples"][:2],
                           {"id":2,"name":"Other.wav","pcm":[round(12000*math.sin(i*2*math.pi*400/22050)) for i in range(4800)],"rate":22050}])
SETTINGS=[0xf0,0,0x20,0x29,1,0x63,0x49,0xf7]


@unittest.skipIf(unicorn is None,"unicorn is not installed")
class HubDrumSamplePicker(unittest.TestCase):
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
                needle='else if(!strcmp(what,"direct_slot"))*got=cb_drum_slot;'
                hook='#include "direct-rhythm.h"'
                assert source.count(needle)==source.count(hook)==1
                source=source.replace(hook,'''static unsigned test_swap_room=64;
#define plat_midi_out_room(to) (test_swap_room)
#include "direct-rhythm.h"
#undef plat_midi_out_room''')
                app.write_text(source.replace(needle,needle+'''
    else if(!strcmp(what,"pick_preview_frames"))*got=cb_preview_frames;
    else if(!strcmp(what,"pick_sel"))*got=cb_sel;
    else if(!strcmp(what,"pick_replacing"))*got=cb_replacing;
    else if(!strcmp(what,"pick_channel"))*got=direct.channels[1];
    else if(!strcmp(what,"pick_room0"))*got=test_swap_room=0;
    else if(!strcmp(what,"pick_room64"))*got=test_swap_room=64;'''))
            return result
        with patch("shutil.copytree",side_effect=probe):
            cls.host=build_serve_host(cls.folder.name,hub=True)

    def setUp(self):
        c=self.c=Chain(self.host,{},card=SAMPLES,hub=True)
        self.addCleanup(c.close)
        c.pump(1500)
        c.to_bridge("rhythm",[0xcf,5]);c.pump(100)
        c.rhythm_tap(8);c.rhythm_tap(0)
        c.rhythm.pad(8);c.pump(60);c.rhythm.pad(8,0);c.pump(1500)
        self.assertEqual(c.fm1_value("direct_title"),title_hash("Snare.wav"),c.hub_log_text(30))
        self.assertEqual(c.fm1_value("direct_view"),1)
        self.ch=c.fm1_value("pick_channel")

    def open(self):
        c=self.c
        c.fm1_tap("SEL");c.pump(800)
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES,c.hub_log_text(30))
        self.assertEqual(c.fm1_value("pick_replacing"),1)
        self.assertEqual(c.fm1_value("cb_rows"),3)
        c.fm1_turn("SELECT",2);c.pump(100)
        self.assertEqual(c.fm1_value("pick_sel"),2)

    def writes(self,before):
        return [m for _,way,m in self.c.hub_log[before:] if way=="F->R"
                and (m[0] in (0xfa,0xfc,0xf8) or m[0]&0xf0 in (0x80,0x90) or m[0]&0xf0==0xb0 and m[1]==8)]

    def test_preview_is_local_then_assign_rechecks_settings_and_loads_new_wave(self):
        c=self.c;self.open();before=len(c.hub_log)
        sound=Path(c.out_dir.name)/"pick.wav"
        c.fm1_cmd("wav "+str(sound),lambda t:t.startswith("ok"))
        c.fm1_tap("PLAY");c.pump(300)
        c.fm1_cmd("wavstop",lambda t:t.startswith("ok"))
        self.assertGreater(c.fm1_value("pick_preview_frames"),100, f"page={c.fm1_value('cb_page')} view={c.fm1_value('direct_view')} replacing={c.fm1_value('pick_replacing')}\n{c.hub_log_text(60)}")
        with wave.open(str(sound),"rb") as wav:
            pcm=array.array("h",wav.readframes(wav.getnframes()))
        self.assertGreater(max(map(abs,pcm)),100,"the real FM-1 renderer must play the preview")
        self.assertEqual(self.writes(before),[])
        start=len(c.hub_log)
        c.fm1_tap("SEL");c.pump(1500)
        outgoing=[m for _,way,m in c.hub_log[start:] if way=="F->R"]
        self.assertEqual(self.writes(start),[[0xb0+self.ch,8,2]])
        self.assertLess(outgoing.index(SETTINGS),outgoing.index([0xb0+self.ch,8,2]))
        self.assertEqual(c.fm1_value("cb_page"),CB_DRUM)
        self.assertEqual(c.fm1_value("direct_slot"),2)
        self.assertEqual(c.fm1_value("direct_view"),1)
        self.assertEqual(c.fm1_value("direct_title"),title_hash("Other.wav"))
        self.assertEqual(c.card.writes,[])
        self.assertFalse(c.card.session)

    def test_back_preserves_original_without_native_assignment(self):
        c=self.c;self.open();before=len(c.hub_log)
        c.fm1_tap("PLAY");c.pump(200)
        c.fm1_tap("SEQ");c.pump(400)
        self.assertEqual(c.fm1_value("cb_page"),CB_DRUM)
        self.assertEqual(c.fm1_value("direct_view"),1)
        self.assertEqual(c.fm1_value("direct_slot"),1)
        self.assertEqual(c.fm1_value("direct_title"),title_hash("Snare.wav"))
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.card.writes,[])

    def test_project_changed_during_picker_refuses(self):
        self.open();c=self.c;before=len(c.hub_log)
        c.card.projects[6]=("B",project("B",[0]*8))
        c.to_bridge("rhythm",[0xcf,6]);c.pump(100)
        c.fm1_tap("SEL");c.pump(400)
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.card.writes,[])

    def test_slot_changed_during_picker_refuses(self):
        self.open();c=self.c;before=len(c.hub_log)
        c.to_bridge("rhythm",[0xb0+self.ch,8,0]);c.pump(100)
        c.fm1_tap("SEL");c.pump(400)
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.card.writes,[])

    def test_silent_pack_change_refuses_on_fresh_settings(self):
        self.open();c=self.c;before=len(c.hub_log)
        c.rhythm.pack=8
        c.fm1_tap("SEL");c.pump(500)
        self.assertIn(SETTINGS,[m for _,way,m in c.hub_log[before:] if way=="F->R"])
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.card.writes,[])

    def test_channel_remap_refuses_on_fresh_settings(self):
        self.open();c=self.c;before=len(c.hub_log)
        channels=list(c.rhythm.channels);channels[0]=channels[1];c.rhythm.channels=tuple(channels)
        c.fm1_tap("SEL");c.pump(500)
        self.assertIn(SETTINGS,[m for _,way,m in c.hub_log[before:] if way=="F->R"])
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.card.writes,[])

    def test_cancel_before_settings_reply_and_reopen_does_not_apply_old_choice(self):
        self.open();c=self.c;before=len(c.hub_log)
        original=c.rhythm.receive;held=[]
        def defer(msg):
            replies=original(msg)
            if msg==SETTINGS and not held:
                held.extend(replies)
                return []
            return replies
        c.rhythm.receive=defer
        c.fm1_tap("SEL");c.pump(80)
        self.assertTrue(held,c.hub_log_text(20))
        self.assertEqual(self.writes(before),[])
        c.fm1_tap("SEQ");c.pump(400)
        self.assertEqual(c.fm1_value("direct_slot"),1)
        for reply in held:c.to_bridge("rhythm",reply)
        c.pump(400)
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.fm1_value("direct_view"),1)
        self.assertEqual(c.card.writes,[])

    def test_playing_does_not_assign(self):
        self.open();c=self.c;before=len(c.hub_log)
        c.to_bridge("rhythm",[0xfa]);c.pump(100)
        c.fm1_tap("SEL");c.pump(300)
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.card.writes,[])

    def test_recent_external_clock_without_start_does_not_assign(self):
        self.open();c=self.c;before=len(c.hub_log)
        c.to_bridge("rhythm",[0xf8]);c.pump(10)
        c.fm1_tap("SEL");c.pump(200)
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.fm1_value("direct_slot"),1)
        self.assertEqual(c.card.writes,[])

    def test_busy_usb_after_settings_refuses_until_explicit_retry(self):
        self.open();c=self.c;before=len(c.hub_log)
        original=c.rhythm.receive;held=[]
        def defer(msg):
            replies=original(msg)
            if msg==SETTINGS and not held:
                held.extend(replies)
                return []
            return replies
        c.rhythm.receive=defer
        c.fm1_tap("SEL");c.pump(80)
        self.assertTrue(held,c.hub_log_text(20))
        c.fm1_value("pick_room0")
        for reply in held:c.to_bridge("rhythm",reply)
        c.pump(200)
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.fm1_value("direct_slot"),1)
        c.fm1_value("pick_room64")
        c.pump(100)
        self.assertEqual(self.writes(before),[],"room returning must not automatically assign")
        c.fm1_tap("SEL");c.pump(1500)
        self.assertEqual(self.writes(before),[[0xb0+self.ch,8,2]])
        self.assertEqual(c.fm1_value("direct_slot"),2)
        self.assertEqual(c.card.writes,[])

    def test_selection_moved_during_settings_recheck_cancels_old_choice(self):
        self.open();c=self.c;before=len(c.hub_log)
        original=c.rhythm.receive;held=[]
        def defer(msg):
            replies=original(msg)
            if msg==SETTINGS and not held:
                held.extend(replies)
                return []
            return replies
        c.rhythm.receive=defer
        c.fm1_tap("SEL");c.pump(80)
        self.assertTrue(held,c.hub_log_text(20))
        c.fm1_turn("SELECT",-1);c.pump(100)
        for reply in held:c.to_bridge("rhythm",reply)
        c.pump(500)
        self.assertEqual(self.writes(before),[])
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES)
        self.assertEqual(c.fm1_value("pick_sel"),1)
        self.assertEqual(c.fm1_value("direct_slot"),1)
        c.fm1_turn("SELECT",1);c.pump(100)
        c.fm1_tap("SEL");c.pump(1500)
        self.assertEqual(self.writes(before),[[0xb0+self.ch,8,2]])
        self.assertEqual(c.fm1_value("direct_slot"),2)


if __name__=="__main__":
    unittest.main()
