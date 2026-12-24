"""The compiled FM-1 Overview and region copy over a simulated Rhythm card (#813)."""
import array
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, grid_kit_beacons
from hub_walkthrough import CB_FILES, CB_PACKS, CB_RESAMPLE, CB_SYNTH, CB_WAVE
from rhythm_card import FILE, wav

try:
    import unicorn
except ImportError:
    unicorn = None

CB_OVERVIEW = 7
# 10 source frames per selection tick; the non-zero ramp makes both ends observable.
PCM = [n * 12 - 9000 for n in range(1270)]
CARD = {"name": "Disposable regions", "slots": [0] * 8,
        "samples": [{"id": 0, "name": "Region.wav", "pcm": PCM, "rate": 22050}]}


@unittest.skipIf(unicorn is None, "unicorn is not installed")
class HubRegionCopy(unittest.TestCase):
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
    else if(!strcmp(what,"lib_page_leased"))*got=lib_page!=HP_NONE;
    else if(!strcmp(what,"region_first"))*got=cb_region_in;
    else if(!strcmp(what,"region_last"))*got=cb_region_out;
    else if(!strcmp(what,"region_take_first"))*got=cb_take_count?*track_at(track_focus,0):0;
    else if(!strcmp(what,"region_take_last"))*got=cb_take_count?*track_at(track_focus,cb_take_count-1):0;
    else if(!strcmp(what,"region_wave_first"))*got=cb_pending_peaks[0];
    else if(!strcmp(what,"region_sample_hash")){
        unsigned hash=0;for(unsigned i=0;i<cb_count;i++)hash=31u*hash+(uint16_t)cb_samples[cb_bank][i];
        *got=hash&0x7fffffffu;
    }
    /* Test fixture only: occupy all but one free page, so the reader can
       lease its state but cannot replace a take with a bigger one. */
    else if(!strcmp(what,"region_fill_pool")){
        unsigned n=0;uint16_t last=HP_NONE,p;
        while((p=hp_lease())!=HP_NONE){last=p;n++;}
        if(last!=HP_NONE)hp_give(last);
        *got=n;
    }
    else if(!strcmp(what,"region_take_hash")){
        unsigned hash=0;for(unsigned i=0;i<cb_take_count;i++)hash=31u*hash+(uint16_t)*track_at(track_focus,i);
        *got=hash&0x7fffffffu;
    }'''))
            return result

        with patch("shutil.copytree", side_effect=with_probe):
            cls.host = build_serve_host(cls.folder.name, hub=True)

    def resample(self, card=CARD, load=False):
        c = Chain(self.host, {}, card=card, hub=True)
        self.addCleanup(c.close)
        if load:
            c.fm1_tap("EDIT");c.pump(500)
            c.fm1_tap("SEL");c.pump(500)
            c.fm1_tap("SEL");c.pump(600)
            self.assertEqual(c.fm1_value("cb_page"),CB_WAVE)
            self.assertEqual(c.fm1_value("cb_count"),len(PCM))
        c.fm1_tap("HOME")
        c.fm1_turn("SELECT", 2); c.pump(100); c.fm1_tap("SEL")
        self.assertEqual(c.fm1_value("cb_page"), CB_RESAMPLE, c.hub_log_text(30))
        c.fm1_tap("REC")
        c.fm1_key(7, 100); c.pump(150); c.fm1_key(7, 0)
        c.fm1_tap("REC")
        self.assertGreater(c.fm1_value("cb_take_count"), 100)
        return c

    def overview(self, c):
        c.fm1_tap("EDIT"); c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"), CB_PACKS)
        c.fm1_tap("SEL"); c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"), CB_FILES)
        c.fm1_tap("SEL"); c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"), CB_OVERVIEW, c.hub_log_text(30))
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("lib_page_leased"), 1)  # fingerprint only; file session closed

    def select(self, c):
        c.fm1_turn("K1", 32); c.pump(50)
        c.fm1_turn("K2", -63); c.pump(50)
        self.assertEqual((c.fm1_value("region_first"), c.fm1_value("region_last")), (32,64))

    @staticmethod
    def pcm_hash(samples):
        total=0
        for sample in samples:
            total=(31*total+(sample&65535))&0xffffffff
        return total&0x7fffffff

    def take(self, c):
        return tuple(c.fm1_value(x) for x in ("cb_take_count","region_take_hash","region_take_first","region_take_last"))

    def test_overview_preserves_take_and_copy_matches_the_chosen_source_interval(self):
        c = self.resample(load=True)
        old = self.take(c)
        loaded=c.fm1_value("region_sample_hash")
        self.assertEqual(loaded,self.pcm_hash(PCM))
        self.overview(c)
        self.assertEqual(self.take(c), old)
        self.assertEqual(c.fm1_value("cb_count"),len(PCM))
        self.assertEqual(c.fm1_value("region_sample_hash"),loaded)
        self.assertEqual(c.fm1_value("region_wave_first"), ((PCM[0]+32768)*127+32767)//65535)
        self.select(c)
        c.fm1_tap("SEL"); c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"), CB_RESAMPLE, c.hub_log_text(30))
        frames,checksum,first,last = self.take(c)
        self.assertEqual((frames,first,last), (320,PCM[320],PCM[639]))
        self.assertEqual(checksum,self.pcm_hash(PCM[320:640]))
        self.assertNotEqual(checksum, old[1])
        self.assertEqual(c.fm1_value("cb_count"),len(PCM))
        self.assertEqual(c.fm1_value("region_sample_hash"),loaded)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        self.assertEqual(c.card.writes, [])
        sound=Path(c.out_dir.name)/"region-play.wav"
        c.fm1_cmd("wav "+str(sound),lambda t:t.startswith("ok"))
        c.fm1_tap("PLAY");c.pump(100)
        c.fm1_cmd("wavstop",lambda t:t.startswith("ok"))
        with wave.open(str(sound),"rb") as wav:
            audio=array.array("h",wav.readframes(wav.getnframes()))
        self.assertGreater(max(map(abs,audio)),100,"copied take must sound through the actual FM-1 renderer")

    def test_copy_upsamples_and_downsamples_without_reading_outside_region(self):
        for rate, frames, first, last in ((11025,640,PCM[320],PCM[639]),
                                          (44100,160,(PCM[320]+PCM[321])//2,(PCM[638]+PCM[639])//2)):
            with self.subTest(rate=rate):
                card=dict(CARD,samples=[dict(CARD["samples"][0],rate=rate)])
                c=self.resample(card);self.overview(c);self.select(c)
                c.fm1_tap("SEL");c.pump(600)
                self.assertEqual(c.fm1_value("cb_page"),CB_RESAMPLE,c.hub_log_text(30))
                got,checksum,start,end=self.take(c)
                self.assertEqual((got,start,end),(frames,first,last))
                selected=PCM[320:640]
                expected=[v for v in selected for _ in range(2)] if rate==11025 else [int((a+b)/2) for a,b in zip(selected[::2],selected[1::2])]
                self.assertEqual(checksum,self.pcm_hash(expected))
                self.assertEqual(c.card.writes,[])

    def test_oversized_and_pool_full_copies_keep_existing_take(self):
        long_pcm=[11000]*32769
        for count, exhaust in ((32769,False),(20000,True)):
            with self.subTest(count=count,exhaust=exhaust):
                card=dict(CARD,samples=[dict(CARD["samples"][0],pcm=long_pcm[:count])])
                c=self.resample(card);old=self.take(c);self.overview(c)
                if exhaust:
                    self.assertGreater(c.fm1_value("region_fill_pool"),0)
                c.fm1_tap("SEL");c.pump(1500)
                self.assertEqual(c.fm1_value("cb_page"),CB_OVERVIEW,c.hub_log_text(30))
                self.assertEqual(self.take(c),old)
                self.assertFalse(c.card.session)
                self.assertEqual(c.fm1_value("lib_page_leased"),1)
                self.assertEqual(c.card.writes,[])

    def test_exact_sampler_capacity_is_not_refused_or_shortened(self):
        pcm=[12000 if i&1 else -12000 for i in range(32768)]
        card=dict(CARD,samples=[dict(CARD["samples"][0],pcm=pcm)])
        c=self.resample(card);self.overview(c)
        c.fm1_tap("SEL");c.pump(1500)
        self.assertEqual(c.fm1_value("cb_page"),CB_RESAMPLE,c.hub_log_text(30))
        self.assertEqual(self.take(c),(32768,self.pcm_hash(pcm),-12000,12000))
        self.assertEqual(c.card.writes,[])

    def test_crc_and_interruption_do_not_publish_a_partial_take(self):
        c=self.resample();old=self.take(c);self.overview(c);self.select(c)
        c.card.bad_crc.add((5,7,0))
        c.fm1_tap("SEL");c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"),CB_OVERVIEW,c.hub_log_text(30))
        self.assertEqual(self.take(c),old)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("lib_page_leased"),1)
        c.card.bad_crc.clear()
        removed=c.card.samples.pop(0)
        c.fm1_tap("SEL");c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"),CB_OVERVIEW)
        self.assertEqual(self.take(c),old)
        self.assertEqual(c.fm1_value("lib_page_leased"),1)
        c.card.samples[0]=removed
        answer=c.card.answer;held=[]
        def pause(msg):
            replies=answer(msg)
            if msg[:8]==[0xf0,*FILE,1] and msg[16:19]==[5,7,0]:
                self.assertGreater(len(replies),2)
                held.extend(replies[2:]);c.card.answer=answer;return replies[:2]
            return replies
        c.card.answer=pause
        c.fm1_tap("SEL");c.pump(100)
        self.assertTrue(held,c.hub_log_text(30))
        self.assertEqual(c.fm1_value("lib_page_leased"),1)
        c.fm1_tap("HOME");c.pump(100)
        self.assertEqual(c.fm1_value("cb_page"),CB_SYNTH)
        self.assertEqual(c.fm1_value("lib_page_leased"),0)
        c._hub_in(held[0]);c._hub_in(held[-1]);c.pump(100)
        self.assertEqual(self.take(c),old)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes,[])

    def test_playing_refuses_region_copy_without_a_file_session(self):
        c=self.resample();old=self.take(c);self.overview(c);self.select(c)
        c.to_bridge("rhythm",[0xfa]);c.pump(100)
        start=len(c.card.reads)
        c.fm1_tap("SEL");c.pump(500)
        self.assertEqual(c.fm1_value("cb_page"),CB_OVERVIEW)
        self.assertEqual(len(c.card.reads),start)
        self.assertEqual(self.take(c),old)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes,[])

    def test_replaced_same_name_and_size_cannot_copy_unpreviewed_audio(self):
        c=self.resample();old=self.take(c);self.overview(c);self.select(c)
        name,original=c.card.samples[0]
        # Reverse samples within each displayed min/max bin: identical
        # name, file length, frame count AND waveform peaks, different audio.
        bins=[PCM[i*len(PCM)//100:(i+1)*len(PCM)//100] for i in range(100)]
        changed=[sample for region in bins for sample in reversed(region)]
        replacement=wav(changed,22050)
        self.assertEqual(len(original),len(replacement))
        self.assertNotEqual(original,replacement)
        self.assertEqual([(min(b),max(b)) for b in bins],
                         [(min(changed[i*len(PCM)//100:(i+1)*len(PCM)//100]),
                           max(changed[i*len(PCM)//100:(i+1)*len(PCM)//100])) for i in range(100)])
        c.card.samples[0]=(name,replacement)
        c.fm1_tap("SEL");c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"),CB_OVERVIEW,c.hub_log_text(30))
        self.assertEqual(self.take(c),old)
        self.assertFalse(c.card.session)
        self.assertEqual(c.card.writes,[])
        self.assertEqual(c.fm1_value("lib_page_leased"),1)
        # Reopening the replacement is explicit; then its distinct audio can be copied.
        c.fm1_tap("SEQ");c.pump(500)
        self.assertEqual(c.fm1_value("lib_page_leased"),0)
        self.assertEqual(c.fm1_value("cb_page"),CB_FILES)
        c.fm1_tap("SEL");c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"),CB_OVERVIEW)
        self.select(c);c.fm1_tap("SEL");c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"),CB_RESAMPLE)
        self.assertEqual(self.take(c),(320,self.pcm_hash(changed[320:640]),changed[320],changed[639]))
        self.assertEqual(c.fm1_value("lib_page_leased"),0)

    def test_external_start_before_copy_open_ack_preserves_take(self):
        c = self.resample()
        old = self.take(c)
        self.overview(c); self.select(c)
        answer = c.card.answer
        held = []
        prefix = [0xf0, *FILE]

        def delay(msg):
            replies = answer(msg)
            if msg[:8] == prefix + [64] and not held:
                held.extend(replies or [])
                return []
            return replies

        c.card.answer = delay
        c.fm1_tap("SEL"); c.pump(100)
        self.assertTrue(held)
        self.assertTrue(c.card.session)
        c.card.answer = answer
        start = len(c.hub_log)
        c._hub_in([0xfa])
        for packet in held:
            c._hub_in(packet)
        c.pump(150)
        sent = [m for _, way, m in c.hub_log[start:] if way == "F->R"]
        self.assertFalse(any(m[:8] == prefix + [1] for m in sent), sent)
        self.assertEqual(sent.count(prefix + [65, 247]), 1)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("cb_page"), CB_OVERVIEW)
        self.assertEqual(self.take(c), old)
        self.assertEqual(c.fm1_value("lib_page_leased"), 1)
        c._hub_in([0xfc]); c.pump(350)
        c._hub_in([0xf8]); c.pump(20)
        c.fm1_tap("SEL"); c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"), CB_RESAMPLE)
        self.assertEqual(self.take(c), (320, self.pcm_hash(PCM[320:640]), PCM[320], PCM[639]))
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        self.assertEqual(c.card.writes, [])

    def test_start_stop_before_old_copy_footer_never_publishes_take(self):
        self.guard_copy_footer(False)

    def test_actual_kit_playing_edge_retires_copy_footer(self):
        self.guard_copy_footer(True)

    def guard_copy_footer(self, kit):
        c = self.resample()
        old = self.take(c)
        self.overview(c); self.select(c)
        answer = c.card.answer
        held = []
        prefix = [0xf0, *FILE]

        def delay(msg):
            replies = answer(msg)
            if msg[:8] == prefix + [1] and msg[16:19] == [5, 7, 0]:
                held.extend(r for r in replies or [] if r[:8] == prefix + [3])
                return [r for r in replies or [] if r[:8] != prefix + [3]]
            return replies

        c.card.answer = delay
        c.fm1_tap("SEL"); c.pump(100)
        self.assertTrue(held)
        c.card.answer = answer
        if kit:
            for msg in grid_kit_beacons():c._hub_in(msg)
        else:
            c._hub_in([0xfa]); c._hub_in([0xfc])
        for packet in held:
            c._hub_in(packet)
        c.pump(350)
        self.assertEqual(self.take(c), old)
        self.assertEqual(c.fm1_value("cb_page"), CB_OVERVIEW)
        self.assertFalse(c.card.session)
        self.assertEqual(c.fm1_value("lib_page_leased"), 1)
        if not kit:c._hub_in([0xf8]); c.pump(20)
        c.fm1_tap("SEL"); c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"), CB_RESAMPLE)
        self.assertEqual(self.take(c), (320, self.pcm_hash(PCM[320:640]), PCM[320], PCM[639]))
        self.assertEqual(c.fm1_value("lib_page_leased"), 0)
        self.assertEqual(c.card.writes, [])

    def test_start_mid_copy_preserves_take_and_stop_allows_confirmed_retry(self):
        c=self.resample();old=self.take(c);self.overview(c);self.select(c)
        answer=c.card.answer;held=[]
        def pause(msg):
            replies=answer(msg)
            if msg[:8]==[0xf0,*FILE,1] and msg[16:19]==[5,7,0]:
                self.assertGreater(len(replies),2)
                held.extend(replies[2:]);c.card.answer=answer;return replies[:2]
            return replies
        c.card.answer=pause
        c.fm1_tap("SEL");c.pump(100)
        self.assertTrue(held)
        c.to_bridge("rhythm",[0xfa]);c.pump(150)
        self.assertEqual(c.fm1_value("cb_page"),CB_OVERVIEW,c.hub_log_text(30))
        self.assertEqual(self.take(c),old)
        self.assertFalse(c.card.session)
        c._hub_in(held[0]);c._hub_in(held[-1]);c.pump(150)
        self.assertEqual(self.take(c),old)
        c.to_bridge("rhythm",[0xfc]);c.pump(350)
        c.fm1_tap("SEL");c.pump(600)
        self.assertEqual(c.fm1_value("cb_page"),CB_RESAMPLE,c.hub_log_text(30))
        self.assertEqual(self.take(c),(320,self.pcm_hash(PCM[320:640]),PCM[320],PCM[639]))
        self.assertEqual(c.fm1_value("lib_page_leased"),0)
        self.assertEqual(c.card.writes,[])
