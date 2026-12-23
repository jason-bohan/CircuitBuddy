"""Actual FM-1 + shipped Buddy Grid on the no-bridge test hub (#808)."""
import math
import struct
import wave
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host  # noqa: E402
from hub_walkthrough import CARD  # noqa: E402
from test_roll_browse_chain import pad  # noqa: E402


class HubWtsScanLock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def rig(self, samples=None):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        if samples:
            c.card.samples.update(samples)
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf,5])
        c.pump(100)
        c.rhythm_tap(8);c.rhythm_tap(1);c.pump(3000)
        c.rhythm_tap(9);c.pump(300)
        return c

    @staticmethod
    def fixture(notes, generation=1):
        """v2 optional Scan flag; only Track 2 Verse has notes."""
        body=bytearray(b"CBP1"+bytes([2,4])+struct.pack("<H",generation))
        for record in range(14):
            body+=struct.pack("<BH",16 if record==0 else 1,len(notes) if record==0 else 0)
            if record==0:
                body+=b"".join(bytes(n) for n in notes)
        wave=(b"WAVEfmt "+struct.pack("<IHHIIHH",16,1,1,48000,96000,2,16)
              +b"cbpt"+struct.pack("<I",len(body))+body+bytes(len(body)&1)
              +b"data"+struct.pack("<I",4800)+bytes(4800))
        return b"RIFF"+struct.pack("<I",len(wave))+wave

    @staticmethod
    def press(c, pitch, step=0):
        c.rhythm_pad(pad(60,step,pitch))
        c.pump(450)

    @staticmethod
    def release(c, pitch, step=0):
        c.rhythm_pad(pad(60,step,pitch),0)
        c.pump(150)

    def test_wts_scan_lock_is_not_just_a_transient_lcd_value(self):
        c=self.rig()
        for pitch in (60,62):
            p=pad(60,0,pitch)
            c.rhythm_pad(p);c.pump(60);c.rhythm_pad(p,0);c.pump(150)
        self.assertEqual(c.fm1_value("hub_part_notes"),2)
        self.assertEqual(c.fm1_value("cb_page"),10)
        base=c.fm1_value("cb_scan")
        self.press(c,60)
        self.assertEqual(c.fm1_value("cb_roll_held"),1)
        since=len(c.fm1_out)
        c.fm1_turn("K3",5);c.pump(150)
        self.assertFalse(any(f[:5]==[240,125,67,66,85] for f in c.fm1_out[since:]),"the hub must handle the lock locally")
        self.assertEqual(c.fm1_value("cb_detail_scan"),base+6)
        self.release(c,60)
        self.press(c,62)
        self.assertEqual(c.fm1_value("cb_detail_scan"),0,"sibling inherits base")
        self.release(c,62)
        self.press(c,60)
        self.assertEqual(c.fm1_value("cb_detail_scan"),base+6,"re-hold must show the stored lock")
        self.assertEqual(c.fm1_value("cb_scan"),base)
        self.assertEqual(c.card.writes,[])
        self.release(c,60)
        self.assertEqual(c.fm1_value("hub_part_scan_60"),base+6)
        self.assertEqual(c.fm1_value("hub_part_scan_62"),0)
        c.rhythm_start();c.pump(60)
        self.assertGreaterEqual(c.fm1_value("hub_part_plays"),2)
        self.assertEqual(c.fm1_value("wts_voice_scan_60"),base+6)
        self.assertEqual(c.fm1_value("wts_voice_scan_62"),0)
        c.rhythm_stop();c.pump(250)
        c.fm1_tap("SAVE");c.pump(4000)
        self.assertEqual(len(c.card.written),1,c.hub_log_text())
        slot,name,valid=c.card.written[0]
        self.assertTrue(valid)
        saved=c.card.samples[slot][1]
        self.assertEqual(saved[44:49],b"CBP1\x02")
        self.assertTrue(saved[49]&4)
        self.assertEqual(struct.unpack_from("<BH",saved,52),(1,2))
        self.assertEqual(saved[55:65],bytes((0,60,96,5,base+6,0,62,96,5,0)))
        again=self.rig(c.card.samples)
        self.assertEqual(again.fm1_value("hub_part_scan_60"),base+6)
        self.assertEqual(again.fm1_value("hub_part_scan_62"),0)
        self.press(again,60)
        self.assertEqual(again.fm1_value("cb_detail_scan"),base+6)
        before=again.rhythm.restarts
        again.fm1_tap("SEL");again.pump(150)
        self.assertEqual(again.fm1_value("cb_detail_scan"),0)
        self.assertEqual(again.rhythm.restarts,before)
        self.release(again,60)
        self.assertEqual(again.fm1_value("hub_part_notes"),2)
        self.assertEqual(again.fm1_value("hub_part_scan_60"),0)
        self.assertEqual(again.card.writes,[])
        again.fm1_tap("SAVE");again.pump(4000)
        self.assertEqual(len(again.card.written),1)
        new_slot=again.card.written[0][0]
        self.assertFalse(again.card.samples[new_slot][1][49]&4,
                         "when no locks remain, old v2 four-byte records are saved")
        self.assertEqual(again.card.samples[slot][1],saved)

    def test_compiled_audio_lock_changes_the_rendered_shape(self):
        c=self.rig()
        p=pad(60,0,60);c.rhythm_pad(p);c.pump(60);c.rhythm_pad(p,0);c.pump(150)
        self.press(c,60)
        base=c.fm1_value("cb_scan")
        c.fm1_turn("K1",19);c.pump(100)
        c.fm1_turn("K3",127-base);c.pump(150)
        self.assertEqual(c.fm1_value("cb_detail_scan"),128)
        self.release(c,60)
        def spectrum(name):
            path=Path(self.folder.name)/name
            c.fm1_cmd("wav "+str(path),lambda t:t.startswith("ok"))
            c.rhythm_start();c.pump(350);c.rhythm_stop()
            c.fm1_cmd("wavstop",lambda t:t.startswith("ok"))
            c.pump(500)
            cat=wave.open(str(path),"rb")
            with cat:
                rate=cat.getframerate();ch=cat.getnchannels()
                assert cat.getsampwidth()==2
                data=struct.unpack("<"+"h"*(cat.getnframes()*ch),cat.readframes(cat.getnframes()))
            sample=data[int(.08*rate)*ch:int(.28*rate)*ch:ch]
            self.assertGreater(max(abs(x) for x in sample),50,"actual compiled output is audible")
            n=len(sample)
            weights=[.5-.5*math.cos(2*math.pi*j/(n-1)) for j in range(n)]
            def harmonic(h):
                phase=2*math.pi*261.625565*h/rate
                return math.hypot(sum(x*w*math.cos(j*phase) for j,(x,w) in enumerate(zip(sample,weights))),
                                  sum(x*w*math.sin(j*phase) for j,(x,w) in enumerate(zip(sample,weights))))
            hs=[harmonic(h) for h in range(1,8)]
            return [v/max(hs) for v in hs]
        locked=spectrum("locked.wav")
        self.assertEqual(c.fm1_value("wts_voice_scan_60"),128)
        self.press(c,60);c.fm1_tap("SEL");c.pump(150);self.release(c,60)
        unlocked=spectrum("unlocked.wav")
        self.assertEqual(c.fm1_value("wts_voice_scan_60"),0)
        self.assertGreater(max(abs(a-b) for a,b in zip(locked,unlocked)),.08,(locked,unlocked))
        self.assertEqual(c.fm1_value("cb_scan"),base)
        self.assertEqual(c.card.writes,[])

    def test_held_scan_stays_with_absolute_note_across_playback_bar(self):
        c=self.rig({2:("02_CB Parts 06-0001.wav",self.fixture([
            (0,60,96,5,6),(16,60,96,5,100)]))})
        self.assertEqual(c.fm1_value("hub_part_view_bar"),0)
        c.rhythm_start();c.pump(80)
        self.press(c,60)
        self.assertEqual(c.fm1_value("cb_detail_scan"),6)
        c.pump(2000)
        self.assertGreaterEqual(c.fm1_value("hub_part_view_bar"),1)
        c.fm1_turn("K3",5);c.pump(150)
        self.assertEqual(c.fm1_value("cb_detail_scan"),11)
        c.fm1_turn("K1",2);c.pump(150)
        c.fm1_turn("K2",3);c.pump(150)
        self.release(c,60)
        c.rhythm_stop();c.pump(300)
        self.assertEqual(c.card.writes,[])
        c.fm1_tap("SAVE");c.pump(4000)
        self.assertEqual(len(c.card.written),1,c.hub_log_text())
        data=c.card.samples[c.card.written[0][0]][1]
        self.assertEqual(data[55:65],bytes((0,60,99,7,11,16,60,96,5,100)))

    def test_two_wts_slots_keep_the_same_pitch_locks_independent(self):
        c=self.rig()
        c.rhythm_pad(pad(60,0,60));c.pump(60)
        self.release(c,60)
        self.press(c,60)
        c.fm1_turn("K3",5);c.pump(150);self.release(c,60)
        primary=c.fm1_value("hub_part_scan_60")
        c.rhythm_tap(8);c.rhythm_tap(2);c.pump(200)
        self.assertEqual(c.fm1_value("slot_kind"),2)
        c.fm1_tap("SEL");c.pump(300);c.rhythm_tap(9);c.pump(300)
        self.assertEqual(c.fm1_value("hub_focus"),2)
        c.rhythm_pad(pad(60,0,60));c.pump(60);self.release(c,60)
        self.press(c,60)
        c.fm1_turn("K3",12);c.pump(150);self.release(c,60)
        other=c.fm1_value("hub_part_scan_60")
        self.assertNotEqual(primary,other)
        c.rhythm_tap(8);c.rhythm_tap(1);c.pump(200);c.rhythm_tap(9);c.pump(200)
        self.assertEqual(c.fm1_value("hub_focus"),1)
        self.press(c,60)
        self.assertEqual(c.fm1_value("cb_detail_scan"),primary)
        self.release(c,60)
        c.fm1_tap("SAVE");c.pump(4000)
        data=c.card.samples[c.card.written[0][0]][1]
        self.assertEqual(data[55:60],bytes((0,60,96,5,primary)))
        self.assertEqual(data[63:68],bytes((0,60,96,5,other)))

    def test_invalid_scan_backup_with_valid_crc_keeps_previous_generation(self):
        older=("02_CB Parts 06-0001.wav",self.fixture([(0,60,96,5,128)]))
        newer=("03_CB Parts 06-0002.wav",self.fixture([(0,60,96,5,129)],2))
        c=self.rig({2:older,3:newer})
        self.assertEqual(c.fm1_value("hub_part_notes"),1)
        self.assertEqual(c.fm1_value("hub_part_scan_60"),128)
        self.press(c,60)
        self.assertEqual(c.fm1_value("cb_page"),10,c.hub_log_text())
        self.assertEqual(c.fm1_value("cb_roll_held"),1,c.hub_log_text())
        c.fm1_turn("K3",-1);c.pump(150)
        self.assertEqual(c.fm1_value("cb_detail_scan"),127)
        self.release(c,60)
        c.fm1_tap("SAVE");c.pump(4000)
        self.assertEqual(c.card.written,[(3,"03_CB Parts 06-0003.wav",True)])
        self.assertEqual(c.card.samples[2],older,"preserve the only readable generation")
        loaded=self.rig(c.card.samples)
        self.assertEqual(loaded.fm1_value("hub_part_scan_60"),127)

    def test_384_notes_preserve_a_moved_lock_and_fill_copy(self):
        # Full six-page part: deletion of the first note moves the final
        # note into its position, crossing note pages. Its lock must move too.
        notes=[(step,pitch,96,5,128 if step==95 and pitch==63 else 0)
               for step in range(96) for pitch in (60,61,62,63)]
        c=self.rig({2:("02_CB Parts 06-0001.wav",self.fixture(notes))})
        self.assertEqual(c.fm1_value("hub_part_notes"),384)
        p=pad(60,0,60);c.rhythm_pad(p);c.pump(60);c.rhythm_pad(p,0);c.pump(200)
        self.assertEqual(c.fm1_value("hub_part_notes"),383)
        c.rhythm_start();c.pump(200)
        c.rhythm_press(13);c.pump(100);c.rhythm_pad(1);c.pump(80)
        c.rhythm_pad(1,0);c.rhythm_press(13,False);c.pump(2300)
        self.assertEqual(c.fm1_value("hub_part_section"),2)
        c.rhythm_stop();c.pump(300)
        c.fm1_tap("SAVE");c.pump(8000)
        self.assertEqual(len(c.card.written),1,c.hub_log_text())
        data=c.card.samples[c.card.written[0][0]][1]
        self.assertEqual(data[49]&5,5)
        offset=52
        for record in range(14):
            bars,count=struct.unpack_from("<BH",data,offset);offset+=3
            rows=[tuple(data[i:i+5]) for i in range(offset,offset+5*count,5)]
            offset+=5*count
            if record in (0,7):
                self.assertEqual(count,383)
                self.assertIn((95,63,96,5,128),rows)
                self.assertNotIn((0,60,96,5,0),rows)
                self.assertEqual(sum(n[-1]!=0 for n in rows),1)
            else:self.assertEqual(count,0)

if __name__ == "__main__":
    unittest.main()
