"""Real WTS insert renders and Buddy Backbeat recall. See CB_BROWSER_TAPE_TEST below."""
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from test_song_simulator import backbeat, call, running, sim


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
    def test_two_fingers_hold_tape_gestures_independently(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, {**backbeat(), "engine": "WTS"})
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                page = browser.new_page(has_touch=True)
                page.goto(url + "/?pattern=buddy-backbeat&card=sim")
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                page.locator("#play").click()
                page.locator("#inserts").click()
                page.locator("#menuRows").get_by_role("button", name="Tape FX").click()
                drag, echo = page.locator("#tapeDrag"), page.locator("#echoThrow")
                page.locator("#tapeControls").scroll_into_view_if_needed()
                cdp = page.context.new_cdp_session(page)

                def point(button, finger):
                    box = button.bounding_box()
                    return {"id": finger, "x": box["x"] + box["width"]/2, "y": box["y"] + box["height"]/2}

                def touch(event, *points):
                    cdp.send("Input.dispatchTouchEvent", {"type": event, "touchPoints": list(points)})

                for first, second, lift_first in [(drag, echo, False), (echo, drag, False), (drag, echo, True), (echo, drag, True)]:
                    one, two = point(first, 1), point(second, 2)
                    touch("touchStart", one)
                    touch("touchStart", one, two)
                    expect(first).to_have_attribute("aria-pressed", "true")
                    expect(second).to_have_attribute("aria-pressed", "true", timeout=1500)
                    released, held = (first, second) if lift_first else (second, first)
                    touch("touchEnd", one if lift_first else two)
                    expect(held).to_have_attribute("aria-pressed", "true")
                    expect(released).to_have_attribute("aria-pressed", "false")
                    touch("touchCancel")
                    expect(held).to_have_attribute("aria-pressed", "false")

    def test_missing_optional_tape_keeps_browser_audio_dry(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                def render(blocked=None, tape_on=False):
                    original_get = sim.Handler.do_GET
                    failed_requests = []

                    def get(handler):
                        if blocked and handler.path == f"/{blocked}":
                            failed_requests.append(handler.path)
                            handler.send_error(503)
                        else:
                            original_get(handler)

                    # Worklet fetches need not surface as page routes.
                    with patch.object(sim.Handler, "do_GET", get), browser.new_page() as page:
                        page.goto(url + "/audio.js")
                        result = page.evaluate("""async tapeOn => {
                            const {AudioRig} = await import("./audio.js");
                            const ctx = new OfflineAudioContext(2, 12000, 24000);
                            window.AudioContext = function(){return ctx};
                            ctx.resume = async () => {};
                            const rig = new AudioRig();
                            const patch = {on:tapeOn, drive:80, wow:70, flutter:50, mix:100};
                            rig.setWtsTape(patch);
                            try { await rig.enable(); }
                            catch (error) { return {error:error.message}; }
                            rig.master(85, 0, true);
                            rig.note(60, 60, 80);
                            rig.drum(0, 100, .08, [64,0,127,88,0,0,127,0], 0);
                            const audio = await ctx.startRendering();
                            const samples = [0,1].flatMap(ch => Array.from(
                                audio.getChannelData(ch).filter((_, i) => i % 23 === 0)));
                            return {samples, patch:rig.tapePatch, gridReady:!!rig.gridFX};
                        }""", tape_on)
                    if blocked:
                        self.assertIn(f"/{blocked}", failed_requests)
                    return result

                dry = render()
                self.assertNotIn("error", dry)
                self.assertGreater(max(map(abs, dry["samples"])), .01)
                for tape_on in (False, True):
                    with self.subTest(tape_on=tape_on):
                        fallback = render("tape-worklet.js", tape_on)
                        self.assertNotIn("error", fallback)
                        self.assertTrue(fallback["gridReady"])
                        self.assertEqual(fallback["patch"],
                                         dict(on=tape_on, drive=80, wow=70, flutter=50, mix=100))
                        self.assertLess(max(abs(a-b) for a,b in
                                            zip(dry["samples"], fallback["samples"], strict=True)), 1e-6)
                self.assertIn("error", render("rhythm-fx.js"))

    def test_tape_drag_bends_a_held_wts_note_and_recovers(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/audio.js")
                result = page.evaluate("""async () => {
                    const {AudioRig} = await import("./audio.js");
                    if(typeof AudioRig.prototype.setWtsTapeDrag!=="function")throw Error("Tape Drag is unimplemented");
                    const rate=48000;
                    async function render(drag,wts){
                        const ctx=new OfflineAudioContext(2,rate,rate),rig=new AudioRig();
                        window.AudioContext=function(){return ctx};
                        ctx.resume=async()=>{};
                        await rig.enable();
                        rig.master(80,0,true);
                        if(wts)rig.note(69,69,90);
                        for(const t of [.06,.36,.82])
                            rig.drum(0,80,t,[64,0,127,88,0,0,127,0],0);
                        // Match render boundaries in the control as well as the gesture.
                        for(const [time,held] of [[.25,true],[.62,false]]){
                            ctx.suspend(time).then(()=>{
                                if(drag)rig.setWtsTapeDrag(held);
                                return OfflineAudioContext.prototype.resume.call(ctx);
                            });
                        }
                        return await ctx.startRendering();
                    }
                    function frequency(data,start,end){
                        let bestLag=0,bestEnergy=Infinity;
                        for(let lag=97;lag<=145;lag++){
                            let error=0;
                            for(let i=Math.round(start*rate);i<Math.round(end*rate);i++)
                                error+=(data[i]-data[i+lag])**2;
                            if(error<bestEnergy){bestLag=lag;bestEnergy=error;}
                        }
                        return rate/bestLag;
                    }
                    const take=(await render(true,true)).getChannelData(0);
                    const a=await render(false,false),b=await render(true,false);
                    let drums=0;
                    for(let ch=0;ch<2;ch++){
                        const x=a.getChannelData(ch),y=b.getChannelData(ch);
                        for(let i=0;i<x.length;i++)drums=Math.max(drums,Math.abs(x[i]-y[i]));
                    }
                    return {before:frequency(take,.16,.23),held:frequency(take,.48,.59),
                            released:frequency(take,.88,.97),drums};
                }""")
                self.assertAlmostEqual(result["before"], 440, delta=5, msg=result)
                self.assertAlmostEqual(result["held"], 370, delta=6, msg=result)
                self.assertAlmostEqual(result["released"], 440, delta=5, msg=result)
                # Separate offline filter graphs differ at the numerical
                # noise floor; reject any peak difference above -90 dBFS.
                self.assertLess(result["drums"], 3e-5, result)

    def test_tape_drag_releases_on_pointer_up_and_view_exit(self):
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
                drag=page.get_by_role("button", name="Hold Tape Drag")
                drag.hover()
                page.mouse.down()
                expect(drag).to_have_attribute("aria-pressed", "true")
                page.mouse.move(1,1)
                page.mouse.up()
                expect(drag).to_have_attribute("aria-pressed", "false")
                drag.focus()
                page.keyboard.down("Space")
                expect(drag).to_have_attribute("aria-pressed", "true")
                page.locator("#stepPage").click()
                expect(page.locator("#tapeDrag")).to_be_hidden()
                expect(page.locator("#tapeDrag")).to_have_attribute("aria-pressed", "false")
                page.keyboard.up("Space")
                expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")

    def test_echo_throw_feeds_only_wts_while_held(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/audio.js")
                result = page.evaluate("""async () => {
                    const {AudioRig} = await import("./audio.js");
                    const rate = 24000;
                    async function render(throwing, wts) {
                        const ctx = new OfflineAudioContext(2, rate, rate), rig = new AudioRig();
                        window.AudioContext = function(){return ctx};
                        ctx.resume = async () => {};
                        const patch={on:false,drive:34,wow:29,flutter:15,mix:72};
                        rig.setWtsTape(patch);
                        await rig.enable();
                        rig.master(85,0,true);
                        if(wts) for(const time of [.07,.46]){
                            const pulse=ctx.createBufferSource();
                            pulse.buffer=ctx.createBuffer(1,240,rate);
                            pulse.buffer.getChannelData(0).fill(.6);
                            pulse.connect(rig.wtsTape.input);
                            pulse.start(time);
                        }
                        rig.drum(0,100,.08,[64,0,127,88,0,0,127,0],0);
                        if(throwing) for(const [time,active] of [[.03,true],[.15,false]]){
                            ctx.suspend(time).then(()=>{
                                rig.setWtsEchoThrow(active);
                                return OfflineAudioContext.prototype.resume.call(ctx);
                            });
                        }
                        const audio=await ctx.startRendering();
                        return {audio,patch:rig.tapePatch};
                    }
                    function delta(a,b,start,end){
                        let energy=0,n=0;
                        for(let ch=0;ch<2;ch++){
                            const x=a.audio.getChannelData(ch),y=b.audio.getChannelData(ch);
                            for(let i=Math.round(start*rate);i<Math.round(end*rate);i++,n++)energy+=(x[i]-y[i])**2;
                        }
                        return Math.sqrt(energy/n);
                    }
                    // Fail fast before scheduling a suspended graph if the control doesn't exist.
                    if(typeof AudioRig.prototype.setWtsEchoThrow!=="function")throw Error("Echo Throw is unimplemented");
                    const dry=await render(false,true), wet=await render(true,true);
                    const drums=await render(false,false), drumsWet=await render(true,false);
                    return {early:delta(wet,dry,0,.24),tail:delta(wet,dry,.30,.34),
                            repeat:delta(wet,dry,.54,.58),lateInput:delta(wet,dry,.69,.74),
                            drums:delta(drumsWet,drums,0,1),patch:wet.patch};
                }""")
                self.assertLess(result["early"], 1e-6, result)
                self.assertGreater(result["tail"], .005, result)
                self.assertGreater(result["repeat"], .001, result)
                self.assertLess(result["repeat"], result["tail"], result)
                self.assertLess(result["lateInput"], 1e-5, result)
                self.assertLess(result["drums"], 1e-6, result)
                self.assertEqual(result["patch"], dict(on=False,drive=34,wow=29,flutter=15,mix=72))

    def test_echo_throw_button_is_momentary(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            saved = dict(on=False, drive=42, wow=26, flutter=11, mix=55)
            song = {**backbeat(), "engine":"WTS"}
            revision = call(url, song)["revision"]
            call(url, dict(revision=revision, pattern={**song, "tape":saved}))
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/?pattern=buddy-backbeat&card=sim")
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                page.locator("#play").click()
                page.locator("#inserts").click()
                page.locator("#menuRows").get_by_role("button", name="Tape FX").click()
                button = page.get_by_role("button", name="Hold Echo Throw")
                button.hover()
                page.mouse.down()
                expect(button).to_have_attribute("aria-pressed", "true")
                page.mouse.move(1, 1)
                page.mouse.up()
                expect(button).to_have_attribute("aria-pressed", "false")
                button.focus()
                page.keyboard.down("Space")
                expect(button).to_have_attribute("aria-pressed", "true")
                page.keyboard.up("Space")
                expect(button).to_have_attribute("aria-pressed", "false")
                page.keyboard.down("Enter")
                expect(button).to_have_attribute("aria-pressed", "true")
                page.locator("#play").focus()
                expect(button).to_have_attribute("aria-pressed", "false")
                page.keyboard.up("Enter")
                expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
                pattern = call(url)["pattern"]
                self.assertEqual(pattern["tape"], saved)
                self.assertFalse(any("echo" in key.lower() for key in pattern))

    def test_render_wts_with_backbeat_and_return_to_dry(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/audio.js")
                result = page.evaluate("""async () => {
                    const {AudioRig} = await import("./audio.js");
                    const rate = 24000;
                    async function render(mix, wts, bypassAt, wow=70, flutter=50) {
                        const ctx = new OfflineAudioContext(2, rate, rate), rig = new AudioRig();
                        window.AudioContext = function(){return ctx};
                        ctx.resume = async () => {};
                        const patch={on:mix !== null,drive:80,wow,flutter,mix:mix??80};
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
                    const noWow=await render(100,true,null,0,50), noFlutter=await render(100,true,null,70,0);
                    const backing=await render(null,false), backingFx=await render(100,false);
                    return {wet:diff(wet,dry,5000,10000),half:diff(half,dry,5000,10000),
                            zero:diff(zero,dry,0,rate), before:diff(bypass,dry,5000,10000),
                            after:diff(bypass,dry,20000,rate), backing:diff(backingFx,backing,0,rate),
                            wow:diff(wet,noWow,5000,20000), flutter:diff(wet,noFlutter,5000,20000),
                            backingRms:diff(backing,null,0,rate)};
                }""")
                self.assertGreater(result["wet"], .015, result)
                self.assertAlmostEqual(result["half"]/result["wet"], .5, delta=.003)
                self.assertGreater(result["before"], .015, result)
                self.assertLess(result["zero"], 1e-6, result)
                self.assertLess(result["after"], 1e-6, result)
                self.assertGreater(result["wow"], .001, result)
                self.assertGreater(result["flutter"], .001, result)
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
                edit = fm.get_by_role("button", name="EDIT", exact=True)
                edit.press("Enter")
                expect(page.locator("#enlargedDisplay")).to_contain_text("K1 Wow")
                fm.get_by_label("Tape wow").press("ArrowUp")
                fm.get_by_label("Tape flutter").press("ArrowDown")
                expect(page.locator('[data-tape="wow"]')).to_have_value("30")
                expect(page.locator('[data-tape="flutter"]')).to_have_value("14")
                fm.get_by_label("Tape bypass").press("ArrowDown")
                expect(page.locator("#tapeOn")).to_have_attribute("aria-pressed", "false")
                fm.get_by_label("Tape bypass").press("ArrowUp")
                edit.press("Enter")
                expect(page.locator("#enlargedDisplay")).to_contain_text("K1 Drive")
                expect(page.locator("#enlargedDisplay")).to_contain_text("61 %")
                expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                expect(page.locator("#audition")).to_have_text("Release chord")
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
                self.assertEqual(call(url)["pattern"]["tape"],
                                 dict(on=True, drive=35, mix=61, wow=30, flutter=14))
                page.reload()
                expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat")
                page.locator("#inserts").click()
                page.locator("#menuRows").get_by_role("button", name="Tape FX").click()
                expect(knob).to_have_value("61")
                edit.press("Enter")
                expect(page.locator("#enlargedDisplay")).to_contain_text("30 %")
                expect(page.locator("#enlargedDisplay")).to_contain_text("14 %")
                expect(page.locator("#tapeOn")).to_have_attribute("aria-pressed", "true")
