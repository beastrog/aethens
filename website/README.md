# Aethens website

Marketing site for [Aethens](https://github.com/beastrog/aethens), an open-source (Apache-2.0)
Python CLI and GitHub Action that audits the verifiers of RL environments and code-task
benchmarks.

This is a static Astro site, deployed to GitHub Pages at
[https://beastrog.github.io/aethens/](https://beastrog.github.io/aethens/).

## Stack

- [Astro](https://astro.build) (static output)
- [Tailwind CSS](https://tailwindcss.com) v4 via `@tailwindcss/vite`
- Self-hosted fonts: Newsreader, IBM Plex Sans, and IBM Plex Mono (Fontsource). Night-observatory tokens live in `src/styles/tokens.css`.
- Split Gate brand marks live in `public/brand/` (`logo-mark.svg`, light and monochrome variants, and `favicon.svg`).
- `DOMAIN_LIVE=true` imagery lives in `public/img/` (`hero-monolith.jpg`, `audit-chamber.jpg`, `vault-gate.jpg`). Missing files fall back to a dark architectural gradient.
- Horizon artworks live in `public/images/` (`hero-horizon.jpg`, `greek-observatory.jpg`, `aegean-horizon.jpg`). They are bespoke AI-generated images created for Aethens and committed under Apache-2.0; see `docs/LICENSING.md`. Image URLs go through Astro `BASE_URL` so they work on GitHub Pages and on a future `/` base.
- Hero parallax is always on, including GitHub Pages. The ambient starfield and click-to-inspect finding pulse render only when `DOMAIN_LIVE` is true. Both respect `prefers-reduced-motion`.
- `DOMAIN_LIVE` defaults to false in `src/config/domain-live.mjs`. Override at build time with `PUBLIC_DOMAIN_LIVE=true` or `DOMAIN_LIVE=true` for the Vercel `aethens.dev` commercial surface (product, deliverables, starting prices including custom enterprise, 5-day workflow, trust block, Team, SEO/sitemap/robots) at root `/`. Leave the default unset for GitHub Pages at `/aethens/`. Public CTAs use `mailto:adey@aethens.dev` only (`BOOKING_URL` stays empty; no Calendly on the public site).
- Bench figures are generated at build time from the repository's JSON, not typed into the page

`astro.config.mjs` sets `site` to `https://beastrog.github.io` and `base` to `/aethens` when `DOMAIN_LIVE` is false. When `PUBLIC_DOMAIN_LIVE=true` or `DOMAIN_LIVE=true`, `site` is `https://aethens.dev` and `base` is `/`.

## Pages

The home page (`src/pages/index.astro`) leads with what Aethens does and the public findings ([Terminal-Bench 2 issue 107](https://github.com/harbor-framework/terminal-bench-2/issues/107), [SWE-bench issue 733](https://github.com/SWE-bench/SWE-bench/issues/733), [DeepSWE](../docs/deepswe-audit.md), [django__django-10097](../docs/swebench-verified-django-10097.md), and [EvalPlus](../docs/REAL_WORLD_RESULTS.md)), then checks C001–C007, supported importers, the quickstart, and a security section. Canonical URL stays on GitHub Pages until `aethens.dev` is verified. Displayed package version is read from `pyproject.toml`. The header links to the detail pages, including `/audits/`.

1. How it works — the problem (OpenAI SWE-bench Verified retirement, SWE-Bench+, EvalPlus), checks C001–C007, and a real C005 report
2. Findings — Terminal-Bench 2 (full reward, 3/3, [issue 107](https://github.com/harbor-framework/terminal-bench-2/issues/107)), SWE-bench Verified ([issue 733](https://github.com/SWE-bench/SWE-bench/issues/733) and [django__django-10097](../docs/swebench-verified-django-10097.md)), Datacurve DeepSWE ([docs/deepswe-audit.md](../docs/deepswe-audit.md)), and EvalPlus MBPP+ / HumanEval+ ([docs/REAL_WORLD_RESULTS.md](../docs/REAL_WORLD_RESULTS.md))
3. Ledger — generated from `website/data/ledger/*.json`; the build fails if an entry is not public
4. Accuracy — internal bench, C007, external HumanEval / HumanEval+ (C004 precision 0.8158 with the equivalent-mutant filter, 0.4615 without; both from `bench/external/results.json`), then the comparison with rlgate, BenchJack, and Assay (18 Nov 2026)
5. Docs — getting started, CLI, checks, GitHub Action, report format, FAQ
6. Audits — what an audit covers, local execution, and how to get in touch
7. Roadmap — what the current package version is not, audits, hosted CI marked "Not available", open-source status
8. Footer — GitHub, Discussions, Ledger, Audits

## Numbers, and how to refresh them

The generator reads, from the repository root:

- `bench/results.json`
- `bench/external/results.json`

Labels and provenance notes live in `website/data/bench/meta.json`.

`npm run numbers` (also run automatically by `npm run build` and `npm run dev`) writes
`website/src/data/numbers.json` from those files. Do not edit `src/data/numbers.json` by hand.
When a new bench run lands, update the date and note in `meta.json` and rebuild.

The ledger page reads `website/data/ledger/*.json`. Those files are produced by
`python3 website/scripts/ledger.py generate` from `website/data/ledger-src/`. Do not edit the
generated JSON by hand. `npm run ledger` (also run by `npm run build`) regenerates into a
temporary directory, checks the committed files match, and fails if an entry is not public.

## Run locally

Needs Node 20+. From this `website/` folder, inside a full Aethens checkout:

```sh
npm install
npm run dev
```

The default dev server listens on `http://127.0.0.1:4321/aethens/` (the `/aethens` base path is required for the GitHub Pages build).

## Build

```sh
npm run build
```

GitHub Pages uses the committed default (`DOMAIN_LIVE` false, base `/aethens/`). To build the commercial Vercel `aethens.dev` surface from the same tree:

```sh
PUBLIC_DOMAIN_LIVE=true npm run build
```

On Vercel, set the project root to `website/`, set `PUBLIC_DOMAIN_LIVE=true`, and leave the output as Astro's static `dist/`.

The default build writes static files to `dist/`, prefixed for `/aethens/`. A `PUBLIC_DOMAIN_LIVE=true` build writes root-relative files for Vercel. Preview:

```sh
npm run preview
```

GitHub Pages is deployed by `.github/workflows/pages.yml` on a push to `main` that touches
`website/**` or the bench result JSON, and on `workflow_dispatch`.

## Licence

Apache License 2.0, same as Aethens. See `LICENSE`.
