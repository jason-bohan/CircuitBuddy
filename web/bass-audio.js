/** Make a new real Bass voice on a caller-owned AudioContext and output bus. */
export async function createBassAudio(context, destination, {
  wasmURL = new URL("./bass.wasm", import.meta.url),
} = {}) {
  let node, readyTimer;
  let error = null;
  const refs = new Map();
  try {
    const response = await fetch(wasmURL);
    if (!response.ok) throw Error("Wasm HTTP " + response.status);
    const module = await WebAssembly.compile(await response.arrayBuffer());
    await context.audioWorklet.addModule(new URL("./bass-worklet.js", import.meta.url));
    node = new AudioWorkletNode(context, "fm1-bass", {
      numberOfInputs: 0, numberOfOutputs: 1, outputChannelCount: [1],
      processorOptions: { module },
    });
    await new Promise((resolve, reject) => {
      const fail = reason => {
        error = Error("Bass audio stopped: " + reason);
        refs.clear();
        node.disconnect();
        reject(error);
      };
      node.onprocessorerror = () => fail("worklet error");
      node.port.onmessage = ({data}) => {
        if (data.ready) resolve();
        else if (data.error) fail(data.error);
      };
      readyTimer = setTimeout(() => fail("worklet did not start"), 5000);
      node.connect(destination);
    });
  } catch (cause) {
    node?.disconnect();
    node?.port.close();
    throw Error("Bass audio could not load", {cause});
  } finally {
    clearTimeout(readyTimer);
  }

  let nextId = 0;
  const value = (v, min, max) => Number.isInteger(v) && v >= min && v <= max;
  const frame = t => {
    if (error) throw error;
    const when = Math.round(t * context.sampleRate);
    if (!Number.isFinite(t) || t < 0 || !Number.isSafeInteger(when))
      throw RangeError("Invalid Bass event time");
    return when;
  };
  return {
    noteOn(pitch, velocity, source, when=context.currentTime) {
      if (!value(pitch, 29, 103) || !value(velocity, 1, 127)
          || (source !== "keys" && source !== "sequencer"))
        throw RangeError("Invalid Bass note/owner");
      if (refs.size >= 128) throw RangeError("Too many held Bass notes");
      const at = frame(when), owner = source === "keys" ? 1 : 2;
      const ref = Object.freeze({});
      const id = ++nextId;
      refs.set(ref, {at, id});
      node.port.postMessage({op:"on", at, id, pitch, velocity, owner});
      return ref;
    },
    noteOff(ref, when=context.currentTime) {
      const at = frame(when), start = refs.get(ref);
      if (!start) return false;
      if (at < start.at) throw RangeError("Bass release precedes its note");
      refs.delete(ref);
      node.port.postMessage({op:"off", at, id:start.id});
      return true;
    },
    setCutoff(cutoff, when=context.currentTime) {
      if (!value(cutoff, 0, 127)) throw RangeError("Invalid Bass Cutoff");
      node.port.postMessage({op:"cutoff", at:frame(when), cutoff});
    },
    setResonance(resonance, when=context.currentTime) {
      if (!value(resonance, 0, 127)) throw RangeError("Invalid Bass Resonance");
      node.port.postMessage({op:"resonance", at:frame(when), resonance});
    },
    dispose() {
      error = Error("Bass audio disposed");
      refs.clear();
      node.port.postMessage({op:"dispose"});
      node.port.close();
      node.disconnect();
    },
  };
}
