/* Megatronix Vision service worker: keeps the app installable and gives a
   friendly offline screen. API traffic is never cached. */
const CACHE = "mv-shell-v1";
const SHELL = ["/offline.html", "/manifest.json", "/icon-192.png", "/icon-512.png"];
const ASSET = /\.(?:png|jpg|jpeg|webp|svg|ico|woff2?|ttf)$/i;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).catch(() => {}).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

const skip = (url) =>
  url.pathname.startsWith("/api")
  || url.pathname.includes("hot-update")
  || url.pathname.startsWith("/sockjs-node")
  || url.pathname.startsWith("/ws");

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || skip(url)) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() => caches.match("/offline.html").then((r) => r || Response.error()))
    );
    return;
  }

  if (ASSET.test(url.pathname)) {
    event.respondWith(
      caches.match(request).then((hit) => {
        const network = fetch(request).then((res) => {
          if (res.ok) caches.open(CACHE).then((c) => c.put(request, res.clone()));
          return res;
        });
        return hit || network;
      }).catch(() => fetch(request))
    );
  }
});
