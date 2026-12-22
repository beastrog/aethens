import type { APIRoute } from "astro";
import { DOMAIN_LIVE, intendedSiteUrl, pagesSiteUrl } from "../config/site";

/** Static robots.txt; sitemap URL follows the active DOMAIN_LIVE origin. */
export const GET: APIRoute = () => {
  const origin = DOMAIN_LIVE ? intendedSiteUrl : pagesSiteUrl;
  const body = [
    "User-agent: *",
    "Allow: /",
    "",
    `Sitemap: ${origin}/sitemap.xml`,
    "",
  ].join("\n");
  return new Response(body, {
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
    },
  });
};
