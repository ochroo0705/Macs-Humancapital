import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import portedPlugin from "./vite-plugin-ported";

// Django target for the /api and /apply proxy. The parity harness sets DJANGO_URL when Django runs on another port.
const DJANGO_URL = process.env.DJANGO_URL ?? "http://127.0.0.1:8000";

// Dev only: GET /apply/<anything> serves apply.html, as the front server does in production.
// POST under /apply/ is not handled here; the production front server still proxies it to Django.
function applyPagePlugin(): Plugin {
  return {
    name: "macs-apply-dev-rewrite",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        const method = req.method ?? "GET";
        const url = req.url ?? "/";
        // Only page navigations get the HTML page; other requests (scripts, fetch, images) pass through untouched.
        const accept = req.headers.accept ?? "";
        const wantsHtml = accept === "" || accept.trim() === "*/*" || accept.includes("text/html");
        if ((method === "GET" || method === "HEAD") && url.startsWith("/apply/") && wantsHtml) {
          const query = url.indexOf("?");
          req.url = "/apply.html" + (query === -1 ? "" : url.slice(query));
        }
        next();
      });
    },
  };
}

export default defineConfig(({ command, mode }) => ({
  plugins: [react(), tailwindcss(), portedPlugin(), applyPagePlugin()],
  // In the dev server the React app runs on another port than Django, so links to Django pages need its origin.
  // Production builds leave it unset (same origin). Tests stub it with vi.stubEnv, so the define is skipped there.
  define:
    command === "serve" && mode !== "test"
      ? {
          "import.meta.env.VITE_LEGACY_ORIGIN": JSON.stringify(
            loadEnv(mode, process.cwd(), "VITE_").VITE_LEGACY_ORIGIN ?? DJANGO_URL,
          ),
        }
      : {},
  // Two HTML entries: the SPA (index.html) and the public self-form (apply.html, one page for every /apply/<token>/).
  build: {
    rollupOptions: {
      input: { main: "index.html", apply: "apply.html" },
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: DJANGO_URL, changeOrigin: false },
    },
  },
  test: {
    projects: [
      {
        extends: true,
        test: {
          name: "app",
          environment: "jsdom",
          exclude: ["legacy-specs/**", "node_modules/**", "dist/**", "e2e/**"],
        },
      },
      {
        test: {
          name: "legacy",
          environment: "node",
          include: ["legacy-specs/**/*.test.ts"],
        },
      },
    ],
  },
}));
