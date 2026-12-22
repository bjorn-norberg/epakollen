"""Ritar delningsbilden icons/og.jpg (1200 x 630) som visas när sidan delas.

    python scripts/make_og.py

Kräver internet, Edge och Playwright + Pillow (pip install playwright pillow). Telefonen visar livesidan med
resan Jönköping - Gränna. Höj ?v= på og:image i index.html när bilden byts, annars visas den gamla.
"""
import base64
import io
import pathlib

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
TRIP = ("https://epa.junestaden.se/?fran=J%C3%B6nk%C3%B6ping&till=Gr%C3%A4nna&f=57.78256,14.16572"
        "&t=58.02506,14.46731&v=kortast&fordon=epa&kl=09:00")
FONTS = ("https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700;12..96,800"
         "&family=Inter:wght@400;500;600;700&display=block")
HTML = """<!doctype html><html lang="sv"><meta charset="utf-8"><link rel="stylesheet" href="%(fonts)s"><style>
body { margin: 0; width: 1200px; height: 630px; overflow: hidden; position: relative; color: #F6F3FF; font-family: Inter;
  background: radial-gradient(760px 520px at 100%% 0, rgba(255,79,163,.30), transparent 65%%),
              radial-gradient(640px 460px at 0 100%%, rgba(212,255,58,.13), transparent 65%%), #0E0B1A; }
.brand { position: absolute; left: 72px; top: 64px; display: flex; align-items: center; gap: 20px; font: 800 46px/1 "Bricolage Grotesque"; letter-spacing: -.02em; }
.brand img { width: 76px; height: 76px; border-radius: 18px; }
.brand span span, h1 em { color: #D4FF3A; font-style: normal; }
h1 { position: absolute; left: 72px; top: 196px; margin: 0; font: 800 88px/.98 "Bricolage Grotesque"; letter-spacing: -.035em; }
p { position: absolute; left: 72px; top: 398px; width: 560px; margin: 0; font: 500 29px/1.4 Inter; color: #C9C1E6; }
.url { position: absolute; left: 72px; bottom: 60px; padding: 15px 24px; border-radius: 16px; background: #D4FF3A; color: #1A2200; font: 700 25px/1 Inter; }
.phone { position: absolute; right: 84px; top: 52px; width: 372px; border: 9px solid #352A60; border-radius: 48px; overflow: hidden; box-shadow: 0 40px 80px rgba(0,0,0,.6); }
.phone img { display: block; width: 100%%; }
</style><div class="brand"><img src="%(icon)s"><span>EPA<span>kollen</span></span></div>
<h1>Hela vägen<br><em>utan</em> motorväg</h1>
<p>Karta, restid och bränslekostnad för EPA, A-traktor och mopedbil. Gratis.</p>
<div class="url">epa.junestaden.se</div><div class="phone"><img src="%(shot)s"></div></html>"""
HAS_FONTS = """document.fonts.ready.then(() => ['Bricolage Grotesque', 'Inter'].every(
  (n) => [...document.fonts].some((f) => f.family.includes(n) && f.status === 'loaded')))"""


def data(raw, kind):
    return f"data:image/{kind};base64,{base64.b64encode(raw).decode()}"


def load(page, open_page):
    # Google Fonts laddas ibland inte på första försöket
    for _ in range(8):
        open_page()
        page.wait_for_timeout(1500)
        if page.evaluate(HAS_FONTS):
            return
    raise SystemExit("Typsnitten gick inte att ladda, så bilden ritades inte. Försök igen.")


with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    phone = browser.new_page(viewport={"width": 390, "height": 700}, device_scale_factor=2, is_mobile=True, has_touch=True)
    load(phone, lambda: phone.goto(TRIP))
    phone.wait_for_selector("#results:not([hidden])", timeout=20000)
    phone.wait_for_timeout(6000)
    phone.add_style_tag(content=".install, .leaflet-control-zoom { display: none !important } .map-wrap { scroll-margin-top: 14px !important }")
    phone.evaluate("document.getElementById('map-wrap').scrollIntoView()")
    phone.wait_for_timeout(800)
    shot = phone.screenshot()
    page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=2)
    html = HTML % {"fonts": FONTS, "icon": data((ROOT / "icons/icon-512.png").read_bytes(), "png"), "shot": data(shot, "png")}
    load(page, lambda: page.set_content(html))
    big = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    browser.close()

out = ROOT / "icons/og.jpg"
big.resize((1200, 630), Image.LANCZOS).save(out, quality=88, optimize=True)
print(out, out.stat().st_size // 1024, "kB")
