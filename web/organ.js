export const registrations = ["Flute", "Warm", "Gospel", "Full"];
export const defaultOrgan = Object.freeze({stops:1, speed:0});

// Load only on an Organ audition. Each key owns its release token even if
// another input plays the same pitch or all eight voices have been claimed.
export async function connectOrgan(ctx, output) {
  const [module] = await Promise.all([
    fetch(new URL("./organ.wasm", import.meta.url)).then(async response => {
      if (!response.ok) throw new Error("Organ audio could not load");
      return WebAssembly.compile(await response.arrayBuffer());
    }),
    ctx.audioWorklet.addModule(new URL("./organ-worklet.js", import.meta.url)),
  ]);
  const node = new AudioWorkletNode(ctx, "buddy-organ", {
    numberOfInputs:0, outputChannelCount:[2], processorOptions:{module},
  });
  node.connect(output);
  let token = 0;
  return {
    schedule(at,events){node.port.postMessage({type:"step",frame:Math.round(at*ctx.sampleRate),events});},
    stopLoop(){node.port.postMessage({type:"stopLoop"});},
    set(patch) { node.port.postMessage({type:"patch", ...patch}); },
    start(note, velocity) {
      const id = ++token >>> 0;
      node.port.postMessage({type:"on", id, note, velocity});
      return () => node.port.postMessage({type:"off", id});
    }
  };
}
