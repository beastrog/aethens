"""Commercial sales surface stays behind DOMAIN_LIVE; GitHub Pages default stays OSS."""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE = REPO / "website" / "src" / "config" / "site.ts"
DOMAIN = REPO / "website" / "src" / "config" / "domain-live.mjs"
ASTRO = REPO / "website" / "astro.config.mjs"
HOME = REPO / "website" / "src" / "pages" / "index.astro"
AUDITS = REPO / "website" / "src" / "pages" / "audits.astro"
HERO = REPO / "website" / "src" / "components" / "Hero.astro"
CLOSING = REPO / "website" / "src" / "components" / "ClosingBand.astro"
HEADER = REPO / "website" / "src" / "components" / "Header.astro"
FOOTER = REPO / "website" / "src" / "components" / "Footer.astro"
PRODUCT = REPO / "website" / "src" / "components" / "ProductOverview.astro"
DELIVERABLES = REPO / "website" / "src" / "components" / "Deliverables.astro"
PRICING = REPO / "website" / "src" / "components" / "Pricing.astro"
WORKFLOW = REPO / "website" / "src" / "components" / "AuditWorkflow.astro"
TRUST = REPO / "website" / "src" / "components" / "TrustBlock.astro"
TEAM = REPO / "website" / "src" / "components" / "Team.astro"
BOOKING = REPO / "website" / "src" / "components" / "BookingCta.astro"
MEDIA = REPO / "website" / "src" / "components" / "MonolithMedia.astro"
BASE = REPO / "website" / "src" / "layouts" / "Base.astro"
ROBOTS = REPO / "website" / "src" / "pages" / "robots.txt.ts"
SITEMAP = REPO / "website" / "src" / "pages" / "sitemap.xml.ts"
SLOT_README = REPO / "website" / "public" / "img" / "README.md"
MONOLITH_CSS = REPO / "website" / "src" / "styles" / "monolith.css"
HOME_CHECKS = REPO / "website" / "src" / "components" / "HomeChecks.astro"
FINDINGS = REPO / "website" / "src" / "components" / "FindingsStrip.astro"


def test_domain_live_committed_default_stays_false() -> None:
    text = SITE.read_text(encoding="utf-8")
    domain = DOMAIN.read_text(encoding="utf-8")
    astro = ASTRO.read_text(encoding="utf-8")
    assert "export const DOMAIN_LIVE_DEFAULT = false;" in domain
    assert "export const DOMAIN_LIVE_DEFAULT = true;" not in domain
    assert "PUBLIC_DOMAIN_LIVE" in domain
    assert "env.DOMAIN_LIVE" in domain
    assert "readDomainLive" in text
    assert "readDomainLive" in astro
    assert 'base: domainLive ? "/" : "/aethens"' in astro
    assert 'site: domainLive ? "https://aethens.dev" : "https://beastrog.github.io"' in astro


def test_booking_url_falls_back_to_adey_mailbox() -> None:
    text = SITE.read_text(encoding="utf-8")
    assert 'export const BOOKING_URL = "";' in text
    assert 'export const contactEmail = "adey@aethens.dev";' in text
    assert "mailto:" in text
    assert "Aethens 25-task pilot" in text
    assert "Suite name:" in text and "Approximate task count:" in text
    assert "ani@aethens.dev" not in text
    assert "calendly" not in text.lower()
    for path in (HERO, HEADER, CLOSING, PRICING, BOOKING, AUDITS):
        body = path.read_text(encoding="utf-8")
        assert "bookingHref" in body or "mailto:" in body
        assert "calendly" not in body.lower()


def test_commercial_components_exist_and_are_gated() -> None:
    home = HOME.read_text(encoding="utf-8")
    audits = AUDITS.read_text(encoding="utf-8")
    hero = HERO.read_text(encoding="utf-8")
    closing = CLOSING.read_text(encoding="utf-8")
    header = HEADER.read_text(encoding="utf-8")
    footer = FOOTER.read_text(encoding="utf-8")

    for path in (PRODUCT, DELIVERABLES, PRICING, WORKFLOW, TRUST, TEAM, BOOKING):
        assert path.is_file(), f"missing {path.name}"

    assert "DOMAIN_LIVE" in home
    assert "ProductOverview" in home
    assert "Deliverables" in home
    assert "Pricing" in home
    assert "AuditWorkflow" in home
    assert "TrustBlock" in home
    assert "Team" in home
    assert "BookingCta" in home
    assert "DOMAIN_LIVE" in audits
    assert "Pricing" in audits
    assert "Team" in audits
    assert "DOMAIN_LIVE" in hero
    assert "bookingHref" in hero
    assert "DOMAIN_LIVE" in closing
    assert "bookingHref" in closing
    assert "DOMAIN_LIVE" in header
    assert "bookingHref" in header
    assert "DOMAIN_LIVE" in footer
    assert "contactEmail" in footer
    assert "#team" in footer


def test_pricing_copy_uses_starting_anchors_only() -> None:
    text = PRICING.read_text(encoding="utf-8")
    assert "$2,500" in text
    assert "25-Task Verifier Pilot" in text
    for phrase in ("pay-on-proof", "no invoice", "refund", "paid only on proof"):
        assert phrase not in text.lower()
    assert "I only see the report" in text
    assert "C008 executes nothing" in text
    assert "Starting at $5,000" in text
    assert "Starting at $3,000/mo" in text
    assert "$3,000\u2013$6,000/mo" in text
    assert "$2,000" not in text
    assert "contract verifier-QA" in text
    assert "50\u2013100 tasks" in text
    assert "2 business days" not in text
    assert "2-day" not in text
    assert "5 business days" in text
    assert "10 business days" in text
    assert "Monthly QA Retainer" in text
    assert "Enterprise" not in text
    assert "SLA" not in text
    assert "$10,000" not in text
    assert "$1k" not in text
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "Day 1" in workflow
    assert "Days 2" in workflow
    assert "Days 2\u20136" in workflow
    assert "Day 8" in workflow
    assert "Day 10" in workflow
    assert "Day 4" not in workflow
    assert "Day 5" not in workflow
    assert "10 business days" in workflow
    assert "within 5 business days" in workflow
    trust = TRUST.read_text(encoding="utf-8")
    assert "7-day deletion" in trust
    assert "no outbound network" in trust.lower() or "No outbound network" in trust
    assert "NDA-ready" in trust
    booking = BOOKING.read_text(encoding="utf-8")
    assert "bookingHref" in booking
    # The email is intentionally not repeated under the booking CTA (footer keeps it).
    assert "contactEmail" not in booking
    assert "booking link" not in booking.lower()
    team = TEAM.read_text(encoding="utf-8")
    assert "Ani Dey" in team
    assert "Aniruddha" not in team
    assert "verifier engineer" not in team.lower()
    assert "Founder" in team
    assert "CS student" in team
    assert "undisclosed" not in team.lower()
    assert "assist under NDA" not in team
    product = PRODUCT.read_text(encoding="utf-8")
    assert "Verifier audits" in product
    deliverables = DELIVERABLES.read_text(encoding="utf-8")
    assert "Severity-ranked report" in deliverables
    assert "Fix diffs and CI gate" in deliverables


def test_seo_artifacts_for_domain_live() -> None:
    base = BASE.read_text(encoding="utf-8")
    assert "og:site_name" in base
    assert "twitter:card" in base
    assert "application/ld+json" in base
    assert "Organization" in base
    assert "SoftwareApplication" in base
    assert "Service" in base
    assert "hero-monolith" in base
    assert ROBOTS.is_file()
    assert SITEMAP.is_file()
    robots = ROBOTS.read_text(encoding="utf-8")
    sitemap = SITEMAP.read_text(encoding="utf-8")
    assert "Sitemap:" in robots
    assert "aethens.dev" in robots or "intendedSiteUrl" in robots
    assert "urlset" in sitemap
    assert "/audits/" in sitemap


def test_domain_live_inspect_refs_include_c008() -> None:
    home = HOME.read_text(encoding="utf-8")
    checks = HOME_CHECKS.read_text(encoding="utf-8")
    findings = FINDINGS.read_text(encoding="utf-8")
    audits = AUDITS.read_text(encoding="utf-8")
    assert "C008" in home
    assert "C008" in checks
    assert "C008" in findings
    assert "C008" in audits
    # v0.4.0 ships C008 in the open-source CLI, so both the OSS (GitHub Pages)
    # and commercial (aethens.dev) copy cover C001-C008.
    assert "C001\u2013C008" in home
    assert "C001\u2013C008" in checks
    assert "C001\u2013C007" not in home
    assert "C001\u2013C007" not in checks


def test_monolith_slots_and_theme_are_gated() -> None:
    hero = HERO.read_text(encoding="utf-8")
    workflow = WORKFLOW.read_text(encoding="utf-8")
    trust = TRUST.read_text(encoding="utf-8")
    base = BASE.read_text(encoding="utf-8")
    css = MONOLITH_CSS.read_text(encoding="utf-8")
    readme = SLOT_README.read_text(encoding="utf-8")

    assert MEDIA.is_file()
    assert "hero-monolith" in hero
    assert "DOMAIN_LIVE" in hero
    assert "images/hero-horizon.jpg" in hero
    assert "audit-chamber" in workflow
    assert "deletion-gate" in trust
    assert 'data-domain-live={DOMAIN_LIVE ? "true" : undefined}' in base
    assert 'html[data-domain-live="true"]' in css
    assert "hero-monolith" in readme
    assert "audit-chamber" in readme
    assert "deletion-gate" in readme
    logo = (REPO / "website" / "public" / "brand" / "logo-mark.svg").read_text(encoding="utf-8")
    assert "Split Gate" in logo
    for name in ("hero-monolith.jpg", "audit-chamber.jpg", "deletion-gate.jpg"):
        path = REPO / "website" / "public" / "img" / name
        assert path.is_file(), f"missing {name}"
        assert path.stat().st_size > 10_000


def test_no_fake_big_company_or_calendly_language_in_site_sources() -> None:
    src = REPO / "website" / "src"
    banned = ("undisclosed", "enterprise", "calendly", "assist under nda", "vault")
    for path in sorted(src.rglob("*")):
        if not path.is_file():
            continue
        body = path.read_text(encoding="utf-8").lower()
        for word in banned:
            assert word not in body, f"{word!r} found in {path.relative_to(REPO)}"
        assert not re.search(r"slas?", body), f"SLA wording in {path.relative_to(REPO)}"


def test_disclosure_policy_has_no_commercial_strings() -> None:
    text = (REPO / "docs" / "DISCLOSURE.md").read_text(encoding="utf-8").lower()
    assert "pilot audit conversation" not in text
    assert "28 days" in text
    assert "no commercial conditions" in " ".join(text.split())


def test_no_conditional_billing_language_in_site_sources() -> None:
    src = REPO / "website" / "src"
    banned = ("pay-on-proof", "pay on proof", "no invoice", "refund", "paid only on proof")
    for path in sorted(src.rglob("*")):
        if not path.is_file():
            continue
        body = path.read_text(encoding="utf-8").lower()
        for word in banned:
            assert word not in body, f"{word!r} found in {path.relative_to(REPO)}"
