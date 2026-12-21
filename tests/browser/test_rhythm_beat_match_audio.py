"""Stock Beat Match tunes the playing window to a project division."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from test_rhythm_mixer_mute_audio import QuietServer
from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmBeatMatch(unittest.TestCase):
    def test_loop_duration_manual_tune_and_isolation(self):
        from playwright.sync_api import expect, sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio", "--autoplay-policy=no-user-gesture-required"],
                ) as browser:
                    page = browser.new_page()

                    def instrument(route):
                        r = route.fetch()
                        route.fulfill(response=r, body=r.text() + """
                            const hits=[],original=rig.drum.bind(rig),ready=rig.enable.bind(rig);
                            let fixture=false;
                            const wave=(ctx,seconds)=>{
                              const wav=ctx.createBuffer(1,Math.round(ctx.sampleRate*seconds),ctx.sampleRate);
                              const pcm=wav.getChannelData(0);
                              for(let i=0;i<pcm.length;i++)pcm[i]=.4*Math.sin(i*440*2*Math.PI/ctx.sampleRate);
                              return wav;
                            };
                            rig.enable=async(...args)=>{
                              await ready(...args);
                              if(!fixture){fixture=true;rig.drums[0]=wave(rig.ctx,1.5);rig.drums[1]=wave(rig.ctx,.08);}
                            };
                            rig.drum=(...args)=>{
                              const src=original(...args);
                              hits.push({lane:args[4],sound:args[0],rate:src.playbackRate.value});
                              return src;
                            };
                            $("tempo").value=120;
                            steps=steps.map((step,i)=>({...step,on:i===0||i===stride,repeats:1}));
                            render();
                            window.beatProbe={hits,setup:()=>enable(),state:()=>({tracks,steps}),
                              async seconds(rate){
                                const hz=48000,c=new OfflineAudioContext(1,Math.floor(hz*2.2),hz);
                                const v=new rig.constructor({stockSampleTuning:()=>true,stockBeatMatchRate:()=>rate});
                                v.ctx=c;v.filter=c.createGain();v.filter.connect(c.destination);
                                v.drums=[wave(c,1.5)];
                                v.drum(0,127,0,[64,0,127,64,0,0,127,0],0);
                                const pcm=(await c.startRendering()).getChannelData(0);
                                return pcm.findLastIndex(x=>Math.abs(x)>.02)/hz;
                              }};
                        """)
                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    # Enter Sample Mode before audio has been enabled. The pad
                    # lengths must be ready without needing to hit Play first.
                    sample, play = page.locator("#sampleKey"), page.locator("#play")
                    mode=page.get_by_role("group",name="Sample Playback Mode")
                    faster=mode.get_by_role("button",name="Beat Match shorter",exact=True)
                    slower=mode.get_by_role("button",name="Beat Match longer",exact=True)
                    sample.click(modifiers=["Shift"])
                    expect(faster).to_have_attribute("data-pad","1")
                    expect(slower).to_have_attribute("data-pad","2")
                    expect(faster).to_be_enabled()
                    expect(slower).to_be_enabled()
                    state=page.evaluate("beatProbe.state()")

                    def playback(rate,seconds):
                        n=page.evaluate("beatProbe.hits.length")
                        play.click()
                        page.wait_for_function("n=>beatProbe.hits.slice(n).some(h=>h.lane===1)",arg=n)
                        play.click()
                        sounds=page.evaluate("n=>beatProbe.hits.slice(n).slice(0,2)",n)
                        self.assertEqual([h["lane"] for h in sounds],[0,1])
                        self.assertAlmostEqual(sounds[0]["rate"],rate,places=6)
                        self.assertEqual(sounds[1]["rate"],1)
                        self.assertAlmostEqual(page.evaluate("r=>beatProbe.seconds(r)",rate),seconds,delta=.003)

                    faster.click()
                    expect(faster).to_have_attribute("aria-pressed","true")
                    playback(1.5,1)
                    slower.click()
                    expect(slower).to_have_attribute("aria-pressed","true")
                    playback(.75,2)
                    self.assertEqual(page.evaluate("beatProbe.state().steps"),state["steps"])
                    self.assertEqual(page.evaluate("beatProbe.state().tracks[1]"),state["tracks"][1])
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    page.evaluate("beatProbe.setup()")
                    playback(.75,2)
                    sample.click(modifiers=["Shift"])
                    expect(slower).to_have_attribute("aria-pressed","true")
                    tune=page.get_by_role("slider",name="Tune",exact=True)
                    tune.press("ArrowRight")
                    expect(slower).to_have_attribute("aria-pressed","false")
                    self.assertIsNone(page.evaluate("beatProbe.state().tracks[0].sampleBeatMatch??null"))
                    manual=2**(-24/60)
                    n=page.evaluate("beatProbe.hits.length")
                    play.click()
                    page.wait_for_function("n=>beatProbe.hits.slice(n).some(h=>h.lane===0)",arg=n)
                    play.click()
                    self.assertAlmostEqual(page.evaluate("n=>beatProbe.hits.slice(n).find(h=>h.lane===0).rate",n),
                                           manual,places=6)
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    sample.click(modifiers=["Shift"])
                    expect(faster).to_be_disabled()
                    expect(slower).to_be_disabled()
            finally:
                server.shutdown()
                thread.join()


class BeatMatchSnapshot(unittest.TestCase):
    def test_rejects_invalid_match_and_preserves_valid_tune(self):
        with TemporaryDirectory() as card, running(card) as url:
            match={"sound":0,"direction":"shorter","rate":1.5,"steps":8,"bpm":120}
            pattern=backbeat()
            pattern["tracks"][0]["sampleBeatMatch"]=match
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            for bad in [None, [], {**match,"rate":True}, {**match,"rate":2.01},
                        {**match,"sound":8}, {**match,"steps":12}, {**match,"bpm":0},
                        {**match,"direction":"longer"}]:
                wrong=backbeat()
                wrong["tracks"][0]["sampleBeatMatch"]=bad
                with self.assertRaises(HTTPError) as e:
                    call(url,wrong)
                self.assertEqual(e.exception.code,400)
            self.assertEqual(call(url)["pattern"],pattern)
