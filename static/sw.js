/* Khata Vaani service worker: makes the app installable and opens it fast.
   Ledger data is never cached here: every /api/ call goes to the server, so balances are always live.
   Code and styles: network first, cached copy when offline. Icons: cache first. Pages: network first, last copy offline. */
const VERSION = "kv-2026-12-10-video3";
const SHELL = ["/static/icons/icon-192.png", "/static/icons/icon-512.png", "/static/icons/mic-96.png", "/static/icons/logo-128.png", "/manifest.webmanifest"];
const NEVER = ["/api/", "/h/", "/pay/", "/sw.js"];
const OFFLINE = `<!doctype html><html lang="hi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Khata Vaani</title><body style="font-family:system-ui,sans-serif;background:#FBF6EE;color:#3B1410;text-align:center;padding:48px 20px">
<div style="font-size:48px">📶</div><h2>इंटरनेट नहीं है</h2><p>खाता वाणी को चलाने के लिए इंटरनेट चाहिए। कनेक्शन आते ही फिर खोलिए।</p>
<p style="color:#6B5048">No internet. Khata Vaani needs a connection; open it again once you are online.</p>
<button onclick="location.reload()" style="padding:12px 24px;border-radius:12px;border:0;background:#7a1f12;color:#fff;font-size:16px">फिर कोशिश करें · Retry</button></body></html>`;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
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
    e.respondWith(fetch(req).then((res) => {
      if (res.ok && !res.redirected) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(url.pathname, copy)); }
      return res;
    }).catch(() => caches.match(url.pathname).then((hit) => hit ||
      new Response(OFFLINE, { headers: { "Content-Type": "text/html; charset=utf-8" } }))));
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
