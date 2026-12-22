import type { APIRoute } from "astro";
import { DOMAIN_LIVE, intendedSiteUrl, pagesSiteUrl } from "../config/site";

/** Public paths included in the sitemap (trailing slash matches Astro config). */
const PATHS = [
  "/",
  "/findings/",
  "/ledger/",
  "/audits/",
  "/docs/",
  "/docs/cli/",
  "/docs/checks/",
  "/docs/action/",
  "/docs/report/",
  "/docs/faq/",
  "/accuracy/",
  "/how-it-works/",
  "/roadmap/",
] as const;

function absoluteUrl(origin: string, path: string): string {
  if (path === "/") {
    return `${origin}/`;
  }
  return `${origin}${path}`;
}

/** Static sitemap.xml for the active origin (aethens.dev or GitHub Pages). */
export const GET: APIRoute = () => {
  const origin = DOMAIN_LIVE ? intendedSiteUrl : pagesSiteUrl;
  const urls = PATHS.map(
    (path) => `  <url>\n    <loc>${absoluteUrl(origin, path)}</loc>\n  </url>`,
  ).join("\n");
  const body = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`;
  return new Response(body, {
    headers: {
      "Content-Type": "application/xml; charset=utf-8",
    },
  });
};
