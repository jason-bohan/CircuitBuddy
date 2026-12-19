"""Drive the sample editor through MIDI and compare its phone peaks with the source WAV."""
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_fm1_mvp import HOST, packet
from test_phone_logical import LOGICAL, ble_bytes
from test_phone_display import DISPLAY_TOGGLE


MAX = 16383


def msg(*body):
    return "sysex " + bytes([240, 125, 67, 66, *body, 247]).hex(" ")


def pair(n):
    return (n & 127, n >> 7)


def peak_bytes(pcm, lo=0, hi=MAX):
    first, end = len(pcm)*lo//MAX, (len(pcm)*hi+MAX-1)//MAX
    length = end-first
    cols = min(length, 100)
    result = []
    for x in range(100):
        col = x*cols//100
        samples = pcm[first+col*length//cols:first+(col+1)*length//cols]
        result.extend(((v+32768)*127+32767)//65535 for v in (min(samples), max(samples)))
    return result


def source_pcm():
    # A two-second source. An isolated full-rate impulse disappears in the audition.
    pcm = [0]*32000
    for i in range(12800, 13350):
        pcm[i] = int(32000*math.exp(-(i-12800)/110)*math.cos(i*0.8))
    pcm[12801] = -32768
    return pcm


def scene():
    pcm = source_pcm()
    audition = pcm[::2]
    overview = peak_bytes(pcm)
    name = b"Click.wav"
    script = ["wait 100","sysex_log outgoing.syx", msg(5,1,1,1,1,1), msg(52,0,7,50,10,len(name),*name,*overview,3),
              packet(33,1,0,[*pair(len(audition)),0,*pair(8000),0,*overview])]
    for pos in range(0,len(audition),160):
        data = []
        for signed in audition[pos:pos+160]:
            v = signed & 65535
            data.extend([v & 127,(v>>7) & 127,v>>14])
        script.append(packet(34,1,1+pos//160,data))
    script += [packet(35,1,101,[]),"wait 120",*DISPLAY_TOGGLE,"wait 1600","ble connect",*LOGICAL,"wait 200"]
    a = 50*129
    b = a+(MAX-a)*10//127
    def view(a,b):
        margin = (b-a)//2
        return max(0,a-margin), min(MAX,b+margin)
    def reply(lo,hi):
        return msg(91,1,0,3,7,*pair(lo),*pair(hi),*peak_bytes(pcm,lo,hi))
    short = view(a,b)
    fine = view(a+139,b)
    script += [reply(*short),"wait 160","shot short.png","press PLAY","spin K1 139","wait 120",
               reply(*fine),reply(*short),"wait 160","shot fine.png"]
    return script, short, fine, peak_bytes(pcm,*fine)


def run_scene(exe, folder, script):
    path = Path(folder)/"scene.txt"
    path.write_text("\n".join(script)+"\n")
    subprocess.run([str(exe),str(path),folder],check=True,cwd=folder,capture_output=True)
    return (Path(folder)/"midi_out.txt").read_text()


class EditorZoom(unittest.TestCase):
    def test_threshold_at_file_start_with_older_bridge(self):
        script, *_ = scene()
        script = script[:script.index("wait 200")+1]
        script[2] = msg(5,1,1,1,1)
        end = 50*129+(MAX-50*129)*10//127
        script += ["spin K1 -127","press PLAY",f"spin K2 {2457-end}","wait 200"]
        with tempfile.TemporaryDirectory() as folder:
            clipped = bytes([240,125,70,83,36,0,0,*pair(2457+2457//2),247])
            stream = ble_bytes(run_scene(HOST,folder,script))
            self.assertIn(clipped,stream)
            self.assertNotIn(bytes([240,125,67,66,90]),(Path(folder)/"outgoing.syx").read_bytes())
            stream = ble_bytes(run_scene(HOST,folder,script+["spin K2 1","wait 200"]))
            self.assertIn(bytes([240,125,70,83,36,0,0,127,127,247]),stream.rsplit(clipped,1)[1])

    def test_silent_range_bridge_keeps_audition_then_retries_a_new_range(self):
        script, short, fine, _ = scene()
        # Withhold every cmd 91. Reopen BLE after the budget is exhausted
        # to read the actual fallback bins from a fresh display snapshot.
        script = script[:script.index("wait 200")+1] + ["wait 6000", *LOGICAL, "wait 200"]
        query = lambda bounds: bytes([240,125,67,66,90,1,0,3,7,*pair(bounds[0]),*pair(bounds[1]),247])
        with tempfile.TemporaryDirectory() as folder:
            stream = ble_bytes(run_scene(HOST, folder, script))
            outgoing = Path(folder)/"outgoing.syx"
            self.assertEqual(outgoing.read_bytes().count(query(short)),3)
            snapshot = stream.rsplit(bytes([240,125,70,83,16]),1)[1]
            expected = peak_bytes(source_pcm()[::2], *short)
            for i in range(0,100,20):
                self.assertIn(bytes([240,125,70,83,33,i,*expected[2*i:2*i+40],247]),snapshot)
            run_scene(HOST, folder, script + ["press PLAY","spin K1 139","wait 6000"])
            wire = outgoing.read_bytes()
            self.assertEqual(wire.count(query(short)),3)
            self.assertEqual(wire.count(query(fine)),3)

    def test_range_reply_fine_and_restore(self):
        script, short, fine, expected = scene()
        with tempfile.TemporaryDirectory() as folder:
            log = run_scene(HOST,folder,script)
            usb = (Path(folder)/"outgoing.syx").read_bytes()
            for lo,hi in (short,fine):
                self.assertIn(bytes([240,125,67,66,90,1,0,3,7,*pair(lo),*pair(hi),247]),usb)
            stream = ble_bytes(log)
            view = bytes([240,125,70,83,36,*pair(fine[0]),*pair(fine[1]),247])
            self.assertIn(view,stream)
            last = stream.rsplit(view,1)[1]
            for i in range(0,100,20):
                self.assertIn(bytes([240,125,70,83,33,i,*expected[2*i:2*i+40],247]),last)
            self.assertNotIn(bytes([240,125,70,83,36,*pair(short[0]),*pair(short[1]),247]),last)
            restored = ble_bytes(run_scene(HOST,folder,script+["release PLAY","spin K2 60","wait 200"]))
            self.assertIn(bytes([240,125,70,83,36,0,0,127,127,247]),restored.rsplit(view,1)[1])

