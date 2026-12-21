"""Expanded Note auditions the stock sample without modifying the project."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmExpandedNote(unittest.TestCase):
    def test_stock_chromatic_pads_and_linked_organ_isolation(self):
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
                            const hits=[],synth=[],drum=rig.drum.bind(rig),note=rig.note.bind(rig);
                            rig.drum=(...args)=>{hits.push(args);return drum(...args);};
                            rig.note=(id,pitch,...args)=>{synth.push([id,pitch,rig.engine]);return note(id,pitch,...args);};
                            window.pitchProbe={hits,synth, state:()=>({steps,tracks,unsaved,engine:rig.engine}),
                              async pcm(args,tune=64){
                                const rate=48000,ctx=new OfflineAudioContext(1,rate*.22,rate);
                                const probe=new rig.constructor({stockSampleTuning:()=>true});
                                probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                                const sample=ctx.createBuffer(1,rate*.45,rate);
                                const data=sample.getChannelData(0);
                                for(let i=0;i<data.length;i++)data[i]=.4*Math.sin(2*Math.PI*220*i/rate);
                                probe.drums=Array(8).fill(sample);
                                const source=probe.drum(args[0],args[1],0,[tune,0,127,64,0,0,127,0],args[4],args[5]);
                                const out=(await ctx.startRendering()).getChannelData(0);
                                const crossings=[];
                                for(let i=481;i<2060;i++)if(out[i]>=0&&out[i-1]<0)crossings.push(i-1-out[i-1]/(out[i]-out[i-1]));
                                const rms=Math.sqrt(out.slice(480,2060).reduce((s,x)=>s+x*x,0)/1580);
                                return {rate:source.playbackRate.value,
                                  hz:(crossings.length-1)*rate/(crossings.at(-1)-crossings[0]),rms};
                              }};
                        """)

                    page.route("**/lab.js", instrument)
                    url=f"http://127.0.0.1:{server.server_port}/"
                    page.goto(url)
                    page.get_by_role("button",name="Track 3",exact=True).click()
                    state=page.evaluate("pitchProbe.state()")
                    note=page.locator("#seqView")
                    note.click(modifiers=["Shift"])
                    grid=page.get_by_role("group",name="Expanded Note keyboard")
                    expect(grid).to_be_visible()
                    self.assertEqual(grid.locator("button").count(),32)
                    self.assertEqual(grid.locator("button:not([disabled])").count(),26)
                    self.assertEqual(grid.locator("button:disabled").count(),6)

                    def pad(index, name):
                        key=grid.locator(f'[data-pad="{index}"]')
                        expect(key).to_have_attribute("aria-label","Play "+name)
                        return key

                    def hit(index, name):
                        n=page.evaluate("pitchProbe.hits.length")
                        pad(index,name).press("Enter")
                        page.wait_for_function("n=>pitchProbe.hits.length===n+1",arg=n)
                        return page.evaluate("pitchProbe.hits.at(-1)")

                    low,sharp,octave,top=(hit(25,"C4"),hit(18,"C#4"),
                                           hit(9,"C5"),hit(16,"C6"))
                    self.assertTrue(all(a[4]==2 and a[0]==state["tracks"][2]["sound"]
                                        for a in [low,sharp,octave,top]))
                    results=[page.evaluate("a=>pitchProbe.pcm(a)",a) for a in [low,sharp,octave,top]]
                    for got,semitones in zip(results,[0,1,12,24]):
                        self.assertAlmostEqual(got["hz"],220*2**(semitones/12),delta=1)
                    page.locator("#velocityKey").click(modifiers=["Shift"])
                    fixed=hit(25,"C4")
                    self.assertEqual(fixed[1],96)
                    self.assertAlmostEqual(page.evaluate("a=>pitchProbe.pcm(a)",fixed)["rms"]/
                                           results[0]["rms"],96/127,delta=.005)

                    up,down=page.locator("#second"),page.locator("#first")
                    up.click()
                    hit(25,"C5")
                    for _ in range(3):
                        up.click()
                    high=hit(16,"C9")
                    self.assertAlmostEqual(page.evaluate("a=>pitchProbe.pcm(a,127)",high)["rate"],8)
                    down.hover()
                    page.mouse.down()
                    up.press("Enter")
                    page.mouse.up()
                    hit(25,"C4")
                    self.assertEqual(page.evaluate("pitchProbe.state()"),state)
                    note.click()
                    expect(grid).to_be_hidden()

                    page.goto(url+"?pattern=buddy-backbeat&keys=drums")
                    page.get_by_role("button",name="Track 5",exact=True).click()
                    note.click()
                    expect(page.locator("#organRoll")).to_be_visible()
                    note.click(modifiers=["Shift"])
                    expect(grid).to_be_hidden()
                    expect(page.locator("#organRoll")).to_be_visible()
                    self.assertEqual(page.evaluate("pitchProbe.state().engine"),"Organ")
                    panel=page.frame_locator("#fm").locator("#panel")
                    expect(panel.get_by_role("button",name="White key 1",exact=True)).to_be_visible()
                    panel.focus()
                    page.keyboard.down("a")
                    try:
                        page.wait_for_function("pitchProbe.synth.some(([id,n,engine])=>id.startsWith('dock')&&n===60&&engine==='Organ')",timeout=5000)
                    finally:
                        page.keyboard.up("a")
            finally:
                server.shutdown()
                thread.join(timeout=2)
