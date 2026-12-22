import { defineConfig } from "astro/config";
import tailwindcss from "@tailwindcss/vite";
import { readDomainLive } from "./src/config/domain-live.mjs";

// GitHub Pages (DOMAIN_LIVE false): https://beastrog.github.io/aethens/
// Vercel aethens.dev (PUBLIC_DOMAIN_LIVE=true or DOMAIN_LIVE=true): https://aethens.dev/
const domainLive = readDomainLive();

export default defineConfig({
  site: domainLive ? "https://aethens.dev" : "https://beastrog.github.io",
  base: domainLive ? "/" : "/aethens",
  trailingSlash: "always",
  compressHTML: false,
  vite: {
    plugins: [tailwindcss()],
  },
});
