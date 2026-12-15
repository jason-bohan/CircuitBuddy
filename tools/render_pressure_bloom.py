"""Render the original Pressure Bloom C4. Uses oscillators and seeded noise only."""
from array import array
import math
from pathlib import Path
import random
import sys
import wave


def render(path):
    rate, root = 48000, 440 * 2**(-9/12)
    noise = random.Random(53217)
    # Band-limited saws keep a bright edge without folding high harmonics.
    table = [sum(math.sin(math.tau*h*i/2048)/h for h in range(1, 25))
             for i in range(2048)]
    phases = [0.12, 0.47, 0.81]
    sample = []
    low = smooth = dark_noise = 0.
    for i in range(6*rate):
        t = i/rate
        motion = math.sin(math.tau*.29*t)
        body = 0.
        for j, cents in enumerate((-7, 0, 8)):
            phases[j] = (phases[j] + root/rate * 2**((cents+1.6*motion*(j-1))/1200)) % 1
            pos = phases[j]*2048
            k = int(pos)
            body += table[k] + (pos-k)*(table[(k+1)%2048]-table[k])
        cutoff = 1050 + 2900*(1-math.exp(-2*t)) + 740*motion
        alpha = 1-math.exp(-math.tau*cutoff/rate)
        low += alpha*(body/3-low)
        smooth += alpha*(low-smooth)
        white = noise.uniform(-1, 1)
        dark_noise += .18*(white-dark_noise)
        air = (.051+.017*motion)*(white-dark_noise)
        amp = (1-math.exp(-7*t))*min(1.,max(0.,(6-t)/.75))**2
        sample.append(amp*math.tanh(.98*smooth + .15*math.sin(math.tau*root*t) + air))

    # The held-key loop ends on the same trajectory that leads into its start.
    start, end, cross = 2*rate, 5*rate, rate//4
    for j in range(cross):
        blend = .5-.5*math.cos(math.pi*j/(cross-1))
        tail = end-cross+j
        sample[tail] += blend*(sample[start-cross+j]-sample[tail])
    # Continue the one-shot smoothly too, for standalone WAV players.
    for j in range(cross):
        blend = .5+.5*math.cos(math.pi*j/(cross-1))
        sample[end+j] += blend*(sample[start+j]-sample[end+j])
    scale = 24100 / max(map(abs, sample))
    pcm = array("h", (round(x*scale) for x in sample))
    if sys.byteorder != "little":
        pcm.byteswap()
    path.parent.mkdir(exist_ok=True, parents=True)
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", "PCM"))
        out.writeframes(pcm.tobytes())


if __name__ == "__main__":
    render(Path(__file__).resolve().parents[1] / "web/buddy-pads/Pressure-Bloom-C4.wav")
