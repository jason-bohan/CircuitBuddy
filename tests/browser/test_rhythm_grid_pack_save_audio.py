"""Explicit simulator-only Grid FX pack configuration save and revision guard."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from test_rhythm_grid_fx_pack_audio import layout_key, setup_card, snapshot, write_map
from test_song_simulator import call, running


def pack_save(url, revision, edits, pack="00_Buddy", project="Buddy Backbeat", slots=None):
    endpoint=url+"/api/simulator/grid-fx-pack?"+urlencode(dict(pack=pack,project=project))
    record=dict(revision=revision,edits=edits)
    if slots is not None:
        record["slots"]=slots
    req=Request(endpoint,data=json.dumps(record).encode(),
                headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=5) as response:
        return json.load(response)


class PackSaveApi(unittest.TestCase):
    def test_explicit_opt_in_revision_guard_and_project_isolation(self):
        with tempfile.TemporaryDirectory() as card, running(card,grid_fx_pack_edits=True) as url:
            setup_card(card,url)
            a=call(url)
            b=snapshot(url,"00_Buddy","Other")
            other=snapshot(url,"01_Default","Default")
            self.assertTrue(a["stockGridFxPackWritable"])
            revision=a["stockGridFxPackRevision"]
            self.assertEqual(revision,b["stockGridFxPackRevision"])
            edits={"17":{"division":8},"21":{"params":{"hiss":0}}}
            result=pack_save(url,revision,edits)
            self.assertNotEqual(result["stockGridFxPackRevision"],revision)
            p=Path(card)/"00_Buddy"/"sim-grid-fx.json"
            saved=json.loads(p.read_text())
            self.assertEqual(saved["version"],2)
            self.assertEqual(saved["edits"],edits)
            self.assertEqual(call(url)["pattern"],a["pattern"])
            self.assertEqual(call(url)["revision"],a["revision"])
            self.assertEqual(snapshot(url,"00_Buddy","Other")["pattern"],b["pattern"])
            self.assertEqual(snapshot(url,"01_Default","Default"),other)
            self.assertEqual(snapshot(url,"00_Buddy","Other")["stockGridFxSlots"],saved)
            before=p.read_bytes()
            with self.assertRaises(HTTPError) as e:
                pack_save(url,revision,{})
            self.assertEqual(e.exception.code,409)
            for invalid in ({"17":{"division":77}},{"21":{"params":{"hiss":101}}},{"19":{"division":4}}):
                with self.assertRaises(HTTPError) as e:
                    pack_save(url,result["stockGridFxPackRevision"],invalid)
                self.assertEqual(e.exception.code,400)
            self.assertEqual(p.read_bytes(),before)
            # Failed replacement cannot damage the preceding readable fixture
            # or leave a temporary pack file behind.
            with patch("song_simulator.os.replace",side_effect=OSError("test write error")):
                with self.assertRaises(HTTPError) as e:
                    pack_save(url,result["stockGridFxPackRevision"],{})
            self.assertEqual(e.exception.code,503)
            self.assertEqual(p.read_bytes(),before)
            self.assertEqual(list(p.parent.glob(".sim-grid-fx-*")),[])
            # A genuine external remap invalidates a stale editor even if
            # the selected project has not changed at all.
            remapped=["gater:2"]+[None]*15
            write_map(card,remapped)
            mapped=p.read_bytes()
            with self.assertRaises(HTTPError) as e:
                pack_save(url,result["stockGridFxPackRevision"],{})
            self.assertEqual(e.exception.code,409)
            self.assertEqual(p.read_bytes(),mapped)

    def test_explicit_slot_type_change_checks_new_family_and_retires_stale_latch(self):
        with tempfile.TemporaryDirectory() as card, running(card,grid_fx_pack_edits=True) as url:
            setup_card(card,url)
            initial=call(url)
            slots=initial["stockGridFxSlots"]["slots"]
            latch={"version":2,"enabled":True,"pads":[17],"layout":layout_key(slots)}
            call(url,dict(revision=initial["revision"],pattern=dict(initial["pattern"],stockGridFxLatch=latch)))
            old=call(url)
            revision=old["stockGridFxPackRevision"]
            changed=slots[:]
            changed[0]="digitise:1"
            with self.assertRaises(HTTPError) as e:
                pack_save(url,revision,{"17":{"division":8}},slots=changed)
            self.assertEqual(e.exception.code,400)
            self.assertEqual(call(url),old)
            invalid=changed[:]
            invalid[0]="unknown:1"
            with self.assertRaises(HTTPError) as e:
                pack_save(url,revision,{},slots=invalid)
            self.assertEqual(e.exception.code,400)
            self.assertEqual(call(url),old)
            result=pack_save(url,revision,{"17":{"params":{"bitcrush":90}}},slots=changed)
            current=call(url)
            self.assertEqual(current["stockGridFxSlots"]["slots"],changed)
            self.assertEqual(current["stockGridFxSlots"]["edits"],{"17":{"params":{"bitcrush":90}}})
            self.assertEqual(current["pattern"],old["pattern"])
            self.assertEqual(current["revision"],old["revision"])
            with self.assertRaises(HTTPError) as e:
                call(url,dict(revision=current["revision"],pattern=current["pattern"]))
            self.assertEqual(e.exception.code,409)
            self.assertEqual(call(url),current)
            with self.assertRaises(HTTPError) as e:
                pack_save(url,revision,{},slots=slots)
            self.assertEqual(e.exception.code,409)
            self.assertEqual(call(url)["stockGridFxPackRevision"],result["stockGridFxPackRevision"])

    def test_read_only_server_refuses_pack_writes(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            setup_card(card,url)
            p=Path(card)/"00_Buddy"/"sim-grid-fx.json"
            before=p.read_bytes()
            with self.assertRaises(HTTPError) as e:
                pack_save(url,"0"*64,{})
            self.assertEqual(e.exception.code,403)
            self.assertEqual(p.read_bytes(),before)


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class PackSaveBrowser(unittest.TestCase):
    def test_explicit_pack_save_reopens_in_new_tab_and_refuses_stale_draft(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card,grid_fx_pack_edits=True) as url, sync_playwright() as pw:
            setup_card(card,url)
            write_map(card,["gater:4","repeat:4"]+[None]*14)
            before=call(url)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                start=url+"/?card=sim&pattern=buddy-backbeat"

                def prepare(page,value):
                    page.goto(start)
                    expect(page.locator("#status")).to_contain_text("revision 1")
                    page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True).click()
                    fx=page.locator("#fxpad")
                    fx.get_by_role("button",name="Pad 15 · Edit").click()
                    pad=fx.locator('[data-pad="17"]')
                    pad.hover()
                    page.mouse.down()
                    rate=page.get_by_label("Gater Rate",exact=True)
                    rate.fill(str(value))
                    expect(rate).to_have_value(str(value))
                    page.mouse.up()
                    save=page.get_by_role("button",name="Save Grid FX Pack",exact=True)
                    expect(save).to_be_enabled()
                    return save

                first=browser.new_page()
                stale=browser.new_page()
                save=prepare(first,1)
                stale_save=prepare(stale,3)
                self.assertEqual(call(url)["stockGridFxSlots"]["version"],1)
                save.click()
                expect(first.locator("#status")).to_contain_text("Saved Grid FX pack")
                expect(save).to_be_disabled()
                expect(first.locator('#fxpad [data-pad="17"]')).to_have_attribute("aria-label","Pad 17 · 1/8 Gater · Pack preset")
                saved=call(url)
                self.assertEqual(saved["stockGridFxSlots"]["edits"],{"17":{"division":2}})
                self.assertEqual(saved["revision"],before["revision"])
                self.assertEqual(saved["pattern"],before["pattern"])
                stale_save.click()
                expect(stale.locator("#status")).to_contain_text("Grid FX pack changed")
                self.assertEqual(call(url),saved)
                fresh=browser.new_page()
                fresh.goto(start)
                expect(fresh.locator("#status")).to_contain_text("revision 1")
                fresh.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True).click()
                fx=fresh.locator("#fxpad")
                expect(fx.locator('[data-pad="17"]')).to_have_attribute("aria-label","Pad 17 · 1/8 Gater · Pack preset")
                fx.locator('[data-pad="17"]').hover()
                fresh.mouse.down()
                expect(fresh.get_by_label("Gater Rate",exact=True)).to_have_value("1")
                fresh.mouse.up()
                expect(fresh.get_by_role("button",name="Save Grid FX Pack",exact=True)).to_be_disabled()
                # Project SAVE does not implicitly mutate pack.
                fresh.locator("#save").evaluate("(b)=>b.click()")
                expect(fresh.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["stockGridFxSlots"],saved["stockGridFxSlots"])
