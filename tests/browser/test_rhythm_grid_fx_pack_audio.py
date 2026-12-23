"""Pack-owned simulator Grid FX slot maps, project latches and actual wet PCM."""
import json
import math
import os
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from test_song_simulator import backbeat, call, running, sim


SLOTS = ["gater:4","reverser:1",None,"gater:2","vinyl:2",None,None,None,
         "phaser:1",None,"repeat:3",None,None,None,None,None]
DEFAULT = ["repeat:1","repeat:2","repeat:4","repeat:8","repeat:3","repeat:6",
           "reverser:1","reverser:4","gater:1","gater:2","gater:4","gater:8",
           "phaser:1","phaser:2","vinyl:1","vinyl:2"]


def write_map(card, slots, pack="00_Buddy"):
    (Path(card)/pack/"sim-grid-fx.json").write_text(json.dumps(dict(version=1, slots=slots)))


def layout_key(slots):
    return "|".join(slot or "-" for slot in slots)


def snapshot(url, pack, project, value=None):
    endpoint=url+sim.API+"?"+urlencode(dict(pack=pack,project=project))
    req=Request(endpoint,data=None if value is None else json.dumps(value).encode(),
                headers={"Content-Type":"application/json"})
    with urlopen(req, timeout=5) as response:
        return json.load(response)


def setup_card(card, url):
    a = backbeat()
    a.update(bpm=120,master=75,filter=0)
    call(url,a)
    # An older default-layout latch must not become whatever now occupies
    # pad 27 in a custom pack.
    sim.project_store.save(Path(card,"00_Buddy","Other"),
                           dict(a,stockGridFxLatch={"version":1,"enabled":True,"pads":[27]}),
                           dict(sim.IDENTITY,project=2))
    sim.project_store.save(Path(card,"01_Default","Default"),a,dict(sim.IDENTITY,pack="01_Default"))
    write_map(card,SLOTS)
    return a


class PackMap(unittest.TestCase):
    def test_pack_map_is_shared_and_rejects_stale_or_invalid_latch(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern=setup_card(card,url)
            observed=call(url)
            self.assertEqual(observed["stockGridFxSlots"],{"version":1,"slots":SLOTS})
            self.assertEqual(snapshot(url,"00_Buddy","Other")["stockGridFxSlots"],observed["stockGridFxSlots"])
            self.assertNotIn("stockGridFxSlots",snapshot(url,"01_Default","Default"))
            good={"version":2,"enabled":True,"pads":[17,18],"layout":layout_key(SLOTS)}
            with self.assertRaises(HTTPError) as err:
                call(url,dict(revision=observed["revision"],pattern=dict(pattern,stockGridFxSlots=observed["stockGridFxSlots"])))
            self.assertEqual(err.exception.code,400)
            result=call(url,dict(revision=observed["revision"],pattern=dict(pattern,stockGridFxLatch=good)))
            before=call(url)
            self.assertEqual(before["pattern"]["stockGridFxLatch"],good)
            self.assertEqual(result["revision"],before["revision"])
            for bad in (
                dict(good,pads=[17,20]), # two variants of the same family
                dict(good,pads=[19]), # unassigned
                dict(good,layout="invalid"),
            ):
                with self.assertRaises(HTTPError) as err:
                    call(url,dict(revision=before["revision"],pattern=dict(pattern,stockGridFxLatch=bad)))
                self.assertEqual(err.exception.code,400)
                self.assertEqual(call(url),before)
            # Older clients omit the latch field: a kit-only save must
            # preserve the existing custom latch rather than replace its map.
            call(url,dict(pattern,bpm=121))
            before=call(url)
            self.assertEqual(before["pattern"]["stockGridFxLatch"],good)
            self.assertEqual(before["pattern"]["bpm"],121)
            new=SLOTS[:]
            new[0],new[1]=new[1],new[0]
            write_map(card,new)
            with self.assertRaises(HTTPError) as err:
                call(url,dict(revision=before["revision"],pattern=dict(pattern,stockGridFxLatch=good)))
            self.assertEqual(err.exception.code,409)
            self.assertEqual(call(url)["revision"],before["revision"])
            self.assertEqual(call(url)["pattern"]["stockGridFxLatch"],good)
            write_map(card,[None]*15)
            with self.assertRaises(HTTPError) as err:
                call(url)
            self.assertEqual(err.exception.code,409)
            with self.assertRaises(HTTPError) as err:
                call(url,dict(revision=before["revision"],pattern=pattern))
            self.assertEqual(err.exception.code,409)
            write_map(card,new)
            self.assertEqual(call(url)["revision"],before["revision"])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1","opt-in Chromium Rhythm test")
    def test_custom_pad_families_play_and_own_latches_by_pack(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.packFxProbe={
                          active:()=>({gater:!!rig.performanceGater,division:rig.gaterDivision,reverse:!!rig.performanceReverser,
                                 repeat:!!rig.performanceBeatRepeat}),
                          async tone(){
                            await enable();
                            const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=750;gain.gain.value=.2;osc.connect(gain).connect(rig.input);
                            osc.start();this.osc=osc;
                          },
                          stop(){this.osc?.stop();}
                        };
                    """)
                page.route("**/lab.js",instrument)
                a=url+"/?card=sim&pattern=buddy-backbeat"
                page.goto(a)
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut=page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True)
                shortcut.click()
                fx=page.locator("#fxpad")
                fast=fx.get_by_role("button",name="Pad 17 · 1/16 Gater")
                reverse=fx.get_by_role("button",name="Pad 18 · 1/4 Reverser")
                empty=fx.get_by_role("button",name="Pad 19 · Empty")
                slow=fx.get_by_role("button",name="Pad 20 · 1/8 Gater")
                expect(empty).to_be_disabled()
                fast.hover()
                page.mouse.down()
                self.assertEqual(page.evaluate("packFxProbe.active().division"),4)
                page.mouse.up()
                expect(fast).to_have_attribute("aria-pressed","false")
                reverse.hover()
                page.mouse.down()
                self.assertTrue(page.evaluate("packFxProbe.active().reverse"))
                page.mouse.up()
                self.assertFalse(page.evaluate("packFxProbe.active().reverse"))
                fx.get_by_role("button",name="Pad 16 · Latch").click()
                slow.click()
                expect(slow).to_have_attribute("aria-pressed","true")
                fast.click()
                expect(slow).to_have_attribute("aria-pressed","false")
                expect(fast).to_have_attribute("aria-pressed","true")
                self.assertEqual(page.evaluate("packFxProbe.active().division"),4)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                saved=call(url)
                self.assertEqual(saved["pattern"]["stockGridFxLatch"],
                                 {"version":2,"enabled":True,"pads":[17],"layout":layout_key(SLOTS)})
                page.evaluate("packFxProbe.tone()")
                page.locator("#sampleRecKey").click()
                fixed=page.get_by_role("group",name="Sample recording length")
                fixed.get_by_role("button",name="Fixed recording length").click()
                fixed.get_by_role("button",name="8 steps",exact=True).click()
                page.locator("#recordOrgan").click()
                expect(page.get_by_role("button",name="Slot 9: Resample 9")).to_be_visible(timeout=5000)
                page.evaluate("packFxProbe.stop()")
                with page.expect_download() as dl:
                    page.get_by_role("button",name="Download WAV").click()
                with wave.open(str(dl.value.path()),"rb") as wav:
                    self.assertEqual(wav.getnframes(),48000)
                    pcm=[v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(48000))]
                windows=[math.sqrt(sum(v*v for v in pcm[i:i+240])/240)
                         for i in range(1920,len(pcm)-1920,240)]
                loud=sorted(windows)[int(len(windows)*.8)]
                starts=[i for i in range(1,len(windows))
                        if windows[i]<loud*.08 and windows[i-1]>=loud*.08]
                self.assertGreater(loud,.01)
                self.assertGreaterEqual(sum(abs((b-a)*.005-.125)<.021 for a,b in zip(starts,starts[1:])),4)
                self.assertEqual(call(url),saved,"resample never saves A")

                page.goto(a+"&pack=00_Buddy&project=Other")
                expect(page.locator("#status")).to_contain_text("revision 1")
                expect(page.locator("#status")).to_contain_text("Grid FX mapping changed")
                shortcut.click()
                expect(fast).to_have_attribute("aria-pressed","false")
                expect(empty).to_be_disabled()
                self.assertFalse(page.evaluate("packFxProbe.active().repeat"))
                page.goto(a)
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(fast).to_have_attribute("aria-pressed","true")
                # Replacing the pack map cannot reinterpret the old latched
                # pad as a different effect. Reload, warn, then select anew.
                remapped=SLOTS[:]
                remapped[0],remapped[1]=remapped[1],remapped[0]
                write_map(card,remapped)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("Grid FX pack mapping changed")
                self.assertEqual(call(url)["revision"],saved["revision"])
                expect(fast).to_have_attribute("aria-pressed","true")
                page.locator("#load").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("Grid FX mapping changed")
                expect(fx.get_by_role("button",name="Pad 17 · 1/4 Reverser")).to_have_attribute("aria-pressed","false")
                expect(fx.get_by_role("button",name="Pad 18 · 1/16 Gater")).to_have_attribute("aria-pressed","false")
                self.assertEqual(page.evaluate("packFxProbe.active().gater"),False)
                self.assertEqual(page.evaluate("packFxProbe.active().reverse"),False)
                page.goto(a+"&pack=01_Default&project=Default")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut.click()
                expect(fx.get_by_role("button",name="Pad 17 · 1/4 Beat Repeat")).to_be_visible()
                expect(fx.get_by_role("button",name="Pad 27 · 1/16 Gater")).to_be_visible()
                # At cold open a malformed file is not evidence of the
                # default mapping. No performance pad or latch can activate.
                write_map(card,[None]*15)
                page.goto(a)
                expect(page.locator("#status")).to_contain_text("Invalid simulator Grid FX pack mapping")
                shortcut.click()
                expect(fx.get_by_role("button",name="Pad 17 · Pack map unavailable")).to_be_disabled()
                expect(fx.get_by_role("button",name="Pad 16 · Latch")).to_be_disabled()
                self.assertFalse(page.evaluate("packFxProbe.active().gater"))
