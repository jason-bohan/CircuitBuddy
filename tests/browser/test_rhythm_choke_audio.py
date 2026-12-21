"""Sample Mode Choke cuts other grouped lanes at the audible onset."""
import os
import threading
import tempfile
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

from test_rhythm_mixer_mute_audio import QuietServer
from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmChoke(unittest.TestCase):
    def test_stock_choke_panel_routes_and_audio(self):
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
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            steps[0].on=steps[stride+1].on=steps[stride*2].on=true;
                            $("tempo").value=240;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{hits.push([args[4],args[5]?.choke===true]);return drum(...args);};
                            window.chokeProbe={hits,async pcm({inOrder=false,ungroup=false,gate=false,cancel=false,same=false,tie=false,stock=true,stop=false}={}){
                              const rate=48000,ctx=new OfflineAudioContext(3,rate*.3,rate);
                              const probe=new rig.constructor({stockSampleTuning:()=>stock});
                              probe.ctx=ctx;
                              const merge=ctx.createChannelMerger(3);merge.connect(ctx.destination);
                              const outputs=Array.from({length:3},(_,i)=>{
                                const out=ctx.createGain();out.connect(merge,0,i);return out;
                              });
                              probe.rhythmMixer.input=(_ctx,_filter,lane)=>outputs[lane];
                              const wav=(seconds,freq)=>{const buf=ctx.createBuffer(1,seconds*rate,rate);
                                const data=buf.getChannelData(0);
                                for(let i=0;i<data.length;i++)data[i]=.4*Math.sin(2*Math.PI*freq*i/rate);
                                return buf;
                              };
                              probe.drums=[wav(.24,600),wav(.08,900),wav(.24,100)];
                              const patch=[64,0,127,64,0,0,127,0];
                              const hit=(sound,at,lane,playback)=>probe.drum(sound,127,at,patch,lane,playback);
                              const earlier=()=>hit(0,.02,0,{choke:true,mode:gate?"gated":undefined,gateSeconds:.035});
                              const later=()=>hit(1,tie ? .02 : .095,same?0:1,{choke:!ungroup});
                              if(inOrder)earlier();
                              const next=later();
                              if(!inOrder)earlier();
                              if(cancel)probe.cancelDrum(next);
                              hit(2,.02,2);
                              const stopped=stop?ctx.suspend(.075).then(()=>{
                                probe.stopDrums();return ctx.resume();
                              }):null;
                              const rendered=await ctx.startRendering();
                              await stopped;
                              return Array.from({length:3},(_,i)=>[.035,.065,.12,.20].map(t=>{
                                const data=rendered.getChannelData(i).subarray(t*rate,(t+.009)*rate);
                                return Math.sqrt(data.reduce((sum,x)=>sum+x*x,0)/data.length);
                              }));
                            }};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    modes = page.get_by_role("group", name="Sample Playback Mode")
                    sample = page.locator("#sampleKey")
                    choke = modes.get_by_role("button", name="Choke", exact=True)

                    def pcm(**case):
                        return page.evaluate("x=>chokeProbe.pcm(x)", case)

                    # Queue the future sequenced hit before the live hit, just as
                    # the scheduler can. The earlier sound must play until .095.
                    result = pcm()
                    self.assertGreater(result[0][0], .02)
                    self.assertGreater(result[0][1], .02)
                    self.assertLess(result[0][2], .001)
                    self.assertGreater(result[1][2], .02)
                    self.assertGreater(result[2][2], .02)
                    forward = pcm(inOrder=True)
                    for a,b in zip(sum(result, []),sum(forward, [])):
                        self.assertAlmostEqual(a,b,delta=.001)
                    self.assertGreater(pcm(ungroup=True)[0][2], .02)
                    self.assertLess(pcm(gate=True)[0][1], .001)
                    self.assertGreater(pcm(cancel=True)[0][2], .02)
                    self.assertGreater(pcm(same=True)[0][3], .02)
                    self.assertLess(pcm(inOrder=True,tie=True)[0][0], .001)
                    self.assertGreater(pcm(stock=False)[0][2], .02)
                    self.assertTrue(all(lane[2]<.001 for lane in pcm(stop=True)))

                    def mode_view():
                        if not modes.is_visible():
                            sample.click(modifiers=["Shift"])
                        expect(modes).to_be_visible()

                    for lane in (1,2):
                        page.get_by_role("button",name=f"Track {lane}",exact=True).click()
                        mode_view()
                        expect(choke).to_have_attribute("data-pad","29")
                        expect(choke).to_have_attribute("aria-pressed","false")
                        choke.click()
                        expect(choke).to_have_attribute("aria-pressed","true")
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    for lane,member in ((1,True),(2,True),(3,False)):
                        page.get_by_role("button",name=f"Track {lane}",exact=True).click()
                        mode_view()
                        expect(choke).to_have_attribute("aria-pressed",str(member).lower())

                    page.locator("#sampleRecKey").click(modifiers=["Shift"])
                    live=page.get_by_role("group",name="Live Drum Pads")
                    live.get_by_role("button",name="Play Track 1",exact=True).click()
                    live.get_by_role("button",name="Play Track 3",exact=True).click()
                    page.wait_for_function("chokeProbe.hits.length>=2")
                    self.assertEqual(page.evaluate("chokeProbe.hits.slice(0,2)"),[[0,True],[2,False]])
                    live.get_by_role("button",name="Latch repeat rate",exact=True).click()
                    live.get_by_role("button",name="1/32",exact=True).click()
                    hat=live.get_by_role("button",name="Play Track 2",exact=True)
                    hat.hover()
                    page.mouse.down()
                    page.wait_for_function("chokeProbe.hits.filter(h=>h[0]===1).length>=3")
                    page.mouse.up()
                    self.assertTrue(all(h[1] for h in page.evaluate("chokeProbe.hits.filter(h=>h[0]===1)")))
                    page.evaluate("chokeProbe.hits.length=0")
                    play=page.locator("#play")
                    play.click()
                    page.wait_for_function("chokeProbe.hits.some(h=>h[0]===1)")
                    play.click()
                    self.assertEqual(page.evaluate("chokeProbe.hits.slice(0,3)"),[[0,True],[2,False],[1,True]])
            finally:
                server.shutdown()
                thread.join(timeout=2)


class ChokeSnapshot(unittest.TestCase):
    def test_card_preserves_boolean_membership(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern = backbeat()
            pattern["tracks"][1]["sampleChoke"] = True
            call(url, pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            pattern["tracks"][1]["sampleChoke"] = "true"
            with self.assertRaises(HTTPError) as invalid:
                call(url, pattern)
            self.assertEqual(invalid.exception.code,400)
            self.assertIs(call(url)["pattern"]["tracks"][1]["sampleChoke"],True)
