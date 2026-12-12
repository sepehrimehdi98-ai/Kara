import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";

const backend = process.env.KARA_API_ORIGIN ?? "http://127.0.0.1:3101";
const proxy = { "/api": backend, "/health": backend, "/ready": backend };

export default defineConfig({
  plugins: [
    react(),
    tailwind(),
    {
      name: "local-showcase",
      apply: "serve",
      configureServer(server) {
        const token = process.env.KARA_DEMO_SESSION;
        if (!token) return;
        server.middlewares.use("/__kara_showcase", (request, response, next) => {
          if (request.method !== "GET") return next();
          response.setHeader("Content-Type", "application/json");
          response.setHeader("Cache-Control", "no-store");
          response.end(JSON.stringify({ token, demo: true }));
        });
      },
    },
  ],
  server: { proxy },
  preview: { proxy },
});
