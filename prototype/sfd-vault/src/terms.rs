//! Vault terms (WHITEPAPER.md section 3.3, PHASE1_PLAN.md WP2 step 1).
//!
//! One vault locks collateral `C` from the user and a class multiple
//! of `C` from the hedge provider (HP). The user mints `M` notional
//! (in cents of the vault currency) at entry price `P0` (in cents of
//! that currency per BTC), and `C = floor(M / P0 * 1e8)` satoshis is
//! always the user's side, in both leverage classes
//! (`LeverageClass`, DECISIONS.md section 21):
//!
//! * **2x** (the original class, and the `VaultTerms::new` default):
//!   the HP locks `C`, the total is `2C`, and the CET grid floors at
//!   `P0 / 2` (a 50% fall wipes out the HP side).
//! * **1.5x**: the HP locks `2C` (200% of the notional), the total is
//!   `3C`, and the grid floors at `P0 / 3` (a 66.7% fall). The 1.5x
//!   class carries MORE cushion than 2x, not less; the class name is
//!   not a collateral ratio to read backwards.
//!
//! At settlement price `P1` the user receives `M / P1` BTC and the HP
//! keeps the rest of the class total. `collateral_sats` keeps its
//! original name and value (`C`, the user's side) in both classes;
//! `hp_collateral_sats()` and `total_sats()` apply the class
//! multiple, and no caller may assume the HP side equals
//! `collateral_sats` without checking the class.
//!
//! All amounts are integers: prices and notional in cents of the vault
//! currency, collateral in satoshis. `C_sats = floor(M_cents / P0_cents
//! * 1e8)` per the plan.
//!
//! The prototype vaults (PHASE1_PLAN.md WP2) mint US$ 100 SATUSD and
//! EUR 100 SATEUR at the design rates of WHITEPAPER.md section 3.3
//! (BTC/USD 90,000, EUR/USD 1.08, BTC/EUR 83,333.33):
//!
//! | Vault  | P0 (cents/BTC) | Mint (cents) | C (sats) | 2x total | 1.5x total |
//! |--------|----------------|--------------|----------|----------|------------|
//! | SATUSD | 9,000,000      | 10,000       | 111,111  | 222,222  | 333,333    |
//! | SATEUR | 8,333,333      | 10,000       | 120,000  | 240,000  | 360,000    |
//!
//! Note on the SATEUR entry price: BTC/EUR 83,333.33 is the rounded
//! display of the exact design rate 90,000 / 1.08 = 83,333.333... The
//! integer P0 is 8,333,333 euro-cents, the nearest cent. The cross
//! implied by the two integer P0s is 9,000,000 / 8,333,333 =
//! 1.08000004, not exactly 1.08 — a 4e-8 rounding artefact of the
//! cent representation, far inside the 0.5% cross tolerance of WP6.
//! It is recorded here, not hidden.

use secp256k1::PublicKey;
use sha2::{Digest, Sha256};

/// One week, in seconds (PHASE1_PLAN.md WP6: roll at the trigger or at
/// 7 days, whichever comes first).
pub const MATURITY_SECONDS: u64 = 604_800;

/// Latest the refund locktime may sit after maturity: one more
/// vault cycle. The refund is the only exit when the oracle goes
/// silent, so a locktime years out would lock both collaterals
/// far past the timeout it exists for; the natural locktime is
/// maturity plus a grace day, well inside this ceiling.
pub const REFUND_LOCKTIME_MAX_DELAY_SECONDS: u64 = MATURITY_SECONDS;

/// Earliest the refund locktime may sit after maturity: one day,
/// the grace every driver already fixed (`REFUND_GRACE_SECONDS`
/// in the Python drivers), now the library floor too (C8
/// remainder 6, 2026-12-17). Why a day and not the normal tier's
/// 3,600 s: the window must cover the attestation itself (TWAP
/// close, threshold aggregation), the normal CETs' 3,600 s
/// priority delay, median-time-past lag (about an hour behind
/// wall clock in expectation, miner-pushable within consensus
/// bounds), fee congestion and a keeper that is offline for
/// hours and retries -- a refund final inside any of those lets
/// the losing party unwind at par instead of settling, which is
/// the whole attack the timelock exists to stop. Why not more:
/// a silent oracle then locks both collaterals longer for no
/// named threat, and the ceiling above already bounds it. The
/// cost is declared: oracle silence is detected at maturity but
/// the exit opens a day later, exactly as the drivers always
/// behaved; the library merely stops letting a counterparty
/// negotiate it away.
pub const REFUND_LOCKTIME_MIN_GRACE_SECONDS: u64 = 86_400;

/// Early-roll trigger: 3,000 bps = 30% (PHASE1_PLAN.md WP2/WP6).
pub const ROLL_TRIGGER_BPS: u32 = 3_000;

/// 2x DLC range: 5,000 bps (0.5x) to 20,000 bps (2.0x) of `P0`.
/// These are the 2x grid's exact end labels only. The 1.5x grid runs
/// from `P0 / 3` to `2 * P0` in steps of `500/9` bps, which no
/// integer bps constant states exactly, so there is deliberately no
/// 1.5x range-minimum constant to mistake for the floor (the rounded
/// step-0 label is 3,333 bps; see `crate::cet`). The 2.0x cap is
/// common to both classes.
pub const RANGE_MIN_BPS: u32 = 5_000;
pub const RANGE_MAX_BPS: u32 = 20_000;

/// Satoshis per BTC.
pub const SATS_PER_BTC: u64 = 100_000_000;

/// The 21M BTC money cap in satoshis: no vault total, in either
/// class, may exceed it.
pub const MONEY_CAP_SATS: u64 = 21_000_000 * SATS_PER_BTC;

/// Largest user-side collateral `C` in the 2x class: half the money
/// cap, so the vault total `2 * C` can never exceed the cap (or
/// overflow `u64` arithmetic downstream). The 1.5x ceiling is a
/// third of the cap (700,000,000,000,000 sats exactly, since the cap
/// divides by 3); `collateral_for` applies the class ceiling, and
/// this constant keeps its original 2x value for existing callers.
pub const MAX_COLLATERAL_SATS: u64 = MONEY_CAP_SATS / 2;

/// Which leverage class a vault belongs to (DECISIONS.md section
/// 21). The user's side is `C = floor(M / P0 * 1e8)` in both; the
/// class fixes the HP side, the total, and the CET grid floor. The
/// cap (`2 * P0`) and the CET count (301 grid steps plus the two
/// tails, `crate::cet`) are the same in both, which
/// is what preserves every transaction shape, encoding, and verifier
/// in `crate::tx` across classes.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum LeverageClass {
    /// HP locks `C`, total `2C`, grid `[P0 / 2, 2 * P0]` in 50-bps
    /// steps. The original class: its vault id hash, grid prices,
    /// bps labels, and price-to-step rounding are unchanged bit for
    /// bit from before the 1.5x class existed.
    #[default]
    TwoX,
    /// HP locks `2C` (200% of the notional), total `3C`, grid
    /// `[P0 / 3, 2 * P0]` in `500/9`-bps steps: more cushion than
    /// 2x (the HP side survives a 66.7% fall, not 50%), bought with
    /// twice the HP capital and a coarser grid step.
    OnePointFiveX,
}

impl LeverageClass {
    /// The HP side as a multiple of the user's `C`: 1 (2x) or 2 (1.5x).
    pub fn hp_multiple(self) -> u64 {
        match self {
            LeverageClass::TwoX => 1,
            LeverageClass::OnePointFiveX => 2,
        }
    }

    /// The vault total as a multiple of `C`: 2 (2x) or 3 (1.5x).
    pub fn total_multiple(self) -> u64 {
        1 + self.hp_multiple()
    }
}

/// Which per-vault CET grid a vault signed (DECISIONS.md section
/// 39). The cohort table is a different, already-geometric grid
/// and carries no version from this enum.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum GridVersion {
    /// The legacy linear grid, double bps rounding included:
    /// every pre-v2 vault id, row, label and price-to-step map,
    /// bit for bit. The default of every legacy constructor, so
    /// no existing caller drifts onto a grid it never named.
    #[default]
    V1Linear,
    /// The constant-ratio grid: the same 301 grid CETs plus tails,
    /// the same boundary cents and an exact peg, steps from the
    /// pinned ppm table (`crate::grid_v2`), selected on exact
    /// midpoints. An explicit choice through
    /// `new_with_class_and_grid`, bound in the vault id by tag
    /// byte `0x02` after the currency (and any `0x15` class) byte.
    V2Geometric,
}

impl GridVersion {
    /// 1 or 2, the Python `grid_version` integer.
    pub fn number(self) -> u8 {
        match self {
            GridVersion::V1Linear => 1,
            GridVersion::V2Geometric => 2,
        }
    }

    /// The version a stated number names, or `None`: an unknown
    /// version is refused by the caller, never guessed.
    pub fn from_number(number: u64) -> Option<Self> {
        match number {
            1 => Some(GridVersion::V1Linear),
            2 => Some(GridVersion::V2Geometric),
            _ => None,
        }
    }
}

/// The currency a vault is denominated in. P0 and the mint are in cents
/// of this currency; the collateral is always satoshis.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Currency {
    /// US dollar: P0 in US cents per BTC, mint in US cents.
    Usd,
    /// Euro: P0 in euro cents per BTC, mint in euro cents.
    Eur,
    /// Brazilian real (Phase 2 SATBRL, WHITEPAPER.md section 3.5):
    /// P0 in centavos per BTC, mint in centavos. Which price a
    /// transition binds to -- live spot median at mint, PTAX-derived
    /// fix at settlement/roll -- is the oracle leg's rule
    /// (prototype/oracle/brl_leg.py), not the terms'; the terms
    /// carry whichever P0 the mint bound to.
    Brl,
}

impl Currency {
    /// One byte identifying the currency in the vault id hash.
    fn tag(self) -> u8 {
        match self {
            Currency::Usd => 0x55, // 'U'
            Currency::Eur => 0x45, // 'E'
            Currency::Brl => 0x42, // 'B'
        }
    }
}

/// Vault terms: every field of the WHITEPAPER.md section 3.3 table.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VaultTerms {
    /// `sha256(user_pubkey || hp_pubkey || currency || P0 || M ||
    /// created_at)`, each integer big-endian u64, pubkeys 33-byte
    /// compressed -- the legacy 2x hash, unchanged. A 1.5x vault
    /// inserts one class tag byte (`0x15`) immediately after the
    /// currency byte; without it, the same parties, price, mint, and
    /// creation time in the two classes would name the same vault id
    /// while locking different totals on different grids.
    pub vault_id: [u8; 32],
    /// User public key, 33-byte compressed secp256k1.
    pub user_pubkey: [u8; 33],
    /// Hedge-provider public key, 33-byte compressed secp256k1.
    pub hp_pubkey: [u8; 33],
    /// Vault currency (USD for SATUSD, EUR for SATEUR, BRL for SATBRL).
    pub currency: Currency,
    /// Leverage class: fixes the HP side, the total, and the grid
    /// floor (see `LeverageClass`). A defining field, bound in the
    /// vault id for 1.5x by the `0x15` tag byte and for 2x by its
    /// absence, so `validate` refuses a hand-edited class.
    pub leverage_class: LeverageClass,
    /// Grid version: which CET grid these terms settle on (see
    /// `GridVersion`). A defining field, bound in the vault id for
    /// v2 by the `0x02` tag byte and for v1 by its absence, so
    /// `validate` refuses a hand-edited version -- a v1 setup can
    /// never be re-read as v2, or the reverse.
    pub grid_version: GridVersion,
    /// Entry price, cents of the vault currency per BTC (e.g. SATUSD
    /// $90,000 = 9,000,000; SATEUR 83,333.33 EUR = 8,333,333).
    pub p0_cents: u64,
    /// Notional minted, cents of the vault currency (e.g. $100 = 10,000).
    pub mint_cents: u64,
    /// The user's collateral `C`, satoshis: `floor(M / P0 * 1e8)`, the
    /// same value in both classes. The HP side is
    /// `hp_collateral_sats()` (`C` at 2x, `2C` at 1.5x) -- never read
    /// this field as "per side" without the class.
    pub collateral_sats: u64,
    /// Unix creation time, seconds.
    pub created_at: u64,
    /// Maturity: `created_at + 604800`.
    pub maturity: u64,
}

impl VaultTerms {
    /// The user's collateral `C` for a notional at an entry price:
    /// `floor(M / P0 * 1e8)`, refused when the class total would
    /// exceed the 21M BTC money cap instead of truncating into `u64`
    /// (a huge mint at a 1-cent price previously wrapped to a
    /// plausible collateral and every downstream amount followed the
    /// wrap). The 2x ceiling is `MAX_COLLATERAL_SATS`, unchanged; the
    /// 1.5x ceiling is a third of the cap, so `3C` never exceeds it.
    fn collateral_for(
        p0_cents: u64,
        mint_cents: u64,
        leverage_class: LeverageClass,
    ) -> Result<u64, &'static str> {
        let collateral = mint_cents as u128 * SATS_PER_BTC as u128 / p0_cents as u128;
        let ceiling = MONEY_CAP_SATS as u128 / leverage_class.total_multiple() as u128;
        if collateral > ceiling {
            return Err(match leverage_class {
                LeverageClass::TwoX => {
                    "collateral exceeds half the 21M BTC money cap; \
                     the vault total could never exist on chain"
                }
                LeverageClass::OnePointFiveX => {
                    "collateral exceeds a third of the 21M BTC money cap; \
                     the 1.5x vault total 3C could never exist on chain"
                }
            });
        }
        Ok(collateral as u64)
    }

    /// The vault id hash over the defining fields. 2x is the legacy
    /// hash byte for byte (existing vectors, announcements, and
    /// stored setups name vaults by it); 1.5x inserts the single
    /// class tag byte `0x15` immediately after the currency byte, so
    /// no 1.5x vault can collide with the 2x vault of the same
    /// parties, price, mint, and creation time. No other class byte
    /// exists: a future class needs its own tag, never a reuse.
    fn vault_id_for(
        user_pubkey: &[u8; 33],
        hp_pubkey: &[u8; 33],
        currency: Currency,
        leverage_class: LeverageClass,
        grid_version: GridVersion,
        p0_cents: u64,
        mint_cents: u64,
        created_at: u64,
    ) -> [u8; 32] {
        let mut hasher = Sha256::new();
        hasher.update(user_pubkey);
        hasher.update(hp_pubkey);
        hasher.update([currency.tag()]);
        if leverage_class == LeverageClass::OnePointFiveX {
            hasher.update([0x15]);
        }
        if grid_version == GridVersion::V2Geometric {
            // After any class byte; v1 has no byte (the legacy
            // hash), and 0x02 vs 0x15 keeps the only same-length
            // preimages (2x v2, 1.5x v1) distinct.
            hasher.update([0x02]);
        }
        hasher.update(p0_cents.to_be_bytes());
        hasher.update(mint_cents.to_be_bytes());
        hasher.update(created_at.to_be_bytes());
        hasher.finalize().into()
    }

    /// Build terms from the two parties' compressed pubkeys, the vault
    /// currency, entry price, notional, and creation time. Returns an
    /// error on a zero price or a zero notional; collateral of 0 sats is
    /// allowed (dust-sized mint) but the caller should reject it before
    /// funding. Both pubkeys must be real compressed secp256k1 points
    /// and must differ: a garbage 33-byte string has no MuSig2
    /// aggregate, and identical keys collapse the 2-of-2 into one
    /// party holding both shares, able to spend the vault alone.
    /// Collateral past half the money cap and a creation time whose
    /// maturity overflows are refused, never wrapped.
    ///
    /// This is the 2x constructor, signature and semantics unchanged:
    /// every existing caller keeps building the vault it always built.
    /// A 1.5x vault is an explicit choice through
    /// `new_with_leverage_class`, never a default that drifted.
    pub fn new(
        user_pubkey: [u8; 33],
        hp_pubkey: [u8; 33],
        currency: Currency,
        p0_cents: u64,
        mint_cents: u64,
        created_at: u64,
    ) -> Result<Self, &'static str> {
        Self::new_with_leverage_class(
            user_pubkey,
            hp_pubkey,
            currency,
            p0_cents,
            mint_cents,
            created_at,
            LeverageClass::TwoX,
        )
    }

    /// `new` in a stated leverage class. Every refusal of `new`
    /// applies, with the class collateral ceiling (a third of the
    /// money cap at 1.5x, so `3C` can exist on chain) and the class
    /// bound in the vault id (the `0x15` tag byte at 1.5x; 2x here is
    /// exactly `new`).
    #[allow(clippy::too_many_arguments)]
    pub fn new_with_leverage_class(
        user_pubkey: [u8; 33],
        hp_pubkey: [u8; 33],
        currency: Currency,
        p0_cents: u64,
        mint_cents: u64,
        created_at: u64,
        leverage_class: LeverageClass,
    ) -> Result<Self, &'static str> {
        Self::new_with_class_and_grid(
            user_pubkey,
            hp_pubkey,
            currency,
            p0_cents,
            mint_cents,
            created_at,
            leverage_class,
            GridVersion::V1Linear,
        )
    }

    /// `new` in a stated leverage class and grid version
    /// (DECISIONS.md section 39). Every refusal of `new` applies;
    /// the version changes no collateral, total, maturity or
    /// boundary cent -- only the interior grid rows, the selector
    /// and the vault id (`0x02` tag byte at v2). v1 here is exactly
    /// `new_with_leverage_class`.
    #[allow(clippy::too_many_arguments)]
    pub fn new_with_class_and_grid(
        user_pubkey: [u8; 33],
        hp_pubkey: [u8; 33],
        currency: Currency,
        p0_cents: u64,
        mint_cents: u64,
        created_at: u64,
        leverage_class: LeverageClass,
        grid_version: GridVersion,
    ) -> Result<Self, &'static str> {
        if p0_cents == 0 {
            return Err("entry price must be non-zero");
        }
        if mint_cents == 0 {
            return Err("notional must be non-zero");
        }
        if user_pubkey == hp_pubkey {
            return Err("user and HP pubkeys are identical; the 2-of-2 \
                        would collapse to one party");
        }
        if PublicKey::from_slice(&user_pubkey).is_err() {
            return Err("user pubkey is not a compressed secp256k1 point");
        }
        if PublicKey::from_slice(&hp_pubkey).is_err() {
            return Err("hp pubkey is not a compressed secp256k1 point");
        }
        let collateral_sats = Self::collateral_for(p0_cents, mint_cents, leverage_class)?;
        let maturity = created_at
            .checked_add(MATURITY_SECONDS)
            .ok_or("creation time plus one week overflows; no such maturity")?;
        Ok(Self {
            vault_id: Self::vault_id_for(
                &user_pubkey,
                &hp_pubkey,
                currency,
                leverage_class,
                grid_version,
                p0_cents,
                mint_cents,
                created_at,
            ),
            user_pubkey,
            hp_pubkey,
            currency,
            leverage_class,
            grid_version,
            p0_cents,
            mint_cents,
            collateral_sats,
            created_at,
            maturity,
        })
    }

    /// Re-derive every derived field from the defining fields and
    /// refuse any mismatch. The struct's fields are public (callers
    /// read them everywhere), so terms can arrive cloned-and-edited
    /// or deserialized from a counterparty: before this check, the
    /// same agreed economics with `collateral_sats` doubled passed
    /// every builder and receiving gate — the funding output, both
    /// funding shares, and the CET grid all followed the edited
    /// field, the user's settlement share `M / P1` stayed put, and
    /// the HP kept the invented excess. A hand-edited `vault_id`
    /// likewise passed, binding the oracle outcome message and the
    /// nonce-seed derivation to a vault the oracle never announced.
    /// Every builder, signer, and verifier in this crate calls this
    /// first (through its chokepoints); pure payout math in
    /// `crate::cet` assumes validated terms.
    pub fn validate(&self) -> Result<(), &'static str> {
        // Rebuilding through the constructor re-checks the defining
        // fields (non-zero price/notional, real distinct keys, the
        // class collateral ceiling and maturity bounds) and
        // re-derives the rest in one place, so the two paths can
        // never drift apart. The stated class is a defining field
        // of the rebuild: `C` and the maturity are the same in both
        // classes, so a hand-edited class is caught by the vault id
        // (the `0x15` tag byte present or absent) -- or, past a third
        // of the money cap, by the 1.5x ceiling before that.
        let rebuilt = Self::new_with_class_and_grid(
            self.user_pubkey,
            self.hp_pubkey,
            self.currency,
            self.p0_cents,
            self.mint_cents,
            self.created_at,
            self.leverage_class,
            self.grid_version,
        )?;
        if self.collateral_sats != rebuilt.collateral_sats {
            return Err("collateral_sats does not equal floor(mint / P0 * 1e8) \
                        for the stated notional and entry price");
        }
        if self.maturity != rebuilt.maturity {
            return Err("maturity does not equal created_at plus one week");
        }
        if self.vault_id != rebuilt.vault_id {
            return Err("vault_id does not hash from the stated parties, \
                        currency, leverage class, grid version, entry \
                        price, notional, \
                        and creation time");
        }
        Ok(())
    }

    /// The HP's collateral, satoshis: `C` at 2x, `2C` at 1.5x. This,
    /// not `collateral_sats`, is the HP funding share and the HP
    /// refund output before fees. Saturating for the same reason as
    /// `total_sats`.
    pub fn hp_collateral_sats(&self) -> u64 {
        self.collateral_sats
            .saturating_mul(self.leverage_class.hp_multiple())
    }

    /// Total BTC locked in the vault, satoshis: `2C` at 2x, `3C` at
    /// 1.5x. Saturating so unvalidated hand-built terms cannot panic
    /// here; validated terms never saturate (the class ceiling
    /// bounds `C` so the total fits the money cap).
    pub fn total_sats(&self) -> u64 {
        self.collateral_sats
            .saturating_mul(self.leverage_class.total_multiple())
    }

    /// The vault id as lowercase hex (for logs and the runbook).
    pub fn vault_id_hex(&self) -> String {
        self.vault_id.iter().map(|b| format!("{b:02x}")).collect()
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    // Fixed test keys: compressed pubkeys of secrets 1 and 2 (generator multiples).
    pub const USER_PK: [u8; 33] = [
        0x02, 0x79, 0xbe, 0x66, 0x7e, 0xf9, 0xdc, 0xbb, 0xac, 0x55, 0xa0, 0x62, 0x95, 0xce, 0x87,
        0x0b, 0x07, 0x02, 0x9b, 0xfc, 0xdb, 0x2d, 0xce, 0x28, 0xd9, 0x59, 0xf2, 0x81, 0x5b, 0x16,
        0xf8, 0x17, 0x98,
    ];
    pub const HP_PK: [u8; 33] = [
        0x02, 0xc6, 0x04, 0x7f, 0x94, 0x41, 0xed, 0x7d, 0x6d, 0x30, 0x45, 0x40, 0x6e, 0x95, 0xc0,
        0x7c, 0xd8, 0x5c, 0x77, 0x8e, 0x4b, 0x8c, 0xef, 0x3c, 0xa7, 0xab, 0xac, 0x09, 0xb9, 0x5c,
        0x70, 0x9e, 0xe5,
    ];

    /// Prototype SATUSD vault: US$ 100 at BTC/USD 90,000.
    pub fn satusd_prototype() -> VaultTerms {
        VaultTerms::new(
            USER_PK,
            HP_PK,
            Currency::Usd,
            9_000_000,
            10_000,
            1_700_000_000,
        )
        .expect("prototype SATUSD terms are valid")
    }

    /// Prototype SATEUR vault: EUR 100 at BTC/EUR 83,333.33
    /// (8,333,333 euro-cents per BTC, nearest cent).
    pub fn sateur_prototype() -> VaultTerms {
        VaultTerms::new(
            USER_PK,
            HP_PK,
            Currency::Eur,
            8_333_333,
            10_000,
            1_700_000_000,
        )
        .expect("prototype SATEUR terms are valid")
    }

    /// The SATUSD prototype numbers in the 1.5x class (slice B10):
    /// same parties, price, mint, and creation time as
    /// `satusd_prototype`, HP side `2C`, total `3C`, and a vault id
    /// that must differ from the 2x vault's.
    pub fn satusd_1_5x_prototype() -> VaultTerms {
        VaultTerms::new_with_leverage_class(
            USER_PK,
            HP_PK,
            Currency::Usd,
            9_000_000,
            10_000,
            1_700_000_000,
            LeverageClass::OnePointFiveX,
        )
        .expect("1.5x SATUSD terms are valid")
    }

    /// The SATEUR prototype numbers in the 1.5x class.
    pub fn sateur_1_5x_prototype() -> VaultTerms {
        VaultTerms::new_with_leverage_class(
            USER_PK,
            HP_PK,
            Currency::Eur,
            8_333_333,
            10_000,
            1_700_000_000,
            LeverageClass::OnePointFiveX,
        )
        .expect("1.5x SATEUR terms are valid")
    }

    /// Prototype SATBRL vault: R$ 10,000 at the section 3.5 live
    /// spot median R$ 513,000.00 (51,300,000 centavos; a mint binds
    /// to the live price, the PTAX fix R$ 511,200.00 binds
    /// settlement/roll -- brl_leg.py).
    pub fn satbrl_prototype() -> VaultTerms {
        VaultTerms::new(
            USER_PK,
            HP_PK,
            Currency::Brl,
            51_300_000,
            1_000_000,
            1_700_000_000,
        )
        .expect("prototype SATBRL terms are valid")
    }

    #[test]
    fn satusd_prototype_collateral_is_111111_sats_per_side() {
        let t = satusd_prototype();
        // floor(100 / 90,000 * 1e8) = floor(111,111.11) = 111,111.
        assert_eq!(t.collateral_sats, 111_111);
        assert_eq!(t.total_sats(), 222_222);
    }

    #[test]
    fn sateur_prototype_collateral_is_120000_sats_per_side() {
        let t = sateur_prototype();
        // floor(100 / 83,333.333... * 1e8) = floor(120,000.0048) = 120,000.
        assert_eq!(t.collateral_sats, 120_000);
        assert_eq!(t.total_sats(), 240_000);
    }

    #[test]
    fn satbrl_prototype_collateral_and_vault_id_match_python() {
        let t = satbrl_prototype();
        // floor(1,000,000 / 51,300,000 * 1e8) = floor(1,949,317.79)
        // = 1,949,317 sats per side, hand-computed.
        assert_eq!(t.collateral_sats, 1_949_317);
        assert_eq!(t.total_sats(), 3_898_634);
        assert_eq!(t.maturity, 1_700_000_000 + 604_800);
        t.validate().expect("honest SATBRL terms validate");
        // Cross-language pinned vector: Python
        // lifecycle.vault_id_hex(USER_PK, HP_PK, "BRL", 51_300_000,
        // 1_000_000, 1_700_000_000) and oracle/dlc.vault_id over
        // the same inputs both give this hex (tag byte 0x42 'B'
        // between the pubkeys and the big-endian u64 fields); the
        // same literal is pinned in
        // prototype/tests/test_lifecycle_brl.py.
        assert_eq!(
            t.vault_id_hex(),
            "fa601e61f604e028dbf18d47602d496d6088526733d73a2dc4d0348869e0040b"
        );
        // Same numbers, other currency: a different vault (the tag
        // byte is in the hash, so BRL terms can never collide with
        // USD/EUR terms at equal price/notional).
        let usd_same_numbers = VaultTerms::new(
            USER_PK,
            HP_PK,
            Currency::Usd,
            51_300_000,
            1_000_000,
            1_700_000_000,
        )
        .expect("valid terms");
        assert_ne!(t.vault_id, usd_same_numbers.vault_id);
        assert_eq!(Currency::Brl.tag(), 0x42);
    }

    #[test]
    fn party_keys_must_be_real_distinct_points() {
        // Identical keys collapse the 2-of-2 to one party.
        assert!(VaultTerms::new(USER_PK, USER_PK, Currency::Usd, 9_000_000, 10_000, 1).is_err());
        // Garbage bytes, a bad prefix, and x = 5 (x^3 + 7 is a
        // quadratic non-residue) are not curve points.
        let mut garbage = [0xffu8; 33];
        garbage[0] = 0x02;
        assert!(VaultTerms::new(garbage, HP_PK, Currency::Usd, 9_000_000, 10_000, 1).is_err());
        let mut bad_prefix = USER_PK;
        bad_prefix[0] = 0x04;
        assert!(VaultTerms::new(bad_prefix, HP_PK, Currency::Usd, 9_000_000, 10_000, 1).is_err());
        let mut non_residue = [0u8; 33];
        non_residue[0] = 0x02;
        non_residue[32] = 5;
        assert!(
            VaultTerms::new(USER_PK, non_residue, Currency::Usd, 9_000_000, 10_000, 1).is_err()
        );
        assert!(VaultTerms::new(USER_PK, HP_PK, Currency::Usd, 9_000_000, 10_000, 1).is_ok());
    }

    #[test]
    fn maturity_is_created_at_plus_one_week() {
        assert_eq!(satusd_prototype().maturity, 1_700_000_000 + 604_800);
        assert_eq!(sateur_prototype().maturity, 1_700_000_000 + 604_800);
    }

    #[test]
    fn vault_id_is_deterministic_and_sensitive_to_currency_and_parties() {
        let a = satusd_prototype();
        let b = satusd_prototype();
        assert_eq!(a.vault_id, b.vault_id);
        // Same numbers, other currency: a different vault.
        let c = sateur_prototype();
        assert_ne!(a.vault_id, c.vault_id);
        // A different entry price must give a different vault id.
        let d = VaultTerms::new(
            USER_PK,
            HP_PK,
            Currency::Usd,
            9_000_100,
            10_000,
            1_700_000_000,
        )
        .expect("valid terms");
        assert_ne!(a.vault_id, d.vault_id);
        // Swapping the parties must give a different vault id.
        let e = VaultTerms::new(
            HP_PK,
            USER_PK,
            Currency::Usd,
            9_000_000,
            10_000,
            1_700_000_000,
        )
        .expect("valid terms");
        assert_ne!(a.vault_id, e.vault_id);
        assert_eq!(a.vault_id_hex().len(), 64);
    }

    #[test]
    fn zero_price_or_notional_is_rejected() {
        assert!(VaultTerms::new(USER_PK, HP_PK, Currency::Usd, 0, 10_000, 1_700_000_000).is_err());
        assert!(
            VaultTerms::new(USER_PK, HP_PK, Currency::Usd, 9_000_000, 0, 1_700_000_000).is_err()
        );
    }

    #[test]
    fn fixed_test_keys_are_really_secrets_1_and_2() {
        // Regression test for the 2026-12-10 HP_PK fix (same bad
        // fixture the SATD run found: the old constant's x-coordinate
        // was a quadratic non-residue, not a curve point). The
        // constants must be the compressed pubkeys of secrets 1 and
        // 2, not just plausible-looking hex. The vault-id hash never
        // parsed them, so the wrong value passed every test until
        // `tx.rs` parsed the keys as x-only.
        use secp256k1::{PublicKey, Secp256k1, SecretKey};
        let secp = Secp256k1::new();
        for (byte, expected) in [(1u8, USER_PK), (2u8, HP_PK)] {
            let mut b = [0u8; 32];
            b[31] = byte;
            let sk = SecretKey::from_byte_array(b).expect("valid test secret");
            let pk = PublicKey::from_secret_key(&secp, &sk);
            assert_eq!(pk.serialize(), expected, "secret {byte}");
        }
    }

    #[test]
    fn validate_refuses_hand_edited_derived_fields() {
        // The struct's fields are public, so terms can arrive
        // cloned-and-edited or deserialized from a counterparty.
        // Every derived field must re-derive from the defining
        // fields; editing any field without re-deriving the rest
        // is refused, naming the inconsistency.
        for honest in [satusd_prototype(), sateur_prototype(), satbrl_prototype()] {
            honest.validate().expect("honest terms validate");

            let mut inflated = honest.clone();
            inflated.collateral_sats *= 2;
            assert!(
                inflated.validate().unwrap_err().contains("collateral_sats"),
                "doubled collateral refused"
            );

            let mut shaved = honest.clone();
            shaved.collateral_sats -= 1;
            assert!(shaved.validate().is_err(), "1-sat collateral shave refused");

            let mut fake_id = honest.clone();
            fake_id.vault_id = [0x42; 32];
            assert!(
                fake_id.validate().unwrap_err().contains("vault_id"),
                "fake vault id refused"
            );

            let mut early = honest.clone();
            early.maturity -= 86_400;
            assert!(
                early.validate().unwrap_err().contains("maturity"),
                "moved maturity refused"
            );

            // Editing a defining field without re-deriving is the
            // same inconsistency from the other side.
            let mut repriced = honest.clone();
            repriced.p0_cents /= 2;
            assert!(repriced.validate().is_err(), "halved P0 refused");
            let mut reminted = honest.clone();
            reminted.mint_cents *= 2;
            assert!(reminted.validate().is_err(), "doubled mint refused");
            let mut redated = honest.clone();
            redated.created_at += 1;
            assert!(redated.validate().is_err(), "moved creation refused");
            let mut swapped = honest.clone();
            std::mem::swap(&mut swapped.user_pubkey, &mut swapped.hp_pubkey);
            assert!(swapped.validate().is_err(), "swapped parties refused");
        }
    }

    #[test]
    fn new_refuses_collateral_past_the_money_cap_and_maturity_overflow() {
        // A huge mint at a 1-cent price used to truncate the
        // collateral into u64 and pass as a plausible vault.
        assert!(
            VaultTerms::new(USER_PK, HP_PK, Currency::Usd, 1, u64::MAX, 1).is_err(),
            "truncating collateral refused"
        );
        // Exactly half the money cap per side is the largest vault
        // that can exist; one satoshi more is refused.
        let at_cap = VaultTerms::new(
            USER_PK,
            HP_PK,
            Currency::Usd,
            SATS_PER_BTC,
            MAX_COLLATERAL_SATS,
            1,
        )
        .expect("collateral at half the money cap builds");
        assert_eq!(at_cap.collateral_sats, MAX_COLLATERAL_SATS);
        assert_eq!(at_cap.total_sats(), 21_000_000 * SATS_PER_BTC);
        assert!(
            VaultTerms::new(
                USER_PK,
                HP_PK,
                Currency::Usd,
                SATS_PER_BTC,
                MAX_COLLATERAL_SATS + 1,
                1,
            )
            .is_err(),
            "collateral past half the money cap refused"
        );
        // Maturity must not wrap.
        assert!(
            VaultTerms::new(USER_PK, HP_PK, Currency::Usd, 9_000_000, 10_000, u64::MAX).is_err(),
            "maturity overflow refused"
        );
    }

    #[test]
    fn integer_cent_cross_is_1_08_within_4e_8() {
        // The cross implied by the two integer P0s differs from the
        // oracle EUR/USD 1.08 only by the cent-rounding of BTC/EUR.
        let cross = satusd_prototype().p0_cents as f64 / sateur_prototype().p0_cents as f64;
        assert!((cross - 1.08).abs() < 1e-6, "cross = {cross}");
    }

    #[test]
    fn one_point_five_x_sides_total_and_vault_ids_are_pinned() {
        // Shared B10 vectors (the Python front pins the same numbers):
        // C is the user's floor(M / P0 * 1e8) in both classes, the HP
        // locks 2C at 1.5x, the total is 3C.
        let usd = satusd_1_5x_prototype();
        assert_eq!(usd.leverage_class, LeverageClass::OnePointFiveX);
        assert_eq!(usd.collateral_sats, 111_111);
        assert_eq!(usd.hp_collateral_sats(), 222_222);
        assert_eq!(usd.total_sats(), 333_333);
        let eur = sateur_1_5x_prototype();
        assert_eq!(eur.collateral_sats, 120_000);
        assert_eq!(eur.hp_collateral_sats(), 240_000);
        assert_eq!(eur.total_sats(), 360_000);
        usd.validate().expect("honest 1.5x USD terms validate");
        eur.validate().expect("honest 1.5x EUR terms validate");

        // `new` is still 2x, and 2x through the class constructor is
        // the same vault field for field.
        let usd_2x = satusd_prototype();
        assert_eq!(usd_2x.leverage_class, LeverageClass::TwoX);
        assert_eq!(usd_2x.hp_collateral_sats(), usd_2x.collateral_sats);
        assert_eq!(
            VaultTerms::new_with_leverage_class(
                USER_PK,
                HP_PK,
                Currency::Usd,
                9_000_000,
                10_000,
                1_700_000_000,
                LeverageClass::TwoX,
            )
            .expect("2x terms"),
            usd_2x
        );

        // Vault ids, pinned against a hash computed outside this
        // crate (Python hashlib over the stated preimages). The 2x
        // literals are the legacy hash -- no class byte -- so a
        // regression that tags 2x too, or moves the tag, fails here
        // even though every internal round-trip would still agree.
        // The 1.5x preimage is the legacy one with 0x15 immediately
        // after the currency byte.
        assert_eq!(
            usd_2x.vault_id_hex(),
            "7cf6424a526ddd91dde3df85f61046fcc2a19d59be3bbfd7c70c54444db327e1"
        );
        assert_eq!(
            sateur_prototype().vault_id_hex(),
            "94d2cacafe4033d4d985e020448f89e6ea9d1ed9abbebbd432cf51f2fe73c131"
        );
        assert_eq!(
            usd.vault_id_hex(),
            "960995050891cd8529fb5656959292fc963a1c949357b39850a5e067e96cdde9"
        );
        assert_eq!(
            eur.vault_id_hex(),
            "a10b33c27b9c3841aa3aa1acbc39ca721f351d00b79be107258786eabae1f73b"
        );
        // Same parties/price/mint/creation, other class: another
        // vault, never a collision.
        assert_ne!(usd.vault_id, usd_2x.vault_id);
        assert_ne!(eur.vault_id, sateur_prototype().vault_id);
    }

    #[test]
    fn validate_refuses_a_hand_edited_leverage_class() {
        // C and the maturity are class-independent, so the vault id
        // is the only thing standing between an edited class field
        // and a builder locking 3C under a 2x announcement (or
        // settling a 1.5x vault on the 2x grid). Both directions.
        for (honest, other) in [
            (satusd_prototype(), LeverageClass::OnePointFiveX),
            (satusd_1_5x_prototype(), LeverageClass::TwoX),
            (sateur_prototype(), LeverageClass::OnePointFiveX),
            (sateur_1_5x_prototype(), LeverageClass::TwoX),
        ] {
            honest.validate().expect("honest terms validate");
            let mut edited = honest.clone();
            edited.leverage_class = other;
            assert!(
                edited.validate().unwrap_err().contains("vault_id"),
                "edited class refused by the vault id"
            );
            // Editing the class AND the derived total's inputs does
            // not help either: C still re-derives from mint and P0.
            let mut edited_and_inflated = honest.clone();
            edited_and_inflated.leverage_class = other;
            edited_and_inflated.collateral_sats = honest.total_sats();
            assert!(edited_and_inflated.validate().is_err());
        }
    }

    #[test]
    fn one_point_five_x_collateral_ceiling_is_a_third_of_the_money_cap() {
        // 21M BTC in satoshis divides by 3 exactly, so the largest
        // 1.5x vault totals the whole money cap and one satoshi of C
        // more is refused. At P0 = SATS_PER_BTC cents, C == mint.
        let ceiling = MONEY_CAP_SATS / 3;
        assert_eq!(ceiling, 700_000_000_000_000);
        assert_eq!(ceiling * 3, MONEY_CAP_SATS);
        let at_cap = VaultTerms::new_with_leverage_class(
            USER_PK,
            HP_PK,
            Currency::Usd,
            SATS_PER_BTC,
            ceiling,
            1,
            LeverageClass::OnePointFiveX,
        )
        .expect("1.5x collateral at a third of the cap builds");
        assert_eq!(at_cap.collateral_sats, ceiling);
        assert_eq!(at_cap.hp_collateral_sats(), 2 * ceiling);
        assert_eq!(at_cap.total_sats(), MONEY_CAP_SATS);
        at_cap.validate().expect("at-cap 1.5x terms validate");
        assert!(
            VaultTerms::new_with_leverage_class(
                USER_PK,
                HP_PK,
                Currency::Usd,
                SATS_PER_BTC,
                ceiling + 1,
                1,
                LeverageClass::OnePointFiveX,
            )
            .is_err(),
            "1.5x collateral past a third of the cap refused"
        );
        // The same C is a legal 2x vault (the 2x ceiling did not
        // move), and editing that vault's class to 1.5x is refused
        // by the ceiling before the vault id is even compared.
        let legal_2x = VaultTerms::new(USER_PK, HP_PK, Currency::Usd, SATS_PER_BTC, ceiling + 1, 1)
            .expect("same C builds at 2x");
        let mut edited = legal_2x.clone();
        edited.leverage_class = LeverageClass::OnePointFiveX;
        assert!(edited.validate().unwrap_err().contains("third"));
    }
}
