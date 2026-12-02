/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Ports per DECISIONS D29: backend :8010, frontend :5180 (Main dev uses :8000 / :5174).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5180,
    strictPort: true,
    proxy: { "/api": "http://localhost:8010" },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    maxWorkers: 2,
    testTimeout: 30_000,
  },
});
