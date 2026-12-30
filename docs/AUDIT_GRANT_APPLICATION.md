# Copy-Paste Open-Source Security Audit Grant Application (`Satoshi Forex DEX`)

**Target Programs (Free / Non-Profit):** [OpenSats](https://opensats.org/apply) · [Vinteum (LATAM/Brazil)](https://vinteum.org/) · [OSTIF](https://ostif.org/)

- **Project:** `Satoshi Forex DEX` (`https://github.com/ScorpionCodeBr/satoshi-forex-dex`) — MIT License, Release `v1.0.0-design`
- **Summary:** Open-source Bitcoin-collateralized FX settlement protocol with Taproot/DLC Rust vault prototype (`prototype/sfd-vault/`), 37/37 closed v1.0 ruler slices, automated Bitcoin Regtest CI, property-based testing, RustSec/Bandit pre-audit CI (0 advisories), and 127 test files.
- **Requested Support:** Independent third-party cryptographic review of `prototype/sfd-vault/` and `spec/` prior to any public Bitcoin testnet deployment.
- **Reproducibility:** `pytest` + `cargo test --manifest-path prototype/Cargo.toml` + `.github/workflows/regtest.yml` + `.github/workflows/security-audit.yml` (all green).
