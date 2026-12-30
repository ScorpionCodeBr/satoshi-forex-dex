# External Security Audit Scope — Satoshi Forex DEX (`v1.0.0-design`)

## 1. Automated Pre-Audit Coverage
- **RustSec advisory scan (`prototype/Cargo.lock`):** automated via `.github/workflows/security-audit.yml`.
- **Bitcoin Regtest & property tests:** automated via `.github/workflows/regtest.yml` and `.github/workflows/properties.yml`.
- **Python static security scan:** `bandit -lll simulate.py`.
- **Prior self-audit & remediation:** `ADVERSARIAL_AUDIT_2026-12-17.md`, `V1_RULER.md` (37/37 slices closed).

## 2. In-Scope Artifacts for Independent Auditors
- `prototype/sfd-vault/` — Rust Taproot/DLC vault & settlement primitives.
- `simulate.py` & `spec/` — multi-currency FX settlement, margin/liquidation math, and oracle quorum logic.

## 3. Open-Source Bitcoin Audit Grant Pathways
- **[OpenSats](https://opensats.org/apply)** — Bitcoin open-source protocol research & security grants.
- **[Vinteum](https://vinteum.org/)** — Brazilian/Latin American non-profit funding Bitcoin open-source engineering & reviews.
- **[Brink](https://brink.dev/)** / **[Spiral](https://spiral.xyz/)** / **[OSTIF](https://ostif.org/)**.
