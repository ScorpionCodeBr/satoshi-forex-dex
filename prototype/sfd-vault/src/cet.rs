//! CET payout grid (WHITEPAPER.md section 3.3, PHASE1_PLAN.md WP2 step 3
//! — math only).
//!
//! 303 pre-signed CETs in each leverage class: a 301-step price
//! grid (slice B10, `crate::terms::LeverageClass`) plus two
//! enumerated tail outcomes (steps 301/302, below) -- the same
//! counts on purpose, so every transaction shape, encoding, and
//! verifier in `crate::tx` carries both classes unchanged. Grid
//! step `i` runs 0..=300 in both:
//!
//! * **2x**: 0.5% steps across `[0.5x, 2.0x]` of `P0`, step `i` at
//!   `P0 * (5000 + 50*i) / 10000`, `price_bps = 5000 + 50*i`, the peg
//!   (`P0`) at step 100. This path is the original code, literal:
//!   grid prices, labels, and the double rounding in `cet_for_price`
//!   (price to bps, bps to step) are unchanged bit for bit, because
//!   pre-signed grids and cross-language vectors name these rows.
//! * **1.5x**: `price_i = round_half_up(P0 * (60 + i) / 180)` --
//!   step 0 at `P0 / 3`, the peg at step 120, step 300 at `2 * P0`,
//!   a step of `500/9` bps (about 55.6 bps, coarser than 2x: the
//!   same 301 CETs cover a wider range, so the worst grid error
//!   grows with the cushion). `price_bps` is the rounded integer
//!   label `round_half_up((60 + i) * 500 / 9)` (3,333 at the floor,
//!   10,000 exactly at the peg, 20,000 at the cap); it labels the
//!   row in messages and trigger checks, and no price is ever
//!   derived back from it -- prices come from the exact fraction.
//!
//! The payout at a step is the exact settlement split at that grid
//! price: user `M / P_i` BTC, HP the rest of the class total (`2C`
//! or `3C`), in integer satoshis. Rounding is round-half-up on the
//! user's share, clamped to `[0, total]`; the HP takes the
//! remainder, so `user + hp == total` holds for every CET by
//! construction. At each floor the user row is the whole total and
//! the HP row 0; at each peg each side takes its own collateral, up
//! to the sub-satoshi floor in `C` itself (exact on both prototype
//! vaults).
//!
//! Tails. The grid alone left a cliff at both ends: one cent
//! outside the band no CET existed, so the only exit was the
//! refund (each side's own collateral) -- at 2x the user went from
//! the whole total at -50% to half of it at -50.1%, a windfall to
//! the HP exactly when the hedge mattered most, and mirrored
//! above the cap. The oracle event here is an enumerated-outcome
//! DLC (one outcome message and adaptor point per row, one secret
//! revealed), so the fix is two more announced outcomes, no new
//! cryptography and no digit decomposition: step 301, "price
//! strictly below the step-0 price", paying the floor split (the
//! whole total to the user, HP 0), and step 302, "price strictly
//! above the step-300 price", paying the cap split. Their
//! `price_bps` are sentinels, not prices (0 = unbounded below,
//! `u32::MAX` = unbounded above), and their `price_cents` carry
//! the boundary price only -- the attestation says which side of
//! the boundary the price fell on, never what it was, which is
//! why a roll from a tail is refused by name in `crate::tx` (a
//! successor cannot be priced at a boundary the market already
//! crossed). Honest economics: the tails remove the cliff and
//! the refund windfall, they do not create collateral -- below
//! the floor the whole total is still worth less than the mint,
//! and above the cap the user keeps the cap split, more BTC than
//! `M / P` at the actual price, so the HP's gain is capped at the
//! cap. The tail transactions are byte-identical to the floor/cap
//! CETs (same outputs); what differs is the outcome message
//! (step and sentinel label) and therefore the adaptor point, and
//! the per-step MuSig2 nonce seeds in `crate::tx` keep their
//! signatures' nonces distinct.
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

use crate::grid_v2::{grid_v2_ppm, grid_v2_price_bps};
use crate::terms::{GridVersion, LeverageClass, VaultTerms, RANGE_MIN_BPS};

/// Number of price-grid steps, the same in both classes:
/// `(20000 - 5000) / 50 + 1` at 2x, steps `60..=360` over 180 at
/// 1.5x. Grid steps are `0..=300`; the announcement descriptor's
/// `steps` field is this count (see `crate::oracle_set`).
pub const GRID_COUNT: usize = 301;
/// Enumerated tail outcomes beyond the grid: below the floor and
/// above the cap (the descriptor's `tail_outcomes`).
pub const TAIL_COUNT: usize = 2;
/// Pre-signed CETs per vault (and per oracle tier): the grid plus
/// both tails, 303. Every presign/verify/session/encoding length
/// derives from this, so a pre-tail 301-record encoding fails
/// closed by length instead of being read as a tailed one.
pub const CET_COUNT: usize = GRID_COUNT + TAIL_COUNT;
/// Tail step: price strictly below the step-0 (floor) price.
/// Pays the floor split; `price_bps` 0 is the unbounded-below
/// sentinel, not a price.
pub const TAIL_BELOW_FLOOR_STEP: u32 = 301;
/// Tail step: price strictly above the step-300 (cap) price.
/// Pays the cap split; `price_bps` `u32::MAX` is the
/// unbounded-above sentinel, not a price.
pub const TAIL_ABOVE_CAP_STEP: u32 = 302;

/// Whether `step` is one of the two tail outcomes (301/302), whose
/// rows name a boundary, never an attested price.
pub fn is_tail_step(step: u32) -> bool {
    step == TAIL_BELOW_FLOOR_STEP || step == TAIL_ABOVE_CAP_STEP
}
/// 2x grid step: 50 bps = 0.5%. The 1.5x step is `500/9` bps and has
/// no integer constant (see the module docs); anything that writes
/// this constant into a grid descriptor describes the 2x grid only.
pub const CET_STEP_BPS: u32 = 50;

/// `round_half_up(n / d)` for positive integers, ties up:
/// `(2n + d) / (2d)`. The one rounding the 1.5x grid, its bps
/// labels, and its price-to-step map share, so the three can never
/// drift into different tie rules.
fn round_half_up(n: u128, d: u128) -> u128 {
    (2 * n + d) / (2 * d)
}

/// The payout split of one CET, in satoshis.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CetPayout {
    /// Outcome step index: grid 0 (floor: 0.5x at 2x, `P0 / 3` at
    /// 1.5x) to 300 (cap, 2.0x in both), then the tails 301
    /// (below the floor) and 302 (above the cap).
    pub step: u32,
    /// Price at this step, in bps of `P0`: exact at 2x
    /// (5000..=20000), the rounded integer label at 1.5x
    /// (3333..=20000, exact at the peg and the cap). On the tails
    /// a sentinel, NOT a price: 0 at step 301 (unbounded below),
    /// `u32::MAX` at step 302 (unbounded above) -- never derive a
    /// price, a trigger, or successor terms from it.
    pub price_bps: u32,
    /// Settlement price at this step, cents of the vault currency
    /// per BTC. On the tails the boundary price (step 0's at 301,
    /// step 300's at 302), NOT an attested price: the actual price
    /// is strictly beyond it and unknown to the CET.
    pub price_cents: u64,
    /// User's share, satoshis.
    pub user_sats: u64,
    /// Hedge provider's share, satoshis.
    /// `user_sats + hp_sats == total_sats()` (`2C` or `3C`).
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

/// The payout of CET `step`: grid 0..=300, then the tails 301
/// (below the floor: the whole total to the user, HP 0 -- the
/// floor split, stated explicitly rather than re-settled, so no
/// boundary rounding can leave the HP a satoshi the floor row
/// does not have) and 302 (above the cap: exactly the cap split).
/// Returns `None` at 303 and beyond.
pub fn cet_payout(terms: &VaultTerms, step: u32) -> Option<CetPayout> {
    if step == TAIL_BELOW_FLOOR_STEP {
        let floor = cet_payout(terms, 0)?;
        return Some(CetPayout {
            step,
            price_bps: 0,                   // sentinel: unbounded below, not a price
            price_cents: floor.price_cents, // the boundary, not the price
            user_sats: terms.total_sats(),
            hp_sats: 0,
        });
    }
    if step == TAIL_ABOVE_CAP_STEP {
        let cap = cet_payout(terms, GRID_COUNT as u32 - 1)?;
        return Some(CetPayout {
            step,
            price_bps: u32::MAX, // sentinel: unbounded above, not a price
            price_cents: cap.price_cents, // the boundary, not the price
            user_sats: cap.user_sats,
            hp_sats: cap.hp_sats,
        });
    }
    if step as usize >= GRID_COUNT {
        return None;
    }
    let (price_bps, price_cents) = match terms.grid_version {
        GridVersion::V2Geometric => (
            grid_v2_price_bps(terms.leverage_class, step),
            grid_v2_price_cents(terms, step),
        ),
        GridVersion::V1Linear => v1_price(terms, step),
    };
    let (user_sats, hp_sats) = settle_sats(terms, price_cents);
    Some(CetPayout {
        step,
        price_bps,
        price_cents,
        user_sats,
        hp_sats,
    })
}

/// The legacy linear row's (label, cents), literal: v1 vaults and
/// the v2 boundary cents both come from here, so the tails
/// continue the same edges in both versions.
fn v1_price(terms: &VaultTerms, step: u32) -> (u32, u64) {
    match terms.leverage_class {
        LeverageClass::TwoX => {
            let price_bps = RANGE_MIN_BPS + step * CET_STEP_BPS;
            // Grid price, rounded to the nearest cent (exact for
            // SATUSD: its P0_cents is a multiple of 10,000; SATEUR
            // rounds, see terms.rs). The original formula, literal.
            let price_cents =
                ((terms.p0_cents as u128 * price_bps as u128 + 5_000) / 10_000) as u64;
            (price_bps, price_cents)
        }
        LeverageClass::OnePointFiveX => {
            // Exact fraction, never the rounded label: step i sits at
            // P0 * (60 + i) / 180 (P0/3, P0 at i = 120, 2*P0 at
            // i = 300), round-half-up to the cent. The label is
            // round_half_up((60 + i) * 500 / 9) bps -- unique per
            // step (the step is 500/9 bps), exact at the peg, the
            // +-30% trigger steps (66 and 174) and the cap.
            let price_bps = round_half_up((60 + step) as u128 * 500, 9) as u32;
            let price_cents =
                round_half_up(terms.p0_cents as u128 * (60 + step) as u128, 180) as u64;
            (price_bps, price_cents)
        }
    }
}

/// One v2 step's cents: `round_half_up(P0 * ppm / 1e6)` from the
/// pinned table (`crate::grid_v2`), except the endpoints, which
/// are the v1 boundary cents exactly -- the 1.5x step-0 ppm
/// 333,333 is a label-grade rounding of a third and deriving the
/// floor cent from it would move the gap edge by cents at large
/// `P0`. The peg ppm is 1,000,000, so the peg cent is `P0`
/// exactly. Byte-identical to `lifecycle._grid_v2_price_cents`.
fn grid_v2_price_cents(terms: &VaultTerms, step: u32) -> u64 {
    if step == 0 || step as usize == GRID_COUNT - 1 {
        return v1_price(terms, step).1;
    }
    let ppm = grid_v2_ppm(terms.leverage_class)[step as usize] as u128;
    ((terms.p0_cents as u128 * ppm + 500_000) / 1_000_000) as u64
}

/// All 303 CET payouts, in step order: the 301 grid rows, then
/// the below-floor and above-cap tails. Position is the step, so
/// every presign/verify/session/encoding consumer carries the
/// tails by construction.
pub fn all_cets(terms: &VaultTerms) -> Vec<CetPayout> {
    (0..CET_COUNT as u32)
        .filter_map(|step| cet_payout(terms, step))
        .collect()
}

/// The CET that settles a price: the nearest grid step inside the
/// class range of `P0` (`[0.5x, 2.0x]` at 2x, `[P0 / 3, 2 * P0]`
/// at 1.5x), the below-floor tail (301) strictly below it and the
/// above-cap tail (302) strictly above it. Always `Some`: every
/// price now has an announced outcome, which is the point of the
/// tails. (The `Option` stays so callers keep one shape with
/// `cet_payout`; it is never `None` for valid terms.)
pub fn cet_for_price(terms: &VaultTerms, p1_cents: u64) -> Option<CetPayout> {
    // The boundary prices themselves are grid outcomes (steps
    // 0/300); one cent beyond either is the tail, even though it
    // would round to the boundary step -- the oracle attests the
    // strict comparison, so the map must make it too. The ends
    // come from the grid itself, so the 1.5x floor is the rounded
    // step-0 price (2,777,778 cents on SATEUR, not a bps label
    // converted back).
    let floor = cet_payout(terms, 0).expect("step 0 exists").price_cents;
    let cap = cet_payout(terms, GRID_COUNT as u32 - 1)
        .expect("last grid step exists")
        .price_cents;
    if p1_cents < floor {
        return cet_payout(terms, TAIL_BELOW_FLOOR_STEP);
    }
    if p1_cents > cap {
        return cet_payout(terms, TAIL_ABOVE_CAP_STEP);
    }
    if terms.grid_version == GridVersion::V2Geometric {
        // Exact midpoints of the pinned table's cents, never the
        // legacy double bps rounding: the step is the count of
        // consecutive-price sums strictly below 2 * p1, so a price
        // exactly on a midpoint takes the LOWER step,
        // deterministically, in both languages
        // (lifecycle.cet_for_price bisects the same sums).
        let doubled = 2 * p1_cents as u128;
        let mut step = 0u32;
        let mut previous = grid_v2_price_cents(terms, 0) as u128;
        for next in 1..GRID_COUNT as u32 {
            let price = grid_v2_price_cents(terms, next) as u128;
            if previous + price < doubled {
                step = next;
            } else {
                break;
            }
            previous = price;
        }
        return cet_payout(terms, step);
    }
    let step = match terms.leverage_class {
        LeverageClass::TwoX => {
            // The original double rounding, literal: nearest step in
            // bps, rounded: bps = round(P1 / P0 * 10000).
            let bps =
                (p1_cents as u128 * 10_000 + terms.p0_cents as u128 / 2) / terms.p0_cents as u128;
            // Nearest 50-bps grid step (ties round up; either
            // neighbour is within half a step of the price — see the
            // test below).
            ((bps as u32 - RANGE_MIN_BPS) + CET_STEP_BPS / 2) / CET_STEP_BPS
        }
        LeverageClass::OnePointFiveX => {
            // One rounding on the exact fraction, ties up: step i
            // sits at (60 + i) / 180 of P0, so the nearest step is
            // round_half_up(P1 * 180 / P0) - 60, clamped to the grid
            // (the clamp only absorbs the sub-cent rounding of the
            // grid's own end prices; the range check above already
            // refused anything outside them).
            let nearest =
                round_half_up(p1_cents as u128 * 180, terms.p0_cents as u128) as i128 - 60;
            nearest.clamp(0, GRID_COUNT as i128 - 1) as u32
        }
    };
    cet_payout(terms, step)
}

/// The HP top-up for a manual roll at price `p1_cents` (PHASE1_PLAN.md
/// WP6): the successor is the same class, so its HP side is the class
/// multiple of its new `C` (`C_new` at 2x, `2 * C_new` at 1.5x); the
/// HP keeps its share of the old vault, so it tops up
/// `new_hp_side - hp_share`.
///
/// `C_new` is the new vault's collateral, `floor(M * 1e8 / P1)`
/// — the same floor the terms constructor applies — not the user's
/// CET share, which rounds half-up. The two differ by 1 sat on the
/// WP6 roll (user share 171,429, new collateral 171,428), and using
/// the share here would fund the new vault 1 sat over its terms. The
/// user's 1-sat excess is real money back to the user (or fee fodder
/// in the roll transaction, where it is below dust as change).
///
/// Returns 0 when the HP's kept share already covers the new HP side
/// — that is a roll at a price where the user lost value, where the
/// HP withdraws the excess instead of topping up. The WP6 roll is at
/// −30%, where the top-up is positive (102,857 sats on the prototype
/// 2x SATEUR vault, exactly the `simulate.py` float 0.00102857 BTC;
/// 142,857 sats on the 1.5x SATUSD vault at the same move, where the
/// HP must reach `2 * C_new`).
pub fn roll_top_up_sats(terms: &VaultTerms, p1_cents: u64) -> u64 {
    let (_, hp_sats) = settle_sats(terms, p1_cents);
    let new_collateral =
        terms.mint_cents as u128 * crate::terms::SATS_PER_BTC as u128 / p1_cents as u128;
    let new_hp_side = new_collateral * terms.leverage_class.hp_multiple() as u128;
    // u128 until the end, clamped rather than truncated: a price so
    // low that the successor could not exist under the money cap is
    // refused by the successor's own terms, and this pure figure
    // must not wrap into a plausible top-up on the way there.
    new_hp_side
        .saturating_sub(hp_sats as u128)
        .min(u64::MAX as u128) as u64
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::terms::tests::{
        sateur_1_5x_prototype, sateur_prototype, satusd_1_5x_prototype, satusd_prototype,
    };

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
    fn all_303_cets_conserve_and_the_grid_is_monotone_for_both_vaults() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let cets = all_cets(&terms);
            assert_eq!(cets.len(), CET_COUNT);
            assert_eq!(CET_COUNT, 303);
            // Conservation on every row, tails included.
            for c in &cets {
                assert_eq!(
                    c.user_sats + c.hp_sats,
                    terms.total_sats(),
                    "step {}",
                    c.step
                );
            }
            // Monotonicity is a grid property: the tails repeat the
            // boundary splits out of price order by design.
            let mut prev_user = u64::MAX;
            for c in &cets[..GRID_COUNT] {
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
    fn no_cet_exists_beyond_the_tails() {
        for terms in [
            satusd_prototype(),
            sateur_prototype(),
            satusd_1_5x_prototype(),
            sateur_1_5x_prototype(),
        ] {
            assert!(cet_payout(&terms, 303).is_none());
            assert!(cet_payout(&terms, u32::MAX).is_none());
            assert!(is_tail_step(301) && is_tail_step(302));
            assert!(!is_tail_step(0) && !is_tail_step(300) && !is_tail_step(303));
            // Every price has an outcome now, the extremes included
            // (0 settles the below-floor tail without dividing by it).
            assert_eq!(cet_for_price(&terms, 0).expect("tail").step, 301);
            assert_eq!(cet_for_price(&terms, u64::MAX).expect("tail").step, 302);
        }
    }

    #[test]
    fn tail_boundaries_are_strict_in_both_classes_and_currencies() {
        // Floor-1 cent -> 301, floor -> 0, cap -> 300, cap+1 -> 302,
        // the ends read from each grid itself (the EUR ends are the
        // rounded grid prices, not labels converted back). The tail
        // rows carry the sentinels, the boundary price, and exactly
        // the boundary splits.
        for terms in [
            satusd_prototype(),
            sateur_prototype(),
            satusd_1_5x_prototype(),
            sateur_1_5x_prototype(),
        ] {
            let floor = cet_payout(&terms, 0).expect("step 0");
            let cap = cet_payout(&terms, 300).expect("step 300");
            let step = |p: u64| cet_for_price(&terms, p).expect("always an outcome").step;
            assert_eq!(step(floor.price_cents - 1), TAIL_BELOW_FLOOR_STEP);
            assert_eq!(step(floor.price_cents), 0);
            assert_eq!(step(cap.price_cents), 300);
            assert_eq!(step(cap.price_cents + 1), TAIL_ABOVE_CAP_STEP);

            let below = cet_payout(&terms, TAIL_BELOW_FLOOR_STEP).expect("tail 301");
            assert_eq!(below.price_bps, 0, "unbounded-below sentinel");
            assert_eq!(below.price_cents, floor.price_cents, "boundary only");
            assert_eq!(
                (below.user_sats, below.hp_sats),
                (terms.total_sats(), 0),
                "the floor split"
            );
            assert_eq!(
                (below.user_sats, below.hp_sats),
                (floor.user_sats, floor.hp_sats)
            );
            let above = cet_payout(&terms, TAIL_ABOVE_CAP_STEP).expect("tail 302");
            assert_eq!(above.price_bps, u32::MAX, "unbounded-above sentinel");
            assert_eq!(above.price_cents, cap.price_cents, "boundary only");
            assert_eq!(
                (above.user_sats, above.hp_sats),
                (cap.user_sats, cap.hp_sats),
                "exactly the cap split"
            );
            // Position is the step in the full set.
            let cets = all_cets(&terms);
            assert_eq!(cets[301], below);
            assert_eq!(cets[302], above);
            for (i, c) in cets.iter().enumerate() {
                assert_eq!(c.step, i as u32);
                assert_eq!(c.user_sats + c.hp_sats, terms.total_sats(), "step {i}");
            }
        }
        // Pinned EUR tail rows (2x floor 4,166,667 / cap 16,666,666;
        // 1.5x total 360,000, cap 60,000 / 300,000).
        let eur = sateur_prototype();
        let t = cet_payout(&eur, 301).expect("tail");
        assert_eq!(
            (t.price_bps, t.price_cents, t.user_sats, t.hp_sats),
            (0, 4_166_667, 240_000, 0)
        );
        let t = cet_payout(&eur, 302).expect("tail");
        assert_eq!(
            (t.price_bps, t.price_cents, t.user_sats, t.hp_sats),
            (u32::MAX, 16_666_666, 60_000, 180_000)
        );
        let eur = sateur_1_5x_prototype();
        let t = cet_payout(&eur, 301).expect("tail");
        assert_eq!(
            (t.price_cents, t.user_sats, t.hp_sats),
            (2_777_778, 360_000, 0)
        );
        let t = cet_payout(&eur, 302).expect("tail");
        assert_eq!(
            (t.price_cents, t.user_sats, t.hp_sats),
            (16_666_666, 60_000, 300_000)
        );
    }

    #[test]
    fn tails_remove_the_refund_cliff_with_the_prototype_numbers() {
        // USD prototype: P0 9,000,000 cents, mint 10,000, C 111,111.
        // Before the tails a price one cent outside the band had no
        // CET, so settlement fell to the refund -- each side's own
        // collateral -- however far the price had moved.
        let usd = satusd_prototype(); // 2x, total 222,222
                                      // -50.1% (4,491,000): step 301 pays the user the whole
                                      // 222,222, not the 111,111 refund. The old cliff was
                                      // 111,111 sats -- half the vault -- between -50.0% and one
                                      // cent below it; now the boundary is continuous in payout.
        let tail = cet_for_price(&usd, 4_491_000).expect("tail outcome");
        assert_eq!((tail.step, tail.user_sats, tail.hp_sats), (301, 222_222, 0));
        assert_eq!(
            usd.collateral_sats, 111_111,
            "what the refund would have paid"
        );
        assert_eq!(
            cet_for_price(&usd, 4_500_000).expect("floor").user_sats,
            222_222
        );
        assert_eq!(
            cet_for_price(&usd, 4_499_999).expect("tail").user_sats,
            222_222
        );
        // +100.1% (18,009,000): step 302 pays the cap split
        // 55,556 / 166,666, not the 111,111 / 111,111 refund that
        // handed the user back 55,555 sats the cap had moved.
        let tail = cet_for_price(&usd, 18_009_000).expect("tail outcome");
        assert_eq!(
            (tail.step, tail.user_sats, tail.hp_sats),
            (302, 55_556, 166_666)
        );
        assert_eq!(
            cet_for_price(&usd, 18_000_001).expect("tail").user_sats,
            55_556
        );
        // Far beyond the band the same rows settle: -90% and +900%
        // are the same announced outcomes, not a refund. Honest
        // limit, in numbers: at -90% the whole 222,222 sats are
        // worth 1,999 cents (floored) of the 10,000-cent mint -- the tail
        // removes the cliff, it does not create collateral.
        assert_eq!(cet_for_price(&usd, 900_000).expect("tail").step, 301);
        assert_eq!(cet_for_price(&usd, 90_000_000).expect("tail").step, 302);
        assert_eq!(222_222u128 * 900_000 / 100_000_000, 1_999);

        let usd = satusd_1_5x_prototype(); // 1.5x, total 333,333, HP 222,222
                                           // -70% (2,700,000, below the P0/3 floor): 301, user the
                                           // whole 333,333 against the 111,111 refund.
        let tail = cet_for_price(&usd, 2_700_000).expect("tail outcome");
        assert_eq!((tail.step, tail.user_sats, tail.hp_sats), (301, 333_333, 0));
        // Above the cap: 302, the 1.5x cap split 55,556 / 277,777.
        let tail = cet_for_price(&usd, 18_009_000).expect("tail outcome");
        assert_eq!(
            (tail.step, tail.user_sats, tail.hp_sats),
            (302, 55_556, 277_777)
        );
        assert_eq!(usd.hp_collateral_sats(), 222_222, "the HP refund side");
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

    #[test]
    fn one_point_five_x_shared_vectors_are_pinned() {
        // The B10 shared vectors, pinned identically by the Python
        // front: (step, price_bps label, price_cents, user, HP).
        // USD P0 = 9,000,000, M = 10,000: C = 111,111, HP = 222,222,
        // total = 333,333.
        let usd = satusd_1_5x_prototype();
        for (step, bps, price, user, hp) in [
            (0, 3_333, 3_000_000, 333_333, 0),
            (1, 3_389, 3_050_000, 327_869, 5_464),
            (60, 6_667, 6_000_000, 166_667, 166_666),
            (120, 10_000, 9_000_000, 111_111, 222_222),
            (180, 13_333, 12_000_000, 83_333, 250_000),
            (300, 20_000, 18_000_000, 55_556, 277_777),
        ] {
            let c = cet_payout(&usd, step).expect("step exists");
            assert_eq!(
                (c.step, c.price_bps, c.price_cents, c.user_sats, c.hp_sats),
                (step, bps, price, user, hp),
                "USD 1.5x step {step}"
            );
        }
        // EUR P0 = 8,333,333, M = 10,000: C = 120,000, total = 360,000.
        // The floor price is round_half_up(8,333,333 / 3) = 2,777,778,
        // not the 3,333-bps label converted back (2,777,500).
        let eur = sateur_1_5x_prototype();
        for (step, bps, price, user, hp) in [
            (0, 3_333, 2_777_778, 360_000, 0),
            (120, 10_000, 8_333_333, 120_000, 240_000),
            (300, 20_000, 16_666_666, 60_000, 300_000),
        ] {
            let c = cet_payout(&eur, step).expect("step exists");
            assert_eq!(
                (c.step, c.price_bps, c.price_cents, c.user_sats, c.hp_sats),
                (step, bps, price, user, hp),
                "EUR 1.5x step {step}"
            );
        }
        // The +-30% roll triggers land on exact labels in this class
        // too (steps 66 and 174), so the trigger check in crate::tx
        // needs no class branch.
        assert_eq!(cet_payout(&usd, 66).expect("step").price_bps, 7_000);
        assert_eq!(cet_payout(&usd, 174).expect("step").price_bps, 13_000);
        assert_eq!(cet_payout(&usd, 67).expect("step").price_bps, 7_056);
        assert_eq!(cet_payout(&usd, 173).expect("step").price_bps, 12_944);
    }

    #[test]
    fn all_303_cets_conserve_and_the_grid_is_monotone_in_both_classes() {
        for terms in [
            satusd_prototype(),
            sateur_prototype(),
            satusd_1_5x_prototype(),
            sateur_1_5x_prototype(),
        ] {
            let cets = all_cets(&terms);
            assert_eq!(cets.len(), CET_COUNT, "{:?}", terms.leverage_class);
            for c in &cets {
                assert_eq!(
                    c.user_sats + c.hp_sats,
                    terms.total_sats(),
                    "step {}",
                    c.step
                );
            }
            // Monotone prices, labels and payouts, and the price
            // round trip, are grid properties: the tails repeat the
            // boundary rows under sentinel labels by design.
            let mut prev_user = u64::MAX;
            let mut prev_price = 0u64;
            let mut prev_bps = 0u32;
            for c in &cets[..GRID_COUNT] {
                assert!(c.user_sats <= prev_user, "step {}", c.step);
                // Prices and labels strictly rise: no two steps share
                // a label, so an outcome message naming step and
                // label can never name two rows.
                assert!(c.price_cents > prev_price, "step {}", c.step);
                assert!(c.price_bps > prev_bps, "step {}", c.step);
                // Every grid price maps back to its own step.
                assert_eq!(
                    cet_for_price(&terms, c.price_cents)
                        .expect("grid price")
                        .step,
                    c.step,
                    "round trip step {}",
                    c.step
                );
                prev_user = c.user_sats;
                prev_price = c.price_cents;
                prev_bps = c.price_bps;
            }
            // Floor: the user takes the whole class total, HP 0.
            assert_eq!(
                (cets[0].user_sats, cets[0].hp_sats),
                (terms.total_sats(), 0)
            );
            // Cap is 2.0x in both classes, label exact.
            assert_eq!(cets[300].price_bps, 20_000);
            assert_eq!(cets[300].price_cents, 2 * terms.p0_cents);
            // Peg: each side takes its own collateral exactly on the
            // prototypes, at the class peg step.
            let peg = match terms.leverage_class {
                LeverageClass::TwoX => 100,
                LeverageClass::OnePointFiveX => 120,
            };
            assert_eq!(cets[peg].price_bps, 10_000);
            assert_eq!(cets[peg].price_cents, terms.p0_cents);
            assert_eq!(
                (cets[peg].user_sats, cets[peg].hp_sats),
                (terms.collateral_sats, terms.hp_collateral_sats())
            );
        }
    }

    #[test]
    fn one_point_five_x_price_boundaries_and_grid_error() {
        let usd = satusd_1_5x_prototype();
        // One cent below the P0/3 floor is the below-floor tail, the
        // floor itself and the 2*P0 cap are grid steps, one cent
        // above the cap is the above-cap tail.
        assert_eq!(cet_for_price(&usd, 2_999_999).expect("tail").step, 301);
        assert_eq!(cet_for_price(&usd, 3_000_000).expect("floor").step, 0);
        assert_eq!(cet_for_price(&usd, 18_000_000).expect("cap").step, 300);
        assert_eq!(cet_for_price(&usd, 18_000_001).expect("tail").step, 302);
        // A price between the 1.5x floor and the old 2x floor -- the
        // below-floor tail at 2x -- settles on the 1.5x grid itself:
        // 4,000,000 cents is step 20 exactly, and the 2x floor price
        // itself (4,500,000) is step 30, deep inside the grid
        // instead of its edge.
        assert_eq!(
            cet_for_price(&satusd_prototype(), 4_000_000)
                .expect("2x tail")
                .step,
            301
        );
        assert_eq!(cet_for_price(&usd, 4_000_000).expect("in range").step, 20);
        assert_eq!(cet_for_price(&usd, 4_500_000).expect("in range").step, 30);
        // Ties round up, once, on the exact fraction: the midpoint
        // of steps 0 and 1 is 3,025,000.
        assert_eq!(cet_for_price(&usd, 3_024_999).expect("in range").step, 0);
        assert_eq!(cet_for_price(&usd, 3_025_000).expect("in range").step, 1);
        // EUR ends come from the grid's own rounded prices.
        let eur = sateur_1_5x_prototype();
        assert_eq!(cet_for_price(&eur, 2_777_777).expect("tail").step, 301);
        assert_eq!(cet_for_price(&eur, 2_777_778).expect("floor").step, 0);
        assert_eq!(cet_for_price(&eur, 16_666_666).expect("cap").step, 300);
        assert_eq!(cet_for_price(&eur, 16_666_667).expect("tail").step, 302);

        // Grid error, honestly larger than 2x: half a step is P0/360,
        // i.e. about 0.28% of P0 -- 0.28% at the peg and 0.83% of the
        // price at the floor, against 0.25%/0.50% at 2x. The cushion
        // is bought with grid coarseness as well as HP capital.
        for terms in [usd, eur] {
            let floor = cet_payout(&terms, 0).expect("step 0").price_cents;
            let cap = cet_payout(&terms, 300).expect("step 300").price_cents;
            let mut p1 = floor;
            while p1 <= cap {
                let cet = cet_for_price(&terms, p1).expect("in range");
                let err = (cet.price_cents as i128 - p1 as i128).abs() as f64;
                let bound = terms.p0_cents as f64 / 360.0 + 1.0; // +1 cent of grid rounding
                assert!(err <= bound, "P1={p1}: grid error {err} > bound {bound}");
                p1 += 137_000;
            }
        }
    }

    #[test]
    fn two_x_grid_and_double_rounding_are_unchanged() {
        // Bit-for-bit 2x regression pins beside the section 3.3 rows
        // above: end and peg rows of both vaults, and the legacy
        // double rounding in cet_for_price. 4,522,050 cents sits
        // BELOW the exact midpoint of USD steps 0 and 1 (4,522,500),
        // so one exact rounding would settle step 0 -- but the
        // original price-to-bps-then-step rounding settles step 1,
        // and pre-signed 2x grids were named under that rule. This
        // test exists so "fixing" it fails loudly instead.
        let usd = satusd_prototype();
        for (step, bps, price, user, hp) in [
            (0, 5_000, 4_500_000, 222_222, 0),
            (1, 5_050, 4_545_000, 220_022, 2_200),
            (100, 10_000, 9_000_000, 111_111, 111_111),
            (300, 20_000, 18_000_000, 55_556, 166_666),
        ] {
            let c = cet_payout(&usd, step).expect("step exists");
            assert_eq!(
                (c.step, c.price_bps, c.price_cents, c.user_sats, c.hp_sats),
                (step, bps, price, user, hp),
                "USD 2x step {step}"
            );
        }
        assert_eq!(cet_for_price(&usd, 4_522_050).expect("in range").step, 1);
        let eur = sateur_prototype();
        assert_eq!(cet_payout(&eur, 0).expect("step").price_cents, 4_166_667);
        assert_eq!(cet_for_price(&eur, 4_187_084).expect("in range").step, 1);
    }

    #[test]
    fn one_point_five_x_roll_top_up_reaches_two_times_the_new_collateral() {
        // USD 1.5x at -30% (6,300,000 cents, grid step 66): user
        // 158,730, HP keeps 174,603 of 333,333. The successor's C is
        // floor(M / P1) = 158,730 and its HP side is 2C = 317,460, so
        // the top-up is 142,857 -- not the 2x figure for the same
        // move, and not C_new minus the kept share (which would be
        // negative and silently read as "no top-up").
        let t = satusd_1_5x_prototype();
        assert_eq!(settle_sats(&t, 6_300_000), (158_730, 174_603));
        assert_eq!(roll_top_up_sats(&t, 6_300_000), 142_857);
        let reopened = VaultTerms::new_with_leverage_class(
            t.user_pubkey,
            t.hp_pubkey,
            t.currency,
            6_300_000,
            t.mint_cents,
            t.created_at + crate::terms::MATURITY_SECONDS,
            LeverageClass::OnePointFiveX,
        )
        .expect("reopened 1.5x terms valid");
        assert_eq!(reopened.collateral_sats, 158_730);
        assert_eq!(reopened.hp_collateral_sats(), 317_460);
        assert_eq!(174_603 + roll_top_up_sats(&t, 6_300_000), 317_460);
        // At +30% the kept share (247,863) already covers 2*C_new
        // (170,940): withdrawal shape, top-up 0.
        assert_eq!(settle_sats(&t, 11_700_000), (85_470, 247_863));
        assert_eq!(roll_top_up_sats(&t, 11_700_000), 0);
        // EUR 1.5x at its -30% grid price (5,833,333): user 171,429
        // (round-half-up), HP 188,571, C_new 171,428, 2*C_new
        // 342,856, top-up 154,285.
        let eur = sateur_1_5x_prototype();
        assert_eq!(settle_sats(&eur, 5_833_333), (171_429, 188_571));
        assert_eq!(roll_top_up_sats(&eur, 5_833_333), 154_285);
    }
    #[test]
    fn grid_v2_rows_ids_and_selector_match_the_python_vectors() {
        // DECISIONS 39 cross-language lock: the same six row hashes
        // and three vault ids prototype/tests/test_grid_v2.py
        // asserts (all 303 rows, "step:bps:cents:user:hp"
        // comma-joined), the exact-midpoint lower-step rule, tails
        // at the shared boundary cents, and a hand-edited version
        // refused by validate. Legacy v1 rows are in the table too,
        // so v2 landing cannot move a legacy satoshi unnoticed.
        use sha2::{Digest, Sha256};
        let v2 = |t: &VaultTerms| {
            VaultTerms::new_with_class_and_grid(
                t.user_pubkey, t.hp_pubkey, t.currency, t.p0_cents,
                t.mint_cents, t.created_at, t.leverage_class,
                GridVersion::V2Geometric,
            )
            .expect("v2 terms valid")
        };
        let usd = satusd_prototype();
        let usd15 = satusd_1_5x_prototype();
        let eur = sateur_prototype();
        let eur15 = sateur_1_5x_prototype();
        for (terms, want) in [
            (usd.clone(), "2e42a767f25e315497375a0a6ddfd3139dbe033fa7d5a94ce74beadf2a260637"),
            (usd15.clone(), "a666588e1f3612dfa20510135ab3754b3974b131eaaec599ed1c399dbb30dec7"),
            (v2(&usd), "1d3d57359829b83b3df0ceb2201884c26af37fa7d52815410750273a5ccdfc5e"),
            (v2(&usd15), "fbca3213fe1819da542321e38596daea139a9d12bae90616ddb4b5ddc1b6c0c7"),
            (v2(&eur), "24a392b94b3157bfc4850649c97b3e637657efa837bbf9da287a628839007b5b"),
            (v2(&eur15), "96a5de5444232d28c78aad657689c47d25c8b09cbf62337af0d1237c1817ffb8"),
        ] {
            let rows = all_cets(&terms);
            assert_eq!(rows.len(), 303);
            assert!(rows.iter().all(|c| c.user_sats + c.hp_sats == terms.total_sats()));
            let joined = rows.iter().map(|c| format!(
                "{}:{}:{}:{}:{}", c.step, c.price_bps, c.price_cents,
                c.user_sats, c.hp_sats)).collect::<Vec<_>>().join(",");
            let hash: String = Sha256::digest(joined.as_bytes())
                .iter().map(|b| format!("{b:02x}")).collect();
            assert_eq!(hash, want);
        }
        let hex = |id: [u8; 32]| id.iter().map(|b| format!("{b:02x}")).collect::<String>();
        assert_eq!(hex(v2(&usd).vault_id),
            "e1772c5771d20a7160e677db8ecafc8bb372753c32f587c2987c34c9abb3ece7");
        assert_eq!(hex(v2(&usd15).vault_id),
            "6100492e8db70016b3386e81e48d0684d4c2b3c04aca307683b79528f02b4e8b");
        assert_eq!(hex(v2(&eur15).vault_id),
            "03093fab305f98ac934c5c9d36c749c06439990bd67f39f472c3e9ddd6ea21d8");
        for (terms, midpoint) in [(v2(&usd), 4_510_422u64), (v2(&usd15), 3_008_985)] {
            assert_eq!(cet_for_price(&terms, midpoint).expect("in band").step, 0);
            assert_eq!(cet_for_price(&terms, midpoint + 1).expect("in band").step, 1);
            let floor = cet_payout(&terms, 0).expect("floor").price_cents;
            assert_eq!(cet_for_price(&terms, floor - 1).expect("tail").step, TAIL_BELOW_FLOOR_STEP);
            assert_eq!(cet_for_price(&terms, floor).expect("grid").step, 0);
            assert_eq!(cet_for_price(&terms, 2 * terms.p0_cents).expect("grid").step, 300);
            assert_eq!(cet_for_price(&terms, 2 * terms.p0_cents + 1).expect("tail").step, TAIL_ABOVE_CAP_STEP);
        }
        let mut edited = usd.clone();
        edited.grid_version = GridVersion::V2Geometric;
        assert!(edited.validate().is_err(), "v1 id re-read as v2 must refuse");
        assert_eq!(GridVersion::from_number(3), None);
    }
}
