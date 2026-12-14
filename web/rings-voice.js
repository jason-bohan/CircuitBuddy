const roots = [48, 54, 60, 66, 72, 78, 84];
const polyphony = 4;
const stealFade = 0.005;

export function decodeRingsSamples(ctx) {
  return Promise.all(roots.map(async root => {
    const url = new URL(`./rings-audio/${root}.wav`, import.meta.url);
    try {
      const response = await fetch(url);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await ctx.decodeAudioData(await response.arrayBuffer());
    } catch (cause) {
      throw new Error(`Could not load Rings sample ${root}.wav: ${cause.message}`, {cause});
    }
  }));
}

export async function loadRings(ctx, destination, bank = decodeRingsSamples(ctx)) {
  const samples = await bank;

  // Insertion order gives the age of each pluck, even for simultaneous attacks.
  const voices = new Set();
  const connected = new Set(); // Includes outgoing voices during their short steal fade.

  function disconnect(voice) {
    voices.delete(voice);
    connected.delete(voice);
    voice.source.onended = null;
    voice.source.disconnect();
    voice.gain.disconnect();
  }

  function steal(voice, now) {
    voices.delete(voice);
    if (now <= voice.start) {
      // Its predecessor may still be fading. Reuse the reserved attack time.
      voice.source.stop(now);
      disconnect(voice);
      return voice.start;
    }
    const end = now + stealFade;
    voice.gain.gain.setValueAtTime(voice.level, now);
    voice.gain.gain.linearRampToValueAtTime(0, end);
    voice.source.stop(end);
    return end;
  }

  function noteOff(id) {
    for (const voice of voices) {
      if (voice.id === id) voice.held = false;
    }
  }

  // A sequenced gate damps its string. Live keys keep the natural pluck release.
  function endGate(id, when = ctx.currentTime) {
    for (const voice of voices) {
      if (voice.id === id) steal(voice, Math.max(ctx.currentTime, when));
    }
  }

  function noteOn(id, pitch, velocity = 100, when = ctx.currentTime) {
    if (!Number.isFinite(velocity) || !Number.isFinite(pitch) || pitch < 0 || pitch > 127) return;
    if (velocity <= 0) return noteOff(id);

    const now = Math.max(ctx.currentTime, when);
    const active = [...voices];
    let victim = active.find(voice => voice.held && voice.id === id);
    if (!victim && active.length === polyphony) {
      victim = active.find(voice => !voice.held) ?? active[0];
    }
    const start = victim ? steal(victim, now) : now;
    const nearest = Math.max(0, Math.min(roots.length - 1, Math.round((pitch - roots[0]) / 6)));
    const source = ctx.createBufferSource();
    const gain = ctx.createGain();
    const level = Math.min(127, velocity) / 100;
    source.buffer = samples[nearest];
    source.playbackRate.value = 2 ** ((pitch - roots[nearest]) / 12);
    gain.gain.value = level;
    source.connect(gain);
    gain.connect(destination);
    const voice = {id, source, gain, level, start, held: true};
    source.onended = () => disconnect(voice);
    voices.add(voice);
    connected.add(voice);
    source.start(start);
  }

  function panic() {
    for (const voice of connected) {
      voice.source.stop(ctx.currentTime);
      disconnect(voice);
    }
  }

  return {noteOn, noteOff, endGate, panic};
}
