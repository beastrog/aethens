# Aethens website

Marketing site for [Aethens](https://github.com/beastrog/aethens), an open-source (Apache-2.0)
Python CLI and GitHub Action that audits the verifiers of RL environments and code-task
benchmarks.

This is a static Astro site, deployed to GitHub Pages at
[https://beastrog.github.io/aethens/](https://beastrog.github.io/aethens/).

## Stack

- [Astro](https://astro.build) (static output)
- [Tailwind CSS](https://tailwindcss.com) v4 via `@tailwindcss/vite`
- Self-hosted fonts: Inter Variable and JetBrains Mono (Fontsource). Precision Instrument tokens live in `src/styles/tokens.css`.
- Bench figures are generated at build time from the repository's JSON, not typed into the page

`astro.config.mjs` sets `site` to `https://beastrog.github.io` and `base` to `/aethens`.

## Pages

The home page (`src/pages/index.astro`) leads with what Aethens does and the two public findings ([Terminal-Bench 2 issue 107](https://github.com/harbor-framework/terminal-bench-2/issues/107) and [SWE-bench issue 733](https://github.com/SWE-bench/SWE-bench/issues/733)), then checks C001–C007, supported importers, the 0.2.0 quickstart, and a security section. Canonical URL and the audit contact email live in `src/config/site.ts`. The header links to the detail pages, including `/audits/`.

1. How it works — the problem (OpenAI SWE-bench Verified retirement, SWE-Bench+, EvalPlus), checks C001–C007, and a real C005 report
2. Findings — Terminal-Bench 2 (full reward, 3/3, [issue 107](https://github.com/harbor-framework/terminal-bench-2/issues/107)) and SWE-bench Verified ([issue 733](https://github.com/SWE-bench/SWE-bench/issues/733))
3. Accuracy — internal bench, C007, external HumanEval / HumanEval+ (C004 precision 0.8158 with the equivalent-mutant filter, 0.4615 without; both from `bench/external/results.json`), then the comparison with rlgate, BenchJack, and Assay (18 Nov 2026)
4. Docs — getting started, CLI, checks, GitHub Action, report format, FAQ
5. Audits — what an audit covers, local execution, and how to get in touch
6. Roadmap — what 0.2.0 is not, audits, hosted CI marked "Not available", open-source status
7. Footer — GitHub, Discussions, Audits, and the founder LinkedIn

## Numbers, and how to refresh them

The generator reads, from the repository root:

- `bench/results.json`
- `bench/external/results.json`

Labels and provenance notes live in `website/data/bench/meta.json`.

`npm run numbers` (also run automatically by `npm run build` and `npm run dev`) writes
`website/src/data/numbers.json` from those files. Do not edit `src/data/numbers.json` by hand.
When a new bench run lands, update the date and note in `meta.json` and rebuild.

## Run locally

Needs Node 20+. From this `website/` folder, inside a full Aethens checkout:

```sh
npm install
npm run dev
```

The dev server listens on `http://127.0.0.1:4321/aethens/` (the `/aethens` base path is required).

## Build

```sh
npm run build
```

Static files are written to `dist/`, already prefixed for `/aethens/`. Preview:

```sh
npm run preview
```

GitHub Pages is deployed by `.github/workflows/pages.yml` on a push to `main` that touches
`website/**` or the bench result JSON, and on `workflow_dispatch`.

## Licence

Apache License 2.0, same as Aethens. See `LICENSE`.
