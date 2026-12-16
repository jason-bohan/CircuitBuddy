"""Real WTS insert renders and Buddy Backbeat recall. See CB_BROWSER_TAPE_TEST below."""
import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_song_simulator import backbeat, call, running


class TapeRecall(unittest.TestCase):
    def test_revision_checked_recall_and_older_writer(self):
        patch = dict(on=True, drive=86, wow=30, flutter=19, mix=65)
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            song = backbeat()
            version = call(url, song)["revision"]
            call(url, dict(revision=version, pattern={**song, "tape":patch}))
            self.assertEqual(call(url)["pattern"]["tape"], patch)
            call(url, song)
            restored = call(url)
            self.assertEqual(restored["pattern"]["tape"], patch)
            with self.assertRaises(HTTPError) as error:
                call(url, dict(revision=restored["revision"], pattern={**song, "tape":{**patch, "mix":128}}))
            self.assertEqual(error.exception.code, 400)
            self.assertEqual(call(url)["revision"], restored["revision"])


@unittest.skipUnless(os.getenv("CB_BROWSER_TAPE_TEST"), "Set CB_BROWSER_TAPE_TEST for Chromium")
class TapeBrowser(unittest.TestCase):
    def test_render_wts_with_backbeat_and_return_to_dry(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/audio.js")
                result = page.evaluate("""async () => {
                    const {AudioRig} = await import("./audio.js");
                    const rate = 24000;
                    async function render(mix, wts, bypassAt) {
                        const ctx = new OfflineAudioContext(2, rate, rate), rig = new AudioRig();
                        window.AudioContext = function(){return ctx};
                        ctx.resume = async () => {};
                        const patch={on:mix !== null,drive:80,wow:70,flutter:50,mix:mix??80};
                        rig.setWtsTape(patch);
                        await rig.enable(true);
                        rig.master(85,0,true);
                        if(wts) for(const pitch of [60,64,67])rig.note(pitch,pitch,80);
                        rig.organ.schedule(0,[{type:"on",note:48,id:1,velocity:85}]);
                        for(const [row,start] of [[0,.05],[1,.30],[0,.68]]){
                            rig.drum(row,100,start,[64,0,127,88,0,0,127,0],row);
                        }
                        if(bypassAt){
                            ctx.suspend(bypassAt).then(async ()=>{
                                await rig.setWtsTape({...patch,on:false});
                                await OfflineAudioContext.prototype.resume.call(ctx);
                            });
                        }
                        return ctx.startRendering();
                    }
                    function diff(a,b,begin,end) {
                        let energy=0;
                        for(let c=0;c<2;c++){
                            const left=a.getChannelData(c), right=b?.getChannelData(c);
                            for(let i=begin;i<end;i++)energy+=(left[i]-(right?.[i]??0))**2;
                        }
                        return Math.sqrt(energy/(2*(end-begin)));
                    }
                    const dry=await render(null,true), wet=await render(100,true);
                    const half=await render(50,true), zero=await render(0,true);
                    const bypass=await render(100,true,.45);
                    const backing=await render(null,false), backingFx=await render(100,false);
                    return {wet:diff(wet,dry,5000,10000),half:diff(half,dry,5000,10000),
                            zero:diff(zero,dry,0,rate), before:diff(bypass,dry,5000,10000),
                            after:diff(bypass,dry,20000,rate), backing:diff(backingFx,backing,0,rate),
                            backingRms:diff(backing,null,0,rate)};
                }""")
                self.assertGreater(result["wet"], .015, result)
                self.assertAlmostEqual(result["half"]/result["wet"], .5, delta=.003)
                self.assertGreater(result["before"], .015, result)
                self.assertLess(result["zero"], 1e-6, result)
                self.assertLess(result["after"], 1e-6, result)
                self.assertGreater(result["backingRms"], .005, result)
                self.assertLess(result["backing"], 1e-6, result)

    def test_controls_edit_a_running_project_and_restore(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, {**backbeat(), "engine":"WTS"})
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/?pattern=buddy-backbeat&card=sim")
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                page.locator("#play").click()
                page.locator("#inserts").click()
                page.locator("#menuRows").get_by_role("button", name="Tape FX").click()
                page.locator("#audition").click()
                page.locator("#tapeOn").click()
                knob = page.locator('[data-tape="mix"]')
                knob.fill("60")
                fm = page.frame_locator("#fm")
                fm.get_by_label("Tape wet mix").press("ArrowUp")
                fm.get_by_label("Tape drive").press("ArrowUp")
                expect(page.locator('[data-tape="drive"]')).to_have_value("35")
                fm.get_by_label("Tape bypass").press("ArrowDown")
                expect(page.locator("#tapeOn")).to_have_attribute("aria-pressed", "false")
                fm.get_by_label("Tape bypass").press("ArrowUp")
                expect(page.locator("#enlargedDisplay")).to_contain_text("61 %")
                expect(page.locator("#audition")).to_have_text("Release chord")
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
                self.assertEqual(call(url)["pattern"]["tape"]["mix"], 61)
                page.reload()
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                page.locator("#inserts").click()
                page.locator("#menuRows").get_by_role("button", name="Tape FX").click()
                expect(knob).to_have_value("61")
                expect(page.locator("#tapeOn")).to_have_attribute("aria-pressed", "true")
