import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  clearScreen: false,
  server: {
    port: 1420,
    strictPort: true,
    // Used only when the app runs in a browser during development.
    proxy: { "/api": process.env.DEV_SERVER ?? "http://localhost:8000" },
    fs: { allow: [".."] },
  },
  build: { target: "es2022" },
  test: { environment: "jsdom", globals: true, setupFiles: ["src/test-setup.ts"] },
});
