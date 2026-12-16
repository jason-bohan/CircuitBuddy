import os
import tempfile
import unittest
from unittest.mock import patch

from test_bloom_loop_slide import fixture, observe_drums
from test_bloom_slide_edit import VIEW
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Enable the Buddy Play browser checks")
class PresetSwitch(unittest.TestCase):
    def test_first_display_and_algo_keyboard_route(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                   executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            call(url, dict(revision=0, pattern=fixture()))
            page = browser.new_page()
            page.route("**/audio.js", observe_drums)
            page.goto(url + "/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom&menu=effects")
            fm = page.frame_locator("#fm")
            lcd = fm.get_by_role("img", name="FM-1 instrument display")
            algo = fm.get_by_label("ALGO · Engine", exact=True)
            expect(page.locator("#status")).to_contain_text("revision 1")
            for screen in (lcd, page.locator("#enlargedDisplay")):
                expect(screen.locator("[data-program]")).to_have_text("Pressure Bloom")
                expect(screen.locator("[data-control]")).to_have_text("Attack")
                expect(screen.locator("[data-macro-light]")).to_have_count(8)
            # The panel stylesheet must preserve each embedded light's local width.
            light = lcd.locator("[data-macro-light]").first
            self.assertNotEqual(light.evaluate("node=>getComputedStyle(node).width"), "100%")
            page.locator("#midi").click()
            expect(lcd.locator("[data-program]")).to_have_text("Pressure Bloom")
            page.locator("#midi").click()

            track1 = page.get_by_role("button", name="Track 1", exact=True)
            track8 = page.get_by_role("button", name="Track 8", exact=True)
            expect(track8).to_have_attribute("aria-pressed", "true")
            track1.click()
            expect(lcd).to_contain_text("Kick")
            expect(page.locator("#buddyPlayPanel")).to_be_hidden()
            expect(page.locator("#keySound")).to_have_value("drums")
            key = fm.get_by_role("button", name="White key 5", exact=True)
            key.dispatch_event("keydown", {"key":"Enter"})
            page.wait_for_function("window.hits?.some(h=>h.lane===0)")
            key.dispatch_event("keyup", {"key":"Enter"})
            track8.click()
            expect(lcd.locator("[data-program]")).to_have_text("Pressure Bloom")
            expect(page.locator("#buddyPlayPanel")).to_be_visible()
            page.locator("#play").press("Enter")
            expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
            algo.press("ArrowUp")
            expect(page.locator("#keySound")).to_have_value("project")
            expect(lcd).to_contain_text("WTS")
            # Verify the next engine receives the key through the normal audio path.
            algo.press("ArrowUp")
            expect(lcd).to_contain_text("Organ")
            key = fm.get_by_role("button", name="White key 5", exact=True)
            key.dispatch_event("keydown", {"key":"Enter"})
            expect(page.locator("#organControls")).to_contain_text("C4")
            key.dispatch_event("keyup", {"key":"Enter"})
            for _ in range(2):
                algo.press("ArrowDown")
            expect(lcd.locator("[data-program]")).to_have_text("Pressure Bloom")
            expect(page.locator("#keySound")).to_have_value("pressure-bloom")
            expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
            page.locator("#play").press("Enter")
            self.assertEqual(call(url)["revision"], 1)

    def test_silent_preload_and_mid_chord_switch(self):
        from playwright.sync_api import expect, sync_playwright

        take = dict(zone=0, root=60, noteStart=0, noteEnd=127, rr=0, velocity=127,
                    samplerate=48000, frames=288000, loop=1, loopStart=96000, loopEnd=240000,
                    file="/buddy-pads/Pressure-Bloom-C5-RR2.wav?blunt", name="Layer one")
        blunt = dict(id="blunt-force", name="Blunt", category="Pad", source="Test",
                     patch=[0,30,100,30,100,0,0,0,0,0,0,50,0,0,0,0,0],
                     macros=["Attack","Decay","Sustain","Release","Cutoff","Resonance","Filter Env.","Bloom"],
                     takes=[take,dict(take,rr=1,file=take["file"]+"-2")])
        kit = dict(blunt,id="kit",name="Kit",takes=[dict(take,noteStart=36,noteEnd=36,root=36,
                                                         file="/buddy-pads/Pressure-Bloom-C4.wav?kit")])
        with patch("song_simulator.installed_programs",return_value={"kit":kit,"blunt-force":blunt}), \
                tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                   executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            call(url,dict(revision=0,pattern=fixture()))
            page=browser.new_page()
            page.add_init_script("""window.voices=[];window.decodes=[];const names=new WeakMap();
                const read=Response.prototype.arrayBuffer,decode=BaseAudioContext.prototype.decodeAudioData;
                Response.prototype.arrayBuffer=async function(...args){
                    const b=await read.apply(this,args);names.set(b,this.url);return b;
                };
                BaseAudioContext.prototype.decodeAudioData=async function(b,...args){
                    const audio=await decode.call(this,b,...args);names.set(audio,names.get(b));
                    decodes.push(names.get(b));return audio;
                };
                const start=AudioBufferSourceNode.prototype.start,stop=AudioBufferSourceNode.prototype.stop;
                AudioBufferSourceNode.prototype.start=function(at,...args){
                    const url=names.get(this.buffer);if(url?.includes('Pressure-Bloom')){
                        const meter=this.context.createAnalyser();this.connect(meter);
                        voices.push({at,url,pitch:Math.round(60+12*Math.log2(this.playbackRate.value)),source:this,meter});
                    }
                    return start.call(this,at,...args);
                };
                AudioBufferSourceNode.prototype.stop=function(at){
                    const v=voices.find(v=>v.source===this);if(v)v.until=at;
                    return stop.call(this,at);
                };""")
            page.route("**/audio.js",observe_drums)
            pending=[]
            def hold_first_render(route):
                pending.append(route)
                if len(pending)>1:
                    route.continue_()
            page.route("**/*?blunt*",hold_first_render)
            page.goto(url+VIEW)
            fm=page.frame_locator("#fm")
            knob=fm.get_by_label("Presets",exact=True)
            warm=page.locator("#presetWarmState")
            expect(warm).to_have_text("Preparing Blunt…",timeout=20000)
            page.locator("#play").press("Enter")
            page.wait_for_function("window.hits?.length && voices.length>=3")
            page.locator("#play").press("Enter")
            self.assertEqual(len(pending),1)
            pending[0].continue_()
            expect(warm).to_have_text("Blunt ready")
            before=page.evaluate("voices.length")
            knob.press("ArrowUp")
            expect(page.locator("#padProgram")).to_have_value("blunt-force")
            knob.press("ArrowDown")
            expect(page.locator("#padProgram")).to_have_value("pressure-bloom")
            self.assertEqual(page.evaluate("voices.length"),before)
            expect(warm).to_have_text("Blunt ready")
            page.evaluate("voices.length=0; hits.length=0")
            page.locator("#play").press("Enter")
            page.wait_for_function("voices.length>=3 && hits.length && audioTime()>hits[0].at+.2")
            knob.press("ArrowUp")
            page.wait_for_function("voices.filter(v=>v.url.includes('?blunt')).length>=3")
            swapped=page.evaluate("voices.filter(v=>v.url.includes('?blunt')).map(v=>[v.pitch,v.at-hits[0].at])")
            self.assertEqual(sorted(p for p,_ in swapped),[60,67,72])
            self.assertTrue(all(0<t<1.8 for _,t in swapped),swapped)
            page.wait_for_function("""voices.some(v=>{
                if(!v.url.includes('?blunt'))return false;
                const a=new Float32Array(v.meter.fftSize);v.meter.getFloatTimeDomainData(a);
                return a.some(n=>Math.abs(n)>.01);
            })""")
            page.wait_for_function("voices.filter(v=>v.url.includes('?blunt')).slice(0,3).every(v=>v.until>hits[0].at+2)")
            expect(page.locator("#play")).to_have_attribute("aria-label","Stop")
            self.assertEqual(page.evaluate("decodes.filter(x=>x?.includes('?blunt')).length"),2)
            self.assertEqual(len(pending),2)
            page.locator("#play").press("Enter")
            page.evaluate("voices.length=0")
            key=fm.get_by_role("button",name="White key 5",exact=True)
            key.dispatch_event("keydown",{"key":"Enter"})
            page.wait_for_function("voices.length===1 && voices[0].url.includes('?blunt')")
            knob.press("ArrowDown")
            page.wait_for_function("voices.length===2 && !voices[1].url.includes('?blunt')")
            key.dispatch_event("keyup",{"key":"Enter"})
            page.wait_for_function("Number.isFinite(voices[1].until)")
            expect(page.locator("#play")).to_have_attribute("aria-label","Play")
            page.locator("#play").press("Enter")
            expect(page.locator("#play")).to_have_attribute("aria-label","Stop")
            page.locator("#padProgram").select_option("kit")
            expect(fm.locator("[data-preset-banner]")).to_contain_text("Play MIDI 36")
            self.assertFalse(page.evaluate("voices.some(v=>v.url.endsWith('?kit'))"))
            page.locator("#play").press("Enter")
            self.assertEqual(call(url)["revision"],1)
