//! Schnorr adaptor signatures for CET pre-signing
//! (PHASE1_PLAN.md WP2 step 3, second half).
//!
//! Each CET is pre-signed by the user and the hedge provider (HP) under
//! their MuSig2 aggregate key, encrypted under the oracle adaptor point
//! `T = t*G`, where `t` is the oracle's secret for that settlement
//! price. The adaptor signature verifies against `T` but is NOT a valid
//! Schnorr signature: it only becomes spendable when the oracle attests
//! by revealing `t`, at which point anyone holding the adaptor
//! signature can adapt it into a valid signature over the CET. That is
//! the DLC binding: the CET can only be spent after the oracle speaks,
//! and only for the price the oracle attested.
//!
//! This module proves the crypto flow with the `musig2` 0.4 crate the
//! vault already depends on (see `~/workspace/satoshi-dollar/
//! prototype/RUST_DLC_EVALUATION.md`: rust-dlc 0.8 is ECDSA/
//! channel-oriented and does not build end to end here, so the Schnorr
//! adaptor prototype goes on `musig2` — the same evaluation the SATD
//! run made on 2026-12-10, and the same code shape as its
//! `satd-vault/src/adaptor.rs`, ported here to both SFD prototype
//! vaults). The message signed here is the prototype CET message:
//! SHA-256 over the canonical CET encoding (vault id, grid step, grid
//! price, both payouts). The adaptor math is identical for any 32-byte
//! message; the production message is the BIP-341 Taproot sighash of
//! the CET transaction spending the funding output — that is
//! `crate::tx` (WP2 step 4, done 2026-12-11), which signs the sighash
//! under the Taproot-tweaked aggregate key via
//! `sign_adaptor_with_context` below. Tests pin the +10% section 3.3
//! row of both vaults (SATUSD user 101,010 / HP 121,212 sats; SATEUR
//! user 109,091 / HP 130,909 sats).
//!
//! Nonces: the caller supplies a 32-byte seed per signer per signing
//! session. Tests use fixed seeds so the flow is reproducible; a
//! production signer MUST use fresh OS randomness for every session —
//! reusing a MuSig2 secret nonce across two different messages leaks
//! the signer's secret key.

use musig2::{
    adaptor::{
        aggregate_partial_signatures, sign_partial, verify_partial as verify_partial_adaptor,
        verify_single as verify_adaptor,
    },
    aggregate_partial_signatures as aggregate_plain,
    secp::{MaybePoint, MaybeScalar, Point, Scalar},
    sign_partial as sign_partial_plain, verify_partial as verify_partial_plain, AdaptorSignature,
    AggNonce, KeyAggContext, LiftedSignature, PartialSignature, SecNonce,
};
use secp256k1::{PublicKey, Secp256k1, SecretKey};
use sha2::{Digest, Sha256};

use crate::cet::CetPayout;
use crate::terms::VaultTerms;

/// Error signing or verifying a CET adaptor signature.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum AdaptorError {
    /// The keys could not be aggregated (e.g. an invalid pubkey).
    InvalidKeys(String),
    /// A partial or aggregate adaptor signature could not be created.
    SigningFailed(String),
    /// A signature did not verify.
    VerificationFailed(String),
}

impl std::fmt::Display for AdaptorError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            AdaptorError::InvalidKeys(e) => write!(f, "key aggregation failed: {e}"),
            AdaptorError::SigningFailed(e) => write!(f, "adaptor signing failed: {e}"),
            AdaptorError::VerificationFailed(e) => write!(f, "adaptor verification failed: {e}"),
        }
    }
}

impl std::error::Error for AdaptorError {}

/// The prototype CET message: SHA-256 over the canonical CET encoding.
///
/// `SHA-256(vault_id || step_be32 || price_bps_be32 || user_sats_be64
/// || hp_sats_be64)`. The vault id already binds the parties, the
/// currency, the leverage class (the `0x15` tag byte at 1.5x), `P0`,
/// the notional, and the creation time, and the step, bps label, and
/// payouts are the class grid's own row, so the message binds the
/// whole CET: a signature for one CET verifies for no other step,
/// price, payout, or vault — including the other currency's vault,
/// or the same numbers in the other class, at the same step. The
/// tails (steps 301/302) are why the step and the label are both
/// in the message and `price_cents` is not: a tail row repeats the
/// boundary payouts and boundary price, and only its step and
/// sentinel label (0 / `u32::MAX`) make its outcome message --
/// and so its adaptor point -- distinct from the floor/cap.
/// Production replaces this with the BIP-341
/// sighash of the CET transaction (see the module docs).
pub fn cet_message(terms: &VaultTerms, payout: &CetPayout) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(terms.vault_id);
    hasher.update(payout.step.to_be_bytes());
    hasher.update(payout.price_bps.to_be_bytes());
    hasher.update(payout.user_sats.to_be_bytes());
    hasher.update(payout.hp_sats.to_be_bytes());
    hasher.finalize().into()
}

/// The oracle adaptor point `T = t*G`, compressed (33 bytes).
///
/// The signers only ever need this point, never the oracle secret `t`:
/// it is the oracle's public key for the settlement price. The oracle
/// attests by revealing `t`.
pub fn oracle_adaptor_point(oracle_sk: &SecretKey) -> [u8; 33] {
    let t: Scalar = (*oracle_sk).into();
    t.base_point_mul().serialize()
}

/// The oracle challenge for one outcome: the BIP 340 tagged hash
/// `H("BIP0340/challenge", R_x || P_x || m)`, reduced mod the curve
/// order, where `R` is the oracle's announced nonce point for this
/// settlement event, `P` the oracle key, and `m` the outcome message
/// (`cet_message`, which binds vault, step, price and payouts).
pub(crate) fn outcome_challenge(
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    message: &[u8; 32],
) -> MaybeScalar {
    let tag_hash = Sha256::digest(b"BIP0340/challenge");
    let mut hasher = Sha256::new();
    hasher.update(tag_hash);
    hasher.update(tag_hash);
    hasher.update(&oracle_nonce_pk.serialize()[1..]);
    hasher.update(&oracle_pk.serialize()[1..]);
    hasher.update(message);
    // `MaybeScalar::reduce_from` is hash mod n, the BIP 340
    // challenge. `Scalar::reduce_from` is NOT: in the `secp` crate
    // it computes (hash mod (n-1)) + 1 to force a nonzero scalar,
    // which shifted every outcome point by exactly P versus the
    // WP3 oracle service's reveal — internally consistent here,
    // silently incompatible with any standard DLC oracle. Caught
    // 2026-12-13 by the cross-language pinned vector below.
    MaybeScalar::reduce_from(&hasher.finalize().into())
}

/// The adaptor point for ONE grid outcome, from the oracle's public
/// announcement — no oracle secret involved.
///
/// This is the DLC binding the single-secret prototype above does
/// not have: encrypting every CET under the same point `T = t*G`
/// means revealing `t` for the attested price completes *every*
/// pre-signed CET, so either party could then broadcast whichever
/// split pays it most. Here each step gets its own point
/// `T_m = R + e_m*P` (oracle nonce point `R` announced before
/// funding, challenge `e_m` over the outcome message), and the
/// oracle attests by revealing only `s_m = k + e_m*x` for the
/// settled step (see `oracle_attestation_secret`). That secret
/// completes that step's CET and no other.
///
/// Two limits are inherent and recorded, not solved here: the
/// oracle must announce a fresh nonce per settlement event and
/// attest at most once under it — two revealed secrets under one
/// nonce give `s_1 - s_2 = (e_1 - e_2)*x`, recovering the oracle
/// key (the WP3 service now enforces this with a used-nonce
/// registry, `prototype/oracle/dlc.py`, and because the outcome
/// message binds the vault id, the SATUSD and SATEUR vaults need
/// separate nonces or settling both leaks the key); and the
/// vault-specific message means the oracle learns which vault it
/// attests for — a discreet price-outcome attestation (digit
/// decomposition) is Phase 2 design work.
pub fn oracle_outcome_adaptor_point(
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    terms: &VaultTerms,
    payout: &CetPayout,
) -> Option<[u8; 33]> {
    // Terms whose derived fields do not re-derive (edited
    // collateral/vault_id) get no outcome point: the oracle attests
    // for the vault its announcement names, not a hand-edited id.
    terms.validate().ok()?;
    let e = outcome_challenge(oracle_pk, oracle_nonce_pk, &cet_message(terms, payout));
    let nonce_point: Point = (*oracle_nonce_pk).into();
    let oracle_point: Point = (*oracle_pk).into();
    // e == 0 (negligible) leaves T_m = R.
    let point = match e {
        MaybeScalar::Valid(e) => nonce_point + oracle_point * e,
        MaybeScalar::Zero => MaybePoint::Valid(nonce_point),
    };
    match point {
        MaybePoint::Valid(point) => Some(point.serialize()),
        MaybePoint::Infinity => None,
    }
}

/// The secret the oracle reveals to attest one outcome:
/// `s_m = k + e_m*x`, where `k` is the announced nonce's secret and
/// `x` the oracle key. `s_m*G` is exactly
/// `oracle_outcome_adaptor_point` for the same step, so adapting
/// that step's CET with `s_m` yields its spendable signature —
/// and adapting any other step's CET with it does not verify.
/// Returns `None` only in the negligible case `s_m == 0`.
pub fn oracle_attestation_secret(
    oracle_sk: &SecretKey,
    oracle_nonce_sk: &SecretKey,
    terms: &VaultTerms,
    payout: &CetPayout,
) -> Option<[u8; 32]> {
    terms.validate().ok()?;
    let secp = Secp256k1::new();
    let oracle_pk = PublicKey::from_secret_key(&secp, oracle_sk);
    let oracle_nonce_pk = PublicKey::from_secret_key(&secp, oracle_nonce_sk);
    let e = outcome_challenge(&oracle_pk, &oracle_nonce_pk, &cet_message(terms, payout));
    let k: Scalar = (*oracle_nonce_sk).into();
    let x: Scalar = (*oracle_sk).into();
    // e == 0 (negligible) leaves s_m = k.
    let s = match e {
        MaybeScalar::Valid(e) => k + e * x,
        MaybeScalar::Zero => MaybeScalar::Valid(k),
    };
    match s {
        MaybeScalar::Valid(s) => Some(s.serialize()),
        MaybeScalar::Zero => None,
    }
}

/// Adaptor-sign one CET with both vault parties.
///
/// Both parties sign the CET message under the MuSig2 aggregate key,
/// encrypted under the oracle adaptor point. Returns the aggregate
/// adaptor signature. Each partial signature is verified before
/// aggregation, so a bad partial fails here instead of producing a bad
/// aggregate. The oracle secret is needed only to derive the adaptor
/// point; pass the oracle's secret here for the prototype — in
/// production the signers receive the point, not the secret.
pub fn sign_cet_adaptor(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    oracle_sk: &SecretKey,
    terms: &VaultTerms,
    payout: &CetPayout,
    user_nonce_seed: [u8; 32],
    hp_nonce_seed: [u8; 32],
) -> Result<AdaptorSignature, AdaptorError> {
    terms.validate().map_err(|e| {
        AdaptorError::InvalidKeys(format!("vault terms are not self-consistent: {e}"))
    })?;
    let secp = secp256k1::Secp256k1::new();
    let user_pk = PublicKey::from_secret_key(&secp, user_sk);
    let hp_pk = PublicKey::from_secret_key(&secp, hp_sk);
    let message = cet_message(terms, payout);
    let adaptor_point: Point = {
        let t: Scalar = (*oracle_sk).into();
        t.base_point_mul()
    };

    // Sort the parties by compressed pubkey, as `aggregate_keys` does,
    // and keep each secret and nonce seed with its own pubkey.
    let mut signers = [
        (*user_sk, user_pk, user_nonce_seed),
        (*hp_sk, hp_pk, hp_nonce_seed),
    ];
    signers.sort_by_key(|(_, pk, _)| pk.serialize());

    let ctx = KeyAggContext::new(signers.iter().map(|(_, pk, _)| *pk))
        .map_err(|e| AdaptorError::InvalidKeys(format!("{e:?}")))?;

    sign_adaptor_with_context(&ctx, &signers, adaptor_point, message)
}

/// Sign one 32-byte message with adaptor signatures under a
/// pre-built `KeyAggContext`.
///
/// The context carries any Taproot tweak: pass the plain aggregate
/// context to sign the prototype CET message, or the context from
/// `KeyAggContext::with_unspendable_taproot_tweak` to sign the real
/// BIP-341 sighash of a CET transaction under the tweaked output key
/// (see `crate::tx::sign_cet_tx_adaptor`). The context's tweak
/// accumulator and parity are applied to each signer's secret
/// internally by `musig2`, so callers pass the plain secrets.
///
/// `signers` must be in the same order as the keys the context was
/// built from. Each partial signature is verified before aggregation.
pub(crate) fn sign_adaptor_with_context(
    ctx: &KeyAggContext,
    signers: &[(SecretKey, PublicKey, [u8; 32])],
    adaptor_point: Point,
    message: [u8; 32],
) -> Result<AdaptorSignature, AdaptorError> {
    let secnonces: Vec<SecNonce> = signers
        .iter()
        .map(|(_, pk, seed)| SecNonce::build_with_pubkey(*seed, *pk).build())
        .collect();
    let pubnonces: Vec<_> = secnonces.iter().map(SecNonce::public_nonce).collect();
    let aggnonce = AggNonce::sum(&pubnonces);

    let mut partials = Vec::with_capacity(signers.len());
    for ((sk, pk, _), secnonce) in signers.iter().zip(secnonces) {
        let scalar: Scalar = (*sk).into();
        let pubnonce = secnonce.public_nonce();
        let partial: PartialSignature =
            sign_partial(ctx, scalar, secnonce, &aggnonce, adaptor_point, message)
                .map_err(|e| AdaptorError::SigningFailed(format!("{e:?}")))?;
        // Verify our own partial before aggregating: a bad partial is
        // caught here, with the signer identified, instead of surfacing
        // as a bad aggregate.
        verify_partial_adaptor(
            ctx,
            partial,
            &aggnonce,
            adaptor_point,
            *pk,
            &pubnonce,
            message,
        )
        .map_err(|e| AdaptorError::SigningFailed(format!("partial rejected: {e:?}")))?;
        partials.push(partial);
    }

    aggregate_partial_signatures(ctx, &aggnonce, adaptor_point, partials, message)
        .map_err(|e| AdaptorError::SigningFailed(format!("{e:?}")))
}

/// Sign one 32-byte message with a plain (non-adaptor) MuSig2
/// aggregate signature under a pre-built `KeyAggContext`.
///
/// This is the refund-transaction signature (see
/// `crate::tx::sign_refund_tx`): no oracle secret is involved, so the
/// signature is complete at contract setup and either party can
/// broadcast the timelocked refund once its locktime passes. Each
/// partial signature is verified before aggregation, as in the
/// adaptor path.
pub(crate) fn sign_plain_with_context(
    ctx: &KeyAggContext,
    signers: &[(SecretKey, PublicKey, [u8; 32])],
    message: [u8; 32],
) -> Result<LiftedSignature, AdaptorError> {
    let secnonces: Vec<SecNonce> = signers
        .iter()
        .map(|(_, pk, seed)| SecNonce::build_with_pubkey(*seed, *pk).build())
        .collect();
    let pubnonces: Vec<_> = secnonces.iter().map(SecNonce::public_nonce).collect();
    let aggnonce = AggNonce::sum(&pubnonces);

    let mut partials = Vec::with_capacity(signers.len());
    for ((sk, pk, _), secnonce) in signers.iter().zip(secnonces) {
        let scalar: Scalar = (*sk).into();
        let pubnonce = secnonce.public_nonce();
        let partial: PartialSignature =
            sign_partial_plain(ctx, scalar, secnonce, &aggnonce, message)
                .map_err(|e| AdaptorError::SigningFailed(format!("{e:?}")))?;
        verify_partial_plain(ctx, partial, &aggnonce, *pk, &pubnonce, message)
            .map_err(|e| AdaptorError::SigningFailed(format!("partial rejected: {e:?}")))?;
        partials.push(partial);
    }

    aggregate_plain::<_, LiftedSignature>(ctx, &aggnonce, partials, message)
        .map_err(|e| AdaptorError::SigningFailed(format!("{e:?}")))
}

/// Verify an aggregate adaptor signature for a CET.
///
/// Checks the signature against the MuSig2 aggregate key, the CET
/// message, and the oracle adaptor point. A signature that already
/// had the oracle secret adapted into it fails here by design — it is
/// no longer an adaptor signature (see `verify_cet_signature`).
pub fn verify_cet_adaptor(
    agg_pubkey: &PublicKey,
    sig: &AdaptorSignature,
    message: &[u8; 32],
    oracle_pk: &PublicKey,
) -> Result<(), AdaptorError> {
    verify_cet_adaptor_point(agg_pubkey, sig, message, &oracle_pk.serialize())
}

/// Verify an aggregate adaptor signature against an explicit
/// adaptor point (the per-outcome point from
/// `oracle_outcome_adaptor_point`, rather than the oracle key
/// itself).
pub fn verify_cet_adaptor_point(
    agg_pubkey: &PublicKey,
    sig: &AdaptorSignature,
    message: &[u8; 32],
    adaptor_point_bytes: &[u8; 33],
) -> Result<(), AdaptorError> {
    let agg_point: Point = (*agg_pubkey).into();
    let adaptor_pk = PublicKey::from_slice(adaptor_point_bytes)
        .map_err(|e| AdaptorError::VerificationFailed(format!("bad adaptor point: {e}")))?;
    let adaptor_point: Point = adaptor_pk.into();
    verify_adaptor(agg_point, sig, message, adaptor_point)
        .map_err(|e| AdaptorError::VerificationFailed(format!("{e:?}")))
}

/// Adapt an adaptor signature with the oracle secret `t`.
///
/// Returns the valid Schnorr signature over the CET message under the
/// aggregate key, or `None` if the secret does not match the adaptor
/// point the signature was encrypted under (including the zero secret).
/// This is what the oracle's attestation enables: publishing `t` turns
/// every pre-signed CET for that price into a spendable signature.
pub fn adapt_cet_signature(
    sig: &AdaptorSignature,
    oracle_sk: &SecretKey,
) -> Option<LiftedSignature> {
    let t: Scalar = (*oracle_sk).into();
    sig.adapt::<LiftedSignature>(t)
}

/// Adapt with a raw 32-byte attestation secret (the form
/// `oracle_attestation_secret` reveals). `None` if the bytes are
/// not a valid non-zero secret or do not match the adaptor point.
pub fn adapt_cet_signature_bytes(
    sig: &AdaptorSignature,
    secret_bytes: &[u8; 32],
) -> Option<LiftedSignature> {
    let sk = SecretKey::from_byte_array(*secret_bytes).ok()?;
    adapt_cet_signature(sig, &sk)
}

/// Verify a fully adapted CET signature: a plain BIP-340 Schnorr
/// signature over the CET message under the aggregate key.
pub fn verify_cet_signature(
    agg_pubkey: &PublicKey,
    sig: &LiftedSignature,
    message: &[u8; 32],
) -> Result<(), AdaptorError> {
    let agg_point: Point = (*agg_pubkey).into();
    musig2::verify_single(agg_point, *sig, message)
        .map_err(|e| AdaptorError::VerificationFailed(format!("{e:?}")))
}

/// Recover the oracle secret from an adaptor signature and its adapted
/// form. Anyone who sees both on-chain (or in the clear) learns `t` —
/// which is exactly the point: the attestation is public once used.
/// Returns `None` when the two signatures are unrelated.
pub fn reveal_oracle_secret(
    adaptor_sig: &AdaptorSignature,
    adapted_sig: &LiftedSignature,
) -> Option<[u8; 32]> {
    let revealed: MaybeScalar = adaptor_sig.reveal_secret(adapted_sig)?;
    match revealed {
        MaybeScalar::Valid(s) => Some(s.serialize()),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cet::cet_payout;
    use crate::keys::aggregate_keys;
    use crate::terms::tests::{sateur_prototype, satusd_prototype};
    use secp256k1::Secp256k1;

    fn secret(byte: u8) -> SecretKey {
        let mut b = [0u8; 32];
        b[31] = byte;
        SecretKey::from_byte_array(b).expect("valid test secret")
    }

    fn pubkey_of(sk: &SecretKey) -> PublicKey {
        PublicKey::from_secret_key(&Secp256k1::new(), sk)
    }

    /// Aggregate key of the two prototype parties (secrets 1 and 2 —
    /// the same keys `VaultTerms` was built from in `terms::tests`).
    fn agg_pubkey() -> PublicKey {
        let agg_bytes =
            aggregate_keys(&[pubkey_of(&secret(1)), pubkey_of(&secret(2))]).expect("aggregates");
        PublicKey::from_slice(&agg_bytes).expect("valid aggregate key")
    }

    /// The full WP2 step 3 flow for one CET, run for both prototype
    /// vaults: the +10% section 3.3 CET is step 120 (11,000 bps).
    /// SATUSD: user 101,010 / HP 121,212 sats. SATEUR: user 109,091 /
    /// HP 130,909 sats. Signs it, verifies the adaptor signature,
    /// adapts it with the oracle secret, and verifies the resulting
    /// Schnorr signature.
    #[test]
    fn plus_ten_percent_cet_adaptor_round_trip_both_vaults() {
        for (terms, user, hp) in [
            (satusd_prototype(), 101_010u64, 121_212u64),
            (sateur_prototype(), 109_091u64, 130_909u64),
        ] {
            let payout = cet_payout(&terms, 120).expect("step 120 exists");
            assert_eq!(payout.price_bps, 11_000);
            assert_eq!((payout.user_sats, payout.hp_sats), (user, hp));

            let user_sk = secret(1);
            let hp_sk = secret(2);
            let oracle_sk = secret(3);
            let message = cet_message(&terms, &payout);

            let sig = sign_cet_adaptor(
                &user_sk, &hp_sk, &oracle_sk, &terms, &payout, [0x11; 32], [0x22; 32],
            )
            .expect("adaptor signing works");

            let agg_pk = agg_pubkey();
            let oracle_pk = pubkey_of(&oracle_sk);

            // The adaptor signature verifies against the aggregate key,
            // the CET message, and the oracle adaptor point — and the
            // adaptor point is exactly the oracle's public key.
            assert_eq!(oracle_adaptor_point(&oracle_sk), oracle_pk.serialize());
            verify_cet_adaptor(&agg_pk, &sig, &message, &oracle_pk).expect("adaptor verifies");

            // Adapting with the oracle secret yields a valid Schnorr
            // signature over the same message under the same key.
            let adapted = adapt_cet_signature(&sig, &oracle_sk).expect("adapts with the secret");
            verify_cet_signature(&agg_pk, &adapted, &message).expect("adapted signature verifies");

            // The pair (adaptor, adapted) reveals the oracle secret —
            // the attestation is public once the CET is spent.
            assert_eq!(
                reveal_oracle_secret(&sig, &adapted),
                Some(oracle_sk.secret_bytes())
            );
        }
    }

    #[test]
    fn adaptor_signature_is_not_a_valid_plain_signature() {
        let terms = satusd_prototype();
        let payout = cet_payout(&terms, 120).expect("step 120 exists");
        let sig = sign_cet_adaptor(
            &secret(1),
            &secret(2),
            &secret(3),
            &terms,
            &payout,
            [0x11; 32],
            [0x22; 32],
        )
        .expect("signs");
        let agg_pk = agg_pubkey();
        let message = cet_message(&terms, &payout);
        // Encrypted under the oracle point: BIP-340 verification must
        // fail until the oracle secret is adapted in.
        assert!(verify_cet_signature(&agg_pk, &sig_to_lifted(&sig), &message).is_err());
    }

    /// The adaptor signature itself is not a `LiftedSignature`; this
    /// helper adapts with the zero scalar (a no-op adapt) only so the
    /// test above can feed the raw adaptor bytes to plain verification.
    /// The zero-adapted form still fails BIP-340 verification because
    /// the oracle point is not in it.
    fn sig_to_lifted(sig: &AdaptorSignature) -> LiftedSignature {
        sig.adapt::<LiftedSignature>(MaybeScalar::Zero)
            .expect("zero adapt succeeds on a valid adaptor signature")
    }

    #[test]
    fn wrong_oracle_secret_does_not_adapt() {
        let terms = sateur_prototype();
        let payout = cet_payout(&terms, 120).expect("step 120 exists");
        let sig = sign_cet_adaptor(
            &secret(1),
            &secret(2),
            &secret(3),
            &terms,
            &payout,
            [0x11; 32],
            [0x22; 32],
        )
        .expect("signs");
        let agg_pk = agg_pubkey();
        let message = cet_message(&terms, &payout);
        // Adapting with a different secret produces a signature that
        // does not verify.
        let wrong = adapt_cet_signature(&sig, &secret(4)).expect("adapt returns a signature");
        assert!(verify_cet_signature(&agg_pk, &wrong, &message).is_err());
        // `reveal_secret` recovers whatever scalar relates the pair —
        // here the wrong secret that was actually used, not the oracle
        // secret. The pair is internally consistent but not the
        // attestation.
        assert_eq!(
            reveal_oracle_secret(&sig, &wrong),
            Some(secret(4).secret_bytes())
        );
        assert_ne!(
            reveal_oracle_secret(&sig, &wrong),
            Some(secret(3).secret_bytes())
        );
    }

    #[test]
    fn adaptor_signature_binds_the_cet_message() {
        let terms = satusd_prototype();
        let payout_10 = cet_payout(&terms, 120).expect("+10% CET");
        let payout_minus_10 = cet_payout(&terms, 80).expect("-10% CET");
        assert_eq!(
            (payout_minus_10.user_sats, payout_minus_10.hp_sats),
            (123_457, 98_765)
        );
        let sig = sign_cet_adaptor(
            &secret(1),
            &secret(2),
            &secret(3),
            &terms,
            &payout_10,
            [0x11; 32],
            [0x22; 32],
        )
        .expect("signs");
        let agg_pk = agg_pubkey();
        let oracle_pk = pubkey_of(&secret(3));
        // The +10% signature does not verify against the -10% message,
        // nor against a message whose payout moved by a single satoshi.
        let other_message = cet_message(&terms, &payout_minus_10);
        assert!(verify_cet_adaptor(&agg_pk, &sig, &other_message, &oracle_pk).is_err());
        let mut moved = payout_10;
        moved.user_sats += 1;
        moved.hp_sats -= 1;
        let moved_message = cet_message(&terms, &moved);
        assert_ne!(moved_message, cet_message(&terms, &payout_10));
        assert!(verify_cet_adaptor(&agg_pk, &sig, &moved_message, &oracle_pk).is_err());
        // And the wrong oracle key does not verify either.
        assert!(verify_cet_adaptor(
            &agg_pk,
            &sig,
            &cet_message(&terms, &payout_10),
            &pubkey_of(&secret(4))
        )
        .is_err());
    }

    #[test]
    fn adaptor_signature_binds_the_vault_and_currency() {
        // The SATUSD +10% signature must not verify against the
        // SATEUR +10% message: same step, same grid price in bps,
        // different vault id (the currency tag is in the hash).
        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let payout_usd = cet_payout(&usd, 120).expect("+10% CET");
        let payout_eur = cet_payout(&eur, 120).expect("+10% CET");
        assert_ne!(usd.vault_id, eur.vault_id);
        assert_ne!(
            cet_message(&usd, &payout_usd),
            cet_message(&eur, &payout_eur)
        );
        let sig = sign_cet_adaptor(
            &secret(1),
            &secret(2),
            &secret(3),
            &usd,
            &payout_usd,
            [0x11; 32],
            [0x22; 32],
        )
        .expect("signs");
        let agg_pk = agg_pubkey();
        let oracle_pk = pubkey_of(&secret(3));
        assert!(
            verify_cet_adaptor(&agg_pk, &sig, &cet_message(&eur, &payout_eur), &oracle_pk).is_err()
        );
        // And the SATEUR signature does not verify on the SATUSD message.
        let sig_eur = sign_cet_adaptor(
            &secret(1),
            &secret(2),
            &secret(3),
            &eur,
            &payout_eur,
            [0x11; 32],
            [0x22; 32],
        )
        .expect("signs");
        assert!(verify_cet_adaptor(
            &agg_pk,
            &sig_eur,
            &cet_message(&usd, &payout_usd),
            &oracle_pk
        )
        .is_err());
    }

    #[test]
    fn cet_message_binds_all_payout_fields() {
        let terms = satusd_prototype();
        let base = cet_payout(&terms, 120).expect("step 120 exists");
        let m0 = cet_message(&terms, &base);
        // Deterministic: same inputs, same message.
        assert_eq!(m0, cet_message(&terms, &base));
        // Each field moves the message.
        let mut step = base;
        step.step += 1;
        assert_ne!(m0, cet_message(&terms, &step));
        let mut price = base;
        price.price_bps += 50;
        assert_ne!(m0, cet_message(&terms, &price));
        let mut hp = base;
        hp.hp_sats += 1;
        assert_ne!(m0, cet_message(&terms, &hp));
        // The other currency's vault (different P0, different vault
        // id) has different messages even for the same step.
        let eur = sateur_prototype();
        let eur_base = cet_payout(&eur, 120).expect("step 120 exists");
        assert_ne!(m0, cet_message(&eur, &eur_base));
    }

    #[test]
    fn different_nonce_seeds_still_verify() {
        let terms = sateur_prototype();
        let payout = cet_payout(&terms, 120).expect("step 120 exists");
        let agg_pk = agg_pubkey();
        let oracle_pk = pubkey_of(&secret(3));
        let message = cet_message(&terms, &payout);
        let a = sign_cet_adaptor(
            &secret(1),
            &secret(2),
            &secret(3),
            &terms,
            &payout,
            [0x11; 32],
            [0x22; 32],
        )
        .expect("signs with seed set A");
        let b = sign_cet_adaptor(
            &secret(1),
            &secret(2),
            &secret(3),
            &terms,
            &payout,
            [0x33; 32],
            [0x44; 32],
        )
        .expect("signs with seed set B");
        // Different nonces, different adaptor signatures, both valid.
        assert_ne!(a, b);
        verify_cet_adaptor(&agg_pk, &a, &message, &oracle_pk).expect("A verifies");
        verify_cet_adaptor(&agg_pk, &b, &message, &oracle_pk).expect("B verifies");
    }
    #[test]
    fn python_oracle_vector_matches_rust_outcome_point() {
        // Shared cross-language vector with the WP3 oracle service
        // (prototype/oracle/tests/test_dlc.py): prototype SATUSD
        // vault, step 120 (+10%, user 101,010 / HP 121,212), oracle
        // secret 3, announced nonce secret 4. The Python
        // announcement/attestation must produce byte-identical
        // message, outcome point and revealed secret, or the
        // oracle's reveal completes nothing pre-signed here.
        let terms = satusd_prototype();
        assert_eq!(
            terms.vault_id_hex(),
            "7cf6424a526ddd91dde3df85f61046fcc2a19d59be3bbfd7c70c54444db327e1"
        );
        let payout = cet_payout(&terms, 120).expect("step 120 exists");
        let message = cet_message(&terms, &payout);
        assert_eq!(
            message
                .iter()
                .map(|b| format!("{b:02x}"))
                .collect::<String>(),
            "1af0833ff6076471d9db1e7436d541d2c5c32bfabe134cd3d5b3ff7f2276da18"
        );
        let point = oracle_outcome_adaptor_point(
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            &payout,
        )
        .expect("outcome point exists");
        assert_eq!(
            point.iter().map(|b| format!("{b:02x}")).collect::<String>(),
            "02b5e7040e5313128126ef5a5b51b59be74cf15e5d3fb4457e303c79e2cc94877b"
        );
        let revealed = oracle_attestation_secret(&secret(3), &secret(4), &terms, &payout)
            .expect("attestation secret exists");
        assert_eq!(
            revealed
                .iter()
                .map(|b| format!("{b:02x}"))
                .collect::<String>(),
            "0722ec5e5b8b7f5701c99b47dff1461555bb0fee4469fb520d1583243b3bdfa4"
        );
    }
}
