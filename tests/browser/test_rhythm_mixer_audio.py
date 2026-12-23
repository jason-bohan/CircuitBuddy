"""Opt-in PCM verification using Chromium, not an imitation of Web Audio.

    CB_BROWSER_RHYTHM_MIXER_TEST=1 python -m unittest discover -s tests -p test_rhythm_mixer_audio.py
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


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium PCM test")
class TestRhythmMixerAudio(unittest.TestCase):
    def test_actual_stereo_samples_and_live_fader(self):
        from playwright.sync_api import sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    results = page.evaluate("""async () => {
                      const {AudioRig} = await import('/audio.js');
                      const vars = [64,0,127,64,0,0,127,0], rate = 48000;
                      async function render({hits=[], mixer=[], glide=false, dry=false}={}) {
                        const ctx = new OfflineAudioContext(2,rate,rate), rig = new AudioRig();
                        rig.ctx = ctx; rig.filter = ctx.destination;
                        // Keep the tone alive through the complete one-second render.
                        // onended disconnects the filters asynchronously; comparing two
                        // independently truncated tails would test callback scheduling,
                        // not lane isolation. The full-buffer equality stays exact.
                        const sample = ctx.createBuffer(1,rate*2,rate), data=sample.getChannelData(0);
                        for (let i=0;i<data.length;i++) data[i]=.2*Math.sin(i*2*Math.PI*440/rate);
                        rig.drums=[sample]; // every hit, on any lane, reads the exact same sample
                        for (const [lane,mix] of mixer) rig.setRhythmMix(lane,mix);
                        if (dry) {
                          // Stand-in for synth output, on the same direct path as Rings/Organ.
                          const synth=ctx.createBufferSource();
                          synth.buffer=sample; synth.connect(rig.filter); synth.start(.03);
                        }
                        for (const [at,lane] of hits) rig.drum(0,127,at,vars,lane);
                        if (glide) ctx.suspend(.2).then(() => {
                          rig.setRhythmMix(1,{volume:0});
                          return ctx.resume();
                        });
                        return ctx.startRendering();
                      }
                      const eps = (a,b,from=0,to=a.length) => {
                        let result=0;
                        for (let c=0;c<2;c++) {
                          const p=a.getChannelData(c),q=b.getChannelData(c);
                          for (let i=from;i<to;i++) result=Math.max(result,Math.abs(p[i]-q[i]));
                        }
                        return result;
                      };
                      function rms(buf,c,from,to) {
                        let energy=0;
                        const x=buf.getChannelData(c), start=Math.floor(from*rate), end=Math.floor(to*rate);
                        for(let i=start;i<end;i++) energy+=x[i]*x[i];
                        return Math.sqrt(energy/(end-start));
                      }
                      const left={volume:100,pan:-1},right={volume:100,pan:1};
                      const [legacy,center,pan,mute,half,dry,dryWithLanes,smooth]=await Promise.all([
                        render({hits:[[.03,undefined]]}),
                        render({hits:[[.03,3]]}),
                        render({hits:[[.03,0],[.2,1]],mixer:[[0,left],[1,right]]}),
                        render({hits:[[.03,0],[.2,1]],mixer:[[0,left],[1,{...right,volume:0}]]}),
                        render({hits:[[.03,0],[.2,1]],mixer:[[0,left],[1,{...right,volume:50}]]}),
                        render({dry:true}),
                        render({dry:true,hits:[[.03,1]],mixer:[[1,{volume:0,pan:1}]]}),
                        render({hits:[[.03,0],[.03,1]],mixer:[[0,left],[1,right]],glide:true}),
                      ]);
                      const [glideL,glideR]=[0,1].map(c=>[
                        rms(smooth,c,.15,.175),rms(smooth,c,.205,.21),rms(smooth,c,.35,.40)
                      ]);
                      return {
                        centerError:eps(legacy,center),
                        legacyLevel:rms(legacy,0,.08,.12),
                        panLeftBeforeRight:rms(pan,0,.07,.12),
                        panRightBeforeRight:rms(pan,1,.07,.12),
                        panRightOverlap:rms(pan,1,.25,.35),
                        muteRightOverlap:rms(mute,1,.25,.35),
                        halfRightOverlap:rms(half,1,.25,.35),
                        leftChange:Math.max(
                          ...pan.getChannelData(0).map((v,i)=>Math.abs(v-mute.getChannelData(0)[i]))
                        ),
                        dryError:eps(dry,dryWithLanes),
                        glideL,glideR,
                      };
                    }""")
            finally:
                server.shutdown()
                thread.join(timeout=2)

        msg = str(results)
        self.assertGreater(results["legacyLevel"], 0.05, msg)
        self.assertLess(results["centerError"], 1e-6, msg)
        self.assertGreater(results["panLeftBeforeRight"], 0.05, msg)
        self.assertLess(results["panRightBeforeRight"], 1e-6, msg)
        self.assertGreater(results["panRightOverlap"], 0.05, msg)
        self.assertLess(results["muteRightOverlap"], 1e-6, msg)
        self.assertAlmostEqual(results["halfRightOverlap"] / results["panRightOverlap"], 0.5, places=5, msg=msg)
        self.assertLess(results["leftChange"], 1e-6, msg)
        self.assertLess(results["dryError"], 1e-6, msg)
        left, right = results["glideL"], results["glideR"]
        self.assertAlmostEqual(left[-1] / left[0], 1, places=3, msg=msg)
        self.assertGreater(right[0], 0.05, msg)
        self.assertGreater(right[1], right[0] * 0.1, msg)
        self.assertLess(right[1], right[0] * 0.9, msg)
        self.assertLess(right[-1], right[0] * 0.001, msg)
