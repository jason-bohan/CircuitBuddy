import assert from "node:assert/strict";
import {test} from "node:test";
import {loadRings} from "../../web/rings-voice.js";

function node(fields = {}) {
  return Object.assign({
    connect(to) { this.to = to; },
    disconnect() { this.to = null; }
  }, fields);
}

function context() {
  return {
    currentTime: 1,
    sources: [],
    decodeAudioData: async data => data,
    createGain() {
      return node({gain: {
        setValueAtTime(value, at) { this.initial = [value, at]; },
        linearRampToValueAtTime(value, at) { this.ramp = [value, at]; }
      }});
    },
    createBufferSource() {
      const source = node({
        playbackRate: {},
        start(at) { this.started = at; },
        stop(at) { this.stopped = at; }
      });
      this.sources.push(source);
      return source;
    }
  };
}

function sample(url) {
  const [, root] = url.pathname.match(/\/rings-audio\/(\d+)\.wav$/);
  return {ok: true, arrayBuffer: async () => Number(root)};
}

test("independent plucks, four voices through steals, rapid retriggers and panic", async t => {
  const fetcher = t.mock.method(globalThis, "fetch", sample);
  const ctx = context(), output = node();
  const keys = await loadRings(ctx, output);
  const requested = fetcher.mock.calls.map(call => call.arguments[0].pathname.split("/").pop());
  assert.deepEqual(requested, ["48.wav", "54.wav", "60.wav", "66.wav", "72.wav", "78.wav", "84.wav"]);
  for (const pitch of [60, 66, 73, 84]) keys.noteOn(pitch, pitch, pitch === 73 ? 50 : 100);
  const [low, high, transposed, top] = ctx.sources;
  assert.deepEqual(ctx.sources.map(s => s.buffer), [60, 66, 72, 84]);
  assert(ctx.sources.every(s => s.to.to === output));
  assert.equal(low.to.gain.value, 1);
  assert.equal(transposed.to.gain.value, 0.5);
  assert.equal(transposed.playbackRate.value, 2 ** (1 / 12));

  ctx.currentTime += 0.06;
  keys.noteOff(66);
  assert(ctx.sources.every(s => s.stopped === undefined));
  keys.noteOn("next", 48);
  const next = ctx.sources.at(-1);
  assert(high.stopped > ctx.currentTime && high.stopped < ctx.currentTime + 0.01);
  assert.deepEqual(high.to.gain.ramp, [0, high.stopped]);
  assert.equal(next.started, high.stopped);
  assert.equal(low.stopped, undefined);
  keys.noteOn("next", 54); // A second attack arrives before the stolen voice finishes.
  const replacement = ctx.sources.at(-1);
  assert.equal(next.to, null);
  assert.equal(replacement.started, high.stopped);
  high.onended();
  assert(replacement.to);

  ctx.currentTime += 0.02;
  keys.noteOn("new", 81);
  const newest = ctx.sources.at(-1);
  assert.equal(newest.started, low.stopped); // All four held: steal oldest.
  assert.equal(top.stopped, undefined);
  const connectedGains = ctx.sources.map(s => s.to).filter(Boolean);
  keys.panic(); // Also catches the outgoing low voice and the pending attack.
  keys.panic();
  assert(ctx.sources.every(s => s.to === null));
  assert(connectedGains.every(g => g.to === null));
  assert.equal(low.stopped, ctx.currentTime);
  assert.equal(newest.stopped, ctx.currentTime);

  keys.noteOn("again", 54);
  const again = ctx.sources.at(-1);
  assert.equal(again.started, ctx.currentTime);
  keys.noteOn("again", 54, 0);
  assert.equal(again.stopped, undefined);
  again.onended();
  assert.equal(again.to, null);
  assert.equal(fetcher.mock.callCount(), 7);
});

test("failed fetch or decode identifies the sample and permits a clean retry", async t => {
  const ctx = context(), output = node();
  const fetcher = t.mock.method(globalThis, "fetch", url =>
    url.pathname.endsWith("/60.wav") ? {ok: false, status: 404} : sample(url));
  await assert.rejects(loadRings(ctx, output), /60\.wav: HTTP 404/);
  fetcher.mock.mockImplementation(sample);
  ctx.decodeAudioData = async root => {
    if (root === 66) throw Error("bad PCM");
    return root;
  };
  await assert.rejects(loadRings(ctx, output), /66\.wav: bad PCM/);
  assert.equal(ctx.sources.length, 0);
  ctx.decodeAudioData = async root => root;
  const keys = await loadRings(ctx, output);
  keys.noteOn("retry", 66);
  assert.equal(ctx.sources[0].buffer, 66);
  keys.panic();
});

test("a sequenced gate damps only its own string while a live pluck rings", async t => {
  t.mock.method(globalThis, "fetch", sample);
  const ctx = context(), keys = await loadRings(ctx, node());
  keys.noteOn("short", 62);
  keys.noteOn("long", 65);
  keys.noteOn("live", 69);
  ctx.currentTime += 0.15;
  keys.endGate("short");
  keys.noteOff("live");
  const [short, long, live] = ctx.sources;
  assert.deepEqual(short.to.gain.ramp, [0, short.stopped]);
  assert(short.stopped > ctx.currentTime && short.stopped < ctx.currentTime + 0.01);
  assert.equal(long.stopped, undefined);
  assert.equal(live.stopped, undefined);
  ctx.currentTime += 0.3;
  keys.endGate("long");
  assert(long.stopped > short.stopped + 0.29);
  assert.equal(live.stopped, undefined);
});

test("lookahead attacks and gates use the shared audio clock and stop cancels future notes", async t => {
  t.mock.method(globalThis, "fetch", sample);
  const ctx = context(), keys = await loadRings(ctx, node());
  keys.noteOn("roll", 62, 90, 1.04);
  keys.endGate("roll", 1.64);
  assert.equal(ctx.sources[0].started, 1.04);
  assert.deepEqual(ctx.sources[0].to.gain.ramp, [0, 1.64 + 0.005]);
  keys.noteOn("pending", 66, 90, 1.72);
  keys.panic();
  assert(ctx.sources.every(s => s.stopped === ctx.currentTime));
});
