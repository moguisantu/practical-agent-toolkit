"""Optional: check locally generated reports in offline Chromium, using synthetic files only."""
import json
import os
from pathlib import Path
import shutil
import sys
from playwright.sync_api import sync_playwright


def check(page_file, wav_file):
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("chromium"))
        for width in (320, 390, 1280):
            ctx = browser.new_context(viewport={"width": width, "height": 760}, offline=True)
            page = ctx.new_page()
            errors, network = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: network.append(req.url) if req.url.startswith(("http:", "https:")) else None)
            page.goto(page_file.as_uri())
            assert page.locator("article").count() == 8
            page.locator("#pick").set_input_files(str(wav_file))
            page.wait_for_function("document.querySelector('#status').textContent.includes('已匹配')")
            page.locator("#filter").select_option(label="优先试听")
            assert 0 < page.locator("article").count() < 8
            item = page.locator("article").first
            item_id = item.locator("h2").inner_text().split()[0][1:]
            item.locator("select").select_option(label="需重录")
            with page.expect_download() as download:
                page.locator("#exp").click()
            decisions = json.loads(Path(download.value.path()).read_text(encoding="utf-8"))["decisions"]
            assert any(d["id"] == item_id and d["decision"] == "需重录" for d in decisions)
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")
            assert not errors and not network
            ctx.close()
            print(f"{width}px: offline HTML, WAV match, filter and decision export passed")
        browser.close()


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
