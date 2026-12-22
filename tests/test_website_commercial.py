"""Commercial sales surface stays behind DOMAIN_LIVE; GitHub Pages default stays OSS."""

from __future__ import annotations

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
PRICING = REPO / "website" / "src" / "components" / "Pricing.astro"
WORKFLOW = REPO / "website" / "src" / "components" / "AuditWorkflow.astro"
TRUST = REPO / "website" / "src" / "components" / "TrustBlock.astro"
BOOKING = REPO / "website" / "src" / "components" / "BookingCta.astro"
MEDIA = REPO / "website" / "src" / "components" / "MonolithMedia.astro"
BASE = REPO / "website" / "src" / "layouts" / "Base.astro"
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
    assert "Aethens Verifier Audit" in text
    assert "ani@aethens.dev" not in text


def test_commercial_components_exist_and_are_gated() -> None:
    home = HOME.read_text(encoding="utf-8")
    audits = AUDITS.read_text(encoding="utf-8")
    hero = HERO.read_text(encoding="utf-8")
    closing = CLOSING.read_text(encoding="utf-8")
    header = HEADER.read_text(encoding="utf-8")
    footer = FOOTER.read_text(encoding="utf-8")

    for path in (PRICING, WORKFLOW, TRUST, BOOKING):
        assert path.is_file(), f"missing {path.name}"

    assert "DOMAIN_LIVE" in home
    assert "Pricing" in home
    assert "AuditWorkflow" in home
    assert "TrustBlock" in home
    assert "BookingCta" in home
    assert "DOMAIN_LIVE" in audits
    assert "Pricing" in audits
    assert "DOMAIN_LIVE" in hero
    assert "bookingHref" in hero
    assert "DOMAIN_LIVE" in closing
    assert "bookingHref" in closing
    assert "DOMAIN_LIVE" in header
    assert "bookingHref" in header
    assert "DOMAIN_LIVE" in footer
    assert "contactEmail" in footer


def test_pricing_copy_uses_starting_anchors_only() -> None:
    text = PRICING.read_text(encoding="utf-8")
    assert "Starting at $2,500" in text
    assert "Starting at $2,000/mo" in text
    assert "Verifier Audit" in text
    assert "Monthly QA Retainer" in text
    assert "$10,000" not in text
    assert "$1k" not in text
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "Day 1" in workflow
    assert "Days 2" in workflow
    assert "Day 4" in workflow
    assert "Day 5" in workflow
    trust = TRUST.read_text(encoding="utf-8")
    assert "7-day deletion" in trust
    assert "no outbound network" in trust.lower() or "No outbound network" in trust
    assert "NDA-ready" in trust
    booking = BOOKING.read_text(encoding="utf-8")
    assert "bookingHref" in booking
    assert "contactEmail" in booking


def test_domain_live_inspect_refs_include_c008() -> None:
    home = HOME.read_text(encoding="utf-8")
    checks = HOME_CHECKS.read_text(encoding="utf-8")
    findings = FINDINGS.read_text(encoding="utf-8")
    audits = AUDITS.read_text(encoding="utf-8")
    assert "C008" in home
    assert "C008" in checks
    assert "C008" in findings
    assert "C008" in audits
    # OSS copy stays C001-C007 unless DOMAIN_LIVE is true.
    assert "C001\u2013C007" in home
    assert "C001\u2013C007" in checks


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
    assert "vault-gate" in trust
    assert 'data-domain-live={DOMAIN_LIVE ? "true" : undefined}' in base
    assert 'html[data-domain-live="true"]' in css
    assert "hero-monolith" in readme
    assert "audit-chamber" in readme
    assert "vault-gate" in readme
    logo = (REPO / "website" / "public" / "brand" / "logo-mark.svg").read_text(encoding="utf-8")
    assert "Split Gate" in logo
