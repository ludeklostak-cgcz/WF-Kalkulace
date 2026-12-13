import sys
from playwright.sync_api import sync_playwright
OUT = "/home/claude/wf-kalkulace/app/static/navod/"
def uloz(pg, nazev, sel=None, clip=None, pad=8):
    if sel:
        el = pg.locator(sel).first
        b = el.bounding_box()
        clip = {"x": max(b["x"] - pad, 0), "y": max(b["y"] - pad, 0), "width": b["width"] + 2 * pad, "height": b["height"] + 2 * pad}
    pg.screenshot(path=OUT + nazev, clip=clip)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1440, "height": 860}, device_scale_factor=1)
    pg.goto("file:///tmp/np/n_poptavka.html"); pg.wait_for_timeout(200)
    uloz(pg, "obrazovka.png", clip={"x": 0, "y": 0, "width": 1440, "height": 860})
    uloz(pg, "poptavka-hlava.png", ".poptavka-hlava, .karta")
    uloz(pg, "panel.png", "#bocni-panel", pad=0)
    pg.goto("file:///tmp/np/n_kalkulace.html"); pg.wait_for_timeout(200)
    uloz(pg, "kalkulace-akce.png", ".akce-kalkulace")
    uloz(pg, "kalkulace-cisla.png", ".moduly.cisla")
    pg.goto("file:///tmp/design/poptavky.html"); pg.wait_for_timeout(200)
    uloz(pg, "mrizka.png", clip={"x": 240, "y": 56, "width": 1200, "height": 520})
    pg.goto("file:///tmp/np/n_poptavka.html")
    pg.evaluate("document.getElementById('napoveda-volba').open = true")
    uloz(pg, "menu-napoveda.png", clip={"x": 1060, "y": 0, "width": 380, "height": 400})
    pg.goto("file:///tmp/design/firmy_1.html"); pg.wait_for_timeout(200)
    uloz(pg, "firma.png", clip={"x": 240, "y": 56, "width": 1200, "height": 560})
    pg.goto("file:///tmp/design/zakazky.html")
    uloz(pg, "zakazky.png", clip={"x": 240, "y": 56, "width": 1200, "height": 480})
    pg.goto("file:///tmp/design/ukoly.html")
    uloz(pg, "ukoly.png", clip={"x": 240, "y": 56, "width": 1200, "height": 480})
    b.close()
print("ok")
