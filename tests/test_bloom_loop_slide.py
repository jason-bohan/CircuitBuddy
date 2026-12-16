import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_pressure_bloom import observe_drums
from test_song_simulator import backbeat, call, running


def fixture():
    # Only the two lower voices use the take whose loop we move.
    notes = [dict(step=0, pitch=pitch, velocity=98, gate=15) for pitch in (60, 72, 67)]
    regions = [dict(loop=1, loopStart=9600, loopEnd=19200) for _ in range(4)]
    return dict(backbeat(), pressureBloom=dict(length=16, notes=notes), padRegions=regions)


def observe_playback(page):
    page.route("**/audio.js", observe_drums)
    page.add_init_script("""window.loopVoices=[];
        const start=AudioBufferSourceNode.prototype.start;
        AudioBufferSourceNode.prototype.start=function(at,...rest){
            if(this.loop && this.buffer?.duration===6) loopVoices.push({source:this,at});
            return start.call(this,at,...rest);
        };""")


def check_slide_laps(page, steps, expected_starts):
    laps = page.evaluate("""async steps => {
        const beat=15/Number(document.querySelector('#tempo').value),bar=16*beat;
        const start=hits[0].at+bar*Math.ceil((audioTime()+.15-hits[0].at)/bar);
        const read=[];
        for(let lap=0;lap<2;lap++)for(const step of steps){
            const down=start+lap*bar;
            while(audioTime()<down+(step+.55)*beat)await new Promise(r=>setTimeout(r,3));
            const chord=loopVoices.filter(v=>Math.abs(v.at-down)<.025);
            read.push(chord.map(({source})=>[source.loopStart,source.loopEnd].map(v=>Math.round(v*48000))));
        }
        return read;
    }""", steps)
    for chord, start in zip(laps, expected_starts*2, strict=True):
        assert chord == [[start,start+9600],[9600,19200],[start,start+9600]], (chord, start)


def record_slide(page, url):
    from playwright.sync_api import expect

    observe_playback(page)
    page.goto(url + "/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom")
    expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat", timeout=20000)
    page.frame_locator("#fm").get_by_role("button", name="EDIT", exact=True).click()
    page.locator("#padTakeLock").check()
    page.locator("#padTake").select_option("0")
    page.locator("#play").click()
    page.wait_for_function("window.hits?.length")
    page.locator("#recordOrgan").press("Enter")
    expect(page.locator("#padRecState")).to_contain_text("Recording")
    page.evaluate("""async () => {
        const knob=document.querySelector('input[aria-label="Move loop"]');
        const beat=15/Number(document.querySelector('#tempo').value), bar=16*beat;
        const down=hits[0].at+bar*Math.ceil((audioTime()+.2-hits[0].at)/bar);
        for(const [step,value] of [[4,12],[10,24]]){
            while(audioTime()<down+(step+.12)*beat)await new Promise(r=>setTimeout(r,3));
            knob.value=value; knob.dispatchEvent(new Event("input",{bubbles:true}));
        }
        document.querySelector('#recordOrgan').click();
    }""")
    page.locator("#panelSave").press("Enter")
    expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")


class LoopSlide(unittest.TestCase):
    def test_out_of_bounds_slide_does_not_replace_revision(self):
        song = fixture()
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            call(url, dict(revision=0, pattern=song))
            for bad in ({"16": 0, "0": 120}, {"0": -1}, {"0": 288000}, {"0": True}, {"2": 10}):
                song["padRegions"][0]["slides"] = bad
                with self.assertRaises(HTTPError) as error:
                    call(url, dict(revision=1, pattern=song))
                self.assertEqual(error.exception.code, 400)
            self.assertEqual(call(url)["pattern"], fixture())

    @unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Enable the Pressure Bloom browser suite")
    def test_record_reload_and_listen_to_two_laps(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            song = fixture()
            call(url, dict(revision=0, pattern=song))
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                page = browser.new_page()
                record_slide(page, url)
                saved = call(url)["pattern"]
                self.assertEqual(saved["pressureBloom"], song["pressureBloom"])
                self.assertEqual(saved["steps"], song["steps"])
                self.assertEqual(saved["padRegions"][0]["slides"], {"0":9600,"4":28800,"10":57600})
                self.assertEqual(saved["padRegions"][1:], song["padRegions"][1:])
                page.reload()
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat", timeout=20000)
                page.frame_locator("#fm").get_by_role("button", name="EDIT", exact=True).click()
                page.locator("#padTakeLock").check()
                page.locator("#padTake").select_option("0")
                page.locator("#play").click()
                page.wait_for_function("window.hits?.length")
                check_slide_laps(page,[0,3,4,9,10,14],[9600,9600,28800,28800,57600,57600])
                expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
