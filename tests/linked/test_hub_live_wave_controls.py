"""Live native Rhythm sample/trim CCs update only their direct-hub waveform (#822)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from test_kit_chain import CARD, title_hash  # noqa: E402
from rhythm_card import project  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubLiveWaveControls(unittest.TestCase):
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
                assert source.count(needle)==1
                app.write_text(source.replace(needle,needle+'''
    else if(!strcmp(what,"direct_marker_start"))*got=cb_start;
    else if(!strcmp(what,"direct_marker_length"))*got=cb_length;
    else if(!strcmp(what,"direct_channel2"))*got=direct.channels[1];
    else if(!strcmp(what,"direct_channel1"))*got=direct.channels[0];'''))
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
        self.ch=self.c.fm1_value("direct_channel2")
        self.other=self.c.fm1_value("direct_channel1")
        self.assertNotEqual(self.ch,self.other)

    def tap_row(self,row):
        c=self.c
        c.rhythm_tap(8);c.rhythm_tap(0)
        c.rhythm.pad(row*8);c.pump(60);c.rhythm.pad(row*8,0);c.pump(1500)

    def cc(self,channel,key,value):
        self.c.to_bridge("rhythm",[0xb0+channel,key,value]);self.c.pump(100)

    def markers(self):
        return tuple(self.c.fm1_value(x) for x in ("direct_marker_start","direct_marker_length"))

    def test_visible_row_sample_change_retires_old_wave_without_automatic_read(self):
        c=self.c;before=len(c.card.reads)
        self.cc(self.other,8,2)
        self.assertEqual(c.fm1_value("direct_view"),1,"other row must stay visible")
        self.assertEqual(c.fm1_value("direct_title"),title_hash("Snare.wav"))
        self.cc(self.ch,8,1)
        self.assertEqual(c.fm1_value("direct_view"),1,"an unchanged sample must not invalidate its waveform")
        c.to_bridge("rhythm",[0xfa]);c.pump(100)
        self.cc(self.ch,8,2)
        self.assertEqual(c.fm1_value("direct_view"),2,"the old sample is no longer authoritative")
        self.assertEqual(c.card.reads[before:],[],"a MIDI sample change must not open a file session")
        c.to_bridge("rhythm",[0xfc]);c.pump(100)
        self.tap_row(1)
        self.assertEqual(c.fm1_value("direct_view"),1)
        self.assertEqual(c.fm1_value("direct_slot"),2)
        self.assertEqual(c.fm1_value("direct_title"),title_hash("Unused.wav"))
        self.assertIn((5,7,2),c.card.reads[before:])
        self.assertEqual(c.card.writes,[])

    def test_coarse_start_length_updates_current_row_only_without_sd_read(self):
        c=self.c;before=len(c.card.reads)
        old=self.markers()
        self.cc(self.other,22,98);self.cc(self.other,23,30)
        self.assertEqual(self.markers(),old)
        self.cc(self.ch,22,31);self.cc(self.ch,23,71)
        self.assertEqual(self.markers(),(31,71))
        self.cc(self.ch,86,5);self.cc(self.ch,87,120)
        self.assertEqual(self.markers(),(31,71),"fine CC values must not replace coarse markers")
        self.cc(13,22,99);self.cc(13,23,99)
        self.assertEqual(self.markers(),(31,71),"a channel outside the native map must not edit a marker")
        self.assertEqual(c.card.reads[before:],[])
        self.tap_row(0);self.assertEqual(self.markers(),(98,30))
        self.tap_row(1);self.assertEqual(self.markers(),(31,71))
        self.assertEqual(c.card.writes,[])

    def test_shared_channel_does_not_name_a_single_row(self):
        c=self.c
        self.cc(self.ch,22,31);self.cc(self.ch,23,71)
        channels=list(c.rhythm.channels);channels[0]=channels[1]
        c.rhythm.channels=tuple(channels)
        self.tap_row(1)  # fresh settings confirm the ambiguous channel assignment
        self.assertEqual(c.fm1_value("direct_channel1"),c.fm1_value("direct_channel2"))
        old=self.markers();before=len(c.card.reads)
        self.cc(self.ch,22,99);self.cc(self.ch,23,12)
        self.assertEqual(self.markers(),old)
        self.assertEqual(c.card.reads[before:],[])
        self.assertEqual(c.card.writes,[])

    def test_trim_before_new_project_map_does_not_restore_old_markers(self):
        c=self.c
        self.cc(self.ch,22,31);self.cc(self.ch,23,71)
        c.card.projects[6]=("B",project("B",[0]*8,starts=[7,12]))
        c.to_bridge("rhythm",[0xcf,6]);c.pump(100)
        self.assertEqual(c.fm1_value("direct_view"),2)
        self.assertEqual(c.fm1_value("have_map"),0)
        self.cc(self.ch,22,99);self.cc(self.ch,23,99)
        self.assertEqual(c.fm1_value("direct_view"),2)
        self.tap_row(1)
        self.assertEqual(c.fm1_value("direct_view"),1)
        self.assertEqual(c.fm1_value("direct_title"),title_hash("Kick.wav"))
        self.assertEqual(self.markers(),(12,0))
        self.assertEqual(c.card.writes,[])
