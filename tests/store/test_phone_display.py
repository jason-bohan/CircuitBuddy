from pathlib import Path
import subprocess
import tempfile
import unittest
import ctypes

from PIL import Image, ImageChops
from test_fm1_mvp import HOST

# Use the musician-facing settings action, not an injected BLE enable.
DISPLAY_TOGGLE = ("press GLO", "wait 800", "release GLO", "tap SEL", "tap HOME")


def read_screen(log):
    screen = {}
    msg = []
    for line in log.splitlines():
        if not line.endswith("-> BLE"):
            continue
        for octet in bytes.fromhex(line.split(": ")[1].split(" ->")[0]):
            if octet == 0xf0:
                msg = [octet]
            elif msg:
                msg.append(octet)
                if octet == 0xf7:
                    assert msg[:5] == [240, 125, 70, 83, 1]
                    y, x = msg[5] + 128*msg[6], msg[7] + 128*msg[8]
                    assert (len(msg)-10) % 4 == 0 and 0 <= y < 240
                    for i in range(9, len(msg)-1, 4):
                        count, lo, mid, hi = msg[i:i+4]
                        assert count and x+count <= 240
                        for col in range(x, x+count):
                            screen[col, y] = lo + 128*mid + 16384*hi
                        x += count
                    msg = []
    assert not msg
    return screen


class PhoneDisplay(unittest.TestCase):
    def test_landscape_roll_on_wire(self):
        # Feed the real simulator output, a byte at a time, into the iPhone decoder.
        def event(k, v):
            return f"midi USB AD {k:02X} {v:02X}"
        notes = [(0,0)]*16
        notes[2],notes[10] = (60,24),(72,6)
        script = ["wait 100", event(100,1)]
        for step,(pitch,gate) in enumerate(notes):
            script += [event(step*2,pitch),event(step*2+1,gate)]
        script += [event(101,1),event(102,0),*DISPLAY_TOGGLE,"wait 1600","ble connect",
                   "midi BLE F0 7D 46","midi BLE 53 01 F7","wait 1400"]
        for step in (7,15,0,127):
            script += [event(102,step),"wait 120"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path/"roll.txt").write_text("\n".join(script))
            subprocess.run([str(HOST),str(path/"roll.txt"),tmp],cwd=tmp,check=True)
            log = (path/"midi_out.txt").read_text()
            frame = read_screen(log)
            blue = ((124>>3)<<11)|((198>>2)<<5)|(247>>3)
            self.assertEqual(frame[40,192],blue)
            self.assertEqual(frame[87,192],blue)  # one four-step gate
            self.assertNotEqual(frame[95,192],blue)
            self.assertEqual(frame[151,55],blue)  # higher pitch, later step
            source = Path(__file__).resolve().parents[2]/"ios/CircuitBuddyDisplay/DisplayFrame.c"
            subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-shared","-fPIC",
                            str(source),"-o",str(path/"frame.so")],check=True)
            lib = ctypes.CDLL(str(path/"frame.so"))
            class Frame(ctypes.Structure):
                _fields_ = [("pixels",ctypes.c_uint8*(240*240*4)),("seen",ctypes.c_uint8*7200),
                            ("pixel_count",ctypes.c_uint),("msg",ctypes.c_uint8*64),("used",ctypes.c_size_t)]
            f = Frame()
            lib.cb_display_receive.argtypes = [ctypes.POINTER(Frame),ctypes.c_char_p,ctypes.c_size_t]
            lib.cb_display_receive.restype = ctypes.c_bool
            positions = []
            cursor_frames = 0
            for line in log.splitlines():
                if not line.endswith("-> BLE"): continue
                for b in bytes.fromhex(line.split(": ")[1].split(" ->")[0]):
                    complete_before = f.pixel_count == 240*240
                    if lib.cb_display_receive(ctypes.byref(f),bytes([b]),1) and f.pixel_count==240*240:
                        if complete_before:
                            cursor_frames += 1
                            self.assertIn(f.msg[5]+128*f.msg[6], (205,206,207))
                        step = lib.cb_display_step(ctypes.byref(f))
                        if not positions or positions[-1]!=step: positions.append(step)
            self.assertEqual(lib.cb_display_layout(ctypes.byref(f)),3)
            self.assertEqual(positions,[0,7,15,0,-1])
            self.assertEqual(cursor_frames,12)  # Three marker rows per move, including stop.
            for x,y in ((40,192),(151,55)):
                i=4*(y*240+x)
                self.assertEqual(list(f.pixels[i:i+4]),[123,199,247,255])

    def test_wave_extension_and_local_editor(self):
        drum = [240,125,67,66,52,0,2,0,127,4,*b"Kick",*([32,96]*100),5,247]
        hello = ["midi BLE F0 7D 46", "midi BLE 53 01 F7"]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            script = ["wait 100", "sysex "+bytes(drum).hex(" "), "wait 100", "shot local.png",
                      *DISPLAY_TOGGLE, "wait 1600", "ble connect", *hello, "wait 1200",
                      "shot extended.png", "spin K1 64", "wait 1200",
                      "expect_sysex F0 7D 43 42 36 00 02 40 7F F7",
                      "ble disconnect", *DISPLAY_TOGGLE, "wait 1600", "expect cb_page 8",
                      "spin K2 -12", "expect_sysex F0 7D 43 42 36 00 02 40 73 F7",
                      *DISPLAY_TOGGLE, "wait 1600", "ble connect", *hello, "wait 1200"]
            path = folder/"test.txt"
            path.write_text("\n".join(script))
            subprocess.run([str(HOST), str(path), tmp], cwd=tmp, check=True)
            self.assertIsNone(ImageChops.difference(Image.open(folder/"local.png").convert("RGB"),
                                                    Image.open(folder/"extended.png").convert("RGB")).getbbox())
            bursts = [[], []]
            previous, burst = 0, 0
            for line in (folder/"midi_out.txt").read_text().splitlines():
                if line.endswith("-> BLE"):
                    timestamp = int(line.split()[0])
                    if previous and timestamp-previous > 2500:
                        burst += 1
                    bursts[burst].append(line)
                    previous = timestamp
            view, resumed = [read_screen("\n".join(lines)) for lines in bursts]
            self.assertEqual(len(view),240*240)
            self.assertEqual(len(resumed),240*240)
            self.assertEqual(view[36,65],0)
            self.assertNotEqual(view[36,125],0)
            self.assertNotEqual(view[5+64*229//127,65],0)
            self.assertEqual(view[5,65],0)
            start = 5+64*229//127
            end = start+(234-start)*115//127
            self.assertNotEqual(resumed[end,65],0)
            self.assertEqual(resumed[234,65],0)

    def test_hosted_note_without_laptop(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.txt"
            path.write_text("\n".join(["wait 100", "usbh plug Circuit_Rhythm", "press ENV",
                "wait 1600", "release ENV", "wait 300", "expect usbh 2", "usbh midi BE 16 49",
                "expect cb_scan 73", "key 7 down", "wait 80", "key 7 up", "wait 80", "expect_out USBH 8E 3C 00",
                "usbh unplug", "press ENV", "wait 1500", "release ENV", "expect usbh 0"]))
            subprocess.run([str(HOST), str(path), tmp], cwd=tmp, check=True)


