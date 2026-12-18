//! Phase 2 threshold-oracle set: two CET grids per vault
//! (PHASE1_PLAN.md WP7 Phase 2 notes, `prototype/oracle/threshold_dlc.py`).
//!
//! Phase 1 pre-signs one 303-CET set (301 grid steps plus the two
//! enumerated tails, `crate::cet`) under one oracle key and one
//! announced event nonce. Phase 2 has two threshold tiers -- normal
//! 5-of-7 and stress 6-of-7 (whitepaper section 5 breaker rule) --
//! and each tier threshold-shares its own oracle key AND its own
//! fresh event nonce, so each tier derives its own disjoint
//! 303-point adaptor grid for the same vault, tails included in
//! both tiers (a tail only one tier could attest would re-open
//! the refund cliff under the other tier's threshold). This module is the
//! Rust half of that wiring: the pinned announcement pair, its
//! commitment (`oracle_set_id`, byte-identical to the Python
//! `threshold_dlc.oracle_set_id` so the v2 price round and the vault
//! terms pin the same bytes), the per-tier adaptor grids, and the
//! MuSig2 nonce-seed domain separation that pre-signing two grids
//! requires (see `OracleSet::tier_seed`).
//!
//! L1 tier enforcement (adversarial audit 2026-12-17 C2/P0-3 and
//! SOL-08, with divergences recorded): tier CETs carry asymmetric
//! ABSOLUTE locktimes (`tier_cet_locktime`) -- stress CETs are final
//! at maturity, normal CETs only at maturity +
//! `NORMAL_CET_DELAY_SECONDS` (3,600 s, the audit's six blocks in
//! expectation). During that window a 5-of-7 normal CET is not
//! merely unconfirmed, it is non-final: it cannot enter a mempool
//! or a block at all, while a 6-of-7 stress CET can spend the
//! funding output. Neither tier can settle before maturity either
//! (the old locktime-0 grids let a colluding quorum reveal early
//! and settle at a fabricated price at any time).
//!
//! Why not the audit's relative CSV, or SOL-08's tapscript tree as
//! written? A CSV on the funding output counts from funding
//! confirmation; a vault lives about 7 days (~1,008 blocks), so
//! CSV 6 is already satisfied roughly 1,002 blocks before
//! settlement and delays nothing -- security theatre, rejected.
//! SOL-08's leaf B has the same flaw on the funding UTXO, and its
//! intermediate-commit variant spends the funding output with the
//! commit, after which the stress CET (which spends that same
//! output) is invalid: leaf A cannot "spend the UTXO immediately"
//! unless the intermediate output itself carries a stress clawback
//! path, which the proposal does not specify. A correct clawback
//! is a real redesign: pre-signing it adaptor-style needs one
//! transaction per (normal step, stress step) pair -- 303 x 303 =
//! 91,809 adaptor signatures per vault, because the intermediate
//! outpoint depends on the normal step and the split on the stress
//! step -- or an interactive threshold signature over the clawback
//! at settlement time plus a watchtower that posts it inside the
//! CSV window. That is specified here as the post-v1.0 upgrade
//! path, not faked now.
//!
//! Honest limits of what IS implemented: this is a priority window,
//! not absolute 6-of-7 enforcement. Bitcoin script cannot condition
//! validity on a circuit-breaker state, so any pre-signed normal
//! CET that is ever valid can be broadcast by five colluding
//! oracles after the window if no stress CET confirmed inside it
//! (no sixth oracle, fee congestion, nobody broadcasting). The
//! window must exceed stress attestation plus confirmation time;
//! 3,600 s is about six blocks in expectation (probability of no
//! block in an hour is e^-6, about 0.25%, before fee effects), and
//! timestamp locktimes are judged against median-time-past, which
//! miners can push within consensus bounds, so the wall-clock
//! window can shrink. Normal settlement is also delayed by the
//! window in calm markets -- the price of the priority. The
//! announcement is still unsigned (parties pin both tier keys and
//! nonces under `oracle_set_id` before funding), and nothing here
//! proves a threshold was met; that proof is the attestation share
//! aggregation in `threshold_dlc.py`.
//!
//! Signet only. No mainnet transaction, no real BTC, no token.

use secp256k1::PublicKey;
use sha2::{Digest, Sha256};

use crate::adaptor::oracle_outcome_adaptor_point;
use crate::cet::{all_cets, CET_COUNT, CET_STEP_BPS, GRID_COUNT, TAIL_COUNT};
use crate::terms::{Currency, GridVersion, LeverageClass, VaultTerms, RANGE_MAX_BPS, RANGE_MIN_BPS};

/// Oracle operators in the Phase 2 set (whitepaper sections 5/9).
pub const ORACLE_PARTICIPANTS: u32 = 7;

/// How long after maturity a normal-tier (5-of-7) CET stays
/// non-final while a stress-tier (6-of-7) CET can already spend
/// the funding output: 3,600 seconds, the audit's six blocks in
/// expectation. See the module docs for why this is an absolute
/// locktime and not a relative CSV, and for its honest limits.
pub const NORMAL_CET_DELAY_SECONDS: u64 = 3_600;

/// The absolute `nLockTime` of one tier's CETs: maturity for the
/// stress tier, maturity + `NORMAL_CET_DELAY_SECONDS` for the
/// normal tier. Refuses a maturity that is not a Unix-timestamp
/// locktime (>= 500,000,000, as in `crate::tx::refund_tx`) or that
/// would overflow the u32 locktime field.
pub fn tier_cet_locktime(tier: OracleTier, maturity: u64) -> Result<u32, &'static str> {
    if maturity < 500_000_000 {
        return Err("maturity is not a Unix timestamp locktime");
    }
    let locktime = match tier {
        OracleTier::Stress => maturity,
        OracleTier::Normal => maturity
            .checked_add(NORMAL_CET_DELAY_SECONDS)
            .ok_or("normal CET locktime overflows")?,
    };
    u32::try_from(locktime).map_err(|_| "tier CET locktime does not fit nLockTime")
}

/// One threshold tier of the Phase 2 oracle set.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OracleTier {
    /// Normal tier: any 5 of 7 attest.
    Normal,
    /// Stress tier: any 6 of 7 attest (breaker settlement).
    Stress,
}

impl OracleTier {
    /// Signers required to attest at this tier.
    pub fn threshold(self) -> u32 {
        match self {
            OracleTier::Normal => 5,
            OracleTier::Stress => 6,
        }
    }

    /// The tier name as written in the announcement JSON.
    pub fn name(self) -> &'static str {
        match self {
            OracleTier::Normal => "normal",
            OracleTier::Stress => "stress",
        }
    }
}

/// One tier's pinned announcement keys: the tier oracle key and the
/// tier's fresh event-nonce point, both even-y compressed (the
/// threshold attestation in `threshold_dlc.py` reveals
/// `s_m = k + e_m*x` for the even-y representatives, exactly as the
/// Phase 1 announcement requires).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TierAnnouncement {
    /// Which tier this announcement belongs to.
    pub tier: OracleTier,
    /// Tier oracle public key, 33-byte even-y compressed.
    pub oracle_pubkey: [u8; 33],
    /// Tier event-nonce public key, 33-byte even-y compressed.
    pub nonce_pubkey: [u8; 33],
}

/// The pinned pair of tier announcements for one vault settlement
/// event. Field-for-field the Python announcement dicts of
/// `threshold_dlc.py` (version 2, the class grid descriptor), so
/// `oracle_set_id` hashes the identical canonical JSON on both
/// sides of the language boundary.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OracleSet {
    /// Settlement event identifier, shared by both tiers.
    pub event_id: String,
    /// The vault both grids settle.
    pub vault_id: [u8; 32],
    /// The vault currency.
    pub currency: Currency,
    /// The leverage class both tiers announce (slice B10). One
    /// field for the set, not one per tier: the Python
    /// `verify_oracle_set` refuses tiers that disagree on the grid
    /// dict, and a single field makes that disagreement
    /// unrepresentable here. It selects the announcement grid
    /// descriptor in the canonical JSON -- the legacy 2x dict byte
    /// for byte, or the 1.5x dict naming the class -- and
    /// `validate_for_terms` requires it to equal the terms' class.
    pub leverage_class: LeverageClass,
    /// The grid version both tiers announce (DECISIONS.md section
    /// 39), one field for the set for the same reason as the
    /// class. v2's descriptor names the version and pins the ppm
    /// table hash, with no `step_bps`; `validate_for_terms`
    /// requires it to equal the terms' version, so a set naming
    /// the right vault id while announcing the other version's
    /// grid is refused by name.
    pub grid_version: GridVersion,
    /// Vault maturity, Unix seconds; both tiers attest this event.
    pub maturity: u64,
    /// When the set was announced, Unix seconds, before maturity.
    pub announced_at: u64,
    /// Normal-tier (5-of-7) announcement.
    pub normal: TierAnnouncement,
    /// Stress-tier (6-of-7) announcement.
    pub stress: TierAnnouncement,
}

fn check_even_y_point(name: &str, bytes: &[u8; 33]) -> Result<PublicKey, &'static str> {
    if bytes[0] != 0x02 {
        return Err(match name {
            "normal oracle" => "normal oracle key is not even-y compressed",
            "normal nonce" => "normal nonce key is not even-y compressed",
            "stress oracle" => "stress oracle key is not even-y compressed",
            _ => "stress nonce key is not even-y compressed",
        });
    }
    PublicKey::from_slice(bytes).map_err(|_| match name {
        "normal oracle" => "normal oracle key is not a compressed secp256k1 point",
        "normal nonce" => "normal nonce key is not a compressed secp256k1 point",
        "stress oracle" => "stress oracle key is not a compressed secp256k1 point",
        _ => "stress nonce key is not a compressed secp256k1 point",
    })
}

impl OracleSet {
    /// Build and validate a set. Refuses, by name: an empty event
    /// id, an announcement at or after maturity, a tier announcement
    /// in the wrong slot, any of the four points not a real even-y
    /// compressed point, and any point shared between slots -- a
    /// nonce shared across tiers would let one tier's attestation
    /// plus the other's leak a tier key, a key shared across tiers
    /// would make the tiers indistinguishable to v2 verification,
    /// and a nonce equal to its own tier key exposes that key in
    /// the attestation secret.
    ///
    /// This is the 2x constructor, signature and semantics
    /// unchanged: the set it builds announces the legacy WP2 grid
    /// dict, byte for byte. A 1.5x set is an explicit choice through
    /// `new_with_leverage_class`.
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        event_id: String,
        vault_id: [u8; 32],
        currency: Currency,
        maturity: u64,
        announced_at: u64,
        normal: TierAnnouncement,
        stress: TierAnnouncement,
    ) -> Result<Self, &'static str> {
        Self::new_with_leverage_class(
            event_id,
            vault_id,
            currency,
            maturity,
            announced_at,
            normal,
            stress,
            LeverageClass::TwoX,
        )
    }

    /// `new` announcing a stated leverage class. Every refusal of
    /// `new` applies; the class only selects the grid descriptor
    /// both tier announcements carry (see `announcement_json`) and
    /// the class `validate_for_terms` will require of the terms.
    #[allow(clippy::too_many_arguments)]
    pub fn new_with_leverage_class(
        event_id: String,
        vault_id: [u8; 32],
        currency: Currency,
        maturity: u64,
        announced_at: u64,
        normal: TierAnnouncement,
        stress: TierAnnouncement,
        leverage_class: LeverageClass,
    ) -> Result<Self, &'static str> {
        Self::new_with_class_and_grid(
            event_id,
            vault_id,
            currency,
            maturity,
            announced_at,
            normal,
            stress,
            leverage_class,
            GridVersion::V1Linear,
        )
    }

    /// `new` announcing a stated class and grid version. Every
    /// refusal of `new` applies; v1 here is exactly
    /// `new_with_leverage_class`, byte for byte.
    #[allow(clippy::too_many_arguments)]
    pub fn new_with_class_and_grid(
        event_id: String,
        vault_id: [u8; 32],
        currency: Currency,
        maturity: u64,
        announced_at: u64,
        normal: TierAnnouncement,
        stress: TierAnnouncement,
        leverage_class: LeverageClass,
        grid_version: GridVersion,
    ) -> Result<Self, &'static str> {
        let set = Self {
            event_id,
            vault_id,
            currency,
            leverage_class,
            grid_version,
            maturity,
            announced_at,
            normal,
            stress,
        };
        set.validate()?;
        Ok(set)
    }

    /// Re-check every intrinsic rule. The fields are public (callers
    /// read them everywhere), so a set can arrive cloned-and-edited
    /// or deserialized from a counterparty; every consumer in this
    /// crate calls this (or `validate_for_terms`) first.
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.event_id.is_empty() {
            return Err("event_id must be non-empty");
        }
        if self.maturity == 0 || self.announced_at == 0 {
            return Err("maturity and announced_at must be positive Unix seconds");
        }
        if self.announced_at >= self.maturity {
            return Err("announced_at is not before maturity");
        }
        if self.normal.tier != OracleTier::Normal {
            return Err("normal slot carries a non-normal announcement");
        }
        if self.stress.tier != OracleTier::Stress {
            return Err("stress slot carries a non-stress announcement");
        }
        let points = [
            ("normal oracle", &self.normal.oracle_pubkey),
            ("normal nonce", &self.normal.nonce_pubkey),
            ("stress oracle", &self.stress.oracle_pubkey),
            ("stress nonce", &self.stress.nonce_pubkey),
        ];
        for (name, bytes) in points {
            check_even_y_point(name, bytes)?;
        }
        for i in 0..points.len() {
            for j in (i + 1)..points.len() {
                if points[i].1 == points[j].1 {
                    return Err("tier keys/event nonces are not four distinct points; \
                                a shared nonce leaks a tier key across attestations \
                                and a shared key makes the tiers indistinguishable");
                }
            }
        }
        Ok(())
    }

    /// Validate the set AND its binding to these vault terms: the
    /// grids settle the vault the terms define, in its currency and
    /// leverage class, at its maturity -- a set announced for
    /// another vault (or the
    /// same vault id at a moved maturity) must not pre-sign CETs
    /// here, because the outcome message binds the vault id and the
    /// attestation would complete CETs for an event the oracle set
    /// never announced.
    pub fn validate_for_terms(&self, terms: &VaultTerms) -> Result<(), &'static str> {
        self.validate()?;
        terms.validate()?;
        // The announced class must be the terms' class, in both
        // directions (slice B10). The vault id alone nearly carries
        // this -- a 1.5x vault id has the 0x15 tag byte a 2x id lacks
        // -- but only nearly: a set can name the right vault id while
        // announcing the other class's grid descriptor, and then
        // `oracle_set_id` would pin both parties to an announcement
        // stating a grid the CETs do not follow, while the Python
        // side judged every outcome step against the announced
        // class only. Checked before the vault id so a class
        // mismatch is named as one, not masked as a foreign vault.
        if self.leverage_class != terms.leverage_class {
            return Err("oracle set announces a different leverage class than \
                        the terms; its grid descriptor states a grid these \
                        CETs do not follow");
        }
        if self.grid_version != terms.grid_version {
            return Err("oracle set announces a different grid version than \
                        the terms; its grid descriptor states a grid these \
                        CETs do not follow");
        }
        if self.vault_id != terms.vault_id {
            return Err("oracle set announces a different vault_id than the terms");
        }
        if self.currency != terms.currency {
            return Err("oracle set currency differs from the vault currency");
        }
        if self.maturity != terms.maturity {
            return Err("oracle set maturity differs from the vault maturity");
        }
        Ok(())
    }

    /// The announcement for one tier.
    pub fn announcement(&self, tier: OracleTier) -> &TierAnnouncement {
        match tier {
            OracleTier::Normal => &self.normal,
            OracleTier::Stress => &self.stress,
        }
    }

    /// The canonical JSON of `{tier: announcement}`, byte-identical
    /// to Python `json.dumps(announcements, sort_keys=True,
    /// separators=(",", ":"))` over the `threshold_dlc.py`
    /// announcement dicts -- including Python's `ensure_ascii`
    /// string escaping, so an event id with non-ASCII characters
    /// hashes identically on both sides.
    pub fn canonical_json(&self) -> String {
        format!(
            "{{\"normal\":{},\"stress\":{}}}",
            self.announcement_json(&self.normal),
            self.announcement_json(&self.stress)
        )
    }

    /// The grid descriptor dict of `threshold_dlc.py` `GRIDS`, in
    /// Python sort_keys order. `steps` is the 301-step price grid
    /// and `tail_outcomes` the two enumerated tails beyond it
    /// (steps 301/302, `crate::cet`): the announcement commits to
    /// the tails explicitly, so a pre-tail announcement -- the
    /// same dict without `tail_outcomes` -- hashes to a different
    /// set id and is a different event that does NOT commit the
    /// tails; nothing here reads one as the other (fail closed,
    /// never a silent upgrade of a signed announcement). 1.5x
    /// names the class instead of inventing a `step_bps` (its step
    /// is 500/9 bps, not a whole number): `range_min_bps` 3333 is
    /// the rounded step-0 label, NOT the floor -- the exact grid
    /// is the class formula in `crate::cet` (P0/3 floor), and no
    /// price is ever derived back from this descriptor. The dict
    /// sits inside the signed announcement and the set id, so the
    /// class cannot be swapped after signing.
    fn grid_json(&self) -> String {
        if self.grid_version == GridVersion::V2Geometric {
            // threshold_dlc.py GRIDS_V2, sort_keys order: version
            // and pinned table hash, no step_bps (a constant-ratio
            // grid has none). Byte-identical to the Python dict,
            // pinned by the vector test below.
            let hash = crate::grid_v2::grid_v2_table_sha256(self.leverage_class);
            return match self.leverage_class {
                LeverageClass::TwoX => format!(
                    "{{\"grid_table_sha256\":\"{}\",\"grid_version\":2,\
                     \"range_max_bps\":{},\"range_min_bps\":{},\"steps\":{},\
                     \"tail_outcomes\":{}}}",
                    hash, RANGE_MAX_BPS, RANGE_MIN_BPS, GRID_COUNT, TAIL_COUNT
                ),
                LeverageClass::OnePointFiveX => format!(
                    "{{\"grid_table_sha256\":\"{}\",\"grid_version\":2,\
                     \"leverage_class\":\"1.5x\",\"range_max_bps\":{},\
                     \"range_min_bps\":3333,\"steps\":{},\"tail_outcomes\":{}}}",
                    hash, RANGE_MAX_BPS, GRID_COUNT, TAIL_COUNT
                ),
            };
        }
        match self.leverage_class {
            LeverageClass::TwoX => format!(
                "{{\"range_max_bps\":{},\"range_min_bps\":{},\"step_bps\":{},\"steps\":{},\"tail_outcomes\":{}}}",
                RANGE_MAX_BPS, RANGE_MIN_BPS, CET_STEP_BPS, GRID_COUNT, TAIL_COUNT
            ),
            LeverageClass::OnePointFiveX => format!(
                "{{\"leverage_class\":\"1.5x\",\"range_max_bps\":{},\
                 \"range_min_bps\":3333,\"steps\":{},\"tail_outcomes\":{}}}",
                RANGE_MAX_BPS, GRID_COUNT, TAIL_COUNT
            ),
        }
    }

    fn announcement_json(&self, ann: &TierAnnouncement) -> String {
        // Keys in Python sort_keys order; grid subkeys likewise.
        format!(
            "{{\"announced_at\":{},\"currency\":\"{}\",\"event_id\":{},\
             \"grid\":{},\
             \"kind\":\"sfd_threshold_oracle_announcement\",\"maturity\":{},\
             \"nonce_pubkey\":\"{}\",\"oracle_pubkey\":\"{}\",\"participants\":{},\
             \"threshold\":{},\"tier\":\"{}\",\"vault_id\":\"{}\",\"version\":2}}",
            self.announced_at,
            match self.currency {
                Currency::Usd => "USD",
                Currency::Eur => "EUR",
                Currency::Brl => "BRL",
            },
            json_string(&self.event_id),
            self.grid_json(),
            self.maturity,
            hex(&ann.nonce_pubkey),
            hex(&ann.oracle_pubkey),
            ORACLE_PARTICIPANTS,
            ann.tier.threshold(),
            ann.tier.name(),
            hex(&self.vault_id),
        )
    }

    /// Commitment pinning both tier announcements in the vault
    /// terms: SHA-256 of the canonical JSON, identical to Python
    /// `threshold_dlc.oracle_set_id`.
    pub fn oracle_set_id(&self) -> [u8; 32] {
        Sha256::digest(self.canonical_json().as_bytes()).into()
    }

    /// The set id as lowercase hex (the form the v2 price round
    /// carries in its `oracle_set_id` field).
    pub fn oracle_set_id_hex(&self) -> String {
        hex(&self.oracle_set_id())
    }

    /// One tier's full CET adaptor grid: the 303 outcome points
    /// (grid plus both tails)
    /// `T_m = R + e_m*P` under that tier's key and event nonce, in
    /// step order, for this vault's payout rows.
    pub fn adaptor_grid(
        &self,
        terms: &VaultTerms,
        tier: OracleTier,
    ) -> Result<Vec<[u8; 33]>, &'static str> {
        self.validate_for_terms(terms)?;
        let ann = self.announcement(tier);
        let (oracle_name, nonce_name) = match tier {
            OracleTier::Normal => ("normal oracle", "normal nonce"),
            OracleTier::Stress => ("stress oracle", "stress nonce"),
        };
        let oracle_pk = check_even_y_point(oracle_name, &ann.oracle_pubkey)?;
        let nonce_pk = check_even_y_point(nonce_name, &ann.nonce_pubkey)?;
        let mut grid = Vec::with_capacity(CET_COUNT);
        for payout in all_cets(terms) {
            grid.push(
                oracle_outcome_adaptor_point(&oracle_pk, &nonce_pk, terms, &payout)
                    .ok_or("outcome point is infinity")?,
            );
        }
        Ok(grid)
    }

    /// Refuse unless the two tier grids are disjoint. They are
    /// derived from distinct keys and nonces, so a shared point
    /// would mean a hash collision or a broken announcement -- and
    /// a point present in both grids is a CET one tier's
    /// attestation completes in the other tier's grid, silently
    /// downgrading the stress tier to the normal threshold.
    pub fn verify_grids_disjoint(&self, terms: &VaultTerms) -> Result<(), &'static str> {
        let normal = self.adaptor_grid(terms, OracleTier::Normal)?;
        let stress = self.adaptor_grid(terms, OracleTier::Stress)?;
        let mut seen = std::collections::HashSet::with_capacity(2 * CET_COUNT);
        for point in normal.iter().chain(stress.iter()) {
            if !seen.insert(point) {
                return Err("tier adaptor grids share a point; one tier's attestation \
                            would complete the other tier's CET");
            }
        }
        Ok(())
    }

    /// Domain-separated MuSig2 master nonce seed for pre-signing
    /// one tier's grid from a party's master seed.
    ///
    /// Load-bearing, not hygiene: `presign_all_cets` derives each
    /// CET's secret nonce from `SHA-256(domain || seed || vault_id
    /// || step)`, and the two tier grids share the vault, the steps
    /// and the CET transactions -- only the adaptor point differs.
    /// Pre-signing both grids from the raw master seed would reuse
    /// every MuSig2 secret nonce across two adaptor signatures,
    /// the classic nonce-reuse key leak. Binding the derived seed
    /// to the oracle set id and the tier makes the two grids'
    /// nonce streams independent (and independent of any Phase 1
    /// grid pre-signed from the raw seed).
    pub fn tier_seed(&self, master_seed: &[u8; 32], tier: OracleTier) -> [u8; 32] {
        let mut hasher = Sha256::new();
        hasher.update(b"sfd-tier-cet-seed-v1");
        hasher.update(self.oracle_set_id());
        hasher.update([match tier {
            OracleTier::Normal => 0u8,
            OracleTier::Stress => 1u8,
        }]);
        hasher.update(master_seed);
        hasher.finalize().into()
    }
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// A JSON string literal escaped exactly as Python's `json.dumps`
/// with the default `ensure_ascii=True`: quote, backslash and the
/// short escapes, other control characters as `\u00xx`, and every
/// non-ASCII character as `\uXXXX` (surrogate pair above U+FFFF).
fn json_string(value: &str) -> String {
    let mut out = String::with_capacity(value.len() + 2);
    out.push('"');
    for ch in value.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c if (c as u32) < 0x7f => out.push(c),
            c => {
                let code = c as u32;
                if code <= 0xffff {
                    out.push_str(&format!("\\u{code:04x}"));
                } else {
                    let v = code - 0x1_0000;
                    out.push_str(&format!(
                        "\\u{:04x}\\u{:04x}",
                        0xd800 + (v >> 10),
                        0xdc00 + (v & 0x3ff)
                    ));
                }
            }
        }
    }
    out.push('"');
    out
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::terms::tests::{satusd_1_5x_prototype, satusd_prototype};

    fn key(hex_str: &str) -> [u8; 33] {
        let mut out = [0u8; 33];
        for i in 0..33 {
            out[i] = u8::from_str_radix(&hex_str[2 * i..2 * i + 2], 16).expect("hex fixture");
        }
        out
    }

    /// Cross-language pinned vector, generated by
    /// `prototype/oracle/threshold_dlc.py` (and pinned there too):
    /// tier keys/nonces are the even-y pubkeys of secrets 3/4
    /// (normal) and 5/7 (stress) for the prototype SATUSD vault.
    pub(crate) fn vector_set() -> OracleSet {
        OracleSet::new(
            "sfd-phase2-vector-1".to_string(),
            key32("7cf6424a526ddd91dde3df85f61046fcc2a19d59be3bbfd7c70c54444db327e1"),
            Currency::Usd,
            1_700_604_800,
            1_700_000_000,
            TierAnnouncement {
                tier: OracleTier::Normal,
                oracle_pubkey: key(
                    "02f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9",
                ),
                nonce_pubkey: key(
                    "02e493dbf1c10d80f3581e4904930b1404cc6c13900ee0758474fa94abe8c4cd13",
                ),
            },
            TierAnnouncement {
                tier: OracleTier::Stress,
                oracle_pubkey: key(
                    "022f8bde4d1a07209355b4a7250a5c5128e88b84bddc619ab7cba8d569b240efe4",
                ),
                nonce_pubkey: key(
                    "025cbdf0646e5db4eaa398f365f2ea7a0e3d419b7e0330e39ce92bddedcac4f9bc",
                ),
            },
        )
        .expect("vector oracle set is valid")
    }

    fn key32(hex_str: &str) -> [u8; 32] {
        let mut out = [0u8; 32];
        for i in 0..32 {
            out[i] = u8::from_str_radix(&hex_str[2 * i..2 * i + 2], 16).expect("hex fixture");
        }
        out
    }

    #[test]
    fn oracle_set_id_matches_the_python_pinned_vector() {
        // Re-pinned when the tails landed: the descriptor gained
        // "tail_outcomes":2 (steps stays 301), so this id is the
        // SHA-256 of the tailed canonical JSON -- computed from
        // this code and cross-checked against the Python front's
        // identical descriptor, never carried over from the
        // pre-tail vector (a different event, see grid_json).
        let set = vector_set();
        assert_eq!(
            set.canonical_json()
                .matches(
                    "\"grid\":{\"range_max_bps\":20000,\"range_min_bps\":5000,\
                     \"step_bps\":50,\"steps\":301,\"tail_outcomes\":2}"
                )
                .count(),
            2,
            "both tiers commit the tails: {}",
            set.canonical_json()
        );
        assert_eq!(
            set.oracle_set_id_hex(),
            "54c696a460c58890c7e0c935f819609a777e217942a33d523baf987f023e5672"
        );
        // The set binds to the prototype SATUSD terms it names.
        set.validate_for_terms(&satusd_prototype())
            .expect("vector set binds to prototype terms");
    }

    #[test]
    fn brl_currency_names_itself_brl_in_canonical_json() {
        // Phase 2 widening: the announcement currency name must be
        // the same string Python threshold_dlc.py accepts ("BRL"),
        // or the canonical JSON -- and the oracle_set_id hashed
        // from it -- would differ across languages for a SATBRL
        // vault.
        let mut set = vector_set();
        set.currency = Currency::Brl;
        let json = set.canonical_json();
        assert_eq!(json.matches("\"currency\":\"BRL\"").count(), 2, "{json}");
        assert!(!json.contains("\"currency\":\"USD\""), "{json}");
    }

    #[test]
    fn tier_grids_match_python_points_and_are_disjoint() {
        let set = vector_set();
        let terms = satusd_prototype();
        let normal = set
            .adaptor_grid(&terms, OracleTier::Normal)
            .expect("normal grid");
        let stress = set
            .adaptor_grid(&terms, OracleTier::Stress)
            .expect("stress grid");
        assert_eq!(normal.len(), CET_COUNT);
        assert_eq!(stress.len(), CET_COUNT);
        // Step 100 is par (user 111,111 / HP 111,111); both points
        // are the threshold_dlc.py pinned values.
        assert_eq!(
            hex(&normal[100]),
            "03222c177add590abf308be34b390ac28fe78645837e82c8f9c8d181d3d7a96748"
        );
        assert_eq!(
            hex(&stress[100]),
            "0285e694baae2ef561d37b8fea125944c586739801e8254d308c7b4d9fa7dab33c"
        );
        set.verify_grids_disjoint(&terms)
            .expect("tier grids are disjoint");
        // The tails are in both tiers, each point distinct from its
        // boundary row and from the other tier's tail (the
        // disjointness check above covers the whole 303 + 303).
        for grid in [&normal, &stress] {
            assert_ne!(grid[301], grid[0]);
            assert_ne!(grid[302], grid[300]);
            assert_ne!(grid[301], grid[302]);
        }
        assert_ne!(normal[301], stress[301]);
        assert_ne!(normal[302], stress[302]);
    }

    #[test]
    fn shared_or_odd_y_points_and_wrong_slots_are_refused() {
        let honest = vector_set();

        // Stress nonce reused as the normal nonce: one attestation
        // per tier would leak a tier key.
        let mut shared_nonce = honest.clone();
        shared_nonce.stress.nonce_pubkey = shared_nonce.normal.nonce_pubkey;
        assert!(shared_nonce.validate().is_err(), "shared nonce refused");

        // Same key at both tiers: tiers indistinguishable.
        let mut shared_key = honest.clone();
        shared_key.stress.oracle_pubkey = shared_key.normal.oracle_pubkey;
        assert!(shared_key.validate().is_err(), "shared key refused");

        // Nonce equal to its own tier key.
        let mut nonce_is_key = honest.clone();
        nonce_is_key.normal.nonce_pubkey = nonce_is_key.normal.oracle_pubkey;
        assert!(nonce_is_key.validate().is_err(), "nonce == key refused");

        // Odd-y form of a real point (secret 6 is odd-y).
        let mut odd_y = honest.clone();
        odd_y.normal.oracle_pubkey =
            key("03fff97bd5755eeea420453a14355235d382f6472f8568a18b2f057a1460297556");
        assert!(
            odd_y.validate().unwrap_err().contains("even-y"),
            "odd-y refused by name"
        );

        // Garbage bytes are not a point (x = 5: x^3 + 7 is a
        // quadratic non-residue).
        let mut garbage = honest.clone();
        garbage.stress.nonce_pubkey = [0u8; 33];
        garbage.stress.nonce_pubkey[0] = 0x02;
        garbage.stress.nonce_pubkey[32] = 5;
        assert!(garbage.validate().is_err(), "garbage point refused");

        // Announcements swapped between slots.
        let mut swapped = honest.clone();
        std::mem::swap(&mut swapped.normal, &mut swapped.stress);
        assert!(swapped.validate().is_err(), "swapped tiers refused");

        // Announced at maturity: no time to pin before funding.
        let mut late = honest.clone();
        late.announced_at = late.maturity;
        assert!(late.validate().is_err(), "late announcement refused");
    }

    #[test]
    fn set_for_another_vault_currency_or_maturity_is_refused() {
        let terms = satusd_prototype();
        let honest = vector_set();

        let mut other_vault = honest.clone();
        other_vault.vault_id = [0x42; 32];
        assert!(other_vault.validate_for_terms(&terms).is_err());

        let mut other_currency = honest.clone();
        other_currency.currency = Currency::Eur;
        assert!(other_currency.validate_for_terms(&terms).is_err());

        let mut moved = honest.clone();
        moved.maturity += 86_400;
        assert!(moved.validate_for_terms(&terms).is_err());

        // And no grid is derived for a mismatched set.
        assert!(other_vault
            .adaptor_grid(&terms, OracleTier::Normal)
            .is_err());
    }

    #[test]
    fn tier_seeds_are_domain_separated() {
        let set = vector_set();
        let master = [0x11u8; 32];
        let normal = set.tier_seed(&master, OracleTier::Normal);
        let stress = set.tier_seed(&master, OracleTier::Stress);
        assert_ne!(normal, stress, "tiers derive different nonce streams");
        assert_ne!(normal, master, "tier seed is not the raw master");
        assert_ne!(stress, master, "tier seed is not the raw master");
        // A different set (different event) derives different seeds
        // from the same master: nonce streams never repeat across
        // vault events either.
        let mut other = set.clone();
        other.event_id = "sfd-phase2-vector-2".to_string();
        assert_ne!(other.tier_seed(&master, OracleTier::Normal), normal);
    }

    #[test]
    fn event_id_escaping_matches_python_ensure_ascii() {
        // Python: json.dumps("a\"b\\c\né\U0001F600", ensure_ascii=True)
        assert_eq!(
            json_string("a\"b\\c\n\u{e9}\u{1f600}"),
            "\"a\\\"b\\\\c\\n\\u00e9\\ud83d\\ude00\""
        );
    }

    /// The 1.5x counterpart of `vector_set`: the SATUSD 1.5x
    /// prototype vault, tier keys/nonces the even-y pubkeys of
    /// secrets 11/12 (normal) and 13/14 (stress) -- fresh nonces,
    /// never the 2x vector's, since one nonce attesting two vaults
    /// leaks the tier key.
    pub(crate) fn vector_set_1_5x() -> OracleSet {
        OracleSet::new_with_leverage_class(
            "sfd-phase2-vector-1-5x".to_string(),
            key32("960995050891cd8529fb5656959292fc963a1c949357b39850a5e067e96cdde9"),
            Currency::Usd,
            1_700_604_800,
            1_700_000_000,
            TierAnnouncement {
                tier: OracleTier::Normal,
                oracle_pubkey: key(
                    "02774ae7f858a9411e5ef4246b70c65aac5649980be5c17891bbec17895da008cb",
                ),
                nonce_pubkey: key(
                    "02d01115d548e7561b15c38f004d734633687cf4419620095bc5b0f47070afe85a",
                ),
            },
            TierAnnouncement {
                tier: OracleTier::Stress,
                oracle_pubkey: key(
                    "02f28773c2d975288bc7d1d205c3748651b075fbc6610e58cddeeddf8f19405aa8",
                ),
                nonce_pubkey: key(
                    "02499fdf9e895e719cfd64e67f07d38e3226aa7b63678949e6e49b241a60e823e4",
                ),
            },
            LeverageClass::OnePointFiveX,
        )
        .expect("1.5x vector oracle set is valid")
    }

    #[test]
    fn one_point_five_x_set_id_and_points_match_the_python_vector() {
        // Cross-language vector (slice B10), computed by running the
        // worktree's prototype/oracle/threshold_dlc.py over exactly
        // this set: verify_oracle_set accepted it, and the outcome
        // points below are its output (grid rows unchanged by the
        // tails). The set id was re-pinned when the descriptor
        // gained "tail_outcomes":2, computed from the tailed
        // canonical JSON and cross-checked against the Python
        // front's identical descriptor. The grid descriptor is the
        // approved 1.5x dict -- class named, no step_bps,
        // range_min_bps the rounded 3,333 label, steps 301 plus
        // tail_outcomes 2 -- inside the version-2 announcement,
        // every other field the 2x shape.
        let set = vector_set_1_5x();
        let terms = satusd_1_5x_prototype();
        assert_eq!(set.leverage_class, LeverageClass::OnePointFiveX);
        assert_eq!(
            set.canonical_json()
                .matches(
                    "\"grid\":{\"leverage_class\":\"1.5x\",\"range_max_bps\":20000,\
                     \"range_min_bps\":3333,\"steps\":301,\"tail_outcomes\":2}"
                )
                .count(),
            2,
            "both tiers carry the 1.5x descriptor: {}",
            set.canonical_json()
        );
        assert!(!set.canonical_json().contains("step_bps"));
        assert_eq!(
            set.oracle_set_id_hex(),
            "2b3e82b8d20fb8b66bf7d7c4afc41cedda5c315dddd04c2e28c363624668cfd4"
        );
        set.validate_for_terms(&terms)
            .expect("1.5x set binds to 1.5x terms");

        // Both tier grids derive, 303 points each (tails included), disjoint, and the
        // floor/peg/cap points are the Python outcome_adaptor_point
        // values for the class rows (0: 333,333/0, 120:
        // 111,111/222,222, 300: 55,556/277,777) -- so the message
        // the points encrypt names the 1.5x label and payouts on
        // both sides of the language boundary, not just the JSON.
        let normal = set
            .adaptor_grid(&terms, OracleTier::Normal)
            .expect("normal 1.5x grid");
        let stress = set
            .adaptor_grid(&terms, OracleTier::Stress)
            .expect("stress 1.5x grid");
        assert_eq!(normal.len(), CET_COUNT);
        assert_eq!(stress.len(), CET_COUNT);
        for (step, point) in [
            (
                0,
                "0205e2f902df583b28367ee498a03581335e2bc08b5220bde4cc4c2efd0e519b91",
            ),
            (
                120,
                "027107599a62e75265772f3a463e8d920611f7c745f19d9cf3b574e897ad5f228e",
            ),
            (
                300,
                "02a6ca5dd0299e3028fb1149ff2c4f99eb792ce19133a6291acdd55e7cde6fe69c",
            ),
        ] {
            assert_eq!(hex(&normal[step]), point, "normal step {step}");
        }
        for (step, point) in [
            (
                0,
                "028e0934fe2dac513b375c995d2804faa765ed946f8f251ddc3c9c41eed88c61c3",
            ),
            (
                120,
                "020b9f00147688bd81fa89011a89bdabce18792c4f70841b94f83ef676479d37ae",
            ),
            (
                300,
                "0369b1e0cd4952fe15199e6906916a408f8c810710204bbb2e3beb154946a87bd0",
            ),
        ] {
            assert_eq!(hex(&stress[step]), point, "stress step {step}");
        }
        set.verify_grids_disjoint(&terms)
            .expect("1.5x tier grids are disjoint");

        // The 2x side carries the same tail commitment: steps 301,
        // tail_outcomes 2, and the re-pinned set id above.
        let two_x = vector_set();
        assert_eq!(two_x.leverage_class, LeverageClass::TwoX);
        assert!(two_x.canonical_json().contains(
            "\"grid\":{\"range_max_bps\":20000,\"range_min_bps\":5000,\
             \"step_bps\":50,\"steps\":301,\"tail_outcomes\":2}"
        ));
        assert_eq!(
            two_x.oracle_set_id_hex(),
            "54c696a460c58890c7e0c935f819609a777e217942a33d523baf987f023e5672"
        );
    }

    #[test]
    fn class_mismatch_between_set_and_terms_refuses_in_both_directions() {
        let terms_1_5x = satusd_1_5x_prototype();
        let terms_2x = satusd_prototype();
        // A 2x set naming the 1.5x vault id exactly: right vault,
        // currency, and maturity, wrong announced grid. Refused by
        // class, and every grid consumer inherits it.
        let mut two_x_set = vector_set();
        two_x_set.vault_id = terms_1_5x.vault_id;
        let err = two_x_set.validate_for_terms(&terms_1_5x).unwrap_err();
        assert!(err.contains("leverage class"), "{err}");
        assert!(two_x_set
            .adaptor_grid(&terms_1_5x, OracleTier::Normal)
            .is_err());
        assert!(two_x_set.verify_grids_disjoint(&terms_1_5x).is_err());
        // The mirror: a 1.5x set naming the 2x vault.
        let mut one_5_set = vector_set_1_5x();
        one_5_set.vault_id = terms_2x.vault_id;
        let err = one_5_set.validate_for_terms(&terms_2x).unwrap_err();
        assert!(err.contains("leverage class"), "{err}");
        assert!(one_5_set
            .adaptor_grid(&terms_2x, OracleTier::Stress)
            .is_err());
        // Crossed as built, too -- and named as a class mismatch,
        // not masked as a foreign vault id.
        assert!(vector_set_1_5x()
            .validate_for_terms(&terms_2x)
            .unwrap_err()
            .contains("leverage class"));
        assert!(vector_set()
            .validate_for_terms(&terms_1_5x)
            .unwrap_err()
            .contains("leverage class"));
        // The class is inside the hashed announcement: editing the
        // field alone moves the set id, so a pinned id cannot be
        // re-read as the other class.
        let mut edited = vector_set_1_5x();
        edited.leverage_class = LeverageClass::TwoX;
        assert_ne!(edited.oracle_set_id(), vector_set_1_5x().oracle_set_id());
    }
    #[test]
    fn grid_v2_descriptor_bytes_match_python_and_version_is_bound() {
        // Byte-identical to json.dumps(grid_v2_descriptor(cls),
        // sort_keys=True, separators=(",", ":")) in
        // prototype/oracle/grid_v2.py; no step_bps, table hash pinned.
        let mut set = vector_set();
        set.grid_version = GridVersion::V2Geometric;
        assert_eq!(set.grid_json(),
            "{\"grid_table_sha256\":\"859192070b6892987d5a3b1f30e71e7803b7c000c425624c719ed788494c45aa\",\"grid_version\":2,\"range_max_bps\":20000,\"range_min_bps\":5000,\"steps\":301,\"tail_outcomes\":2}");
        set.leverage_class = LeverageClass::OnePointFiveX;
        assert_eq!(set.grid_json(),
            "{\"grid_table_sha256\":\"1ba6c8bf0dc23eea46f9d2ef4b6b8887ad6a939a0dd17ff63fee2208ec901d30\",\"grid_version\":2,\"leverage_class\":\"1.5x\",\"range_max_bps\":20000,\"range_min_bps\":3333,\"steps\":301,\"tail_outcomes\":2}");
        // A v2-announcing set against v1 terms refuses by name.
        let mut mismatched = vector_set();
        mismatched.grid_version = GridVersion::V2Geometric;
        assert!(mismatched.validate_for_terms(&satusd_prototype()).is_err());
    }
}
