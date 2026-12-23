"""Stock reverb presets are project-global distinct wet-only listening models."""
import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_SENDS_TEST") == "1", "opt-in Chromium Rhythm")
class ReverbPresets(unittest.TestCase):
    def test_all_eight_rooms_project_selection_and_wet_pcm(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            original=call(url)
            pattern=original["pattern"]
            for bad in (0,9,True,"4"):
                pattern["stockReverbPreset"]=bad
                with self.assertRaises(HTTPError) as err:
                    call(url,{"revision":original["revision"],"pattern":pattern})
                self.assertEqual(err.exception.code,400)
            pattern.pop("stockReverbPreset",None)
            pattern["tracks"][0].update(stockReverbSend=127,stockDelaySend=75)
            call(url,{"revision":original["revision"],"pattern":pattern})
            initial=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        const roomApplied=[],setRoomPreset=rig.setRhythmReverbPreset.bind(rig);
                        rig.setRhythmReverbPreset=preset=>{roomApplied.push(preset);setRoomPreset(preset);};
                        window.roomProbe={applied:roomApplied,async pcm(preset,mode){
                          const rate=48000,ctx=new OfflineAudioContext(2,rate*4,rate),probe=new rig.constructor();
                          probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                          probe.tempo(120);probe.setRhythmReverbPreset(mode==='live'?2:preset);
                          if(mode==='reverb'||mode==='live')probe.setRhythmSends(0,{reverb:127});
                          if(mode==='live')ctx.suspend(.05).then(()=>{probe.setRhythmReverbPreset(preset);return ctx.resume();});
                          if(mode==='delay')probe.setRhythmSends(0,{delay:127});
                          const osc=ctx.createOscillator(),amp=ctx.createGain();osc.frequency.value=750;
                          amp.gain.value=.3;osc.connect(amp).connect(probe.rhythmMixer.input(ctx,probe.filter,0));
                          osc.start(.1);osc.stop(.12);
                          const out=await ctx.startRendering(),a=out.getChannelData(0),b=out.getChannelData(1);
                          const energy=(start,end)=>{let sum=0;for(let i=Math.round(start*rate);i<Math.round(end*rate);i++)sum+=a[i]**2+b[i]**2;return sum;};
                          return {dry:energy(.1,.105),early:energy(.127,.25),late:energy(.55,1.1),tail:energy(1.5,3),
                            signature:Array.from({length:12},(_,i)=>energy(.13+i*.2,.33+i*.2))};
                        },snapshot:()=>structuredClone({tracks,steps,laneMix})};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#fxView").click()
                group=page.get_by_role("group",name="Rhythm Track FX pads")
                self.assertEqual(group.locator("[data-send='reverb']:enabled").count(),8)
                for pad in range(17,25):
                    button=group.locator(f"[data-pad='{pad}']")
                    button.click()
                    expect(button).to_have_attribute("aria-pressed","true")
                    self.assertEqual(group.locator("[data-send='reverb'][aria-pressed='true']").count(),1)
                    self.assertEqual(page.evaluate("roomProbe.applied.at(-1)"),pad-16)
                    expect(page.get_by_label("Track 1 reverb send",exact=True)).to_have_value("127")
                group.locator("[data-pad='11']").click()
                expect(page.get_by_label("Track 1 delay send",exact=True)).to_have_value("75")
                self.assertEqual(call(url)["pattern"],initial)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["stockReverbPreset"],8)
                self.assertEqual(call(url)["pattern"]["tracks"],initial["tracks"])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                page.locator("#fxView").click()
                expect(group.locator("[data-pad='24']")).to_have_attribute("data-current-preset","true")
                self.assertEqual(page.evaluate("roomProbe.applied.at(-1)"),8)
                page.locator("#newClearProject").evaluate("(b)=>b.click()")
                expect(group.locator("[data-pad='18']")).to_have_attribute("data-current-preset","true")
                self.assertEqual(page.evaluate("roomProbe.applied.at(-1)"),2)
                page.locator("#undoClearLab").evaluate("(b)=>b.click()")
                expect(group.locator("[data-pad='24']")).to_have_attribute("data-current-preset","true")
                self.assertEqual(page.evaluate("roomProbe.applied.at(-1)"),8)
                results=page.evaluate("Promise.all(Array.from({length:8},(_,i)=>roomProbe.pcm(i+1,'reverb')))")
                self.assertEqual(len({tuple(round(v,7) for v in r["signature"]) for r in results}),8)
                self.assertGreater(results[7]["tail"],results[0]["tail"]+.000001)
                dry=page.evaluate("roomProbe.pcm(2,'dry')")
                for result in results:
                    self.assertAlmostEqual(result["dry"],dry["dry"],delta=.000001)
                    self.assertGreater(result["early"],.00001)
                a,b=page.evaluate("Promise.all([roomProbe.pcm(1,'delay'),roomProbe.pcm(8,'delay')])")
                self.assertEqual(a,b)
                switched=page.evaluate("roomProbe.pcm(8,'live')")
                for a,b in zip(switched["signature"],results[7]["signature"]):
                    self.assertAlmostEqual(a,b,delta=.00001)
