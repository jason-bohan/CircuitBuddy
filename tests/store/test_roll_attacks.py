"""Check held and rearticulated notes in the main Rings roll and compact renderer."""
import os
import tempfile
import unittest

from test_rings_project import rings
from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RINGS_TEST"), "Set CB_BROWSER_RINGS_TEST for Playwright")
class RollAttacks(unittest.TestCase):
    def test_wrapped_tail_and_adjacent_attacks(self):
        from playwright.sync_api import expect, sync_playwright

        notes = [dict(step=s, pitch=60, gate=g, velocity=100) for s, g in [(14, 4), (2, 1), (3, 1)]]
        lane = dict(length=16, notes=notes, level=75, base=60)
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            revision = call(url, backbeat())["revision"]
            rings(url, dict(revision=revision, rings=lane, hits=[]))
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/?pattern=buddy-backbeat&engine=organ&view=rings&card=sim")
                full = page.locator("#ringsRoll svg")
                expect(full.locator("[data-note-attack]")).to_have_count(3)
                # Render the same notes with the compact FM-1 dimensions.
                page.evaluate("""async lane => {
                    const {drawOrganNotes} = await import('/organ-roll.js');
                    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
                    svg.id = 'compact-test'; document.body.append(svg);
                    drawOrganNotes(svg,lane,true)(0);
                }""", lane)
                for svg in (full, page.locator("#compact-test")):
                    wrapped = svg.locator('rect[data-start="14"]')
                    expect(wrapped).to_have_count(2)
                    self.assertEqual(sorted(svg.locator("[data-note-attack]").evaluate_all(
                        "ns => ns.map(n => +n.dataset.noteAttack)")), [2, 3, 14])
                    # The tail touches step 1 without acquiring a second attack.
                    self.assertEqual(wrapped.last.get_attribute("x"),
                                     svg.locator("line").first.get_attribute("x1"))
                    tip = wrapped.last.locator("title")
                    expect(tip).to_contain_text("held across loop")
                full.locator('rect[data-start="14"]').last.click()
                expect(full.locator('rect[data-start="14"][aria-pressed="true"]')).to_have_count(2)
                page.locator('[data-rings-edit="longer"]').click()
                expect(full.locator('rect[data-start="14"][data-gate="5"]')).to_have_count(2)
                expect(full.locator('rect[data-gate="1"]')).to_have_count(2)


if __name__ == "__main__":
    unittest.main()
