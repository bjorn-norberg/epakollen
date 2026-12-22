"""Testar delade länkar, sparade platser och färjor i en riktig webbläsare (Edge).

    python scripts/test_app.py

Kräver Playwright (pip install playwright) och Edge. Rutt- och platstjänsterna ersätts med påhittade svar,
så testet ger samma resultat varje gång och belastar inte de öppna servrarna.
"""
import functools
import http.server
import json
import pathlib
import sys
import threading
from urllib.parse import parse_qs, unquote, urlsplit

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
STORE = "epakollen:v1"

# namn: (lat, lon, ort, gata, nummer)
PLACES = {
    "Jönköping": (57.78256, 14.16572, None, None, None),
    "Gränna": (58.02506, 14.46731, None, None, None),
    "Visby": (57.63800, 18.29600, None, None, None),
    "Hemliga gatan 7": (57.79123, 14.27456, "Huskvarna", "Hemliga gatan", "7"),
}


def polyline6(points):
    out, prev = "", (0, 0)
    for p in points:
        cur = tuple(round(v * 1e6) for v in p)
        for d in (cur[0] - prev[0], cur[1] - prev[1]):
            d = ~(d << 1) if d < 0 else d << 1
            while d >= 0x20:
                out += chr((0x20 | (d & 0x1F)) + 63)
                d >>= 5
            out += chr(d + 63)
        prev = cur
    return out


def trip(a, b, km, ferry=None):
    pts = [(a[0] + (b[0] - a[0]) * i / 10, a[1] + (b[1] - a[1]) * i / 10) for i in range(11)]
    man = [{"type": 1, "length": km, "time": 100, "begin_shape_index": 0, "end_shape_index": 2}]
    if ferry:
        man.append({"type": 28, "ferry": True, "length": ferry[0], "time": ferry[1] * 60, "begin_shape_index": 2, "end_shape_index": 8})
        km += ferry[0]
    return {"summary": {"length": km}, "legs": [{"shape": polyline6(pts), "maneuvers": man}]}


def valhalla(route):
    body = json.loads(route.request.post_data)
    a, b = [(p["lat"], p["lon"]) for p in body["locations"]]
    quiet = body["costing_options"]["motor_scooter"]["top_speed"] == 30
    ferry = (150, 180) if max(a[1], b[1]) > 18 else None
    km = 3 if ferry else 33 if quiet else 30
    route.fulfill(json={"trip": trip(a, b, km, ferry)}, headers={"Access-Control-Allow-Origin": "*"})


def photon(route):
    url = urlsplit(route.request.url)
    q = parse_qs(url.query).get("q", [""])[0].lower()
    hits = ["Hemliga gatan 7"] if "reverse" in url.path else [n for n in PLACES if n.lower().startswith(q)]
    feats = []
    for n in hits:
        lat, lon, town, street, nr = PLACES[n]
        props = {"countrycode": "SE", "type": "house" if street else "city"}
        props.update({"street": street, "housenumber": nr, "city": town} if street else {"name": n, "county": "Testlän"})
        feats.append({"geometry": {"coordinates": [lon, lat]}, "properties": props})
    route.fulfill(json={"features": feats}, headers={"Access-Control-Allow-Origin": "*"})


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/"
    fails = []

    def check(name, got, want=True):
        ok = got == want
        print(("ok   " if ok else "FEL  ") + name + ("" if ok else f"\n       fick {got!r}\n       ville ha {want!r}"))
        if not ok:
            fails.append(name)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")

        def new(width=390, **kw):
            ctx = browser.new_context(viewport={"width": width, "height": 844}, service_workers="block", reduced_motion="reduce", **kw)
            ctx.route(lambda u: not u.startswith(base), lambda r: r.abort())
            ctx.route("**/valhalla1.openstreetmap.de/**", valhalla)
            ctx.route("**/photon.komoot.io/**", photon)
            ctx.add_init_script("navigator.share = async (d) => { window.shared = d; }")
            page = ctx.new_page()
            page.on("pageerror", lambda e: (print("FEL  skriptfel:", e), fails.append("skriptfel")))
            page.goto(base)
            return page

        def pick(page, field, name):
            page.click(f"#{field}")
            page.wait_for_timeout(100)  # fältet markerar sin text strax efter fokus
            page.fill(f"#{field}", name)
            page.locator(f"#{field}-suggest li").first.click()

        def done(page):
            page.wait_for_function("!document.getElementById('results').hidden && document.getElementById('status').hidden")

        def text(page, sel):
            return page.inner_text(sel).replace("\xa0", " ").replace("\n", "")

        def share(page):
            page.click("#share")
            d = page.evaluate("window.shared")
            return d["text"], d["url"], {k: v[0] for k, v in parse_qs(urlsplit(d["url"]).query).items()}

        def stored(page):
            return page.evaluate(f"JSON.parse(localStorage.getItem('{STORE}')) || {{}}")

        print("Vanlig resa och delad länk")
        pg = new()
        pick(pg, "from", "Jönköping"); pick(pg, "to", "Gränna"); done(pg)
        check("restid 30 km i 30 km/h", text(pg, "#r-time"), "1h 00min")
        check("andra vägvalet visar skillnaden", text(pg, "#rc-lugnast"), "+3,0 km+6 min")
        pg.click("[data-vehicle=mopedbil]"); pg.click("[data-route=lugnast]"); pg.fill("#depart", "17:30")
        check("restid 33 km i 45 km/h", text(pg, "#r-time"), "44min")
        msg, url, q = share(pg)
        check("texten", msg, "Åker från Jönköping kl. 17:30, framme i Gränna ca 18:14.")
        check("länken", q, {"fran": "Jönköping", "till": "Gränna", "f": "57.78256,14.16572", "t": "58.02506,14.46731",
                            "v": "lugnast", "fordon": "mopedbil", "kl": "17:30"})
        other = new()
        other.goto(url); done(other)
        check("mottagaren ser samma tider", [text(other, "#r-time"), text(other, "#r-arrive"), other.input_value("#depart")], ["44min", "18:14", "17:30"])
        check("mottagarens egna val är kvar", [stored(other)["vehicle"], stored(other)["routeMode"]], ["epa", "kortast"])
        check("adressraden är städad", other.url, base)
        other.reload()
        check("fordonet är mottagarens eget efter omladdning", other.get_attribute("[data-vehicle=epa]", "aria-checked"), "true")

        print("Gamla och trasiga länkar")
        old = new()
        old.goto(base + "?fran=A&till=B&f=57.78256,14.16572&t=58.02506,14.46731"); done(old)
        check("gammal länk utan fordon och tid", text(old, "#r-time"), "1h 00min")
        bad = new()
        bad.goto(base + "?fran=Jönköping&till=Gränna&f=999,1&t=<b>&v=x&fordon=constructor&kl=25:99"); done(bad)
        check("ogiltiga värden ignoreras", [text(bad, "#r-time"), bad.input_value("#depart") != "25:99"], ["1h 00min", True])
        html = new()
        html.goto(base + "?till=<img src=x onerror=alert(1)>")
        check("html i länken blir bara text", html.input_value("#to"), "<img src=x onerror=alert(1)>")

        print("Hem, Skolan och Senaste")
        pg = new()
        pick(pg, "from", "Hemliga"); pick(pg, "to", "Gränna"); done(pg)
        pg.click("[aria-label='Spara Hem']")
        pg.locator(".slot").nth(0).get_by_text("Spara start").click()
        pg.click("#places-ok")
        check("Hem är sparat", stored(pg)["slots"]["hem"]["main"], "Hemliga gatan 7")
        check("Hem ligger inte bland Senaste", [r["main"] for r in stored(pg)["recent"]], ["Gränna"])
        pg.reload()
        pg.click("[aria-label^='Hem:']"); pg.click("[aria-label^='Senaste: Gränna']"); done(pg)
        check("Hem fungerar efter omladdning", pg.input_value("#from"), "Hemliga gatan 7")
        msg, url, q = share(pg)
        check("texten säger hemifrån", msg.startswith("Åker hemifrån nu, framme i Gränna"))
        check("adressen finns inte i det som delas", "Hemliga" in unquote(url + msg), False)
        check("Hem delas som ort med avrundad position", [q["fran"], q["f"]], ["Huskvarna", "57.79,14.27"])
        pg.click("#swap"); pg.wait_for_timeout(300); done(pg)
        msg, url, q = share(pg)
        check("Hem som mål", ["framme hemma" in msg, "Hemliga" in unquote(url + msg), q["t"]], [True, False, "57.79,14.27"])
        pg.click("[aria-label='Ändra sparade platser']")
        pg.get_by_text("Rensa senaste").click()
        pg.locator(".slot").nth(0).get_by_text("Ta bort").click()
        check("allt går att ta bort", [stored(pg)["slots"], stored(pg)["recent"]], [{}, []])

        print("Min plats")
        pg = new(geolocation={"latitude": 57.79123, "longitude": 14.27456}, permissions=["geolocation"])
        pg.click("#locate")
        pg.wait_for_function("document.getElementById('from').value.includes('·')")
        pick(pg, "to", "Gränna"); done(pg)
        msg, url, q = share(pg)
        check("positionen delas som ort", ["Hemliga" in unquote(url + msg), q["fran"], q["f"]], [False, "Huskvarna", "57.79,14.27"])

        print("Färja och samma plats")
        pg = new()
        pick(pg, "from", "Jönköping"); pick(pg, "to", "Visby"); done(pg)
        check("bara körd väg räknas", [text(pg, "#r-dist"), text(pg, "#r-mil"), text(pg, "#r-time")], ["3,0km", "+ 150 km färja", "3h 06min"])
        check("färjerutan syns", pg.is_visible("#ferry-note"))
        pick(pg, "to", "Jönköping")
        pg.wait_for_selector("#error:not([hidden])")
        check("samma start och mål", "samma plats" in pg.inner_text("#error"))

        print("Bredder")
        for width in (340, 390, 1536):
            pg = new(width)
            pick(pg, "from", "Jönköping"); pick(pg, "to", "Gränna"); done(pg)
            check(f"ingen sidledsscroll vid {width} px", pg.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        browser.close()
    server.shutdown()
    print(f"\n{len(fails)} fel" if fails else "\nAllt ok")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
