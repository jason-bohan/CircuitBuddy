import os
import tempfile
import time
import unittest
from unittest.mock import patch

from test_bloom_loop_slide import fixture
from test_bloom_slide_edit import VIEW
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Enable the Buddy Play browser checks")
class PresetAudition(unittest.TestCase):
    def test_motion_encoder_and_selector_audition_the_mapped_sample(self):
        from playwright.sync_api import expect, sync_playwright

        take = dict(zone=0, root=36, noteStart=36, noteEnd=36, rr=0, velocity=127,
                    samplerate=48000, frames=288000, loop=0, loopStart=0, loopEnd=288000,
                    file="/buddy-pads/Pressure-Bloom-C5-RR2.wav", name="Single drum")
        kit = dict(id="single-hit", name="Single Hit", category="Kit", source="Test kit",
                   patch=[0,30,100,30,100,0,0,0,0,0,0,50,0,0,0,0,0],
                   macros=["Attack","Decay","Sustain","Release","Cutoff","Resonance","Filter Env.","Bloom"],
                   takes=[take])
        with patch("song_simulator.installed_programs", return_value={kit["id"]:kit}), \
                tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                   executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            call(url, dict(revision=0,pattern=fixture()))
            page = browser.new_page()
            page.add_init_script("""window.hitsHeard=[];
                const start=AudioBufferSourceNode.prototype.start;
                AudioBufferSourceNode.prototype.start=function(at,...args){
                    if(this.buffer?.duration===6 && !this.loop){
                        const meter=this.context.createAnalyser();this.connect(meter);
                        hitsHeard.push({rate:this.playbackRate.value,meter});
                    }
                    return start.call(this,at,...args);
                };""")
            page.goto(url + VIEW)
            expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat",timeout=20000)
            fm = page.frame_locator("#fm")
            banner = fm.locator("[data-preset-banner]")
            encoder = fm.get_by_label("Presets", exact=True)
            pending = []
            page.route("**/Pressure-Bloom-C5-RR2.wav", lambda route: pending.append(route))
            encoder.press("ArrowUp")
            expect(banner).to_contain_text("Loading Single Hit")
            deadline=time.monotonic()+10
            while not pending and time.monotonic()<deadline:
                page.wait_for_timeout(20)
            self.assertTrue(pending,"Selecting the preset should request its mapped WAV")
            pending.pop().continue_()
            expect(banner).to_contain_text("MOTION · Single Hit")
            page.wait_for_function("""hitsHeard.some(({meter,rate})=>{
                const a=new Float32Array(meter.fftSize);meter.getFloatTimeDomainData(a);
                return rate===1 && a.some(v=>Math.abs(v)>.01);
            })""")
            expect(page.locator("#play")).to_have_attribute("aria-label","Play")
            page.unroute("**/Pressure-Bloom-C5-RR2.wav")
            page.locator("#padProgram").select_option("pressure-bloom")
            expect(banner).to_contain_text("MOTION · Pressure Bloom")
            page.locator("#play").press("Enter")
            expect(page.locator("#play")).to_have_attribute("aria-label","Stop")
            page.locator("#padProgram").select_option(kit["id"])
            expect(banner).to_contain_text("Play MIDI 36")
            page.wait_for_function("hitsHeard.length===2")
            expect(page.locator("#play")).to_have_attribute("aria-label","Stop")
            self.assertEqual(call(url)["revision"],1)
