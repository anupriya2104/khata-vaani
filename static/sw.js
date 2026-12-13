/* Khata Vaani service worker: makes the app installable and opens it fast.
   Ledger data is never cached here: every /api/ call goes to the server, so balances are always live.
   Code and styles: network first, cached copy when offline. Icons: cache first. Pages: network first, last copy offline. */
const VERSION = "kv-2026-12-13-english-2";
const SHELL = ["/static/icons/icon-192.png", "/static/icons/icon-512.png", "/static/icons/mic-96.png", "/static/icons/logo-128.png", "/manifest.webmanifest"];
const NEVER = ["/api/", "/h/", "/pay/", "/sw.js"];
const OFFLINE = `<!doctype html><html lang="hi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Khata Vaani</title><body style="font-family:system-ui,sans-serif;background:#FBF6EE;color:#3B1410;text-align:center;padding:48px 20px">
<div style="font-size:48px">📶</div><h2>इंटरनेट नहीं है</h2><p>खाता वाणी को चलाने के लिए इंटरनेट चाहिए। कनेक्शन आते ही फिर खोलिए।</p>
<p style="color:#6B5048">No internet. Khata Vaani needs a connection; open it again once you are online.</p>
<button onclick="location.reload()" style="padding:12px 24px;border-radius:12px;border:0;background:#7a1f12;color:#fff;font-size:16px">फिर कोशिश करें · Retry</button></body></html>`;

// the app page and the code it loads are kept from the first visit on, so the app opens with no internet
// (offline notebook) and while the free server wakes
async function keepApp(c) {
  try {
    const res = await fetch("/", { credentials: "same-origin" });
    if (!res.ok || res.redirected || res.headers.get("X-Khata-Vaani") !== "1") return;
    const html = await res.clone().text();
    await c.put("/", res);
    const assets = [...html.matchAll(/(?:src|href)="(\/static\/[^"]+)"/g)].map((m) => m[1]);
    await Promise.all(assets.map((u) => fetch(u).then((r) => (r.ok ? c.put(u, r) : null)).catch(() => null)));
  } catch { /* offline or logged out: kept on the next visit */ }
}
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then(async (c) => { await c.addAll(SHELL); await keepApp(c); }).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin || NEVER.some((p) => url.pathname.startsWith(p))) return;

  if (req.mode === "navigate") {
    // The free server sleeps; while it wakes the host answers with its own "loading" page, or slowly. Then the
    // last copy of the app's own page opens at once (the intro plays, data follows when the server is up).
    // Only pages marked X-Khata-Vaani are kept, so the host's page is never saved as the app.
    const ours = (res) => res && res.ok && !res.redirected && res.headers.get("X-Khata-Vaani") === "1";
    const cached = () => caches.match(url.pathname);
    const net = fetch(req).then((res) => {
      if (ours(res)) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(url.pathname, copy)); }
      return res;
    });
    const slow = new Promise((ok) => setTimeout(() => ok("slow"), 4000));
    e.respondWith(Promise.race([net.catch(() => null), slow]).then(async (res) => {
      if (res !== "slow" && ours(res)) return res;
      const hit = await cached();
      if (hit) return hit;
      if (res && res !== "slow") return res;                 // first visit ever: show whatever came
      return net.catch(() => new Response(OFFLINE, { headers: { "Content-Type": "text/html; charset=utf-8" } }));
    }));
    return;
  }

  if (url.pathname.startsWith("/static/icons/")) {          // icons never change: cache first
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req)));
    return;
  }
  if (url.pathname.startsWith("/static/") || url.pathname === "/manifest.webmanifest") {
    // code and styles: network first, so a new version reaches the shop at once; cache when offline
    e.respondWith(fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(req, copy)); }
      return res;
    }).catch(() => caches.match(req)));
  }
});
