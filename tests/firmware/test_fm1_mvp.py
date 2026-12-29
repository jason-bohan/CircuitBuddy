"""Run with the native host simulator built using build.py firmware --host."""
import array
from pathlib import Path
import math
import subprocess
import tempfile
import unittest
import wave

HOST = Path(__file__).resolve().parents[2] / "firmware/build/host/circuitbuddy_host"


def packet(command, token, sequence, data):
    return "sysex " + bytes([240, 125, 67, 66, command, token, 0,
                             sequence & 127, sequence >> 7, *data, 247]).hex(" ")


@unittest.skipUnless(HOST.is_file(), "build the CircuitBuddy host simulator first")
class NativePerformance(unittest.TestCase):
    def test_panel_system_layout(self):
        from PIL import Image
        import os
        import shutil
        def sysex(*body):return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
        names=["00_KICK","01_SNARE","10_LO-FI TOM MID","HAT CL","HAT OP","CLAP","RIM","CRASH"]
        peaks=[]
        for x in range(100):
            a=int(55*math.exp(-x/29)*(0.85+0.15*math.cos(x)))
            peaks.extend([63-a,64+a])
        kit=[59,2]
        for name in names:kit.extend([len(name),*name.encode()])
        edit=[52,2,10,0,127,len(names[2]),*names[2].encode(),*peaks,1]
        frames=10452  # 474 ms at 22.05 kHz
        def pcm_packets(token):
            result=[]
            for start in range(0,frames,160):
                block=[]
                for i in range(start,min(start+160,frames)):
                    n=int(24000*math.exp(-5*i/frames)*math.cos(i*0.12))&65535
                    block.extend([n&127,(n>>7)&127,n>>14])
                result.append(packet(34,token,start//160+1,block))
            return result+[packet(35,token,len(result)+1,[])]
        header=[frames&127,frames>>7,0,34,44,1,*peaks]
        script=["wait 120",sysex(5,1,1),sysex(*kit),sysex(*edit),"wait 60","shot loading.png",
                packet(33,1,0,header),*pcm_packets(1),"spin K2 -18","key 7 down","wait 70","shot trim.png","tap SEL","spin K1 19",
                "spin K2 -38","wait 50","shot loop.png","tap SAVE","spin SELECT -1","wait 50",
                "shot save.png","key 7 up","tap SEQ",sysex(*kit),sysex(61,2,1,0),"wait 50","shot kit.png",
                "tap EDIT",packet(32,2,0,[1,*b"Lo-Fi Kit"]),packet(35,2,1,[]),"tap SEL"]
        for i,name in enumerate(names[:5]):script.append(packet(32,3,i,[i,*name.encode()]))
        script += [packet(35,3,5,[]),"spin SELECT 2","tap PLAY",packet(33,4,0,header),*pcm_packets(4),"wait 120","shot files.png",
                   sysex(67,2,4),"wait 50","shot engines.png",sysex(74,3,4),sysex(65,3,4),"tap SEL","tap ARP","spin SELECT 1","tap ARP",
                   "wait 50","shot bass.png",sysex(65,1,2),"tap HOME","spin K2 16","wait 50","shot wts.png",
                   sysex(57,4,0,2,0,0,9,0,0,1,*([0]*32)),
                   sysex(64,1,0,1,127,0,0,0,60,0,36,1,64,0,18,1,62,24,12,1,57,36,24,1,60,48,48,1,63,48,18,1,64,72,12,1),
                   "wait 50","shot roll.png",sysex(65,4,3),"tap REC","key 7 down","wait 220","key 7 up","wait 120","key 13 down","key 17 down","wait 270",
                   "shot resample.png","key 13 up","key 17 up","tap REC",sysex(65,1,2),"tap FX","spin K1 2","wait 50","shot chorus.png"]
        cases=[("kit","01-kit"),("trim","02-trim"),("loop","03-loop"),("save","04-save"),("files","05-files"),
               ("engines","09-engines"),("bass","07-bass"),("wts","06-wts"),("roll","08-roll"),
               ("resample","10-resample"),("chorus","11-chorus")]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"panel.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)
            for name,target in cases:
                frame=Image.open(Path(folder)/(name+".png")).convert("RGB")
                ref=Image.open(HOST.parents[3]/"design/system/screens"/(target+".png")).convert("RGB")
                self.assertEqual(frame.size,(240,240))
                for xy in [(0,0),(239,17),(0,18),(0,239)]:
                    # The panel stores RGB565, including intermediate blends.
                    self.assertLessEqual(max(abs(a-b) for a,b in zip(frame.getpixel(xy),ref.getpixel(xy))),9,(name,xy))
                self.assertIsNotNone(frame.crop((8,50,232,151)).getbbox(),name)
                self.assertIsNotNone(frame.crop((8,206,232,237)).getbbox(),name)
            # Verify the editor actually leaves its loading state and both marker
            # families remain visible after SEL switches the editing focus.
            def close_to(pixel,color):return max(abs(a-b) for a,b in zip(pixel,color))<=9
            for name,color in [("trim",(134,200,249)),("loop",(196,161,244))]:
                frame=Image.open(Path(folder)/(name+".png")).convert("RGB")
                self.assertGreater(sum(close_to(p,color) for p in frame.crop((8,50,232,152)).getdata()),80)
            loading=Image.open(Path(folder)/"loading.png").convert("RGB")
            self.assertFalse(any(close_to(p,(134,200,249)) for p in loading.crop((8,50,232,152)).getdata()))
            captures=os.environ.get("CIRCUITBUDDY_PANEL_CAPTURES")
            if captures:
                Path(captures).mkdir(parents=True,exist_ok=True)
                for name,_ in cases:shutil.copyfile(Path(folder)/(name+".png"),Path(captures)/(name+".png"))

    def test_track_take_recall_and_background_audio(self):
        def msg(*body):
            return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
        def load(slot,value):
            count=1600
            commands=[msg(74,slot,3),msg(78,slot,slot,0,0,0,count&127,count>>7,0)]
            for seq in range(1,11):
                commands.append(msg(78,slot,slot,0,seq,0,32,1,*([value&127,(value>>7)&127,(value>>14)&3]*160)))
            return commands
        script=["wait 100","master 2200",msg(80,1,7,0),msg(81,1,32,0,70)]
        script+=load(2,12000)+load(3,-7000)
        for slot in (2,3,2):
            script += [msg(65,slot,3),"expect cb_take_count 1600"]
        script += [msg(65,4,4)]
        for name,channels in [("a",[2]),("b",[3]),("both",[2,3])]:
            script += ["wait 100"]+[f"midi USB {144+ch:02X} 3C 7F" for ch in channels]
            script += ["wait 10",f"wav {name}.wav","wait 25","wavstop"]
        script += [msg(80,1,8,0),msg(65,2,3),"expect cb_take_count 0"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"takes.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)
            def mean(name):
                with wave.open(str(Path(folder)/(name+".wav")),"rb") as wav:
                    pcm=array.array("h",wav.readframes(wav.getnframes()))
                return sum(pcm)/len(pcm)
            self.assertGreater(mean("a"),100)
            self.assertLess(mean("b"),-100)
            self.assertAlmostEqual(mean("both"),mean("a")+mean("b"),delta=3)

    def test_track_upload_retries_and_capacity(self):
        def msg(*b):return "sysex "+bytes([240,125,67,66,*b,247]).hex(" ")
        def ack(slot,token,seq,result):
            return "expect_sysex "+bytes([240,125,67,66,79,slot,token,0,seq,0,result,247]).hex(" ")
        start=msg(78,2,9,0,0,0,33,1,0)  # 161 frames
        first=msg(78,2,9,0,1,0,32,1,*([1,0,0]*160))
        last=msg(78,2,9,0,2,0,1,0,44,0,0)
        script=["wait 100",msg(80,1,5,0),msg(74,2,3),msg(65,2,3),start,
                last,ack(2,9,2,0),"expect cb_take_count 0",first,first,ack(2,9,1,1),
                last,last,ack(2,9,2,1),"expect cb_take_count 161",
                # Start the same project again. The completed take remains readable.
                msg(80,1,5,0),msg(65,2,3),"expect cb_take_count 161",
                # Reserve a full take on another track; a further full take must be refused.
                msg(74,3,3),msg(78,3,10,0,0,0,0,0,2),ack(3,10,0,1),
                msg(74,4,3),msg(78,4,11,0,0,0,0,0,2),ack(4,11,0,0),
                msg(65,2,3),"expect cb_take_count 161"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"upload.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)

    def test_wts_hit_scan_audio_is_pitch_scoped(self):
        def render(channel,lock):
            lane=channel if channel<8 else 1
            def msg(*body):return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
            script=["wait 100","master 2100",msg(74,2,2),msg(81,lane,16,0,70)]
            script.append(f"midi USB {160+channel:02X} {60 if lock else 61:02X} 7F")
            script.extend([f"midi USB {144+channel:02X} 3C 60","wait 60","wav locked.wav","wait 60","wavstop",
                           f"midi USB {128+channel:02X} 3C 00","wait 600",
                           f"midi USB {144+channel:02X} 40 60","wait 70","wav sibling.wav","wait 70","wavstop",
                           f"midi USB {144+channel:02X} 3C 60","wait 60","wav repeat.wav","wait 60","wavstop"])
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/"hit.txt";path.write_text("\n".join(script)+"\n")
                subprocess.run([str(HOST),str(path),folder],cwd=folder,check=True)
                def pcm(name):
                    with wave.open(str(Path(folder)/(name+".wav")),"rb") as wav:return wav.readframes(wav.getnframes())
                import hashlib
                return tuple(hashlib.sha256(pcm(name)).hexdigest() for name in ("locked","sibling","repeat"))
        for channel in (14,2):
            original=render(channel,False);locked=render(channel,True)
            self.assertNotEqual(locked[0],original[0])
            self.assertEqual(locked[1:],original[1:])

    def test_assigned_wts_track_fx_keeps_keys_and_only_changes_its_lane(self):
        def sysex(*body):
            return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")

        def render(a, b, edit, native_keys=False):
            script=["wait 100","master 1300",sysex(80,7,5,0),sysex(74,2,2),sysex(74,3,2),
                    sysex(81,2,28,0,70),sysex(81,3,64,0,70),sysex(65,2,2)]
            if a:script.append("midi USB 92 3C 50")
            if b:script.append("midi USB 93 48 50")
            script.append("wait 60")
            if native_keys:
                script+=["key 7 down","wait 30","expect_out USB 9E 3C 64","out"]
            script+=["tap FX","wait 30","expect cb_page 0","expect cb_track_fx 2"]
            if edit:
                script+=["spin K1 1","wait 30","expect cb_chorus 1",
                         "expect_sysex F0 7D 43 42 52 07 05 02 5D 01 F7",
                         "expect_no_out USB BE 5D 01"]
            else:script+=["spin K1 -1","wait 30"]
            script+=["wav mix.wav","wait 100","wavstop","tap FX","wait 20",
                     "expect cb_page 0","expect cb_track_fx 0"]
            if native_keys:
                script+=["expect_no_out USB 8E 3C 00","expect_no_out USB 9E 3C 64","out",
                         "key 7 up","wait 30","expect_out USB 8E 3C 00"]
                # A non-WTS selection opens an inert unavailable overlay, not the shared chorus.
                script+=["out",sysex(74,3,4),sysex(65,3,4),"tap FX","wait 25",
                         "expect cb_page 13","expect cb_track_fx 1","spin K1 1","tap SEL",
                         "expect_no_out USB BE 5D 02","expect cb_chorus 1","tap SEQ","expect cb_track_fx 0",
                         "expect cb_page 13",sysex(65,1,2),"key 7 down","wait 25",
                         "expect_out USB 9E 3C 64","out","tap FX","expect cb_page 1",
                         "expect_no_out USB 8E 3C 00","spin K1 1","expect_out USB BE 5D 02",
                         "key 7 up","wait 25","expect_out USB 8E 3C 00"]
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/"fx.txt";path.write_text("\n".join(script)+"\n")
                subprocess.run([str(HOST),str(path),folder],cwd=folder,check=True)
                with wave.open(str(Path(folder)/"mix.wav"),"rb") as wav:
                    self.assertEqual(wav.getnchannels(),2)
                    pcm=array.array({2:"h",4:"i"}[wav.getsampwidth()])
                    pcm.frombytes(wav.readframes(wav.getnframes()))
                    return pcm

        control=render(True,True,False)
        changed=render(True,True,True)
        b=render(False,True,False)
        self.assertEqual(b,render(False,True,True),"changing A must not process playing lane B")
        self.assertTrue(any(b))
        self.assertNotEqual(control,changed)
        self.assertGreater(max(abs(changed[i]-changed[i+1]) for i in range(0,len(changed),2)),10)
        self.assertTrue(any(render(False,False,True,native_keys=True)))

    def test_wts_patch_isolation_in_recorded_audio(self):
        def sysex(*body):return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
        def render(other_scan,playing_scan):
            script=["wait 100","master 2200",sysex(74,2,2),sysex(74,3,2),
                    sysex(81,2,playing_scan,0,70),sysex(81,3,32,2,80),
                    "midi USB 92 3C 64","wait 60",sysex(65,3,2),
                    sysex(82,3,22,other_scan),"wait 80","wav wts.wav","wait 100","wavstop"]
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/"patch.txt";path.write_text("\n".join(script)+"\n")
                subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)
                with wave.open(str(Path(folder)/"wts.wav"),"rb") as wav:return wav.readframes(wav.getnframes())
        a=render(0,32)
        self.assertTrue(any(a))
        self.assertEqual(a,render(127,32))
        self.assertNotEqual(a,render(0,127))

    def test_jacquard_sequence_input_and_physical_release(self):
        script = ["wait 100", "key 7 down", "wait 80", "key 7 up",
                  "wait 60", "expect_out USB 8E 3C 00", "master 1800",
                  "wav phrase.wav", "midi USB 9E 40 64", "wait 250",
                  "spin K2 5", "midi USB 8E 40 00", "wait 450", "wavstop"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"phrase.txt"
            path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True)
            with wave.open(str(Path(folder)/"phrase.wav"),"rb") as wav:
                sound=array.array("h",wav.readframes(wav.getnframes()))
            self.assertGreater(max(map(abs,sound)),100)
            self.assertLess(max(map(abs,sound[-512:])),10)

    def test_roll_overview_attacks_gates_and_detail(self):
        from PIL import Image
        def event(key,value):
            return f"midi USB AD {key:02X} {value:02X}"
        notes=[(60,48)]+[(0,0)]*7+[(60,6)]*4+[(0,0)]*4
        script=["wait 100",event(100,1)]
        for step,(pitch,gate) in enumerate(notes):
            script.extend([event(2*step,pitch),event(2*step+1,gate)])
        script.extend([event(101,1),"wait 100","expect cb_page 10","shot overview.png",
                       event(106,0),"wait 100","shot detail.png",
                       event(106,127),"wait 100","shot release.png",event(103,0),
                       "wait 100","expect cb_page 0"])
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"roll.txt"
            path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)
            overview=Image.open(Path(folder)/"overview.png").convert("RGB")
            detail=Image.open(Path(folder)/"detail.png").convert("RGB")
            release=Image.open(Path(folder)/"release.png").convert("RGB")
            self.assertEqual(overview.tobytes(),release.tobytes())
            self.assertNotEqual(overview.tobytes(),detail.tobytes())
            for y in range(54,134):
                if overview.getpixel((10,y))[2]>150 and overview.getpixel((10,y))[0]<150:
                    break
            else:
                self.fail("Missing held note")
            self.assertEqual(len({overview.getpixel((x,y)) for x in range(10,120)}),1)
            for step in range(8,12):
                x=8+14*step
                self.assertEqual(overview.getpixel((x,y)),(0,0,0))
                self.assertGreater(overview.getpixel((x+1,y))[0],200)

    def test_finger_map_and_live_bar(self):
        from PIL import Image
        def sysex(body):
            return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
        names=["Kick","Snare","Hat","Clap","Tom","Cowbell","Jacquard","Ride"]
        packet=[59,0]
        for name in names:packet.extend([len(name),*name.encode()])
        live=[57,3,0,1,0,0,2,60,12,1]+[0]*32
        script=["wait 100",sysex(packet),"wait 80","expect cb_page 11",
                sysex([61,1,3,0]),"wait 80","shot held.png",
                sysex([61,1,0,0]),"wait 80","shot up.png","tap SEL",
                "expect_sysex F0 7D 43 42 3C 01 F7","tap HOME",sysex(live),
                "wait 100","expect cb_page 10","tap REC","expect_out USB AF 75 01"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"kit.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)
            held=Image.open(Path(folder)/"held.png").convert("RGB")
            up=Image.open(Path(folder)/"up.png").convert("RGB")
            for x in [12,69]:
                self.assertNotEqual(held.getpixel((x,75)),up.getpixel((x,75)))
            self.assertEqual(held.getpixel((126,75)),up.getpixel((126,75)))

    def test_bass_mode_arp_and_release(self):
        from math import sin,cos,tau
        # Local default mono selects the last note, then SEL explicitly enables a chord.
        script=["wait 100","master 3000","sysex f0 7d 43 42 4a 02 04 f7","sysex f0 7d 43 42 41 02 04 f7","expect cb_page 13",
                "key 7 down","wait 70","key 19 down","wait 100","wav mono.wav","wait 200","wavstop",
                "tap SEL","expect_sysex f0 7d 43 42 49 02 3e 26 01 00 50 34 60 18 00 40 f7","wait 70",
                "wav poly.wav","wait 200","wavstop","tap ARP","spin SELECT 1","expect_sysex f0 7d 43 42 49 02 3e 26 01 01 50 34 60 18 00 40 f7",
                "wav arp.wav","midi USB FA"]
        for _ in range(24):script.extend(["midi USB F8","wait 21"])
        script+=["wavstop","expect bass_clock_pulses 24","key 19 up","key 7 up","wait 350","wav end.wav","wait 60","wavstop"]
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);f=root/"bass.txt";f.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(f),folder],check=True,cwd=folder)
            def read(name):
                with wave.open(str(root/(name+".wav")),"rb") as w:
                    return array.array("h",w.readframes(w.getnframes()))[::2],w.getframerate()
            def energy(name,hz):
                samples,rate=read(name)
                return abs(sum(v*complex(cos(tau*i*hz/rate),sin(tau*i*hz/rate)) for i,v in enumerate(samples)))/len(samples)
            self.assertGreater(energy("poly",261.6),energy("mono",261.6)*4)   # C4: key 7, held under key 19
            self.assertGreater(max(map(abs,read("arp")[0])),100)
            self.assertLess(max(map(abs,read("end")[0])),12)

    def test_held_key_follows_drum_markers(self):
        def msg(body):return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
        def capture(name):return ["wait 70",f"wav {name}.wav","wait 60","wavstop"]
        peaks=[30,96]*100
        script=["wait 100","master 2200",msg([5,1,1]),msg([52,0,0,0,127,4,*b"Kick",*peaks,7]),
                packet(33,1,0,[0,4,0,34,44,1,*peaks])]
        for i,sample in enumerate([12000,3000,-16000,7000]):
            v=sample&65535
            script.append(packet(34,1,i+1,[v&127,(v>>7)&127,v>>14]*128))
        script += [packet(35,1,5,[]),"spin K2 -106","key 7 down"]+capture("trim")
        script += ["spin K2 106","spin K1 64","spin K2 -32"]+capture("newtrim")
        script += ["spin K2 32","tap SEL","spin K1 42"]+capture("loop")
        script += ["key 7 up"]+capture("release")+["tap SAVE","spin SELECT 1","tap SEL"]
        pos=106*129
        script += ["expect_sysex "+bytes([240,125,67,66,69,1,0,7,0,0,1,pos&127,pos>>7,127,127,247]).hex(" ")]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"edit.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)
            def mean(name):
                with wave.open(str(Path(folder)/(name+".wav")),"rb") as f:
                    samples=array.array("h",f.readframes(f.getnframes()))
                return sum(samples)/len(samples)
            self.assertGreater(mean("trim"),100)
            self.assertLess(mean("newtrim"),-100)
            self.assertGreater(mean("loop"),100)
            self.assertAlmostEqual(mean("release"),0,delta=2)

    def test_resample_slot_and_region_transfer(self):
        script=["wait 100","sysex F0 7D 43 42 41 02 00 F7","tap SEL",
                "expect_sysex F0 7D 43 42 42 02 03 F7","sysex F0 7D 43 42 41 02 03 F7",
                "expect cb_page 6","tap REC","key 7 down","wait 180","key 7 up","tap REC",
                "expect cb_take_count >100","sysex F0 7D 43 42 05 01 F7","tap EDIT"]
        for token,name in [(1,b"Pack"),(2,b"Long.wav")]:
            script.extend([packet(32,token,0,[0,*name]),packet(35,token,1,[]),"tap SEL"])
        script.extend([packet(33,3,0,[0]*6+[30,95]*100),packet(35,3,1,[]),"expect cb_page 7",
                       "tap SEL",packet(36,4,0,list(b"Shorten selection")),"expect cb_page 7",
                       "expect cb_take_count >100","spin K1 10","spin K2 -100","tap SEL",
                       "expect_sysex F0 7D 43 42 10 05 00 05 00 00 01 0A 1B F7",
                       packet(33,5,0,[64,0,0,34,44,1]+[30,95]*100),
                       packet(34,5,1,[0,96,0]*64),packet(35,5,2,[]),"expect cb_page 6",
                       "expect cb_take_count 64","tap HOME","wait 150","master 3000","wav hit.wav",
                       "midi USB 9D 3C 60","wait 20","wavstop"])
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"region.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)
            with wave.open(str(Path(folder)/"hit.wav"),"rb") as wav:
                sound=array.array("h",wav.readframes(wav.getnframes()))
            self.assertGreater(max(map(abs,sound)),100)

    def test_empty_engine_slot_picker(self):
        script=["wait 120","sysex f0 7d 43 42 41 07 00 f7","wait 100","expect cb_page 12",
                "spin SELECT 1","wait 80","tap SEL","expect_sysex F0 7D 43 42 42 07 02 F7",
                "sysex f0 7d 43 42 41 07 02 f7","wait 100","expect cb_page 0"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"slot.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],check=True,cwd=folder)

    def test_record_play_and_first_input_gestures(self):
        script=["wait 100","tap REC","wait 50","expect_out USB AF 75 01",
                "tap PLAY","wait 50","expect_out USB AF 75 02","out",
                "press REC","press PLAY","wait 60","release REC","release PLAY","wait 50",
                "expect_out USB AF 75 03"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"transport.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],cwd=folder,check=True)

    def test_roll_pin_and_offscreen_pitches(self):
        from PIL import Image
        def msg(*body):
            return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
        roots=[60,18]+[0]*30
        segments=[60,0,18,1,72,6,6,1,48,12,6,1]
        script=["wait 120",msg(65,3,4),msg(57,4,0,0,0,0,127,0,0,1,*roots),
                msg(64,1,0,1,0,60,18,0,*segments),"wait 100","expect cb_page 10",
                "tap EDIT","tap EDIT","expect cb_roll_zoom 2",
                "shot follow.png","midi USB AD 6B 01","wait 100","shot pin.png",
                msg(64,2,0,1,127,0,0,0,*segments),"tap EDIT","expect cb_roll_zoom 0","wait 100","shot overview.png"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"pin.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],cwd=folder,check=True)
            def shot(name):return Image.open(Path(folder)/(name+".png")).convert("RGB")
            follow,pin,overview=map(shot,("follow","pin","overview"))
            self.assertNotEqual(follow.crop((110,0,240,23)).tobytes(),pin.crop((110,0,240,23)).tobytes())
            self.assertEqual(follow.crop((8,50,232,146)).tobytes(),pin.crop((8,50,232,146)).tobytes())
            # The attacks at ticks 6 and 12 point above and below the four
            # visible pitches. Both zooms center the arrows in their columns.
            for view,columns in ((pin,8),(overview,16)):
                width=224//columns
                for step,tip,direction in ((1,50,1),(2,136,-1)):
                    x=8+step*width+width//2
                    hint=view.getpixel((x,tip))
                    self.assertGreater(hint[0],150)
                    self.assertGreater(hint[2],hint[0])
                    for row in range(3):
                        y=tip+row*direction
                        marked=[dx for dx in range(-3,4) if view.getpixel((x+dx,y))==hint]
                        self.assertEqual(marked,list(range(-row,row+1)))

    def test_polyphonic_roll_and_note_off(self):
        from PIL import Image
        def packet(body):return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
        root=[0]*32;root[:2]=[60,20]
        messages=[packet([57,4,0,0,0,0,0,0,0,1,*root]),
                  packet([64,1,0,1,127,0,0,0,60,0,20,1,64,0,12,1,67,0,24,1])]
        script=["wait 120",*messages,"wait 120","expect cb_page 10","shot triad.png",
                "master 1800","midi USB 9E 3C 64","midi USB 9E 43 64",
                "wait 150","wav both.wav","wait 150","wavstop","midi USB 8E 3C 00",
                "wait 200","wav remaining.wav","wait 140","wavstop","midi USB 8E 43 00"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"poly.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],cwd=folder,check=True)
            screen=Image.open(Path(folder)/"triad.png").convert("RGB")
            rows=[screen.getpixel((13,y))[2]>160 for y in range(54,134)]
            self.assertEqual(sum(v and (i==0 or not rows[i-1]) for i,v in enumerate(rows)),3)
            for name in ["both","remaining"]:
                with wave.open(str(Path(folder)/(name+".wav")),"rb") as wav:
                    samples=array.array("h",wav.readframes(wav.getnframes()))
                    self.assertGreater(max(map(abs,samples)),100)

    def test_scan_control_and_display(self):
        from PIL import Image, ImageChops
        script = ["wait 250", "sysex F0 7D 43 42 05 F7", "wait 60",
                  "expect_out USB B0 16 20", "midi USB B5 16 00", "wait 60",
                  "expect cb_scan 0", "shot low.png", "midi USB B5 16 7E",
                  "wait 60", "expect cb_scan 126", "expect_out USB B0 16 7E",
                  "midi USB B5 56 00", "wait 60", "expect cb_scan 126",
                  "spin K2 1", "wait 60", "expect cb_scan 127",
                  "expect_out USB B0 16 7F", "shot high.png"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scan.txt"
            path.write_text("\n".join(script) + "\n")
            subprocess.run([str(HOST), str(path), folder], check=True, cwd=folder)
            with Image.open(Path(folder) / "low.png") as low, Image.open(Path(folder) / "high.png") as high:
                changed = ImageChops.difference(low.convert("RGB"), high.convert("RGB"))
                for region in [(8,50,232,151), (124,160,139,175), (144,171,232,200)]:
                    self.assertIsNotNone(changed.crop(region).getbbox(), region)

    def test_browser_name_window_routes_the_selected_file(self):
        def request(token,kind,pack,slot,flags,*tail):
            return "expect_sysex "+bytes([240,125,67,66,16,token,0,kind,pack,slot,flags,*tail,247]).hex(" ")
        def page(token,total,index):
            rows=[packet(37,token,0,[total&127,total>>7,index])]
            for row in range(index*16,min(total,(index+1)*16)):
                rows.append(packet(32,token,len(rows),[127-row,*("Sound %03d"%row).encode()]))
            return rows+[packet(35,token,len(rows),[])]
        script=["wait 120","sysex f0 7d 43 42 05 01 01 01 01 f7","tap EDIT",
                *page(1,1,0),"tap SEL",request(2,1,127,0,1,0),*page(2,128,0),"expect cb_rows 128",
                "spin SELECT 16",request(3,1,127,0,2,1),
                "spin SELECT 111",request(4,1,127,0,2,7),
                *page(3,128,1),*page(4,128,7),"tap PLAY",request(5,3,127,0,1),
                "spin SELECT -112",request(6,1,127,0,2,0),*page(6,128,0),
                "tap SEL",request(7,2,127,112,1)]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"pages.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],cwd=folder,check=True)

    def test_browser_with_legacy_bridge_pages_a_shortened_directory(self):
        def listing(token,total):
            return [packet(32,token,i,[i,*("Sample %02d"%i).encode()]) for i in range(total)]+[packet(35,token,total,[])]
        script=["wait 120","tap EDIT",*listing(1,1),"tap SEL",*listing(2,40),
                "spin SELECT 32",*listing(3,5),*listing(4,5),"expect cb_rows 5","tap SEL",
                "expect_sysex F0 7D 43 42 10 05 00 02 00 04 F7"]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"legacy.txt";path.write_text("\n".join(script)+"\n")
            subprocess.run([str(HOST),str(path),folder],cwd=folder,check=True)

    def test_keys_library_and_take(self):
        script = ["wait 250", "master 1800", "wav jacquard.wav", "key 7 down",
                  "wait 500", "spin K2 80", "wait 350", "expect cb_scan 112",
                  "key 7 up", "wait 150", "wavstop", "tap EDIT", "expect cb_page 2"]
        for token, name in [(1, "Test pack"), (2, "Test tone.wav")]:
            item = packet(32, token, 0, [0, *name.encode("ascii")])
            script.extend([item, item, packet(35, token, 1, []), "expect cb_rows 1",
                           "tap SEL" if token==1 else "tap PLAY"])
        chunks = []
        for chunk in range(4):
            pcm = []
            for i in range(128):
                sample = int(math.sin((chunk * 128 + i) * 0.31) * 17000) & 65535
                pcm.extend((sample & 127, (sample >> 7) & 127, sample >> 14))
            chunks.append(pcm)
        for token in (3, 4):
            script.append(packet(33, token, 0, [0, 4, 0, 16, 62, 0] + [16, 110] * 100))
            script.extend(packet(34, token, i+1, data) for i, data in enumerate(chunks))
            if token==3:
                script.extend(["wav preview.wav", packet(35, token, 5, []), "wait 160",
                               "wavstop", "expect cb_count 0", "expect cb_page 3", "tap SEL"])
            else:
                script.append(packet(35, token, 5, []))
        script.extend(["expect cb_page 4", "expect cb_count 512", "wav whole.wav",
                       "key 7 down", "wait 160", "key 7 up", "wavstop", "tap SEL",
                       "expect cb_page 5", "wav slice.wav", "key 0 down", "wait 190",
                       "key 0 up", "wavstop", "tap SEQ", "spin SELECT 1", "tap SEL",
                       "expect cb_page 6", "tap REC", "key 7 down", "wait 200", "key 7 up",
                       "tap REC", "expect cb_take_count >100", "wav take.wav", "tap PLAY",
                       "wait 180", "wavstop", "tap SEL", "expect cb_page 4",
                       "expect cb_count >512", "tap SEQ", "expect cb_page 3", "tap PLAY",
                       packet(36,5,0,list(b"Test failure")), "tap HOME", "tap PLAY",
                       "expect cb_page 4", "expect cb_count >512",
                       "sysex_log take.syx", "tap SAVE", "sysex F0 7D 43 42 31 02 00 00 00 F7",
                       "sysex_log off", "tap HOME", "tap SEL", "expect cb_page 9",
                       "spin SELECT 1", "tap SEL", "expect cb_page 4"])
        drum = [240,125,67,66,52,0,2,0,127,4,*b"Kick",*([32,96]*100),5,247]
        script.extend(["sysex "+bytes(drum).hex(" "), "expect cb_page 8", "spin K1 4",
                       "expect_sysex F0 7D 43 42 36 00 02 04 7F F7", "tap SEL",
                       packet(32,6,0,[7,*b"Kick 2.wav"]),packet(35,6,1,[]),"tap PLAY",
                       "expect_sysex F0 7D 43 42 37 00 02 07 F7","tap SEL",
                       "expect_sysex F0 7D 43 42 38 00 02 07 F7","expect cb_page 8"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.txt"
            path.write_text("\n".join(script) + "\n")
            subprocess.run([str(HOST), str(path), folder], check=True, cwd=folder)
            offer, block, trailing = (Path(folder) / "take.syx").read_bytes().split(bytes([247]))
            self.assertEqual(offer[:7], bytes([240,125,67,66,48,2,0]))
            self.assertEqual(block[:9], bytes([240,125,67,66,50,2,0,0,0]))
            self.assertEqual(len(block[9:]), 160*3)
            self.assertEqual(trailing,b"")
            for name in ("jacquard", "preview", "whole", "slice", "take"):
                with wave.open(str(Path(folder) / (name + ".wav"))) as audio:
                    samples = array.array("h", audio.readframes(audio.getnframes()))
                    self.assertGreater(max(map(abs, samples)), 100, name)
                    self.assertNotEqual(samples[::2], samples[1::2], name)


if __name__ == "__main__":
    unittest.main()
