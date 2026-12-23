"""End-to-end import and download checks with an isolated output library."""

import json
import os
import shutil
import tempfile
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from qqfc.serve import create_server


def check(page, url, shots):
    errors = []
    page.on("pageerror", lambda ex: errors.append(str(ex)))
    page.goto(url + "#upload")
    page.wait_for_selector("dialog[open]")
    page.screenshot(path=shots / "upload.png")
    page.locator("#source").set_input_files(
        {"name": "broken.rep", "mimeType": "application/octet-stream", "buffer": b"bad"}
    )
    page.locator("#parse").click()
    page.wait_for_selector("#importStatus.problem")
    page.locator("#source").set_input_files("exports/tiangong_84510/private/original.rep")
    page.locator("#parse").click()
    page.wait_for_selector("#archive")
    assert "1268" in page.locator("#frame").inner_text()
    folder = page.locator(".replayFolder[open]")
    assert "天工水城" in folder.locator("summary").inner_text()
    driver = folder.locator(".item.chosen small bdi").inner_text()
    assert driver and driver in page.locator("h1").inner_text()
    assert "天工水城" not in folder.locator(".item.chosen").inner_text()
    assert folder.locator(".item.chosen strong").inner_text() == "01:24.510"
    assert folder.locator(".item.chosen small").inner_text() == f"{driver} · 1268 帧"
    folder.locator("summary").click()
    assert not page.locator(".item.chosen").is_visible()
    page.locator("#search").fill(driver)
    assert page.locator(".item.chosen").is_visible()
    page.locator("#search").fill("")
    with page.expect_download() as trajectory:
        page.locator("#save").click()
    assert "driver" not in json.loads(trajectory.value.path().read_bytes())
    page.locator('[data-skill="21"]').click()
    assert page.locator("#seek").input_value() == "57469"
    assert "侧身" in page.locator("#keys .key.on").all_text_contents()
    assert "侧身漂移" in page.locator("#skillBadge").inner_text()
    page.locator('[data-skill="22"]').click()
    assert page.locator("#seek").input_value() == "11668"
    page.locator("#skillNext").click()
    assert page.locator("#seek").input_value() == "22874"
    page.locator('[data-skill="66"]').click()
    assert page.locator("#seek").input_value() == "6535"
    assert page.locator("#skillTime option").count() == 6
    page.locator('[data-skill="21"]').click()
    page.screenshot(path=shots / "skills.png")
    page.locator("#skillCatalog summary").click()
    page.wait_for_selector("#skillResults button")
    assert page.locator("#skillResults button").count() == 103
    page.locator("#skillSearch").fill("弹射甩尾")
    page.locator("#skillResults button").click()
    assert page.locator("#seek").input_value() == "23274"
    page.locator("#nitro summary").click()
    assert page.locator("#nitro tbody tr").count() == 23
    assert page.locator("#nitro .missingKey").count() == 10
    page.locator("#nitro tbody button").nth(2).click()
    assert page.locator("#seek").input_value() == "8622"
    page.locator("#nitro summary").click()
    page.locator(".audit summary").click()
    page.screenshot(path=shots / "parsed.png")
    with page.expect_download() as z:
        page.locator("#archive").click()
    with ZipFile(z.value.path()) as archive:
        assert "race_with_track.csv" in archive.namelist()
        assert "pet_effects.csv" in archive.namelist()
        assert "skills.csv" in archive.namelist()
        assert "nitro_audit.csv" in archive.namelist()
        assert not any("private" in name for name in archive.namelist())
    with page.expect_download() as f:
        page.locator("#raceCSV").click()
    assert len(f.value.path().read_bytes().splitlines()) == 1269
    page.reload()
    page.wait_for_selector("#archive")
    page.locator("#importReplay").click()
    rep = Path("exports/tiangong_84510/private/original.rep").read_bytes()
    page.locator("#source").set_input_files(
        [
            {"name": name, "mimeType": "application/octet-stream", "buffer": data}
            for name, data in [("one.rep", rep), ("bad.rep", b"bad"), ("two.rep", rep)]
        ]
    )
    page.locator("#parse").click()
    page.wait_for_selector("#batchReport")
    assert "已有 2 · 失败 1" in page.locator("#importStatus").inner_text()
    assert "bad.rep" in page.locator("#batchErrors").inner_text()
    page.locator("#batchReport").click()
    page.wait_for_selector("#datasetGroups section")
    assert "独立场次 1" in page.locator("#datasetInfo").inner_text()
    page.screenshot(path=shots / "dataset.png")
    page.locator("#closeDataset").click()
    if os.environ.get("POSTER"):
        page.locator("#importReplay").click()
        page.locator("#source").set_input_files(os.environ["POSTER"])
        page.locator("#parse").click()
        page.locator("#parse").wait_for(state="attached")
        page.locator("#importer:not([open]), #importStatus.problem").first.wait_for(
            state="attached", timeout=50000
        )
        assert not page.locator("#importer").is_visible(), page.locator(
            "#importStatus"
        ).inner_text()
        assert "1268" in page.locator("#frame").inner_text()
        print("Official QR passed")
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#importReplay").click()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.screenshot(path=shots / "uploadMobile.png")
    assert not errors, errors
    print("Upload browser checks passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
        root = Path(d)
        (root / "catalog").mkdir()
        shutil.copyfile("exports/index.html", root / "index.html")
        shutil.copyfile("exports/catalog/names.json", root / "catalog/names.json")
        shutil.copytree("exports/maps/206", root / "maps/206")
        with create_server(root, 0) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH"))
            try:
                check(
                    browser.new_page(viewport={"width": 1400, "height": 920}),
                    f"http://127.0.0.1:{server.server_port}/",
                    Path(".analysis"),
                )
            finally:
                browser.close()
                server.shutdown()
