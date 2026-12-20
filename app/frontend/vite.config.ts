import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import istanbul from "vite-plugin-istanbul";

export default defineConfig({
  // E2E_COVERAGE=1 (CI quality job) instruments src/ so the browser tests measure what they exercise.
  plugins: [
    react(),
    ...(process.env.E2E_COVERAGE ? [istanbul({ include: "src/**/*", extension: [".ts", ".tsx"], requireEnv: false, forceBuildInstrument: false })] : []),
  ],
  build: {
    rollupOptions: {
      // The service worker is its own entry, emitted at the site root so its scope is "/".
      input: {
        main: fileURLToPath(new URL("./index.html", import.meta.url)),
        sw: fileURLToPath(new URL("./src/sw.ts", import.meta.url)),
      },
      output: {
        entryFileNames: (chunk) => (chunk.name === "sw" ? "sw.js" : "assets/[name]-[hash].js"),
      },
    },
  },
  server: {
    // Lets the e2e suite register src/sw.ts at scope "/" on the dev server.
    headers: { "Service-Worker-Allowed": "/" },
    proxy: {
      "/api": {
        target: process.env.BACKEND_URL ?? "http://127.0.0.1:8000",
        ws: true,
      },
    },
  },
});
