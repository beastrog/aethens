# Monolith image slots

The `DOMAIN_LIVE=true` build uses these stills when present, and a carved-stone
gradient when a slot is empty.

Drop high-resolution stills here, using one of `.jpg`, `.jpeg`, `.webp`, or `.png`:

| Slot | Filename stem | Role |
|---|---|---|
| Hero backdrop | `hero-monolith` | Monolithic Greek architectural hero |
| Audit workflow | `audit-chamber` | Chamber / workflow visual |
| Security vault | `vault-gate` | Vault / gate visual for the 7-day deletion block |

The GitHub Pages build (`DOMAIN_LIVE=false`) does not read this directory.
