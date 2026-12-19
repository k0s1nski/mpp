import { expect, test } from "./fixtures";

test.describe("Installable app", () => {
  test("serves a web app manifest with Android icons", async ({ page, request }) => {
    await page.goto("/");
    const href = await page.locator('link[rel="manifest"]').getAttribute("href");
    expect(href).toBe("/manifest.webmanifest");
    const response = await request.get(href!);
    expect(response.ok()).toBe(true);
    const manifest = await response.json();
    expect(manifest).toMatchObject({ name: "Mon Pti’Pécule", lang: "fr", start_url: "/", scope: "/", display: "standalone" });
    const sizes = manifest.icons.map((icon: { sizes: string }) => icon.sizes);
    expect(sizes).toEqual(expect.arrayContaining(["192x192", "512x512"]));
    expect(manifest.icons.some((icon: { purpose?: string }) => icon.purpose === "maskable")).toBe(true);
    for (const icon of manifest.icons) {
      const file = await request.get(icon.src);
      expect(file.ok(), icon.src).toBe(true);
      expect(file.headers()["content-type"]).toContain("image/png");
    }
  });

  test("service worker caches the app shell and never an API response", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    // The production build registers /sw.js; the dev server serves the same source as a module.
    await page.evaluate(async () => {
      await navigator.serviceWorker.register("/src/sw.ts", { type: "module", scope: "/" });
      await navigator.serviceWorker.ready;
    });
    await page.reload();
    await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.evaluate(async () => {
      await fetch("/api/portfolio").catch(() => undefined);
      await fetch("/api/accounts").catch(() => undefined);
      await fetch("/favicon.svg");
    });
    const cached = await page.evaluate(async () => {
      const urls: string[] = [];
      for (const name of await caches.keys()) {
        const cache = await caches.open(name);
        for (const request of await cache.keys()) urls.push(new URL(request.url).pathname);
      }
      return urls;
    });
    expect(cached).toEqual(expect.arrayContaining(["/", "/manifest.webmanifest", "/favicon.svg"]));
    expect(cached.filter((path) => path.startsWith("/api"))).toEqual([]);
  });
});
