"""Stock Note view stores chromatic pitches on individual sample steps."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from test_rhythm_mixer_mute_audio import QuietServer
from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmNotePitch(unittest.TestCase):
    def test_program_transpose_reassign_and_reopen(self):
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
                        r = route.fetch()
                        route.fulfill(response=r, body=r.text() + """
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...a)=>{hits.push(a);return drum(...a);};
                            window.noteProbe={hits,steps:()=>steps, seed:()=>{
                              for(let i=0;i<16;i++)steps[2*stride+i]={on:false,velocity:96,repeats:1};
                              steps[2*stride+1]={on:true,velocity:74,repeats:1,gate:3};
                            }, async hz(args){
                              const hz=48000,ctx=new OfflineAudioContext(1,hz/5,hz);
                              const voice=new rig.constructor({stockSampleTuning:()=>true});
                              voice.ctx=ctx;voice.filter=ctx.createGain();voice.filter.connect(ctx.destination);
                              const sample=ctx.createBuffer(1,hz/2,hz),data=sample.getChannelData(0);
                              for(let i=0;i<data.length;i++)data[i]=.4*Math.sin(i*2*Math.PI*220/hz);
                              voice.drums=Array(8).fill(sample);
                              voice.drum(args[0],args[1],0,[64,0,127,64,0,0,127,0],args[4],args[5]);
                              const pcm=(await ctx.startRendering()).getChannelData(0),crossings=[];
                              for(let i=480;i<3840;i++)if(pcm[i]>=0&&pcm[i-1]<0)
                                crossings.push(i-1-pcm[i-1]/(pcm[i]-pcm[i-1]));
                              return hz*(crossings.length-1)/(crossings.at(-1)-crossings[0]);
                            }};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    track = page.get_by_role("button", name="Track 3", exact=True)
                    note = page.locator("#seqView")
                    grid = page.get_by_role("group", name="Stock Note keyboard")
                    step = lambda i: grid.locator(f'[data-note-step="{i-1}"]')
                    key = lambda n: grid.get_by_role("button", name=f"Play {n}", exact=True)
                    play = page.locator("#play")
                    track.click()
                    note.click()
                    expect(grid).to_be_visible()
                    self.assertEqual(grid.locator("[data-note-role]").count(), 13)
                    self.assertEqual(grid.locator("button:not([disabled])").count(), 29)
                    page.evaluate("noteProbe.seed()")
                    other = page.evaluate("noteProbe.steps().slice(64,128)")

                    key("C4").press("Enter")
                    step(1).click()
                    key("G4").dispatch_event("pointerdown", {"pointerId":7,"button":0,"pointerType":"touch"})
                    step(2).click()
                    key("G4").dispatch_event("pointerup", {"pointerId":7,"button":0,"pointerType":"touch"})
                    # The inverse chord also reassigns the pitch without toggling the step.
                    step(2).dispatch_event("pointerdown", {"pointerId":8,"button":0,"pointerType":"touch"})
                    key("G4").press("Enter")
                    step(2).dispatch_event("pointerup", {"pointerId":8,"button":0,"pointerType":"touch"})
                    page.get_by_role("button", name="Octave up", exact=True).click()
                    key("C5").press("Enter")
                    step(3).click()
                    saved = page.evaluate("noteProbe.steps().slice(128,131)")
                    self.assertEqual([s["samplePitch"] for s in saved], [0, 7, 12])
                    self.assertEqual((saved[1]["velocity"], saved[1]["gate"]), (74, 3))
                    self.assertEqual(page.evaluate("noteProbe.steps().slice(64,128)"), other)
                    self.assertFalse(page.evaluate("!!localStorage.getItem('circuitbuddy.pattern.v3')"))

                    def check_phrase():
                        n = page.evaluate("noteProbe.hits.length")
                        play.click()
                        page.wait_for_function(
                            "n=>noteProbe.hits.slice(n).filter(a=>a[4]===2&&Number.isInteger(a[5]?.semitones)).length>=3", arg=n)
                        play.click()
                        notes = page.evaluate("n=>noteProbe.hits.slice(n).filter(a=>a[4]===2&&Number.isInteger(a[5]?.semitones)).slice(0,3)", n)
                        self.assertEqual([a[5]["semitones"] for a in notes], [0, 7, 12])
                        for args, pitch in zip(notes, [0, 7, 12]):
                            self.assertAlmostEqual(page.evaluate("a=>noteProbe.hz(a)", args), 220*2**(pitch/12), delta=1)

                    check_phrase()
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    track.click()
                    note.click()
                    expect(step(2)).to_have_attribute("aria-label", "Step 2 · G4")
                    check_phrase()
                    self.assertEqual(page.evaluate("noteProbe.steps().slice(128,131)"), saved)
                    duplicate = page.get_by_role("button", name="Duplicate steps", exact=True)
                    duplicate.click()
                    step(2).click()
                    step(4).click()
                    duplicate.click()
                    self.assertEqual(page.evaluate("noteProbe.steps()[131]"), saved[1])
                    page.get_by_role("button", name="Clear next step", exact=True).click()
                    step(4).click()
                    self.assertNotIn("samplePitch", page.evaluate("noteProbe.steps()[131]"))
            finally:
                server.shutdown()
                thread.join(timeout=2)


class NotePitchSnapshot(unittest.TestCase):
    def test_card_preserves_signed_pitch_and_rejects_invalid_values(self):
        with TemporaryDirectory() as card, running(card) as url:
            p = backbeat()
            p["steps"][0]["samplePitch"] = -12
            call(url,p)
            self.assertEqual(call(url)["pattern"],p)
            for invalid in (True,None,3.5,-37,49):
                bad = backbeat()
                bad["steps"][0]["samplePitch"] = invalid
                with self.assertRaises(HTTPError) as err:
                    call(url,bad)
                self.assertEqual(err.exception.code,400)
            self.assertEqual(call(url)["pattern"],p)
