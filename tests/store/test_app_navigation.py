"""Follow the app switcher across the repo preview, standalone web root and Bench."""
import os
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(os.getenv("CB_BROWSER_EXECUTABLE"), "local Chromium executable is not configured")
class AppNavigation(unittest.TestCase):
    def test_switch_apps_from_each_serving_layout(self):
        from playwright.sync_api import expect, sync_playwright

        repo = "http://127.0.0.1:8741"
        custom = "http://127.0.0.1:18833/repo"
        simulator = "http://127.0.0.1:8734/?pattern=buddy-backbeat"
        bench = "http://127.0.0.1:8765/"
        documents = {bench: "tools/emulation_dashboard/index.html", simulator: "web/index.html"}
        for origin in (repo, custom):
            documents[origin + "/web/"] = "web/index.html"
            documents[origin + "/design/playground/"] = "design/playground/index.html"

        # Serve only the three real entry documents. The test never opens emulators or MIDI.
        def serve(route):
            path = documents.get(route.request.url)
            if path:
                route.fulfill(path=ROOT / path, content_type="text/html")
            else:
                route.abort()

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ["CB_BROWSER_EXECUTABLE"])
            page = browser.new_page(viewport={"width": 390, "height": 840})
            page.route("**/*", serve)
            nav = page.get_by_role("navigation", name="CircuitBuddy apps")

            def follow(label, destination):
                nav.get_by_role("link", name=label, exact=True).click()
                expect(page).to_have_url(destination)
                expect(nav.locator('[aria-current="page"]')).to_have_text(label)

            page.goto(custom + "/web/")
            follow("Explore Designs", custom + "/design/playground/")
            follow("Play", custom + "/web/")
            follow("Test Firmware", bench)
            follow("Play", repo + "/web/")
            page.goto(simulator)
            follow("Explore Designs", repo + "/design/playground/")
            follow("Test Firmware", bench)
            follow("Explore Designs", repo + "/design/playground/")
            browser.close()
