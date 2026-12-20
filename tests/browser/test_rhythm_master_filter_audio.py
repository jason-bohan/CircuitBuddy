"""Master Filter in the browser rig (contract row STK-05), measured as PCM in Chromium.

    CB_BROWSER_RHYTHM_MIXER_TEST=1 python -m unittest discover -s tests/browser -p test_rhythm_master_filter_audio.py

Centre is dry, turning left removes highs, turning right removes lows, and returning to the
centre is dry again. The filter sits on the whole output, so every lane passes through it.
"""
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class QuietServer(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


RENDER = """async () => {
  const {AudioRig} = await import('/audio.js'), rate = 48000;
  // One second of a source through the rig's real master filter; steady state is read from 0.6 s.
  async function run(source, filt, {back=false, lane}={}) {
    const ctx = new OfflineAudioContext(1, rate, rate), rig = new AudioRig();
    rig.ctx = ctx; rig.filter = ctx.createBiquadFilter();
    rig.output = ctx.createGain(); rig.input = ctx.createGain();
    rig.filter.connect(ctx.destination);
    rig.master(75, filt, false);
    const buf = ctx.createBuffer(1, rate, rate), d = buf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = source(i);
    let input = rig.filter;
    if (lane !== undefined) input = rig.rhythmMixer.input(ctx, rig.filter, lane);
    const src = ctx.createBufferSource(); src.buffer = buf; src.connect(input); src.start(0);
    if (back) ctx.suspend(.2).then(() => { rig.master(75, 0, false); return ctx.resume(); });
    const out = (await ctx.startRendering()).getChannelData(0);
    let err = 0, energy = 0, ref = 0;
    for (let i = Math.floor(.6 * rate); i < rate; i++) {
      err = Math.max(err, Math.abs(out[i] - d[i])); energy += out[i] * out[i]; ref += d[i] * d[i];
    }
    return {err, ratio: Math.sqrt(energy / ref)};
  }
  let seed = 1;
  const noise = () => { seed = (seed * 16807) % 2147483647; return (seed / 2147483647 - .5) * .5; };
  const sine = hz => i => .3 * Math.sin(2 * Math.PI * hz * i / rate);
  const low = sine(100), high = sine(8000);
  return {
    centreNoise: await run(noise, 0),
    centreHigh: await run(high, 0),
    backToCentre: await run(noise, -48, {back: true}),
    leftLow: await run(low, -48), leftHigh: await run(high, -48),
    rightLow: await run(low, 48), rightHigh: await run(high, 48),
    laneLeftHigh: await run(high, -48, {lane: 5}),
  };
}"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium PCM test")
class TestRhythmMasterFilter(unittest.TestCase):
    def test_centre_is_dry_left_removes_highs_right_removes_lows(self):
        from playwright.sync_api import sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None, args=["--mute-audio"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    r = page.evaluate(RENDER)
            finally:
                server.shutdown()
                thread.join(timeout=2)

        msg = str(r)
        self.assertLess(r["centreNoise"]["err"], 1e-6, "centre is dry: " + msg)
        self.assertLess(r["centreHigh"]["err"], 1e-6, "centre keeps the highs: " + msg)
        self.assertLess(r["backToCentre"]["err"], 1e-6, "returning to centre is dry again: " + msg)
        self.assertGreater(r["leftLow"]["ratio"], .7, msg)
        self.assertLess(r["leftHigh"]["ratio"], .05, "left removes highs: " + msg)
        self.assertLess(r["rightLow"]["ratio"], .1, "right removes lows: " + msg)
        self.assertGreater(r["rightHigh"]["ratio"], .7, msg)
        self.assertLess(r["laneLeftHigh"]["ratio"], .05, "a Rhythm lane goes through it too: " + msg)


if __name__ == "__main__":
    unittest.main()
