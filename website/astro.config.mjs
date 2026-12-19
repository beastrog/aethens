import { defineConfig } from "astro/config";
import tailwindcss from "@tailwindcss/vite";

// Project site on GitHub Pages: https://beastrog.github.io/aethens/
// Canonical URL constants live in src/config/site.ts.
// TODO(domain, 2026-12-20): after aethens.dev is bought and verified, set
// site to "https://aethens.dev", base to "/", and DOMAIN_LIVE in site.ts.
export default defineConfig({
  site: "https://beastrog.github.io",
  base: "/aethens",
  trailingSlash: "always",
  compressHTML: false,
  vite: {
    plugins: [tailwindcss()],
  },
});
