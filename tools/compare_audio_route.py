"""Render repeatable FM-1 references or measure a pair captured on a shared clock."""
import argparse
import struct
import math
import subprocess
import tempfile
import wave
from pathlib import Path



def read_pcm(path):
    import numpy as np
    with wave.open(str(path), "rb") as recording:
        if recording.getsampwidth() != 2:
            raise ValueError("Export 16-bit PCM WAV for comparison.")
        channels = recording.getnchannels()
        rate = recording.getframerate()
        data = np.frombuffer(recording.readframes(recording.getnframes()), "<i2")
    return rate, data.reshape(-1, channels).astype(float) / 32768


def compare(dry_path, wet_path, max_ms=100):
    import numpy as np
    rate, dry = read_pcm(dry_path)
    wet_rate, wet = read_pcm(wet_path)
    if rate != wet_rate or not len(dry) or not len(wet):
        raise ValueError("Use nonempty captures at the same sample rate and timeline origin.")
    # The references start with a short, unique marker ahead of the music.
    reference = dry[:, 0]
    audible = np.flatnonzero(np.abs(reference) > .015)
    if not len(audible):
        raise ValueError("No dry reference marker.")
    start = int(audible[0])
    n = rate // 50
    template = reference[start:start+n]
    lo = max(0, start-round(rate*max_ms/1000))
    hi = min(len(wet), start+round(rate*max_ms/1000)+n)
    if len(template) < n or hi-lo < n:
        raise ValueError("Capture ended during the reference marker.")
    probe = wet[lo:hi, 0]
    energy = np.convolve(probe*probe, np.ones(n), "valid")
    score = np.abs(np.correlate(probe, template, "valid")) / np.sqrt(
        np.maximum(energy*np.dot(template, template), 1e-18))
    peak = int(np.argmax(score))
    rivals = score.copy()
    radius = max(1, rate//1000)
    rivals[max(0,peak-radius):peak+radius+1] = 0
    if score[peak] < .60 or score[peak]-rivals.max() < .04:
        raise ValueError("Marker ambiguous. Measure the bypass path with the marker intact.")
    delay = lo + peak - start
    def rms_db(audio):
        return 10*math.log10(max(float(np.mean(audio*audio)), 1e-15))
    # Compare the music at the same time, excluding the marker and leading silence.
    first = start+rate//4
    end = min(len(dry), len(wet)-delay)
    if first >= end or first+delay < 0:
        raise ValueError("Include the musical phrase after the marker.")
    return delay, 1000*delay/rate, rms_db(wet[first+delay:end+delay])-rms_db(dry[first:end]), score[peak]


def render(host, folder):
    folder.mkdir(parents=True, exist_ok=True)
    def sysex(*body):
        return "sysex "+bytes([240,125,67,66,*body,247]).hex(" ")
    for name, channel, pitches in [("wts",14,[60,67,63,70]),("bass",8,[36,43,39,34])]:
        with tempfile.TemporaryDirectory() as tmp:
            script = ["wait 100","master 2100",sysex(81,1,48,1,72),sysex(74,2,4),
                      sysex(72,2,72,44,0,0),"wav music.wav"]
            for pitch in pitches:
                script += [f"midi USB {144+channel:02X} {pitch:02X} 64","wait 325",
                           f"midi USB {128+channel:02X} {pitch:02X} 00","wait 175"]
            script += ["wait 300","wavstop"]
            source = Path(tmp)/"phrase.txt"
            source.write_text("\n".join(script)+"\n")
            subprocess.run([str(host.resolve()),str(source),tmp],cwd=tmp,check=True)
            with wave.open(str(Path(tmp)/"music.wav"),"rb") as wav:
                rate, channels = wav.getframerate(), wav.getnchannels()
                music = wav.readframes(wav.getnframes())
            marker = bytearray(rate//2*channels*2)
            for i in range(rate//50):
                t = i/rate
                window = .5-.5*math.cos(2*math.pi*i/(rate//50-1))
                value = round(4915*window*math.sin(2*math.pi*(650*t+75000*t*t)))
                struct.pack_into("<"+"h"*channels,marker,(rate//8+i)*channels*2,*([value]*channels))
            with wave.open(str(folder/(name+"-dry.wav")),"wb") as out:
                out.setparams((channels,2,rate,0,"NONE","not compressed"))
                out.writeframes(marker+music)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prep = commands.add_parser("render")
    prep.add_argument("host", type=Path)
    prep.add_argument("folder", type=Path)
    pair = commands.add_parser("compare")
    pair.add_argument("dry", type=Path)
    pair.add_argument("wet", type=Path)
    args = parser.parse_args()
    if args.action == "render":
        render(args.host,args.folder)
    else:
        frames, ms, gain, confidence = compare(args.dry,args.wet)
        print(f"Return minus direct: {frames:+d} frames ({ms:+.2f} ms). "
              f"Music RMS difference {gain:+.2f} dB. Marker correlation {confidence:.3f}.")
