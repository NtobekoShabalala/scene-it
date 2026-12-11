import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// The matcher's CORS list allows exactly these two local ports (docs/api.md).
const DEV_PORT = 5173;
const PREVIEW_PORT = 4173;

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icons/favicon.svg", "icons/apple-touch-icon.png", "fonts/*.woff2"],
      manifest: {
        name: "Scene-It",
        short_name: "Scene-It",
        description: "Find which film a short clip comes from, where it starts and how fast it plays.",
        start_url: "/",
        display: "standalone",
        background_color: "#f2f3f1",
        theme_color: "#275955",
        icons: [
          { src: "icons/icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "icons/icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        // Only the app shell is cached. Matcher calls go to another origin and are never cached.
        globPatterns: ["**/*.{js,css,html,svg,png,woff2}"],
        navigateFallback: "index.html",
      },
    }),
  ],
  server: { host: "127.0.0.1", port: DEV_PORT, strictPort: true },
  preview: { host: "127.0.0.1", port: PREVIEW_PORT, strictPort: true },
});
