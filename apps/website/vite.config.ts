import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  return {
    plugins: [react()],
    // Public path the site is served from. "/JasiriHub/" suits GitHub Pages project sites;
    // use "/" for a custom domain.
    base: env.VITE_BASE_PATH || "/JasiriHub/",
  };
});
