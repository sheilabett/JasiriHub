/// <reference types="vitest" />
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  return {
    plugins: [react()],
    // Served from a sub-path of the website on GitHub Pages; use "/" on a custom domain.
    base: env.VITE_BASE_PATH || "/JasiriHub/dashboard/",
    server: { port: 5174 },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/__tests__/setup.ts"],
      css: false,
    },
  };
});
