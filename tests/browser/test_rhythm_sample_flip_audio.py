"""Stock Sample Flip assigns one step without moving the track sound."""
import os
import tempfile
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

from test_rhythm_mixer_mute_audio import QuietServer
from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmSampleFlip(unittest.TestCase):
    def test_manual_flip_pcm_copy_clear_mutate_and_reload(self):
        from playwright.sync_api import expect, sync_playwright

        web=Path(__file__).resolve().parents[2]/"web"
        with ThreadingHTTPServer(("127.0.0.1",0),partial(QuietServer,directory=str(web))) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"],
                ) as browser:
                    page=browser.new_page()

                    def instrument(route):
                        response=route.fetch()
                        source=response.text().replace("Math.random()*(i+1)","0*(i+1)",1)
                        route.fulfill(response=response,body=source+"""
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            steps[0].on=true;
                            for(const i of [0,1])steps[stride+i]={on:true,velocity:83,repeats:1,gate:4};
                            $("tempo").value=240;render();
                            const hits=[],play=rig.drum.bind(rig);
                            rig.drum=(...a)=>{if(clock!==null)hits.push({tick:nextTick,args:a});return play(...a);};
                            window.flipProbe={hits,steps:()=>steps,tracks:()=>tracks,async hz(args){
                              const rate=48000,c=new OfflineAudioContext(1,rate*.15,rate);
                              const probe=new rig.constructor({stockSampleTuning:()=>true});
                              probe.ctx=c;probe.filter=c.createGain();probe.filter.connect(c.destination);
                              probe.drums=Array.from({length:8},(_,i)=>{
                                const sample=c.createBuffer(1,rate*.12,rate),data=sample.getChannelData(0);
                                for(let j=0;j<data.length;j++)data[j]=.4*Math.sin(j/rate*2*Math.PI*(220+i*110));
                                return sample;
                              });
                              probe.drum(args[0],args[1],0,args[3],args[4],args[5]);
                              const pcm=(await c.startRendering()).getChannelData(0),cross=[];
                              for(let i=481;i<1800;i++)if(pcm[i]>=0&&pcm[i-1]<0)
                                cross.push(i-1-pcm[i-1]/(pcm[i]-pcm[i-1]));
                              return (cross.length-1)*rate/(cross.at(-1)-cross[0]);
                            }};
                        """)

                    page.route("**/lab.js",instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    page.locator("#sampleKey").click()
                    grid=page.get_by_role("group",name="Rhythm Sample pads")
                    expect(grid).to_be_visible()
                    clap=grid.get_by_role("button",name="Sample Clap",exact=True)
                    step=lambda i:grid.locator(f'[data-sample-step="{i}"]')
                    expect(step(1)).to_have_attribute("data-sample-flipped","false")

                    clap.hover()
                    page.mouse.down()
                    step(1).press("Enter")
                    page.mouse.up()
                    expect(step(1)).to_have_attribute("data-sample-flipped","true")
                    self.assertEqual(page.evaluate("flipProbe.steps()[64]"),
                                     {"on":True,"velocity":83,"repeats":1,"gate":4,"sampleFlip":5})
                    self.assertEqual(page.evaluate("flipProbe.tracks()[1].sound"),1)
                    self.assertIsNone(page.evaluate("localStorage.getItem('circuitbuddy.pattern.v3')"))

                    play=page.locator("#play")
                    play.click()
                    page.wait_for_function("flipProbe.hits.some(h=>h.tick===1&&h.args[4]===1)")
                    play.click()
                    notes=page.evaluate("flipProbe.hits.slice(0,3)")
                    self.assertEqual([(h["tick"],h["args"][4],h["args"][0]) for h in notes],
                                     [(0,0,0),(0,1,5),(1,1,1)])
                    for observed,expected in zip(notes,[220,770,330]):
                        self.assertAlmostEqual(page.evaluate("a=>flipProbe.hz(a)",observed["args"]),expected,delta=1)

                    grid.get_by_role("button",name="Sample Bass",exact=True).click()
                    self.assertEqual(page.evaluate("flipProbe.tracks()[1].sound"),4)
                    self.assertEqual(page.evaluate("flipProbe.steps()[64].sampleFlip"),5)
                    dup=page.locator("#duplicateKey")
                    dup.hover()
                    page.mouse.down()
                    step(1).press("Enter")
                    step(2).press("Enter")
                    page.mouse.up()
                    expect(step(2)).to_have_attribute("data-sample-flipped","true")
                    self.assertEqual(page.evaluate("flipProbe.steps()[65].sampleFlip"),5)
                    clear=page.locator("#clearKey")
                    clear.hover()
                    page.mouse.down()
                    step(2).press("Enter")
                    page.mouse.up()
                    self.assertEqual(page.evaluate("flipProbe.steps()[65]"),{"on":False,"velocity":96,"repeats":1})
                    dup.press("Shift+Enter")
                    expect(step(16)).to_have_attribute("data-sample-flipped","true")
                    self.assertEqual(page.evaluate("flipProbe.steps()[79].sampleFlip"),5)
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("flipProbe.steps()[79].sampleFlip"),5)
                    self.assertEqual(page.evaluate("flipProbe.tracks()[1].sound"),4)

                    # Switching windows can swallow keyup while Sample keeps DOM focus.
                    sample = page.locator("#sampleKey")
                    sample.focus()
                    sample.dispatch_event("keydown", {"key": " ", "code": "Space"})
                    expect(grid).to_be_visible()
                    page.evaluate("window.dispatchEvent(new Event('blur'))")
                    page.keyboard.press("Shift+Space")
                    expect(page.get_by_role("group", name="Sample Playback Mode")).to_be_visible(timeout=1500)
                    self.assertEqual(page.evaluate("flipProbe.steps()[79].sampleFlip"),5)
            finally:
                server.shutdown()
                thread.join(timeout=2)


class SampleFlipSnapshot(unittest.TestCase):
    def test_card_keeps_only_valid_sample_flip_indices(self):
        with tempfile.TemporaryDirectory() as card,running(card) as url:
            pattern=backbeat()
            pattern["steps"][0]["sampleFlip"]=7
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            for index in [8,-1,True,"0"]:
                broken=backbeat()
                broken["steps"][0]["sampleFlip"]=index
                with self.assertRaises(HTTPError) as invalid:
                    call(url,broken)
                self.assertEqual(invalid.exception.code,400)
            self.assertEqual(call(url)["pattern"],pattern)
