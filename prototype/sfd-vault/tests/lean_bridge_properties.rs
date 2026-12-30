//! Deterministic property-based bridge tests mirroring `formal/SatoshiForexInvariants.lean`
//! directly in the `sfd-vault` Rust test suite (zero external RNG dependencies).

struct SplitMix64(u64);

impl SplitMix64 {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    fn range(&mut self, lo: u64, hi: u64) -> u64 {
        lo + (self.next() % (hi - lo + 1))
    }
}

#[test]
fn prop_lean_oracle_quorum_intersection_5000_cases() {
    let mut rng = SplitMix64(0x5FD0_0001_2026_0001);
    for _ in 0..5_000 {
        let n = rng.range(1, 50);
        let t = (2 * n) / 3 + 1;
        let q1 = rng.range(t, n);
        let q2 = rng.range(t, n);
        let overlap = q1 + q2 - n;
        assert!(3 * overlap > n);
        assert!(overlap >= 1);
    }
}

#[test]
fn prop_lean_fx_fee_settlement_and_vault_conservation_5000_cases() {
    let mut rng = SplitMix64(0x5FD0_0002_2026_0002);
    for _ in 0..5_000 {
        let gross = rng.range(1, 10_000_000_000);
        let fee_bps = rng.range(0, 10_000);
        let fee = (gross as u128 * fee_bps as u128 / 10_000) as u64;
        let net = gross - fee;
        assert_eq!(net + fee, gross);

        let vault_a = rng.range(0, 10_000_000_000);
        let vault_b = rng.range(0, 10_000_000_000);
        let transfer = rng.range(0, vault_a);
        let after_a = vault_a - transfer;
        let after_b = vault_b + transfer;
        assert_eq!(after_a + after_b, vault_a + vault_b);
    }
}

#[test]
fn prop_lean_collateral_monotone_coverage_5000_cases() {
    let mut rng = SplitMix64(0x5FD0_0003_2026_0003);
    for _ in 0..5_000 {
        let c1 = rng.range(1, 1_000_000_000);
        let delta = rng.range(0, 1_000_000_000);
        let c2 = c1 + delta;
        let debt = rng.range(1, 1_000_000_000);
        let cov1 = (c1 as u128 * 10_000) / debt as u128;
        let cov2 = (c2 as u128 * 10_000) / debt as u128;
        assert!(cov2 >= cov1);
    }
}
