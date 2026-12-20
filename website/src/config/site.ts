/**
 * Public site constants.
 *
 * Domain swap is one line after aethens.dev is bought and verified.
 *
 * TODO(domain, 2026-12-20): the owner is purchasing aethens.dev. Until DNS and
 * GitHub Pages custom-domain verification succeed, keep DOMAIN_LIVE false so
 * canonical links stay on the current Pages URL. After verification:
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
 * Audit contact mailbox.
 *
 * TODO(domain, 2026-12-20): verify this address after aethens.dev is purchased.
 * Until the mailbox is confirmed, GitHub Discussions remain the working public
 * contact on the /audits/ page.
 */
export const contactEmail = "audits@aethens.dev";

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
} as const;
