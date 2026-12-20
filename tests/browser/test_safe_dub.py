"""Browser-only loop dubbing through the actual page and IndexedDB."""
import io
import math
import os
import struct
import tempfile
import unittest
import wave

from test_song_simulator import running


def loop_wav():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((2, 2, 48000, 0, "NONE", ""))
        wav.writeframes(b"".join(
            struct.pack("<hh", round(12000 * math.sin(2 * math.pi * 440 * i / 48000)),
                        round(10000 * math.sin(2 * math.pi * 660 * i / 48000)))
            for i in range(6000)))
    return buffer.getvalue()


@unittest.skipUnless(os.getenv("CB_BROWSER_SAFE_DUB_TEST"), "Set CB_BROWSER_SAFE_DUB_TEST for Chromium")
class SafeDubTest(unittest.TestCase):
    def test_audition_cancel_commit_and_occupied_race(self):
        from playwright.sync_api import expect, sync_playwright
        original = loop_wav()
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                context = browser.new_context()
                page = context.new_page()
                page.goto(url + "/")
                page.locator("#panelSettings").evaluate("(d) => d.showModal()")
                page.get_by_role("link", name="Safe Dub", exact=True).click()
                expect(page.get_by_role("heading", name="Safe Dub")).to_be_visible()

                def choose_file(tab, name):
                    tab.locator("#loopFile").set_input_files(
                        {"name": name, "mimeType": "audio/wav", "buffer": original})
                    tab.locator("#importLoop").click()
                    expect(tab.locator("#status")).to_contain_text("Imported " + name)

                def prepare(tab):
                    tab.locator("#auditionDub").click()
                    expect(tab.locator("#status")).to_contain_text("Preview ready")

                choose_file(page, "loop.wav")
                expect(page.locator("#targetSlot")).to_have_value("2")
                prepare(page)
                page.wait_for_function("document.querySelector('#dubPlayer').duration === .25")
                page.locator("#cancelDub").click()
                expect(page.locator("#dubPlayer")).to_be_hidden()
                expect(page.locator("#slotList li").nth(1)).to_have_text("Empty")
                expect(page.locator("#saveDub")).to_be_disabled()

                prepare(page)
                # Fill the selected destination from another tab after audition.
                other = context.new_page()
                other.goto(url + "/safe-dub.html")
                expect(other.locator("#targetSlot")).to_have_value("2")
                choose_file(other, "keep.wav")
                page.locator("#saveDub").click()
                expect(page.locator("#status")).to_contain_text("Nothing was overwritten")
                expect(page.locator("#slotList li").nth(1)).to_have_text("keep.wav")
                expect(page.locator("#targetSlot")).to_have_value("3")
                prepare(page)
                page.locator("#saveDub").click()
                expect(page.locator("#status")).to_contain_text("Saved half-speed dub to slot 3")
                page.reload()
                expect(page.locator("#slotList li").nth(2)).to_have_text("loop · Half speed.wav")

                rows = page.evaluate("""async () => {
                    const db = await new Promise((resolve, reject) => {
                        const r = indexedDB.open("CircuitBuddy.SafeDub",1);
                        r.onsuccess=()=>resolve(r.result); r.onerror=()=>reject(r.error);
                    });
                    const entries = await new Promise((resolve,reject) => {
                        const r=db.transaction("slots").objectStore("slots").getAll();
                        r.onsuccess=()=>resolve(r.result); r.onerror=()=>reject(r.error);
                    });
                    return Promise.all(entries.map(async row=>({
                        slot:row.slot, bytes:Array.from(new Uint8Array(await row.blob.arrayBuffer())),
                    })));
                }""")
                self.assertEqual([row["slot"] for row in rows], [1, 2, 3])
                self.assertEqual(bytes(rows[0]["bytes"]), original)
                self.assertEqual(bytes(rows[1]["bytes"]), original)
                with wave.open(io.BytesIO(bytes(rows[2]["bytes"])), "rb") as dub:
                    self.assertEqual((dub.getnchannels(), dub.getframerate(), dub.getnframes()), (2, 48000, 12000))
                    frames = list(struct.iter_unpack("<hh", dub.readframes(12000)))
                    # Positive crossings in the interior: half the original pitch in each channel.
                    for ch, expected in enumerate((220, 330)):
                        crossings = sum(a[ch] <= 0 < b[ch] for a, b in zip(frames[500:11500], frames[501:11501]))
                        self.assertAlmostEqual(crossings * 48000 / 11000, expected, delta=5)
