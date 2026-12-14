"""Offline stereo Doubler routing model, not Rhythm firmware. Python standard library."""
from math import sin, pi, sqrt, isfinite
from struct import pack
from hashlib import sha256

SR = 48000
RAMP = SR // 200        # 5 ms
SIZE = 1152             # 24 ms maximum retained history
GAINS = 0.40

class Doubler:
    def __init__(self):
        self.reset()
    def reset(self):
        self.buffers = [[0.] * SIZE for _ in range(2)]
        self.index = self.frame = self.ramp = 0
    def wet(self, stereo, bypass=False):
        stereo = frame(stereo)
        self.ramp = max(0, self.ramp - 1) if bypass else min(RAMP, self.ramp + 1)
        scale = self.ramp * GAINS / RAMP
        result = []
        for c, samples in enumerate(self.buffers):
            samples[self.index] = stereo[c]
            # Opposing, slow delay sweeps create a slightly detuned copy.
            phase = 2*pi*0.43*self.frame/SR + c*pi
            position = self.index - SR*(0.013 + c*0.004 + 0.0027*sin(phase))
            i = int(position // 1)
            f = position - i
            result.append(scale*((1-f)*samples[i % SIZE]+f*samples[(i+1) % SIZE]))
        self.frame += 1
        self.index = (self.index+1) % SIZE
        return tuple(result)

def frame(values):
    if (not isinstance(values, (list, tuple)) or len(values) != 2
            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not -1 <= v <= 1 or not isfinite(v) for v in values)):
        raise ValueError("Expected two finite normalized PCM samples")
    return values


def pcm(rows):
    return b''.join(pack('<hh',*(max(-32768,min(32767,round(x*32768))) for x in row)) for row in rows)

def render(src, drum, send):
    if (isinstance(send, bool) or not isinstance(send, (int, float))
            or not 0 <= send <= 1 or not isfinite(send)):
        raise ValueError("Expected a finite normalized send in [0, 1]")
    db=Doubler(); mix=[]; wet=[]
    for x,d in zip(src,drum,strict=True):
        x, d = frame(x), frame(d)
        w=db.wet(tuple(send*v for v in x))
        wet.append(w)
        mix.append(tuple(x[c]+d[c]+w[c] for c in (0,1)))
    return mix,wet

def rms(x):
    return sqrt(sum(v*v for v in x)/len(x))

def main():
    n=SR
    z=[(0.,0.)]*n
    def voice(i):
        return .16*sin(2*pi*233*i/SR)+.064*sin(2*pi*467*i/SR)
    synth=[(voice(i),voice(i)) for i in range(n)]
    st=[(voice(i),.14*sin(2*pi*313*i/SR)) for i in range(n)]
    drum=[(.12*sin(2*pi*71*i/SR)*(1-(i%6000)/6000),)*2 for i in range(n)]
    dry=[tuple(a+b for a,b in zip(x,d)) for x,d in zip(synth,drum)]
    assert pcm(render(synth,drum,0)[0]) == pcm(dry)
    assert pcm(render(z,drum,1)[0]) == pcm(drum)
    mix,wet=render(synth,drum,1)
    assert wet == render(synth,z,1)[1] and mix == render(synth,drum,1)[0]
    assert max(abs(mix[i][c]-dry[i][c]-wet[i][c]) for i in range(n) for c in (0,1)) < 1e-15
    assert all(row==(0.,0.) for row in wet[:480]) and max(abs(v) for row in mix for v in row)<.5
    _,left=render([(x[0],0.) for x in st],z,1)
    assert rms([a for a,b in left]) > .03 and all(b == 0 for a,b in left)
    _,stwet=render(st,z,1)
    l,r=zip(*wet[SIZE:]); mono=[(a+b)/2 for a,b in zip(l,r)]
    corr=sum(a*b for a,b in zip(l,r))/(len(l)*rms(l)*rms(r))
    ratio=rms(mono)/sqrt((rms(l)**2+rms(r)**2)/2)
    assert abs(corr)<.95 and .22<ratio<1.01
    db=Doubler()
    for x in synth[:SIZE*2]: db.wet(x)
    faded=[db.wet((.1,.1),True) for _ in range(RAMP+32)]
    assert all(x==(0.,0.) for x in faded[RAMP-1:]) and any(a or b for a,b in faded[:RAMP-1])
    db.reset()
    assert all(db.wet((0.,0.))==(0.,0.) for _ in range(SIZE+RAMP))
    print('48 kHz, one second; zero-send and drum-only PCM16 bit-identical')
    print(f'mono source wet L/R RMS {rms(l):.5f}/{rms(r):.5f}; correlation {corr:.3f}; mono fold ratio {ratio:.3f}')
    print(f'stereo source wet RMS {rms([a for a,b in stwet]):.5f}/{rms([b for a,b in stwet]):.5f}; silent right input stays exactly silent')
    print(f'peak sum {max(abs(v) for row in mix for v in row):.4f}; bypass <= {RAMP/SR*1000:.1f} ms; reset silent')
    print('repeat PCM SHA256',sha256(pcm(mix)).hexdigest())

if __name__=='__main__':
    main()

