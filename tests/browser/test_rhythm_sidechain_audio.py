"""Stock Side Chain is per destination, driven by sample onset, and saved."""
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
class RhythmSideChain(unittest.TestCase):
    def test_panel_projects_and_pcm(self):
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
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + """
                            window.sideProbe={tracks:()=>tracks,async pcm({
                              preset=7,source=0,reverse=false,twice=false,muted=false,cancel=false,stock=true,disable=false,
                            }={}){
                              const rate=48000,c=new OfflineAudioContext(2,rate*.8,rate);
                              const probe=new rig.constructor({stockSampleTuning:()=>stock,sideChainSourceActive:()=>!muted});
                              probe.ctx=c;probe.filter=c.createGain();probe.filter.connect(c.destination);
                              const patch=[64,0,127,64,0,0,127,0];
                              const tone=c.createBuffer(1,rate*.78,rate), pcm=tone.getChannelData(0);
                              for(let i=0;i<pcm.length;i++)pcm[i]=.3*Math.sin(i/rate*2*Math.PI*220);
                              probe.drums=[tone,tone,tone];
                              probe.setRhythmMix(0,{volume:0});
                              probe.setRhythmMix(1,{pan:-1});
                              probe.setRhythmMix(2,{pan:1});
                              probe.setRhythmSideChain(1,{source,preset});
                              probe.drum(1,100,.02,patch,1);
                              probe.drum(2,100,.02,patch,2);
                              const trigger=at=>probe.drum(0,100,at,patch,0);
                              if(twice&&reverse)trigger(.28);
                              const first=trigger(.12);
                              if(twice&&!reverse)trigger(.28);
                              if(cancel)probe.cancelDrum(first);
                              const disabled=disable?c.suspend(.08).then(()=>{
                                probe.setRhythmSideChain(1,{source,preset:0});return c.resume();
                              }):null;
                              const rendered=await c.startRendering();
                              await disabled;
                              return Array.from({length:2},(_,i)=>[.065,.132,.22,.30,.50,.67].map(t=>{
                                const data=rendered.getChannelData(i).subarray(t*rate,(t+.010)*rate);
                                return Math.sqrt(data.reduce((sum,x)=>sum+x*x,0)/data.length);
                              }));
                            }};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    fx=page.locator("#fxView")
                    fx.click(modifiers=["Shift"])
                    grid=page.get_by_role("group",name="Rhythm Side Chain pads")
                    expect(grid).to_be_visible()
                    expect(grid.get_by_role("button",name="Track 2 Off",exact=True)).to_have_attribute("aria-pressed","true")
                    def select(label):
                        grid.get_by_role("button",name=label,exact=True).click()
                    select("Track 2 preset 7")
                    select("Trigger track 1")
                    expect(grid.get_by_role("button",name="Trigger track 1",exact=True)).to_have_attribute("aria-pressed","true")
                    page.locator("#second").click()
                    expect(grid.get_by_role("button",name="Track 4 Off",exact=True)).to_be_visible()
                    select("Track 4 preset 2")
                    select("Trigger track 3")
                    page.locator("#save").click()
                    select("Track 4 Off")
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("sideProbe.tracks().map(t=>t.sideChainPreset??0)"),[0,7,0,2,0,0,0,0])
                    self.assertEqual(page.evaluate("sideProbe.tracks()[3].sideChainSource"),2)
                    fx.click()
                    expect(page.get_by_role("group",name="Rhythm Track FX pads")).to_be_visible()
                    fx.click()
                    expect(grid).to_be_visible()
                    fx.click()
                    expect(page.get_by_role("group",name="Rhythm Track FX pads")).to_be_visible()

                    def pcm(**options):
                        return page.evaluate("opts=>sideProbe.pcm(opts)",options)

                    strong=pcm()
                    off=pcm(preset=0)
                    light=pcm(preset=1)
                    self.assertAlmostEqual(strong[0][0],off[0][0],delta=.002)
                    self.assertLess(strong[0][1],light[0][1]*.5)
                    self.assertLess(light[0][1],off[0][1]*.96)
                    self.assertGreater(strong[0][2],strong[0][1]*1.5)
                    self.assertAlmostEqual(strong[0][4],off[0][4],delta=.002)
                    for i in range(6):
                        self.assertAlmostEqual(strong[1][i],off[1][i],delta=.002)
                    for options in [dict(source=3),dict(muted=True),dict(cancel=True),dict(stock=False),
                                    dict(disable=True)]:
                        bypass=pcm(**options)
                        for x,y in zip(bypass[0],off[0]):
                            self.assertAlmostEqual(x,y,delta=.002)
                    a,b=pcm(twice=True),pcm(twice=True,reverse=True)
                    for x,y in zip(a[0],b[0]):
                        self.assertAlmostEqual(x,y,delta=.002)
                    self.assertLess(a[0][3],strong[0][3]*.6)
                    self.assertAlmostEqual(a[0][5],off[0][5],delta=.002)
                    depths=[pcm(preset=p)[0][1] for p in range(1,8)]
                    self.assertTrue(all(soft>hard for soft,hard in zip(depths,depths[1:])))
            finally:
                server.shutdown()
                thread.join(timeout=2)


class SideChainSnapshot(unittest.TestCase):
    def test_card_round_trip_rejects_invalid_sources_and_presets(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern=backbeat()
            pattern["tracks"][1].update(sideChainPreset=7,sideChainSource=0)
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            for field,value in [("sideChainSource",8),("sideChainPreset",True),("sideChainPreset",9)]:
                broken=backbeat()
                broken["tracks"][1][field]=value
                with self.assertRaises(HTTPError) as invalid:
                    call(url,broken)
                self.assertEqual(invalid.exception.code,400)
            self.assertEqual(call(url)["pattern"],pattern)
