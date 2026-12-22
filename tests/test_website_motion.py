"""Website motion stays gated: parallax always, starfield and inspect only when DOMAIN_LIVE."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE = REPO / "website" / "src" / "config" / "site.ts"
DOMAIN = REPO / "website" / "src" / "config" / "domain-live.mjs"
HERO = REPO / "website" / "src" / "components" / "Hero.astro"
FINDINGS = REPO / "website" / "src" / "components" / "FindingsStrip.astro"
HOME = REPO / "website" / "src" / "pages" / "index.astro"
CHECKS = REPO / "website" / "src" / "components" / "HomeChecks.astro"
BASE = REPO / "website" / "src" / "layouts" / "Base.astro"
CSS = REPO / "website" / "src" / "styles" / "global.css"


def test_domain_live_stays_false() -> None:
    text = SITE.read_text(encoding="utf-8")
    domain = DOMAIN.read_text(encoding="utf-8")
    assert "export const DOMAIN_LIVE_DEFAULT = false;" in domain
    assert "export const DOMAIN_LIVE_DEFAULT = true;" not in domain
    assert "export const DOMAIN_LIVE = true;" not in text
    assert "export const DOMAIN_LIVE = true;" not in domain


def test_hero_parallax_is_always_present() -> None:
    hero = HERO.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")
    assert "hero-horizon.jpg" in hero
    assert "data-hero-parallax" in hero
    assert "hero-photo" in hero
    assert "--hero-shift-x" in css
    assert "--hero-shift-y" in css
    assert "scale(1.03)" in css
    assert "prefers-reduced-motion: reduce" in css
    assert "pointer: coarse" in css
    assert "(hover: none)" not in css


def test_starfield_and_inspect_are_gated_on_domain_live() -> None:
    hero = HERO.read_text(encoding="utf-8")
    findings = FINDINGS.read_text(encoding="utf-8")
    home = HOME.read_text(encoding="utf-8")
    checks = CHECKS.read_text(encoding="utf-8")
    base = BASE.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")

    assert "DOMAIN_LIVE" in hero
    assert "hero-stars" in hero
    assert "data-hero-stars" in hero
    assert "DOMAIN_LIVE" in findings
    assert "data-inspect" in findings
    assert "DOMAIN_LIVE" in home
    assert "data-inspect" in home
    assert "DOMAIN_LIVE" in checks
    assert "data-inspect" in checks
    assert "DOMAIN_LIVE" in base
    assert "receipt-pulse" in css
    assert "180ms" in css


def test_starfield_markup_is_not_unconditional() -> None:
    hero = HERO.read_text(encoding="utf-8")
    stars_at = hero.index("hero-stars")
    gate_at = hero.index("DOMAIN_LIVE")
    assert gate_at < stars_at
