/// <reference lib="webworker" />
// Service worker for the installable dashboard (ADR 0022). It caches the app shell only:
// pages, scripts, styles, fonts and icons of this origin. API responses are never cached,
// so no financial data stays on the phone; /api requests go straight to the network.
// Built to /sw.js by vite.config.ts; keep this file free of imports and exports.

const worker = self as unknown as ServiceWorkerGlobalScope;
const CACHE = "mpp-shell-v1";
const SHELL = ["/", "/manifest.webmanifest", "/favicon.svg", "/theme-init.js", "/icons/icon-192.png", "/icons/icon-512.png"];

function isShellRequest(request: Request): boolean {
  if (request.method !== "GET") return false;
  const url = new URL(request.url);
  if (url.origin !== worker.location.origin) return false;
  return url.pathname !== "/api" && !url.pathname.startsWith("/api/") && url.pathname !== "/sw.js";
}

async function putIfShareable(cache: Cache, request: Request | string, response: Response): Promise<void> {
  if (response.ok && response.type === "basic" && !/no-store/i.test(response.headers.get("Cache-Control") ?? "")) {
    await cache.put(request, response.clone());
  }
}

worker.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .then(() => worker.skipWaiting()),
  );
});

worker.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))))
      .then(() => worker.clients.claim()),
  );
});

worker.addEventListener("fetch", (event) => {
  const { request } = event;
  if (!isShellRequest(request)) return;
  if (request.mode === "navigate") {
    // Network first so a new release shows at once; the cached shell only serves offline.
    event.respondWith(
      (async () => {
        const cache = await caches.open(CACHE);
        try {
          const response = await fetch(request);
          await putIfShareable(cache, "/", response);
          return response;
        } catch {
          return (await cache.match("/")) ?? Response.error();
        }
      })(),
    );
    return;
  }
  // Hashed build assets never change under the same name: cache first.
  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE);
      const cached = await cache.match(request);
      if (cached) return cached;
      const response = await fetch(request);
      await putIfShareable(cache, request, response);
      return response;
    })(),
  );
});
