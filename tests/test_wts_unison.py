"""Run the real WTS-only Unison audio path in Chromium."""
import os
import tempfile
import unittest
from test_song_simulator import running


@unittest.skipUnless(os.getenv("CB_BROWSER_UNISON_TEST"), "Set CB_BROWSER_UNISON_TEST for Chromium")
class UnisonBrowser(unittest.TestCase):
    def test_held_note_has_fixed_left_and_right_pitches(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            page = browser.new_page()
            page.goto(url + "/audio.js")
            spectrum = page.evaluate("""async () => {
                const {AudioRig} = await import("./audio.js");
                const rate = 24000, context = new OfflineAudioContext(2, 4 * rate, rate);
                window.AudioContext = function(){return context};
                context.resume = async () => {};
                const rig = new AudioRig();
                await rig.enable();
                rig.setScan(0);
                rig.master(85,0,true);
                rig.note("A5",81,100);
                context.suspend(.25).then(()=>{
                    rig.setWtsUnison({on:true,mix:100});
                    return OfflineAudioContext.prototype.resume.call(context);
                });
                context.suspend(3).then(()=>{
                    rig.release("A5");
                    return OfflineAudioContext.prototype.resume.call(context);
                });
                const wav = await context.startRendering();
                const frequencies = [880, 880*2**(-12/1200), 880*2**(12/1200)];
                function amplitudes(ch, time) {
                    const x = wav.getChannelData(ch), start = Math.round(time * rate);
                    return frequencies.map(frequency=>{
                        let real=0, imaginary=0;
                        for(let i=0;i<rate;i++){
                            const window=(.5-.5*Math.cos(2*Math.PI*i/rate))*x[start+i];
                            const at=2*Math.PI*frequency*i/rate;
                            real+=window*Math.cos(at);imaginary+=window*Math.sin(at);
                        }
                        return Math.hypot(real,imaginary)/rate;
                    });
                }
                return {
                    held:[.45,1.65].map(time=>[amplitudes(0,time),amplitudes(1,time)]),
                    released:Math.max(...[0,1].map(ch=>wav.getChannelData(ch)
                        .slice(Math.round(3.2*rate)).reduce((peak,x)=>Math.max(peak,Math.abs(x)),0)))
                };
            }""")
            for left, right in spectrum["held"]:
                self.assertGreater(min(left[0], right[0]), .001, spectrum)
                self.assertGreater(min(left[1], right[2]), .001, spectrum)
                self.assertGreater(left[1], 5 * left[2], spectrum)
                self.assertGreater(right[2], 5 * right[1], spectrum)
            self.assertLess(spectrum["released"], 1e-6, spectrum)

    def test_audio_changes_only_the_wts_lane(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            options = {}
            if os.getenv("CB_BROWSER_EXECUTABLE"):
                options["executable_path"] = os.environ["CB_BROWSER_EXECUTABLE"]
            with pw.chromium.launch(**options) as browser:
                page = browser.new_page()
                page.goto(url + "/audio.js")
                result = page.evaluate("""async () => {
                    const {AudioRig} = await import("./audio.js");
                    const rate = 24000;
                    async function render(mix, wts, bypassAt=null) {
                        const context = new OfflineAudioContext(2, rate, rate), rig = new AudioRig();
                        window.AudioContext = function(){return context};
                        context.resume = async () => {};
                        rig.setWtsUnison({on:mix !== null,mix:mix??80});
                        await rig.enable();
                        rig.master(85,0,true);
                        if(wts)for(const pitch of [60,64,67])rig.note(pitch,pitch,80);
                        // Deterministic test tone at the independent Organ inlet.
                        // The Organ worklet's asynchronous note queue is not the test subject.
                        const organ=context.createOscillator(),level=context.createGain();
                        organ.frequency.value=131;level.gain.value=.12;
                        organ.connect(level).connect(rig.chorus.input);
                        organ.start(.02);organ.stop(.86);
                        for(const [row,at] of [[0,.05],[1,.30],[0,.68]])
                            rig.drum(row,94,at,[64,0,127,88,0,0,127,0],row);
                        if(bypassAt!==null)context.suspend(bypassAt).then(()=>{
                            rig.setWtsUnison({on:false,mix:80});
                            return OfflineAudioContext.prototype.resume.call(context);
                        });
                        return context.startRendering();
                    }
                    function difference(a,b,start=0,end=rate) {
                        let sum=0;
                        for(let ch=0;ch<2;ch++){
                            const x=a.getChannelData(ch),y=b?.getChannelData(ch);
                            for(let i=start;i<end;i++)sum+=(x[i]-(y?.[i]??0))**2;
                        }
                        return Math.sqrt(sum/(2*(end-start)));
                    }
                    const dry=await render(null,true),zero=await render(0,true),wet=await render(100,true);
                    const bypass=await render(100,true,.45),lowMix=await render(30,true);
                    const backing=await render(null,false),backingWet=await render(100,false);
                    const left=wet.getChannelData(0),right=wet.getChannelData(1);
                    const ld=dry.getChannelData(0),rd=dry.getChannelData(1);
                    let stereo=0;
                    for(let i=5000;i<10000;i++)stereo+=((left[i]-ld[i])-(right[i]-rd[i]))**2;
                    return {
                        wet:difference(wet,dry,5000,10000),low:difference(lowMix,dry,5000,10000),
                        zero:difference(zero,dry),bypass:difference(bypass,dry,20000,rate),
                        backing:difference(backingWet,backing),backingAudio:difference(backing,null),
                        stereo:Math.sqrt(stereo/5000),
                    };
                }""")
                self.assertGreater(result["wet"], .0055, result)
                self.assertGreater(result["low"], .001, result)
                self.assertLess(result["low"], result["wet"] * .55, result)
                self.assertLess(result["zero"], 1e-6, result)
                self.assertLess(result["bypass"], 1e-6, result)
                self.assertLess(result["backing"], 1e-6, result)
                self.assertGreater(result["backingAudio"], .005, result)
                self.assertGreater(result["stereo"], .008, result)

    def test_menu_controls_the_running_wts_insert(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            page = browser.new_page()

            def observe_rig(route):
                response = route.fetch()
                route.fulfill(response=response, body=response.text() + """
const setUnisonForTest = AudioRig.prototype.setWtsUnison;
AudioRig.prototype.setWtsUnison = function(patch) {
  setUnisonForTest.call(this,patch);
  window.unisonRig = this;
};
""")

            page.route("**/audio.js", observe_rig)
            page.goto(url + "/?engine=wts")
            page.get_by_role("button", name="FM-1 inserts", exact=True).click()
            page.get_by_role("button", name="Unison", exact=True).click(timeout=3500)
            expect(page.get_by_role("slider", name="Unison mix")).to_have_value("45")
            page.get_by_role("button", name="Hold chord", exact=True).click()
            page.get_by_role("button", name="Enable Unison", exact=True).click()
            page.wait_for_function("unisonRig.wtsUnison.amount === .18 && unisonRig.voices.size > 0")
            page.get_by_role("slider", name="Unison mix").press("End")
            page.wait_for_function("unisonRig.wtsUnison.amount === .4")
            expect(page.get_by_role("button", name="Release chord", exact=True)).to_be_visible()
            page.get_by_role("button", name="Bypass Unison", exact=True).click()
            page.wait_for_function("unisonRig.wtsUnison.amount === 0")
            page.get_by_role("button", name="Release chord", exact=True).click()
            page.get_by_role("button", name="Engines", exact=True).click()
            page.get_by_role("button", name="Organ", exact=True).click()
            page.get_by_role("button", name="FM-1 inserts", exact=True).click()
            expect(page.get_by_role("button", name="Enable Unison", exact=True)).to_be_disabled()
            expect(page.get_by_role("slider", name="Unison mix")).to_be_disabled()
            expect(page.get_by_text("Select WTS to use Unison.", exact=True)).to_be_visible()
            page.get_by_role("button", name="Rhythm Grid FX", exact=True).click()
            expect(page.get_by_role("button", name="Unison", exact=True)).to_have_count(0)
