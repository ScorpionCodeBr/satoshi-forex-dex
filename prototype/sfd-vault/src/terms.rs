//! Vault terms (WHITEPAPER.md section 3.3, PHASE1_PLAN.md WP2 step 1).
//!
//! One vault locks the same collateral `C` from the user and from the
//! hedge provider (HP), so the vault total is `2 * C` satoshis. The
//! user mints `M` notional (in cents of the vault currency) at entry
//! price `P0` (in cents of that currency per BTC). At settlement price
//! `P1` the user receives `M / P1` BTC and the HP keeps the rest.
//!
//! All amounts are integers: prices and notional in cents of the vault
//! currency, collateral in satoshis. `C_sats = floor(M_cents / P0_cents
//! * 1e8)` per the plan.
//!
//! The prototype vaults (PHASE1_PLAN.md WP2) mint US$ 100 SATUSD and
//! EUR 100 SATEUR at the design rates of WHITEPAPER.md section 3.3
//! (BTC/USD 90,000, EUR/USD 1.08, BTC/EUR 83,333.33):
//!
//! | Vault  | P0 (cents/BTC) | Mint (cents) | C (sats) | Total (sats) |
//! |--------|----------------|--------------|----------|--------------|
//! | SATUSD | 9,000,000      | 10,000       | 111,111  | 222,222      |
//! | SATEUR | 8,333,333      | 10,000       | 120,000  | 240,000      |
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

/// Early-roll trigger: 3,000 bps = 30% (PHASE1_PLAN.md WP2/WP6).
pub const ROLL_TRIGGER_BPS: u32 = 3_000;

/// DLC range: 5,000 bps (0.5x) to 20,000 bps (2.0x) of `P0`.
pub const RANGE_MIN_BPS: u32 = 5_000;
pub const RANGE_MAX_BPS: u32 = 20_000;

/// Satoshis per BTC.
pub const SATS_PER_BTC: u64 = 100_000_000;

/// Largest collateral one side may lock: half the 21M BTC money cap
/// in satoshis, so the vault total `2 * C` can never exceed the cap
/// (or overflow `u64` arithmetic downstream).
pub const MAX_COLLATERAL_SATS: u64 = 21_000_000 * SATS_PER_BTC / 2;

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
    /// compressed.
    pub vault_id: [u8; 32],
    /// User public key, 33-byte compressed secp256k1.
    pub user_pubkey: [u8; 33],
    /// Hedge-provider public key, 33-byte compressed secp256k1.
    pub hp_pubkey: [u8; 33],
    /// Vault currency (USD for SATUSD, EUR for SATEUR, BRL for SATBRL).
    pub currency: Currency,
    /// Entry price, cents of the vault currency per BTC (e.g. SATUSD
    /// $90,000 = 9,000,000; SATEUR 83,333.33 EUR = 8,333,333).
    pub p0_cents: u64,
    /// Notional minted, cents of the vault currency (e.g. $100 = 10,000).
    pub mint_cents: u64,
    /// Collateral per side, satoshis: `floor(M / P0 * 1e8)`.
    pub collateral_sats: u64,
    /// Unix creation time, seconds.
    pub created_at: u64,
    /// Maturity: `created_at + 604800`.
    pub maturity: u64,
}

impl VaultTerms {
    /// Collateral per side for a notional at an entry price:
    /// `floor(M / P0 * 1e8)`, refused when it exceeds
    /// `MAX_COLLATERAL_SATS` instead of truncating into `u64` (a huge
    /// mint at a 1-cent price previously wrapped to a plausible
    /// collateral and every downstream amount followed the wrap).
    fn collateral_for(p0_cents: u64, mint_cents: u64) -> Result<u64, &'static str> {
        let collateral = mint_cents as u128 * SATS_PER_BTC as u128 / p0_cents as u128;
        if collateral > MAX_COLLATERAL_SATS as u128 {
            return Err("collateral exceeds half the 21M BTC money cap; \
                        the vault total could never exist on chain");
        }
        Ok(collateral as u64)
    }

    /// The vault id hash over the defining fields.
    fn vault_id_for(
        user_pubkey: &[u8; 33],
        hp_pubkey: &[u8; 33],
        currency: Currency,
        p0_cents: u64,
        mint_cents: u64,
        created_at: u64,
    ) -> [u8; 32] {
        let mut hasher = Sha256::new();
        hasher.update(user_pubkey);
        hasher.update(hp_pubkey);
        hasher.update([currency.tag()]);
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
    pub fn new(
        user_pubkey: [u8; 33],
        hp_pubkey: [u8; 33],
        currency: Currency,
        p0_cents: u64,
        mint_cents: u64,
        created_at: u64,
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
        let collateral_sats = Self::collateral_for(p0_cents, mint_cents)?;
        let maturity = created_at
            .checked_add(MATURITY_SECONDS)
            .ok_or("creation time plus one week overflows; no such maturity")?;
        Ok(Self {
            vault_id: Self::vault_id_for(
                &user_pubkey,
                &hp_pubkey,
                currency,
                p0_cents,
                mint_cents,
                created_at,
            ),
            user_pubkey,
            hp_pubkey,
            currency,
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
        // Rebuilding through `new` re-checks the defining fields
        // (non-zero price/notional, real distinct keys, collateral
        // and maturity bounds) and re-derives the rest in one place,
        // so the two paths can never drift apart.
        let rebuilt = Self::new(
            self.user_pubkey,
            self.hp_pubkey,
            self.currency,
            self.p0_cents,
            self.mint_cents,
            self.created_at,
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
                        currency, entry price, notional, and creation time");
        }
        Ok(())
    }

    /// Total BTC locked in the vault, satoshis: `2 * C`. Saturating
    /// so unvalidated hand-built terms cannot panic here; validated
    /// terms never saturate (`MAX_COLLATERAL_SATS` bounds `C`).
    pub fn total_sats(&self) -> u64 {
        self.collateral_sats.saturating_mul(2)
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
}
