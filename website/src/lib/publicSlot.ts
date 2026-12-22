import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const PUBLIC_DIR = resolve(fileURLToPath(new URL("../../public", import.meta.url)));
const EXTENSIONS = [".jpg", ".jpeg", ".webp", ".png"] as const;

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
