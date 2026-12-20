import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Public site constants.
 *
 * Domain and mailbox swap happen after aethens.dev is registered and verified.
 * Until then the live site stays on GitHub Pages.
 *
 * TODO(domain): after DNS and GitHub Pages custom-domain verification succeed:
 *   1. set DOMAIN_LIVE to true
 *   2. set astro.config.mjs `site` to "https://aethens.dev" and `base` to "/"
 *   3. confirm contactEmail delivers
 */

export const DOMAIN_LIVE = false;

/** Intended production origin once the domain is verified. */
export const intendedSiteUrl = "https://aethens.dev";

/** Current GitHub Pages URL. Used while DOMAIN_LIVE is false. */
export const pagesSiteUrl = "https://beastrog.github.io/aethens";

/** Canonical public URL used in copy, README links, and metadata. */
export const siteUrl = DOMAIN_LIVE ? intendedSiteUrl : pagesSiteUrl;

/**
 * Audit contact mailbox. Shown only after DOMAIN_LIVE is true and the mailbox
 * is confirmed. Until then /audits/ points at GitHub Discussions.
 */
export const contactEmail = "audits@aethens.dev";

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
  sweBench: {
    title: "SWE-bench Verified",
    issueLabel: "SWE-bench issue #733",
    href: "https://github.com/SWE-bench/SWE-bench/issues/733",
    summary:
      "Wrong patches were graded resolved on 9 instances: 8 test gaps across 4 repositories, plus a sympy log-parser bug. Confirmed with swebench.harness.run_evaluation from swebench 5.0.2.",
  },
  deepSwe: {
    title: "Datacurve DeepSWE",
    issueLabel: "docs/deepswe-audit.md",
    href: "https://github.com/beastrog/aethens/blob/main/docs/deepswe-audit.md",
    summary:
      "Two confirmed true positives at commit 0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea. In both tasks the gold patch updated existing tests that tests/test.patch omitted, and the reference patch minus those test hunks scored 0.",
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
