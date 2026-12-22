const CACHE = "epakollen-v37";
const SHELL = ["./", "styles.css", "app.js", "prices.js", "manifest.webmanifest", "icons/icon.svg", "icons/icon-192.png",
  "vendor/leaflet/leaflet.js", "vendor/leaflet/leaflet.css"];
const shellUrls = SHELL.map((p) => new URL(p, self.registration.scope).href);

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Appens egna filer: nätverk först, cache om offline. Externa API:er (rutt, sök, kartbilder) går direkt.
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  // Adressen utan frågedel: en delad länk innehåller platser och ska aldrig sparas
  const key = url.origin + url.pathname;
  e.respondWith(
    fetch(e.request, { cache: "no-cache" }) // fråga alltid servern om nyare version
      .then((res) => {
        // Bara lyckade svar på filerna i SHELL sparas, aldrig felsidor
        if (res.ok && shellUrls.includes(key)) {
          const copy = res.clone();
          e.waitUntil(caches.open(CACHE).then((c) => c.put(key, copy)));
        }
        return res;
      })
      .catch(async () => {
        const hit = await caches.match(e.request.mode === "navigate" ? shellUrls[0] : key);
        return hit || Response.error();
      })
  );
});
