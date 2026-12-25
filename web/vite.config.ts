import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, loadEnv, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// The matcher's CORS list allows exactly these two local ports (docs/api.md).
const DEV_PORT = 5173;
const PREVIEW_PORT = 4173;

/** The pages may only talk to the app itself, to where accounts and clips are kept, and to the matcher. Those two addresses are settings. */
function onlyOurs(mode: string): Plugin {
  let file = "";
  return {
    name: "only-ours",
    apply: "build",
    configResolved({ root, build }) {
      file = resolve(root, build.outDir, "_headers");
    },
    closeBundle() {
      const settings = loadEnv(mode, process.cwd());
      const rules = readFileSync(file, "utf8").replace(/ %(\w+)%/g, (_, name: string) => (settings[name] ? ` ${new URL(settings[name]).origin}` : ""));
      writeFileSync(file, rules);
    },
  };
}

export default defineConfig(({ mode }) => ({
  build: { rollupOptions: { input: ["index.html", "about.html", "privacy.html"] } },
  plugins: [
    react(),
    onlyOurs(mode),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icons/favicon.svg", "icons/apple-touch-icon.png", "fonts/*.woff2"],
      manifest: {
        name: "SceneIt",
        short_name: "SceneIt",
        description: "Scan a short clip and SceneIt tells you which film it is from, and the moment it starts.",
        start_url: "/",
        display: "standalone",
        orientation: "portrait",
        background_color: "#0e100f",
        theme_color: "#0e100f",
        icons: [
          { src: "icons/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "icons/icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        // The app and its pictures are cached, so a second visit opens at once. Matcher calls go to another origin and are never cached.
        globPatterns: ["**/*.{js,css,html,svg,png,webp,woff2}"],
        // The large stills are fetched when somebody opens one, and kept from then on.
        globIgnores: ["globe/!(globe).webp"],
        runtimeCaching: [{ urlPattern: /\/globe\/\w+\.webp$/, handler: "StaleWhileRevalidate", options: { cacheName: "stills" } }],
        navigateFallback: "index.html",
        navigateFallbackDenylist: [/^\/(about|privacy|robots\.txt|sitemap\.xml)/],
      },
    }),
  ],
  server: { host: "127.0.0.1", port: DEV_PORT, strictPort: true },
  preview: { host: "127.0.0.1", port: PREVIEW_PORT, strictPort: true },
}));
