"""A step erase must not leave the last deleted automation point sounding."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class ClearLastAutomation(unittest.TestCase):
    def test_clear_final_points_restores_base_in_running_lane(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card, url)
            before = call(url)
            pattern = before["pattern"]
            pattern.update(bpm=120, engine="WTS", patternLength=16)
            track = pattern["tracks"][0]
            track.update(stockStepLength=16, stockStart=0, stockEnd=3, stockPlayOrder="forward",
                         stockMixerLevel=80, stockMixerPan=25, stockDelaySend=10, stockReverbSend=20)
            track["macro"] = [64, 0, 127, 64, 0, 0, 127, 0]
            pattern["tracks"][1].update(stockStepLength=16, stockStart=0, stockEnd=3)
            pattern["steps"] = [{"on": False, "velocity": 96, "repeats": 1} for _ in range(512)]
            pattern["steps"][0].update(stockMacroAutomation={"0": 127, "1": 16, "4": 55},
                                      stockMixerAutomation={"volume": 0, "pan": -100, "delay": 127, "reverb": 0})
            pattern["steps"][1].update(on=True, velocity=102)
            pattern["steps"][2].update(stockMacroAutomation={"1": 22},
                                      stockMixerAutomation={"pan": 50})
            pattern["steps"][17].update(stockMacroAutomation={"4": 20})
            pattern["steps"][64].update(stockMixerAutomation={"volume": 40})
            pattern["steps"][65].update(on=True, velocity=87)
            call(url, {"revision": before["revision"], "pattern": pattern})
            saved = call(url)["pattern"]

            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()

                def instrument(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + """
                      const resetCalls=[],hits=[],drum=rig.drum.bind(rig);
                      for(const [name,kind] of [["setRhythmMix","mix"],["setRhythmSends","sends"]]){
                        const original=rig[name].bind(rig);
                        rig[name]=(lane,values)=>{resetCalls.push({kind,lane,values:{...values}});return original(lane,values);};
                      }
                      rig.drum=(...args)=>{
                        const source=drum(...args);
                        if(clock!==null)hits.push({lane:args[4],at:args[2],macro:args[3],
                          rate:source.playbackRate.value});
                        return source;
                      };
                      window.lastPointProbe={resetCalls,hits,
                        snapshot:()=>structuredClone({steps,tracks,laneMix,stockMixPlayback,stockAutomationState}),
                        async verifyLevel(reset){
                          const rate=48000,ctx=new OfflineAudioContext(2,rate*.4,rate),
                            probe=new rig.constructor({stockSampleTuning:()=>true});
                          probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                          probe.setRhythmMix(0,{volume:80,pan:.5});
                          const osc=ctx.createOscillator();osc.frequency.value=200;
                          osc.connect(probe.rhythmMixer.input(ctx,probe.filter,0));osc.start();
                          probe.scheduleRhythmMix(0,{volume:0},.08);
                          probe.scheduleRhythmMix(0,{volume:0},.27);
                          ctx.suspend(.18).then(()=>{probe.setRhythmMix(reset.lane,reset.values);return ctx.resume();});
                          const out=await ctx.startRendering();
                          return [.04,.14,.32].map(t=>[0,1].map(c=>{
                            const d=out.getChannelData(c),i=Math.round(t*rate);
                            return Math.sqrt(d.slice(i,i+480).reduce((a,x)=>a+x*x,0)/480);
                          }));
                        }};
                    """)

                page.route("**/lab.js", instrument)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#sampleKey").click()
                grid = page.get_by_role("group", name="Rhythm Sample pads")
                expect(grid).to_be_visible()
                play = page.locator("#play")
                play.click()
                page.wait_for_function("lastPointProbe.hits.some(h=>h.lane===0&&h.rate===2)")
                page.wait_for_function("lastPointProbe.snapshot().stockMixPlayback[0].volume===0")
                before_clear = page.evaluate("lastPointProbe.snapshot()")
                reset_mark = page.evaluate("lastPointProbe.resetCalls.length")
                clear = page.locator("#clearKey")
                clear.hover()
                page.mouse.down()
                grid.locator('[data-sample-step="1"]').press("Enter")
                page.mouse.up()
                page.wait_for_function("!lastPointProbe.snapshot().steps[0].stockMixerAutomation")
                state = page.evaluate("lastPointProbe.snapshot()")
                self.assertNotIn("0", state["stockAutomationState"][0])
                for field in ("volume", "delay", "reverb"):
                    self.assertNotIn(field, state["stockMixPlayback"][0])
                self.assertIn("pan", state["stockMixPlayback"][0])
                self.assertIn("1", state["stockAutomationState"][0])
                self.assertNotIn("4", state["stockAutomationState"][0])
                self.assertEqual(state["steps"][17], before_clear["steps"][17])
                self.assertEqual(state["steps"][2], before_clear["steps"][2])
                self.assertEqual(state["steps"][64:], before_clear["steps"][64:])
                self.assertEqual(state["tracks"], before_clear["tracks"])
                self.assertEqual(state["laneMix"], before_clear["laneMix"])
                reset = page.evaluate("n=>lastPointProbe.resetCalls.slice(n)", reset_mark)
                self.assertCountEqual(reset, [
                    {"kind": "mix", "lane": 0, "values": {"volume": 80}},
                    {"kind": "sends", "lane": 0, "values": {"delay": 10}},
                    {"kind": "sends", "lane": 0, "values": {"reverb": 20}},
                ])
                page.wait_for_function("lastPointProbe.hits.some(h=>h.lane===0&&h.rate===1)")
                self.assertTrue(page.evaluate("lastPointProbe.hits.some(h=>h.lane===1)"))
                play.click()
                self.assertEqual(call(url)["pattern"], saved)
                base, automated, restored = page.evaluate("r=>lastPointProbe.verifyLevel(r)", next(r for r in reset if r["kind"] == "mix"))
                self.assertLess(max(automated), max(base) * .02)
                self.assertAlmostEqual(restored[0], base[0], delta=.02)
                self.assertAlmostEqual(restored[1], base[1], delta=.02)
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["steps"][0], {"on": False, "velocity": 96, "repeats": 1})
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                play.click()
                page.wait_for_function("lastPointProbe.hits.some(h=>h.lane===0&&h.rate===1)")
                self.assertFalse(page.evaluate("lastPointProbe.hits.some(h=>h.lane===0&&h.rate===2)"))
                play.click()
