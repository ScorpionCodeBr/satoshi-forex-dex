//! Two-party signing sessions, encoding and size padding for
//! early-settlement sets (C8 remainder 2, wiring round; design
//! and trust model in `docs/early-settlement-council.md`, the
//! transaction layer in [`crate::early_settle`]).
//!
//! The council round pre-signed early plans in one process with
//! both party secrets and named the sessions and encoding as the
//! remainder. This module is that remainder, following the cohort
//! exchange (`crate::cohort_tx`) shape for shape: each party
//! begins a session bound at creation to the terms, the exact
//! outcome plan and the agreed parameters, so the counterparty's
//! only input is public nonces and it cannot get this party to
//! partial-sign a different trigger zone, split, locktime, fee or
//! outpoint by handing it different bytes; `sign` consumes the
//! session; aggregation holds no secrets, verifies every partial
//! against its party's key and nonce, and returns only what the
//! secret-free receiving gate accepts.
//!
//! One wire shape serves both paths, because the plan already
//! does: per-vault first-passage outcomes judged in Rust, or
//! cohort checkpoint rows built in Python. What binds a message
//! to *this* plan is [`early_plan_id`], a hash of the vault, the
//! funding outpoint, the agreed fee and every outcome field --
//! the cohort set id's analogue for a plan with no announcement
//! object on this side. A decoder re-derives it from the plan it
//! already holds; bytes for another plan, fee or outpoint refuse
//! by name, and the exact-length check refuses a truncated or
//! extended message before any signature is read. Magic `SFDE`
//! is deliberately neither `SFD1` nor `SFDC`: no decoder family
//! accepts another's bytes by accident.
//!
//! Nonce discipline: secret nonces derive from the master seed
//! bound to the vault, the plan id, the outcome id, its adaptor
//! point and the CET sighash itself, under a session-only domain
//! distinct from the in-process pre-signer's, so one master seed
//! can never reuse a secret nonce across messages, plans or the
//! shortcut path. The seed must still be fresh secret randomness
//! a session, as everywhere in this crate. Received public
//! nonces must be complete, valid, unrepeated and not a copy of
//! this party's own -- the repeat is the MuSig2 key-leak shape.
//!
//! Padding, the council's named privacy regression: cohort
//! early row counts move with entry price (measured
//! 170-189 a checkpoint at 2x, 248-267 at 1.5x over the swept
//! entries, `scripts/early_padding_sweep.py`), so an unpadded
//! message length leaks roughly where the entry sat.
//! [`pad_early_message`] pads any of the three messages to the
//! exact length of a declared row cap -- 200 / 288 rows a
//! checkpoint, above every swept count, and a plan past its cap
//! refuses rather than leaking by overflowing. Precisely what
//! this buys: size metadata only, and only over a transport
//! that encrypts content (the count is in the header, where the
//! recipient who already holds the plan can read it). It does
//! not hide timing, checkpoint count, or anything on chain, and
//! no transport here is claimed.
//!
//! Limits: no transport, no authenticated channel, no operator
//! independence; the plan's own correctness for cohort rows
//! stays with the Python plan verifier, as in `early_settle`.
//! Signet/test only. No mainnet, no real BTC.

use std::collections::HashSet;

use bitcoin::hashes::Hash;
use bitcoin::{OutPoint, Transaction, TxOut};
use musig2::adaptor::{
    aggregate_partial_signatures as aggregate_adaptor_partials,
    sign_partial as sign_partial_adaptor, verify_partial as verify_partial_adaptor,
};
use musig2::secp::{MaybeScalar, Point, Scalar};
use musig2::{AdaptorSignature, AggNonce, BinaryEncoding, PartialSignature, PubNonce, SecNonce};
use secp256k1::{PublicKey, Secp256k1, SecretKey};
use sha2::{Digest, Sha256};

use crate::early_settle::{
    check_outcomes, verify_presigned_early_cets, EarlyOutcome, PresignedEarlyCet,
};
use crate::terms::VaultTerms;
use crate::tx::{
    cet_effective_fee_sats, cet_sighash, cet_tx_with_locktime, expected_funding_txout, party_name,
    party_tag, terms_party_keys, tweaked_key_agg_context, RollParty, TxError,
};

/// Early-set encoding magic, distinct from `SFD1` and `SFDC`.
pub const EARLY_ENCODING_MAGIC: &[u8; 4] = b"SFDE";
/// Early-set encoding version, carried in every message.
pub const EARLY_ENCODING_VERSION: u8 = 1;
/// Message kinds: public nonces, partial signatures, pre-signed.
pub const EARLY_KIND_PUBNONCES: u8 = 1;
pub const EARLY_KIND_PARTIALS: u8 = 2;
pub const EARLY_KIND_PRESIGNED: u8 = 3;
/// Padded row cap a cohort checkpoint, 2x: above the swept
/// 170-189 (`scripts/early_padding_sweep.py`).
pub const EARLY_PADDED_ROWS_2X: usize = 200;
/// Padded row cap a cohort checkpoint, 1.5x: above 248-267.
pub const EARLY_PADDED_ROWS_1_5X: usize = 288;

const HEADER_LEN: usize = 4 + 1 + 1 + 32 + 32 + 4;

/// The agreed parameters an early set is signed under: which
/// funding output every CET spends, and the agreed fee (the
/// effective fee a row is re-derived, never carried).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EarlySetupParameters {
    pub funding_outpoint: OutPoint,
    pub fee_sats: u64,
}

/// One party's public nonces, one a plan row, in plan order.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EarlyPubNonces {
    pub nonces: Vec<[u8; 66]>,
}

/// One party's partial signatures, one a plan row, in plan order.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EarlyPartialSignatures {
    pub partials: Vec<[u8; 32]>,
}

/// The plan binding every message carries: vault, outpoint, fee
/// and every outcome field, so two plans that differ in one
/// satoshi, locktime or adaptor point are different sets.
pub fn early_plan_id(
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(b"sfd-early-plan-v1\x00");
    hasher.update(terms.vault_id);
    hasher.update(parameters.funding_outpoint.txid.to_byte_array());
    hasher.update(parameters.funding_outpoint.vout.to_be_bytes());
    hasher.update(parameters.fee_sats.to_be_bytes());
    hasher.update((outcomes.len() as u64).to_be_bytes());
    for outcome in outcomes {
        hasher.update(outcome.id.to_be_bytes());
        hasher.update(outcome.locktime.to_be_bytes());
        hasher.update(outcome.payout.step.to_be_bytes());
        hasher.update(outcome.payout.price_bps.to_be_bytes());
        hasher.update(outcome.payout.price_cents.to_be_bytes());
        hasher.update(outcome.payout.user_sats.to_be_bytes());
        hasher.update(outcome.payout.hp_sats.to_be_bytes());
        hasher.update(outcome.adaptor_point);
    }
    hasher.finalize().into()
}

struct Input {
    outcome: EarlyOutcome,
    tx: Transaction,
    sighash: [u8; 32],
    fee_sats: u64,
}

fn inputs(
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
) -> Result<(TxOut, Vec<Input>), TxError> {
    terms
        .validate()
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    check_outcomes(terms, outcomes)?;
    if parameters.fee_sats == 0 {
        return Err(TxError::InvalidTransaction(
            "the agreed early CET fee must be positive; a zero-fee CET would not relay".to_string(),
        ));
    }
    let funding = expected_funding_txout(terms)?;
    let mut out = Vec::with_capacity(outcomes.len());
    for outcome in outcomes {
        let fee = cet_effective_fee_sats(&outcome.payout, parameters.fee_sats);
        let tx = cet_tx_with_locktime(
            parameters.funding_outpoint,
            &funding,
            &outcome.payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            fee,
            outcome.locktime,
        )?;
        let sighash = cet_sighash(&tx, &funding)?;
        out.push(Input {
            outcome: outcome.clone(),
            tx,
            sighash,
            fee_sats: fee,
        });
    }
    Ok((funding, out))
}

fn parse_pubnonces(
    nonces: &EarlyPubNonces,
    whose: &str,
    plan_len: usize,
) -> Result<Vec<PubNonce>, TxError> {
    if nonces.nonces.len() != plan_len {
        return Err(TxError::InvalidTransaction(format!(
            "{whose} early public nonces hold {} nonces, this plan needs {plan_len}",
            nonces.nonces.len()
        )));
    }
    let mut seen = HashSet::new();
    let mut parsed = Vec::with_capacity(plan_len);
    for (i, bytes) in nonces.nonces.iter().enumerate() {
        if !seen.insert(*bytes) {
            return Err(TxError::InvalidKeys(format!(
                "{whose} early public nonce at position {i} repeats an earlier nonce"
            )));
        }
        parsed.push(PubNonce::from_bytes(bytes).map_err(|e| {
            TxError::InvalidKeys(format!("{whose} early public nonce at position {i}: {e}"))
        })?);
    }
    Ok(parsed)
}

fn check_partials(
    partials: &EarlyPartialSignatures,
    whose: &str,
    plan_len: usize,
) -> Result<(), TxError> {
    if partials.partials.len() != plan_len {
        return Err(TxError::InvalidTransaction(format!(
            "{whose} early partial signatures hold {}, this plan needs {plan_len}",
            partials.partials.len()
        )));
    }
    for (i, bytes) in partials.partials.iter().enumerate() {
        MaybeScalar::from_slice(bytes).map_err(|e| {
            TxError::InvalidKeys(format!("{whose} early partial at position {i}: {e}"))
        })?;
    }
    Ok(())
}

/// One party's half of the early co-signing: only its own secret,
/// bound to the terms, plan and parameters at creation. `sign`
/// consumes it, so its secret nonces can never sign twice.
pub struct EarlySigningSession {
    party: RollParty,
    sk: SecretKey,
    terms: VaultTerms,
    outcomes: Vec<EarlyOutcome>,
    parameters: EarlySetupParameters,
    secnonces: Vec<SecNonce>,
    own_pubnonces: EarlyPubNonces,
}

/// Begin one party's early signing session. Everything signable
/// is checked before any nonce exists, and the secret must be
/// the terms' key for the claimed role.
pub fn begin_early_signing(
    party: RollParty,
    sk: &SecretKey,
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
    seed: [u8; 32],
) -> Result<(EarlySigningSession, EarlyPubNonces), TxError> {
    let (_funding, rows) = inputs(terms, outcomes, parameters)?;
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
    let plan_id = early_plan_id(terms, outcomes, parameters);
    let secnonces: Vec<SecNonce> = rows
        .iter()
        .map(|row| {
            let mut hasher = Sha256::new();
            hasher.update(b"sfd-early-session-nonce-seed-v1");
            hasher.update(seed);
            hasher.update(terms.vault_id);
            hasher.update(plan_id);
            hasher.update(row.outcome.id.to_be_bytes());
            hasher.update(row.outcome.adaptor_point);
            hasher.update(row.sighash);
            let seed: [u8; 32] = hasher.finalize().into();
            SecNonce::build_with_pubkey(seed, own_pk).build()
        })
        .collect();
    let own_pubnonces = EarlyPubNonces {
        nonces: secnonces
            .iter()
            .map(|n| n.public_nonce().serialize())
            .collect(),
    };
    parse_pubnonces(&own_pubnonces, "own", outcomes.len())?;
    let session = EarlySigningSession {
        party,
        sk: *sk,
        terms: terms.clone(),
        outcomes: outcomes.to_vec(),
        parameters: *parameters,
        secnonces,
        own_pubnonces: own_pubnonces.clone(),
    };
    Ok((session, own_pubnonces))
}

impl EarlySigningSession {
    pub fn pubnonces(&self) -> EarlyPubNonces {
        self.own_pubnonces.clone()
    }

    /// This party's partials against the counterparty's public
    /// nonces, consuming the session. Every sighash and point is
    /// re-derived from the bound plan; each partial is verified
    /// before it is returned.
    pub fn sign(self, counterparty: &EarlyPubNonces) -> Result<EarlyPartialSignatures, TxError> {
        let (_funding, rows) = inputs(&self.terms, &self.outcomes, &self.parameters)?;
        let counter = parse_pubnonces(counterparty, "counterparty", rows.len())?;
        let own_set: HashSet<[u8; 66]> = self.own_pubnonces.nonces.iter().copied().collect();
        if counterparty.nonces.iter().any(|n| own_set.contains(n)) {
            return Err(TxError::InvalidKeys(
                "counterparty early public nonce copies this party's own nonce".to_string(),
            ));
        }
        let (user_pk, hp_pk) = terms_party_keys(&self.terms)?;
        let own_pk = match self.party {
            RollParty::User => user_pk,
            RollParty::Hp => hp_pk,
        };
        let ctx = tweaked_key_agg_context(&user_pk, &hp_pk)?;
        let scalar: Scalar = self.sk.into();
        let mut partials = Vec::with_capacity(rows.len());
        for (row, (secnonce, counter_nonce)) in rows
            .into_iter()
            .zip(self.secnonces.into_iter().zip(counter.iter()))
        {
            let own_nonce = secnonce.public_nonce();
            let aggnonce = AggNonce::sum([&own_nonce, counter_nonce]);
            let point: Point = PublicKey::from_slice(&row.outcome.adaptor_point)
                .map_err(|e| TxError::InvalidKeys(format!("bad adaptor point: {e}")))?
                .into();
            let partial: PartialSignature =
                sign_partial_adaptor(&ctx, scalar, secnonce, &aggnonce, point, row.sighash)
                    .map_err(|e| {
                        TxError::SigningFailed(format!(
                            "partial signing failed at early outcome {}: {e:?}",
                            row.outcome.id
                        ))
                    })?;
            verify_partial_adaptor(
                &ctx,
                partial,
                &aggnonce,
                point,
                own_pk,
                &own_nonce,
                row.sighash,
            )
            .map_err(|e| TxError::SigningFailed(format!("own partial rejected: {e:?}")))?;
            partials.push(partial.serialize());
        }
        Ok(EarlyPartialSignatures { partials })
    }
}

/// Aggregate both parties' partials with no secrets. Every
/// partial is verified against its party's key and nonce first,
/// the nonce sets must be complete, unrepeated and disjoint, and
/// the result passes the secret-free receiving gate before it is
/// returned -- an aggregate that does not gate is never handed
/// back as a set.
#[allow(clippy::too_many_arguments)]
pub fn aggregate_early_signatures(
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
    user_pubnonces: &EarlyPubNonces,
    hp_pubnonces: &EarlyPubNonces,
    user_partials: &EarlyPartialSignatures,
    hp_partials: &EarlyPartialSignatures,
) -> Result<Vec<PresignedEarlyCet>, TxError> {
    let (funding, rows) = inputs(terms, outcomes, parameters)?;
    let user_nonces = parse_pubnonces(user_pubnonces, "user", rows.len())?;
    let hp_nonces = parse_pubnonces(hp_pubnonces, "HP", rows.len())?;
    let user_set: HashSet<[u8; 66]> = user_pubnonces.nonces.iter().copied().collect();
    if hp_pubnonces.nonces.iter().any(|n| user_set.contains(n)) {
        return Err(TxError::InvalidKeys(
            "HP early public nonce copies a user public nonce".to_string(),
        ));
    }
    check_partials(user_partials, "user", rows.len())?;
    check_partials(hp_partials, "HP", rows.len())?;
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    let ctx = tweaked_key_agg_context(&user_pk, &hp_pk)?;
    let mut presigned = Vec::with_capacity(rows.len());
    for (i, row) in rows.into_iter().enumerate() {
        let aggnonce = AggNonce::sum([&user_nonces[i], &hp_nonces[i]]);
        let point: Point = PublicKey::from_slice(&row.outcome.adaptor_point)
            .map_err(|e| TxError::InvalidKeys(format!("bad adaptor point: {e}")))?
            .into();
        let mut partials = Vec::with_capacity(2);
        for (whose, pk, nonce, bytes) in [
            ("user", user_pk, &user_nonces[i], &user_partials.partials[i]),
            ("HP", hp_pk, &hp_nonces[i], &hp_partials.partials[i]),
        ] {
            let partial = MaybeScalar::from_slice(bytes).map_err(|e| {
                TxError::InvalidKeys(format!("{whose} early partial is invalid: {e}"))
            })?;
            verify_partial_adaptor(&ctx, partial, &aggnonce, point, pk, nonce, row.sighash)
                .map_err(|e| {
                    TxError::SigningFailed(format!(
                        "{whose} partial rejected at early outcome {}: {e:?}",
                        row.outcome.id
                    ))
                })?;
            partials.push(partial);
        }
        let adaptor_sig = aggregate_adaptor_partials(&ctx, &aggnonce, point, partials, row.sighash)
            .map_err(|e| {
                TxError::SigningFailed(format!(
                    "aggregation failed at early outcome {}: {e:?}",
                    row.outcome.id
                ))
            })?;
        presigned.push(PresignedEarlyCet {
            outcome: row.outcome,
            tx: row.tx,
            adaptor_sig,
            fee_sats: row.fee_sats,
        });
    }
    verify_presigned_early_cets(
        &presigned,
        terms,
        outcomes,
        parameters.funding_outpoint,
        &funding,
        parameters.fee_sats,
    )?;
    Ok(presigned)
}

/// The exact encoded length of one message kind at `rows` rows,
/// or `None` for a kind this family does not have. The padding
/// target of a declared cap is this, at the cap.
pub fn early_encoded_len(kind: u8, rows: usize) -> Option<usize> {
    match kind {
        EARLY_KIND_PUBNONCES => Some(HEADER_LEN + 1 + rows * 66),
        EARLY_KIND_PARTIALS => Some(HEADER_LEN + 1 + rows * 32),
        EARLY_KIND_PRESIGNED => Some(HEADER_LEN + rows * (8 + 65)),
        _ => None,
    }
}

fn header(
    kind: u8,
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
) -> Vec<u8> {
    let mut out = Vec::new();
    out.extend_from_slice(EARLY_ENCODING_MAGIC);
    out.push(EARLY_ENCODING_VERSION);
    out.push(kind);
    out.extend_from_slice(&terms.vault_id);
    out.extend_from_slice(&early_plan_id(terms, outcomes, parameters));
    out.extend_from_slice(&(outcomes.len() as u32).to_be_bytes());
    out
}

fn check_header(
    bytes: &[u8],
    kind: u8,
    what: &str,
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
) -> Result<(), TxError> {
    let expected = early_encoded_len(kind, outcomes.len()).expect("known kind");
    if bytes.len() != expected {
        return Err(TxError::InvalidTransaction(format!(
            "{what} is {} bytes, the exact encoding for this {}-row plan is {expected}",
            bytes.len(),
            outcomes.len()
        )));
    }
    if &bytes[..4] != EARLY_ENCODING_MAGIC {
        return Err(TxError::InvalidTransaction(format!(
            "{what} does not start with the SFDE early magic"
        )));
    }
    if bytes[4] != EARLY_ENCODING_VERSION || bytes[5] != kind {
        return Err(TxError::InvalidTransaction(format!(
            "{what} carries version {} kind {}, expected {EARLY_ENCODING_VERSION} / {kind}",
            bytes[4], bytes[5]
        )));
    }
    if bytes[6..38] != terms.vault_id {
        return Err(TxError::InvalidTransaction(format!(
            "{what} is bound to a different vault id"
        )));
    }
    if bytes[38..70] != early_plan_id(terms, outcomes, parameters) {
        return Err(TxError::InvalidTransaction(format!(
            "{what} is bound to a different early plan (outcome, fee or outpoint differs)"
        )));
    }
    let count = u32::from_be_bytes(bytes[70..74].try_into().expect("count slice"));
    if count as usize != outcomes.len() {
        return Err(TxError::InvalidTransaction(format!(
            "{what} encodes a row count of {count}, this plan holds {}; the encoded length lies",
            outcomes.len()
        )));
    }
    Ok(())
}

fn check_party(bytes: &[u8], party: RollParty, what: &str) -> Result<(), TxError> {
    if bytes[HEADER_LEN] != party_tag(party) {
        return Err(TxError::InvalidTransaction(format!(
            "{what} is bound to the other party's role, not the {}",
            party_name(party)
        )));
    }
    Ok(())
}

/// Encode one party's early public nonces (kind 1, round 1).
pub fn encode_early_pubnonces(
    party: RollParty,
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
    nonces: &EarlyPubNonces,
) -> Result<Vec<u8>, TxError> {
    inputs(terms, outcomes, parameters)?;
    parse_pubnonces(nonces, party_name(party), outcomes.len())?;
    let mut out = header(EARLY_KIND_PUBNONCES, terms, outcomes, parameters);
    out.push(party_tag(party));
    for nonce in &nonces.nonces {
        out.extend_from_slice(nonce);
    }
    Ok(out)
}

pub fn decode_early_pubnonces(
    bytes: &[u8],
    party: RollParty,
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
) -> Result<EarlyPubNonces, TxError> {
    inputs(terms, outcomes, parameters)?;
    check_header(
        bytes,
        EARLY_KIND_PUBNONCES,
        "early public-nonce message",
        terms,
        outcomes,
        parameters,
    )?;
    check_party(bytes, party, "early public-nonce message")?;
    let nonces = EarlyPubNonces {
        nonces: (0..outcomes.len())
            .map(|i| {
                let start = HEADER_LEN + 1 + i * 66;
                bytes[start..start + 66].try_into().expect("nonce slice")
            })
            .collect(),
    };
    parse_pubnonces(&nonces, party_name(party), outcomes.len())?;
    Ok(nonces)
}

/// Encode one party's early partial signatures (kind 2, round 2).
pub fn encode_early_partial_signatures(
    party: RollParty,
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
    partials: &EarlyPartialSignatures,
) -> Result<Vec<u8>, TxError> {
    inputs(terms, outcomes, parameters)?;
    check_partials(partials, party_name(party), outcomes.len())?;
    let mut out = header(EARLY_KIND_PARTIALS, terms, outcomes, parameters);
    out.push(party_tag(party));
    for partial in &partials.partials {
        out.extend_from_slice(partial);
    }
    Ok(out)
}

pub fn decode_early_partial_signatures(
    bytes: &[u8],
    party: RollParty,
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
) -> Result<EarlyPartialSignatures, TxError> {
    inputs(terms, outcomes, parameters)?;
    check_header(
        bytes,
        EARLY_KIND_PARTIALS,
        "early partial-signature message",
        terms,
        outcomes,
        parameters,
    )?;
    check_party(bytes, party, "early partial-signature message")?;
    let partials = EarlyPartialSignatures {
        partials: (0..outcomes.len())
            .map(|i| {
                let start = HEADER_LEN + 1 + i * 32;
                bytes[start..start + 32].try_into().expect("partial slice")
            })
            .collect(),
    };
    check_partials(&partials, party_name(party), outcomes.len())?;
    Ok(partials)
}

/// Encode the aggregated early set for storage before funding
/// (kind 3). Verified first: an ungated set is refused rather
/// than persisted as if it were the agreed exit. Transactions
/// are not carried -- every one re-derives from the plan.
pub fn encode_early_presigned(
    presigned: &[PresignedEarlyCet],
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
) -> Result<Vec<u8>, TxError> {
    let (funding, _rows) = inputs(terms, outcomes, parameters)?;
    verify_presigned_early_cets(
        presigned,
        terms,
        outcomes,
        parameters.funding_outpoint,
        &funding,
        parameters.fee_sats,
    )?;
    let mut out = header(EARLY_KIND_PRESIGNED, terms, outcomes, parameters);
    for cet in presigned {
        out.extend_from_slice(&cet.outcome.id.to_be_bytes());
        out.extend_from_slice(&cet.adaptor_sig.to_bytes());
    }
    Ok(out)
}

/// Decode a stored early set for this vault and plan. Each
/// record must name the outcome the plan order needs (a
/// re-ordered or foreign record refuses by id), and the result
/// is returned only after the secret-free gate accepts it.
pub fn decode_early_presigned(
    bytes: &[u8],
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    parameters: &EarlySetupParameters,
) -> Result<Vec<PresignedEarlyCet>, TxError> {
    let (funding, rows) = inputs(terms, outcomes, parameters)?;
    check_header(
        bytes,
        EARLY_KIND_PRESIGNED,
        "early pre-signed set",
        terms,
        outcomes,
        parameters,
    )?;
    let mut presigned = Vec::with_capacity(rows.len());
    for (i, row) in rows.into_iter().enumerate() {
        let start = HEADER_LEN + i * (8 + 65);
        let id = u64::from_be_bytes(bytes[start..start + 8].try_into().expect("id slice"));
        if id != row.outcome.id {
            return Err(TxError::InvalidTransaction(format!(
                "stored early record {i} names outcome {id}, the plan order needs {}",
                row.outcome.id
            )));
        }
        let adaptor_sig =
            AdaptorSignature::from_bytes(&bytes[start + 8..start + 8 + 65]).map_err(|e| {
                TxError::InvalidKeys(format!(
                    "stored early adaptor signature at outcome {id} is malformed: {e:?}"
                ))
            })?;
        presigned.push(PresignedEarlyCet {
            outcome: row.outcome,
            tx: row.tx,
            adaptor_sig,
            fee_sats: row.fee_sats,
        });
    }
    verify_presigned_early_cets(
        &presigned,
        terms,
        outcomes,
        parameters.funding_outpoint,
        &funding,
        parameters.fee_sats,
    )?;
    Ok(presigned)
}

/// Pad one encoded early message to the exact length of a
/// declared row cap, so message size stops leaking where the
/// entry sat. A plan past its cap refuses: overflowing quietly
/// would leak exactly the vaults the cap was meant to cover.
/// Format: the message, one `0x01`, zeros to the target.
pub fn pad_early_message(bytes: &[u8], rows_cap: usize) -> Result<Vec<u8>, TxError> {
    if bytes.len() < HEADER_LEN || &bytes[..4] != EARLY_ENCODING_MAGIC {
        return Err(TxError::InvalidTransaction(
            "only an SFDE early message can be padded".to_string(),
        ));
    }
    let target = early_encoded_len(bytes[5], rows_cap).ok_or_else(|| {
        TxError::InvalidTransaction(format!("unknown early message kind {}", bytes[5]))
    })?;
    if bytes.len() >= target {
        return Err(TxError::InvalidTransaction(format!(
            "early message of {} bytes does not fit the {rows_cap}-row padded cap \
             ({target} bytes); refusing rather than leaking by overflow",
            bytes.len()
        )));
    }
    let mut out = bytes.to_vec();
    out.push(0x01);
    out.resize(target, 0);
    Ok(out)
}

/// The exact message inside a padded one. The padded length must
/// be the declared cap's, the marker must be where the zeros
/// end, and the inner message must be an exact SFDE encoding of
/// its own header count -- a padded shell around anything else
/// refuses.
pub fn unpad_early_message(bytes: &[u8], rows_cap: usize) -> Result<Vec<u8>, TxError> {
    if bytes.len() < HEADER_LEN || &bytes[..4] != EARLY_ENCODING_MAGIC {
        return Err(TxError::InvalidTransaction(
            "padded bytes do not start with the SFDE early magic".to_string(),
        ));
    }
    let target = early_encoded_len(bytes[5], rows_cap).ok_or_else(|| {
        TxError::InvalidTransaction(format!("unknown early message kind {}", bytes[5]))
    })?;
    if bytes.len() != target {
        return Err(TxError::InvalidTransaction(format!(
            "padded early message is {} bytes, the {rows_cap}-row cap is {target}",
            bytes.len()
        )));
    }
    let end = bytes
        .iter()
        .rposition(|b| *b != 0)
        .filter(|i| bytes[*i] == 0x01)
        .ok_or_else(|| {
            TxError::InvalidTransaction("padded early message has no padding marker".to_string())
        })?;
    let inner = &bytes[..end];
    let count = u32::from_be_bytes(inner[70..74].try_into().expect("count slice")) as usize;
    if early_encoded_len(inner[5], count) != Some(inner.len()) {
        return Err(TxError::InvalidTransaction(
            "inner early message is not the exact encoding of its header count".to_string(),
        ));
    }
    Ok(inner.to_vec())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adaptor::outcome_challenge;
    use crate::early_settle::{
        complete_early_cet, early_outcome_message, early_threshold_outcomes,
    };
    use crate::terms::tests::satusd_prototype;
    use crate::tx::{aggregate_internal_key, funding_txout};
    use bitcoin::hashes::sha256d;
    use bitcoin::Txid;
    use musig2::secp::MaybeScalar as Ms;

    fn secret(byte: u8) -> SecretKey {
        let mut b = [0u8; 32];
        b[31] = byte;
        SecretKey::from_byte_array(b).expect("valid test secret")
    }
    fn even_y(byte: u8) -> SecretKey {
        let sk = secret(byte);
        if PublicKey::from_secret_key(&Secp256k1::new(), &sk).serialize()[0] == 0x02 {
            sk
        } else {
            sk.negate()
        }
    }
    fn pk(sk: &SecretKey) -> PublicKey {
        PublicKey::from_secret_key(&Secp256k1::new(), sk)
    }

    fn fixture() -> (VaultTerms, Vec<EarlyOutcome>, EarlySetupParameters, TxOut) {
        let terms = satusd_prototype();
        let starts = terms.created_at + 3_600;
        let outcomes =
            early_threshold_outcomes(&terms, &pk(&even_y(3)), &pk(&even_y(4)), starts).unwrap();
        let internal = aggregate_internal_key(&pk(&secret(1)), &pk(&secret(2))).unwrap();
        let funding = funding_txout(&terms, &internal).unwrap();
        let parameters = EarlySetupParameters {
            funding_outpoint: OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xcd; 32])),
                1,
            ),
            fee_sats: 200,
        };
        (terms, outcomes, parameters, funding)
    }

    fn exchange(
        terms: &VaultTerms,
        outcomes: &[EarlyOutcome],
        parameters: &EarlySetupParameters,
    ) -> Vec<PresignedEarlyCet> {
        let (user_session, user_nonces) = begin_early_signing(
            RollParty::User,
            &secret(1),
            terms,
            outcomes,
            parameters,
            [31; 32],
        )
        .unwrap();
        let (hp_session, hp_nonces) = begin_early_signing(
            RollParty::Hp,
            &secret(2),
            terms,
            outcomes,
            parameters,
            [32; 32],
        )
        .unwrap();
        // Round 1 over encoded bytes, each side decoding the other.
        let user_nonces = decode_early_pubnonces(
            &encode_early_pubnonces(RollParty::User, terms, outcomes, parameters, &user_nonces)
                .unwrap(),
            RollParty::User,
            terms,
            outcomes,
            parameters,
        )
        .unwrap();
        let hp_bytes =
            encode_early_pubnonces(RollParty::Hp, terms, outcomes, parameters, &hp_nonces).unwrap();
        assert!(
            decode_early_pubnonces(&hp_bytes, RollParty::User, terms, outcomes, parameters)
                .is_err()
        );
        let hp_nonces =
            decode_early_pubnonces(&hp_bytes, RollParty::Hp, terms, outcomes, parameters).unwrap();
        let user_partials = user_session.sign(&hp_nonces).unwrap();
        let hp_partials = hp_session.sign(&user_nonces).unwrap();
        let user_partials = decode_early_partial_signatures(
            &encode_early_partial_signatures(
                RollParty::User,
                terms,
                outcomes,
                parameters,
                &user_partials,
            )
            .unwrap(),
            RollParty::User,
            terms,
            outcomes,
            parameters,
        )
        .unwrap();
        aggregate_early_signatures(
            terms,
            outcomes,
            parameters,
            &user_nonces,
            &hp_nonces,
            &user_partials,
            &hp_partials,
        )
        .unwrap()
    }

    #[test]
    fn two_party_exchange_over_encoded_messages_settles_unilaterally() {
        let (terms, outcomes, parameters, funding) = fixture();
        assert_eq!(outcomes.len(), 184);
        let presigned = exchange(&terms, &outcomes, &parameters);
        // Storage round trip, then completion from the public
        // reveal alone: no party secret exists below this line.
        let blob = encode_early_presigned(&presigned, &terms, &outcomes, &parameters).unwrap();
        let loaded = decode_early_presigned(&blob, &terms, &outcomes, &parameters).unwrap();
        let cet = loaded.iter().find(|c| c.outcome.id == 20).unwrap();
        let starts = terms.created_at + 3_600;
        let e = outcome_challenge(
            &pk(&even_y(3)),
            &pk(&even_y(4)),
            &early_outcome_message(&terms, &cet.outcome.payout, starts),
        );
        let k: Scalar = even_y(4).into();
        let x: Scalar = even_y(3).into();
        let reveal = match e {
            Ms::Valid(e) => match k + e * x {
                Ms::Valid(s) => s.serialize(),
                Ms::Zero => panic!("zero reveal"),
            },
            Ms::Zero => panic!("zero challenge"),
        };
        let done = complete_early_cet(
            cet,
            &terms,
            parameters.funding_outpoint,
            &funding,
            200,
            &reveal,
        )
        .unwrap();
        assert_eq!(done.output.len(), 2);
        assert_eq!(done.lock_time.to_consensus_u32() as u64, starts);
    }

    #[test]
    fn hostile_bytes_refuse_by_name() {
        let (terms, outcomes, parameters, _funding) = fixture();
        let presigned = exchange(&terms, &outcomes, &parameters);
        let blob = encode_early_presigned(&presigned, &terms, &outcomes, &parameters).unwrap();
        let err = |b: &[u8]| {
            decode_early_presigned(b, &terms, &outcomes, &parameters)
                .unwrap_err()
                .to_string()
        };
        let mut truncated = blob.clone();
        truncated.pop();
        assert!(err(&truncated).contains("exact encoding"));
        let mut magic = blob.clone();
        magic[..4].copy_from_slice(b"SFDC");
        assert!(err(&magic).contains("SFDE"));
        let mut lying = blob.clone();
        lying[70..74].copy_from_slice(&183u32.to_be_bytes());
        assert!(err(&lying).contains("encoded length lies"));
        let mut reordered = blob.clone();
        reordered[HEADER_LEN..HEADER_LEN + 8].copy_from_slice(&999u64.to_be_bytes());
        assert!(err(&reordered).contains("plan order needs"));
        // Another fee is another plan, before any signature is read.
        let other = EarlySetupParameters {
            fee_sats: 201,
            ..parameters
        };
        assert!(decode_early_presigned(&blob, &terms, &outcomes, &other)
            .unwrap_err()
            .to_string()
            .contains("different early plan"));
        // Wrong role secret, copied nonce, repeated nonce.
        assert!(begin_early_signing(
            RollParty::User,
            &secret(2),
            &terms,
            &outcomes,
            &parameters,
            [1; 32]
        )
        .is_err());
        let (session, own) = begin_early_signing(
            RollParty::User,
            &secret(1),
            &terms,
            &outcomes,
            &parameters,
            [31; 32],
        )
        .unwrap();
        assert!(session
            .sign(&own)
            .unwrap_err()
            .to_string()
            .contains("copies"));
        let mut repeated = own.clone();
        repeated.nonces[1] = repeated.nonces[0];
        assert!(
            encode_early_pubnonces(RollParty::User, &terms, &outcomes, &parameters, &repeated)
                .is_err()
        );
    }

    #[test]
    fn tampered_partial_never_aggregates() {
        let (terms, outcomes, parameters, _funding) = fixture();
        let (user_session, user_nonces) = begin_early_signing(
            RollParty::User,
            &secret(1),
            &terms,
            &outcomes,
            &parameters,
            [31; 32],
        )
        .unwrap();
        let (hp_session, hp_nonces) = begin_early_signing(
            RollParty::Hp,
            &secret(2),
            &terms,
            &outcomes,
            &parameters,
            [32; 32],
        )
        .unwrap();
        let mut user_partials = user_session.sign(&hp_nonces).unwrap();
        let hp_partials = hp_session.sign(&user_nonces).unwrap();
        user_partials.partials[0][31] ^= 1;
        assert!(aggregate_early_signatures(
            &terms,
            &outcomes,
            &parameters,
            &user_nonces,
            &hp_nonces,
            &user_partials,
            &hp_partials,
        )
        .is_err());
    }

    #[test]
    fn padding_makes_sizes_equal_and_refuses_overflow() {
        let (terms, outcomes, parameters, _funding) = fixture();
        let small = &outcomes[..170];
        let (_s, nonces_small) = begin_early_signing(
            RollParty::User,
            &secret(1),
            &terms,
            small,
            &parameters,
            [31; 32],
        )
        .unwrap();
        let (_s, nonces_full) = begin_early_signing(
            RollParty::User,
            &secret(1),
            &terms,
            &outcomes,
            &parameters,
            [31; 32],
        )
        .unwrap();
        let a = encode_early_pubnonces(RollParty::User, &terms, small, &parameters, &nonces_small)
            .unwrap();
        let b = encode_early_pubnonces(
            RollParty::User,
            &terms,
            &outcomes,
            &parameters,
            &nonces_full,
        )
        .unwrap();
        assert_ne!(a.len(), b.len());
        let pa = pad_early_message(&a, EARLY_PADDED_ROWS_2X).unwrap();
        let pb = pad_early_message(&b, EARLY_PADDED_ROWS_2X).unwrap();
        assert_eq!(pa.len(), pb.len());
        assert_eq!(unpad_early_message(&pa, EARLY_PADDED_ROWS_2X).unwrap(), a);
        assert_eq!(unpad_early_message(&pb, EARLY_PADDED_ROWS_2X).unwrap(), b);
        // A plan past its cap, a wrong cap, and a broken shell refuse.
        assert!(pad_early_message(&b, 184).is_err());
        assert!(unpad_early_message(&pa, EARLY_PADDED_ROWS_1_5X).is_err());
        let mut broken = pa.clone();
        let last = broken.len() - 1;
        broken[last] = 7;
        assert!(unpad_early_message(&broken, EARLY_PADDED_ROWS_2X).is_err());
    }
}
