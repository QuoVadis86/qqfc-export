"""Optional end-to-end checks. Run from the repository root after building the viewer."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def test_viewer(browser, url, shots, exports):
    page = browser.new_page(viewport={"width": 1400, "height": 880})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(url)
    page.wait_for_selector("#canvas")
    assert page.evaluate("""[0,45,90,180,270,359].every(yaw=>{
      const r=yaw*Math.PI/180;
      const [u,v]=projectXZ([Math.sin(r),Math.cos(r)],0,0,1,0,0);
      const angle=headingRadians(yaw);
      return Math.hypot(u-Math.sin(angle),v+Math.cos(angle))<1e-8;
    })""")
    page.wait_for_timeout(250)
    page.screenshot(path=str(shots / "map.png"))
    page.locator("#search").fill("天工水城")
    page.locator(".item").first.click()
    page.locator("#open").click()
    initial_runs = page.locator(".item").count()
    if page.locator(".audit").count():
        page.locator(".audit summary").click()
        assert "原始包重组一致" in page.locator(".audit p").inner_text()
        page.locator(".audit summary").click()
    page.locator("#play").click()
    page.wait_for_timeout(500)
    page.locator("#play").click()
    assert int(page.locator("#seek").input_value()) > 80
    page.locator("#next").click()
    page.locator("#follow").click()
    page.locator("#seek").evaluate("s=>{s.value=18400;s.dispatchEvent(new Event('input'))}")
    page.screenshot(path=str(shots / "replay.png"))
    with page.expect_download() as download:
        page.locator("#save").click()
    page.locator("#file").set_input_files(download.value.path())
    page.wait_for_function("n=>document.querySelectorAll('.item').length===n+1", arg=initial_runs)
    page.locator("[data-tab=pet]").click()
    page.locator("#search").fill("27484")
    page.locator(".item").first.click()
    assert "雀焰女王" in page.locator("h1").inner_text()
    page.locator("#lev2").select_option(index=0)
    page.screenshot(path=str(shots / "pets.png"))
    if page.evaluate("Boolean(db.models?.length)"):
        assert page.evaluate("""db.models.every(m => {
            const {parts}=unpackVehicle(m);
            return parts.length===m.parts && parts[0].positions.length===m.vertices*3
              && parts.reduce((n,p)=>n+p.indices.length,0)===m.triangles*3
              && parts.some(p=>!!p.texture)===m.textured;
        })""")
        assert (
            page.locator(".gallery img").count()
            == page.evaluate("db.icons.filter(i=>i.id===27484 && i.category==='pet').length")
            > 0
        )
        page.locator("[data-tab=car]").click()
        page.locator("[data-filter='1']").click()
        page.locator("#search").fill("00530")
        page.locator(".item").first.click()
        assert "扭扭鲸灵" in page.locator("h1").inner_text()
        page.wait_for_timeout(650)
        page.screenshot(path=str(shots / "vehicle.png"))
        mesh = page.locator("#bodyMesh")
        before = mesh.screenshot()
        page.locator("#plus").click()
        assert before != mesh.screenshot()
        page.locator("#fit").click()
        with page.expect_download() as model:
            page.locator("#glb").click()
        assert (
            model.value.path().read_bytes()
            == (exports / "assets/models/ncar_00530.glb").read_bytes()
        )
        page.locator("#search").fill("ncar_00055")
        page.locator(".item").first.click()
        page.locator("#variant").select_option(index=1)
        assert "skin_00001" in page.locator(".foot small").inner_text()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator("[data-filter='0']").click()
        page.locator("#search").fill("10006")
        page.locator(".item").first.click()
        assert page.locator(".chosen img").first.evaluate("img=>img.naturalWidth") == 128
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("[data-tab=map]").click()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print("Browser checks passed")


if __name__ == "__main__":
    exports = Path(os.environ.get("EXPORT_ROOT", "exports"))
    shots = Path(".analysis") / exports.name
    shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME_PATH"))
        test_viewer(
            browser,
            os.environ.get("PREVIEW_URL", (exports / "index.html").resolve().as_uri()),
            shots,
            exports,
        )
        browser.close()
