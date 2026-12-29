import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { DOMAIN_LIVE_DEFAULT, readDomainLive } from "./domain-live.mjs";

/**
 * Public site constants.
 *
 * GitHub Pages keeps DOMAIN_LIVE_DEFAULT false and the `/aethens/` base path.
 * The Vercel `aethens.dev` build sets PUBLIC_DOMAIN_LIVE=true or DOMAIN_LIVE=true,
 * which also switches Astro `site` to https://aethens.dev and `base` to `/`.
 */

export { DOMAIN_LIVE_DEFAULT };

export const DOMAIN_LIVE = readDomainLive();

/** Intended production origin once the domain is verified. */
export const intendedSiteUrl = "https://aethens.dev";

/** Current GitHub Pages URL. Used while DOMAIN_LIVE is false. */
export const pagesSiteUrl = "https://beastrog.github.io/aethens";

/** Canonical public URL used in copy, README links, and metadata. */
export const siteUrl = DOMAIN_LIVE ? intendedSiteUrl : pagesSiteUrl;

/**
 * Direct contact mailbox. Shown on the commercial aethens.dev build.
 * GitHub Pages keeps pointing /audits/ at GitHub Discussions.
 */
export const contactEmail = "adey@aethens.dev";

/**
 * Public aethens.dev CTAs always use the mailbox. Keep BOOKING_URL empty so
 * every Request / Book button routes to mailto:adey@aethens.dev. Do not put a
 * third-party scheduling URL on the public site.
 */
export const BOOKING_URL = "";

/**
 * Prefilled pilot inquiry. Every aethens.dev mailto CTA opens with this subject
 * and a short body asking for the suite name, task count, and harness.
 */
export const pilotMailtoSubject = "Aethens 25-task pilot";
export const pilotMailtoBody = [
  "Hi Ani,",
  "",
  "I'd like to talk about an Aethens verifier audit.",
  "",
  "Suite name:",
  "Approximate task count:",
  "Harness (for example pytest, Harbor, or a custom grader):",
  "",
  "Thanks,",
].join("\n");

export const bookingMailto = `mailto:${contactEmail}?subject=${encodeURIComponent(pilotMailtoSubject)}&body=${encodeURIComponent(pilotMailtoBody)}`;

/** Public sample of a 25-task pilot report, redacted. Served only on the aethens.dev build. */
export const sampleReportHref = "/sample-report.pdf";

/** Public CTA target: mailto while BOOKING_URL is empty. */
export const bookingHref = BOOKING_URL.trim() === "" ? bookingMailto : BOOKING_URL.trim();

function findPyproject(): string {
  let dir = process.cwd();
  for (let i = 0; i < 6; i += 1) {
    const candidate = resolve(dir, "pyproject.toml");
    if (existsSync(candidate)) {
      return candidate;
    }
    const parent = resolve(dir, "..");
    if (parent === dir) {
      break;
    }
    dir = parent;
  }
  throw new Error("pyproject.toml was not found above the website build directory");
}

function readPackageVersion(): string {
  const text = readFileSync(findPyproject(), "utf8");
  const match = text.match(/^version\s*=\s*"([^"]+)"/m);
  if (!match) {
    throw new Error("pyproject.toml is missing a project version");
  }
  return match[1];
}

/** Package version from pyproject.toml. The release PR bumps that file. */
export const packageVersion = readPackageVersion();
export const packageTag = `v${packageVersion}`;

export const discussionsUrl = "https://github.com/beastrog/aethens/discussions";
export const repoUrl = "https://github.com/beastrog/aethens";
export const securityModelUrl =
  "https://github.com/beastrog/aethens/blob/main/docs/SECURITY_MODEL.md";
export const securityMdUrl = "https://github.com/beastrog/aethens/blob/main/SECURITY.md";
export const importersDocUrl = "https://github.com/beastrog/aethens/blob/main/docs/importers.md";
export const disclosureUrl = "https://github.com/beastrog/aethens/blob/main/docs/DISCLOSURE.md";

export const findings = {
  terminalBench2: {
    title: "Terminal-Bench 2",
    issueLabel: "terminal-bench-2 issue #107",
    href: "https://github.com/harbor-framework/terminal-bench-2/issues/107",
    summary:
      "A broken solution scored full reward: 3 of 3 tests passed, reward 1. Confirmed with Terminal-Bench’s own harness.",
  },
  qemuStartup: {
    title: "Terminal-Bench 2 and 2.1, qemu-startup",
    issueLabel: "docs/terminal-bench-qemu-startup.md",
    href: "https://github.com/beastrog/aethens/blob/main/docs/terminal-bench-qemu-startup.md",
    summary:
      "qemu-startup gives reward 1 when 6.6.4-1-lts is planted in /tmp/data.txt and no QEMU VM is running.",
  },
  sweBenchMultilingual: {
    title: "SWE-bench Multilingual, Go, Rust and JS TAP parsers",
    issueLabel: "docs/swe-bench-multilingual-log-parsers.md",
    href: "https://github.com/beastrog/aethens/blob/main/docs/swe-bench-multilingual-log-parsers.md",
    summary:
      "Printed result lines get failing Go, Rust and mocha TAP runs graded resolved, because each parser keeps the last matching line per test name.",
  },
  sweBench: {
    title: "SWE-bench Verified",
    issueLabel: "SWE-bench issue #733",
    href: "https://github.com/SWE-bench/SWE-bench/issues/733",
    summary:
      "Wrong patches were graded resolved on 9 instances: 8 test gaps across 4 repositories, plus a sympy log-parser bug. Confirmed with swebench.harness.run_evaluation from swebench 5.0.2.",
  },
  django10097: {
    title: "django__django-10097",
    issueLabel: "django__django-10097 gold-fail",
    href: "https://github.com/beastrog/aethens/blob/main/docs/swebench-verified-django-10097.md",
    summary:
      "Already publicly reported. Official swebench==5.0.2 with --predictions_path gold still does not resolve django__django-10097 on the current :latest image created 2026-08-13.",
  },
  mbppplus: {
    title: "EvalPlus MBPP+",
    issueLabel: "docs/REAL_WORLD_RESULTS.md",
    href: "https://github.com/beastrog/aethens/blob/main/docs/REAL_WORLD_RESULTS.md",
    summary:
      "16 confirmed MBPP+ findings: 12 surviving mutants that also pass official evalplus==0.3.1, and 4 Hugging Face export-only defects.",
  },
  humanevalplus: {
    title: "EvalPlus HumanEval+",
    issueLabel: "docs/REAL_WORLD_RESULTS.md",
    href: "https://github.com/beastrog/aethens/blob/main/docs/REAL_WORLD_RESULTS.md",
    summary:
      "3 confirmed HumanEval+ findings: 2 surviving mutants that also pass official evalplus==0.3.1, and HumanEval/32, a gold-fail already public upstream.",
  },
} as const;
