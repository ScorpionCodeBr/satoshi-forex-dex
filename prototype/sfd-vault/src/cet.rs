//! CET payout grid (WHITEPAPER.md section 3.3, PHASE1_PLAN.md WP2 step 3
//! — math only).
//!
//! 301 CETs at 0.5% steps across `[0.5x, 2.0x]` of `P0`. Step `i`
//! (0..=300) sits at `P0 * (5000 + 50*i) / 10000` bps. The payout at
//! a step is the exact settlement split at that grid price:
//! user `M / P_i` BTC, HP the rest of the `2C` total, in integer
//! satoshis. Rounding is round-half-up on the user's share, clamped
//! to `[0, total]`; the HP takes the remainder, so `user + hp == total`
//! holds for every CET by construction.
//!
//! This module is pure payout math over the terms' fields and
//! assumes `VaultTerms::validate` has passed: every builder, signer,
//! and verifier in `crate::tx` / `crate::adaptor` validates first, so
//! a hand-edited collateral or vault id is refused before it can
//! reach a payout row that money follows.
//!
//! A payout row is economics, not a transaction: at the floor the
//! HP row is 0, and `crate::tx::cet_effective_fee_sats` turns that
//! row into a relayable single-output CET (audit 2026-12-17
//! C1/P0-1) without changing any row here.
//!
//! Adaptor signatures keyed to the oracle key live in
//! `crate::adaptor`: both parties adaptor-sign each CET under the
//! MuSig2 aggregate key, encrypted under the oracle adaptor point
//! (`musig2` adaptor module — see the module docs). The production
//! message they sign is the real BIP-341 sighash of the CET
//! transaction (`crate::tx`, WP2 step 4); the prototype CET message
//! (SHA-256 of the canonical CET encoding) is kept only for the
//! adaptor prototype tests.

use crate::terms::{VaultTerms, RANGE_MIN_BPS};

/// Number of CETs: `(20000 - 5000) / 50 + 1`.
pub const CET_COUNT: usize = 301;
/// Grid step: 50 bps = 0.5%.
pub const CET_STEP_BPS: u32 = 50;

/// The payout split of one CET, in satoshis.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CetPayout {
    /// Grid step index, 0 (floor, 0.5x) to 300 (cap, 2.0x).
    pub step: u32,
    /// Price at this step, in bps of `P0` (5000..=20000).
    pub price_bps: u32,
    /// Settlement price at this step, cents of the vault currency per BTC.
    pub price_cents: u64,
    /// User's share, satoshis.
    pub user_sats: u64,
    /// Hedge provider's share, satoshis. `user_sats + hp_sats == 2C`.
    pub hp_sats: u64,
}

/// Settlement split at an arbitrary price, in integer satoshis.
///
/// `user = round_half_up(M_cents * 1e8 / p1_cents)`, clamped to
/// `[0, total_sats]`; `hp = total_sats - user`. Matches `simulate.py`
/// `settle()` within 1 satoshi on every price in the range (verified
/// in the tests against the section 3.3 rows of both prototype vaults).
pub fn settle_sats(terms: &VaultTerms, p1_cents: u64) -> (u64, u64) {
    let total = terms.total_sats() as u128;
    // round-half-up of (M * 1e8) / P1, in u128 (no overflow: M < 2^63,
    // P1 > 0, numerator < 2^127 for any realistic mint).
    let num = terms.mint_cents as u128 * crate::terms::SATS_PER_BTC as u128;
    let user = (2 * num + p1_cents as u128) / (2 * p1_cents as u128);
    let user = user.min(total) as u64;
    (user, (total as u64) - user)
}

/// The payout of CET `step` (0..=300). Returns `None` outside the grid.
pub fn cet_payout(terms: &VaultTerms, step: u32) -> Option<CetPayout> {
    if step as usize >= CET_COUNT {
        return None;
    }
    let price_bps = RANGE_MIN_BPS + step * CET_STEP_BPS;
    // Grid price, rounded to the nearest cent (exact for SATUSD: its
    // P0_cents is a multiple of 10,000; SATEUR rounds, see terms.rs).
    let price_cents = ((terms.p0_cents as u128 * price_bps as u128 + 5_000) / 10_000) as u64;
    let (user_sats, hp_sats) = settle_sats(terms, price_cents);
    Some(CetPayout {
        step,
        price_bps,
        price_cents,
        user_sats,
        hp_sats,
    })
}

/// All 301 CET payouts, in grid order.
pub fn all_cets(terms: &VaultTerms) -> Vec<CetPayout> {
    (0..CET_COUNT as u32)
        .filter_map(|step| cet_payout(terms, step))
        .collect()
}

/// The CET that settles a price: the nearest grid step, or `None` when
/// the price is outside `[0.5x, 2.0x]` of `P0` (no CET exists outside
/// the range; an attestation there is rejected).
pub fn cet_for_price(terms: &VaultTerms, p1_cents: u64) -> Option<CetPayout> {
    // Reject prices strictly outside the grid's own end prices: the
    // floor CET sits at exactly 0.5x and the cap CET at exactly 2.0x,
    // so a price one cent below the floor (or above the cap) has no CET
    // even though it rounds to the boundary step in bps.
    let floor = cet_payout(terms, 0).expect("step 0 exists").price_cents;
    let cap = cet_payout(terms, CET_COUNT as u32 - 1)
        .expect("last step exists")
        .price_cents;
    if p1_cents < floor || p1_cents > cap {
        return None;
    }
    // Nearest step in bps, rounded: bps = round(P1 / P0 * 10000).
    let bps = (p1_cents as u128 * 10_000 + terms.p0_cents as u128 / 2) / terms.p0_cents as u128;
    // Nearest 50-bps grid step (ties round up; either neighbour is
    // within half a step of the price — see the test below).
    let step = ((bps as u32 - RANGE_MIN_BPS) + CET_STEP_BPS / 2) / CET_STEP_BPS;
    cet_payout(terms, step)
}

/// The HP top-up for a manual roll at price `p1_cents` (PHASE1_PLAN.md
/// WP6): the new vault needs `M / P1` BTC per side; the HP keeps its
/// share of the old vault, so it tops up `new_side - hp_share`.
///
/// The new side is the new vault's collateral, `floor(M * 1e8 / P1)`
/// — the same floor `VaultTerms::new` applies — not the user's CET
/// share, which rounds half-up. The two differ by 1 sat on the WP6
/// roll (user share 171,429, new collateral 171,428), and using the
/// share here would fund the new vault 1 sat over its terms. The
/// user's 1-sat excess is real money back to the user (or fee fodder
/// in the roll transaction, where it is below dust as change).
///
/// Returns 0 when the HP's kept share already covers the new side —
/// that is a roll at a price where the user lost value, where the HP
/// withdraws the excess instead of topping up. The WP6 roll is at
/// −30%, where the top-up is positive (102,857 sats on the prototype
/// SATEUR vault, exactly the `simulate.py` float 0.00102857 BTC).
pub fn roll_top_up_sats(terms: &VaultTerms, p1_cents: u64) -> u64 {
    let (_, hp_sats) = settle_sats(terms, p1_cents);
    let new_side =
        (terms.mint_cents as u128 * crate::terms::SATS_PER_BTC as u128 / p1_cents as u128) as u64;
    new_side.saturating_sub(hp_sats)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::terms::tests::{sateur_prototype, satusd_prototype};

    /// The section 3.3 settlement rows, as integer satoshis, computed
    /// from `simulate.py` floats and checked to be within 1 satoshi:
    /// (P1 in cents, user_sats, hp_sats).
    ///
    /// SATUSD P1s are exact (BTC/USD 90,000). SATEUR P1s are the
    /// nearest integer cent to the exact design price (BTC/EUR
    /// 90,000/1.08 = 83,333.333...): +10% is 91,666.6667 -> 9,166,667;
    /// −50% is 41,666.6667 -> 4,166,667; +100% is 166,666.6667 ->
    /// 16,666,667.
    const SATUSD_ROWS: [(u64, u64, u64); 4] = [
        (8_100_000, 123_457, 98_765),  // -10% -> 0.123457 / 0.098765 BTC
        (9_900_000, 101_010, 121_212), // +10% -> 0.101010 / 0.121212 BTC
        (4_500_000, 222_222, 0),       // -50% floor -> 0.222222 / 0.000000
        (18_000_000, 55_556, 166_666), // +100% cap -> 0.055556 / 0.166667
    ];
    const SATEUR_ROWS: [(u64, u64, u64); 4] = [
        (7_500_000, 133_333, 106_667), // -10% -> 0.133333 / 0.106667 BTC
        (9_166_667, 109_091, 130_909), // +10% -> 0.109091 / 0.130909 BTC
        (4_166_667, 240_000, 0),       // -50% floor -> 0.240000 / 0.000000
        (16_666_667, 60_000, 180_000), // +100% cap -> 0.060000 / 0.180000
    ];

    /// Float reference from `simulate.py`: `settle()` at the exact
    /// design price (not the integer-cent price), in satoshis.
    fn float_user_sats(p0_float: f64, move_frac: f64) -> f64 {
        100.0 / (p0_float * (1.0 + move_frac)) * 1e8
    }

    #[test]
    fn section_3_3_rows_reproduce_within_one_satoshi() {
        for (terms, rows, p0_float) in [
            (satusd_prototype(), SATUSD_ROWS, 90_000.0f64),
            (sateur_prototype(), SATEUR_ROWS, 90_000.0f64 / 1.08),
        ] {
            for (i, (p1, user, hp)) in rows.iter().enumerate() {
                let move_frac = [-0.10, 0.10, -0.50, 1.00][i];
                let (u, h) = settle_sats(&terms, *p1);
                assert_eq!((u, h), (*user, *hp), "P1 = {p1}");
                // Cross-check against the float reference: |int - float| < 1 sat.
                let float_user = float_user_sats(p0_float, move_frac);
                let float_hp = 2.0 * 100.0 / p0_float * 1e8 - float_user;
                assert!(
                    (u as f64 - float_user).abs() < 1.0,
                    "user diff at P1={p1}: {} vs {float_user}",
                    u as f64 - float_user
                );
                assert!(
                    (h as f64 - float_hp).abs() < 1.0,
                    "hp diff at P1={p1}: {} vs {float_hp}",
                    h as f64 - float_hp
                );
            }
        }
    }

    #[test]
    fn section_3_3_rows_match_their_btc_display() {
        // The integer values above, shown as BTC to 8 decimal places
        // (the prototype mints are US$ 100 / EUR 100, so the user share
        // is ~0.001–0.002 BTC, not the ~0.1 BTC of the canonical
        // EUR 10,000 vault in WHITEPAPER.md section 3.3).
        let cases = [
            (
                satusd_prototype(),
                SATUSD_ROWS,
                ["0.00123457", "0.00101010", "0.00222222", "0.00055556"],
            ),
            (
                sateur_prototype(),
                SATEUR_ROWS,
                ["0.00133333", "0.00109091", "0.00240000", "0.00060000"],
            ),
        ];
        for (terms, rows, displays) in cases {
            for ((p1, _, _), display) in rows.iter().zip(displays) {
                let (u, _) = settle_sats(&terms, *p1);
                assert_eq!(format!("{:.8}", u as f64 / 1e8), display, "P1 = {p1}");
            }
        }
    }

    #[test]
    fn manual_roll_top_up_matches_the_plan() {
        // WP6 roll at -30%: SATEUR P1 = 58,333.33 EUR -> 5,833,333 cents.
        // User 171,429 sats (0.00171429 BTC), HP 68,571 (0.00068571 BTC).
        // The new vault's collateral is floor(M / P1) = 171,428, one sat
        // under the user's round-half-up share, so the HP tops up
        // 171,428 - 68,571 = 102,857 sats — exactly the simulate.py
        // float 0.00102857 BTC and the Python lifecycle figure. (This
        // crate previously returned 102,858 by using the user share as
        // the new side, funding the new vault 1 sat over its terms.)
        let t = sateur_prototype();
        let (u, h) = settle_sats(&t, 5_833_333);
        assert_eq!((u, h), (171_429, 68_571));
        assert_eq!(roll_top_up_sats(&t, 5_833_333), 102_857);
        // The top-up plus the HP share lands exactly on the collateral
        // a fresh vault at P1 would demand; the user share exceeds it
        // by the 1-sat rounding excess.
        let reopened = VaultTerms::new(
            t.user_pubkey,
            t.hp_pubkey,
            t.currency,
            5_833_333,
            t.mint_cents,
            t.created_at + crate::terms::MATURITY_SECONDS,
        )
        .expect("reopened terms valid");
        assert_eq!(reopened.collateral_sats, 171_428);
        assert_eq!(
            h + roll_top_up_sats(&t, 5_833_333),
            reopened.collateral_sats
        );
        assert_eq!(u - reopened.collateral_sats, 1);
        let float_top_up = 100.0 / (90_000.0 / 1.08 * 0.70) * 1e8
            - (240_000.0 - 100.0 / (90_000.0 / 1.08 * 0.70) * 1e8);
        assert!(
            (102_857f64 - float_top_up).abs() < 1.0,
            "top-up diff: {} vs {float_top_up}",
            102_857f64 - float_top_up
        );
        // Same roll on SATUSD: P1 = 63,000 USD -> 6,300,000 cents;
        // user 158,730, HP 63,492, top-up 95,238 sats (0.00095238 BTC).
        let t = satusd_prototype();
        assert_eq!(settle_sats(&t, 6_300_000), (158_730, 63_492));
        assert_eq!(roll_top_up_sats(&t, 6_300_000), 95_238);
        // A roll at +30% needs no top-up: the HP's kept share already
        // covers the new side (it withdraws the excess instead).
        assert_eq!(roll_top_up_sats(&t, 11_700_000), 0);
    }

    #[test]
    fn all_301_cets_conserve_and_monotone_for_both_vaults() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let cets = all_cets(&terms);
            assert_eq!(cets.len(), CET_COUNT);
            let mut prev_user = u64::MAX;
            for c in &cets {
                assert_eq!(c.user_sats + c.hp_sats, terms.total_sats());
                // Higher price -> user gets less (M / P falls).
                assert!(c.user_sats <= prev_user, "step {}", c.step);
                prev_user = c.user_sats;
            }
            // Floor step: the user takes everything, the HP nothing.
            assert_eq!(cets[0].price_bps, 5_000);
            assert_eq!(
                (cets[0].user_sats, cets[0].hp_sats),
                (terms.total_sats(), 0)
            );
            // Cap step: user M / 2P0, HP the rest.
            assert_eq!(cets[300].price_bps, 20_000);
            // Peg step (10000 bps, P1 = P0): each side takes its own collateral.
            assert_eq!(cets[100].price_bps, 10_000);
            assert_eq!(
                (cets[100].user_sats, cets[100].hp_sats),
                (terms.collateral_sats, terms.collateral_sats)
            );
        }
        // Exact cap values (differ per vault).
        let usd = all_cets(&satusd_prototype());
        assert_eq!((usd[300].user_sats, usd[300].hp_sats), (55_556, 166_666));
        let eur = all_cets(&sateur_prototype());
        assert_eq!((eur[300].user_sats, eur[300].hp_sats), (60_000, 180_000));
    }

    #[test]
    fn no_cet_exists_outside_the_range() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            assert!(cet_payout(&terms, 301).is_none());
            assert!(cet_payout(&terms, u32::MAX).is_none());
            let floor = cet_payout(&terms, 0).expect("step 0 exists").price_cents;
            let cap = cet_payout(&terms, 300)
                .expect("step 300 exists")
                .price_cents;
            assert!(cet_for_price(&terms, floor - 1).is_none());
            assert!(cet_for_price(&terms, cap + 1).is_none());
            assert!(cet_for_price(&terms, floor).is_some());
            assert!(cet_for_price(&terms, cap).is_some());
        }
    }

    #[test]
    fn nearest_cet_is_within_half_a_step_of_the_price() {
        // The bound is price-relative: half a step is 25 bps of P0, i.e.
        // 0.25% * P0/P1 of the settlement price — 0.25% at the peg,
        // 0.50% at the floor. That reproduces the whitepaper section 5.5
        // worst case (0.50% at the floor step) from the Rust side.
        for terms in [satusd_prototype(), sateur_prototype()] {
            let floor = cet_payout(&terms, 0).expect("step 0 exists").price_cents;
            let cap = cet_payout(&terms, 300)
                .expect("step 300 exists")
                .price_cents;
            let mut p1 = floor;
            while p1 <= cap {
                let cet = cet_for_price(&terms, p1).expect("in range");
                let err = (cet.price_cents as i128 - p1 as i128).abs() as f64 / p1 as f64;
                let bound = 0.0025 * terms.p0_cents as f64 / p1 as f64 + 1e-9;
                assert!(err <= bound, "P1={p1}: grid error {err} > bound {bound}");
                p1 += 137_000; // odd stride so steps are hit off-grid
            }
        }
        // SATUSD $100,000 -> 111.11% of P0 -> nearest grid step 11100 bps (step 122).
        let cet = cet_for_price(&satusd_prototype(), 10_000_000).expect("in range");
        assert_eq!(cet.price_bps, 11_100);
        assert_eq!(cet.step, 122);
        // SATEUR EUR 92,500 -> 111.00% of P0 -> nearest grid step 11100 bps (step 122).
        let cet = cet_for_price(&sateur_prototype(), 9_250_000).expect("in range");
        assert_eq!(cet.price_bps, 11_100);
        assert_eq!(cet.step, 122);
    }
}
