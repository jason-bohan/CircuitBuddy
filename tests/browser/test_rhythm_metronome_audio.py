"""Stock Shift + Clear activates a dry quarter-note click, not a step edit."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmMetronome(unittest.TestCase):
    def test_click_tempo_transport_persistence_and_clear_isolation(self):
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
                            steps[0].on=true;tracks.forEach(t=>t.mute=true);
                            patternLength=8;$("tempo").value=240;render();
                            const ticks=[];
                            if(typeof stockMetronome!=="undefined"){
                              const tick=stockMetronome.tick.bind(stockMetronome);
                              stockMetronome.tick=(ctx,output,at)=>{
                                ticks.push(at);return tick(ctx,output,at);
                              };
                            }
                            window.clickProbe={ticks,hit:()=>steps[0],pending:()=>stockMetronome.voices.size};
                        """)

                    page.route("**/lab.js", instrument)
                    url = f"http://127.0.0.1:{server.server_port}/"
                    page.goto(url)
                    clear = page.locator("#clearKey")
                    play = page.locator("#play")
                    shortcut = page.get_by_role("button", name="Clear next step", exact=True)
                    shortcut.click()
                    expect(shortcut).to_have_attribute("aria-pressed", "true")

                    def toggle(expected):
                        page.keyboard.down("Shift")
                        clear.click()
                        expect(clear).to_have_attribute("data-click-state", expected)
                        page.keyboard.up("Shift")

                    toggle("on")
                    expect(shortcut).to_have_attribute("aria-pressed", "false")
                    self.assertTrue(page.evaluate("clickProbe.hit().on"))
                    self.assertEqual(page.evaluate("clickProbe.ticks.length"), 0)

                    page.locator("#save").click()
                    self.assertNotIn("click", page.evaluate(
                        "JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3'))"
                    ))
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    play.click()
                    page.wait_for_function("clickProbe.ticks.length>=3")
                    ticks = page.evaluate("clickProbe.ticks.slice(0,3)")
                    for a, b in zip(ticks, ticks[1:]):
                        self.assertAlmostEqual(b - a, .25, delta=.015)
                    toggle("off")
                    self.assertEqual(page.evaluate("clickProbe.pending()"), 0)
                    count = page.evaluate("clickProbe.ticks.length")
                    page.wait_for_timeout(350)
                    self.assertEqual(page.evaluate("clickProbe.ticks.length"), count)
                    toggle("on")
                    page.wait_for_function("n=>clickProbe.ticks.length>n", arg=count)
                    play.click()
                    expect(play).to_have_attribute("aria-label", "Play")
                    self.assertEqual(page.evaluate("clickProbe.pending()"), 0)
                    self.assertTrue(page.evaluate("clickProbe.hit().on"))

                    energy = page.evaluate("""async () => {
                        const {RhythmMetronome}=await import("./rhythm-metronome.js");
                        const rate=48000,ctx=new OfflineAudioContext(1,rate,rate);
                        const metro=new RhythmMetronome();
                        [.05,.30,.55,.80].forEach(at=>metro.tick(ctx,ctx.destination,at));
                        const data=(await ctx.startRendering()).getChannelData(0);
                        return [.05,.16,.30,.42,.55,.67,.8,.91].map(t=>{
                          const seg=data.slice(t*rate,(t+.025)*rate);
                          return Math.sqrt(seg.reduce((sum,x)=>sum+x*x,0)/seg.length);
                        });
                    }""")
                    self.assertTrue(all(x > .01 for x in energy[::2]), energy)
                    self.assertTrue(all(x < .0001 for x in energy[1::2]), energy)
                    page.reload()
                    page.keyboard.down("Shift")
                    expect(clear).to_have_attribute("data-click-state", "off")
                    page.keyboard.up("Shift")
                    shortcut.click()
                    page.locator("#grid button").first.click()
                    self.assertFalse(page.evaluate("clickProbe.hit().on"))
            finally:
                server.shutdown()
                thread.join(timeout=2)
