/**
 * Shared DOMAIN_LIVE parsing for Astro config and site constants.
 * GitHub Pages keeps the committed default false. Vercel sets
 * PUBLIC_DOMAIN_LIVE=true or DOMAIN_LIVE=true at build time.
 */

export const DOMAIN_LIVE_DEFAULT = false;

/**
 * @param {string | undefined} raw
 * @param {string} name
 * @returns {boolean | undefined}
 */
export function parseEnvFlag(raw, name) {
  if (raw === undefined) {
    return undefined;
  }
  const value = raw.trim().toLowerCase();
  if (value === "") {
    return undefined;
  }
  if (value === "1" || value === "true" || value === "yes" || value === "on") {
    return true;
  }
  if (value === "0" || value === "false" || value === "no" || value === "off") {
    return false;
  }
  throw new Error(`${name} must be true or false, got ${JSON.stringify(raw)}`);
}

/**
 * @param {NodeJS.ProcessEnv} [env]
 * @returns {boolean}
 */
export function readDomainLive(env = process.env) {
  const override =
    parseEnvFlag(env.PUBLIC_DOMAIN_LIVE, "PUBLIC_DOMAIN_LIVE") ??
    parseEnvFlag(env.DOMAIN_LIVE, "DOMAIN_LIVE");
  return override ?? DOMAIN_LIVE_DEFAULT;
}
