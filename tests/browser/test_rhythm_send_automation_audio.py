"""Saved stock send points schedule the real wet returns without changing base."""
import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_SENDS_TEST") == "1", "opt-in Chromium")
class SendAutomation(unittest.TestCase):
    def test_saved_send_points_and_pcm(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            initial=call(url)
            pattern=initial["pattern"]
            pattern["bpm"]=120
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            pattern["tracks"][1]["mute"]=True
            for bad in ({"delay":128},{"reverb":-1},{"reverb":True},{"unknown":1}):
                pattern["steps"][0]["stockMixerAutomation"]=bad
                with self.assertRaises(HTTPError) as err:
                    call(url,{"revision":initial["revision"],"pattern":pattern})
                self.assertEqual(err.exception.code,400)
            pattern["steps"][0].pop("stockMixerAutomation")
            pattern["steps"][1]["stockMixerAutomation"]={"delay":127}
            pattern["steps"][3]["stockMixerAutomation"]={"delay":0,"reverb":127}
            pattern["steps"][5]["stockMixerAutomation"]={"reverb":0}
            pattern["steps"][64]["stockMixerAutomation"]={"delay":127}
            call(url,{"revision":initial["revision"],"pattern":pattern})
            saved=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const sendPoints=[],sendSchedule=rig.scheduleRhythmMix.bind(rig);
                      rig.scheduleRhythmMix=(lane,mix,at)=>{sendPoints.push({lane,mix,at});sendSchedule(lane,mix,at);};
                      window.sendProbe={points:sendPoints,async pcm(mode){
                        const rate=48000,ctx=new OfflineAudioContext(2,rate,rate),probe=new rig.constructor();
                        probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);probe.tempo(120);
                        const base=sendPoints[0].at-.125;
                        if(mode!=='dry')for(const p of sendPoints)probe.scheduleRhythmMix(p.lane,p.mix,p.at-base);
                        if(mode==='reset')ctx.suspend(.09).then(()=>{probe.resetRhythmMixAutomation();return ctx.resume();});
                        if(mode==='base')ctx.suspend(.09).then(()=>{probe.setRhythmSends(0,{delay:0,reverb:0});return ctx.resume();});
                        for(const [at,lane] of [[.04,0],[.17,0],[.47,0],[.72,0],[.23,2]]){
                          const osc=ctx.createOscillator(),amp=ctx.createGain();osc.frequency.value=750;
                          amp.gain.value=.2;osc.connect(amp).connect(probe.rhythmMixer.input(ctx,probe.filter,mode==='peer'?2:lane));
                          osc.start(at);osc.stop(at+.015);
                        }
                        const out=await ctx.startRendering();return Array.from(out.getChannelData(0));
                      }};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#play").click()
                page.wait_for_function("sendProbe.points.length>=3")
                page.locator("#play").click()
                points=page.evaluate("sendProbe.points")
                self.assertEqual([p["lane"] for p in points],[0,0,0])
                self.assertEqual([p["mix"] for p in points],[{"delay":127},{"delay":0,"reverb":127},{"reverb":0}])
                dry,wet,reset,base,peer=page.evaluate("Promise.all(['dry','wet','reset','base','peer'].map(mode=>sendProbe.pcm(mode)))")
                def delta(a,b,start,end):
                    return max(abs(x-y) for x,y in zip(a[int(start*48000):int(end*48000)],b[int(start*48000):int(end*48000)]))

                self.assertLess(delta(dry,wet,.02,.075),1e-6)
                self.assertGreater(delta(dry,wet,.49,.52),.003)
                self.assertGreater(delta(dry,wet,.42,.435),.003)
                self.assertLess(delta(dry,reset,0,1),1e-6)
                self.assertLess(delta(dry,base,0,1),1e-6)
                self.assertLess(delta(dry,peer,0,1),1e-6)
                self.assertEqual(call(url)["pattern"],saved)
