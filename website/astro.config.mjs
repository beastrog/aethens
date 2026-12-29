import { defineConfig } from "astro/config";
import tailwindcss from "@tailwindcss/vite";
import { readDomainLive } from "./src/config/domain-live.mjs";
import { copyFileSync, existsSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";

// GitHub Pages (DOMAIN_LIVE false): https://beastrog.github.io/aethens/
// Vercel aethens.dev (PUBLIC_DOMAIN_LIVE=true or DOMAIN_LIVE=true): https://aethens.dev/
const domainLive = readDomainLive();

// The public sample report PDF lives outside public/ so the GitHub Pages build
// never copies it. Only the aethens.dev build (DOMAIN_LIVE true) serves it, at
// /sample-report.pdf.
function commercialSampleReport() {
  return {
    name: "aethens-commercial-sample-report",
    hooks: {
      "astro:build:done": ({ dir }) => {
        const out = fileURLToPath(new URL("sample-report.pdf", dir));
        if (domainLive) {
          copyFileSync(fileURLToPath(new URL("./commercial/sample-report.pdf", import.meta.url)), out);
        } else if (existsSync(out)) {
          rmSync(out);
        }
      },
    },
  };
}

export default defineConfig({
  site: domainLive ? "https://aethens.dev" : "https://beastrog.github.io",
  base: domainLive ? "/" : "/aethens",
  trailingSlash: "always",
  compressHTML: false,
  integrations: [commercialSampleReport()],
  vite: {
    plugins: [tailwindcss()],
  },
});
