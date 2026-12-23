"""Stock Record + held sample step writes automation, not a base knob edit."""
import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


class StockAutomationApi(unittest.TestCase):
    def test_pack_project_validates_automation_bytes(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            setup_card(card,url)
            original=call(url)
            pattern=original["pattern"]
            for bad in ({"0":128},{"8":12},{"1":True},{}):
                pattern["steps"][0]["stockMacroAutomation"]=bad
                with self.assertRaises(HTTPError) as e:
                    call(url,dict(revision=original["revision"],pattern=pattern))
                self.assertEqual(e.exception.code,400)
            pattern["steps"][0]["stockMacroAutomation"]={"0":100,"1":20}
            call(url,dict(revision=original["revision"],pattern=pattern))
            self.assertEqual(call(url)["pattern"]["steps"][0]["stockMacroAutomation"],{"0":100,"1":20})


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class HeldMacroAutomation(unittest.TestCase):
    def test_held_tune_and_start_points_keep_track_base_and_sound_after_reload(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            for offset,vel in [(0,61),(1,62),(3,63),(64,64)]:
                pattern["steps"][offset]={"on":True,"velocity":vel,"repeats":1}
            base=[64,0,127,64,0,0,127,0]
            pattern["tracks"][0]["macro"]=base[:]
            match={"sound":pattern["tracks"][0]["sound"],"direction":"longer","rate":.75,"steps":8,"bpm":120}
            pattern["tracks"][0]["sampleBeatMatch"]=match
            call(url,dict(revision=before["revision"],pattern=pattern))
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page(has_touch=True,viewport={"width":1440,"height":1200})
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        const automationHits=[],send=rig.drum.bind(rig),rates=[];
                        rig.drum=(...args)=>{automationHits.push(structuredClone(args));
                          const source=send(...args);rates.push(source.playbackRate.value);return source;};
                        window.automationProbe={
                          hits:automationHits,rates,
                          async setup(){await enable();const b=rig.ctx.createBuffer(1,48000,48000),x=b.getChannelData(0);
                            for(let i=0;i<x.length;i++)x[i]=.5*Math.sin(2*Math.PI*200*i/48000);
                            rig.drums[0]=b;
                          },
                          async frequency(args){
                            const rate=48000,ctx=new OfflineAudioContext(1,rate,rate),
                              probe=new rig.constructor({stockSampleTuning:()=>true,stockBeatMatchRate:()=>.75});
                            probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                            probe.drums=rig.drums;
                            probe.drum(args[0],args[1],0,args[3],args[4],args[5]);
                            const data=(await ctx.startRendering()).getChannelData(0);
                            let count=0;for(let i=4800;i<9600;i++)if(data[i-1]<0&&data[i]>=0)count++;
                            return count*10;
                          }
                        };
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.evaluate("automationProbe.setup()")
                page.locator("#velocityKey").click()
                record=page.get_by_role("button",name="Arm Macro automation",exact=True)
                record.click()
                step=page.get_by_role("group",name="Step Velocity",exact=True).get_by_role("button",name="Step 2",exact=True)
                expect(page.get_by_label("Automate Tune",exact=True)).to_be_disabled()
                cdp=page.context.new_cdp_session(page)
                def point(locator,ident):
                    b=locator.bounding_box()
                    return {"x":b["x"]+b["width"]/2,"y":b["y"]+b["height"]/2,"id":ident}
                def touch(kind,*points):
                    cdp.send("Input.dispatchTouchEvent",{"type":kind,"touchPoints":list(points)})
                empty=page.get_by_role("group",name="Step Velocity",exact=True).get_by_role("button",name="Step 3",exact=True)
                touch("touchStart",point(empty,1))
                expect(page.get_by_label("Automate Tune",exact=True)).to_be_disabled()
                touch("touchCancel")
                for name,target in (("Tune",60),("Start",18)):
                    dial=page.get_by_label("Automate "+name,exact=True)
                    knob=dial.locator("..").locator("i")
                    knob.scroll_into_view_if_needed()
                    held=point(step,1)
                    turning=point(knob,2)
                    touch("touchStart",held)
                    expect(dial).to_be_enabled()
                    delta=target-int(dial.input_value())
                    touch("touchStart",held,turning)
                    touch("touchMove",held,{**turning,"y":turning["y"]-delta})
                    expect(dial).to_have_value(str(target))
                    touch("touchCancel")
                expect(step).to_have_attribute("data-stock-macro-point","true")
                page.get_by_role("button",name="Disarm Macro automation",exact=True).click()
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                saved=call(url)["pattern"]
                self.assertEqual(saved["tracks"][0]["macro"],base)
                self.assertEqual(saved["tracks"][0]["sampleBeatMatch"],match)
                point=saved["steps"][1]["stockMacroAutomation"]
                self.assertEqual(point["1"],18)
                self.assertGreater(point["0"],base[0])
                for i in (0,2,3,64):
                    self.assertNotIn("stockMacroAutomation",saved["steps"][i])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                page.evaluate("automationProbe.setup()")
                page.evaluate("automationProbe.hits.length=automationProbe.rates.length=0")
                page.locator("#play").click()
                page.wait_for_function("automationProbe.hits.some(x=>x[4]===0&&x[1]===63)")
                page.locator("#play").click()
                hits=page.evaluate("automationProbe.hits")
                first=next(x for x in hits if x[4]==0 and x[1]==61)
                second=next(x for x in hits if x[4]==0 and x[1]==62)
                later=next(x for x in hits if x[4]==0 and x[1]==63)
                other=next(x for x in hits if x[4]==1)
                self.assertEqual(first[3],base)
                self.assertEqual(second[3],later[3])
                self.assertEqual(second[3][0],point["0"])
                self.assertEqual(second[3][1],18)
                self.assertEqual(other[3],saved["tracks"][1]["macro"])
                low=page.evaluate("args=>automationProbe.frequency(args)",first)
                high=page.evaluate("args=>automationProbe.frequency(args)",second)
                self.assertAlmostEqual(low,150,delta=10)
                self.assertAlmostEqual(high,400,delta=20)
                rates=page.evaluate("automationProbe.rates")
                self.assertAlmostEqual(rates[hits.index(first)],.75)
                self.assertAlmostEqual(rates[hits.index(second)],2)
                self.assertAlmostEqual(rates[hits.index(later)],2)

                # Copy the point with a step, then clear the source only.
                page.locator("#sampleKey").click()
                pads=page.get_by_role("group",name="Rhythm Sample pads").locator("[data-sample-step]")
                duplicate=page.locator("#duplicateKey")
                duplicate.hover()
                page.mouse.down()
                pads.nth(1).press("Enter")
                pads.nth(4).press("Enter")
                page.mouse.up()
                clear=page.locator("#clearKey")
                clear.hover()
                page.mouse.down()
                pads.nth(1).press("Enter")
                page.mouse.up()
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 4")
                final=call(url)["pattern"]
                self.assertEqual(final["steps"][1],{"on":False,"velocity":96,"repeats":1})
                self.assertEqual(final["steps"][4],saved["steps"][1])
                self.assertEqual(final["steps"][64],saved["steps"][64])
                self.assertEqual(final["tracks"],saved["tracks"])
