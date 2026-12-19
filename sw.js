/* 한국 수어 배우기 — 다시 방문할 때 빠르게 열리도록 파일을 저장해 둡니다.
   앱 화면(index.html)은 항상 새 버전을 먼저 받고, 인터넷이 안 될 때만 저장본을 씁니다.
   버전이 고정된 프로그램 파일(Firebase, 손 인식)만 저장하며,
   국립국어원 수어 영상과 로그인·저장 요청은 저장하지 않습니다. */
const V = "sueo-v1";
const SHELL = ["./", "./manifest.webmanifest", "./icon-192.png"];
const PINNED = [
  "https://www.gstatic.com/firebasejs/10.12.2/",
  "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/",
  "https://storage.googleapis.com/mediapipe-models/hand_landmarker/",
  "https://cdn.jsdelivr.net/npm/qrcode-generator@1.4.4/"
];
self.addEventListener("install", e => {
  e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const r = e.request;
  if (r.method !== "GET") return;
  const u = r.url;
  if (r.mode === "navigate" && u.startsWith(self.registration.scope)) {
    e.respondWith((async () => {
      try {
        const res = await fetch(r);
        if (res.ok) { const c = await caches.open(V); c.put("./", res.clone()); }
        return res;
      } catch (err) {
        return (await caches.match("./")) || Response.error();
      }
    })());
    return;
  }
  if (PINNED.some(p => u.startsWith(p)) && !r.headers.has("range")) {
    e.respondWith((async () => {
      const hit = await caches.match(r);
      if (hit) return hit;
      const res = await fetch(r);
      if (res.ok && res.type !== "opaque") { const c = await caches.open(V); c.put(r, res.clone()); }
      return res;
    })());
  }
});
