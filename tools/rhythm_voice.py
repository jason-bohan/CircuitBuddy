"""The Circuit Rhythm's sound for the test hub: a simple sample player.

The real Rhythm plays every track on its DSP56724 sound chip (docs/RHYTHM_DSP_LINK.md).
Until that program runs in an emulator, this player stands in for it in the linked tests
and the hub walk-through (tests/linked/hub_walkthrough.py): each track plays the pack
sample in its slot, one voice a track, with the track's level, pan, pitch and filter.

The interface is what the sound-chip work will feed later, so the walk-through does not
change when the real program replaces this player:

    voices.note_on(track, note, velocity)   # track 0-7; note 60 plays the sample as recorded
    voices.note_off(track, note)
    voices.cc(track, number, value)          # as the Rhythm receives it on the track's channel
    voices.render(frames) -> bytes           # 16-bit stereo at RATE, in any number of frames

What this player models, and how sure each part is (OBS observed on the Renode Rhythm,
INF our guess, see the CC table in docs/RHYTHM_DSP_LINK.md):

- a note-on restarts the track's one voice; a note-off on a one-shot sample does nothing (OBS)
- the note shifts the pitch in semitones from 60 (OBS); CC 21 shifts it by (value - 64)
  semitones, clamped to 4..124 as the firmware does (OBS clamp, INF scale)
- CC 8 picks the track's sample slot (OBS), CC 29 level (OBS, INF curve), CC 30 pan (OBS,
  INF equal-power law), CC 26 high-pass and CC 27 low-pass filters with CC 28 resonance:
  separate filters, as the Circuit Rhythm programmer's reference v5.2 lists them, with
  CC 26 at 0 and CC 27 at 127 open (the CCs from the reference, INF cutoff curves)
- start, length, distortion, reverb and delay are not modelled; neither are the Track 8
  engines (303, Rings and the others), which wait for the sound-chip work
- NativeSequencer plays the native pattern rows (the ones Buddy Grid writes) on the clock

Stdlib only: CI has no numpy.
"""
import array
import math
import struct

RATE = 48046.875          # the DSP's frame rate: 32-frame blocks of about 0.666 ms
HPF_CC, LPF_CC, RESONANCE_CC, PITCH_CC, SLOT_CC, LEVEL_CC, PAN_CC = 26, 27, 28, 21, 8, 29, 30
FILTER_CC = LPF_CC          # the name before the two filters were split


def read_wav(data):
    """(rate, mono samples as floats -1..1) from a 16-bit PCM WAV; stereo is mixed to mono."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV")
    at, rate, channels, pcm = 12, 44100, 1, b""
    while at + 8 <= len(data):
        kind, size = data[at:at + 4], struct.unpack_from("<I", data, at + 4)[0]
        body = data[at + 8:at + 8 + size]
        if kind == b"fmt ":
            _, channels, rate = struct.unpack_from("<HHI", body)
        elif kind == b"data":
            pcm = body
        at += 8 + size + (size & 1)
    samples = array.array("h", pcm[:len(pcm) // 2 * 2])
    if channels == 2:
        samples = array.array("h", ((samples[i] + samples[i + 1]) // 2 for i in range(0, len(samples) - 1, 2)))
    return rate, [s / 32768.0 for s in samples]


class Track:
    def __init__(self):
        self.slot, self.level, self.pan, self.pitch = 0, 100, 64, 64
        self.cutoff, self.highpass, self.resonance = 127, 0, 0
        self.voice = None          # [sample, position, step, gain]
        self.low = self.band = 0.0          # the low-pass filter's state
        self.hlow = self.hband = 0.0        # the high-pass filter's state


class RhythmVoices:
    """Eight tracks of sample playback. samples: {slot: WAV bytes} for the loaded pack;
    slots and levels: the project's sample slot and saved level for each track."""

    def __init__(self, samples, slots=(), levels=()):
        self.samples = {}
        for slot, data in samples.items():
            try:
                self.samples[slot] = read_wav(data)
            except (ValueError, struct.error):
                pass
        self.tracks = [Track() for _ in range(8)]
        for t, slot in enumerate(slots):
            self.tracks[t].slot = slot
        for t, level in enumerate(levels):
            self.tracks[t].level = level  # zero is a saved silent level, not a missing value
        self.played = []           # (track, slot, note, velocity) for each voice started

    @classmethod
    def from_card(cls, card):
        """From tools/rhythm_card.py's SyntheticCard: its pack's samples and its project's
        slots and levels."""
        from rhythm_card import SLOTS_AT, VOLUME_AT, TRACK_STRIDE
        image = next(iter(card.projects.values()))[1] if card.projects else b""
        slots = [image[SLOTS_AT + t] for t in range(8)] if image else ()
        levels = [image[VOLUME_AT + TRACK_STRIDE * t] for t in range(8)] if image else ()
        return cls({slot: data for slot, (_, data) in card.samples.items()}, slots, levels)

    # --- what the Rhythm receives ------------------------------------------------
    def note_on(self, track, note, velocity):
        if not velocity:
            return self.note_off(track, note)
        t = self.tracks[track]
        sample = self.samples.get(t.slot)
        if sample is None:
            return
        rate, data = sample
        semis = (note - 60) + (t.pitch - 64)
        t.voice = [data, 0.0, rate / RATE * 2 ** (semis / 12), velocity / 127]
        t.low = t.band = 0.0
        self.played.append((track, t.slot, note, velocity))

    def note_off(self, track, note):
        """One-shot samples play to their end."""

    def cc(self, track, number, value):
        t = self.tracks[track]
        if number == SLOT_CC:
            t.slot, t.voice = value, None      # the firmware stops the track first
        elif number == LEVEL_CC:
            t.level = value
        elif number == PAN_CC:
            t.pan = value
        elif number == PITCH_CC:
            t.pitch = min(124, max(4, value))
        elif number == LPF_CC:
            t.cutoff = value
        elif number == HPF_CC:
            t.highpass = value
        elif number == RESONANCE_CC:
            t.resonance = value

    def midi(self, msg, channels=tuple(range(8))):
        """A channel message on the Rhythm's MIDI input; channels: each track's channel (0-15)."""
        if not msg or msg[0] < 0x80 or msg[0] >= 0xF0 or (msg[0] & 15) not in channels:
            return
        track, kind = channels.index(msg[0] & 15), msg[0] & 0xF0
        if kind == 0x90 and len(msg) > 2:
            self.note_on(track, msg[1], msg[2])
        elif kind == 0x80 and len(msg) > 1:
            self.note_off(track, msg[1])
        elif kind == 0xB0 and len(msg) > 2:
            self.cc(track, msg[1], msg[2])

    # --- audio -------------------------------------------------------------------
    def sounding(self):
        return any(t.voice for t in self.tracks)

    def render(self, frames):
        """The next frames of output, 16-bit little-endian stereo."""
        if not self.sounding():
            return bytes(4 * frames)
        left, right = [0.0] * frames, [0.0] * frames
        for t in self.tracks:
            if t.voice:
                self._play(t, left, right, frames)
        out = array.array("h", bytes(4 * frames))
        for i in range(frames):
            out[2 * i] = max(-32768, min(32767, int(left[i] * 32767)))
            out[2 * i + 1] = max(-32768, min(32767, int(right[i] * 32767)))
        return out.tobytes()

    def _play(self, t, left, right, frames):
        data, pos, step, velocity = t.voice
        gain = velocity * (t.level / 127) ** 2
        angle = t.pan / 127 * math.pi / 2
        gl, gr = gain * math.cos(angle), gain * math.sin(angle)
        # Two state-variable filters in a row: a low-pass (open at 127) and a high-pass (open at 0).
        lp, hp = t.cutoff < 127, t.highpass > 0
        f = 2 * math.sin(math.pi * min(80 * 2 ** (t.cutoff / 127 * 8), RATE / 6) / RATE)    # 80 Hz .. 20 kHz
        fh = 2 * math.sin(math.pi * min(20 * 2 ** (t.highpass / 127 * 9), RATE / 6) / RATE)  # 20 Hz .. 10 kHz
        q = 1.0 - t.resonance / 127 * 0.9
        low, band, hlow, hband, end = t.low, t.band, t.hlow, t.hband, len(data) - 1
        for i in range(frames):
            at = int(pos)
            if at >= end:
                t.voice = None
                break
            frac = pos - at
            x = data[at] + (data[at + 1] - data[at]) * frac
            pos += step
            if lp:
                low += f * band
                band += f * (x - low - q * band)
                x = low
            if hp:
                hlow += fh * hband
                high = x - hlow - q * hband
                hband += fh * high
                x = high
            left[i] += x * gl
            right[i] += x * gr
        else:
            t.voice[1] = pos
        t.low, t.band, t.hlow, t.hband = low, band, hlow, hband


class RecordedVoices:
    """RhythmVoices' interface over a recording of the Rhythm, such as the emulated sound chip's output that
    tools/rhythm-renode/dsp_live_wav.py puts on the main chip's clock: render() plays it forward from start_frame,
    and the notes and CCs only go into played and events. It sounds right only for the MIDI it was made from
    (a dsp_trace.py scenario), so its use is comparing the sample player with the real sound program."""

    def __init__(self, pcm, start_frame=0):
        self.pcm, self.at = pcm, 4 * start_frame   # 16-bit little-endian stereo at RATE
        self.samples = {}          # the walk-through adds takes here; a recording has them already
        self.played = []           # (track, None, note, velocity) for each note-on
        self.events = []           # every message, as RhythmVoices would act on it

    @classmethod
    def from_wav(cls, data, start_ms=0.0):
        """From a 16-bit stereo WAV at RATE (dsp_live_wav.py --out), starting start_ms into it."""
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise ValueError("not a WAV")
        at, pcm, fmt = 12, b"", None
        while at + 8 <= len(data):
            kind, size = data[at:at + 4], struct.unpack_from("<I", data, at + 4)[0]
            if kind == b"fmt ":
                fmt = struct.unpack_from("<HHIIHH", data, at + 8)
            elif kind == b"data":
                pcm = data[at + 8:at + 8 + size]
            at += 8 + size + (size & 1)
        if not fmt or fmt[1] != 2 or fmt[5] != 16 or abs(fmt[2] - RATE) > 1:
            raise ValueError("expected 16-bit stereo at the Rhythm's rate")
        return cls(pcm, int(start_ms * RATE / 1000))

    def note_on(self, track, note, velocity):
        self.events.append(("note_on", track, note, velocity))
        if velocity:
            self.played.append((track, None, note, velocity))

    def note_off(self, track, note):
        self.events.append(("note_off", track, note))

    def cc(self, track, number, value):
        self.events.append(("cc", track, number, value))

    def midi(self, msg, channels=tuple(range(8))):
        RhythmVoices.midi(self, msg, channels)

    def sounding(self):
        return self.at < len(self.pcm)

    def render(self, frames):
        """The next frames of the recording, silence past its end."""
        out = self.pcm[self.at:self.at + 4 * frames]
        self.at += 4 * frames
        return out + bytes(4 * frames - len(out))


def wav_bytes(pcm, rate=RATE):
    """A 16-bit stereo WAV around rendered frames. The header holds the rate rounded to whole Hz."""
    rate = round(rate)
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 2, rate, rate * 4, 4, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


def peak_db(pcm):
    """The loudest sample in rendered frames, dBFS."""
    samples = array.array("h", pcm)
    top = max((abs(s) for s in samples), default=0)
    return 20 * math.log10(top / 32768) if top else -180.0


class NativeSequencer:
    """The Rhythm's own sequencer, as far as the test hub needs it: on each sixteenth of the
    clock it plays the native pattern step of every track. rows: {track: 160 bytes}, 32 steps
    of 5 bytes (pitch, on, velocity, gate, flags), the layout Buddy Grid writes (rhythm-companion/
    grid.c write_step: a drum hit is pitch 72, which plays the sample as recorded, note 60);
    ends: {track: last step}, 15 when unset. Swing, probabilities, micro-steps and per-step
    parameter locks are not modelled."""

    PULSES_PER_STEP = 6           # 24 MIDI clocks a quarter note

    def __init__(self):
        self.pulses = 0

    def start(self):
        self.pulses = 0

    def pulse(self, rows, ends):
        """One MIDI clock; returns the (track, note, velocity) the step starts, if any."""
        at, self.pulses = self.pulses, self.pulses + 1
        if at % self.PULSES_PER_STEP:
            return []
        played = []
        for track, row in sorted(rows.items()):
            step = (at // self.PULSES_PER_STEP) % (ends.get(track, 15) + 1)
            pitch, on, velocity = row[5 * step:5 * step + 3]
            if on and velocity:
                played.append((track, max(0, min(127, pitch - 12)), velocity))
        return played
