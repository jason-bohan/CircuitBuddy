"""The stock Tempo/Swing Macro 5 changes only the click level."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmClickVolume(unittest.TestCase):
    def test_click_level_pcm_and_track_isolation(self):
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
                        route.fulfill(response=response, body=response.text() + """
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            steps[0].on=true;tracks[0].mute=false;
                            patternLength=8;$("tempo").value=240;render();
                            const gains=[],drives=[];
                            const tick=stockMetronome.tick.bind(stockMetronome);
                            const drum=rig.drum.bind(rig);
                            stockMetronome.tick=(ctx,output,at,level)=>{
                              gains.push(level);return tick(ctx,output,at,level);
                            };
                            rig.drum=(...args)=>{drives.push(args[3][4]);return drum(...args);};
                            window.clickVolumeProbe={gains,drives,drive:()=>tracks[0].macro[4]};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    track_drive = page.get_by_role("slider", name="Distortion", exact=True)
                    expect(track_drive).to_have_attribute("aria-label", "Distortion")
                    initial_drive = page.evaluate("clickVolumeProbe.drive()")
                    page.locator("#tempoKey").click()
                    level = page.get_by_role("slider", name="Click level", exact=True)
                    expect(level).to_have_value("100")
                    expect(page.locator("#tempoKey")).to_have_attribute("aria-pressed", "true")
                    expect(level.locator("..")).to_contain_text("5 Click level")
                    tempo = page.get_by_role("slider", name="Tempo", exact=True)
                    tempo.press("ArrowLeft")
                    expect(page.locator("#tempo")).to_have_value("239")
                    tempo.press("End")
                    expect(page.locator("#tempo")).to_have_value("240")
                    expect(page.get_by_role("slider", name="Unassigned in Tempo/Swing").first).to_be_disabled()
                    page.keyboard.down("Shift")
                    page.locator("#clearKey").click()
                    page.keyboard.up("Shift")
                    page.locator("#play").click()
                    page.wait_for_function("clickVolumeProbe.gains.includes(1) && clickVolumeProbe.drives.length")
                    level.press("Home")
                    expect(level).to_have_value("0")
                    page.wait_for_function("clickVolumeProbe.gains.includes(0)")
                    level.evaluate("e=>{e.value=50;e.dispatchEvent(new Event('input'));}")
                    page.wait_for_function("clickVolumeProbe.gains.includes(.5)")
                    page.locator("#play").click()
                    self.assertEqual(set(page.evaluate("clickVolumeProbe.drives")), {initial_drive})
                    energy = page.evaluate("""async () => {
                        const {RhythmMetronome}=await import("./rhythm-metronome.js");
                        const rate=48000,ctx=new OfflineAudioContext(1,rate,rate);
                        const metro=new RhythmMetronome();
                        const levels=[1,.5,0].map(v=>clickVolumeProbe.gains.find(g=>g===v));
                        levels.forEach((gain,i)=>metro.tick(ctx,ctx.destination,.1+i*.25,gain));
                        const data=(await ctx.startRendering()).getChannelData(0);
                        return [.1,.35,.6].map(t=>{
                          const seg=data.slice(t*rate,(t+.025)*rate);
                          return Math.sqrt(seg.reduce((sum,x)=>sum+x*x,0)/seg.length);
                        });
                    }""")
                    self.assertGreater(energy[0], .01)
                    self.assertAlmostEqual(energy[1]/energy[0], .5, delta=.01)
                    self.assertLess(energy[2], .0001)
                    page.locator("#tempoKey").click()
                    expect(track_drive).to_have_attribute("aria-label", "Distortion")
                    self.assertEqual(page.evaluate("clickVolumeProbe.drive()"), initial_drive)
                    page.locator("#save").click()
                    page.locator("#load").click()
                    saved = page.evaluate("JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3'))")
                    self.assertNotIn("clickLevel", saved)
                    page.reload()
                    page.locator("#tempoKey").click()
                    expect(level).to_have_value("50")
                    page.keyboard.down("Shift")
                    expect(page.locator("#clearKey")).to_have_attribute("data-click-state", "off")
                    page.keyboard.up("Shift")
            finally:
                server.shutdown()
                thread.join(timeout=2)
