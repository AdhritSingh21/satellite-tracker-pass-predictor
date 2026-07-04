/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    // must stay 5173: the backend CORS allowlist only admits this origin
    port: 5173,
    strictPort: true,
  },
  test: {
    environment: "jsdom",
  },
});
