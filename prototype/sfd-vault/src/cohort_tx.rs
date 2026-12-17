//! Variable-length cohort pre-signing, transaction layer (slice
//! A15 sub-items 1 and 5; DECISIONS.md section 33; the grid and
//! plan are `crate::cohort`).
//!
//! What was missing: `crate::tx` pre-signs the fixed 301-step
//! per-vault grid, and every shape, encoding and verifier there
//! assumes 301. A cohort plan is not 301 of anything -- measured
//! on the pinned table it was 277-278 CETs per tier at 2x and
//! 359-360 at 1.5x, moving with entry price and class, and since
//! the cohort-tail council (`docs/cohort-tail-council.md`) it is
//! the whole table, 5,501 CETs a tier with both tails clamped --
//! so this module is the cohort twin of the
//! oracle-set flow, variable-length throughout:
//!
//! * [`CohortSet`]: the two pinned threshold-tier announcements
//!   of one (currency, daily maturity) cohort, no vault anywhere
//!   in it. Its `cohort_set_id` hashes the identical canonical
//!   announcement JSON as Python
//!   `threshold_cohort.cohort_set_id` (pinned by a cross-language
//!   vector below), so the driver, the operators and this crate
//!   name the same cohort. Schedule rules are re-derived, not
//!   trusted: 00:00 UTC maturity, announced at least 8 days
//!   ahead per tier, event id derived from currency and maturity,
//!   four distinct even-y points.
//! * The real two-party MuSig2 exchange
//!   ([`begin_cohort_signing`], [`CohortSigningSession::sign`],
//!   [`aggregate_cohort_signatures`]): each side holds only its
//!   own secret, both tier grids plus exactly one refund, secret
//!   nonces domain-separated by cohort set id, tier and bucket
//!   (and from every per-vault nonce stream), counterparty
//!   nonces refused if incomplete, repeated across tiers, or
//!   copied. [`presign_cohort_setup`] is the both-secrets
//!   prototype convenience, built by running the two real
//!   sessions, so it cannot drift from the exchange it shortcuts.
//! * Tier locktimes exactly as the per-vault tiers (audit
//!   C2/P0-3): stress final at maturity, normal an hour later,
//!   refund strictly after the normal locktime. CET transactions,
//!   the dust/floor fee rule, sighashes and the refund are the
//!   `crate::tx` primitives unchanged; only the payout rows and
//!   adaptor points are the cohort's (bucket representatives,
//!   `T_k = R + e_k*P` over the vault-id-free bucket message).
//! * Secret-free receiving gates
//!   ([`verify_presigned_cohort_cets`],
//!   [`verify_completed_cohort_cet`]) that re-derive the plan,
//!   points, transactions and fees from the terms and the pinned
//!   cohort set and trust nothing in the received set: truncated
//!   or extended sets, off-table, duplicated or mis-ordered
//!   buckets, tampered payouts, a point from another event,
//!   currency, maturity or tier, and invalid signatures are all
//!   refused by name.
//! * Storage/wire encoding with its own magic and version
//!   (`SFDC`, version 1; the per-vault `SFD1` kinds are untouched
//!   and neither decoder accepts the other's bytes). The encoded
//!   CET count is carried explicitly and must equal the
//!   re-derived plan length, the buffer must be the exact length
//!   that plan implies, and each pre-signed record names its
//!   bucket so a stored off-table, duplicated or re-ordered
//!   record refuses at load. Payouts, points and transactions are
//!   not stored at all -- they are rebuilt, so a tampered payout
//!   is unrepresentable in the blob (the in-memory gate refuses
//!   it where it is representable).
//! * [`complete_cohort_cet`]: the settlement step a regtest (or a
//!   keeper) runs with the attestation secret aggregated from
//!   threshold shares -- public once revealed, no party secret.
//!
//! Privacy, precisely: the oracle tiers attest a public bucket
//! and cannot single out a vault; funding amounts and timing
//! stay public on chain, and that is not anonymity. This crate
//! proves the cryptography and the gates offline; it does not
//! prove operator independence, transport, or that a cohort CET
//! confirms under consensus (the regtest spend is its own step,
//! and the API here is what it calls).
//!
//! Signet/test only. No mainnet, no real funds, no token.

use std::collections::HashSet;

use bitcoin::hashes::Hash;
use bitcoin::{OutPoint, Transaction, TxOut};
use musig2::adaptor::{
    aggregate_partial_signatures as aggregate_adaptor_partials,
    sign_partial as sign_partial_adaptor, verify_partial as verify_partial_adaptor,
};
use musig2::secp::{MaybeScalar, Point, Scalar};
use musig2::{
    aggregate_partial_signatures as aggregate_plain_partials, sign_partial as sign_partial_plain,
    verify_partial as verify_partial_plain, AdaptorSignature, AggNonce, BinaryEncoding,
    LiftedSignature, PartialSignature, PubNonce, SecNonce,
};
use secp256k1::{PublicKey, Secp256k1, SecretKey, XOnlyPublicKey};
use sha2::{Digest, Sha256};

use crate::adaptor::{adapt_cet_signature_bytes, verify_cet_adaptor_point, verify_cet_signature};
use crate::cet::CetPayout;
use crate::cohort::{cohort_adaptor_point, vault_cet_plan, CohortCet};
use crate::oracle_set::{tier_cet_locktime, OracleTier, ORACLE_PARTICIPANTS};
use crate::terms::{Currency, VaultTerms};
use crate::tx::{
    cet_effective_fee_sats, cet_sighash, cet_tx_with_locktime, check_funding_txout_is_vaults,
    check_oracle_announcement_keys, check_tier_refund_window, expected_funding_txout, party_name,
    party_tag, refund_tx, terms_party_keys, tweaked_aggregate_pubkey, tweaked_key_agg_context,
    verify_signed_refund, RollParty, TxError, P2TR_DUST_SATS,
};

/// Seconds in the cohort schedule's day (Python `threshold_cohort.DAY`).
pub const COHORT_DAY_SECONDS: u64 = 86_400;
/// A cohort is announced at least this many days before maturity
/// (Python `MIN_LEAD_DAYS`): a short-lead cohort cannot serve a
/// weekly vault and invites per-vault events back.
pub const COHORT_MIN_LEAD_DAYS: u64 = 8;
/// Cohort encoding magic. Deliberately not the per-vault `SFD1`:
/// neither decoder may accept the other's bytes by accident.
pub const COHORT_ENCODING_MAGIC: &[u8; 4] = b"SFDC";
/// Cohort encoding version, carried in every message.
pub const COHORT_ENCODING_VERSION: u8 = 1;

const KIND_PUBNONCES: u8 = 1;
const KIND_PARTIALS: u8 = 2;
const KIND_PRESIGNED: u8 = 3;

fn currency_code(currency: Currency) -> &'static str {
    match currency {
        Currency::Usd => "USD",
        Currency::Eur => "EUR",
        Currency::Brl => "BRL",
    }
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// One tier's pinned cohort announcement keys and its own
/// announcement time. Per-tier `announced_at` is load-bearing:
/// the Python tiers are announced as two events and their times
/// may differ, and `cohort_set_id` hashes both, so one shared
/// field here could not reproduce the id of a real set.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CohortTierAnnouncement {
    pub tier: OracleTier,
    /// Tier oracle public key, 33-byte even-y compressed.
    pub oracle_pubkey: [u8; 33],
    /// The tier's fresh cohort-nonce point, 33-byte even-y compressed.
    pub nonce_pubkey: [u8; 33],
    /// When this tier announced the cohort, Unix seconds.
    pub announced_at: u64,
}

/// The pinned pair of tier announcements for one cohort: one
/// currency, one daily maturity, no vault id, no entry price, no
/// notional, no party -- that absence is the A15 point, and the
/// type makes a vault field unrepresentable rather than merely
/// refused.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CohortSet {
    pub currency: Currency,
    /// Cohort maturity, Unix seconds, 00:00 UTC.
    pub maturity: u64,
    pub normal: CohortTierAnnouncement,
    pub stress: CohortTierAnnouncement,
}

impl CohortSet {
    /// Build and validate a cohort set (see `validate`).
    pub fn new(
        currency: Currency,
        maturity: u64,
        normal: CohortTierAnnouncement,
        stress: CohortTierAnnouncement,
    ) -> Result<Self, TxError> {
        let set = Self {
            currency,
            maturity,
            normal,
            stress,
        };
        set.validate()?;
        Ok(set)
    }

    /// The derived event id, Python `cohort_event_id` exactly:
    /// one cohort, one name. Never caller-supplied, so two
    /// announcements cannot claim one cohort under two names.
    pub fn event_id(&self) -> String {
        format!(
            "sfd-cohort-{}-{}",
            currency_code(self.currency),
            self.maturity
        )
    }

    pub fn announcement(&self, tier: OracleTier) -> &CohortTierAnnouncement {
        match tier {
            OracleTier::Normal => &self.normal,
            OracleTier::Stress => &self.stress,
        }
    }

    /// Schedule and key rules, re-derived (the Python
    /// `verify_cohort_set` rules that apply to these fields):
    /// daily 00:00 UTC maturity, each tier in its own slot and
    /// announced at least [`COHORT_MIN_LEAD_DAYS`] days ahead,
    /// four distinct even-y compressed points (a nonce shared
    /// across tiers would let two reveals leak a tier key; a
    /// nonce equal to its tier key exposes that key in the
    /// reveal itself).
    pub fn validate(&self) -> Result<(), TxError> {
        if self.maturity == 0 || self.maturity % COHORT_DAY_SECONDS != 0 {
            return Err(TxError::InvalidTransaction(format!(
                "cohort maturity {} is not a 00:00 UTC daily cohort",
                self.maturity
            )));
        }
        for tier in [OracleTier::Normal, OracleTier::Stress] {
            let ann = self.announcement(tier);
            if ann.tier != tier {
                return Err(TxError::InvalidKeys(format!(
                    "{} slot holds a {} announcement",
                    tier.name(),
                    ann.tier.name()
                )));
            }
            if ann.announced_at == 0
                || self.maturity.saturating_sub(ann.announced_at)
                    < COHORT_MIN_LEAD_DAYS * COHORT_DAY_SECONDS
            {
                return Err(TxError::InvalidTransaction(format!(
                    "{} tier announced less than {COHORT_MIN_LEAD_DAYS} days \
                     before maturity; a short-lead cohort cannot serve a \
                     weekly vault and invites per-vault events back",
                    tier.name()
                )));
            }
            let oracle_pk = PublicKey::from_slice(&ann.oracle_pubkey).map_err(|e| {
                TxError::InvalidKeys(format!("bad {} oracle key: {e}", tier.name()))
            })?;
            let nonce_pk = PublicKey::from_slice(&ann.nonce_pubkey)
                .map_err(|e| TxError::InvalidKeys(format!("bad {} nonce key: {e}", tier.name())))?;
            check_oracle_announcement_keys(&oracle_pk, &nonce_pk)?;
        }
        let points = [
            self.normal.oracle_pubkey,
            self.normal.nonce_pubkey,
            self.stress.oracle_pubkey,
            self.stress.nonce_pubkey,
        ];
        if points.iter().collect::<HashSet<_>>().len() != 4 {
            return Err(TxError::InvalidKeys(
                "tier keys/cohort nonces are not four distinct points".to_string(),
            ));
        }
        Ok(())
    }

    /// The set must be this vault's cohort: same currency and the
    /// vault's own maturity. A vault whose maturity is not a
    /// daily cohort maturity has no cohort -- refused here by
    /// name (standardized maturity is the price of the privacy,
    /// DECISIONS.md section 33), never silently re-timed.
    pub fn validate_for_terms(&self, terms: &VaultTerms) -> Result<(), TxError> {
        self.validate()?;
        terms.validate().map_err(|e| {
            TxError::InvalidTransaction(format!("vault terms are not self-consistent: {e}"))
        })?;
        if self.currency != terms.currency {
            return Err(TxError::InvalidTransaction(format!(
                "cohort currency {} is not the vault's {}",
                currency_code(self.currency),
                currency_code(terms.currency)
            )));
        }
        if self.maturity != terms.maturity {
            return Err(TxError::InvalidTransaction(format!(
                "cohort maturity {} is not the vault's maturity {}; a cohort \
                 vault matures at its cohort's 00:00 UTC, so its terms are \
                 created exactly one week before that maturity",
                self.maturity, terms.maturity
            )));
        }
        Ok(())
    }

    /// Canonical announcement JSON, byte-identical to what Python
    /// `threshold_cohort.cohort_set_id` hashes: `json.dumps` of
    /// `{tier: announcement}` with sorted keys and compact
    /// separators. The grid descriptor is the 50 bp cohort grid
    /// (`cohort_attestation.GRID_DESCRIPTOR`); it names no band
    /// and no class, because the bucket grid is global and the
    /// band is the vault's own business -- a 1.5x and a 2x vault
    /// in one cohort pin the same set id, which is exactly the
    /// non-singling-out property.
    pub fn canonical_json(&self) -> String {
        let ann = |a: &CohortTierAnnouncement| {
            format!(
                "{{\"announced_at\":{},\"currency\":\"{}\",\"event_id\":\"{}\",\
                 \"grid\":{{\"base_cents\":1,\"bucket_bps\":50,\"midpoint_bps\":25}},\
                 \"kind\":\"sfd_threshold_cohort_announcement\",\"maturity\":{},\
                 \"nonce_pubkey\":\"{}\",\"oracle_pubkey\":\"{}\",\"participants\":{},\
                 \"threshold\":{},\"tier\":\"{}\",\"version\":1}}",
                a.announced_at,
                currency_code(self.currency),
                self.event_id(),
                self.maturity,
                hex(&a.nonce_pubkey),
                hex(&a.oracle_pubkey),
                ORACLE_PARTICIPANTS,
                a.tier.threshold(),
                a.tier.name(),
            )
        };
        format!(
            "{{\"normal\":{},\"stress\":{}}}",
            ann(&self.normal),
            ann(&self.stress)
        )
    }

    /// SHA-256 of the canonical JSON -- what a vault pins at
    /// funding instead of a per-vault oracle set, identical to
    /// Python `threshold_cohort.cohort_set_id`.
    pub fn cohort_set_id(&self) -> [u8; 32] {
        Sha256::digest(self.canonical_json().as_bytes()).into()
    }

    pub fn cohort_set_id_hex(&self) -> String {
        hex(&self.cohort_set_id())
    }
}

/// The agreed public parameters of one vault's cohort setup,
/// bundled so no caller can cross-wire a fee or a locktime
/// between vaults. The funding output itself is never a
/// parameter: it is derived from the terms (the class total to
/// the vault's own Taproot script) everywhere, so no path here
/// can sign against an output the wallets did not agree to fund.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CohortSetupParameters {
    pub funding_outpoint: OutPoint,
    /// Agreed CET fee, satoshis (the effective fee per CET is
    /// `crate::tx::cet_effective_fee_sats`).
    pub cet_fee_sats: u64,
    pub refund_locktime: u32,
    pub refund_user_fee_sats: u64,
    pub refund_hp_fee_sats: u64,
}

/// One pre-signed cohort CET: the plan row, the unsigned
/// transaction, its adaptor signature under that bucket's tier
/// point, and the effective fee the transaction carries.
#[derive(Debug, Clone)]
pub struct PresignedCohortCet {
    pub cet: CohortCet,
    pub tx: Transaction,
    pub adaptor_sig: AdaptorSignature,
    pub adaptor_point: [u8; 33],
    pub fee_sats: u64,
}

/// Both verified tier grids, the co-signed refund, and the
/// public parameters they were rebuilt from.
#[derive(Debug, Clone)]
pub struct CohortPresignedSetup {
    pub normal: Vec<PresignedCohortCet>,
    pub stress: Vec<PresignedCohortCet>,
    pub refund: Transaction,
    pub refund_sig: LiftedSignature,
    pub cohort_set_id: [u8; 32],
    pub parameters: CohortSetupParameters,
}

impl CohortPresignedSetup {
    pub fn tier(&self, tier: OracleTier) -> &[PresignedCohortCet] {
        match tier {
            OracleTier::Normal => &self.normal,
            OracleTier::Stress => &self.stress,
        }
    }

    /// The pre-signed CET for an attested bucket, `None` when the
    /// bucket is outside the pinned table (no CET exists there,
    /// by design -- the refund timelock is the exit).
    pub fn cet(&self, tier: OracleTier, bucket: u32) -> Option<&PresignedCohortCet> {
        self.tier(tier).iter().find(|c| c.cet.bucket == bucket)
    }
}

/// One party's public MuSig2 nonces: one per plan bucket in each
/// tier (plan order, variable length) plus one for the refund.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CohortPubNonces {
    pub normal: Vec<[u8; 66]>,
    pub stress: Vec<[u8; 66]>,
    pub refund: [u8; 66],
}

/// One party's partial signatures, same shape as the nonces.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CohortPartialSignatures {
    pub normal: Vec<[u8; 32]>,
    pub stress: Vec<[u8; 32]>,
    pub refund: [u8; 32],
}

fn plan(terms: &VaultTerms) -> Result<Vec<CohortCet>, TxError> {
    vault_cet_plan(terms).map_err(|e| TxError::InvalidTransaction(e.to_string()))
}

/// The `crate::tx` CET builder reads only the satoshi split of a
/// payout row; this adapts a cohort row to that shape privately.
/// `step` carries the bucket and `price_bps` a rounded label --
/// neither is read back as a grid step anywhere, and the type
/// never leaves this module.
fn payout_row(terms: &VaultTerms, cet: &CohortCet) -> CetPayout {
    CetPayout {
        step: cet.bucket,
        price_bps: ((cet.price_cents as u128 * 10_000 + terms.p0_cents as u128 / 2)
            / terms.p0_cents as u128) as u32,
        price_cents: cet.price_cents,
        user_sats: cet.user_sats,
        hp_sats: cet.hp_sats,
    }
}

struct TierInput {
    cet: CohortCet,
    tx: Transaction,
    sighash: [u8; 32],
    adaptor_point: [u8; 33],
    fee_sats: u64,
}

/// Rebuild one tier's signing inputs from the terms and the
/// pinned set alone. Conservation is asserted per CET, in the
/// crate's convention: the payout row splits the whole class
/// total (`user + hp == total`, the fee is not a third share of
/// the row), and the transaction's outputs plus its effective
/// fee equal that total exactly.
fn tier_inputs(
    set: &CohortSet,
    tier: OracleTier,
    terms: &VaultTerms,
    params: &CohortSetupParameters,
    funding_txout: &TxOut,
) -> Result<Vec<TierInput>, TxError> {
    let ann = set.announcement(tier);
    let oracle_pk = PublicKey::from_slice(&ann.oracle_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad {} oracle key: {e}", tier.name())))?;
    let nonce_pk = PublicKey::from_slice(&ann.nonce_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad {} nonce key: {e}", tier.name())))?;
    let locktime = tier_cet_locktime(tier, terms.maturity)
        .map_err(|e| TxError::InvalidTransaction(e.to_string()))?;
    let event_id = set.event_id();
    let mut inputs = Vec::new();
    for cet in plan(terms)? {
        assert_eq!(
            cet.user_sats + cet.hp_sats,
            terms.total_sats(),
            "cohort payout row does not split the class total"
        );
        let adaptor_point = cohort_adaptor_point(
            &oracle_pk,
            &nonce_pk,
            &event_id,
            set.currency,
            set.maturity,
            cet.bucket,
        )
        .ok_or_else(|| {
            TxError::InvalidKeys(format!(
                "{} outcome point is infinity at bucket {}",
                tier.name(),
                cet.bucket
            ))
        })?;
        let row = payout_row(terms, &cet);
        let fee_sats = cet_effective_fee_sats(&row, params.cet_fee_sats);
        let tx = cet_tx_with_locktime(
            params.funding_outpoint,
            funding_txout,
            &row,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            fee_sats,
            locktime,
        )?;
        let outputs: u64 = tx.output.iter().map(|o| o.value.to_sat()).sum();
        assert_eq!(
            outputs + fee_sats,
            terms.total_sats(),
            "cohort CET outputs plus effective fee do not conserve the class total"
        );
        let sighash = cet_sighash(&tx, funding_txout)?;
        inputs.push(TierInput {
            cet,
            tx,
            sighash,
            adaptor_point,
            fee_sats,
        });
    }
    Ok(inputs)
}

/// Both tiers' inputs, with the set-level rules checked first:
/// the set is this vault's cohort, the refund sits strictly
/// after the normal locktime and builds, and no adaptor point is
/// shared within or across tiers (a shared point would let one
/// reveal complete two buckets, or the normal tier complete a
/// stress CET inside the priority window).
fn setup_inputs(
    set: &CohortSet,
    terms: &VaultTerms,
    params: &CohortSetupParameters,
) -> Result<(TxOut, Vec<TierInput>, Vec<TierInput>), TxError> {
    set.validate_for_terms(terms)?;
    check_tier_refund_window(terms, params.refund_locktime)?;
    let funding_txout = expected_funding_txout(terms)?;
    refund_tx(
        terms,
        params.funding_outpoint,
        &funding_txout,
        params.refund_locktime,
        params.refund_user_fee_sats,
        params.refund_hp_fee_sats,
    )?;
    let normal = tier_inputs(set, OracleTier::Normal, terms, params, &funding_txout)?;
    let stress = tier_inputs(set, OracleTier::Stress, terms, params, &funding_txout)?;
    let mut seen = HashSet::new();
    for input in normal.iter().chain(stress.iter()) {
        if !seen.insert(input.adaptor_point) {
            return Err(TxError::InvalidKeys(format!(
                "cohort adaptor point at bucket {} repeats another bucket's \
                 or tier's point; one reveal must complete exactly one CET \
                 per vault",
                input.cet.bucket
            )));
        }
    }
    Ok((funding_txout, normal, stress))
}

/// One tier's inputs with the set-level checks that do not need
/// the other tier (settlement re-derives only the tier it spends;
/// cross-tier disjointness was the setup gate's job, before
/// funding).
fn one_tier_inputs(
    set: &CohortSet,
    tier: OracleTier,
    terms: &VaultTerms,
    params: &CohortSetupParameters,
) -> Result<(TxOut, Vec<TierInput>), TxError> {
    set.validate_for_terms(terms)?;
    check_tier_refund_window(terms, params.refund_locktime)?;
    let funding_txout = expected_funding_txout(terms)?;
    let inputs = tier_inputs(set, tier, terms, params, &funding_txout)?;
    Ok((funding_txout, inputs))
}

fn refund_of(
    terms: &VaultTerms,
    params: &CohortSetupParameters,
    funding_txout: &TxOut,
) -> Result<Transaction, TxError> {
    refund_tx(
        terms,
        params.funding_outpoint,
        funding_txout,
        params.refund_locktime,
        params.refund_user_fee_sats,
        params.refund_hp_fee_sats,
    )
}

/// Validate a received public-nonce set as one set against the
/// re-derived plan length: both tiers complete, every nonce a
/// valid pair of points, none repeated anywhere (the cross-tier
/// repeat is the same MuSig2 key-leak shape as a repeat inside
/// one tier).
fn parse_pubnonces(
    nonces: &CohortPubNonces,
    whose: &str,
    plan_len: usize,
) -> Result<(Vec<PubNonce>, Vec<PubNonce>, PubNonce), TxError> {
    let mut seen = HashSet::new();
    let mut tiers = Vec::new();
    for (tier, grid) in [("normal", &nonces.normal), ("stress", &nonces.stress)] {
        if grid.len() != plan_len {
            return Err(TxError::InvalidTransaction(format!(
                "{whose} cohort public nonces hold {} {tier} CET nonces, \
                 this vault's plan needs {plan_len}",
                grid.len()
            )));
        }
        let mut parsed = Vec::with_capacity(grid.len());
        for (i, bytes) in grid.iter().enumerate() {
            if !seen.insert(*bytes) {
                return Err(TxError::InvalidKeys(format!(
                    "{whose} cohort public nonce at {tier} position {i} repeats \
                     an earlier nonce (cross-tier repeats included)"
                )));
            }
            parsed.push(PubNonce::from_bytes(bytes).map_err(|e| {
                TxError::InvalidKeys(format!(
                    "{whose} cohort public nonce at {tier} position {i} is invalid: {e}"
                ))
            })?);
        }
        tiers.push(parsed);
    }
    if !seen.insert(nonces.refund) {
        return Err(TxError::InvalidKeys(format!(
            "{whose} cohort refund public nonce repeats a CET nonce"
        )));
    }
    let refund = PubNonce::from_bytes(&nonces.refund).map_err(|e| {
        TxError::InvalidKeys(format!(
            "{whose} cohort refund public nonce is invalid: {e}"
        ))
    })?;
    let stress = tiers.pop().expect("two tiers parsed");
    let normal = tiers.pop().expect("two tiers parsed");
    Ok((normal, stress, refund))
}

fn check_partial_scalars(
    whose: &str,
    partials: &CohortPartialSignatures,
    plan_len: usize,
) -> Result<(), TxError> {
    for (tier, grid) in [("normal", &partials.normal), ("stress", &partials.stress)] {
        if grid.len() != plan_len {
            return Err(TxError::InvalidTransaction(format!(
                "{whose} cohort partial signatures hold {} {tier} CET partials, \
                 this vault's plan needs {plan_len}",
                grid.len()
            )));
        }
        for (i, bytes) in grid.iter().enumerate() {
            MaybeScalar::from_slice(bytes).map_err(|e| {
                TxError::InvalidKeys(format!(
                    "{whose} cohort {tier} position {i} partial signature is invalid: {e}"
                ))
            })?;
        }
    }
    MaybeScalar::from_slice(&partials.refund).map_err(|e| {
        TxError::InvalidKeys(format!(
            "{whose} cohort refund partial signature is invalid: {e}"
        ))
    })?;
    Ok(())
}

/// One party's half of the cohort co-signing: only its own
/// secret, bound at creation to the terms, the pinned cohort set
/// and the agreed parameters, so the counterparty's only input
/// is public nonces and it cannot get this party to partial-sign
/// a different band, split, fee, cohort or refund by handing it
/// different bytes. `sign` consumes the session; the master seed
/// must still be fresh secret randomness per vault/session, as
/// everywhere in this crate.
pub struct CohortSigningSession {
    party: RollParty,
    sk: SecretKey,
    set: CohortSet,
    terms: VaultTerms,
    parameters: CohortSetupParameters,
    normal_secnonces: Vec<SecNonce>,
    stress_secnonces: Vec<SecNonce>,
    refund_secnonce: SecNonce,
    own_pubnonces: CohortPubNonces,
}

/// Begin one party's cohort signing session. Everything signable
/// is checked before any nonce exists: the set is this vault's
/// cohort, the grids are disjoint, the refund builds after the
/// normal locktime, and the secret is the terms' key for the
/// claimed role.
///
/// Secret nonces derive as `SHA-256(domain || seed || vault_id ||
/// cohort_set_id || tier || bucket)`: bound to the cohort set id
/// (a re-announced cohort under fresh nonces is a different
/// stream), the tier (the tiers share buckets and differ only in
/// point and locktime), and a cohort-only domain (never the
/// per-vault `sfd-cet-nonce-seed-v1` stream, whose steps could
/// otherwise collide with bucket numbers under one master seed).
pub fn begin_cohort_signing(
    party: RollParty,
    sk: &SecretKey,
    set: &CohortSet,
    terms: &VaultTerms,
    parameters: &CohortSetupParameters,
    seed: [u8; 32],
) -> Result<(CohortSigningSession, CohortPubNonces), TxError> {
    let (_funding, normal, stress) = setup_inputs(set, terms, parameters)?;
    let (role_name, role_pubkey) = match party {
        RollParty::User => ("user", terms.user_pubkey),
        RollParty::Hp => ("HP", terms.hp_pubkey),
    };
    let own_pk = PublicKey::from_secret_key(&Secp256k1::new(), sk);
    if own_pk.serialize() != role_pubkey {
        return Err(TxError::InvalidKeys(format!(
            "{role_name} secret does not match the {role_name} key in the terms"
        )));
    }
    let set_id = set.cohort_set_id();
    let derive = |domain: &[u8], tier: u8, bucket: u32| -> [u8; 32] {
        let mut hasher = Sha256::new();
        hasher.update(domain);
        hasher.update(seed);
        hasher.update(terms.vault_id);
        hasher.update(set_id);
        hasher.update([tier]);
        hasher.update(bucket.to_be_bytes());
        hasher.finalize().into()
    };
    let secnonces = |inputs: &[TierInput], tier: u8| -> Vec<SecNonce> {
        inputs
            .iter()
            .map(|i| {
                SecNonce::build_with_pubkey(
                    derive(b"sfd-cohort-cet-nonce-seed-v1", tier, i.cet.bucket),
                    own_pk,
                )
                .build()
            })
            .collect()
    };
    let normal_secnonces = secnonces(&normal, 0);
    let stress_secnonces = secnonces(&stress, 1);
    let refund_secnonce =
        SecNonce::build_with_pubkey(derive(b"sfd-cohort-refund-nonce-seed-v1", 2, 0), own_pk)
            .build();
    let own_pubnonces = CohortPubNonces {
        normal: normal_secnonces
            .iter()
            .map(|n| n.public_nonce().serialize())
            .collect(),
        stress: stress_secnonces
            .iter()
            .map(|n| n.public_nonce().serialize())
            .collect(),
        refund: refund_secnonce.public_nonce().serialize(),
    };
    // Guard against a future derivation change, not an expected path.
    parse_pubnonces(&own_pubnonces, "own", normal.len())?;
    let session = CohortSigningSession {
        party,
        sk: *sk,
        set: set.clone(),
        terms: terms.clone(),
        parameters: *parameters,
        normal_secnonces,
        stress_secnonces,
        refund_secnonce,
        own_pubnonces: own_pubnonces.clone(),
    };
    Ok((session, own_pubnonces))
}

impl CohortSigningSession {
    pub fn pubnonces(&self) -> CohortPubNonces {
        self.own_pubnonces.clone()
    }

    /// This party's partial signatures against the counterparty's
    /// public nonces, consuming the session. Every sighash and
    /// point is re-derived from the bound terms and set; the
    /// counterparty's nonces must be the full plan in both tiers,
    /// valid, unrepeated, and not a copy of this party's own.
    /// Each partial is verified before it is returned.
    pub fn sign(self, counterparty: &CohortPubNonces) -> Result<CohortPartialSignatures, TxError> {
        let (funding_txout, normal, stress) =
            setup_inputs(&self.set, &self.terms, &self.parameters)?;
        let (counter_normal, counter_stress, counter_refund) =
            parse_pubnonces(counterparty, "counterparty", normal.len())?;
        let own_set: HashSet<[u8; 66]> = self
            .own_pubnonces
            .normal
            .iter()
            .chain(self.own_pubnonces.stress.iter())
            .copied()
            .chain([self.own_pubnonces.refund])
            .collect();
        for bytes in counterparty
            .normal
            .iter()
            .chain(counterparty.stress.iter())
            .chain([&counterparty.refund])
        {
            if own_set.contains(bytes) {
                return Err(TxError::InvalidKeys(
                    "counterparty cohort public nonce copies this party's own nonce".to_string(),
                ));
            }
        }
        let (user_pk, hp_pk) = terms_party_keys(&self.terms)?;
        let own_pk = match self.party {
            RollParty::User => user_pk,
            RollParty::Hp => hp_pk,
        };
        let ctx = tweaked_key_agg_context(&user_pk, &hp_pk)?;
        let scalar: Scalar = self.sk.into();
        let sign_tier = |inputs: Vec<TierInput>,
                         secnonces: Vec<SecNonce>,
                         counter: &[PubNonce],
                         tier: &str|
         -> Result<Vec<[u8; 32]>, TxError> {
            let mut partials = Vec::with_capacity(inputs.len());
            for (input, (secnonce, counter_nonce)) in inputs
                .into_iter()
                .zip(secnonces.into_iter().zip(counter.iter()))
            {
                let own_nonce = secnonce.public_nonce();
                let aggnonce = AggNonce::sum([&own_nonce, counter_nonce]);
                let adaptor_pk = PublicKey::from_slice(&input.adaptor_point).map_err(|e| {
                    TxError::InvalidKeys(format!(
                        "bad adaptor point at {tier} bucket {}: {e}",
                        input.cet.bucket
                    ))
                })?;
                let adaptor_point: Point = adaptor_pk.into();
                let partial: PartialSignature = sign_partial_adaptor(
                    &ctx,
                    scalar,
                    secnonce,
                    &aggnonce,
                    adaptor_point,
                    input.sighash,
                )
                .map_err(|e| {
                    TxError::SigningFailed(format!(
                        "partial signing failed at {tier} bucket {}: {e:?}",
                        input.cet.bucket
                    ))
                })?;
                verify_partial_adaptor(
                    &ctx,
                    partial,
                    &aggnonce,
                    adaptor_point,
                    own_pk,
                    &own_nonce,
                    input.sighash,
                )
                .map_err(|e| {
                    TxError::SigningFailed(format!(
                        "own partial rejected at {tier} bucket {}: {e:?}",
                        input.cet.bucket
                    ))
                })?;
                partials.push(partial.serialize());
            }
            Ok(partials)
        };
        let normal_partials = sign_tier(normal, self.normal_secnonces, &counter_normal, "normal")?;
        let stress_partials = sign_tier(stress, self.stress_secnonces, &counter_stress, "stress")?;
        let refund = refund_of(&self.terms, &self.parameters, &funding_txout)?;
        let refund_sighash = cet_sighash(&refund, &funding_txout)?;
        let own_refund_nonce = self.refund_secnonce.public_nonce();
        let refund_aggnonce = AggNonce::sum([&own_refund_nonce, &counter_refund]);
        let refund_partial: PartialSignature = sign_partial_plain(
            &ctx,
            scalar,
            self.refund_secnonce,
            &refund_aggnonce,
            refund_sighash,
        )
        .map_err(|e| TxError::SigningFailed(format!("refund partial signing failed: {e:?}")))?;
        verify_partial_plain(
            &ctx,
            refund_partial,
            &refund_aggnonce,
            own_pk,
            &own_refund_nonce,
            refund_sighash,
        )
        .map_err(|e| TxError::SigningFailed(format!("own refund partial rejected: {e:?}")))?;
        Ok(CohortPartialSignatures {
            normal: normal_partials,
            stress: stress_partials,
            refund: refund_partial.serialize(),
        })
    }
}

/// Aggregate both parties' partials into both tier grids and the
/// co-signed refund, with no secrets. Every partial is verified
/// against its party's key and nonce before aggregation, the
/// nonce sets must be complete, unrepeated and disjoint, and the
/// result passes the secret-free receiving gates before it is
/// returned.
#[allow(clippy::too_many_arguments)]
pub fn aggregate_cohort_signatures(
    set: &CohortSet,
    terms: &VaultTerms,
    parameters: &CohortSetupParameters,
    user_pubnonces: &CohortPubNonces,
    hp_pubnonces: &CohortPubNonces,
    user_partials: &CohortPartialSignatures,
    hp_partials: &CohortPartialSignatures,
) -> Result<CohortPresignedSetup, TxError> {
    let (funding_txout, normal, stress) = setup_inputs(set, terms, parameters)?;
    let plan_len = normal.len();
    let (user_normal, user_stress, user_refund) =
        parse_pubnonces(user_pubnonces, "user", plan_len)?;
    let (hp_normal, hp_stress, hp_refund) = parse_pubnonces(hp_pubnonces, "HP", plan_len)?;
    let user_set: HashSet<[u8; 66]> = user_pubnonces
        .normal
        .iter()
        .chain(user_pubnonces.stress.iter())
        .copied()
        .chain([user_pubnonces.refund])
        .collect();
    for bytes in hp_pubnonces
        .normal
        .iter()
        .chain(hp_pubnonces.stress.iter())
        .chain([&hp_pubnonces.refund])
    {
        if user_set.contains(bytes) {
            return Err(TxError::InvalidKeys(
                "HP cohort public nonce copies a user public nonce".to_string(),
            ));
        }
    }
    check_partial_scalars("user", user_partials, plan_len)?;
    check_partial_scalars("HP", hp_partials, plan_len)?;
    let parse_partial =
        |bytes: &[u8; 32], whose: &str, what: &str| -> Result<PartialSignature, TxError> {
            MaybeScalar::from_slice(bytes).map_err(|e| {
                TxError::InvalidKeys(format!("{whose} {what} partial signature is invalid: {e}"))
            })
        };
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    let ctx = tweaked_key_agg_context(&user_pk, &hp_pk)?;
    let aggregate_tier = |inputs: Vec<TierInput>,
                          user_nonces: &[PubNonce],
                          hp_nonces: &[PubNonce],
                          user_grid: &[[u8; 32]],
                          hp_grid: &[[u8; 32]],
                          tier: &str|
     -> Result<Vec<PresignedCohortCet>, TxError> {
        let mut presigned = Vec::with_capacity(inputs.len());
        for (i, input) in inputs.into_iter().enumerate() {
            let aggnonce = AggNonce::sum([&user_nonces[i], &hp_nonces[i]]);
            let adaptor_pk = PublicKey::from_slice(&input.adaptor_point).map_err(|e| {
                TxError::InvalidKeys(format!(
                    "bad adaptor point at {tier} bucket {}: {e}",
                    input.cet.bucket
                ))
            })?;
            let adaptor_point: Point = adaptor_pk.into();
            let mut partials = Vec::with_capacity(2);
            for (whose, pk, nonce, bytes) in [
                ("user", user_pk, &user_nonces[i], &user_grid[i]),
                ("HP", hp_pk, &hp_nonces[i], &hp_grid[i]),
            ] {
                let partial =
                    parse_partial(bytes, whose, &format!("{tier} bucket {}", input.cet.bucket))?;
                verify_partial_adaptor(
                    &ctx,
                    partial,
                    &aggnonce,
                    adaptor_point,
                    pk,
                    nonce,
                    input.sighash,
                )
                .map_err(|e| {
                    TxError::SigningFailed(format!(
                        "{whose} partial rejected at {tier} bucket {}: {e:?}",
                        input.cet.bucket
                    ))
                })?;
                partials.push(partial);
            }
            let adaptor_sig =
                aggregate_adaptor_partials(&ctx, &aggnonce, adaptor_point, partials, input.sighash)
                    .map_err(|e| {
                        TxError::SigningFailed(format!(
                            "aggregation failed at {tier} bucket {}: {e:?}",
                            input.cet.bucket
                        ))
                    })?;
            presigned.push(PresignedCohortCet {
                cet: input.cet,
                tx: input.tx,
                adaptor_sig,
                adaptor_point: input.adaptor_point,
                fee_sats: input.fee_sats,
            });
        }
        Ok(presigned)
    };
    let normal_grid = aggregate_tier(
        normal,
        &user_normal,
        &hp_normal,
        &user_partials.normal,
        &hp_partials.normal,
        "normal",
    )?;
    let stress_grid = aggregate_tier(
        stress,
        &user_stress,
        &hp_stress,
        &user_partials.stress,
        &hp_partials.stress,
        "stress",
    )?;
    let refund = refund_of(terms, parameters, &funding_txout)?;
    let refund_sighash = cet_sighash(&refund, &funding_txout)?;
    let refund_aggnonce = AggNonce::sum([&user_refund, &hp_refund]);
    let mut refund_partials = Vec::with_capacity(2);
    for (whose, pk, nonce, bytes) in [
        ("user", user_pk, &user_refund, &user_partials.refund),
        ("HP", hp_pk, &hp_refund, &hp_partials.refund),
    ] {
        let partial = parse_partial(bytes, whose, "refund")?;
        verify_partial_plain(&ctx, partial, &refund_aggnonce, pk, nonce, refund_sighash).map_err(
            |e| TxError::SigningFailed(format!("{whose} refund partial rejected: {e:?}")),
        )?;
        refund_partials.push(partial);
    }
    let refund_sig = aggregate_plain_partials::<_, LiftedSignature>(
        &ctx,
        &refund_aggnonce,
        refund_partials,
        refund_sighash,
    )
    .map_err(|e| TxError::SigningFailed(format!("refund aggregation failed: {e:?}")))?;
    let setup = CohortPresignedSetup {
        normal: normal_grid,
        stress: stress_grid,
        refund,
        refund_sig,
        cohort_set_id: set.cohort_set_id(),
        parameters: *parameters,
    };
    verify_cohort_presigned_setup(&setup, set, terms)?;
    Ok(setup)
}

/// Both-secrets prototype convenience (regtest rehearsals, tests):
/// runs the two real sessions and the secret-free aggregation, so
/// the shortcut cannot drift from the exchange. A real setup
/// never holds both secrets in one process.
#[allow(clippy::too_many_arguments)]
pub fn presign_cohort_setup(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    set: &CohortSet,
    terms: &VaultTerms,
    parameters: &CohortSetupParameters,
    user_seed: [u8; 32],
    hp_seed: [u8; 32],
) -> Result<CohortPresignedSetup, TxError> {
    let (user_session, user_nonces) =
        begin_cohort_signing(RollParty::User, user_sk, set, terms, parameters, user_seed)?;
    let (hp_session, hp_nonces) =
        begin_cohort_signing(RollParty::Hp, hp_sk, set, terms, parameters, hp_seed)?;
    let user_partials = user_session.sign(&hp_nonces)?;
    let hp_partials = hp_session.sign(&user_nonces)?;
    aggregate_cohort_signatures(
        set,
        terms,
        parameters,
        &user_nonces,
        &hp_nonces,
        &user_partials,
        &hp_partials,
    )
}

/// The receiving gate for both cohort tier grids, with no secrets
/// at all. The plan, points, transactions and fees are re-derived
/// from the terms and the pinned set; the received grids must
/// hold exactly that plan in each tier, in order, no bucket
/// off the table, duplicated or missing, each payout, fee,
/// point and transaction equal to the re-derivation, and every
/// adaptor signature valid under the tweaked aggregate key. A
/// normal grid presented as stress (or a grid signed against
/// another cohort, currency or maturity) is refused by the point
/// and locktime checks. Nothing is partially accepted.
pub fn verify_presigned_cohort_cets(
    normal: &[PresignedCohortCet],
    stress: &[PresignedCohortCet],
    set: &CohortSet,
    terms: &VaultTerms,
    parameters: &CohortSetupParameters,
) -> Result<(), TxError> {
    // Fail fast on shape before rebuilding 11,002 adaptor points,
    // transactions and sighashes: a truncated, off-table,
    // duplicated, re-ordered or mis-paid grid refuses on the plan
    // alone, with the same names the full gate below uses. The
    // honest path still re-derives and verifies everything.
    let rows = plan(terms)?;
    for (tier, grid) in [("normal", normal), ("stress", stress)] {
        if grid.len() != rows.len() {
            return Err(TxError::InvalidTransaction(format!(
                "{tier} cohort grid holds {} CETs, this vault's plan needs {} \
                 (truncated and extended sets are both refused)",
                grid.len(),
                rows.len()
            )));
        }
        let table: HashSet<u32> = rows.iter().map(|r| r.bucket).collect();
        let mut seen = HashSet::new();
        for (i, (cet, row)) in grid.iter().zip(rows.iter()).enumerate() {
            if !table.contains(&cet.cet.bucket) {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort grid carries bucket {}, outside this \
                     vault's whole-table plan; no CET exists there",
                    cet.cet.bucket
                )));
            }
            if !seen.insert(cet.cet.bucket) {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort grid carries bucket {} twice",
                    cet.cet.bucket
                )));
            }
            if cet.cet.bucket != row.bucket {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort grid position {i} carries bucket {}, the \
                     plan order needs bucket {}",
                    cet.cet.bucket, row.bucket
                )));
            }
            if cet.cet != *row {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort CET at bucket {} carries payout {} / {} sats \
                     at {} cents, the plan row is {} / {} sats at {} cents",
                    cet.cet.bucket, cet.cet.user_sats, cet.cet.hp_sats,
                    cet.cet.price_cents, row.user_sats, row.hp_sats,
                    row.price_cents
                )));
            }
        }
    }
    let (funding_txout, normal_inputs, stress_inputs) = setup_inputs(set, terms, parameters)?;
    check_funding_txout_is_vaults(terms, &funding_txout)?;
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    let tweaked_pk = PublicKey::from_slice(&tweaked_aggregate_pubkey(&user_pk, &hp_pk)?)
        .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;
    for (tier, grid, inputs) in [
        ("normal", normal, &normal_inputs),
        ("stress", stress, &stress_inputs),
    ] {
        if grid.len() != inputs.len() {
            return Err(TxError::InvalidTransaction(format!(
                "{tier} cohort grid holds {} CETs, this vault's plan needs {} \
                 (truncated and extended sets are both refused)",
                grid.len(),
                inputs.len()
            )));
        }
        let band: HashSet<u32> = inputs.iter().map(|i| i.cet.bucket).collect();
        let mut seen = HashSet::new();
        for cet in grid {
            if !band.contains(&cet.cet.bucket) {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort grid carries bucket {}, outside this \
                     vault's whole-table plan; no CET exists there",
                    cet.cet.bucket
                )));
            }
            if !seen.insert(cet.cet.bucket) {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort grid carries bucket {} twice",
                    cet.cet.bucket
                )));
            }
        }
        for (i, (cet, input)) in grid.iter().zip(inputs.iter()).enumerate() {
            if cet.cet.bucket != input.cet.bucket {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort grid position {i} carries bucket {}, the \
                     plan order needs bucket {}",
                    cet.cet.bucket, input.cet.bucket
                )));
            }
            if cet.cet != input.cet {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort CET at bucket {} carries payout {} / {} sats \
                     at {} cents, the plan row is {} / {} sats at {} cents",
                    cet.cet.bucket,
                    cet.cet.user_sats,
                    cet.cet.hp_sats,
                    cet.cet.price_cents,
                    input.cet.user_sats,
                    input.cet.hp_sats,
                    input.cet.price_cents
                )));
            }
            if cet.fee_sats != input.fee_sats {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort CET at bucket {} records fee {} sats, \
                     expected {} (effective fee under the dust/floor rule)",
                    cet.cet.bucket, cet.fee_sats, input.fee_sats
                )));
            }
            if cet.adaptor_point != input.adaptor_point {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort CET at bucket {} is encrypted under the \
                     wrong adaptor point (another tier, event, currency, \
                     maturity or bucket)",
                    cet.cet.bucket
                )));
            }
            if cet.tx != input.tx {
                return Err(TxError::InvalidTransaction(format!(
                    "{tier} cohort CET transaction at bucket {} differs from \
                     the rebuilt CET (outpoint, locktime, scripts or amounts)",
                    cet.cet.bucket
                )));
            }
            verify_cet_adaptor_point(
                &tweaked_pk,
                &cet.adaptor_sig,
                &input.sighash,
                &cet.adaptor_point,
            )
            .map_err(|e| {
                TxError::SigningFailed(format!(
                    "{tier} pre-signed cohort CET at bucket {} failed \
                     verification: {e}",
                    cet.cet.bucket
                ))
            })?;
        }
    }
    Ok(())
}

/// The whole-setup receiving gate: both grids, the pinned set id,
/// and the co-signed refund (`crate::tx::verify_signed_refund`
/// unchanged -- the refund never knew which grid settled).
pub fn verify_cohort_presigned_setup(
    setup: &CohortPresignedSetup,
    set: &CohortSet,
    terms: &VaultTerms,
) -> Result<(), TxError> {
    if setup.cohort_set_id != set.cohort_set_id() {
        return Err(TxError::InvalidTransaction(
            "cohort setup is bound to a different cohort set id".to_string(),
        ));
    }
    verify_presigned_cohort_cets(&setup.normal, &setup.stress, set, terms, &setup.parameters)?;
    let funding_txout = expected_funding_txout(terms)?;
    verify_signed_refund(
        &setup.refund,
        &setup.refund_sig,
        terms,
        setup.parameters.funding_outpoint,
        &funding_txout,
        setup.parameters.refund_locktime,
        setup.parameters.refund_user_fee_sats,
        setup.parameters.refund_hp_fee_sats,
    )
}

// --- Encoding: SFDC version 1 ------------------------------------
//
// All integers big-endian, exact length, no optional or trailing
// fields. Header: magic 4 + version 1 + kind 1 + vault id 32 +
// cohort set id 32 + CET count 4 (the plan length, explicit so a
// lying count refuses by name instead of by arithmetic), then
// kind-specific fields. Kinds 1-2 (public nonces, partials) add
// the party role byte; kind 3 (pre-signed setup) adds the funding
// outpoint, fees and refund locktime, then one record per CET per
// tier (bucket 4 + adaptor signature 65) and the refund signature
// (64). No secret material anywhere.

fn header(kind: u8, terms: &VaultTerms, set: &CohortSet, count: usize) -> Vec<u8> {
    let mut out = Vec::new();
    out.extend_from_slice(COHORT_ENCODING_MAGIC);
    out.push(COHORT_ENCODING_VERSION);
    out.push(kind);
    out.extend_from_slice(&terms.vault_id);
    out.extend_from_slice(&set.cohort_set_id());
    out.extend_from_slice(&(count as u32).to_be_bytes());
    out
}

const HEADER_LEN: usize = 4 + 1 + 1 + 32 + 32 + 4;

fn check_header(
    bytes: &[u8],
    kind: u8,
    what: &str,
    terms: &VaultTerms,
    set: &CohortSet,
    plan_len: usize,
    expected_len: usize,
) -> Result<(), TxError> {
    if bytes.len() != expected_len {
        return Err(TxError::InvalidTransaction(format!(
            "{what} is {} bytes, the exact encoding for this vault's \
             {plan_len}-CET plan is {expected_len}",
            bytes.len()
        )));
    }
    if &bytes[..4] != COHORT_ENCODING_MAGIC {
        return Err(TxError::InvalidTransaction(format!(
            "{what} does not start with the SFDC cohort magic \
             (per-vault SFD1 bytes are not cohort bytes)"
        )));
    }
    if bytes[4] != COHORT_ENCODING_VERSION {
        return Err(TxError::InvalidTransaction(format!(
            "{what} carries cohort encoding version {}, expected \
             {COHORT_ENCODING_VERSION}",
            bytes[4]
        )));
    }
    if bytes[5] != kind {
        return Err(TxError::InvalidTransaction(format!(
            "{what} carries kind byte {}, expected {kind}",
            bytes[5]
        )));
    }
    if bytes[6..38] != terms.vault_id {
        return Err(TxError::InvalidTransaction(format!(
            "{what} is bound to a different vault id"
        )));
    }
    if bytes[38..70] != set.cohort_set_id() {
        return Err(TxError::InvalidTransaction(format!(
            "{what} is bound to a different cohort set id"
        )));
    }
    let count = u32::from_be_bytes(bytes[70..74].try_into().expect("4-byte count slice"));
    if count as usize != plan_len {
        return Err(TxError::InvalidTransaction(format!(
            "{what} encodes a CET count of {count}, this vault's \
             re-derived plan holds {plan_len}; the encoded length lies"
        )));
    }
    Ok(())
}

fn party_header(
    kind: u8,
    party: RollParty,
    terms: &VaultTerms,
    set: &CohortSet,
    count: usize,
) -> Vec<u8> {
    let mut out = header(kind, terms, set, count);
    out.push(party_tag(party));
    out
}

fn check_party_header(
    bytes: &[u8],
    kind: u8,
    what: &str,
    party: RollParty,
    terms: &VaultTerms,
    set: &CohortSet,
    plan_len: usize,
    expected_len: usize,
) -> Result<(), TxError> {
    check_header(bytes, kind, what, terms, set, plan_len, expected_len)?;
    if bytes[HEADER_LEN] != party_tag(party) {
        return Err(TxError::InvalidTransaction(format!(
            "{what} is bound to the other party's role, not the {}",
            party_name(party)
        )));
    }
    Ok(())
}

/// Encode one party's cohort public nonces (kind 1, round 1),
/// bound to this vault, cohort set, plan length and role.
pub fn encode_cohort_pubnonces(
    party: RollParty,
    terms: &VaultTerms,
    set: &CohortSet,
    nonces: &CohortPubNonces,
) -> Result<Vec<u8>, TxError> {
    set.validate_for_terms(terms)?;
    let plan_len = plan(terms)?.len();
    parse_pubnonces(nonces, party_name(party), plan_len)?;
    let mut out = party_header(KIND_PUBNONCES, party, terms, set, plan_len);
    for nonce in nonces
        .normal
        .iter()
        .chain(nonces.stress.iter())
        .chain([&nonces.refund])
    {
        out.extend_from_slice(nonce);
    }
    Ok(out)
}

pub fn decode_cohort_pubnonces(
    bytes: &[u8],
    party: RollParty,
    terms: &VaultTerms,
    set: &CohortSet,
) -> Result<CohortPubNonces, TxError> {
    set.validate_for_terms(terms)?;
    let plan_len = plan(terms)?.len();
    check_party_header(
        bytes,
        KIND_PUBNONCES,
        "cohort public-nonce message",
        party,
        terms,
        set,
        plan_len,
        HEADER_LEN + 1 + (2 * plan_len + 1) * 66,
    )?;
    let record = |i: usize| -> [u8; 66] {
        let start = HEADER_LEN + 1 + i * 66;
        bytes[start..start + 66]
            .try_into()
            .expect("66-byte nonce slice")
    };
    let nonces = CohortPubNonces {
        normal: (0..plan_len).map(record).collect(),
        stress: (0..plan_len).map(|i| record(plan_len + i)).collect(),
        refund: record(2 * plan_len),
    };
    parse_pubnonces(&nonces, party_name(party), plan_len)?;
    Ok(nonces)
}

/// Encode one party's cohort partial signatures (kind 2, round 2).
pub fn encode_cohort_partial_signatures(
    party: RollParty,
    terms: &VaultTerms,
    set: &CohortSet,
    partials: &CohortPartialSignatures,
) -> Result<Vec<u8>, TxError> {
    set.validate_for_terms(terms)?;
    let plan_len = plan(terms)?.len();
    check_partial_scalars(party_name(party), partials, plan_len)?;
    let mut out = party_header(KIND_PARTIALS, party, terms, set, plan_len);
    for partial in partials
        .normal
        .iter()
        .chain(partials.stress.iter())
        .chain([&partials.refund])
    {
        out.extend_from_slice(partial);
    }
    Ok(out)
}

pub fn decode_cohort_partial_signatures(
    bytes: &[u8],
    party: RollParty,
    terms: &VaultTerms,
    set: &CohortSet,
) -> Result<CohortPartialSignatures, TxError> {
    set.validate_for_terms(terms)?;
    let plan_len = plan(terms)?.len();
    check_party_header(
        bytes,
        KIND_PARTIALS,
        "cohort partial-signature message",
        party,
        terms,
        set,
        plan_len,
        HEADER_LEN + 1 + (2 * plan_len + 1) * 32,
    )?;
    let record = |i: usize| -> [u8; 32] {
        let start = HEADER_LEN + 1 + i * 32;
        bytes[start..start + 32]
            .try_into()
            .expect("32-byte partial slice")
    };
    let partials = CohortPartialSignatures {
        normal: (0..plan_len).map(record).collect(),
        stress: (0..plan_len).map(|i| record(plan_len + i)).collect(),
        refund: record(2 * plan_len),
    };
    check_partial_scalars(party_name(party), &partials, plan_len)?;
    Ok(partials)
}

/// Encode the aggregated cohort setup for storage before the
/// funding broadcast (kind 3). The setup is verified first: an
/// unverified grid or refund is refused rather than persisted as
/// if it were the agreed exit.
pub fn encode_cohort_presigned_setup(
    setup: &CohortPresignedSetup,
    terms: &VaultTerms,
    set: &CohortSet,
) -> Result<Vec<u8>, TxError> {
    verify_cohort_presigned_setup(setup, set, terms)?;
    let p = &setup.parameters;
    let mut out = header(KIND_PRESIGNED, terms, set, setup.normal.len());
    out.extend_from_slice(&p.funding_outpoint.txid.to_byte_array());
    out.extend_from_slice(&p.funding_outpoint.vout.to_be_bytes());
    out.extend_from_slice(&p.cet_fee_sats.to_be_bytes());
    out.extend_from_slice(&p.refund_locktime.to_be_bytes());
    out.extend_from_slice(&p.refund_user_fee_sats.to_be_bytes());
    out.extend_from_slice(&p.refund_hp_fee_sats.to_be_bytes());
    for cet in setup.normal.iter().chain(setup.stress.iter()) {
        out.extend_from_slice(&cet.cet.bucket.to_be_bytes());
        out.extend_from_slice(&cet.adaptor_sig.to_bytes());
    }
    out.extend_from_slice(&setup.refund_sig.to_bytes());
    Ok(out)
}

/// Decode a stored cohort setup for this vault and pinned set.
/// Everything re-derivable is rebuilt; each stored record must
/// name the bucket the plan order needs (an off-table,
/// duplicated or re-ordered record refuses by bucket, before any
/// signature is looked at), and the result is returned only after
/// the secret-free gates accept both grids and the refund.
pub fn decode_cohort_presigned_setup(
    bytes: &[u8],
    terms: &VaultTerms,
    set: &CohortSet,
) -> Result<CohortPresignedSetup, TxError> {
    set.validate_for_terms(terms)?;
    let plan_len = plan(terms)?.len();
    // Header + txid 32 + vout 4 + CET fee 8 + locktime 4 + fee shares 8+8.
    const SETUP_HEADER_LEN: usize = HEADER_LEN + 32 + 4 + 8 + 4 + 8 + 8;
    check_header(
        bytes,
        KIND_PRESIGNED,
        "cohort pre-signed setup",
        terms,
        set,
        plan_len,
        SETUP_HEADER_LEN + 2 * plan_len * (4 + 65) + 64,
    )?;
    let at = HEADER_LEN;
    let parameters = CohortSetupParameters {
        funding_outpoint: OutPoint {
            txid: bitcoin::Txid::from_byte_array(
                bytes[at..at + 32].try_into().expect("32-byte txid slice"),
            ),
            vout: u32::from_be_bytes(bytes[at + 32..at + 36].try_into().expect("vout slice")),
        },
        cet_fee_sats: u64::from_be_bytes(bytes[at + 36..at + 44].try_into().expect("fee slice")),
        refund_locktime: u32::from_be_bytes(
            bytes[at + 44..at + 48].try_into().expect("locktime slice"),
        ),
        refund_user_fee_sats: u64::from_be_bytes(
            bytes[at + 48..at + 56].try_into().expect("fee share slice"),
        ),
        refund_hp_fee_sats: u64::from_be_bytes(
            bytes[at + 56..at + 64].try_into().expect("fee share slice"),
        ),
    };
    // The stored bucket names refuse on the plan alone, before
    // the whole-table rebuild below (same names, fail fast).
    {
        let rows = plan(terms)?;
        let table: HashSet<u32> = rows.iter().map(|r| r.bucket).collect();
        for (t, tier) in ["normal", "stress"].into_iter().enumerate() {
            let mut seen = HashSet::new();
            for (i, row) in rows.iter().enumerate() {
                let start = SETUP_HEADER_LEN + (t * plan_len + i) * (4 + 65);
                let bucket = u32::from_be_bytes(
                    bytes[start..start + 4].try_into().expect("bucket slice"),
                );
                if !table.contains(&bucket) {
                    return Err(TxError::InvalidTransaction(format!(
                        "stored {tier} cohort record {i} names bucket {bucket}, \
                         outside this vault's whole-table plan"
                    )));
                }
                if !seen.insert(bucket) {
                    return Err(TxError::InvalidTransaction(format!(
                        "stored {tier} cohort records name bucket {bucket} twice"
                    )));
                }
                if bucket != row.bucket {
                    return Err(TxError::InvalidTransaction(format!(
                        "stored {tier} cohort record {i} names bucket {bucket}, \
                         the plan order needs bucket {}",
                        row.bucket
                    )));
                }
            }
        }
    }
    let (funding_txout, normal_inputs, stress_inputs) = setup_inputs(set, terms, &parameters)?;
    let mut grids = Vec::new();
    for (t, (tier, inputs)) in [("normal", normal_inputs), ("stress", stress_inputs)]
        .into_iter()
        .enumerate()
    {
        let band: HashSet<u32> = inputs.iter().map(|i| i.cet.bucket).collect();
        let mut seen = HashSet::new();
        let mut grid = Vec::with_capacity(inputs.len());
        for (i, input) in inputs.into_iter().enumerate() {
            let start = SETUP_HEADER_LEN + (t * plan_len + i) * (4 + 65);
            let bucket =
                u32::from_be_bytes(bytes[start..start + 4].try_into().expect("bucket slice"));
            if !band.contains(&bucket) {
                return Err(TxError::InvalidTransaction(format!(
                    "stored {tier} cohort record {i} names bucket {bucket}, \
                     outside this vault's whole-table plan"
                )));
            }
            if !seen.insert(bucket) {
                return Err(TxError::InvalidTransaction(format!(
                    "stored {tier} cohort records name bucket {bucket} twice"
                )));
            }
            if bucket != input.cet.bucket {
                return Err(TxError::InvalidTransaction(format!(
                    "stored {tier} cohort record {i} names bucket {bucket}, \
                     the plan order needs bucket {}",
                    input.cet.bucket
                )));
            }
            let adaptor_sig = AdaptorSignature::from_bytes(&bytes[start + 4..start + 4 + 65])
                .map_err(|e| {
                    TxError::InvalidKeys(format!(
                        "stored {tier} adaptor signature at bucket {bucket} is \
                         malformed: {e:?}"
                    ))
                })?;
            grid.push(PresignedCohortCet {
                cet: input.cet,
                tx: input.tx,
                adaptor_sig,
                adaptor_point: input.adaptor_point,
                fee_sats: input.fee_sats,
            });
        }
        grids.push(grid);
    }
    let refund_sig_start = SETUP_HEADER_LEN + 2 * plan_len * (4 + 65);
    let refund_sig = LiftedSignature::from_bytes(&bytes[refund_sig_start..]).map_err(|e| {
        TxError::InvalidKeys(format!(
            "stored cohort refund signature is malformed: {e:?}"
        ))
    })?;
    let stress = grids.pop().expect("two grids decoded");
    let normal = grids.pop().expect("two grids decoded");
    let setup = CohortPresignedSetup {
        normal,
        stress,
        refund: refund_of(terms, &parameters, &funding_txout)?,
        refund_sig,
        cohort_set_id: set.cohort_set_id(),
        parameters,
    };
    verify_cohort_presigned_setup(&setup, set, terms)?;
    Ok(setup)
}

/// Complete one pre-signed cohort CET with the attestation secret
/// (aggregated from threshold shares by the oracle side; public
/// once revealed), returning the broadcast-ready transaction.
/// This is the call a regtest spend or a keeper makes: pick the
/// CET with [`CohortPresignedSetup::cet`], hand the revealed
/// 32-byte secret here, broadcast the result at or after the
/// tier locktime. Broadcasts nothing itself.
///
/// Bound to the agreement before any witness is attached: the
/// bucket must be in this vault's re-derived plan with exactly
/// the plan payout, fee, tier point and rebuilt transaction; the
/// secret's point must equal that bucket's tier point (a
/// neighbouring bucket's, the other tier's, or another cohort's
/// reveal is refused by name); the result must relay (positive
/// effective fee, no dust output) and its witness must verify
/// under the tweaked aggregate key.
pub fn complete_cohort_cet(
    presigned: &PresignedCohortCet,
    set: &CohortSet,
    tier: OracleTier,
    terms: &VaultTerms,
    parameters: &CohortSetupParameters,
    attestation_secret: &[u8; 32],
) -> Result<Transaction, TxError> {
    let (funding_txout, inputs) = one_tier_inputs(set, tier, terms, parameters)?;
    let input = inputs
        .iter()
        .find(|i| i.cet.bucket == presigned.cet.bucket)
        .ok_or_else(|| {
            TxError::InvalidTransaction(format!(
                "bucket {} is outside this vault's whole-table plan; no cohort \
                 CET exists there and the refund timelock is the exit",
                presigned.cet.bucket
            ))
        })?;
    if presigned.cet != input.cet
        || presigned.fee_sats != input.fee_sats
        || presigned.adaptor_point != input.adaptor_point
        || presigned.tx != input.tx
    {
        return Err(TxError::InvalidTransaction(format!(
            "{} cohort CET at bucket {} differs from the re-derived plan \
             row, fee, tier point or transaction",
            tier.name(),
            presigned.cet.bucket
        )));
    }
    let tx = &presigned.tx;
    if tx.input.len() != 1
        || tx.output.is_empty()
        || tx.output.len() > 2
        || !tx.input[0].witness.is_empty()
    {
        return Err(TxError::InvalidTransaction(
            "cohort CET must be unsigned with one input and one or two outputs".to_string(),
        ));
    }
    if presigned.fee_sats == 0 {
        return Err(TxError::InvalidTransaction(format!(
            "cohort CET at bucket {} carries no fee and would not relay; \
             the agreed CET fee must be positive",
            presigned.cet.bucket
        )));
    }
    for (i, out) in tx.output.iter().enumerate() {
        if out.value.to_sat() < P2TR_DUST_SATS {
            return Err(TxError::InvalidTransaction(format!(
                "cohort CET output {i} is {} sats, below the {P2TR_DUST_SATS}-sat \
                 P2TR dust threshold; it would not relay",
                out.value.to_sat()
            )));
        }
    }
    let secret = SecretKey::from_byte_array(*attestation_secret).map_err(|e| {
        TxError::InvalidKeys(format!("attestation secret is not a valid secret: {e}"))
    })?;
    if PublicKey::from_secret_key(&Secp256k1::new(), &secret).serialize() != presigned.adaptor_point
    {
        return Err(TxError::InvalidKeys(format!(
            "attestation secret does not match the {} tier point of bucket \
             {}; it attests a different bucket, tier or cohort (or none)",
            tier.name(),
            presigned.cet.bucket
        )));
    }
    let adapted = adapt_cet_signature_bytes(&presigned.adaptor_sig, attestation_secret)
        .ok_or_else(|| {
            TxError::SigningFailed("attestation secret did not adapt the cohort CET".to_string())
        })?;
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    let agg_pk = PublicKey::from_slice(&tweaked_aggregate_pubkey(&user_pk, &hp_pk)?)
        .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;
    verify_cet_signature(&agg_pk, &adapted, &input.sighash).map_err(|e| {
        TxError::SigningFailed(format!(
            "completed cohort CET signature does not verify: {e}"
        ))
    })?;
    let _ = funding_txout;
    let sig_bytes: [u8; 64] =
        secp256k1::schnorr::Signature::from(adapted.compact()).to_byte_array();
    let mut completed = tx.clone();
    completed.input[0].witness = bitcoin::Witness::from_slice(&[sig_bytes]);
    Ok(completed)
}

/// Pre-broadcast gate for a finalized cohort CET received as raw
/// bytes: with no secrets, the agreed CET for the attested bucket
/// and tier is re-derived and the received transaction, witness
/// stripped, must equal it exactly, with exactly one 64-byte
/// `SIGHASH_DEFAULT` signature verifying under the tweaked
/// aggregate key. It cannot prove the tier actually attested the
/// bucket (that stays with the attestation check) or that the
/// funding output is still unspent.
pub fn verify_completed_cohort_cet(
    tx: &Transaction,
    set: &CohortSet,
    tier: OracleTier,
    terms: &VaultTerms,
    parameters: &CohortSetupParameters,
    bucket: u32,
) -> Result<(), TxError> {
    let (funding_txout, inputs) = one_tier_inputs(set, tier, terms, parameters)?;
    let input = inputs
        .iter()
        .find(|i| i.cet.bucket == bucket)
        .ok_or_else(|| {
            TxError::InvalidTransaction(format!(
                "bucket {bucket} is outside this vault's whole-table plan; no cohort CET exists there"
            ))
        })?;
    if input.fee_sats == 0 {
        return Err(TxError::InvalidTransaction(format!(
            "cohort CET at bucket {bucket} carries no fee and would not relay"
        )));
    }
    let mut stripped = tx.clone();
    for input_tx in &mut stripped.input {
        input_tx.witness = Default::default();
    }
    if stripped != input.tx {
        return Err(TxError::InvalidTransaction(format!(
            "completed cohort CET is not the agreed {} CET for bucket \
             {bucket} (outpoint, sequence, locktime, payout scripts, \
             amounts or fee differ)",
            tier.name()
        )));
    }
    let witness = &tx.input[0].witness;
    if witness.len() != 1 || witness[0].len() != 64 {
        return Err(TxError::InvalidTransaction(
            "completed cohort CET witness is not exactly one 64-byte \
             SIGHASH_DEFAULT signature"
                .to_string(),
        ));
    }
    let sig_bytes: [u8; 64] = witness[0][..].try_into().expect("witness length checked");
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    let agg = tweaked_aggregate_pubkey(&user_pk, &hp_pk)?;
    let output_key =
        XOnlyPublicKey::from_byte_array(agg[1..].try_into().expect("33-byte key minus prefix"))
            .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;
    let sighash = cet_sighash(tx, &funding_txout)?;
    Secp256k1::new()
        .verify_schnorr(
            &secp256k1::schnorr::Signature::from_byte_array(sig_bytes),
            &sighash,
            &output_key,
        )
        .map_err(|e| {
            TxError::SigningFailed(format!(
                "completed cohort CET signature does not verify under the \
                 tweaked aggregate key: {e}"
            ))
        })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adaptor::outcome_challenge;
    use crate::cohort::bucket_message;
    use crate::terms::tests::{HP_PK, USER_PK};
    use crate::terms::LeverageClass;
    use std::sync::OnceLock;

    const MATURITY: u64 = 1_799_712_000; // 00:00 UTC, the Python vector's

    fn secret(n: u8) -> SecretKey {
        let mut b = [0u8; 32];
        b[31] = n;
        SecretKey::from_byte_array(b).unwrap()
    }

    /// Even-y representative of a small test secret, as the oracle
    /// side announces (`dlc._even_secret`).
    fn even_secret(n: u8) -> SecretKey {
        let mut sk = secret(n);
        if PublicKey::from_secret_key(&Secp256k1::new(), &sk).serialize()[0] != 0x02 {
            sk = sk.negate();
        }
        sk
    }

    fn pk(sk: &SecretKey) -> [u8; 33] {
        PublicKey::from_secret_key(&Secp256k1::new(), sk).serialize()
    }

    /// Normal tier test secrets 3/4, stress 5/6 (even-y), the
    /// cross-language vector's keys. Whole secrets exist only in
    /// these tests; production tiers are threshold shares and this
    /// crate only ever sees points and the revealed secret.
    fn cohort_set() -> CohortSet {
        CohortSet::new(
            Currency::Usd,
            MATURITY,
            CohortTierAnnouncement {
                tier: OracleTier::Normal,
                oracle_pubkey: pk(&even_secret(3)),
                nonce_pubkey: pk(&even_secret(4)),
                announced_at: MATURITY - 9 * COHORT_DAY_SECONDS,
            },
            CohortTierAnnouncement {
                tier: OracleTier::Stress,
                oracle_pubkey: pk(&even_secret(5)),
                nonce_pubkey: pk(&even_secret(6)),
                announced_at: MATURITY - 9 * COHORT_DAY_SECONDS + 7,
            },
        )
        .unwrap()
    }

    fn vault_terms(class: LeverageClass) -> VaultTerms {
        VaultTerms::new_with_leverage_class(
            USER_PK,
            HP_PK,
            Currency::Usd,
            9_000_000,
            10_000,
            MATURITY - 604_800,
            class,
        )
        .unwrap()
    }

    fn parameters() -> CohortSetupParameters {
        CohortSetupParameters {
            funding_outpoint: OutPoint {
                txid: bitcoin::Txid::from_byte_array([7u8; 32]),
                vout: 1,
            },
            cet_fee_sats: 200,
            refund_locktime: (MATURITY + COHORT_DAY_SECONDS) as u32,
            refund_user_fee_sats: 100,
            refund_hp_fee_sats: 100,
        }
    }

    fn setup_2x() -> &'static CohortPresignedSetup {
        static SETUP: OnceLock<CohortPresignedSetup> = OnceLock::new();
        SETUP.get_or_init(|| {
            presign_cohort_setup(
                &secret(1),
                &secret(2),
                &cohort_set(),
                &vault_terms(LeverageClass::TwoX),
                &parameters(),
                [11u8; 32],
                [22u8; 32],
            )
            .expect("2x cohort setup")
        })
    }

    /// The reveal `s = k + e*x` for a bucket, from the test
    /// secrets -- what threshold shares aggregate to on the oracle
    /// side (`threshold_cohort`), computed whole only here.
    fn attestation(tier: OracleTier, bucket: u32) -> [u8; 32] {
        let (x, k) = match tier {
            OracleTier::Normal => (even_secret(3), even_secret(4)),
            OracleTier::Stress => (even_secret(5), even_secret(6)),
        };
        let set = cohort_set();
        let oracle_pk = PublicKey::from_slice(&pk(&x)).unwrap();
        let nonce_pk = PublicKey::from_slice(&pk(&k)).unwrap();
        let message = bucket_message(&set.event_id(), Currency::Usd, MATURITY, bucket);
        let e = outcome_challenge(&oracle_pk, &nonce_pk, &message);
        let k_scalar: Scalar = k.into();
        let x_scalar: Scalar = x.into();
        match e {
            MaybeScalar::Valid(e) => match k_scalar + e * x_scalar {
                MaybeScalar::Valid(s) => s.serialize(),
                MaybeScalar::Zero => panic!("zero attestation secret"),
            },
            MaybeScalar::Zero => k_scalar.serialize(),
        }
    }

    #[test]
    fn cohort_set_id_matches_python_and_schedule_refuses() {
        // Python threshold_cohort.cohort_set_id over the same two
        // announcements, run 2026-12-17 (verify_cohort_set clean).
        let set = cohort_set();
        assert_eq!(set.event_id(), "sfd-cohort-USD-1799712000");
        assert_eq!(
            set.cohort_set_id_hex(),
            "e24c5dfd00340eda198c6438df0c05d0bc9ccde4bcef4bb44de93bb86abe3eac"
        );
        assert_eq!(COHORT_ENCODING_MAGIC, b"SFDC");
        assert_eq!(COHORT_ENCODING_VERSION, 1);
        assert_eq!((COHORT_DAY_SECONDS, COHORT_MIN_LEAD_DAYS), (86_400, 8));

        let mut off_day = set.clone();
        off_day.maturity += 3_600;
        assert!(off_day
            .validate()
            .unwrap_err()
            .to_string()
            .contains("00:00 UTC"));
        let mut short_lead = set.clone();
        short_lead.stress.announced_at = MATURITY - 7 * COHORT_DAY_SECONDS;
        assert!(short_lead
            .validate()
            .unwrap_err()
            .to_string()
            .contains("8 days"));
        let mut shared = set.clone();
        shared.stress.nonce_pubkey = shared.normal.nonce_pubkey;
        assert!(shared
            .validate()
            .unwrap_err()
            .to_string()
            .contains("distinct"));
        let mut swapped = set.clone();
        swapped.normal.tier = OracleTier::Stress;
        assert!(swapped.validate().is_err());
        // A vault that does not mature at the cohort, and another
        // currency's cohort, refuse by name.
        let late = VaultTerms::new(
            USER_PK,
            HP_PK,
            Currency::Usd,
            9_000_000,
            10_000,
            MATURITY - 604_800 + 86_400,
        )
        .unwrap();
        assert!(set
            .validate_for_terms(&late)
            .unwrap_err()
            .to_string()
            .contains("maturity"));
        let mut eur = set.clone();
        eur.currency = Currency::Eur;
        assert!(eur
            .validate_for_terms(&vault_terms(LeverageClass::TwoX))
            .unwrap_err()
            .to_string()
            .contains("currency"));
        // 2x and 1.5x vaults pin the same cohort: the set names no
        // class, which is the non-singling-out property.
        set.validate_for_terms(&vault_terms(LeverageClass::OnePointFiveX))
            .unwrap();
    }

    #[test]
    fn two_party_exchange_over_encoded_messages_settles() {
        let (set, terms, params) = (cohort_set(), vault_terms(LeverageClass::TwoX), parameters());
        let (user_session, user_nonces) = begin_cohort_signing(
            RollParty::User,
            &secret(1),
            &set,
            &terms,
            &params,
            [11u8; 32],
        )
        .unwrap();
        let (hp_session, hp_nonces) =
            begin_cohort_signing(RollParty::Hp, &secret(2), &set, &terms, &params, [22u8; 32])
                .unwrap();
        assert_eq!(user_nonces.normal.len(), 5_501);
        assert_eq!(user_nonces.stress.len(), 5_501);

        // Round 1 and 2 cross as bytes, bound to vault/set/role.
        let user_nonces = decode_cohort_pubnonces(
            &encode_cohort_pubnonces(RollParty::User, &terms, &set, &user_nonces).unwrap(),
            RollParty::User,
            &terms,
            &set,
        )
        .unwrap();
        let hp_bytes = encode_cohort_pubnonces(RollParty::Hp, &terms, &set, &hp_nonces).unwrap();
        assert_eq!(hp_bytes.len(), 74 + 1 + (2 * 5_501 + 1) * 66);
        assert!(decode_cohort_pubnonces(&hp_bytes, RollParty::User, &terms, &set).is_err());
        let hp_nonces = decode_cohort_pubnonces(&hp_bytes, RollParty::Hp, &terms, &set).unwrap();

        let user_partials = user_session.sign(&hp_nonces).unwrap();
        let hp_partials = hp_session.sign(&user_nonces).unwrap();
        let user_partials = decode_cohort_partial_signatures(
            &encode_cohort_partial_signatures(RollParty::User, &terms, &set, &user_partials)
                .unwrap(),
            RollParty::User,
            &terms,
            &set,
        )
        .unwrap();

        // A tampered partial is refused by party and bucket, not
        // aggregated into a bad grid.
        let mut bad = hp_partials.clone();
        bad.stress[10][31] ^= 1;
        let err = aggregate_cohort_signatures(
            &set,
            &terms,
            &params,
            &user_nonces,
            &hp_nonces,
            &user_partials,
            &bad,
        )
        .unwrap_err()
        .to_string();
        assert!(err.contains("HP partial rejected"), "{err}");

        let setup = aggregate_cohort_signatures(
            &set,
            &terms,
            &params,
            &user_nonces,
            &hp_nonces,
            &user_partials,
            &hp_partials,
        )
        .unwrap();
        // The exchange and the both-secrets convenience agree byte
        // for byte on the signatures (same seeds, same sessions).
        assert_eq!(
            setup.normal[0].adaptor_sig.to_bytes(),
            setup_2x().normal[0].adaptor_sig.to_bytes()
        );
        assert_eq!((setup.normal.len(), setup.stress.len()), (5_501, 5_501));
        // Tier locktimes: stress at maturity, normal an hour later.
        assert_eq!(
            setup.stress[0].tx.lock_time.to_consensus_u32(),
            MATURITY as u32
        );
        assert_eq!(
            setup.normal[0].tx.lock_time.to_consensus_u32(),
            MATURITY as u32 + 3_600
        );
        for cet in setup.normal.iter().chain(setup.stress.iter()) {
            let outputs: u64 = cet.tx.output.iter().map(|o| o.value.to_sat()).sum();
            assert_eq!(outputs + cet.fee_sats, terms.total_sats());
            assert_eq!(cet.cet.user_sats + cet.cet.hp_sats, 222_222);
        }
        // Band floor bucket: HP row 1,028 covers fee+dust, two
        // outputs. The tail below it is single-output: the whole
        // total to the user minus the agreed fee.
        assert_eq!(setup.normal[3072].cet.bucket, 3072);
        assert_eq!(setup.normal[3072].tx.output.len(), 2);
        assert_eq!(setup.normal[3026].tx.output.len(), 1);
        assert_eq!(setup.normal[3026].tx.output[0].value.to_sat(), 222_222 - 200);

        // Storage roundtrip, exact length, signatures intact.
        let blob = encode_cohort_presigned_setup(&setup, &terms, &set).unwrap();
        assert_eq!(blob.len(), 138 + 2 * 5_501 * 69 + 64);
        let loaded = decode_cohort_presigned_setup(&blob, &terms, &set).unwrap();
        assert_eq!(loaded.stress[100].cet, setup.stress[100].cet);
        assert_eq!(
            loaded.stress[100].adaptor_sig.to_bytes(),
            setup.stress[100].adaptor_sig.to_bytes()
        );
        assert_eq!(loaded.refund, setup.refund);

        // Settlement: the stress reveal for one bucket completes
        // exactly that CET; the neighbouring bucket's and the
        // normal tier's reveals refuse by name.
        let bucket = loaded.stress[100].cet.bucket;
        let cet = loaded.cet(OracleTier::Stress, bucket).unwrap();
        let done = complete_cohort_cet(
            cet,
            &set,
            OracleTier::Stress,
            &terms,
            &params,
            &attestation(OracleTier::Stress, bucket),
        )
        .unwrap();
        verify_completed_cohort_cet(&done, &set, OracleTier::Stress, &terms, &params, bucket)
            .unwrap();
        assert_eq!(done.input[0].witness.len(), 1);
        for wrong in [
            attestation(OracleTier::Stress, bucket + 1),
            attestation(OracleTier::Normal, bucket),
        ] {
            let err = complete_cohort_cet(cet, &set, OracleTier::Stress, &terms, &params, &wrong)
                .unwrap_err()
                .to_string();
            assert!(err.contains("does not match"), "{err}");
        }
        // Full enumeration (DECISIONS 38): bucket 3071, one under
        // the 2x floor, now exists as the clamped tail (whole vault
        // to the user); only buckets past the pinned table refuse.
        let tail = loaded.cet(OracleTier::Stress, 3071).unwrap();
        assert_eq!(tail.cet.hp_sats, 0);
        assert_eq!(tail.cet.user_sats, 222_222);
        assert!(loaded.cet(OracleTier::Stress, 5_501).is_none());
        assert!(verify_completed_cohort_cet(
            &done,
            &set,
            OracleTier::Normal,
            &terms,
            &params,
            bucket
        )
        .is_err());
    }

    #[test]
    fn receiving_gate_refuses_every_tampered_set() {
        let (set, terms, params) = (cohort_set(), vault_terms(LeverageClass::TwoX), parameters());
        let good = setup_2x();
        let check = |normal: &[PresignedCohortCet], stress: &[PresignedCohortCet]| {
            verify_presigned_cohort_cets(normal, stress, &set, &terms, &params)
                .unwrap_err()
                .to_string()
        };
        let mut truncated = good.normal.clone();
        truncated.pop();
        assert!(check(&truncated, &good.stress).contains("5500 CETs"));
        let mut extended = good.normal.clone();
        extended.push(good.normal.last().unwrap().clone());
        assert!(check(&extended, &good.stress).contains("5502 CETs"));
        let mut outside = good.normal.clone();
        outside[0].cet.bucket = 5501; // one past the pinned table
        assert!(check(&outside, &good.stress).contains("outside"));
        let mut duplicated = good.normal.clone();
        duplicated[1] = duplicated[0].clone();
        assert!(check(&duplicated, &good.stress).contains("twice"));
        let mut reordered = good.normal.clone();
        reordered.swap(0, 1);
        assert!(check(&reordered, &good.stress).contains("plan order"));
        let mut payout = good.normal.clone();
        payout[5].cet.user_sats += 1;
        payout[5].cet.hp_sats -= 1;
        assert!(check(&payout, &good.stress).contains("payout"));
        // A point from tomorrow's cohort (another event/maturity),
        // and from the EUR cohort, under the same tier keys.
        for (event, currency, maturity) in [
            (
                "sfd-cohort-USD-1800576000",
                Currency::Usd,
                MATURITY + 86_400,
            ),
            ("sfd-cohort-EUR-1799712000", Currency::Eur, MATURITY),
        ] {
            let mut foreign = good.normal.clone();
            let ann = &set.normal;
            foreign[5].adaptor_point = cohort_adaptor_point(
                &PublicKey::from_slice(&ann.oracle_pubkey).unwrap(),
                &PublicKey::from_slice(&ann.nonce_pubkey).unwrap(),
                event,
                currency,
                maturity,
                foreign[5].cet.bucket,
            )
            .unwrap();
            assert!(check(&foreign, &good.stress).contains("wrong adaptor point"));
        }
        let mut bad_sig = good.normal.clone();
        let mut sig = bad_sig[5].adaptor_sig.to_bytes();
        sig[64] ^= 1;
        bad_sig[5].adaptor_sig = AdaptorSignature::from_bytes(&sig).unwrap();
        assert!(check(&bad_sig, &good.stress).contains("failed verification"));
        let mut fee = good.normal.clone();
        fee[5].fee_sats += 1;
        assert!(check(&fee, &good.stress).contains("fee"));
        // The normal grid presented as stress cannot downgrade the
        // threshold: points and locktimes differ.
        assert!(check(&good.normal, &good.normal).contains("stress"));
        // And the untouched set still passes.
        verify_presigned_cohort_cets(&good.normal, &good.stress, &set, &terms, &params).unwrap();
    }

    #[test]
    fn stored_blob_refuses_lies_and_tampering() {
        let (set, terms) = (cohort_set(), vault_terms(LeverageClass::TwoX));
        let blob = encode_cohort_presigned_setup(setup_2x(), &terms, &set).unwrap();
        let err = |b: &[u8]| {
            decode_cohort_presigned_setup(b, &terms, &set)
                .unwrap_err()
                .to_string()
        };
        assert!(err(&blob[..blob.len() - 1]).contains("exact encoding"));
        let mut extended = blob.clone();
        extended.push(0);
        assert!(err(&extended).contains("exact encoding"));
        // The encoded count lies while the byte length is right.
        let mut lying = blob.clone();
        lying[70..74].copy_from_slice(&301u32.to_be_bytes());
        assert!(
            err(&lying).contains("encoded length lies"),
            "{}",
            err(&lying)
        );
        let mut per_vault = blob.clone();
        per_vault[..4].copy_from_slice(b"SFD1");
        assert!(err(&per_vault).contains("SFDC"));
        let mut version = blob.clone();
        version[4] = 2;
        assert!(err(&version).contains("version"));
        // Records: off the table, duplicated, re-ordered.
        let mut outside = blob.clone();
        outside[138..142].copy_from_slice(&5501u32.to_be_bytes());
        assert!(err(&outside).contains("outside"));
        let mut duplicated = blob.clone();
        duplicated[138 + 69..138 + 69 + 4].copy_from_slice(&0u32.to_be_bytes());
        assert!(err(&duplicated).contains("twice"));
        let mut reordered = blob.clone();
        reordered[138..142].copy_from_slice(&1u32.to_be_bytes());
        assert!(err(&reordered).contains("plan order"));
        // A flipped signature byte and a tampered header fee.
        let mut sig = blob.clone();
        sig[138 + 4 + 64] ^= 1;
        assert!(err(&sig).contains("failed verification"), "{}", err(&sig));
        let mut fee = blob.clone();
        fee[74 + 36 + 7] ^= 1; // CET fee 200 -> 201
        assert!(!err(&fee).is_empty());
        // Another vault's terms (the 1.5x twin) and another cohort.
        assert!(decode_cohort_presigned_setup(
            &blob,
            &vault_terms(LeverageClass::OnePointFiveX),
            &set
        )
        .is_err());
        let mut tomorrow = set.clone();
        tomorrow.maturity += 86_400;
        tomorrow.normal.announced_at += 86_400;
        tomorrow.stress.announced_at += 86_400;
        assert!(decode_cohort_presigned_setup(&blob, &terms, &tomorrow).is_err());
    }

    #[test]
    fn nonce_abuse_refuses_before_signing() {
        let (set, terms, params) = (cohort_set(), vault_terms(LeverageClass::TwoX), parameters());
        let (session, own) = begin_cohort_signing(
            RollParty::User,
            &secret(1),
            &set,
            &terms,
            &params,
            [33u8; 32],
        )
        .unwrap();
        let (_hp, hp_nonces) =
            begin_cohort_signing(RollParty::Hp, &secret(2), &set, &terms, &params, [44u8; 32])
                .unwrap();
        // Cross-tier repeat inside the counterparty set.
        let mut repeated = hp_nonces.clone();
        repeated.stress[0] = repeated.normal[0];
        // sign consumes, so refusal cases each need a session;
        // the repeat is caught by the decoder too, cheaper here.
        assert!(encode_cohort_pubnonces(RollParty::Hp, &terms, &set, &repeated).is_err());
        let mut short = hp_nonces.clone();
        short.normal.pop();
        assert!(encode_cohort_pubnonces(RollParty::Hp, &terms, &set, &short)
            .unwrap_err()
            .to_string()
            .contains("5500"));
        // Copied own nonce: the session itself refuses.
        let mut copied = hp_nonces;
        copied.refund = own.refund;
        let err = session.sign(&copied).unwrap_err().to_string();
        assert!(err.contains("copies this party's own"), "{err}");
        // Wrong role secret and a refund inside the stress window.
        assert!(begin_cohort_signing(
            RollParty::User,
            &secret(2),
            &set,
            &terms,
            &params,
            [1u8; 32]
        )
        .is_err());
        let mut early = params;
        early.refund_locktime = MATURITY as u32 + 60;
        assert!(
            begin_cohort_signing(RollParty::User, &secret(1), &set, &terms, &early, [1u8; 32])
                .err()
                .expect("early refund refuses")
                .to_string()
                .contains("stress priority window")
        );
    }

    #[test]
    fn one_point_five_x_setup_signs_the_cushion_and_settles_there() {
        let (set, terms, params) = (
            cohort_set(),
            vault_terms(LeverageClass::OnePointFiveX),
            parameters(),
        );
        let setup = presign_cohort_setup(
            &secret(1),
            &secret(2),
            &set,
            &terms,
            &params,
            [55u8; 32],
            [66u8; 32],
        )
        .unwrap();
        assert_eq!((setup.normal.len(), setup.stress.len()), (5_501, 5_501));
        assert_eq!(terms.total_sats(), 333_333);
        // Floor bucket 2990: HP row 374 sats does not cover the
        // 200 fee plus dust, so the CET is single-output and the
        // effective fee is the 374 itself -- the user row stays
        // exact, outputs plus fee conserve 3C.
        let floor = &setup.stress[2990];
        assert_eq!(floor.cet.bucket, 2990);
        assert_eq!(floor.tx.output.len(), 1);
        assert_eq!(floor.fee_sats, 374);
        assert_eq!(floor.tx.output[0].value.to_sat(), 332_959);
        for cet in setup.normal.iter().chain(setup.stress.iter()) {
            let outputs: u64 = cet.tx.output.iter().map(|o| o.value.to_sat()).sum();
            assert_eq!(outputs + cet.fee_sats, 333_333);
        }
        // Refund returns C and 2C minus fee shares.
        assert_eq!(setup.refund.output[0].value.to_sat(), 111_111 - 100);
        assert_eq!(setup.refund.output[1].value.to_sat(), 222_222 - 100);

        let blob = encode_cohort_presigned_setup(&setup, &terms, &set).unwrap();
        assert_eq!(blob.len(), 138 + 2 * 5_501 * 69 + 64);
        let loaded = decode_cohort_presigned_setup(&blob, &terms, &set).unwrap();

        // Settle inside the cushion the 2x band never signed:
        // bucket 3000 sits below P0/2, and the holder is paid the
        // plan row, not stranded on the refund.
        let cet = loaded.cet(OracleTier::Stress, 3000).expect("cushion CET");
        assert!(2 * cet.cet.price_cents < terms.p0_cents);
        let done = complete_cohort_cet(
            cet,
            &set,
            OracleTier::Stress,
            &terms,
            &params,
            &attestation(OracleTier::Stress, 3000),
        )
        .unwrap();
        verify_completed_cohort_cet(&done, &set, OracleTier::Stress, &terms, &params, 3000)
            .unwrap();
        // Normal tier completes too, an hour later by locktime.
        let normal = loaded.cet(OracleTier::Normal, 3000).unwrap();
        let done_normal = complete_cohort_cet(
            normal,
            &set,
            OracleTier::Normal,
            &terms,
            &params,
            &attestation(OracleTier::Normal, 3000),
        )
        .unwrap();
        assert_eq!(
            done_normal.lock_time.to_consensus_u32(),
            done.lock_time.to_consensus_u32() + 3_600
        );
    }
    #[test]
    fn tail_buckets_complete_at_the_clamp() {
        // The cohort-tail council regression at the transaction
        // layer, on the shared setup: -60% (bucket 3026) and a
        // cap-tail bucket complete from the reveal alone, where
        // the band-only plan had no CET and the refund paid each
        // side its own collateral.
        let (set, terms, params) = (cohort_set(), vault_terms(LeverageClass::TwoX), parameters());
        let setup = setup_2x();
        let crash = setup.cet(OracleTier::Stress, 3026).expect("floor tail CET");
        let done = complete_cohort_cet(
            crash, &set, OracleTier::Stress, &terms, &params,
            &attestation(OracleTier::Stress, 3026),
        )
        .unwrap();
        verify_completed_cohort_cet(&done, &set, OracleTier::Stress, &terms, &params, 3026)
            .unwrap();
        assert_eq!(done.output.len(), 1);
        assert_eq!(done.output[0].value.to_sat(), 222_222 - 200);
        let moon = setup.cet(OracleTier::Normal, 3400).expect("cap tail CET");
        let done = complete_cohort_cet(
            moon, &set, OracleTier::Normal, &terms, &params,
            &attestation(OracleTier::Normal, 3400),
        )
        .unwrap();
        verify_completed_cohort_cet(&done, &set, OracleTier::Normal, &terms, &params, 3400)
            .unwrap();
        assert_eq!(done.output[0].value.to_sat(), 55_556);
        assert_eq!(done.output[1].value.to_sat(), 166_666 - 200);
        // One reveal still opens one bucket, tails included.
        assert!(complete_cohort_cet(
            crash, &set, OracleTier::Stress, &terms, &params,
            &attestation(OracleTier::Stress, 3027),
        )
        .is_err());
    }

}
