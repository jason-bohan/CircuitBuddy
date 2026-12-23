"""The standalone library must not turn inaudible-to-output tones into aliases."""
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import CB_FILES, CB_WAVE  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubPreviewAntialias(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        original = shutil.copytree
        firmware = Path(__file__).resolve().parents[2] / "firmware"

        def with_probe(src, dst, *args, **kwargs):
            result = original(src, dst, *args, **kwargs)
            if Path(src).resolve() == firmware:
                app = Path(dst) / "app.c"
                source = app.read_text()
                needle = 'else if(!strcmp(what,"direct_job"))*got=direct.job;'
                assert source.count(needle) == 1
                app.write_text(source.replace(needle, needle + '''
    else if(!strcmp(what,"preview_frames"))*got=cb_preview_frames;
    else if(!strcmp(what,"preview_rate"))*got=cb_preview_rate;
    else if(!strcmp(what,"loaded_rate"))*got=cb_rate;
    else if(!strcmp(what,"audition_hash")){
        unsigned preview=cb_page==CB_FILES,count=preview?cb_preview_frames:cb_count;
        const int16_t *pcm=cb_samples[preview?1-cb_bank:cb_bank];
        unsigned hash=0;for(unsigned i=0;i<count;i++)hash=31u*hash+(uint16_t)pcm[i];
        *got=hash&0x7fffffffu;
    }
    else if(!strcmp(what,"audition_min") || !strcmp(what,"audition_max")){
        unsigned preview=cb_page==CB_FILES,count=preview?cb_preview_frames:cb_count;
        const int16_t *pcm=cb_samples[preview?1-cb_bank:cb_bank];
        int value=pcm[0];
        for(unsigned i=1;i<count;i++)
            if((!strcmp(what,"audition_min") && pcm[i]<value) ||
                (!strcmp(what,"audition_max") && pcm[i]>value))value=pcm[i];
        *got=value;
    }
    else if(!strcmp(what,"audition_power")){
        unsigned preview=cb_page==CB_FILES, count=preview?cb_preview_frames:cb_count;
        const int16_t *pcm=cb_samples[preview?1-cb_bank:cb_bank];
        uint64_t sum=0;
        for(unsigned i=64;i+64<count;i++){
            int32_t v=pcm[i];sum+=(uint64_t)(v*v);
        }
        *got=count>128?(uint32_t)(sum/(count-128)):0;
    }'''))
            return result

        with patch("shutil.copytree", side_effect=with_probe):
            cls.host = build_serve_host(cls.folder.name, hub=True)

    def render(self, pcm, rate, preview):
        card={"name":"Disposable tones","slots":[0]*8,
              "samples":[{"id":0,"name":"Tone.wav","pcm":pcm,"rate":rate}]}
        c=Chain(self.host,{},card=card,hub=True)
        self.addCleanup(c.close)
        c.fm1_tap("EDIT");c.pump(500)
        c.fm1_tap("SEL");c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES)
        c.fm1_tap("PLAY" if preview else "SEL");c.pump(1500)
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES if preview else CB_WAVE,c.hub_log_text(30))
        target=min(rate,12000 if preview else 24000)
        self.assertEqual(c.fm1_value("preview_frames" if preview else "cb_count"),(len(pcm)*target+rate//2)//rate)
        self.assertEqual(c.fm1_value("preview_rate" if preview else "loaded_rate"),target)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes,[])
        return c

    def measure(self,hz,rate,preview):
        pcm=[round(12000*math.sin(2*math.pi*hz*i/rate)) for i in range(rate//10)]
        c=self.render(pcm,rate,preview)
        return c.fm1_value("audition_power")

    def test_downsample_rejects_alias_and_keeps_passband(self):
        for rate,preview,low_hz,high in (
                (48000,True,1000,15000),(48000,False,1000,18000),
                (44100,True,3000,7500),(44100,False,6000,13500)):
            with self.subTest(rate=rate,preview=preview):
                low=self.measure(low_hz,rate,preview)
                alias=self.measure(high,rate,preview)
                self.assertGreater(low,50000000,"retain most of the passband tone")
                self.assertLess(alias,low*0.004,f"alias power {alias}, passband power {low} (-24 dB required)")
                print(f"rate={rate} preview={preview}: passband power={low} alias power={alias}")

    def test_short_odd_length_and_identity_keep_dc_and_frame_count(self):
        for rate,preview,count in ((48000,True,33),(44100,False,7),
                                   (12000,True,600),(22050,False,600)):
            with self.subTest(rate=rate,preview=preview,count=count):
                c=self.render([12345]*count,rate,preview)
                self.assertEqual(c.fm1_value("audition_min"),12345)
                self.assertEqual(c.fm1_value("audition_max"),12345)

    def test_no_downsampling_is_bit_exact(self):
        pcm=[((i*329+71)%65536)-32768 for i in range(600)]
        expected=0
        for v in pcm:
            expected=(31*expected+(v&65535))&0x7fffffff
        for rate,preview in ((12000,True),(22050,False)):
            with self.subTest(rate=rate,preview=preview):
                c=self.render(pcm,rate,preview)
                self.assertEqual(c.fm1_value("audition_hash"),expected)


if __name__=="__main__":
    unittest.main()
