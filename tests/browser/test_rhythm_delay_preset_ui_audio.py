"""Stock delay pads apply the project-global preset independently of room and sends."""
import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_SENDS_TEST") == "1", "opt-in Chromium Rhythm")
class DelayPresetUI(unittest.TestCase):
    def test_all_sixteen_delay_pads_and_project_scope(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            original=call(url)
            pattern=original["pattern"]
            for bad in (0,17,True,"4",None):
                pattern["stockDelayPreset"]=bad
                with self.assertRaises(HTTPError) as err:
                    call(url,{"revision":original["revision"],"pattern":pattern})
                self.assertEqual(err.exception.code,400)
            pattern.pop("stockDelayPreset",None)
            pattern["stockReverbPreset"]=5
            pattern["tracks"][0].update(stockReverbSend=75,stockDelaySend=127)
            call(url,{"revision":original["revision"],"pattern":pattern})
            initial=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const delayApplied=[],roomApplied=[],setDelay=rig.setRhythmDelayPreset.bind(rig),setRoom=rig.setRhythmReverbPreset.bind(rig);
                      rig.setRhythmDelayPreset=p=>{delayApplied.push(p);setDelay(p);};
                      rig.setRhythmReverbPreset=p=>{roomApplied.push(p);setRoom(p);};
                      window.delayUIProbe={delay:delayApplied,room:roomApplied,async wetSwitch(){
                        const rate=48000,ctx=new OfflineAudioContext(2,rate*2,rate),probe=new rig.constructor();
                        probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);probe.tempo(120);
                        probe.setRhythmDelayPreset(11);probe.setRhythmSends(0,{delay:127});
                        const src=ctx.createBufferSource(),buf=ctx.createBuffer(1,120,rate);buf.getChannelData(0).fill(.3);
                        src.buffer=buf;src.connect(probe.rhythmMixer.input(ctx,probe.filter,0));src.start(.2);
                        ctx.suspend(.05).then(()=>{probe.setRhythmDelayPreset(7);return ctx.resume();});
                        const out=await ctx.startRendering(),first=(c,start)=>{const a=out.getChannelData(c);for(let i=Math.round(start*rate);i<a.length;i++)if(Math.abs(a[i])>.015)return i/rate;return null;};
                        return [first(0,.21),first(1,.21)];
                      }};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#fxView").click()
                group=page.get_by_role("group",name="Rhythm Track FX pads")
                self.assertEqual(group.locator("[data-send='delay']:enabled").count(),16)
                expect(group.locator("[data-pad='11']")).to_have_attribute("data-current-preset","true")
                for pad in range(1,17):
                    button=group.locator(f"[data-pad='{pad}']")
                    button.click()
                    expect(button).to_have_attribute("aria-pressed","true")
                    self.assertEqual(group.locator("[data-send='delay'][aria-pressed='true']").count(),1)
                    self.assertEqual(page.evaluate("delayUIProbe.delay.at(-1)"),pad)
                    expect(page.get_by_label("Track 1 delay send",exact=True)).to_have_value("127")
                expect(group.locator("[data-pad='21']")).to_have_attribute("data-current-preset","true")
                self.assertEqual(page.evaluate("delayUIProbe.room.at(-1)"),5)
                group.locator("[data-pad='21']").click()
                expect(page.get_by_label("Track 1 reverb send",exact=True)).to_have_value("75")
                expect(group.locator("[data-pad='16']")).to_have_attribute("data-current-preset","true")
                self.assertEqual(call(url)["pattern"],initial)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                result=call(url)["pattern"]
                self.assertEqual(result["stockDelayPreset"],16)
                self.assertEqual(result["stockReverbPreset"],5)
                self.assertEqual(result["tracks"],initial["tracks"])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                page.locator("#fxView").click()
                expect(group.locator("[data-pad='16']")).to_have_attribute("data-current-preset","true")
                self.assertEqual(page.evaluate("delayUIProbe.delay.at(-1)"),16)
                page.locator("#newClearProject").evaluate("(b)=>b.click()")
                expect(group.locator("[data-pad='11']")).to_have_attribute("data-current-preset","true")
                self.assertEqual(page.evaluate("delayUIProbe.delay.at(-1)"),11)
                page.locator("#undoClearLab").evaluate("(b)=>b.click()")
                expect(group.locator("[data-pad='16']")).to_have_attribute("data-current-preset","true")
                self.assertEqual(page.evaluate("delayUIProbe.delay.at(-1)"),16)
                self.assertEqual(page.evaluate("delayUIProbe.room.at(-1)"),5)
                left,right=page.evaluate("delayUIProbe.wetSwitch()")
                self.assertAlmostEqual(left,.325,delta=.005)
                self.assertAlmostEqual(right,.45,delta=.005)
