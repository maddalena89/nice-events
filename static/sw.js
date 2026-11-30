/* Service worker — makes the site installable, fast on a return visit, and
 * usable offline.
 *
 * Strategy, chosen for a site whose data refreshes once a day:
 *   - Pages -> NETWORK FIRST, WITH A LIMIT. The page is fetched fresh, so
 *     opening the site always shows today's listings. If nothing has come back
 *     after PAGE_WAIT (a bad connection) the saved copy is shown instead and the
 *     fetch carries on; if it then proves newer, the page is told and updates
 *     itself quietly. It used to be the other way round, saved copy first, and
 *     that needed a "Refresh" button people had to press.
 *   - Static assets (icons, manifest) -> CACHE FIRST. They never change within
 *     a release, so serve them instantly.
 *   - Everything else, i.e. the JSON feeds -> NETWORK FIRST. events.json is a
 *     public feed; anyone reading it wants today's data, not a cached copy.
 *
 * Bump CACHE when the shell changes so old caches are cleaned out on activate.
 */
const CACHE = "nice-events-v4";
const SHELL = ["./", "./index.html", "./manifest.webmanifest",
               "./icon-192.png", "./icon-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

/* Has the server's copy actually changed since the one we cached?
 *
 * ETag first, Last-Modified second — GitHub Pages sends both. Never guess "yes"
 * when neither header is present: this decides whether the page reloads itself. */
function hasChanged(cached, fresh) {
  const a = cached.headers, b = fresh.headers;
  const ea = a.get("etag"), eb = b.get("etag");
  if (ea && eb) return ea !== eb;
  const ma = a.get("last-modified"), mb = b.get("last-modified");
  if (ma && mb) return ma !== mb;
  return false;
}

/* URLs whose cached copy we have since found to be out of date.
 *
 * A set as well as a postMessage, because of a race that is easy to miss: the
 * revalidation finishes within milliseconds of handing over the cached page,
 * which is long before that page has parsed ~880KB of HTML and attached its
 * message listener. The push alone is therefore usually shouted into an empty
 * room. Pages ask on startup instead, and the push is kept for the case it does
 * work — a page that was already open when the revalidation happened.
 *
 * In memory, so it does not survive the worker being shut down. That is the
 * right trade: the page asks seconds after the fetch, and the worst case is a
 * missed update, not a wrong one. */
const stale = new Set();

/* URLs whose last visit got the saved copy because the network was late. */
const served = new Map();

function tellPages(url) {
  stale.add(url);
  self.clients.matchAll({ type: "window" }).then((cs) =>
    cs.forEach((c) => c.postMessage({ type: "content-updated", url }))
  );
}

self.addEventListener("message", (e) => {
  const d = e.data;
  if (!d || d.type !== "is-stale" || !e.source) return;
  if (stale.has(d.url)) {
    stale.delete(d.url);                       // ask once; the rest is the page's job
    e.source.postMessage({ type: "content-updated", url: d.url });
  }
});

const PAGE_WAIT = 2500;        // ms

function freshPage(req) {
  return caches.open(CACHE).then((cache) =>
    cache.match(req).then((cached) => {
      served.set(req.url, false);
      stale.delete(req.url);                   // a new visit: any earlier note is spent
      // no-cache: ask the server, not the browser's own 10-minute copy.
      const fetching = fetch(req.url, { cache: "no-cache", credentials: "same-origin" })
        .then((res) => {
          if (res && res.ok && req.method === "GET") {
            // Compare BEFORE the body is consumed by cache.put — headers are
            // readable either way, but the clone has to be taken first.
            const copy = res.clone();
            // Only when the saved copy was actually shown.
            if (cached && served.get(req.url) && hasChanged(cached, res)) tellPages(req.url);
            cache.put(req, copy);
          }
          return res;
        })
        // Offline: whatever we already have is the answer. If we have nothing,
        // fall back to the shell so the app still opens.
        .catch(() => cached || cache.match("./index.html"));
      if (!cached) return fetching;
      let late = false;
      return Promise.race([
        fetching,
        new Promise((ok) => setTimeout(() => { late = true; ok(cached); }, PAGE_WAIT)),
      ]).then((res) => { served.set(req.url, late); return res; });
    })
  );
}

function networkFirst(req) {
  return fetch(req)
    .then((res) => {
      if (res && res.ok && req.method === "GET") {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(req, copy));
      }
      return res;
    })
    .catch(() => caches.match(req).then((hit) => hit || caches.match("./index.html")));
}

function cacheFirst(req) {
  return caches.match(req).then((hit) => hit || fetch(req).then((res) => {
    if (res && res.ok) {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(req, copy));
    }
    return res;
  }));
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;                 // never touch form POSTs
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;       // let cross-origin (CDN, Supabase) pass through

  // A navigation to any page on the site — the home page or a town/category
  // landing page. request.destination is "document" for all of them.
  const isPage = req.mode === "navigate" || req.destination === "document";
  const isAsset = /\.(png|ico|webmanifest|svg)$/.test(url.pathname);
  e.respondWith(isPage ? freshPage(req)
                       : isAsset ? cacheFirst(req)
                                 : networkFirst(req));
});
