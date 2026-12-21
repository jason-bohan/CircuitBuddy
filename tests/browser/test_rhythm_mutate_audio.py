"""Stock Shift + Duplicate moves complete hits on just the selected pattern."""
import json
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmMutate(unittest.TestCase):
    def test_mutate_moves_locks_and_changes_playback_without_saving(self):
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
                        # Fix the shuffle draw, without fixing the playback Probability roll.
                        source = response.text().replace("Math.random()*(i+1)", "0*(i+1)", 1)
                        route.fulfill(response=response, body=source + """
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            steps[4]={on:true,velocity:61,repeats:2,gate:4,microSteps:5};
                            steps[2]={on:true,velocity:103,repeats:1,probability:4,muted:true};
                            steps[17]={on:true,velocity:109,repeats:1};
                            steps[stride+1]={on:true,velocity:88,repeats:1};
                            fxLocks.setLock(0,4,"tape","drive",77);
                            fxLocks.setLock(0,2,"chorus","tone",85);
                            fxLocks.setLock(0,17,"tape","wow",54);
                            fxLocks.setLock(1,1,"tape","wow",23);
                            Object.assign(tracks[0],{stockStepLength:16,stockStart:1,stockEnd:7});
                            $("tempo").value=240;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{
                              if(clock!==null)hits.push([nextTick,args[4],args[1],args[2]]);
                              return drum(...args);
                            };
                            window.mutateProbe={hits,tick:()=>nextTick,steps:()=>steps,locks:()=>fxLocks.snapshot(),
                              track:()=>tracks[0],dirty:()=>unsaved};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    before = page.evaluate("mutateProbe.steps()")
                    locks = page.evaluate("mutateProbe.locks()")
                    track = page.evaluate("mutateProbe.track()")
                    # Exercise the physical-style gesture with a held panel Shift.
                    shift = page.locator("#shiftKey")
                    shift.hover()
                    page.mouse.down()
                    page.locator("#duplicateKey").press("Enter")
                    page.mouse.up()
                    after = page.evaluate("mutateProbe.steps()")
                    self.assertNotEqual(after[:16],before[:16])
                    self.assertEqual(after[16:],before[16:])
                    self.assertEqual(page.evaluate("mutateProbe.track()"),track)
                    self.assertTrue(page.evaluate("mutateProbe.dirty()"))
                    self.assertIsNone(page.evaluate("localStorage.getItem('circuitbuddy.pattern.v3')"))

                    def multiset(steps, rows, length):
                        return sorted(json.dumps([hit,[(r["effect"],r["params"])
                            for r in rows if r["track"]==0 and r["step"]==i]],sort_keys=True)
                            for i,hit in enumerate(steps[:length]))

                    moved = page.evaluate("mutateProbe.locks()")
                    self.assertEqual(multiset(before,locks,16),multiset(after,moved,16))
                    self.assertEqual([r for r in moved if r["track"] or r["step"]>=16],
                                     [r for r in locks if r["track"] or r["step"]>=16])

                    # Give a 32-step Gate view its own shuffle using keyboard Shift.
                    page.locator("#pageSelect").click()
                    page.locator("#gateKey").click()
                    page.locator("#duplicateKey").press("Shift+Enter")
                    across = page.evaluate("mutateProbe.steps()")
                    all_locks = page.evaluate("mutateProbe.locks()")
                    self.assertNotEqual(across[16:32],after[16:32])
                    self.assertEqual(across[32:],after[32:])
                    self.assertEqual(multiset(after,moved,32),multiset(across,all_locks,32))
                    self.assertEqual(page.evaluate("mutateProbe.track().stockEnd"),7)
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("mutateProbe.steps()"),across)
                    self.assertEqual(page.evaluate("mutateProbe.locks()"),all_locks)

                    play=page.locator("#play")
                    play.click()
                    page.wait_for_function("mutateProbe.tick()>=7")
                    # The hit moved from column 4 to 2; the window still starts at column 1.
                    events=[(s,l,v,t) for s,l,v,t in page.evaluate("mutateProbe.hits") if s<7]
                    self.assertCountEqual([(s,l,v) for s,l,v,_ in events],
                                          [(1,1,88),(1,0,61),(1,0,61)])
                    moved_times=[t for _,lane,_,t in events if lane==0]
                    self.assertAlmostEqual(moved_times[1]-moved_times[0],2*(15/240)/6,delta=.001)
                    play.click()
            finally:
                server.shutdown()
                thread.join(timeout=2)
