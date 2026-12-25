import { defineConfig } from "vite";
import solid from "@solidjs/vite-plugin";

// Relative base: the site is served from a GitHub Pages sub-path.
export default defineConfig({
  base: "./",
  plugins: [solid()],
  build: { outDir: "dist", emptyOutDir: true, target: "es2020" }
});
