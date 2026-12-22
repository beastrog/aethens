import { existsSync } from "node:fs";
import { resolve } from "node:path";

const EXTENSIONS = [".jpg", ".jpeg", ".webp", ".png"] as const;

function findPublicDir(): string {
  let dir = process.cwd();
  for (let i = 0; i < 6; i += 1) {
    if (existsSync(resolve(dir, "astro.config.mjs"))) {
      return resolve(dir, "public");
    }
    if (existsSync(resolve(dir, "website", "astro.config.mjs"))) {
      return resolve(dir, "website", "public");
    }
    const parent = resolve(dir, "..");
    if (parent === dir) {
      break;
    }
    dir = parent;
  }
  throw new Error("website/public was not found above the build directory");
}

const PUBLIC_DIR = findPublicDir();

/** Return a public-relative path when a bespoke slot image is present. */
export function publicSlot(stem: string): string | null {
  for (const ext of EXTENSIONS) {
    const relative = `${stem}${ext}`;
    if (existsSync(resolve(PUBLIC_DIR, relative))) {
      return relative;
    }
  }
  return null;
}
