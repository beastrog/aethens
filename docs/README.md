<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/wordmark-dark.svg">
  <img src="assets/wordmark-light.svg" alt="Aethens" width="320">
</picture>

# Documentation

Guides and generated records for [Aethens](https://github.com/beastrog/aethens), the open-source verifier auditor.

[![CI](https://github.com/beastrog/aethens/actions/workflows/ci.yml/badge.svg)](https://github.com/beastrog/aethens/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-1f6feb.svg)](../LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776ab.svg)](../pyproject.toml)

</div>

## Start here

| Document | What it is |
|---|---|
| [../README.md](../README.md) | Product overview, quickstart, published accuracy, comparison |
| [quickstarts/swe-style.md](quickstarts/swe-style.md) | Import and audit SWE-style tasks (`swebench` and `swe-jsonl`) |
| [quickstarts/evalplus-style.md](quickstarts/evalplus-style.md) | Import and audit MBPP+, HumanEval+, and BigCodeBench |
| [quickstarts/reading-reports.md](quickstarts/reading-reports.md) | How to read an `aethens-report/v2` report |
| [quickstarts/faq-data-privacy.md](quickstarts/faq-data-privacy.md) | Whether any data leaves the machine |
| [task-format.md](task-format.md) | The `aethens-task/v1` directory layout Aethens reads |
| [report-schema.json](report-schema.json) | The `aethens-report/v2` report schema |
| [summary-schema.json](summary-schema.json) | The `aethens-summary/v1` batch summary schema |
| [EXTERNAL_BENCH.md](EXTERNAL_BENCH.md) | External-bench method, ground truth, and generated results (HumanEval / HumanEval+) |
| [REAL_WORLD_RESULTS.md](REAL_WORLD_RESULTS.md) | Audits of public benchmarks (MBPP+, HumanEval+) with every finding checked by hand; per-check TP/FP tallies |
| [../bench/external/README.md](../bench/external/README.md) | How to fetch, convert, and rerun the external bench |

## Run and report it

| Document | What it is |
|---|---|
| [../CONTRIBUTING.md](../CONTRIBUTING.md) | Setup, `make check`, and the rules that matter most |
| [../SUPPORT.md](../SUPPORT.md) | How to get help: Discussions, issue templates, disclosure |
| [../SECURITY.md](../SECURITY.md) | How to report a vulnerability; Docker isolation limits |
| [SECURITY_MODEL.md](SECURITY_MODEL.md) | What runs where, the audit Docker flags, disk writes, and open review items |
| [OFFLINE.md](OFFLINE.md) | Install from a wheel, load saved images, import, audit, and summarise with no internet |
| [../CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md) | Contributor Covenant |
| [../GOVERNANCE.md](../GOVERNANCE.md) | How the project is maintained |
| [DISCLOSURE.md](DISCLOSURE.md) | How findings about other people's benchmarks are handled |
| [reproduce-findings.md](reproduce-findings.md) | How the two public Terminal-Bench 2 and SWE-bench findings were confirmed |
| [deepswe-audit.md](deepswe-audit.md) | Confirmed DeepSWE true positives, with image digests and live reward.json results |
| [swebench-verified-django-10097.md](swebench-verified-django-10097.md) | Confirmed SWE-bench Verified gold-fail on `django__django-10097`, with official harness result, image digest, and root cause |
| [t1-swebench.md](t1-swebench.md) | T1 opt-in SWE-bench Verified sample: commands, wall times, C007 skip reasons |
| [tb2-harbor-coverage.md](tb2-harbor-coverage.md) | Static/dry-run coverage of Terminal-Bench 2 under `--profile harbor` |
| [Ledger](https://beastrog.github.io/aethens/ledger/) | Generated public record of confirmed, live-verified benchmark audits |
| [design-layouts-and-adapters.md](design-layouts-and-adapters.md) | Design only for Harbor, Terminal-Bench, and SWE-bench layouts (LW-02) and RL adapters (LW-01). Not implemented |
| [proposals/harbor.md](proposals/harbor.md) | X3 proposal: Aethens as an execution-based complement to Harbor's LLM-rubric task check, with a local demo |
| [LICENSING.md](LICENSING.md) | Third-party notices and dependency licences |
| [../NOTICE](../NOTICE) | Apache-2.0 NOTICE shipped in the sdist |

## Design record

These files are the project's working notes. Numbers in [EXTERNAL_BENCH.md](EXTERNAL_BENCH.md) are generated from JSON; do not edit them by hand.

| Document | What it is |
|---|---|
| [COMPETITIVE.md](COMPETITIVE.md) | Survey of other auditor tools, 18 Nov 2026, from public sources |
| [DECISIONS.md](DECISIONS.md) | Design decisions and new dependencies |
| [STATUS.md](STATUS.md) | What is done, what is next, and what was not verified |
| [IDEAS.md](IDEAS.md) | Ideas not scheduled to build |
| [PRODUCT.md](PRODUCT.md) | Positioning, scope, architecture, and limits |

The marketing site, which reads `bench/results.json` and `bench/external/results.json` at build time, is at [beastrog.github.io/aethens](https://beastrog.github.io/aethens/). Questions and audit enquiries: [GitHub Discussions](https://github.com/beastrog/aethens/discussions). Founder: [Ani Dey](https://linkedin.com/in/aniruddha-dey-887b26312/).
