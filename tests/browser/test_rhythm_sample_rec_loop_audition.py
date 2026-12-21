"""Play two turns of a browser take, without assuming the recorder quantizes its start."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer

MARKERS = """
let origin,marker;
function rangePeak(data,rate,start,end){
 let peak=0;
 for(let i=Math.round(start*rate);i<Math.round(end*rate);i++)peak=Math.max(peak,Math.abs(data[i]));
 return peak;
}
window.loopProbe={
 async makeAligned(){
   await enable();
   $("tempo").value=120;$("tempo").onchange();
   $("recordOrgan").click();
   while(!sampleRecTake?.capture)await new Promise(resolve=>requestAnimationFrame(resolve));
   const ctx=rig.ctx,rate=ctx.sampleRate,wave=ctx.createBuffer(1,rate*2,rate),data=wave.getChannelData(0);
   for(let i=0;i<data.length;i++){
     const t=i/rate;
     if(t>=.035&&t<.14)data[i]=.4*Math.sin(2*Math.PI*380*t);
     if(t>=.96&&t<1.08)data[i]=.16*Math.sin(2*Math.PI*910*t);
   }
   marker=ctx.createBufferSource();marker.buffer=wave;marker.loop=true;
   marker.connect(rig.output);origin=ctx.currentTime+.025;marker.start(origin);
 },
 startLate(){
   const phase=(rig.ctx.currentTime-origin)%2;
   if(phase<.42||phase>.55)return false;
   $("recordOrgan").click();return true;
 },
 stopMarker(){marker?.stop();},
 currentLoop:()=>sampleRecPreview?.loop??null,
 takeStats(index){
   const clip=sampleRecSlots[index]?.audio, rate=clip.sampleRate,data=clip.getChannelData(0);
   return [clip.duration,rangePeak(data,rate,0,.25),rangePeak(data,rate,1.15,1.91)];
 },
 async twoTurns(){
   const preview=sampleRecPreview,clip=preview.buffer,rate=clip.sampleRate;
   const context=new OfflineAudioContext(1,clip.length*2,rate),source=context.createBufferSource();
   source.buffer=clip;source.loop=preview.loop;source.loopStart=preview.loopStart;source.loopEnd=preview.loopEnd;
   source.connect(context.destination);source.start();
   const result=(await context.startRendering()).getChannelData(0);
   let delta=0;
   for(let i=0;i<clip.length;i++)delta=Math.max(delta,Math.abs(result[i]-result[i+clip.length]));
   return [delta,rangePeak(result,rate,.03,.26),rangePeak(result,rate,.90,1.27),
     rangePeak(result,rate,1.75,1.99),rangePeak(result,rate,2.03,2.26)];
 }
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class SampleRecLoopAudition(unittest.TestCase):
    def test_held_take_repeats_without_moving_a_deliberately_late_start(self):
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
                        route.fulfill(response=response, body=response.text() + MARKERS)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    sample = page.locator("#sampleRecKey")
                    sample.click()
                    slots = page.get_by_role("group", name="Sample Rec slots")
                    sizes = page.get_by_role("group", name="Sample recording length")
                    sizes.get_by_role("button", name="Fixed recording length").click()
                    sizes.get_by_role("button", name="16 steps", exact=True).click()
                    page.evaluate("loopProbe.makeAligned()")
                    take = slots.get_by_role("button", name="Slot 9: Resample 9")
                    expect(take).to_be_visible()
                    duration, first_peak, _ = page.evaluate("loopProbe.takeStats(8)")
                    self.assertEqual(duration, 2)
                    self.assertGreater(first_peak, .12)

                    take.click()
                    page.wait_for_function("loopProbe.currentLoop()===false")
                    loop = page.get_by_role("button", name="Loop audition")
                    expect(loop).to_have_attribute("aria-pressed", "false")
                    loop.click()
                    take.hover()
                    page.mouse.down()
                    page.wait_for_function("loopProbe.currentLoop()===true")
                    delta, first, later, before_wrap, second_head = page.evaluate("loopProbe.twoTurns()")
                    self.assertLess(delta, 1e-6, "the second turn must reproduce the first")
                    self.assertGreater(first, .12)
                    self.assertGreater(later, .04)
                    self.assertLess(later, first * .6, "the later marker is distinct from beat one")
                    self.assertLess(before_wrap, .02, "no duplicate beat-one attack just before the wrap")
                    self.assertGreater(second_head, .12)
                    page.mouse.up()
                    page.wait_for_function("loopProbe.currentLoop()===null")
                    take.focus()
                    page.keyboard.down("Space")
                    page.wait_for_function("loopProbe.currentLoop()===true")
                    page.keyboard.up("Space")
                    page.wait_for_function("loopProbe.currentLoop()===null")
                    take.hover()
                    page.mouse.down()
                    page.wait_for_function("loopProbe.currentLoop()===true")
                    take.dispatch_event("pointercancel", {"pointerId": 1})
                    page.mouse.up()
                    page.wait_for_function("loopProbe.currentLoop()===null")

                    slots.get_by_role("button", name="Slot 10: Empty").click()
                    page.wait_for_function("loopProbe.startLate()", polling=8)
                    expect(slots.get_by_role("button", name="Slot 10: Resample 10")).to_be_visible()
                    duration, first_peak, last_peak = page.evaluate("loopProbe.takeStats(9)")
                    self.assertEqual(duration, 2)
                    self.assertLess(first_peak, .02, "fixed duration does not pull beat one to the head")
                    self.assertGreater(last_peak, .12, "the next beat one is still in the late take")
                    page.evaluate("loopProbe.stopMarker()")
            finally:
                server.shutdown()
                thread.join(timeout=2)
