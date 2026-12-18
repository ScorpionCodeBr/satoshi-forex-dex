//! Unilateral early settlement, transaction layer
//! (`GATES_C7_C8.md` C8 remainder 2; council record and trust
//! model in `docs/early-settlement-council.md`, oracle layer in
//! `prototype/oracle/early_settlement.py`).
//!
//! Tier CETs are non-final until maturity (stress) or maturity +
//! 3,600 s (normal), so the +-30% roll was cooperative only. An
//! early CET is an ordinary CET -- same funding output, same
//! payout rows, same fee rule, same CPFP escape -- with two
//! differences: its locktime is when its event can first settle
//! (the per-vault first-passage event's `starts_at`, or a cohort
//! checkpoint), and its adaptor point belongs to a stress-tier
//! early event whose outcome set contains no step a trigger
//! price cannot name (the one v2 edge priced 6.02 bp of P0 inside
//! the line is counted in `docs/early-v2-edge-council.md`). Once
//! the public attestation exists, either party alone, or any
//! keeper holding the pre-signed set, completes it here: no
//! counterparty signature exists in this path, which is the
//! point. Consensus then spends the funding UTXO exactly once --
//! an early CET, a maturity CET and the refund are three spends
//! of one output, and at most one confirms.
//!
//! Honesty, in the module docs where a reader meets it first: this
//! depends on the 6-of-7 stress threshold attesting. Bitcoin
//! today has no covenant, no price and no transaction expiry, so
//! no shape can lock in a market move without an oracle reveal,
//! and no early CET here expires -- a revealed CET stays
//! broadcastable until something else spends the output. The
//! council record states the vigilance that bounds that (the
//! reveal is public and either side can broadcast; the stress
//! window and refund grace already assume a watcher), the private
//! -reveal free option a colluding threshold could hand one party,
//! and why the pre-signed UTXO-advance chain that would hard-expire
//! CETs was counted and rejected.
//!
//! Two plan shapes, one transaction layer. `early_threshold_outcomes`
//! builds the per-vault plan here, byte-identical messages to the
//! Python oracle, so the trigger zone is judged in Rust too and an
//! in-band step cannot be smuggled in by a caller. Cohort checkpoint
//! plans are built in Python (digit prefixes over the pinned bucket
//! table) and arrive as generic `EarlyOutcome`s; this layer still
//! refuses a non-conserving payout, a locktime at or after maturity,
//! a duplicate outcome id and -- load-bearing -- a duplicate adaptor
//! point, because one reveal completing two CETs would let the
//! broadcaster pick the split. What it cannot judge for a generic
//! plan is that the rows are the cohort plan of these terms; that
//! stays with the Python plan verifier, named, exactly as the
//! cohort transaction layer's own boundaries are named.
//!
//! Limits: in-process pre-signing with both party secrets, like
//! `presign_all_cets`; the two-party signing sessions, encoding and
//! driver/keeper wiring are remainders in the council record, not
//! claims here. Signet/test only. No mainnet, no real BTC.

use std::collections::HashSet;

use bitcoin::{OutPoint, Transaction, TxOut};
use musig2::secp::{MaybePoint, MaybeScalar, Point};
use musig2::AdaptorSignature;
use secp256k1::{PublicKey, Secp256k1, SecretKey};
use sha2::{Digest, Sha256};

use crate::adaptor::{
    adapt_cet_signature_bytes, outcome_challenge, verify_cet_adaptor_point, verify_cet_signature,
};
use crate::cet::{cet_payout, CetPayout, GRID_COUNT, TAIL_ABOVE_CAP_STEP, TAIL_BELOW_FLOOR_STEP};
use crate::terms::{GridVersion, LeverageClass, VaultTerms};
use crate::tx::{
    cet_effective_fee_sats, cet_sighash, cet_tx_with_locktime, check_funding_txout_is_vaults,
    check_oracle_announcement_keys, sign_cet_tx_adaptor_point_with_locktime, terms_party_keys,
    tweaked_aggregate_pubkey, TxError, P2TR_DUST_SATS,
};

/// Domain of the per-vault early outcome message, byte-identical to
/// `early_settlement.EARLY_MESSAGE_DOMAIN`. Distinct from the
/// maturity CET message, so no reveal crosses events.
pub const EARLY_MESSAGE_DOMAIN: &[u8] = b"sfd-early-settlement-v1\x00";

/// Trigger edges of one class and grid version: (last down step,
/// first up step). The +-30% trigger is a property of the OBSERVED
/// price, never of a step's representative, so the zone is the
/// selector's image of the trigger prices -- every step some
/// trigger price names, no step none does
/// (`docs/early-v2-edge-council.md`; the same table in Python
/// `lifecycle.TRIGGER_STEP_EDGES` and `early_settlement.py`,
/// pinned by parity tests). v1 representatives sit exactly on
/// both lines (2x 40/160, 1.5x 66/174). v2 is 73/207 and 124/228,
/// and exactly one edge of the four carries a representative
/// inside the line: 2x step 73 at 700,602 ppm, 6.02 bp of P0 in
/// band, because 0.7x P0 itself selects it. Excluding it would
/// leave trigger prices in (698,987, 700,000] ppm unnameable or
/// clamped to a +37.7 bp-of-face split past the declared 23.2 bp
/// tolerance; including it keeps one split a price, early and at
/// maturity, and a reveal with no close at or past the line stays
/// provably false against the signed rounds.
pub fn early_trigger_edges(class: LeverageClass, grid: GridVersion) -> (u32, u32) {
    match (class, grid) {
        (LeverageClass::TwoX, GridVersion::V1Linear) => (40, 160),
        (LeverageClass::OnePointFiveX, GridVersion::V1Linear) => (66, 174),
        (LeverageClass::TwoX, GridVersion::V2Geometric) => (73, 207),
        (LeverageClass::OnePointFiveX, GridVersion::V2Geometric) => (124, 228),
    }
}

/// True iff some +-30% trigger price selects this GRID step. Tails
/// are not trigger steps here: a tail carries no price to roll at,
/// and its callers refuse it by name first. Row-only consumers
/// (the roll builders) judge the trigger by this set, never by
/// the bps label, so v2 step 73 is not settled-early-but-unrollable.
pub fn is_trigger_step(class: LeverageClass, grid: GridVersion, step: u32) -> bool {
    let (down, up) = early_trigger_edges(class, grid);
    step < GRID_COUNT as u32 && (step <= down || step >= up)
}

/// The early event's outcome set: the trigger grid steps, then the
/// tails. 184/196 outcomes on v1 (2x/1.5x), 170/200 on v2 -- the
/// geometric grid spends more steps near the peg, so the 2x early
/// set shrinks by 14 CETs and the 1.5x set grows by 4.
pub fn early_trigger_steps(class: LeverageClass, grid: GridVersion) -> Vec<u32> {
    let (down, up) = early_trigger_edges(class, grid);
    (0..=down)
        .chain(up..GRID_COUNT as u32)
        .chain([TAIL_BELOW_FLOOR_STEP, TAIL_ABOVE_CAP_STEP])
        .collect()
}

/// One pre-signable early outcome: a unique id (the step on the
/// per-vault path; cohort callers use checkpoint and row), the
/// absolute locktime its CET carries, the payout row, and the
/// oracle adaptor point encrypting it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EarlyOutcome {
    pub id: u64,
    pub locktime: u32,
    pub payout: CetPayout,
    pub adaptor_point: [u8; 33],
}

/// One pre-signed early CET and the effective fee it carries.
#[derive(Debug, Clone)]
pub struct PresignedEarlyCet {
    pub outcome: EarlyOutcome,
    pub tx: Transaction,
    pub adaptor_sig: AdaptorSignature,
    pub fee_sats: u64,
}

/// The per-vault early outcome message, byte-identical to Python
/// `early_settlement.early_message`: domain, vault, step, price
/// label, both payout rows, and the window, so a reveal binds the
/// split and the timing it was announced for.
pub fn early_outcome_message(terms: &VaultTerms, payout: &CetPayout, starts_at: u64) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(EARLY_MESSAGE_DOMAIN);
    hasher.update(terms.vault_id);
    hasher.update(payout.step.to_be_bytes());
    hasher.update(payout.price_bps.to_be_bytes());
    hasher.update(payout.user_sats.to_be_bytes());
    hasher.update(payout.hp_sats.to_be_bytes());
    hasher.update(starts_at.to_be_bytes());
    hasher.update(terms.maturity.to_be_bytes());
    hasher.finalize().into()
}

fn check_locktime(terms: &VaultTerms, locktime: u64, what: &str) -> Result<u32, TxError> {
    if locktime < 500_000_000 {
        return Err(TxError::InvalidTransaction(format!(
            "{what} {locktime} is not a Unix timestamp locktime"
        )));
    }
    if locktime >= terms.maturity {
        return Err(TxError::InvalidTransaction(format!(
            "{what} {locktime} is at or after maturity {}; an early CET that \
             cannot settle before the maturity tiers is not early settlement",
            terms.maturity
        )));
    }
    u32::try_from(locktime)
        .map_err(|_| TxError::InvalidTransaction(format!("{what} does not fit nLockTime")))
}

/// The per-vault first-passage plan: every trigger step and tail of
/// these terms, locktime `starts_at`, encrypted under the early
/// stress event's announced key and nonce. The caller must have
/// refused an early nonce equal to a maturity nonce when pinning the
/// set (the Python event constructor takes that list); this layer
/// sees one event and cannot know the others.
pub fn early_threshold_outcomes(
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    nonce_pk: &PublicKey,
    starts_at: u64,
) -> Result<Vec<EarlyOutcome>, TxError> {
    terms
        .validate()
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    // Both grids build here (docs/early-v2-edge-council.md): the
    // edges are the selector's image of the trigger prices per
    // version, the rows are cet_payout's own, and the vault id in
    // every message already binds the version, so no v2 plan can
    // be read as v1 and no in-band step a trigger price cannot
    // name can be smuggled in by a caller.
    check_oracle_announcement_keys(oracle_pk, nonce_pk)?;
    let locktime = check_locktime(terms, starts_at, "early starts_at")?;
    let mut outcomes = Vec::new();
    for step in early_trigger_steps(terms.leverage_class, terms.grid_version) {
        let payout = cet_payout(terms, step).expect("trigger step has a row");
        let e = outcome_challenge(
            oracle_pk,
            nonce_pk,
            &early_outcome_message(terms, &payout, starts_at),
        );
        let nonce_point: Point = (*nonce_pk).into();
        let oracle_point: Point = (*oracle_pk).into();
        let point = match e {
            MaybeScalar::Valid(e) => nonce_point + oracle_point * e,
            MaybeScalar::Zero => MaybePoint::Valid(nonce_point),
        };
        let adaptor_point = match point {
            MaybePoint::Valid(p) => p.serialize(),
            MaybePoint::Infinity => {
                return Err(TxError::InvalidKeys(format!(
                    "early outcome point is infinity at step {step}"
                )))
            }
        };
        outcomes.push(EarlyOutcome {
            id: step as u64,
            locktime,
            payout,
            adaptor_point,
        });
    }
    check_outcomes(terms, &outcomes)?;
    Ok(outcomes)
}

pub(crate) fn check_outcomes(terms: &VaultTerms, outcomes: &[EarlyOutcome]) -> Result<(), TxError> {
    if outcomes.is_empty() {
        return Err(TxError::InvalidTransaction(
            "an empty early plan settles nothing".to_string(),
        ));
    }
    let mut ids = HashSet::new();
    let mut points = HashSet::new();
    for outcome in outcomes {
        check_locktime(terms, outcome.locktime as u64, "early CET locktime")?;
        if outcome.payout.user_sats + outcome.payout.hp_sats != terms.total_sats() {
            return Err(TxError::InvalidTransaction(format!(
                "early outcome {} pays {} + {} sats, not the vault total {}",
                outcome.id,
                outcome.payout.user_sats,
                outcome.payout.hp_sats,
                terms.total_sats()
            )));
        }
        PublicKey::from_slice(&outcome.adaptor_point).map_err(|e| {
            TxError::InvalidKeys(format!("early outcome {} adaptor point: {e}", outcome.id))
        })?;
        if !ids.insert(outcome.id) {
            return Err(TxError::InvalidTransaction(format!(
                "duplicate early outcome id {}",
                outcome.id
            )));
        }
        if !points.insert(outcome.adaptor_point) {
            return Err(TxError::InvalidTransaction(format!(
                "early outcome {} shares an adaptor point with another outcome; \
                 one reveal would complete two CETs and the broadcaster would \
                 pick the split",
                outcome.id
            )));
        }
    }
    Ok(())
}

fn tweaked_pk(terms: &VaultTerms) -> Result<PublicKey, TxError> {
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    PublicKey::from_slice(&tweaked_aggregate_pubkey(&user_pk, &hp_pk)?)
        .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))
}

/// Pre-sign an early plan with both parties, before funding, exactly
/// as the maturity grids are pre-signed: a party who has not
/// co-signed can refuse afterwards, and refusal is the case this
/// module exists for. Each MuSig2 nonce seed binds the CET sighash
/// itself, so re-signing a plan at another fee or outpoint under the
/// same master seed can never reuse a secret nonce across messages.
#[allow(clippy::too_many_arguments)]
pub fn presign_early_cets(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    user_seed: [u8; 32],
    hp_seed: [u8; 32],
) -> Result<Vec<PresignedEarlyCet>, TxError> {
    terms
        .validate()
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    check_outcomes(terms, outcomes)?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    if fee_sats == 0 {
        return Err(TxError::InvalidTransaction(
            "the agreed early CET fee must be positive; a zero-fee CET would not relay".to_string(),
        ));
    }
    let tweaked = tweaked_pk(terms)?;
    let mut presigned = Vec::with_capacity(outcomes.len());
    for outcome in outcomes {
        let fee = cet_effective_fee_sats(&outcome.payout, fee_sats);
        let unsigned = cet_tx_with_locktime(
            funding_outpoint,
            funding_txout,
            &outcome.payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            fee,
            outcome.locktime,
        )?;
        let sighash = cet_sighash(&unsigned, funding_txout)?;
        let derive = |seed: &[u8; 32]| -> [u8; 32] {
            let mut hasher = Sha256::new();
            hasher.update(b"sfd-early-cet-nonce-seed-v1");
            hasher.update(seed);
            hasher.update(terms.vault_id);
            hasher.update(outcome.id.to_be_bytes());
            hasher.update(outcome.adaptor_point);
            hasher.update(sighash);
            hasher.finalize().into()
        };
        let (tx, adaptor_sig) = sign_cet_tx_adaptor_point_with_locktime(
            user_sk,
            hp_sk,
            &outcome.adaptor_point,
            terms,
            &outcome.payout,
            funding_outpoint,
            funding_txout,
            fee,
            derive(&user_seed),
            derive(&hp_seed),
            outcome.locktime,
        )?;
        if tx != unsigned {
            return Err(TxError::SigningFailed(
                "signed early CET differs from the rebuilt CET".to_string(),
            ));
        }
        verify_cet_adaptor_point(&tweaked, &adaptor_sig, &sighash, &outcome.adaptor_point)
            .map_err(|e| {
                TxError::SigningFailed(format!(
                    "pre-signed early CET {} failed verification: {e}",
                    outcome.id
                ))
            })?;
        presigned.push(PresignedEarlyCet {
            outcome: outcome.clone(),
            tx,
            adaptor_sig,
            fee_sats: fee,
        });
    }
    Ok(presigned)
}

/// Secret-free receiving gate: the received set is exactly this plan,
/// in order, every transaction rebuilt from its outcome, every
/// adaptor signature verifying under its own point. A missing tail,
/// a re-timed locktime or a shaved satoshi refuses by name.
pub fn verify_presigned_early_cets(
    presigned: &[PresignedEarlyCet],
    terms: &VaultTerms,
    outcomes: &[EarlyOutcome],
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
) -> Result<(), TxError> {
    check_outcomes(terms, outcomes)?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    if presigned.len() != outcomes.len() {
        return Err(TxError::InvalidTransaction(format!(
            "early set has {} CETs, the plan has {} outcomes",
            presigned.len(),
            outcomes.len()
        )));
    }
    let tweaked = tweaked_pk(terms)?;
    for (cet, outcome) in presigned.iter().zip(outcomes) {
        if &cet.outcome != outcome {
            return Err(TxError::InvalidTransaction(format!(
                "early CET {} is not the plan outcome {}",
                cet.outcome.id, outcome.id
            )));
        }
        let fee = cet_effective_fee_sats(&outcome.payout, fee_sats);
        if cet.fee_sats != fee {
            return Err(TxError::InvalidTransaction(format!(
                "early CET {} records fee {} sats, expected {fee}",
                outcome.id, cet.fee_sats
            )));
        }
        let expected = cet_tx_with_locktime(
            funding_outpoint,
            funding_txout,
            &outcome.payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            fee,
            outcome.locktime,
        )?;
        if cet.tx != expected {
            return Err(TxError::InvalidTransaction(format!(
                "early CET {} differs from the rebuilt CET",
                outcome.id
            )));
        }
        let sighash = cet_sighash(&cet.tx, funding_txout)?;
        verify_cet_adaptor_point(&tweaked, &cet.adaptor_sig, &sighash, &outcome.adaptor_point)
            .map_err(|e| {
                TxError::InvalidTransaction(format!(
                    "early CET {} adaptor signature does not verify: {e}",
                    outcome.id
                ))
            })?;
    }
    Ok(())
}

/// Complete one early CET from the public attestation secret alone.
/// This is the unilateral exit: the inputs are the pre-signed CET,
/// public terms and the public reveal -- no party secret, no
/// counterparty. The secret must complete this outcome's point (a
/// neighbouring step's reveal refuses), the transaction must rebuild
/// exactly, conserve, and carry no dust, and the adapted signature
/// must verify before a witness is attached. Broadcasts nothing;
/// consensus keeps it non-final until its locktime.
pub fn complete_early_cet(
    presigned: &PresignedEarlyCet,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    attestation_secret: &[u8; 32],
) -> Result<Transaction, TxError> {
    let outcome = &presigned.outcome;
    check_outcomes(terms, std::slice::from_ref(outcome))?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    let fee = cet_effective_fee_sats(&outcome.payout, fee_sats);
    if presigned.fee_sats != fee || fee == 0 {
        return Err(TxError::InvalidTransaction(format!(
            "early CET {} records fee {} sats, expected positive {fee}",
            outcome.id, presigned.fee_sats
        )));
    }
    let expected = cet_tx_with_locktime(
        funding_outpoint,
        funding_txout,
        &outcome.payout,
        &terms.user_pubkey,
        &terms.hp_pubkey,
        fee,
        outcome.locktime,
    )?;
    if presigned.tx != expected {
        return Err(TxError::InvalidTransaction(format!(
            "early CET {} differs from the rebuilt CET",
            outcome.id
        )));
    }
    let outputs: u64 = presigned.tx.output.iter().map(|o| o.value.to_sat()).sum();
    if outputs + fee != funding_txout.value.to_sat()
        || presigned
            .tx
            .output
            .iter()
            .any(|o| o.value.to_sat() < P2TR_DUST_SATS)
    {
        return Err(TxError::InvalidTransaction(format!(
            "early CET {} does not conserve without dust",
            outcome.id
        )));
    }
    let secret = SecretKey::from_byte_array(*attestation_secret).map_err(|e| {
        TxError::InvalidKeys(format!("attestation secret is not a valid secret: {e}"))
    })?;
    if PublicKey::from_secret_key(&Secp256k1::new(), &secret).serialize() != outcome.adaptor_point {
        return Err(TxError::InvalidKeys(format!(
            "attestation secret does not match early outcome {}; it attests \
             a different outcome (or none)",
            outcome.id
        )));
    }
    let sighash = cet_sighash(&presigned.tx, funding_txout)?;
    let adapted = adapt_cet_signature_bytes(&presigned.adaptor_sig, attestation_secret)
        .ok_or_else(|| TxError::SigningFailed("secret did not adapt the CET".to_string()))?;
    verify_cet_signature(&tweaked_pk(terms)?, &adapted, &sighash)
        .map_err(|e| TxError::SigningFailed(format!("completed early CET does not verify: {e}")))?;
    let sig_bytes: [u8; 64] =
        secp256k1::schnorr::Signature::from(adapted.compact()).to_byte_array();
    let mut completed = presigned.tx.clone();
    completed.input[0].witness = bitcoin::Witness::from_slice(&[sig_bytes]);
    Ok(completed)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::terms::tests::{satusd_1_5x_prototype, satusd_prototype};
    use crate::tx::{aggregate_internal_key, funding_txout};
    use bitcoin::hashes::{sha256d, Hash};
    use bitcoin::Txid;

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

    fn funding(terms: &VaultTerms) -> (OutPoint, TxOut) {
        let internal = aggregate_internal_key(&pk(&secret(1)), &pk(&secret(2))).unwrap();
        (
            OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xab; 32])),
                0,
            ),
            funding_txout(terms, &internal).unwrap(),
        )
    }

    /// The oracle reveal for a test event whose secrets are known
    /// whole: `s = k + e*x`, as the threshold shares aggregate to.
    fn reveal(terms: &VaultTerms, outcome: &EarlyOutcome, starts_at: u64) -> [u8; 32] {
        use musig2::secp::Scalar;
        let e = outcome_challenge(
            &pk(&even_y(3)),
            &pk(&even_y(4)),
            &early_outcome_message(terms, &outcome.payout, starts_at),
        );
        let k: Scalar = even_y(4).into();
        let x: Scalar = even_y(3).into();
        let s = match e {
            MaybeScalar::Valid(e) => k + e * x,
            MaybeScalar::Zero => MaybeScalar::Valid(k),
        };
        match s {
            MaybeScalar::Valid(s) => s.serialize(),
            MaybeScalar::Zero => panic!("zero reveal"),
        }
    }

    #[test]
    fn trigger_sets_are_exact_and_never_in_band() {
        let two = early_trigger_steps(LeverageClass::TwoX, GridVersion::V1Linear);
        assert_eq!(two.len(), 184);
        assert!(two.contains(&40) && two.contains(&160));
        assert!(!two.contains(&41) && !two.contains(&159) && !two.contains(&100));
        let one = early_trigger_steps(LeverageClass::OnePointFiveX, GridVersion::V1Linear);
        assert_eq!(one.len(), 196);
        assert!(one.contains(&66) && one.contains(&174));
        assert!(!one.contains(&67) && !one.contains(&173));
        for steps in [&two, &one] {
            assert!(steps.contains(&301) && steps.contains(&302));
        }
    }

    fn v2(terms: &VaultTerms) -> VaultTerms {
        VaultTerms::new_with_class_and_grid(
            terms.user_pubkey,
            terms.hp_pubkey,
            terms.currency,
            terms.p0_cents,
            terms.mint_cents,
            terms.created_at,
            terms.leverage_class,
            GridVersion::V2Geometric,
        )
        .unwrap()
    }

    #[test]
    fn grid_v2_trigger_zone_is_the_selector_image() {
        // docs/early-v2-edge-council.md, the Python vectors of
        // prototype/tests/test_early_v2.py: 170/200 outcomes, the
        // extreme trigger cents name the edge steps, and the one
        // representative inside a line is 2x step 73.
        let two = early_trigger_steps(LeverageClass::TwoX, GridVersion::V2Geometric);
        let one = early_trigger_steps(LeverageClass::OnePointFiveX, GridVersion::V2Geometric);
        assert_eq!((two.len(), one.len()), (170, 200));
        assert!(two.contains(&73) && two.contains(&207));
        assert!(!two.contains(&74) && !two.contains(&206));
        assert!(one.contains(&124) && one.contains(&228));
        assert!(!one.contains(&125) && !one.contains(&227));
        for (terms, down, up) in [
            (v2(&satusd_prototype()), 73, 207),
            (v2(&satusd_1_5x_prototype()), 124, 228),
        ] {
            let at = |cents| crate::cet::cet_for_price(&terms, cents).unwrap().step;
            assert_eq!(at(6_300_000), down, "exactly 0.7x P0");
            assert_eq!(at(11_700_000), up, "exactly 1.3x P0");
            assert!(is_trigger_step(
                terms.leverage_class,
                terms.grid_version,
                down
            ));
            assert!(!is_trigger_step(
                terms.leverage_class,
                terms.grid_version,
                down + 1
            ));
            assert!(!is_trigger_step(
                terms.leverage_class,
                terms.grid_version,
                301
            ));
        }
        let row = cet_payout(&v2(&satusd_prototype()), 73).unwrap();
        assert_eq!(
            (row.price_cents, row.price_bps, row.user_sats, row.hp_sats),
            (6_305_418, 7_006, 158_594, 63_628)
        );
    }

    #[test]
    fn grid_v2_plan_presigns_conserves_and_completes_both_classes() {
        for (terms, edge, count) in [
            (v2(&satusd_prototype()), 73u64, 170),
            (v2(&satusd_1_5x_prototype()), 124, 200),
        ] {
            let starts = terms.created_at + 3_600;
            let outcomes =
                early_threshold_outcomes(&terms, &pk(&even_y(3)), &pk(&even_y(4)), starts).unwrap();
            assert_eq!(outcomes.len(), count);
            // Every row is the maturity row of its step, conserving:
            // one split a price, never an early-only row.
            for outcome in &outcomes {
                assert_eq!(
                    outcome.payout,
                    cet_payout(&terms, outcome.id as u32).unwrap()
                );
                assert_eq!(
                    outcome.payout.user_sats + outcome.payout.hp_sats,
                    terms.total_sats()
                );
            }
            let (outpoint, txout) = funding(&terms);
            let presigned = presign_early_cets(
                &secret(1),
                &secret(2),
                &terms,
                &outcomes,
                outpoint,
                &txout,
                200,
                [9; 32],
                [10; 32],
            )
            .unwrap();
            verify_presigned_early_cets(&presigned, &terms, &outcomes, outpoint, &txout, 200)
                .unwrap();
            for cet in &presigned {
                let outs: u64 = cet.tx.output.iter().map(|o| o.value.to_sat()).sum();
                assert_eq!(outs + cet.fee_sats, terms.total_sats());
            }
            for id in [edge, 301, 302] {
                let cet = presigned.iter().find(|c| c.outcome.id == id).unwrap();
                assert!(complete_early_cet(
                    cet,
                    &terms,
                    outpoint,
                    &txout,
                    200,
                    &reveal(&terms, &cet.outcome, starts),
                )
                .is_ok());
            }
            // The edge reveal completes no neighbour.
            let cet = presigned.iter().find(|c| c.outcome.id == edge).unwrap();
            let neighbour = presigned.iter().find(|c| c.outcome.id == edge - 1).unwrap();
            assert!(complete_early_cet(
                neighbour,
                &terms,
                outpoint,
                &txout,
                200,
                &reveal(&terms, &cet.outcome, starts),
            )
            .is_err());
        }
    }

    #[test]
    fn presign_gate_and_unilateral_completion_both_classes() {
        for terms in [satusd_prototype(), satusd_1_5x_prototype()] {
            let starts = terms.created_at + 3_600;
            let outcomes =
                early_threshold_outcomes(&terms, &pk(&even_y(3)), &pk(&even_y(4)), starts).unwrap();
            assert!(outcomes
                .iter()
                .all(|o| o.locktime as u64 == starts && (o.locktime as u64) < terms.maturity));
            let (outpoint, txout) = funding(&terms);
            let presigned = presign_early_cets(
                &secret(1),
                &secret(2),
                &terms,
                &outcomes,
                outpoint,
                &txout,
                200,
                [7; 32],
                [8; 32],
            )
            .unwrap();
            verify_presigned_early_cets(&presigned, &terms, &outcomes, outpoint, &txout, 200)
                .unwrap();
            // Conservation and one shared input, every CET: early,
            // maturity and refund spends of one UTXO cannot co-confirm.
            for cet in &presigned {
                let outs: u64 = cet.tx.output.iter().map(|o| o.value.to_sat()).sum();
                assert_eq!(outs + cet.fee_sats, terms.total_sats());
                assert_eq!(cet.tx.input.len(), 1);
                assert_eq!(cet.tx.input[0].previous_output, outpoint);
                assert_eq!(cet.tx.input[0].sequence.0, 0xFFFF_FFFE);
            }
            // The -40% region and both tails complete from the public
            // reveal alone; a neighbouring reveal refuses.
            for id in [20u64, 301, 302] {
                let cet = presigned.iter().find(|c| c.outcome.id == id).unwrap();
                let done = complete_early_cet(
                    cet,
                    &terms,
                    outpoint,
                    &txout,
                    200,
                    &reveal(&terms, &cet.outcome, starts),
                )
                .unwrap();
                assert_eq!(done.lock_time.to_consensus_u32() as u64, starts);
                assert_eq!(done.input[0].witness.len(), 1);
            }
            let cet = &presigned[0];
            let neighbour = &presigned[1];
            assert!(complete_early_cet(
                cet,
                &terms,
                outpoint,
                &txout,
                200,
                &reveal(&terms, &neighbour.outcome, starts),
            )
            .is_err());
        }
    }

    #[test]
    fn hostile_plans_refuse() {
        let terms = satusd_prototype();
        let starts = terms.created_at + 3_600;
        assert!(
            early_threshold_outcomes(&terms, &pk(&even_y(3)), &pk(&even_y(4)), terms.maturity)
                .is_err()
        );
        let outcomes =
            early_threshold_outcomes(&terms, &pk(&even_y(3)), &pk(&even_y(4)), starts).unwrap();
        let (outpoint, txout) = funding(&terms);
        let sign = |plan: &[EarlyOutcome]| {
            presign_early_cets(
                &secret(1),
                &secret(2),
                &terms,
                plan,
                outpoint,
                &txout,
                200,
                [7; 32],
                [8; 32],
            )
        };
        assert!(sign(&[]).is_err());
        let mut dup_point = outcomes[..2].to_vec();
        dup_point[1].adaptor_point = dup_point[0].adaptor_point;
        assert!(sign(&dup_point).is_err(), "one reveal, two CETs");
        let mut shaved = outcomes[..1].to_vec();
        shaved[0].payout.user_sats -= 1;
        assert!(sign(&shaved).is_err());
        let mut late = outcomes[..1].to_vec();
        late[0].locktime = terms.maturity as u32;
        assert!(sign(&late).is_err());
        // A received set missing its tail refuses at the gate.
        let presigned = sign(&outcomes).unwrap();
        assert!(verify_presigned_early_cets(
            &presigned[..presigned.len() - 1],
            &terms,
            &outcomes,
            outpoint,
            &txout,
            200
        )
        .is_err());
        let mut retimed = presigned.clone();
        retimed[0].tx.lock_time = bitcoin::absolute::LockTime::from_consensus(starts as u32 + 1);
        assert!(
            verify_presigned_early_cets(&retimed, &terms, &outcomes, outpoint, &txout, 200)
                .is_err()
        );
    }

    #[test]
    fn generic_cohort_shaped_outcome_completes_from_digit_sum() {
        // A cohort prefix CET arrives as one generic outcome whose
        // adaptor point is a sum of digit points; here the digit
        // secrets are test scalars, and their sum -- what Python
        // completion_secret returns -- is the only secret needed.
        use musig2::secp::Scalar;
        let terms = satusd_prototype();
        let (a, b): (Scalar, Scalar) = (secret(11).into(), secret(12).into());
        let point = match a.base_point_mul() + b.base_point_mul() {
            MaybePoint::Valid(p) => p.serialize(),
            MaybePoint::Infinity => panic!("infinity"),
        };
        let outcome = EarlyOutcome {
            id: 1_700_021_600 << 16 | 3,
            locktime: (terms.created_at + 21_600) as u32,
            payout: CetPayout {
                step: 301,
                price_bps: 0,
                price_cents: 4_500_000,
                user_sats: terms.total_sats(),
                hp_sats: 0,
            },
            adaptor_point: point,
        };
        let (outpoint, txout) = funding(&terms);
        let presigned = presign_early_cets(
            &secret(1),
            &secret(2),
            &terms,
            std::slice::from_ref(&outcome),
            outpoint,
            &txout,
            200,
            [7; 32],
            [8; 32],
        )
        .unwrap();
        let sum = match a + b {
            MaybeScalar::Valid(s) => s.serialize(),
            MaybeScalar::Zero => panic!("zero"),
        };
        let done = complete_early_cet(&presigned[0], &terms, outpoint, &txout, 200, &sum).unwrap();
        assert_eq!(done.output.len(), 1);
        assert_eq!(done.output[0].value.to_sat(), terms.total_sats() - 200);
    }
}
