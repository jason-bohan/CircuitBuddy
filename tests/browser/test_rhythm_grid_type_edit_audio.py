"""Edit-mode type drafts, compatible latch safety, explicit pack persistence."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import layout_key, setup_card, write_map
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class GridTypeEdit(unittest.TestCase):
    def test_edit_type_preserves_other_latch_and_requires_explicit_pack_save(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card,grid_fx_pack_edits=True) as url, sync_playwright() as pw:
            setup_card(card,url)
            slots=["repeat:4","gater:4"]+[None]*14
            write_map(card,slots)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.typeEditProbe={
                          active:()=>gridFamilies.map(f=>[f.activePad,f.latchedPad]),
                          live:()=>[!!rig.performanceBeatRepeat,!!rig.performanceReverser,!!rig.performanceGater],
                          draft:()=>gridDraftSlots
                        };
                    """)
                page.route("**/lab.js",instrument)
                start=url+"/?card=sim&pattern=buddy-backbeat"
                page.goto(start)
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut=page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True)
                shortcut.click()
                fx=page.locator("#fxpad")
                first=fx.locator('[data-pad="17"]')
                second=fx.locator('[data-pad="18"]')
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                edit=fx.get_by_role("button",name="Pad 15 · Edit")
                type_dial=page.get_by_label("Grid FX Type",exact=True)
                save_pack=page.get_by_role("button",name="Save Grid FX Pack",exact=True)
                discard=page.get_by_role("button",name="Discard Grid FX Draft",exact=True)
                latch.click()
                second.click()
                # Save the initial project with only Gater latched.
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                baseline=call(url)
                self.assertEqual(baseline["pattern"]["stockGridFxLatch"]["pads"],[18])
                edit.click()
                first.hover()
                page.mouse.down()
                expect(type_dial).to_have_attribute("aria-valuetext","Beat Repeat")
                type_dial.fill("1")
                expect(first).to_have_attribute("aria-label","Pad 17 · 1/4 Reverser · Draft")
                self.assertEqual(page.evaluate("typeEditProbe.live()"),[False,True,True])
                page.mouse.up()
                self.assertEqual(page.evaluate("typeEditProbe.active()")[1:3],[[17,17],[18,18]])
                expect(save_pack).to_be_enabled()
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("Save Grid FX Pack or discard")
                self.assertEqual(call(url),baseline)
                # Reload restores the type draft but never restores a latch
                # that was not saved in the original project.
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(first).to_have_attribute("aria-label","Pad 17 · 1/4 Reverser · Draft")
                self.assertEqual(page.evaluate("typeEditProbe.active()")[1:3],[[None,None],[18,18]])
                first.click()
                expect(save_pack).to_be_enabled()
                save_pack.click()
                expect(page.locator("#status")).to_contain_text("Saved Grid FX pack")
                expect(first).to_have_attribute("aria-label","Pad 17 · 1/4 Reverser")
                committed=call(url)
                self.assertEqual(committed["pattern"],baseline["pattern"])
                self.assertEqual(committed["revision"],baseline["revision"])
                self.assertEqual(committed["stockGridFxSlots"]["slots"],["reverser:1","gater:4"]+[None]*14)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"],{"version":2,"enabled":True,"pads":[17,18],
                                                                            "layout":layout_key(committed["stockGridFxSlots"]["slots"])})
                # A latched source may audition a new type but not replace
                # its stored slot underneath the project latch.
                edit.click()
                first.hover()
                page.mouse.down()
                type_dial.press("End")
                expect(first).to_have_attribute("aria-label","Pad 17 · Low-pass Auto Filter · Audition")
                page.mouse.up()
                expect(first).to_have_attribute("aria-label","Pad 17 · 1/4 Reverser")
                self.assertEqual(page.evaluate("typeEditProbe.active()")[1:3],[[17,17],[18,18]])
                expect(save_pack).to_be_disabled()
                # Unlatch the first pad, then hold to make a new persistent
                # draft. Explicit Discard preserves only compatible latches.
                first.click()
                expect(first).to_have_attribute("aria-pressed","false")
                first.hover()
                page.mouse.down()
                type_dial.press("End")
                page.mouse.up()
                expect(first).to_have_attribute("aria-label","Pad 17 · Low-pass Auto Filter · Draft")
                expect(discard).to_be_visible()
                before_discard=call(url)
                discard.click()
                expect(first).to_have_attribute("aria-label","Pad 17 · 1/4 Reverser")
                expect(first).to_have_attribute("aria-pressed","false")
                expect(second).to_have_attribute("aria-pressed","true")
                self.assertEqual(call(url),before_discard)
                fresh=browser.new_page()
                fresh.goto(start)
                expect(fresh.locator("#status")).to_contain_text("revision 3")
                fresh.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True).click()
                expect(fresh.locator('#fxpad [data-pad="17"]')).to_have_attribute("aria-label","Pad 17 · 1/4 Reverser")
                expect(fresh.locator('#fxpad [data-pad="17"]')).to_have_attribute("aria-pressed","true")
