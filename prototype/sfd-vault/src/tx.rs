//! Hand-rolled CET transaction builder (PHASE1_PLAN.md WP2 step 4).
//!
//! Builds the funding output and the CET transactions on `rust-bitcoin`
//! and computes the real BIP-341 Taproot sighash that the adaptor
//! signatures sign. This replaces the prototype CET message
//! (`adaptor::cet_message`, SHA-256 of the canonical CET encoding)
//! with the sighash of an actual transaction spending the funding
//! output — the signature the CET needs on Signet. Same code shape as
//! the SATD run's `satd-vault/src/tx.rs`, ported here to both SFD
//! prototype vaults (SATUSD and SATEUR).
//!
//! Vaults are key-path-only Taproot outputs: no script tree, so the
//! BIP 341 tweak is `hash_TapTweak(internal_key)` and the output key
//! is `internal + tweak*G`. The tweak is computed three independent
//! ways and the tests require them to agree:
//!
//! * the `bitcoin` crate's `TaprootSpendInfo` (library path),
//! * a manual tagged-hash + `secp256k1` tweak-add (reference path),
//! * `musig2`'s `KeyAggContext::with_unspendable_taproot_tweak`
//!   (signing path — the context the adaptor signatures are made
//!   under, so the key that signs is the key that spends).
//!
//! All three are also pinned against the BIP 341 wallet test vector
//! for the key-path-only case (bitcoin/bips
//! `bip-0341/wallet-test-vectors.json`, first entry).
//!
//! Fee rule (adversarial audit 2026-12-17, C1/P0-1): the miner fee
//! comes out of the HP's share whenever that share covers the agreed
//! fee plus the P2TR dust threshold, so the user is paid exactly the
//! section 3.3 row there. When it does not -- at the floor step the HP
//! share is 0 -- the HP output is omitted entirely and the CET is a
//! single-output transaction to the user; the effective fee is
//! `max(agreed fee, HP share)` (`cet_effective_fee_sats`), so the
//! user pays only the shortfall `agreed fee - HP share`, at most the
//! whole agreed fee (e.g. 200 sats on a 222,222-sat vault, 0.09% of
//! 2C) in the worst case, and the user row is exact whenever the HP
//! share covers the fee. This was chosen over an explicit
//! `fee_reserve` funded at opening: a reserve changes the funding
//! output away from the class total (`2C` at 2x, `3C` at 1.5x),
//! rippling through terms, funding PSBT shares, refund and roll
//! splits and every receiving gate, and leaves the reserve-minus-fee remainder to allocate at every other
//! step, all to save the user at most one agreed CET fee in the one
//! state where the HP has already lost its whole collateral. The
//! shortfall rule keeps the class total exact, conserves satoshis
//! exactly at every step, and makes every grid CET relayable
//! when the agreed fee is positive. With `fee_sats = 0` a two-output CET still
//! reproduces the section 3.3 rows exactly (and, carrying no fee,
//! still refuses completion). SOL-07's TRUC v3 + Pay-to-Anchor +
//! CPFP package was measured on this machine's Core 32.1.0 regtest
//! (`prototype/regtest/probe_truc_p2a.py`): it works, but an unspent
//! ephemeral anchor is rejected as dust even on a fee-paying v3
//! transaction, so a CET is either package-only or self-relaying,
//! never both; and its "peg error 0" only moves the fee (plus the
//! child's ~150 vB) to whoever funds the child, requiring a
//! separate fee UTXO in the crash state. The shortfall CET above
//! self-relays and its user output can still be CPFP-bumped if the
//! agreed fee is ever too low; a keeper-paid P2A variant stays a
//! documented option, not the default.
//!
//! Signet only. No mainnet transaction, no real BTC, no token.

use bitcoin::address::KnownHrp;
use bitcoin::hashes::{hash160, Hash};
use bitcoin::key::UntweakedPublicKey;
use bitcoin::psbt::Psbt;
use bitcoin::sighash::{EcdsaSighashType, Prevouts, SighashCache, TapSighashType};
use bitcoin::taproot::TaprootSpendInfo;
use bitcoin::{absolute::LockTime, transaction::Version};
use bitcoin::{Address, Amount, Network, OutPoint, ScriptBuf, Sequence, Transaction, TxIn, TxOut};
use musig2::adaptor::{
    aggregate_partial_signatures as aggregate_adaptor_partials,
    sign_partial as sign_partial_adaptor, verify_partial as verify_partial_adaptor,
};
use musig2::secp::{MaybeScalar, Point, Scalar};
use musig2::{
    aggregate_partial_signatures as aggregate_plain_partials, sign_partial as sign_partial_plain,
    verify_partial as verify_partial_plain, AdaptorSignature, AggNonce, BinaryEncoding,
    KeyAggContext, LiftedSignature, PartialSignature, PubNonce, SecNonce,
};
use secp256k1::{Keypair, PublicKey, Secp256k1, SecretKey, XOnlyPublicKey};
use sha2::{Digest, Sha256};

use crate::adaptor::{
    adapt_cet_signature_bytes, oracle_outcome_adaptor_point, sign_adaptor_with_context,
    sign_plain_with_context, verify_cet_adaptor_point, verify_cet_signature, AdaptorError,
};
use crate::cet::CetPayout;
use crate::terms::{
    Currency, VaultTerms, REFUND_LOCKTIME_MAX_DELAY_SECONDS, REFUND_LOCKTIME_MIN_GRACE_SECONDS,
};

/// Error building a CET transaction or its sighash.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TxError {
    /// The keys could not be aggregated or tweaked.
    InvalidKeys(String),
    /// The CET transaction could not be built (bad payout, fee, or outpoint).
    InvalidTransaction(String),
    /// Adaptor signing of the sighash failed.
    SigningFailed(String),
}

impl std::fmt::Display for TxError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            TxError::InvalidKeys(e) => write!(f, "key error: {e}"),
            TxError::InvalidTransaction(e) => write!(f, "invalid CET transaction: {e}"),
            TxError::SigningFailed(e) => write!(f, "adaptor signing failed: {e}"),
        }
    }
}

impl std::error::Error for TxError {}

impl From<AdaptorError> for TxError {
    fn from(e: AdaptorError) -> Self {
        match e {
            AdaptorError::InvalidKeys(msg) => TxError::InvalidKeys(msg),
            AdaptorError::SigningFailed(msg) => TxError::SigningFailed(msg),
            AdaptorError::VerificationFailed(msg) => TxError::SigningFailed(msg),
        }
    }
}

/// BIP 340/341 tagged hash: `SHA256(SHA256(tag) || SHA256(tag) || msg)`.
pub(crate) fn tagged_hash(tag: &str, msg: &[u8]) -> [u8; 32] {
    let tag_hash = Sha256::digest(tag.as_bytes());
    let mut hasher = Sha256::new();
    hasher.update(tag_hash);
    hasher.update(tag_hash);
    hasher.update(msg);
    hasher.finalize().into()
}

/// BIP 341 TapTweak for a key-path-only vault (no script tree):
/// `hash_TapTweak(internal_key_bytes)`.
pub fn tap_tweak(internal_xonly: &[u8; 32]) -> [u8; 32] {
    tagged_hash("TapTweak", internal_xonly)
}

/// Taproot output key computed manually: `internal + tweak*G`, via
/// secp256k1 0.31. Independent of the `bitcoin` crate — the tests
/// cross-check it against the crate's `TaprootSpendInfo` and the
/// BIP 341 wallet test vector.
pub fn taproot_output_key_manual(
    secp: &Secp256k1<secp256k1::All>,
    internal: &XOnlyPublicKey,
) -> Result<XOnlyPublicKey, TxError> {
    let tweak = tap_tweak(&internal.serialize());
    // secp256k1 0.31's Scalar (the `add_tweak` below takes it); the
    // `musig2` Scalar imported above is a different type.
    let scalar = secp256k1::Scalar::from_be_bytes(tweak)
        .map_err(|e| format!("tap tweak is not a valid scalar: {e}"))
        .map_err(TxError::InvalidKeys)?;
    let (tweaked, _parity) = internal
        .add_tweak(secp, &scalar)
        .map_err(|e| format!("taproot tweak failed: {e}"))
        .map_err(TxError::InvalidKeys)?;
    Ok(tweaked)
}

/// Convert our secp256k1 0.31 x-only key into the `bitcoin` crate's
/// untweaked key. The crates pin different secp256k1 versions (0.31
/// vs 0.29), so the conversion goes through the 32-byte x-only
/// serialization — an x-only key is just its 32-byte x coordinate
/// in both versions.
pub fn to_untweaked(key: &XOnlyPublicKey) -> Result<UntweakedPublicKey, TxError> {
    // secp256k1 0.29 (the `bitcoin` crate's version) parses x-only
    // keys with `from_slice`; 0.31 renamed it `from_byte_array`.
    UntweakedPublicKey::from_slice(&key.serialize())
        .map_err(|e| format!("untweaked key conversion failed: {e}"))
        .map_err(TxError::InvalidKeys)
}

/// Taproot output key via the `bitcoin` crate (key-path-only, no
/// script tree), returned as our secp256k1 0.31 x-only key.
pub fn taproot_output_key(internal: &XOnlyPublicKey) -> Result<XOnlyPublicKey, TxError> {
    let secp = bitcoin::secp256k1::Secp256k1::new();
    let untweaked = to_untweaked(internal)?;
    let info = TaprootSpendInfo::new_key_spend(&secp, untweaked, None);
    let tweaked = info.output_key().to_x_only_public_key();
    XOnlyPublicKey::from_byte_array(tweaked.serialize())
        .map_err(|e| format!("tweaked key conversion failed: {e}"))
        .map_err(TxError::InvalidKeys)
}

/// The vault's Taproot internal key: the x-only form of the MuSig2
/// aggregate of the two parties' keys (order-independent, as in
/// `keys::aggregate_keys`). The parity byte of the compressed aggregate
/// is dropped — a Taproot internal key is x-only by definition.
pub fn aggregate_internal_key(
    user_pk: &PublicKey,
    hp_pk: &PublicKey,
) -> Result<XOnlyPublicKey, TxError> {
    let agg = crate::keys::aggregate_keys(&[*user_pk, *hp_pk])
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    XOnlyPublicKey::from_byte_array(agg[1..].try_into().expect("33-byte key minus prefix"))
        .map_err(|e| TxError::InvalidKeys(format!("aggregate key is not x-only: {e}")))
}

/// Human-readable part for a network: Signet and testnet share "tb".
fn hrp_for(network: Network) -> KnownHrp {
    match network {
        Network::Bitcoin => KnownHrp::Mainnet,
        Network::Testnet | Network::Testnet4 | Network::Signet => KnownHrp::Testnets,
        Network::Regtest => KnownHrp::Regtest,
    }
}

/// Bech32m P2TR funding address for a vault internal key on the
/// given network (Signet for Phase 1).
pub fn funding_address(internal: &XOnlyPublicKey, network: Network) -> Result<Address, TxError> {
    let secp = bitcoin::secp256k1::Secp256k1::new();
    let untweaked = to_untweaked(internal)?;
    Ok(Address::p2tr(&secp, untweaked, None, hrp_for(network)))
}

/// P2TR scriptPubKey for a key-path-only output keyed to `internal`.
/// The witness program is network-independent; only the address hrp
/// changes between networks.
pub fn p2tr_script_pubkey(internal: &XOnlyPublicKey) -> Result<ScriptBuf, TxError> {
    Ok(funding_address(internal, Network::Signet)?.script_pubkey())
}

/// Refuse terms whose derived fields (`collateral_sats`,
/// `maturity`, `vault_id`) do not re-derive from the defining
/// fields. Every builder, signer, and verifier reaches this through
/// `terms_party_keys`, `check_signers_match_terms`, or an explicit
/// call where it touches neither (refund/roll builders, setup
/// encoders): terms are public-field data a counterparty can hand
/// over edited, and an inflated collateral field otherwise flows
/// into the funding output, both funding shares, and the CET grid
/// while the user's `M / P1` share stays put — the HP keeps the
/// invented excess at settlement.
fn check_terms_valid(terms: &VaultTerms) -> Result<(), TxError> {
    terms.validate().map_err(|e| {
        TxError::InvalidTransaction(format!("vault terms are not self-consistent: {e}"))
    })
}

/// The pair identity every WP5 pair gate requires, judged before
/// the gate's own cross-checks: the two legs must be the actual
/// WP5 pair — one SATUSD vault and one SATEUR vault, naming the
/// same user key and the same HP key (not swapped). Checking only
/// that the vault ids differ let a second dollar vault (same
/// parties, created a second later) pair with the first at every
/// pair gate: both legs would be pre-signed and funded, SATEUR
/// would never be built, and the WP6 cross-rate claim would have
/// no euro leg while looking complete. A euro leg naming a
/// different HP passed too, although WP5 funds both vaults from
/// the same two wallets and settles them as one pair — the
/// stranger HP's collateral would be locked in a vault the pair
/// accounting does not know. `gate` names the calling gate in
/// the refusal. Signs and broadcasts nothing.
fn check_wp5_pair(first: &VaultTerms, second: &VaultTerms, gate: &str) -> Result<(), TxError> {
    check_terms_valid(first)?;
    check_terms_valid(second)?;
    if first.vault_id == second.vault_id {
        return Err(TxError::InvalidTransaction(format!(
            "{gate} pair names the same vault twice; WP5 pre-signs \
             and funds two distinct vaults"
        )));
    }
    // Explicit pair, not just "different currencies": since the
    // Phase 2 widening a BRL vault is a valid terms currency, and
    // a USD/BRL (or EUR/BRL) pair would otherwise pass a
    // same-currency check and leave the WP6 cross without its
    // euro leg while looking complete. The WP5 pair is exactly
    // one SATUSD and one SATEUR; a Signet SATBRL vault is a
    // later, separate acceptance, not a WP5 leg.
    if !matches!(
        (first.currency, second.currency),
        (Currency::Usd, Currency::Eur) | (Currency::Eur, Currency::Usd)
    ) {
        return Err(TxError::InvalidTransaction(format!(
            "{gate} pair must be one SATUSD and one SATEUR vault; \
             any other pairing leaves a leg of WP5 unbuilt and \
             the WP6 cross without a leg"
        )));
    }
    if first.user_pubkey != second.user_pubkey || first.hp_pubkey != second.hp_pubkey {
        return Err(TxError::InvalidKeys(format!(
            "{gate} pair must name the same user and HP keys in \
             both vaults; WP5 funds both legs from the same two \
             wallets and settles them as one pair"
        )));
    }
    Ok(())
}

/// The two party keys named in the terms, parsed.
pub(crate) fn terms_party_keys(terms: &VaultTerms) -> Result<(PublicKey, PublicKey), TxError> {
    check_terms_valid(terms)?;
    let user_pk = PublicKey::from_slice(&terms.user_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad user key in terms: {e}")))?;
    let hp_pk = PublicKey::from_slice(&terms.hp_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad HP key in terms: {e}")))?;
    Ok((user_pk, hp_pk))
}

/// This vault's funding output, derived from the terms alone: the
/// MuSig2 aggregate of the terms' party keys, the class total
/// (`2C` at 2x, `3C` at 1.5x) in satoshis. Every
/// builder, signer, and verifier compares against this instead of
/// trusting a caller-supplied key or output.
pub(crate) fn expected_funding_txout(terms: &VaultTerms) -> Result<TxOut, TxError> {
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    let internal = aggregate_internal_key(&user_pk, &hp_pk)?;
    Ok(TxOut {
        value: Amount::from_sat(terms.total_sats()),
        script_pubkey: p2tr_script_pubkey(&internal)?,
    })
}

/// Refuse a funding output that is not this vault's own. Signing a
/// CET or refund against another script (or another amount) makes
/// signatures that cannot spend the output the wallets actually
/// fund — a failure that would otherwise surface only at
/// settlement, or when the oracle went silent and the refund was
/// the only exit.
pub(crate) fn check_funding_txout_is_vaults(
    terms: &VaultTerms,
    funding: &TxOut,
) -> Result<(), TxError> {
    if *funding != expected_funding_txout(terms)? {
        return Err(TxError::InvalidTransaction(
            "funding output is not this vault's Taproot output for its \
             class total (2C at 2x, 3C at 1.5x)"
                .to_string(),
        ));
    }
    Ok(())
}

/// Refuse signer secrets that are not the terms' party keys, in
/// their named roles. The aggregate is order-independent, so swapped
/// secrets would still sign — but the payouts, the vault id, and the
/// nonce-seed derivation all name the parties by role, and a foreign
/// secret signs under an aggregate that cannot spend this vault.
fn check_signers_match_terms(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    terms: &VaultTerms,
) -> Result<(PublicKey, PublicKey), TxError> {
    check_terms_valid(terms)?;
    let secp = Secp256k1::new();
    let user_pk = PublicKey::from_secret_key(&secp, user_sk);
    let hp_pk = PublicKey::from_secret_key(&secp, hp_sk);
    if user_pk.serialize() != terms.user_pubkey {
        return Err(TxError::InvalidKeys(
            "user secret does not match the user key in the terms".to_string(),
        ));
    }
    if hp_pk.serialize() != terms.hp_pubkey {
        return Err(TxError::InvalidKeys(
            "HP secret does not match the HP key in the terms".to_string(),
        ));
    }
    Ok((user_pk, hp_pk))
}

/// The funding output: the whole vault total (`2C`/`3C` sats) locked
/// to the Taproot output key of the vault's aggregate internal key.
/// The internal key must be the aggregate of the terms' party keys:
/// it is the one output both wallets pay into, and a foreign (or
/// single-party) internal key would lock the total to somebody else
/// while every amount still looked right.
pub fn funding_txout(terms: &VaultTerms, internal: &XOnlyPublicKey) -> Result<TxOut, TxError> {
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    if *internal != aggregate_internal_key(&user_pk, &hp_pk)? {
        return Err(TxError::InvalidKeys(
            "internal key is not the MuSig2 aggregate of the terms' party keys".to_string(),
        ));
    }
    expected_funding_txout(terms)
}

/// One wallet UTXO offered as a party's funding input: the outpoint
/// it spends and the output being spent (value + scriptPubKey). The
/// pair is what a BIP 174 PSBT carries as `witness_utxo`, so each
/// wallet can verify what it is signing without chain access.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FundingInput {
    /// The UTXO being spent.
    pub outpoint: OutPoint,
    /// The spent output (value + scriptPubKey).
    pub txout: TxOut,
}

/// Bitcoin Core's default dust threshold for a change output, in
/// satoshis (relay policy at the 3 sat/vB dust relay fee, not a
/// consensus rule): P2WPKH 294, P2WSH/P2TR 330, P2PKH 546, P2SH 540.
/// `None` for a non-standard script — change must go to a standard
/// wallet output whose relayability this builder can judge.
fn dust_threshold_sats(script: &ScriptBuf) -> Option<u64> {
    if script.is_p2wpkh() {
        Some(294)
    } else if script.is_p2wsh() || script.is_p2tr() {
        Some(330)
    } else if script.is_p2pkh() {
        Some(546)
    } else if script.is_p2sh() {
        Some(540)
    } else {
        None
    }
}

/// One side's funding arithmetic: the side must cover its own
/// collateral plus its own explicit fee share, and whatever is left
/// is its change. Returns the change in satoshis. A side that is
/// short is refused even if the other side overfunds — the vault is
/// the user's `C` plus the HP's class side (`C` at 2x, `2C` at
/// 1.5x), and one party silently covering the other's collateral
/// would change who is hedged. Dust change is refused rather than
/// built: a change output below the relay dust threshold makes the
/// whole funding transaction non-relayable, and folding it into the
/// fee silently would change the fee the parties agreed; the caller
/// adjusts the input selection or the fee share instead.
fn side_change_sats(
    side: &str,
    inputs: &[FundingInput],
    obligation_what: &str,
    collateral_sats: u64,
    fee_share_sats: u64,
    change_script: &ScriptBuf,
    funding_script: &ScriptBuf,
) -> Result<u64, TxError> {
    if inputs.is_empty() {
        return Err(TxError::InvalidTransaction(format!(
            "{side} side offers no funding inputs"
        )));
    }
    let mut total: u64 = 0;
    for input in inputs {
        if !input.txout.script_pubkey.is_witness_program() {
            return Err(TxError::InvalidTransaction(format!(
                "{side} input {} is not a SegWit output; the funding \
                 PSBT carries witness UTXOs only",
                input.outpoint
            )));
        }
        total = total
            .checked_add(input.txout.value.to_sat())
            .ok_or_else(|| TxError::InvalidTransaction(format!("{side} inputs overflow")))?;
    }
    let needed = collateral_sats
        .checked_add(fee_share_sats)
        .ok_or_else(|| TxError::InvalidTransaction(format!("{side} collateral + fee overflow")))?;
    if total < needed {
        return Err(TxError::InvalidTransaction(format!(
            "{side} inputs total {total} sats, below its {obligation_what} \
             {collateral_sats} + fee share {fee_share_sats} = {needed}"
        )));
    }
    let change = total - needed;
    if change > 0 {
        if change_script == funding_script {
            return Err(TxError::InvalidTransaction(format!(
                "{side} change script is the vault funding script; \
                 change would lock into the vault key as a second, \
                 unaccounted output"
            )));
        }
        match dust_threshold_sats(change_script) {
            None => {
                return Err(TxError::InvalidTransaction(format!(
                    "{side} change script is not a standard wallet output"
                )))
            }
            Some(dust) if change < dust => {
                return Err(TxError::InvalidTransaction(format!(
                    "{side} change {change} sats is below the {dust}-sat \
                     dust threshold for its script; adjust the inputs \
                     or the fee share"
                )))
            }
            _ => {}
        }
    }
    Ok(change)
}

/// Build the unsigned funding transaction for one vault as a BIP 174
/// PSBT (PHASE1_PLAN.md WP5, first slice — built offline, before any
/// faucet coins exist, so WP5 starts at signing, not at construction).
///
/// Shape: the user's inputs first, then the HP's; output 0 is the
/// funding output (the class total to the vault's Taproot key — the
/// outpoint every CET spends, so its index is fixed), then each
/// side's change output when that side has change. Each side covers
/// exactly its own collateral plus its own explicit fee share -- the
/// user's `C` and the HP's `hp_collateral_sats()` (`2C` at 1.5x, so
/// an HP offering the 2x share is refused as short, by amount); who
/// pays the funding fee is the caller's stated choice, never a
/// default buried here. Inputs carry final sequence (no RBF): a
/// replacement funding transaction would have a different txid and
/// invalidate every CET adaptor-signed against this one.
///
/// Every PSBT input carries its `witness_utxo`, so the two wallets
/// (`sfd-user`, `sfd-hp`) can each sign their own inputs with
/// `walletprocesspsbt`, combine, finalize, and broadcast through the
/// public API. This builder signs nothing and broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn funding_psbt(
    terms: &VaultTerms,
    internal: &XOnlyPublicKey,
    user_inputs: &[FundingInput],
    hp_inputs: &[FundingInput],
    user_change_script: &ScriptBuf,
    hp_change_script: &ScriptBuf,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<Psbt, TxError> {
    // The legacy v1 shape, byte for byte: no carried output, so
    // the shared builder below emits exactly the transaction it
    // always emitted (pinned against a base-commit PSBT in
    // `crate::fund_fee`'s tests).
    funding_psbt_carrying(
        terms,
        internal,
        user_inputs,
        hp_inputs,
        user_change_script,
        hp_change_script,
        user_fee_sats,
        hp_fee_sats,
        None,
    )
}

/// The one funding builder, with an optional second output the
/// USER side carries (insured terms v2's fund fee output,
/// `crate::fund_fee`, DECISIONS.md section 43): output 0 stays
/// the vault the CETs spend, the carried output is output 1
/// exactly as given, then change. The user's obligation grows by
/// the carried amount and nothing else moves -- the HP side, the
/// class total, the fee shares and every refusal are the v1
/// builder's, because there is only one builder. A carried
/// output paying the vault script (a second unaccounted vault
/// output) or either change script (premium and change
/// indistinguishable on chain) refuses by name.
#[allow(clippy::too_many_arguments)]
pub(crate) fn funding_psbt_carrying(
    terms: &VaultTerms,
    internal: &XOnlyPublicKey,
    user_inputs: &[FundingInput],
    hp_inputs: &[FundingInput],
    user_change_script: &ScriptBuf,
    hp_change_script: &ScriptBuf,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    carried: Option<(&TxOut, &str)>,
) -> Result<Psbt, TxError> {
    if terms.collateral_sats == 0 {
        return Err(TxError::InvalidTransaction(
            "collateral is 0 sats; mint too small to fund".to_string(),
        ));
    }
    if user_fee_sats + hp_fee_sats == 0 {
        return Err(TxError::InvalidTransaction(
            "funding fee is 0 sats in total; a zero-fee funding \
             transaction would not relay (one side may pay zero if \
             the other covers the fee)"
                .to_string(),
        ));
    }
    // The same UTXO offered by both sides (or twice by one side)
    // would be counted twice toward the collateral and produce a
    // transaction that spends it twice — invalid on chain, and the
    // vault would look funded in the arithmetic while one side
    // contributed nothing.
    let mut seen: Vec<OutPoint> = Vec::new();
    for input in user_inputs.iter().chain(hp_inputs.iter()) {
        if seen.contains(&input.outpoint) {
            return Err(TxError::InvalidTransaction(format!(
                "funding input {} is offered more than once",
                input.outpoint
            )));
        }
        seen.push(input.outpoint);
    }
    let funding = funding_txout(terms, internal)?;
    let (user_obligation_what, user_obligation) = match carried {
        None => ("collateral", terms.collateral_sats),
        Some((output, what)) => {
            if output.value.to_sat() == 0 {
                return Err(TxError::InvalidTransaction(format!(
                    "carried {what} output is 0 sats"
                )));
            }
            if output.script_pubkey == funding.script_pubkey {
                return Err(TxError::InvalidTransaction(format!(
                    "carried {what} output pays the vault funding \
                     script; it would lock into the vault key as a \
                     second, unaccounted output"
                )));
            }
            if &output.script_pubkey == user_change_script
                || &output.script_pubkey == hp_change_script
            {
                return Err(TxError::InvalidTransaction(format!(
                    "carried {what} output pays a change script; \
                     premium and change must stay distinguishable"
                )));
            }
            let obligation = terms
                .collateral_sats
                .checked_add(output.value.to_sat())
                .ok_or_else(|| {
                    TxError::InvalidTransaction(
                        "user collateral + carried output overflow".to_string(),
                    )
                })?;
            ("collateral + fund premium", obligation)
        }
    };
    let user_change = side_change_sats(
        "user",
        user_inputs,
        user_obligation_what,
        user_obligation,
        user_fee_sats,
        user_change_script,
        &funding.script_pubkey,
    )?;
    let hp_change = side_change_sats(
        "hp",
        hp_inputs,
        "collateral",
        terms.hp_collateral_sats(),
        hp_fee_sats,
        hp_change_script,
        &funding.script_pubkey,
    )?;

    let mut output = vec![funding];
    if let Some((carried_output, _)) = carried {
        output.push(carried_output.clone());
    }
    if user_change > 0 {
        output.push(TxOut {
            value: Amount::from_sat(user_change),
            script_pubkey: user_change_script.clone(),
        });
    }
    if hp_change > 0 {
        output.push(TxOut {
            value: Amount::from_sat(hp_change),
            script_pubkey: hp_change_script.clone(),
        });
    }
    let tx = Transaction {
        version: Version(2),
        lock_time: LockTime::ZERO,
        input: user_inputs
            .iter()
            .chain(hp_inputs.iter())
            .map(|input| TxIn {
                previous_output: input.outpoint,
                script_sig: ScriptBuf::new(),
                sequence: Sequence::MAX,
                witness: Default::default(),
            })
            .collect(),
        output,
    };
    let mut psbt = Psbt::from_unsigned_tx(tx)
        .map_err(|e| TxError::InvalidTransaction(format!("funding PSBT failed: {e}")))?;
    for (psbt_input, input) in psbt
        .inputs
        .iter_mut()
        .zip(user_inputs.iter().chain(hp_inputs.iter()))
    {
        psbt_input.witness_utxo = Some(input.txout.clone());
    }
    // Conservation, checked the way a signer checks it: the PSBT's
    // own fee (inputs minus outputs, from the witness UTXOs) must
    // equal the two stated fee shares exactly.
    let fee = psbt
        .fee()
        .map_err(|e| TxError::InvalidTransaction(format!("funding PSBT fee failed: {e}")))?
        .to_sat();
    if fee != user_fee_sats + hp_fee_sats {
        return Err(TxError::InvalidTransaction(format!(
            "funding PSBT fee {fee} != stated fee shares {} + {}",
            user_fee_sats, hp_fee_sats
        )));
    }
    Ok(psbt)
}

/// The receiving party's gate for a funding PSBT, mirroring
/// `verify_presigned_cets` for the CET set, `verify_signed_refund`
/// for the refund, and `verify_signed_roll` for the roll: the PSBT
/// is built by one side and handed to the other to sign, and until
/// now nothing checked the handed-over copy — a redirected change
/// output, a one-satoshi change shave folded into the fee, an extra
/// output, an RBF-signalling sequence (a replacement funding tx
/// would invalidate every pre-signed CET), or a `SIGHASH_SINGLE`
/// type asking the wallet to sign something weaker than the whole
/// transaction would all reach `walletprocesspsbt` unchallenged.
/// BIP 174 is explicit that a signer must check what it signs
/// against what it expects; this is that check for the funding leg.
///
/// With no secrets, the expected PSBT is re-derived from the agreed
/// terms, inputs, change scripts, and fee shares (the same builder
/// the sender used, so every builder refusal — short side, duplicate
/// UTXO, dust change, zero total fee — applies here too) and the
/// received PSBT must equal it exactly: same unsigned transaction
/// (inputs in order, final sequence, output 0 the funding output,
/// change exact), each input map carrying only the agreed
/// `witness_utxo`, output maps empty, and no global fields beyond
/// the unsigned transaction. Exactness is the point, as with the
/// ledger's exact-shape records: a field this gate does not
/// understand (partial signature, sighash type, redeem/witness
/// script, derivation path, proprietary or unknown key-value) is a
/// claim the receiving party never agreed to, so it is refused
/// rather than ignored. That makes this a pre-signing gate: both
/// parties verify the same unsigned PSBT, then each signs its own
/// copy; a PSBT that already carries a wallet's partial signatures
/// or derivations is refused by design, not verified.
///
/// Honest limit: the agreed inputs are public claims too. The gate
/// proves the PSBT spends exactly the UTXOs, amounts, and scripts
/// the caller supplied — it cannot prove those UTXOs exist or are
/// unspent. The caller must take its own side's inputs from its own
/// wallet (or the corroborated chain view), never copy them out of
/// the received PSBT, or the check is vacuous for amounts.
#[allow(clippy::too_many_arguments)]
pub fn verify_funding_psbt(
    psbt: &Psbt,
    terms: &VaultTerms,
    internal: &XOnlyPublicKey,
    user_inputs: &[FundingInput],
    hp_inputs: &[FundingInput],
    user_change_script: &ScriptBuf,
    hp_change_script: &ScriptBuf,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<(), TxError> {
    let expected = funding_psbt(
        terms,
        internal,
        user_inputs,
        hp_inputs,
        user_change_script,
        hp_change_script,
        user_fee_sats,
        hp_fee_sats,
    )?;
    verify_funding_psbt_against(psbt, &expected)
}

/// The exact-shape half of `verify_funding_psbt`, shared with the
/// insured v2 gate (`crate::fund_fee`) so both versions refuse
/// the same smuggled fields in the same words: the caller
/// re-derives the expected PSBT through its own builder, this
/// requires the received one to be that PSBT and nothing else.
pub(crate) fn verify_funding_psbt_against(psbt: &Psbt, expected: &Psbt) -> Result<(), TxError> {
    if psbt.version != expected.version
        || !psbt.xpub.is_empty()
        || !psbt.proprietary.is_empty()
        || !psbt.unknown.is_empty()
    {
        return Err(TxError::InvalidTransaction(
            "funding PSBT carries global fields beyond the unsigned \
             transaction (version, xpubs, proprietary or unknown \
             key-values)"
                .to_string(),
        ));
    }
    if psbt.unsigned_tx != expected.unsigned_tx {
        return Err(TxError::InvalidTransaction(
            "funding PSBT unsigned transaction is not the agreed \
             funding transaction (inputs, sequences, funding output, \
             change, or fee differ)"
                .to_string(),
        ));
    }
    if psbt.inputs.len() != expected.inputs.len() {
        return Err(TxError::InvalidTransaction(format!(
            "funding PSBT carries {} input maps for {} agreed inputs",
            psbt.inputs.len(),
            expected.inputs.len()
        )));
    }
    for (index, (received, agreed)) in psbt.inputs.iter().zip(expected.inputs.iter()).enumerate() {
        if received.witness_utxo != agreed.witness_utxo {
            return Err(TxError::InvalidTransaction(format!(
                "funding PSBT input {index} witness UTXO is not the \
                 agreed spent output"
            )));
        }
        if received != agreed {
            return Err(TxError::InvalidTransaction(format!(
                "funding PSBT input {index} carries fields beyond \
                 its witness UTXO (partial signature, sighash type, \
                 scripts, derivations, or unknown key-values); \
                 verify the unsigned PSBT before any wallet signs"
            )));
        }
    }
    if psbt.outputs.len() != expected.outputs.len()
        || psbt
            .outputs
            .iter()
            .any(|output| *output != Default::default())
    {
        return Err(TxError::InvalidTransaction(
            "funding PSBT output maps are not empty (scripts, \
             derivations, or unknown key-values the parties never \
             agreed)"
                .to_string(),
        ));
    }
    Ok(())
}

/// The pre-broadcast gate for the finalized funding transaction,
/// closing the BIP 174 flow `verify_funding_psbt` opens: that gate
/// checks the unsigned PSBT before either wallet signs, but the
/// transaction that actually gets broadcast comes back from
/// `walletprocesspsbt` on two machines, `combinepsbt`, and
/// `finalizepsbt` — and until now nothing checked that return path.
/// A combiner/finalizer (or a hand-edited hex) that redirected a
/// change output, shaved a satoshi into the fee, signalled RBF, or
/// attached a signature made over a different transaction would
/// either fund a vault whose outpoint no pre-signed CET spends
/// (the CET grid is bound to this txid, and the txid is computed
/// without witnesses, so any change to inputs/outputs/sequences
/// breaks it) or fail only at broadcast, after both parties
/// believe funding is done.
///
/// With no secrets, the agreed unsigned transaction is re-derived
/// through `funding_psbt` (every builder refusal applies) and the
/// received transaction, witnesses stripped, must equal it exactly
/// — so its txid is the outpoint the CET set and refund were
/// pre-signed against. Every input must then carry a witness that
/// actually spends its agreed UTXO under a full-commitment sighash:
/// P2WPKH inputs (the WP1 wallets' `tb1q...` shape) need exactly
/// `[DER signature || 0x01, compressed pubkey]`, the pubkey hashing
/// to the spent program, the signature low-S and verifying over the
/// BIP 143 sighash; P2TR inputs need exactly one 64-byte
/// `SIGHASH_DEFAULT` signature verifying over the BIP 341 sighash
/// under the spent output key. A weaker sighash byte
/// (`SIGHASH_SINGLE`/`NONE`/`ANYONECANPAY`) is refused by name even
/// when the signature itself verifies, because it does not commit
/// to the whole funding transaction. Any other witness program
/// (P2WSH, future versions) is refused as unsupported rather than
/// waved through unverified — the parties fund from P2WPKH/P2TR
/// wallet outputs or extend this gate first. ScriptSigs must be
/// empty (SegWit inputs only, as the builder requires).
///
/// Honest limit, same as `verify_funding_psbt`: this proves the
/// final transaction spends exactly the agreed UTXOs into the
/// agreed outputs with valid signatures; it cannot prove the UTXOs
/// exist or are unspent — that stays with each wallet and the
/// corroborated chain view. Broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_final_funding_tx(
    tx: &Transaction,
    terms: &VaultTerms,
    internal: &XOnlyPublicKey,
    user_inputs: &[FundingInput],
    hp_inputs: &[FundingInput],
    user_change_script: &ScriptBuf,
    hp_change_script: &ScriptBuf,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<(), TxError> {
    let expected = funding_psbt(
        terms,
        internal,
        user_inputs,
        hp_inputs,
        user_change_script,
        hp_change_script,
        user_fee_sats,
        hp_fee_sats,
    )?
    .unsigned_tx;
    let prevouts: Vec<TxOut> = user_inputs
        .iter()
        .chain(hp_inputs.iter())
        .map(|input| input.txout.clone())
        .collect();
    verify_final_funding_tx_against(tx, &expected, &prevouts)
}

/// The witness half of `verify_final_funding_tx`, shared with the
/// insured v2 gate (`crate::fund_fee`): witnesses stripped, the
/// received transaction must equal the re-derived expected one
/// exactly, and every input must carry a full-commitment witness
/// that actually spends its agreed prevout (P2WPKH or P2TR
/// key-path, anything else refused by name).
pub(crate) fn verify_final_funding_tx_against(
    tx: &Transaction,
    expected: &Transaction,
    prevouts: &[TxOut],
) -> Result<(), TxError> {
    let expected = expected.clone();
    let prevouts: Vec<TxOut> = prevouts.to_vec();
    let mut stripped = tx.clone();
    for input in &mut stripped.input {
        input.witness = Default::default();
    }
    if stripped != expected {
        return Err(TxError::InvalidTransaction(
            "final funding transaction is not the agreed funding \
             transaction (inputs, sequences, funding output, change, \
             or fee differ); its txid is not the outpoint the CET set \
             and refund were pre-signed against"
                .to_string(),
        ));
    }
    let secp = Secp256k1::new();
    let mut cache = SighashCache::new(tx);
    for (index, prevout) in prevouts.iter().enumerate() {
        let witness = &tx.input[index].witness;
        let script = &prevout.script_pubkey;
        if script.is_p2wpkh() {
            if witness.len() != 2 {
                return Err(TxError::InvalidTransaction(format!(
                    "final funding input {index} is P2WPKH but its \
                     witness is not exactly [signature, pubkey]"
                )));
            }
            let (sig_item, pubkey_item) = (&witness[0], &witness[1]);
            if sig_item.last() != Some(&0x01) {
                return Err(TxError::InvalidTransaction(format!(
                    "final funding input {index} signature does not \
                     carry SIGHASH_ALL (0x01); a weaker sighash does \
                     not commit to the whole funding transaction"
                )));
            }
            let pubkey = PublicKey::from_slice(pubkey_item).map_err(|e| {
                TxError::InvalidTransaction(format!(
                    "final funding input {index} witness pubkey is not \
                     a compressed public key: {e}"
                ))
            })?;
            if pubkey.serialize().as_slice() != pubkey_item {
                return Err(TxError::InvalidTransaction(format!(
                    "final funding input {index} witness pubkey is not \
                     in compressed form"
                )));
            }
            let program = &script.as_bytes()[2..22];
            if hash160::Hash::hash(pubkey_item).to_byte_array().as_slice() != program {
                return Err(TxError::InvalidTransaction(format!(
                    "final funding input {index} witness pubkey does \
                     not hash to the spent P2WPKH program"
                )));
            }
            let sig = secp256k1::ecdsa::Signature::from_der(&sig_item[..sig_item.len() - 1])
                .map_err(|e| {
                    TxError::InvalidTransaction(format!(
                        "final funding input {index} signature is not \
                         DER: {e}"
                    ))
                })?;
            let mut normalized = sig;
            normalized.normalize_s();
            if normalized != sig {
                return Err(TxError::InvalidTransaction(format!(
                    "final funding input {index} signature is not \
                     low-S (non-standard, would not relay)"
                )));
            }
            let sighash = cache
                .p2wpkh_signature_hash(index, script, prevout.value, EcdsaSighashType::All)
                .map_err(|e| {
                    TxError::InvalidTransaction(format!(
                        "final funding input {index} BIP 143 sighash \
                         failed: {e}"
                    ))
                })?;
            secp.verify_ecdsa(
                secp256k1::Message::from_digest(*sighash.as_ref()),
                &sig,
                &pubkey,
            )
            .map_err(|e| {
                TxError::SigningFailed(format!(
                    "final funding input {index} signature does not \
                     verify over the agreed transaction: {e}"
                ))
            })?;
        } else if script.is_p2tr() {
            if witness.len() != 1 || witness[0].len() != 64 {
                return Err(TxError::InvalidTransaction(format!(
                    "final funding input {index} is P2TR but its \
                     witness is not exactly one 64-byte \
                     SIGHASH_DEFAULT signature"
                )));
            }
            let output_key = XOnlyPublicKey::from_byte_array(
                script.as_bytes()[2..34]
                    .try_into()
                    .expect("P2TR program is 32 bytes"),
            )
            .map_err(|e| {
                TxError::InvalidTransaction(format!(
                    "final funding input {index} P2TR program is not \
                     an x-only key: {e}"
                ))
            })?;
            let sighash = cache
                .taproot_key_spend_signature_hash(
                    index,
                    &Prevouts::All(&prevouts),
                    TapSighashType::Default,
                )
                .map_err(|e| {
                    TxError::InvalidTransaction(format!(
                        "final funding input {index} BIP 341 sighash \
                         failed: {e}"
                    ))
                })?;
            let sig_bytes: [u8; 64] = witness[0][..]
                .try_into()
                .expect("witness item length checked above");
            secp.verify_schnorr(
                &secp256k1::schnorr::Signature::from_byte_array(sig_bytes),
                sighash.as_ref(),
                &output_key,
            )
            .map_err(|e| {
                TxError::SigningFailed(format!(
                    "final funding input {index} signature does not \
                     verify over the agreed transaction: {e}"
                ))
            })?;
        } else {
            return Err(TxError::InvalidTransaction(format!(
                "final funding input {index} spends a witness program \
                 this gate cannot verify (only P2WPKH and P2TR key-path \
                 are supported); refusing to wave it through"
            )));
        }
    }
    Ok(())
}

/// One vault's agreed funding plan: every public input the single-
/// vault funding gates re-derive from, bundled so the two-vault
/// pair gates below take plans instead of eighteen loose arguments
/// a caller could cross-wire between the SATUSD and SATEUR legs.
#[derive(Debug, Clone, Copy)]
pub struct VaultFundingPlan<'a> {
    /// The vault being funded.
    pub terms: &'a VaultTerms,
    /// The MuSig2 aggregate internal key of the terms' party keys.
    pub internal: &'a XOnlyPublicKey,
    /// The user side's wallet UTXOs.
    pub user_inputs: &'a [FundingInput],
    /// The HP side's wallet UTXOs.
    pub hp_inputs: &'a [FundingInput],
    /// Where the user's change goes.
    pub user_change_script: &'a ScriptBuf,
    /// Where the HP's change goes.
    pub hp_change_script: &'a ScriptBuf,
    /// The user's explicit funding-fee share, satoshis.
    pub user_fee_sats: u64,
    /// The HP's explicit funding-fee share, satoshis.
    pub hp_fee_sats: u64,
}

impl VaultFundingPlan<'_> {
    fn verify_psbt(&self, psbt: &Psbt) -> Result<(), TxError> {
        verify_funding_psbt(
            psbt,
            self.terms,
            self.internal,
            self.user_inputs,
            self.hp_inputs,
            self.user_change_script,
            self.hp_change_script,
            self.user_fee_sats,
            self.hp_fee_sats,
        )
    }

    fn verify_final_tx(&self, tx: &Transaction) -> Result<(), TxError> {
        verify_final_funding_tx(
            tx,
            self.terms,
            self.internal,
            self.user_inputs,
            self.hp_inputs,
            self.user_change_script,
            self.hp_change_script,
            self.user_fee_sats,
            self.hp_fee_sats,
        )
    }

    fn inputs(&self) -> impl Iterator<Item = &FundingInput> {
        self.user_inputs.iter().chain(self.hp_inputs.iter())
    }
}

/// The cross-vault half of the pair gates: WP5 funds the SATUSD and
/// SATEUR vaults from the same two wallets, but each single-vault
/// gate judges its leg in isolation — the duplicate-UTXO refusal in
/// `funding_psbt` stops at one transaction's inputs. The same
/// wallet UTXO offered to both vaults therefore passed every gate
/// twice (different change, different fee, different txid), yet
/// only one funding transaction can ever confirm: the other vault's
/// whole pre-signed CET grid and refund spend an outpoint that will
/// never exist, discovered only when the second broadcast fails as
/// a double-spend — after both parties believed both vaults funded,
/// with the stranded side's collateral locked in the confirmed
/// vault until its refund locktime. The pair must also be two
/// distinct vaults: the same terms handed in twice would "fund"
/// one vault and leave the other leg of WP5 unbuilt while looking
/// complete — and the pair must be the WP5 pair itself (one
/// SATUSD, one SATEUR, same user and HP keys; `check_wp5_pair`),
/// not two dollar vaults or a leg naming a stranger HP. An input
/// spending the other leg's own outputs (its
/// funding output or a change output, by txid) is refused too:
/// that leg cannot broadcast until its sibling confirms, and if
/// the sibling never confirms the chained leg is dead while its
/// CETs were pre-signed against its txid.
fn check_funding_pair(
    first: &VaultFundingPlan,
    first_txid: bitcoin::Txid,
    second: &VaultFundingPlan,
    second_txid: bitcoin::Txid,
) -> Result<(), TxError> {
    check_wp5_pair(first.terms, second.terms, "funding")?;
    if first_txid == second_txid {
        return Err(TxError::InvalidTransaction(
            "both funding legs are the same transaction; one \
             transaction cannot fund two vaults"
                .to_string(),
        ));
    }
    let mut seen: Vec<OutPoint> = Vec::new();
    for input in first.inputs().chain(second.inputs()) {
        if seen.contains(&input.outpoint) {
            return Err(TxError::InvalidTransaction(format!(
                "funding input {} is offered to both vaults; only one \
                 funding transaction could ever confirm and the other \
                 vault's CET grid would spend an outpoint that never \
                 exists",
                input.outpoint
            )));
        }
        seen.push(input.outpoint);
    }
    for (plan, sibling_txid, name) in [
        (first, second_txid, "first"),
        (second, first_txid, "second"),
    ] {
        for input in plan.inputs() {
            if input.outpoint.txid == sibling_txid {
                return Err(TxError::InvalidTransaction(format!(
                    "{name} funding leg spends {}, an output of its \
                     sibling leg; chained funding dies if the sibling \
                     never confirms",
                    input.outpoint
                )));
            }
        }
    }
    Ok(())
}

/// Pre-signing gate for the WP5 funding pair: each leg must pass
/// `verify_funding_psbt` against its own plan, and the pair must
/// pass `check_funding_pair` — distinct vaults, distinct
/// transactions, no wallet UTXO spent by both legs, neither leg
/// chained on the other's outputs. Run before either wallet signs
/// either PSBT. Broadcasts nothing.
pub fn verify_funding_psbt_pair(
    first_psbt: &Psbt,
    first: &VaultFundingPlan,
    second_psbt: &Psbt,
    second: &VaultFundingPlan,
) -> Result<(), TxError> {
    first.verify_psbt(first_psbt)?;
    second.verify_psbt(second_psbt)?;
    check_funding_pair(
        first,
        first_psbt.unsigned_tx.compute_txid(),
        second,
        second_psbt.unsigned_tx.compute_txid(),
    )
}

/// Pre-broadcast gate for the finalized WP5 funding pair: each leg
/// must pass `verify_final_funding_tx` against its own plan, and
/// the pair must pass `check_funding_pair`. A double-spent pair
/// that slipped past signing (each wallet signed its leg on a
/// different machine) is refused here, before either transaction
/// is broadcast and one vault is stranded. Broadcasts nothing.
pub fn verify_final_funding_tx_pair(
    first_tx: &Transaction,
    first: &VaultFundingPlan,
    second_tx: &Transaction,
    second: &VaultFundingPlan,
) -> Result<(), TxError> {
    first.verify_final_tx(first_tx)?;
    second.verify_final_tx(second_tx)?;
    check_funding_pair(
        first,
        first_tx.compute_txid(),
        second,
        second_tx.compute_txid(),
    )
}

/// P2TR scriptPubKey paying one party's share to that party alone:
/// a key-path-only output tweaked from the party's own compressed
/// pubkey. The party spends it with its own key; the vault does not
/// need to know how.
pub fn payout_script_pubkey(party_pubkey: &[u8; 33]) -> Result<ScriptBuf, TxError> {
    let xonly: [u8; 32] = party_pubkey[1..]
        .try_into()
        .expect("33-byte key minus prefix");
    let parsed = XOnlyPublicKey::from_byte_array(xonly);
    let internal =
        parsed.map_err(|e| TxError::InvalidKeys(format!("party key is not x-only: {e}")))?;
    p2tr_script_pubkey(&internal)
}

/// The fee a CET actually carries for a payout row and the parties'
/// agreed fee (audit C1/P0-1; see the module docs for why this rule
/// and not a funded fee reserve).
///
/// If the HP share covers the agreed fee plus the P2TR dust
/// threshold, the effective fee is the agreed fee and the CET has
/// two outputs. Otherwise the HP output would be dust (or zero, at
/// the floor), so it is omitted and the effective fee is
/// `max(agreed fee, HP share)`: a dust HP share rides into the fee
/// instead of to either party (the user row stays exact when the
/// share covers the fee), and when the share cannot cover the fee
/// the user pays only the shortfall, at most the whole agreed fee
/// at step 0 and at the below-floor tail (step 301, HP 0 like the
/// floor; step 302 is the cap row and pays the fee from the HP
/// share like the cap). Every builder, signer and verifier derives the fee
/// through this one function, so the recorded `PresignedCet::fee_sats`
/// is always the fee the transaction carries.
pub fn cet_effective_fee_sats(payout: &CetPayout, agreed_fee_sats: u64) -> u64 {
    if payout.hp_sats >= agreed_fee_sats.saturating_add(P2TR_DUST_SATS) {
        agreed_fee_sats
    } else {
        agreed_fee_sats.max(payout.hp_sats)
    }
}

/// Build one CET: spends the funding output and pays the settlement
/// split under the fee rule in `cet_effective_fee_sats` --
/// `user_sats` to the user and `hp_sats - agreed fee` to the HP when
/// the HP output is not dust, otherwise a single output of
/// `total - effective fee` to the user (the floor CET included: the
/// user receives `total - agreed fee`, never a zero-fee, zero-output
/// transaction that cannot relay). Outputs plus the effective fee
/// equal the funding value exactly. A fee (or vault) that would
/// leave the user's own output below dust is refused rather than
/// built non-relayable.
///
/// The transaction is version 2, locktime 0, one input with final
/// sequence (no relative locktime, no RBF signalling). It is unsigned:
/// the witness is filled in by adapting the pre-signed adaptor
/// signature once the oracle attests (see `sign_cet_tx_adaptor`).
/// Tier grids use `cet_tx_with_locktime` instead (audit C2/P0-3).
pub fn cet_tx(
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    payout: &CetPayout,
    user_pubkey: &[u8; 33],
    hp_pubkey: &[u8; 33],
    fee_sats: u64,
) -> Result<Transaction, TxError> {
    cet_tx_with_locktime(
        funding_outpoint,
        funding_txout,
        payout,
        user_pubkey,
        hp_pubkey,
        fee_sats,
        0,
    )
}

/// `cet_tx` with an absolute `nLockTime` (Unix timestamp, 0 for
/// none). A non-zero locktime also switches the input sequence to
/// `0xFFFFFFFE` (`ENABLE_LOCKTIME`): the final sequence would
/// silently disable `nLockTime`, exactly as in `refund_tx`. The
/// BIP-341 sighash commits to both fields, so a pre-signed CET
/// cannot be re-timed after signing.
#[allow(clippy::too_many_arguments)]
pub fn cet_tx_with_locktime(
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    payout: &CetPayout,
    user_pubkey: &[u8; 33],
    hp_pubkey: &[u8; 33],
    fee_sats: u64,
    locktime: u32,
) -> Result<Transaction, TxError> {
    let input_value = funding_txout.value.to_sat();
    if payout.user_sats + payout.hp_sats != input_value {
        return Err(TxError::InvalidTransaction(format!(
            "CET payout {} + {} != funding value {input_value}",
            payout.user_sats, payout.hp_sats
        )));
    }
    let effective_fee = cet_effective_fee_sats(payout, fee_sats);
    let two_outputs = payout.hp_sats >= fee_sats.saturating_add(P2TR_DUST_SATS);
    let user_output = if two_outputs {
        payout.user_sats
    } else {
        input_value.saturating_sub(effective_fee)
    };
    if user_output < P2TR_DUST_SATS {
        return Err(TxError::InvalidTransaction(format!(
            "agreed CET fee {fee_sats} leaves the user output {user_output} sats, \
             below the {P2TR_DUST_SATS}-sat P2TR dust threshold; the fee is \
             absurd for this vault or the vault is too small to settle"
        )));
    }
    let mut output = vec![TxOut {
        value: Amount::from_sat(user_output),
        script_pubkey: payout_script_pubkey(user_pubkey)?,
    }];
    if two_outputs {
        output.push(TxOut {
            value: Amount::from_sat(payout.hp_sats - fee_sats),
            script_pubkey: payout_script_pubkey(hp_pubkey)?,
        });
    }
    Ok(Transaction {
        version: Version(2),
        lock_time: LockTime::from_consensus(locktime),
        input: vec![TxIn {
            previous_output: funding_outpoint,
            script_sig: ScriptBuf::new(),
            sequence: if locktime == 0 {
                Sequence::MAX
            } else {
                Sequence(0xFFFF_FFFE)
            },
            witness: Default::default(),
        }],
        output,
    })
}

/// The BIP-341 Taproot sighash of a CET spending the funding output:
/// key-path spend, `SIGHASH_DEFAULT`, input 0. This is the message
/// the adaptor signatures sign — the CET can only be spent once the
/// oracle attests the price its payouts encode.
pub fn cet_sighash(tx: &Transaction, funding_txout: &TxOut) -> Result<[u8; 32], TxError> {
    let mut cache = SighashCache::new(tx);
    let sighash = cache
        .taproot_key_spend_signature_hash(
            0,
            &Prevouts::All(&[funding_txout]),
            TapSighashType::Default,
        )
        .map_err(|e| TxError::InvalidTransaction(format!("sighash failed: {e}")))?;
    Ok(*sighash.as_byte_array())
}

/// The tweaked MuSig2 aggregate key: the key that spends the funding
/// output (the Taproot output key), as a 33-byte compressed pubkey.
/// Built from the same sorted keys as `keys::aggregate_keys`, with
/// the key-path-only Taproot tweak applied through `musig2` — the
/// tweak accumulator and parity are carried by the context, so the
/// signers' plain secrets sign under this key (see
/// `sign_cet_tx_adaptor`).
pub fn tweaked_aggregate_pubkey(
    user_pk: &PublicKey,
    hp_pk: &PublicKey,
) -> Result<[u8; 33], TxError> {
    let ctx = tweaked_key_agg_context(user_pk, hp_pk)?;
    let agg: PublicKey = ctx.aggregated_pubkey();
    Ok(agg.serialize())
}

/// The `KeyAggContext` the CET adaptor signatures are made under:
/// the two parties' keys, sorted as in `keys::aggregate_keys`, with
/// the key-path-only (empty-merkle-root) Taproot tweak applied.
pub(crate) fn tweaked_key_agg_context(
    user_pk: &PublicKey,
    hp_pk: &PublicKey,
) -> Result<KeyAggContext, TxError> {
    let mut sorted = [*user_pk, *hp_pk];
    sorted.sort_by_key(|k| k.serialize());
    let ctx = KeyAggContext::new(sorted)
        .map_err(|e| TxError::InvalidKeys(format!("key aggregation failed: {e:?}")))?;
    ctx.with_unspendable_taproot_tweak()
        .map_err(|e| TxError::InvalidKeys(format!("taproot tweak failed: {e:?}")))
}

/// Adaptor-sign a CET transaction with both vault parties.
///
/// Builds the CET (see `cet_tx`), computes its real BIP-341 sighash,
/// and adaptor-signs that sighash under the Taproot-tweaked aggregate
/// key, encrypted under the oracle adaptor point. Returns the
/// unsigned CET and the aggregate adaptor signature: adapting the
/// signature with the oracle secret yields a valid Schnorr signature
/// over the sighash under the tweaked aggregate key — a valid
/// key-path witness for the CET. The oracle secret is needed only to
/// derive the adaptor point; pass the oracle's secret here for the
/// prototype — in production the signers receive the point, not the
/// secret.
#[allow(clippy::too_many_arguments)]
pub fn sign_cet_tx_adaptor(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    oracle_sk: &SecretKey,
    terms: &VaultTerms,
    payout: &CetPayout,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    user_nonce_seed: [u8; 32],
    hp_nonce_seed: [u8; 32],
) -> Result<(Transaction, AdaptorSignature), TxError> {
    let adaptor_point: Point = {
        let t: Scalar = (*oracle_sk).into();
        t.base_point_mul()
    };
    sign_cet_tx_adaptor_point(
        user_sk,
        hp_sk,
        &adaptor_point.serialize(),
        terms,
        payout,
        funding_outpoint,
        funding_txout,
        fee_sats,
        user_nonce_seed,
        hp_nonce_seed,
    )
}

/// Adaptor-sign one CET transaction under an explicit adaptor
/// point — the per-outcome point from
/// `crate::adaptor::oracle_outcome_adaptor_point`, which is what
/// `presign_all_cets` uses. Neither signer needs any oracle secret:
/// the point comes from the oracle's public announcement.
#[allow(clippy::too_many_arguments)]
pub fn sign_cet_tx_adaptor_point(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    adaptor_point_bytes: &[u8; 33],
    terms: &VaultTerms,
    payout: &CetPayout,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    user_nonce_seed: [u8; 32],
    hp_nonce_seed: [u8; 32],
) -> Result<(Transaction, AdaptorSignature), TxError> {
    sign_cet_tx_adaptor_point_with_locktime(
        user_sk,
        hp_sk,
        adaptor_point_bytes,
        terms,
        payout,
        funding_outpoint,
        funding_txout,
        fee_sats,
        user_nonce_seed,
        hp_nonce_seed,
        0,
    )
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn sign_cet_tx_adaptor_point_with_locktime(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    adaptor_point_bytes: &[u8; 33],
    terms: &VaultTerms,
    payout: &CetPayout,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    user_nonce_seed: [u8; 32],
    hp_nonce_seed: [u8; 32],
    cet_locktime: u32,
) -> Result<(Transaction, AdaptorSignature), TxError> {
    let (user_pk, hp_pk) = check_signers_match_terms(user_sk, hp_sk, terms)?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    let tx = cet_tx_with_locktime(
        funding_outpoint,
        funding_txout,
        payout,
        &terms.user_pubkey,
        &terms.hp_pubkey,
        fee_sats,
        cet_locktime,
    )?;
    let sighash = cet_sighash(&tx, funding_txout)?;
    let adaptor_pk = PublicKey::from_slice(adaptor_point_bytes)
        .map_err(|e| TxError::InvalidKeys(format!("bad adaptor point: {e}")))?;
    let adaptor_point: Point = adaptor_pk.into();

    // Sort the parties by compressed pubkey, as `aggregate_keys` does,
    // and keep each secret and nonce seed with its own pubkey.
    let mut signers = [
        (*user_sk, user_pk, user_nonce_seed),
        (*hp_sk, hp_pk, hp_nonce_seed),
    ];
    signers.sort_by_key(|(_, pk, _)| pk.serialize());

    let ctx = tweaked_key_agg_context(&user_pk, &hp_pk)?;
    let sig = sign_adaptor_with_context(&ctx, &signers, adaptor_point, sighash)?;
    Ok((tx, sig))
}

/// One pre-signed CET: the unsigned transaction, its adaptor
/// signature under that step's own oracle outcome point, and the
/// effective fee the transaction carries (see `cet_effective_fee_sats`).
#[derive(Debug, Clone)]
pub struct PresignedCet {
    pub payout: CetPayout,
    pub tx: Transaction,
    pub adaptor_sig: AdaptorSignature,
    pub adaptor_point: [u8; 33],
    pub fee_sats: u64,
}

/// Pre-sign the whole CET set — all 303 steps, the 301-step grid
/// plus both tails (`crate::cet`) — before funding.
///
/// This is the setup step WP5 cannot skip: once the funding
/// transaction is broadcast, a party that has not yet co-signed a
/// CET can refuse, and the other side's only exit is the refund
/// timelock. Both parties must hold (and verify) every CET's
/// adaptor signature first; this function verifies each one
/// against the tweaked aggregate key, its sighash and its own
/// outcome point before returning, so a bad signature fails here,
/// not at settlement.
///
/// Each step is encrypted under its own oracle outcome point
/// (`oracle_outcome_adaptor_point` from the oracle key and its
/// announced nonce point), so the attestation secret for the
/// settled step completes that CET only.
///
/// Nonce seeds: the caller supplies one secret seed per signer;
/// the per-CET seed is `SHA-256(domain || seed || vault_id ||
/// step)`, so no MuSig2 secret nonce is ever reused across CETs
/// (reuse across messages leaks the signer's key). The master
/// seeds must be fresh secret randomness per vault — reusing one
/// across vaults with the same parties would repeat nonces only
/// if the vault id also repeated, but fresh seeds are the rule
/// regardless.
///
/// Fee: the effective fee per CET is `cet_effective_fee_sats`
/// (audit C1/P0-1): from the HP share where that share covers fee
/// plus dust, otherwise a single-output CET to the user whose fee
/// is `max(agreed fee, HP share)` -- at the floor the user pays
/// the agreed fee and receives `total - agreed fee`. The effective
/// fee is recorded per CET in `PresignedCet::fee_sats`.
#[allow(clippy::too_many_arguments)]
pub fn presign_all_cets(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    user_seed: [u8; 32],
    hp_seed: [u8; 32],
) -> Result<Vec<PresignedCet>, TxError> {
    presign_all_cets_with_locktime(
        user_sk,
        hp_sk,
        oracle_pk,
        oracle_nonce_pk,
        terms,
        funding_outpoint,
        funding_txout,
        fee_sats,
        user_seed,
        hp_seed,
        0,
    )
}

#[allow(clippy::too_many_arguments)]
fn presign_all_cets_with_locktime(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    user_seed: [u8; 32],
    hp_seed: [u8; 32],
    cet_locktime: u32,
) -> Result<Vec<PresignedCet>, TxError> {
    check_oracle_announcement_keys(oracle_pk, oracle_nonce_pk)?;
    let (user_pk, hp_pk) = check_signers_match_terms(user_sk, hp_sk, terms)?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    let tweaked_pk = PublicKey::from_slice(&tweaked_aggregate_pubkey(&user_pk, &hp_pk)?)
        .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;

    let derive_seed = |seed: &[u8; 32], step: u32| -> [u8; 32] {
        let mut hasher = Sha256::new();
        hasher.update(b"sfd-cet-nonce-seed-v1");
        hasher.update(seed);
        hasher.update(terms.vault_id);
        hasher.update(step.to_be_bytes());
        hasher.finalize().into()
    };

    let mut presigned = Vec::with_capacity(crate::cet::CET_COUNT);
    for payout in crate::cet::all_cets(terms) {
        let adaptor_point = oracle_outcome_adaptor_point(
            oracle_pk,
            oracle_nonce_pk,
            terms,
            &payout,
        )
        .ok_or_else(|| {
            TxError::InvalidKeys(format!("outcome point is infinity at step {}", payout.step))
        })?;
        let fee = cet_effective_fee_sats(&payout, fee_sats);
        let (tx, adaptor_sig) = sign_cet_tx_adaptor_point_with_locktime(
            user_sk,
            hp_sk,
            &adaptor_point,
            terms,
            &payout,
            funding_outpoint,
            funding_txout,
            fee,
            derive_seed(&user_seed, payout.step),
            derive_seed(&hp_seed, payout.step),
            cet_locktime,
        )?;
        let sighash = cet_sighash(&tx, funding_txout)?;
        verify_cet_adaptor_point(&tweaked_pk, &adaptor_sig, &sighash, &adaptor_point).map_err(
            |e| {
                TxError::SigningFailed(format!(
                    "pre-signed CET at step {} failed verification: {e}",
                    payout.step
                ))
            },
        )?;
        presigned.push(PresignedCet {
            payout,
            tx,
            adaptor_sig,
            adaptor_point,
            fee_sats: fee,
        });
    }
    Ok(presigned)
}

/// Parity guard shared by pre-signing and verification: the WP3
/// oracle service is x-only (BIP 340), so its announcement carries
/// even-y compressed oracle/nonce keys and its reveal is computed
/// from parity-normalized secrets (`prototype/oracle/dlc.py`).
/// Encrypting CETs under an odd-y compressed key would bind them
/// to points the reveal does not complete -- discovered only at
/// settlement, with the refund timelock as the only exit. Refuse
/// at setup instead. A nonce key equal to the oracle key is
/// refused too: the attestation secret would expose the key.
pub(crate) fn check_oracle_announcement_keys(
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
) -> Result<(), TxError> {
    for (name, pk) in [("oracle", oracle_pk), ("oracle nonce", oracle_nonce_pk)] {
        if pk.serialize()[0] != 0x02 {
            return Err(TxError::InvalidKeys(format!(
                "{name} key is odd-y compressed; the oracle announcement \
                 must carry the even-y (0x02) form"
            )));
        }
    }
    if oracle_pk == oracle_nonce_pk {
        return Err(TxError::InvalidKeys(
            "oracle nonce key equals the oracle key; use a fresh nonce".to_string(),
        ));
    }
    Ok(())
}

/// Verify a received set of pre-signed CETs with no secrets at all.
///
/// `presign_all_cets` verifies each adaptor signature as it signs,
/// but that runs in the process holding both party secrets. The
/// party receiving the set -- in the real setup each side holds
/// only its own key -- needs its own gate before funding is
/// broadcast: after funding, a missing or wrong CET cannot be
/// fixed, and the only exit left for that outcome is the refund
/// timelock. This re-derives everything from public inputs: the
/// set must hold exactly the 303 steps in order (a pre-tail
/// 301-CET grid-only set is refused, not completed), each payout
/// must equal the grid row, each fee must equal the effective fee for
/// `fee_sats` under the dust/floor rule, each adaptor point must equal that step's
/// oracle outcome point under the announced keys, each transaction
/// must equal the rebuilt CET spending the agreed funding
/// outpoint, the funding output must be this vault's Taproot
/// output for exactly the class total, and every adaptor signature
/// must verify against the tweaked aggregate key. Any mismatch is
/// refused by step; nothing is partially accepted.
#[allow(clippy::too_many_arguments)]
pub fn verify_presigned_cets(
    presigned: &[PresignedCet],
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_output: &TxOut,
    fee_sats: u64,
) -> Result<(), TxError> {
    verify_presigned_cets_with_locktime(
        presigned,
        oracle_pk,
        oracle_nonce_pk,
        terms,
        funding_outpoint,
        funding_output,
        fee_sats,
        0,
    )
}

#[allow(clippy::too_many_arguments)]
fn verify_presigned_cets_with_locktime(
    presigned: &[PresignedCet],
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_output: &TxOut,
    fee_sats: u64,
    cet_locktime: u32,
) -> Result<(), TxError> {
    check_oracle_announcement_keys(oracle_pk, oracle_nonce_pk)?;
    if presigned.len() != crate::cet::CET_COUNT {
        return Err(TxError::InvalidTransaction(format!(
            "pre-signed set holds {} CETs, the grid needs {}",
            presigned.len(),
            crate::cet::CET_COUNT
        )));
    }
    let user_pk = PublicKey::from_slice(&terms.user_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad user key in terms: {e}")))?;
    let hp_pk = PublicKey::from_slice(&terms.hp_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad HP key in terms: {e}")))?;
    // The funding output the CETs spend must be this vault's own:
    // a set signed against a different script or amount settles a
    // vault nobody agreed to fund.
    let internal = aggregate_internal_key(&user_pk, &hp_pk)?;
    let expected_funding = funding_txout(terms, &internal)?;
    if *funding_output != expected_funding {
        return Err(TxError::InvalidTransaction(
            "funding output is not this vault's Taproot output for its \
             class total (2C at 2x, 3C at 1.5x)"
                .to_string(),
        ));
    }
    let tweaked_pk = PublicKey::from_slice(&tweaked_aggregate_pubkey(&user_pk, &hp_pk)?)
        .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;

    for (index, cet) in presigned.iter().enumerate() {
        let step = index as u32;
        let expected_payout = crate::cet::cet_payout(terms, step).ok_or_else(|| {
            TxError::InvalidTransaction(format!("grid step {step} has no payout row"))
        })?;
        if cet.payout != expected_payout {
            return Err(TxError::InvalidTransaction(format!(
                "CET at position {index} carries payout step {} \
                 ({} / {} sats), the grid row is {} / {} sats",
                cet.payout.step,
                cet.payout.user_sats,
                cet.payout.hp_sats,
                expected_payout.user_sats,
                expected_payout.hp_sats
            )));
        }
        let expected_fee = cet_effective_fee_sats(&expected_payout, fee_sats);
        if cet.fee_sats != expected_fee {
            return Err(TxError::InvalidTransaction(format!(
                "CET at step {step} records fee {} sats, expected {expected_fee} \
                 (effective fee under the dust/floor rule)",
                cet.fee_sats
            )));
        }
        let expected_point =
            oracle_outcome_adaptor_point(oracle_pk, oracle_nonce_pk, terms, &expected_payout)
                .ok_or_else(|| {
                    TxError::InvalidKeys(format!("outcome point is infinity at step {step}"))
                })?;
        if cet.adaptor_point != expected_point {
            return Err(TxError::InvalidTransaction(format!(
                "CET at step {step} is encrypted under the wrong oracle outcome point"
            )));
        }
        let expected_tx = cet_tx_with_locktime(
            funding_outpoint,
            funding_output,
            &expected_payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            expected_fee,
            cet_locktime,
        )?;
        if cet.tx != expected_tx {
            return Err(TxError::InvalidTransaction(format!(
                "CET transaction at step {step} differs from the rebuilt CET"
            )));
        }
        let sighash = cet_sighash(&cet.tx, funding_output)?;
        verify_cet_adaptor_point(&tweaked_pk, &cet.adaptor_sig, &sighash, &cet.adaptor_point)
            .map_err(|e| {
                TxError::SigningFailed(format!(
                    "pre-signed CET at step {step} failed verification: {e}"
                ))
            })?;
    }
    Ok(())
}

/// Pre-sign BOTH Phase 2 tier grids for one vault: the normal
/// 5-of-7 grid and the stress 6-of-7 grid of a pinned
/// [`crate::oracle_set::OracleSet`], 303 CETs each (tails in both
/// tiers), over the same
/// funding output and payout rows, differing only in the adaptor
/// point each CET is encrypted under.
///
/// The set must announce this vault (id, currency, maturity) and
/// its two grids must be disjoint, or nothing is signed. Each
/// tier is pre-signed from a domain-separated master seed
/// ([`crate::oracle_set::OracleSet::tier_seed`]): the grids share
/// vault, steps and CET transactions, so signing both from the
/// raw master seeds would reuse every MuSig2 secret nonce across
/// two adaptor signatures and leak both party keys. The master
/// seeds must still be fresh secret randomness per vault.
///
/// Returns `(normal, stress)`. The grids carry asymmetric absolute
/// locktimes (audit C2/P0-3): stress CETs final at maturity,
/// normal CETs only an hour later, so a 5-of-7 quorum cannot
/// settle inside the stress window at all -- see `oracle_set`
/// module docs for the mechanism, the rejected CSV/tapscript
/// variants, and the honest limit (priority window, not absolute
/// enforcement). Complete tier CETs with `complete_oracle_set_cet`,
/// never the Phase 1 `complete_cet` (which rebuilds locktime 0 and
/// refuses them).
#[allow(clippy::too_many_arguments)]
pub fn presign_oracle_set_cets(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    set: &crate::oracle_set::OracleSet,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    user_seed: [u8; 32],
    hp_seed: [u8; 32],
) -> Result<(Vec<PresignedCet>, Vec<PresignedCet>), TxError> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    set.verify_grids_disjoint(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    let mut grids = Vec::with_capacity(2);
    for tier in [
        crate::oracle_set::OracleTier::Normal,
        crate::oracle_set::OracleTier::Stress,
    ] {
        let ann = set.announcement(tier);
        let oracle_pk = PublicKey::from_slice(&ann.oracle_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} oracle key: {e}", tier.name())))?;
        let nonce_pk = PublicKey::from_slice(&ann.nonce_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} nonce key: {e}", tier.name())))?;
        grids.push(presign_all_cets_with_locktime(
            user_sk,
            hp_sk,
            &oracle_pk,
            &nonce_pk,
            terms,
            funding_outpoint,
            funding_txout,
            fee_sats,
            set.tier_seed(&user_seed, tier),
            set.tier_seed(&hp_seed, tier),
            crate::oracle_set::tier_cet_locktime(tier, terms.maturity)
                .map_err(|e| TxError::InvalidTransaction(e.to_string()))?,
        )?);
    }
    let stress = grids.pop().expect("two grids signed");
    let normal = grids.pop().expect("two grids signed");
    Ok((normal, stress))
}

/// Receiving gate for the two Phase 2 tier grids, mirroring
/// `verify_presigned_cets` per tier plus the set-level rules: the
/// set must announce this vault, the grids must be disjoint (a
/// shared point lets one tier's attestation complete the other
/// tier's CET), and each grid must verify against its own tier's
/// announced keys -- a normal grid presented as the stress grid
/// (or the reverse) is refused by the point check, so the stress
/// threshold cannot be silently downgraded at setup.
#[allow(clippy::too_many_arguments)]
pub fn verify_presigned_oracle_set_cets(
    normal: &[PresignedCet],
    stress: &[PresignedCet],
    set: &crate::oracle_set::OracleSet,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_output: &TxOut,
    fee_sats: u64,
) -> Result<(), TxError> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    set.verify_grids_disjoint(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    for (tier, grid) in [
        (crate::oracle_set::OracleTier::Normal, normal),
        (crate::oracle_set::OracleTier::Stress, stress),
    ] {
        let ann = set.announcement(tier);
        let oracle_pk = PublicKey::from_slice(&ann.oracle_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} oracle key: {e}", tier.name())))?;
        let nonce_pk = PublicKey::from_slice(&ann.nonce_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} nonce key: {e}", tier.name())))?;
        verify_presigned_cets_with_locktime(
            grid,
            &oracle_pk,
            &nonce_pk,
            terms,
            funding_outpoint,
            funding_output,
            fee_sats,
            crate::oracle_set::tier_cet_locktime(tier, terms.maturity)
                .map_err(|e| TxError::InvalidTransaction(e.to_string()))?,
        )
        .map_err(|e| match e {
            TxError::InvalidKeys(m) => TxError::InvalidKeys(format!("{} grid: {m}", tier.name())),
            TxError::InvalidTransaction(m) => {
                TxError::InvalidTransaction(format!("{} grid: {m}", tier.name()))
            }
            TxError::SigningFailed(m) => {
                TxError::SigningFailed(format!("{} grid: {m}", tier.name()))
            }
        })?;
    }
    Ok(())
}

/// Refuse an oracle-set refund that becomes final inside the stress
/// priority window: a refund at maturity + 60 s would let either
/// party unwind at par while the 6-of-7 CET is supposed to have the
/// funding output to itself. The refund must sit strictly after the
/// normal CETs' locktime.
pub(crate) fn check_tier_refund_window(
    terms: &VaultTerms,
    refund_locktime: u32,
) -> Result<(), TxError> {
    let normal =
        crate::oracle_set::tier_cet_locktime(crate::oracle_set::OracleTier::Normal, terms.maturity)
            .map_err(|e| TxError::InvalidTransaction(e.to_string()))?;
    if refund_locktime <= normal {
        return Err(TxError::InvalidTransaction(format!(
            "refund locktime {refund_locktime} is not after the normal CET \
             locktime {normal}; the refund would race the stress priority window"
        )));
    }
    Ok(())
}

/// Complete one Phase 2 tier CET: `complete_cet` bound to the
/// pinned oracle set, the tier's announced keys and the tier's
/// absolute locktime (audit C2/P0-3). A normal CET presented as
/// stress (or a Phase 1 locktime-0 CET) differs from the rebuilt
/// transaction and is refused. Broadcasts nothing; the returned
/// transaction is non-final until its tier locktime, by consensus.
#[allow(clippy::too_many_arguments)]
pub fn complete_oracle_set_cet(
    presigned: &PresignedCet,
    set: &crate::oracle_set::OracleSet,
    tier: crate::oracle_set::OracleTier,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    attestation_secret: &[u8; 32],
) -> Result<Transaction, TxError> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    let ann = set.announcement(tier);
    let oracle_pk = PublicKey::from_slice(&ann.oracle_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad {} oracle key: {e}", tier.name())))?;
    let nonce_pk = PublicKey::from_slice(&ann.nonce_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad {} nonce key: {e}", tier.name())))?;
    complete_cet_with_locktime(
        presigned,
        terms,
        &oracle_pk,
        &nonce_pk,
        funding_outpoint,
        funding_txout,
        fee_sats,
        attestation_secret,
        crate::oracle_set::tier_cet_locktime(tier, terms.maturity)
            .map_err(|e| TxError::InvalidTransaction(e.to_string()))?,
    )
}

/// Pre-broadcast gate for a received Phase 2 tier CET, mirroring
/// `verify_completed_cet` bound to the tier locktime.
#[allow(clippy::too_many_arguments)]
pub fn verify_completed_oracle_set_cet(
    tx: &Transaction,
    set: &crate::oracle_set::OracleSet,
    tier: crate::oracle_set::OracleTier,
    terms: &VaultTerms,
    step: u32,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
) -> Result<(), TxError> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    verify_completed_cet_with_locktime(
        tx,
        terms,
        step,
        funding_outpoint,
        funding_txout,
        fee_sats,
        crate::oracle_set::tier_cet_locktime(tier, terms.maturity)
            .map_err(|e| TxError::InvalidTransaction(e.to_string()))?,
    )
}

/// Relay dust threshold for the P2TR payout outputs, satoshis (the
/// same 330 the funding PSBT builder refuses change below).
pub const P2TR_DUST_SATS: u64 = 330;

/// Complete one pre-signed CET with the oracle's attestation secret,
/// returning the broadcast-ready transaction (key-path witness
/// attached and verified against the tweaked aggregate key and the
/// CET's real BIP-341 sighash). This is the settlement step WP5
/// runs once the oracle attests: no party cooperation is needed,
/// because the attestation secret is public once revealed.
///
/// The CET is bound to the agreement before any witness is
/// attached, mirroring `complete_signed_refund`: it must be this
/// vault's grid row for its recorded step (payout re-derived from
/// `terms`), carry the effective fee for the agreed fee, be
/// encrypted under that step's oracle outcome point from the
/// announced keys, and equal the rebuilt CET spending the agreed
/// funding outpoint and this vault's class-total funding output.
/// Until 2026-12-13 this function took no terms at all and checked
/// only internal consistency, so a CET pre-signed at ten times the
/// agreed fee — or another vault's CET between the same parties —
/// completed as happily as the agreed one.
///
/// Further fail-closed guards: the secret's point must equal this
/// CET's own outcome adaptor point (a neighbouring step's reveal,
/// or any other secret, is refused by name instead of producing an
/// invalid witness); the CET must still be unsigned (one input,
/// one or two outputs, empty witness); and the result must actually
/// relay -- a zero effective fee (only possible when the agreed
/// fee itself is zero) or a payout below the P2TR dust threshold
/// is refused rather than handed back as "broadcast-ready". The
/// floor CET completes like any other step: one output of
/// `total - agreed fee` to the user (audit C1/P0-1). This function
/// broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn complete_cet(
    presigned: &PresignedCet,
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    attestation_secret: &[u8; 32],
) -> Result<Transaction, TxError> {
    complete_cet_with_locktime(
        presigned,
        terms,
        oracle_pk,
        oracle_nonce_pk,
        funding_outpoint,
        funding_txout,
        fee_sats,
        attestation_secret,
        0,
    )
}

#[allow(clippy::too_many_arguments)]
fn complete_cet_with_locktime(
    presigned: &PresignedCet,
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    attestation_secret: &[u8; 32],
    cet_locktime: u32,
) -> Result<Transaction, TxError> {
    check_oracle_announcement_keys(oracle_pk, oracle_nonce_pk)?;
    let user_pk = PublicKey::from_slice(&terms.user_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad user key in terms: {e}")))?;
    let hp_pk = PublicKey::from_slice(&terms.hp_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad HP key in terms: {e}")))?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    let step = presigned.payout.step;
    let expected_payout = crate::cet::cet_payout(terms, step).ok_or_else(|| {
        TxError::InvalidTransaction(format!("grid step {step} has no payout row"))
    })?;
    if presigned.payout != expected_payout {
        return Err(TxError::InvalidTransaction(format!(
            "CET records payout {} / {} sats at step {step}, the grid row is {} / {} sats",
            presigned.payout.user_sats,
            presigned.payout.hp_sats,
            expected_payout.user_sats,
            expected_payout.hp_sats
        )));
    }
    let expected_fee = cet_effective_fee_sats(&expected_payout, fee_sats);
    if presigned.fee_sats != expected_fee {
        return Err(TxError::InvalidTransaction(format!(
            "CET at step {step} records fee {} sats, expected {expected_fee} \
             (effective fee under the dust/floor rule)",
            presigned.fee_sats
        )));
    }
    let expected_point =
        oracle_outcome_adaptor_point(oracle_pk, oracle_nonce_pk, terms, &expected_payout)
            .ok_or_else(|| {
                TxError::InvalidKeys(format!("outcome point is infinity at step {step}"))
            })?;
    if presigned.adaptor_point != expected_point {
        return Err(TxError::InvalidTransaction(format!(
            "CET at step {step} is encrypted under the wrong oracle outcome point"
        )));
    }
    let expected_tx = cet_tx_with_locktime(
        funding_outpoint,
        funding_txout,
        &expected_payout,
        &terms.user_pubkey,
        &terms.hp_pubkey,
        expected_fee,
        cet_locktime,
    )?;
    if presigned.tx != expected_tx {
        return Err(TxError::InvalidTransaction(format!(
            "CET transaction at step {step} differs from the rebuilt CET"
        )));
    }
    let tx = &presigned.tx;
    if tx.input.len() != 1
        || tx.output.is_empty()
        || tx.output.len() > 2
        || !tx.input[0].witness.is_empty()
    {
        return Err(TxError::InvalidTransaction(
            "CET must be unsigned with one input and one or two outputs".to_string(),
        ));
    }
    if presigned.fee_sats == 0 {
        return Err(TxError::InvalidTransaction(format!(
            "CET at step {} carries no fee and would not relay; \
             the agreed CET fee must be positive",
            presigned.payout.step
        )));
    }
    for (i, out) in tx.output.iter().enumerate() {
        if out.value.to_sat() < P2TR_DUST_SATS {
            return Err(TxError::InvalidTransaction(format!(
                "CET output {i} is {} sats, below the {P2TR_DUST_SATS}-sat \
                 P2TR dust threshold; it would not relay",
                out.value.to_sat()
            )));
        }
    }
    let outputs: u64 = tx.output.iter().map(|o| o.value.to_sat()).sum();
    if outputs + presigned.fee_sats != funding_txout.value.to_sat() {
        return Err(TxError::InvalidTransaction(format!(
            "CET outputs {outputs} + fee {} != funding value {}",
            presigned.fee_sats,
            funding_txout.value.to_sat()
        )));
    }
    let internal = aggregate_internal_key(&user_pk, &hp_pk)?;
    if funding_txout.script_pubkey != p2tr_script_pubkey(&internal)? {
        return Err(TxError::InvalidTransaction(
            "funding output is not this vault's Taproot script".to_string(),
        ));
    }
    let secret = SecretKey::from_byte_array(*attestation_secret).map_err(|e| {
        TxError::InvalidKeys(format!("attestation secret is not a valid secret: {e}"))
    })?;
    let secp = Secp256k1::new();
    if PublicKey::from_secret_key(&secp, &secret).serialize() != presigned.adaptor_point {
        return Err(TxError::InvalidKeys(format!(
            "attestation secret does not match the outcome point of \
             step {}; it attests a different outcome (or none)",
            presigned.payout.step
        )));
    }
    let sighash = cet_sighash(tx, funding_txout)?;
    let adapted = adapt_cet_signature_bytes(&presigned.adaptor_sig, attestation_secret)
        .ok_or_else(|| {
            TxError::SigningFailed("attestation secret did not adapt the CET".to_string())
        })?;
    let agg_pk = PublicKey::from_slice(&tweaked_aggregate_pubkey(&user_pk, &hp_pk)?)
        .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;
    verify_cet_signature(&agg_pk, &adapted, &sighash).map_err(|e| {
        TxError::SigningFailed(format!("completed CET signature does not verify: {e}"))
    })?;
    let sig_bytes: [u8; 64] =
        secp256k1::schnorr::Signature::from(adapted.compact()).to_byte_array();
    let mut completed = tx.clone();
    completed.input[0].witness = bitcoin::Witness::from_slice(&[sig_bytes]);
    Ok(completed)
}

/// The pre-broadcast gate for a finalized CET received from the
/// counterparty (or from another machine of one's own), closing the
/// settlement return path the way `verify_final_funding_tx` closes
/// the funding one. `complete_cet` gates the CET it completes
/// itself, but the transaction that actually settles the vault may
/// arrive as raw hex: whoever completed it could have attached the
/// witness to a neighbouring step's CET, shaved a satoshi into a
/// larger fee, redirected a payout, or used a sighash byte that
/// does not commit to the whole transaction — and the receiving
/// party would learn it only from consensus rejection, or worse,
/// from a settlement at a price the oracle never attested.
///
/// With no secrets, the agreed CET is re-derived from the terms,
/// the attested grid `step`, the funding outpoint, and the agreed
/// fee (effective fee under the dust/floor rule, as `complete_cet`;
/// a zero effective fee is refused as non-relaying). The received transaction, witness stripped, must
/// equal that re-derivation exactly — inputs, sequence, locktime,
/// payout scripts, and amounts — and its witness must be exactly
/// one 64-byte `SIGHASH_DEFAULT` signature verifying over the
/// BIP-341 sighash under the tweaked aggregate key. A 65-byte
/// witness carrying an explicit sighash byte is refused by name
/// even when the signature verifies, because the pre-signed grid
/// commits to `SIGHASH_DEFAULT` only.
///
/// Honest limit, same as the other received-transaction gates: this
/// proves the transaction is the agreed CET for `step` with a valid
/// witness; it cannot prove the oracle actually attested `step`
/// (that stays with the attestation check) or that the funding
/// output is still unspent (that stays with the corroborated chain
/// view). Broadcasts nothing.
pub fn verify_completed_cet(
    tx: &Transaction,
    terms: &VaultTerms,
    step: u32,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
) -> Result<(), TxError> {
    verify_completed_cet_with_locktime(
        tx,
        terms,
        step,
        funding_outpoint,
        funding_txout,
        fee_sats,
        0,
    )
}

#[allow(clippy::too_many_arguments)]
fn verify_completed_cet_with_locktime(
    tx: &Transaction,
    terms: &VaultTerms,
    step: u32,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    cet_locktime: u32,
) -> Result<(), TxError> {
    let user_pk = PublicKey::from_slice(&terms.user_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad user key in terms: {e}")))?;
    let hp_pk = PublicKey::from_slice(&terms.hp_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad HP key in terms: {e}")))?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    let payout = crate::cet::cet_payout(terms, step).ok_or_else(|| {
        TxError::InvalidTransaction(format!("grid step {step} has no payout row"))
    })?;
    let expected_fee = cet_effective_fee_sats(&payout, fee_sats);
    if expected_fee == 0 {
        return Err(TxError::InvalidTransaction(format!(
            "CET at step {step} carries no fee and would not relay; \
             the agreed CET fee must be positive"
        )));
    }
    let expected = cet_tx_with_locktime(
        funding_outpoint,
        funding_txout,
        &payout,
        &terms.user_pubkey,
        &terms.hp_pubkey,
        expected_fee,
        cet_locktime,
    )?;
    let mut stripped = tx.clone();
    for input in &mut stripped.input {
        input.witness = Default::default();
    }
    if stripped != expected {
        return Err(TxError::InvalidTransaction(format!(
            "completed CET is not the agreed CET for step {step} \
             (outpoint, sequence, locktime, payout scripts, amounts, \
             or fee differ); it does not settle at the attested price"
        )));
    }
    let witness = &tx.input[0].witness;
    if witness.len() != 1 || witness[0].len() != 64 {
        return Err(TxError::InvalidTransaction(
            "completed CET witness is not exactly one 64-byte \
             SIGHASH_DEFAULT signature"
                .to_string(),
        ));
    }
    let sig_bytes: [u8; 64] = witness[0][..]
        .try_into()
        .expect("witness item length checked above");
    let agg = tweaked_aggregate_pubkey(&user_pk, &hp_pk)?;
    let output_key =
        XOnlyPublicKey::from_byte_array(agg[1..].try_into().expect("33-byte key minus prefix"))
            .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;
    let sighash = cet_sighash(tx, funding_txout)?;
    Secp256k1::new()
        .verify_schnorr(
            &secp256k1::schnorr::Signature::from_byte_array(sig_bytes),
            &sighash,
            &output_key,
        )
        .map_err(|e| {
            TxError::SigningFailed(format!(
                "completed CET signature does not verify under the \
                 tweaked aggregate key: {e}"
            ))
        })
}

/// Build the DLC refund transaction: spends the funding output and
/// returns each side's own collateral (the user's `C`, the HP's `C`
/// at 2x or `2C` at 1.5x), minus that side's explicit fee share,
/// once `refund_locktime` passes.
///
/// This is the liveness leg of the DLC (dlcspecs: funding / CET /
/// refund are the three transaction types). The CETs can only be
/// completed with the oracle's attestation; if the oracle never
/// attests, a vault without a pre-signed refund locks both collaterals
/// in the 2-of-2 forever. The refund is co-signed at setup with a
/// plain MuSig2 signature (see `sign_refund_tx`) — no oracle secret —
/// and either party can broadcast it after the locktime.
///
/// Two fields carry the timelock, and both matter: `lock_time` is the
/// negotiated `refund_locktime`, and the input sequence is
/// `0xFFFFFFFE` (`ENABLE_LOCKTIME`): the CET builder's final sequence
/// `0xFFFFFFFF` would disable `nLockTime` entirely and make the refund
/// broadcastable immediately, letting either party unwind the vault
/// before settlement. No RBF is signalled, matching the CETs.
///
/// The locktime itself is bound to the terms, not merely non-zero.
/// dlcspecs puts the refund "well after the expected oracle
/// attestation", and the expected attestation here is maturity
/// (`created_at` plus 7 days), so `refund_locktime` must be a Unix
/// timestamp at least `REFUND_LOCKTIME_MIN_GRACE_SECONDS` (one
/// day, the drivers' grace) after `terms.maturity` — until
/// 2026-12-17 strictly-after was the whole floor, so maturity
/// plus one second built and a negotiated refund could race the
/// attestation, the normal tier's delay and any keeper retry
/// (C8 remainder 6). Threshold and cohort setups rebuild the
/// refund through here, so the floor closes all three paths;
/// their tier-window check alone would have passed +3,601 s. Before this gate only zero was refused, so a
/// locktime at or before maturity (or a block-height locktime below
/// 500,000,000 that the chain had already passed) passed every
/// builder, signer, and receiving gate: the refund was broadcastable
/// from the moment of funding, and the party the price had moved
/// against could unwind at par and race the attested CET instead of
/// settling. A height locktime is refused outright rather than
/// compared: this crate is offline and cannot know the chain height,
/// so no height can be proven to sit after maturity, while a
/// timestamp compares directly against the terms. Every refund path
/// rebuilds through this function, so signing, received-refund
/// verification, completion, and setup storage all inherit the gate.
///
/// Fee shares are explicit per side, as in `funding_psbt`: each side
/// pays its own, a share that would push its output below the P2TR
/// dust threshold is refused rather than built non-relayable -- the
/// threshold is judged against each side's own collateral, so at
/// 1.5x the HP may carry a fee share the user's `C` could not -- and
/// with both shares zero each side recovers exactly what it locked.
pub fn refund_tx(
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<Transaction, TxError> {
    check_terms_valid(terms)?;
    // nLockTime below 500,000,000 is a block height, at or above it a
    // Unix timestamp. Only the timestamp form can be bound to the
    // terms offline, and it must sit strictly after maturity: at
    // maturity the refund races the attestation it is meant to wait
    // for, and before it either party can unwind at par.
    if refund_locktime < 500_000_000 {
        return Err(TxError::InvalidTransaction(format!(
            "refund locktime {refund_locktime} is a block height, not a \
             Unix timestamp; a height this chain has already passed \
             would make the refund broadcastable immediately, and no \
             height can be proven offline to sit after maturity {}",
            terms.maturity
        )));
    }
    if u64::from(refund_locktime) <= terms.maturity {
        return Err(TxError::InvalidTransaction(format!(
            "refund locktime {refund_locktime} does not sit after \
             maturity {}; the refund would be broadcastable before or \
             as the oracle attests, letting either party unwind at par \
             instead of settling",
            terms.maturity
        )));
    }
    if u64::from(refund_locktime) < terms.maturity + REFUND_LOCKTIME_MIN_GRACE_SECONDS {
        return Err(TxError::InvalidTransaction(format!(
            "refund locktime {refund_locktime} sits inside the \
             {REFUND_LOCKTIME_MIN_GRACE_SECONDS}-second minimum grace \
             after maturity {}; the refund would race the attestation, \
             the normal tier delay and any keeper retry, letting the \
             losing party unwind at par instead of settling",
            terms.maturity
        )));
    }
    // The window has a ceiling too: at most one more vault cycle
    // past maturity. The refund is the only exit when the oracle
    // goes silent, so a locktime years out (accepted until
    // 2026-12-14) locks both collaterals far past the timeout it
    // exists for, with no protocol exit in between.
    if u64::from(refund_locktime) > terms.maturity + REFUND_LOCKTIME_MAX_DELAY_SECONDS {
        return Err(TxError::InvalidTransaction(format!(
            "refund locktime {refund_locktime} sits more than \
             {REFUND_LOCKTIME_MAX_DELAY_SECONDS} seconds after \
             maturity {}; a silent oracle locks both collaterals \
             far past the refund timeout",
            terms.maturity
        )));
    }
    let input_value = funding_txout.value.to_sat();
    if input_value != terms.total_sats() {
        return Err(TxError::InvalidTransaction(format!(
            "refund input {input_value} != vault total {} (2C at 2x, 3C at 1.5x)",
            terms.total_sats()
        )));
    }
    for (side, collateral, fee) in [
        ("user", terms.collateral_sats, user_fee_sats),
        ("HP", terms.hp_collateral_sats(), hp_fee_sats),
    ] {
        if fee >= collateral || collateral - fee < P2TR_DUST_SATS {
            return Err(TxError::InvalidTransaction(format!(
                "{side} fee share {fee} leaves a refund output below \
                 the P2TR dust threshold {P2TR_DUST_SATS} (collateral {collateral})"
            )));
        }
    }
    Ok(Transaction {
        version: Version(2),
        lock_time: LockTime::from_consensus(refund_locktime),
        input: vec![TxIn {
            previous_output: funding_outpoint,
            script_sig: ScriptBuf::new(),
            // ENABLE_LOCKTIME: nLockTime enforced, no RBF. Sequence::MAX
            // here would silently disable the timelock.
            sequence: Sequence(0xFFFF_FFFE),
            witness: Default::default(),
        }],
        output: vec![
            TxOut {
                value: Amount::from_sat(terms.collateral_sats - user_fee_sats),
                script_pubkey: payout_script_pubkey(&terms.user_pubkey)?,
            },
            TxOut {
                value: Amount::from_sat(terms.hp_collateral_sats() - hp_fee_sats),
                script_pubkey: payout_script_pubkey(&terms.hp_pubkey)?,
            },
        ],
    })
}

/// Co-sign the refund transaction at contract setup.
///
/// Builds the refund (see `refund_tx`), computes its BIP-341 sighash
/// (the same `cet_sighash` — a key-path spend of the funding output),
/// and signs it with a plain MuSig2 aggregate signature under the
/// Taproot-tweaked aggregate key. Unlike a CET adaptor signature this
/// needs no oracle secret: the returned signature is a valid key-path
/// witness as soon as it is made, and only the transaction's locktime
/// keeps it unbroadcastable until the refund time. Both parties must
/// hold the signed refund before the funding transaction is
/// broadcast — after funding, a party that refuses to co-sign can
/// hold the other's collateral hostage to a silent oracle.
#[allow(clippy::too_many_arguments)]
pub fn sign_refund_tx(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    user_nonce_seed: [u8; 32],
    hp_nonce_seed: [u8; 32],
) -> Result<(Transaction, LiftedSignature), TxError> {
    let (user_pk, hp_pk) = check_signers_match_terms(user_sk, hp_sk, terms)?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    let tx = refund_tx(
        terms,
        funding_outpoint,
        funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    let sighash = cet_sighash(&tx, funding_txout)?;
    let mut signers = [
        (*user_sk, user_pk, user_nonce_seed),
        (*hp_sk, hp_pk, hp_nonce_seed),
    ];
    signers.sort_by_key(|(_, pk, _)| pk.serialize());

    let ctx = tweaked_key_agg_context(&user_pk, &hp_pk)?;
    let sig = sign_plain_with_context(&ctx, &signers, sighash)?;
    Ok((tx, sig))
}

/// Verify a received co-signed refund with no secrets — the
/// receiving party's gate before funding, mirroring
/// `verify_presigned_cets` for the CET set.
///
/// `sign_refund_tx` signs in a process holding both party secrets;
/// the party receiving the signed refund holds only its own key, and
/// after the funding broadcast a missing or wrong refund cannot be
/// fixed (a refusing counterparty plus a silent oracle locks both
/// collaterals). This re-derives everything from public inputs: the
/// funding output must be this vault's own Taproot output for
/// exactly the class total (not merely any output of that value), the
/// transaction must equal the rebuilt refund for the agreed
/// locktime and per-side fee shares — same outpoint, sequence
/// `0xFFFFFFFE`, outputs each side's own collateral minus its fee,
/// empty witness — and the signature must verify against the
/// tweaked aggregate key over the rebuilt transaction's BIP-341
/// sighash. A refund signed for a different locktime, fee split,
/// outpoint, or vault is refused, as is a signature over any other
/// message.
#[allow(clippy::too_many_arguments)]
pub fn verify_signed_refund(
    tx: &Transaction,
    sig: &LiftedSignature,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_output: &TxOut,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<(), TxError> {
    let user_pk = PublicKey::from_slice(&terms.user_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad user key in terms: {e}")))?;
    let hp_pk = PublicKey::from_slice(&terms.hp_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad HP key in terms: {e}")))?;
    let internal = aggregate_internal_key(&user_pk, &hp_pk)?;
    if *funding_output != funding_txout(terms, &internal)? {
        return Err(TxError::InvalidTransaction(
            "funding output is not this vault's Taproot output for its \
             class total (2C at 2x, 3C at 1.5x)"
                .to_string(),
        ));
    }
    let expected = refund_tx(
        terms,
        funding_outpoint,
        funding_output,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    if *tx != expected {
        return Err(TxError::InvalidTransaction(
            "refund transaction differs from the rebuilt refund for the agreed              locktime, fee shares, and funding outpoint"
                .to_string(),
        ));
    }
    let sighash = cet_sighash(tx, funding_output)?;
    let agg_pk = PublicKey::from_slice(&tweaked_aggregate_pubkey(&user_pk, &hp_pk)?)
        .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;
    verify_cet_signature(&agg_pk, sig, &sighash).map_err(|e| {
        TxError::SigningFailed(format!("received refund signature does not verify: {e}"))
    })
}

/// Complete a verified co-signed refund into a broadcast-ready
/// transaction — the refund counterpart of `complete_cet`.
///
/// Until now the only code attaching the refund witness was the
/// regtest example, which did so by hand with no verification: a
/// caller holding a wrong refund (earlier locktime, redirected
/// outputs, another vault's signature) would only learn it from
/// consensus rejection after the oracle had already gone silent —
/// exactly when the refund is the only exit. This runs
/// `verify_signed_refund` first (no secrets: rebuilt refund for the
/// agreed locktime/fee shares/outpoint, funding output is this
/// vault's class-total Taproot output, signature under the tweaked
/// aggregate key) and only then attaches the 64-byte key-path
/// witness. A zero total fee is refused rather than handed back as
/// "broadcast-ready": it would not relay, mirroring `complete_cet`'s
/// floor guard (one side may pay zero if the other covers the fee).
/// The locktime is preserved untouched — the result is non-final
/// until `refund_locktime`, by design. This function broadcasts
/// nothing.
#[allow(clippy::too_many_arguments)]
pub fn complete_signed_refund(
    tx: &Transaction,
    sig: &LiftedSignature,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_output: &TxOut,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<Transaction, TxError> {
    verify_signed_refund(
        tx,
        sig,
        terms,
        funding_outpoint,
        funding_output,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    if user_fee_sats + hp_fee_sats == 0 {
        return Err(TxError::InvalidTransaction(
            "refund carries no fee and would not relay; at least one              side must carry a fee share"
                .to_string(),
        ));
    }
    let sig_bytes: [u8; 64] = secp256k1::schnorr::Signature::from(sig.compact()).to_byte_array();
    let mut completed = tx.clone();
    completed.input[0].witness = bitcoin::Witness::from_slice(&[sig_bytes]);
    Ok(completed)
}

/// Verify a finalized refund transaction received as raw hex — the
/// refund counterpart of `verify_completed_cet`, and the last
/// broadcast-ready artifact without a secret-free receiving gate.
///
/// `complete_signed_refund` gates the refund it completes itself,
/// and `verify_signed_refund` gates the unsigned transaction plus
/// detached signature at setup. But the completed refund is exactly
/// the artifact meant to survive storage and cross machines: it is
/// broadcast, possibly long after setup, precisely when the oracle
/// has gone silent and it is the only exit. A stored or handed-over
/// copy with an earlier locktime (broadcastable before settlement,
/// unwinding the vault early), a redirected output, or a shaved
/// satoshi would surface only as a consensus rejection — or worse,
/// as an early unwind — at that moment. With no secrets, the agreed
/// refund is re-derived from the terms, funding outpoint, agreed
/// locktime and fee shares; the received transaction with its
/// witness stripped must equal it exactly (locktime, the
/// locktime-enabling sequence, both payout scripts and amounts),
/// the funding output must be this vault's class-total Taproot output,
/// a zero total fee is refused as non-relaying (mirroring
/// `complete_signed_refund`), and the witness must be exactly one
/// 64-byte `SIGHASH_DEFAULT` signature verifying over the BIP-341
/// sighash under the tweaked aggregate key. Honest limit, as with
/// the other received-transaction gates: this proves the
/// transaction is the agreed refund, not that the funding output
/// is still unspent or that the locktime has passed — the caller
/// still checks finality against the chain before broadcast.
#[allow(clippy::too_many_arguments)]
pub fn verify_completed_refund(
    tx: &Transaction,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_output: &TxOut,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<(), TxError> {
    if user_fee_sats + hp_fee_sats == 0 {
        return Err(TxError::InvalidTransaction(
            "completed refund carries no fee and would not relay; \
             at least one side must carry a fee share"
                .to_string(),
        ));
    }
    let user_pk = PublicKey::from_slice(&terms.user_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad user key in terms: {e}")))?;
    let hp_pk = PublicKey::from_slice(&terms.hp_pubkey)
        .map_err(|e| TxError::InvalidKeys(format!("bad HP key in terms: {e}")))?;
    check_funding_txout_is_vaults(terms, funding_output)?;
    let expected = refund_tx(
        terms,
        funding_outpoint,
        funding_output,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    let mut stripped = tx.clone();
    for input in &mut stripped.input {
        input.witness = Default::default();
    }
    if stripped != expected {
        return Err(TxError::InvalidTransaction(
            "completed refund is not the agreed refund (outpoint, \
             sequence, locktime, payout scripts, amounts, or fee \
             shares differ); it is not the timelocked exit both \
             parties co-signed"
                .to_string(),
        ));
    }
    let witness = &tx.input[0].witness;
    if witness.len() != 1 || witness[0].len() != 64 {
        return Err(TxError::InvalidTransaction(
            "completed refund witness is not exactly one 64-byte \
             SIGHASH_DEFAULT signature"
                .to_string(),
        ));
    }
    let sig_bytes: [u8; 64] = witness[0][..]
        .try_into()
        .expect("witness item length checked above");
    let agg = tweaked_aggregate_pubkey(&user_pk, &hp_pk)?;
    let output_key =
        XOnlyPublicKey::from_byte_array(agg[1..].try_into().expect("33-byte key minus prefix"))
            .map_err(|e| TxError::InvalidKeys(format!("bad tweaked aggregate key: {e}")))?;
    let sighash = cet_sighash(tx, funding_output)?;
    Secp256k1::new()
        .verify_schnorr(
            &secp256k1::schnorr::Signature::from_byte_array(sig_bytes),
            &sighash,
            &output_key,
        )
        .map_err(|e| {
            TxError::SigningFailed(format!(
                "completed refund signature does not verify under the \
                 tweaked aggregate key: {e}"
            ))
        })
}

/// One vault's agreed completed-CET plan: every public input
/// `verify_completed_cet` re-derives from, bundled so the pair gate
/// below takes plans instead of twelve loose arguments a caller
/// could cross-wire between the SATUSD and SATEUR legs.
#[derive(Debug, Clone, Copy)]
pub struct VaultCetPlan<'a> {
    /// The vault being settled.
    pub terms: &'a VaultTerms,
    /// The attested grid step the CET settles at.
    pub step: u32,
    /// The funding outpoint the CET spends.
    pub funding_outpoint: OutPoint,
    /// The funding output at that outpoint.
    pub funding_txout: &'a TxOut,
    /// The agreed CET fee, satoshis (effective fee per `cet_effective_fee_sats`).
    pub fee_sats: u64,
}

impl VaultCetPlan<'_> {
    fn verify(&self, tx: &Transaction) -> Result<(), TxError> {
        verify_completed_cet(
            tx,
            self.terms,
            self.step,
            self.funding_outpoint,
            self.funding_txout,
            self.fee_sats,
        )
    }
}

/// One vault's agreed completed-refund plan: every public input
/// `verify_completed_refund` re-derives from, bundled the way
/// `VaultCetPlan` bundles a settlement leg.
#[derive(Debug, Clone, Copy)]
pub struct VaultRefundPlan<'a> {
    /// The vault being refunded.
    pub terms: &'a VaultTerms,
    /// The funding outpoint the refund spends.
    pub funding_outpoint: OutPoint,
    /// The funding output at that outpoint.
    pub funding_output: &'a TxOut,
    /// The agreed refund locktime.
    pub refund_locktime: u32,
    /// The user's explicit refund-fee share, satoshis.
    pub user_fee_sats: u64,
    /// The HP's explicit refund-fee share, satoshis.
    pub hp_fee_sats: u64,
}

impl VaultRefundPlan<'_> {
    fn verify(&self, tx: &Transaction) -> Result<(), TxError> {
        verify_completed_refund(
            tx,
            self.terms,
            self.funding_outpoint,
            self.funding_output,
            self.refund_locktime,
            self.user_fee_sats,
            self.hp_fee_sats,
        )
    }
}

/// The cross-vault half of the completed-transaction pair gates.
/// The funding, setup, pubnonce, and roll pairs are judged
/// together, but the two broadcast-ready exits — the completed
/// CETs that settle the pair and the completed refunds that unwind
/// it — were gated one leg at a time. Each single gate re-derives
/// its leg from a claimed funding outpoint and output it cannot
/// prove exist on chain, so the same outpoint offered to both
/// vaults passed twice, once under each vault's own funding value
/// (reproduced 2026-12-14: both +10% CETs and both refunds
/// spending one shared outpoint verified clean). Only one leg of
/// each pair could ever confirm; the other vault would stay
/// unsettled — or, on the refund path, locked past its locktime —
/// while both parties believed the pair had exited, and the WP6
/// roll built on the phantom settlement would spend payout
/// outpoints that never exist. The pair must be the WP5 pair
/// itself (`check_wp5_pair`), the two transactions must be
/// distinct, share no input outpoint, and neither may spend an
/// output of the other. The same funding transaction at two
/// different vouts stays legitimate, as in the setup-pair gate.
fn check_completed_pair(
    first_terms: &VaultTerms,
    first_tx: &Transaction,
    second_terms: &VaultTerms,
    second_tx: &Transaction,
    gate: &str,
    verb: &str,
) -> Result<(), TxError> {
    check_wp5_pair(first_terms, second_terms, gate)?;
    let first_txid = first_tx.compute_txid();
    let second_txid = second_tx.compute_txid();
    if first_txid == second_txid {
        return Err(TxError::InvalidTransaction(format!(
            "both {gate} legs are the same transaction; one \
             transaction cannot {verb} two vaults"
        )));
    }
    let mut seen: Vec<OutPoint> = Vec::new();
    for input in first_tx.input.iter().chain(second_tx.input.iter()) {
        if seen.contains(&input.previous_output) {
            return Err(TxError::InvalidTransaction(format!(
                "{gate} input {} is spent by both legs; only one \
                 could ever confirm and the other vault would stay \
                 locked while the pair looked exited",
                input.previous_output
            )));
        }
        seen.push(input.previous_output);
    }
    for (tx, sibling_txid, name) in [
        (first_tx, second_txid, "first"),
        (second_tx, first_txid, "second"),
    ] {
        for input in &tx.input {
            if input.previous_output.txid == sibling_txid {
                return Err(TxError::InvalidTransaction(format!(
                    "{name} {gate} leg spends {}, an output of its \
                     sibling leg; a chained exit dies if the sibling \
                     never confirms",
                    input.previous_output
                )));
            }
        }
    }
    Ok(())
}

/// Pre-broadcast gate for the settlement pair: each completed CET
/// must pass `verify_completed_cet` against its own plan, and the
/// pair must pass `check_completed_pair` — the WP5 pair, distinct
/// transactions, no funding outpoint spent by both legs, neither
/// leg chained on the other's outputs. Run before either CET is
/// broadcast (and before either roll is built on its payouts).
/// Broadcasts nothing.
pub fn verify_completed_cet_pair(
    first_tx: &Transaction,
    first: &VaultCetPlan,
    second_tx: &Transaction,
    second: &VaultCetPlan,
) -> Result<(), TxError> {
    first.verify(first_tx)?;
    second.verify(second_tx)?;
    check_completed_pair(
        first.terms,
        first_tx,
        second.terms,
        second_tx,
        "completed-CET",
        "settle",
    )
}

/// Pre-broadcast gate for the refund pair: each completed refund
/// must pass `verify_completed_refund` against its own plan, and
/// the pair must pass `check_completed_pair`. The refunds are the
/// stored exit for an oracle that never attests; a pair spending
/// one shared outpoint would leave one vault locked past its
/// locktime exactly when that exit is the only way out. Run
/// before either refund is broadcast. Broadcasts nothing.
pub fn verify_completed_refund_pair(
    first_tx: &Transaction,
    first: &VaultRefundPlan,
    second_tx: &Transaction,
    second: &VaultRefundPlan,
) -> Result<(), TxError> {
    first.verify(first_tx)?;
    second.verify(second_tx)?;
    check_completed_pair(
        first.terms,
        first_tx,
        second.terms,
        second_tx,
        "completed-refund",
        "refund",
    )
}

/// The reopened vault's terms for a roll: same parties, currency,
/// leverage class, and mint, entry price the settled CET's grid
/// price. Derived, not caller-supplied — a reopened vault naming
/// other parties, another class or mint, or a price the oracle
/// never attested would silently change who is hedged and for how
/// much.
/// The reopened vault's terms, re-derived from the settled terms
/// and the attested grid row — with the successor's creation time
/// bound to the roll that prices it. `created_at` is not committed
/// in the roll transaction (same parties, price, and mint reopen
/// to the same funding output whatever it is), so until
/// 2026-12-14 it was checked only for a fresh vault id: a roll
/// could reopen the vault decades in the past, and its maturity
/// plus a refund locktime one second after it — both long past,
/// yet a timestamp strictly after maturity, so the refund gate
/// accepts — made the reopened refund broadcastable the moment
/// the roll confirmed, letting the losing party unwind at par.
/// The Python ledger already refuses a successor predating the
/// attestation and a roll that is not due; this is the same rule
/// from the terms alone (whitepaper sections 3.2/9): the
/// successor cannot predate the settled vault (the attestation
/// that priced it cannot precede the vault it settles), and
/// inside the +-30% band, where a roll is due only at maturity,
/// it cannot be created before maturity either. At a trigger
/// step an early successor stays legitimate. Honest limit: the
/// crate has no attestation time, so a trigger successor created
/// at the settled vault's own `created_at` but only executed at
/// maturity still passes here — the ledger's signed-at gate is
/// the authoritative check for that gap, as with the out-of-band
/// agreement of `created_at` itself.
///
/// The successor keeps the settled vault's leverage class, derived
/// here like everything else: a roll is not a class change, and a
/// 1.5x vault silently reopening at 2x would hand the HP back half
/// its cushion capital inside a transaction both parties signed as
/// a roll. (Changing class is a fresh mint on fresh terms, outside
/// this builder.) The +-30% trigger reads the row's STEP
/// against the trigger set of its class and grid version
/// (`early_settle::is_trigger_step`, the selector's image of the
/// trigger prices), never the `price_bps` label. On v1 the two
/// readings agree step for step (the trigger representatives sit
/// exactly on both lines). On grid v2 a close at exactly 0.7x P0
/// settles 2x step 73, labelled 7,006 bps: the label test this
/// replaces rolled early only from step 72 down, moving the
/// trigger about 10 bp of price fail-closed and leaving a vault
/// settled early at the trigger unrollable until maturity. The
/// step set is the early event's own, so settlement and roll judge
/// one zone (`docs/early-v2-edge-council.md`); the one declared
/// cost is that step 73, priced 6.02 bp of P0 inside the line,
/// rolls early -- honestly it is only ever settled on a close at
/// or past the line, or at maturity, when a roll is due anyway.
/// Grid v2 keeps its version the same way the class is kept: a
/// roll is not a grid change either.
/// Refuse a roll from a tail outcome, by name. A tail attestation
/// says only which side of the boundary the price fell on: the
/// row's `price_cents` is the boundary and its `price_bps` a
/// sentinel, so there is no attested price to price a successor
/// at -- reopening at the boundary would mint a vault whose entry
/// price the market already crossed, handing one side the whole
/// overshoot. (The sentinel labels would also read as +-30%
/// triggers, so this must run before any trigger check.) Called
/// at the top of `reopened_terms`, where every roll path funnels,
/// and again right after the row is derived in both builders, so
/// step 301 is refused as a tail rather than masked by the
/// single-output shape check that precedes `reopened_terms`.
fn refuse_tail_roll(payout: &CetPayout) -> Result<(), TxError> {
    if crate::cet::is_tail_step(payout.step) {
        return Err(TxError::InvalidTransaction(format!(
            "step {} is a tail outcome ({}); the actual price is unknown, \
             only the boundary {} cents, so no successor can be priced \
             from it -- settle the tail CET and reopen on fresh terms \
             at a fresh price instead of rolling",
            payout.step,
            if payout.step == crate::cet::TAIL_BELOW_FLOOR_STEP {
                "below the floor"
            } else {
                "above the cap"
            },
            payout.price_cents
        )));
    }
    Ok(())
}

fn reopened_terms(
    terms: &VaultTerms,
    payout: &CetPayout,
    created_at: u64,
) -> Result<VaultTerms, TxError> {
    refuse_tail_roll(payout)?;
    if created_at < terms.created_at {
        return Err(TxError::InvalidTransaction(format!(
            "reopened created_at {created_at} predates the settled \
             vault's creation {}; a vault cannot be created at a \
             price attested later, and a backdated successor's \
             refund locktime sits in the past",
            terms.created_at
        )));
    }
    let trigger =
        crate::early_settle::is_trigger_step(terms.leverage_class, terms.grid_version, payout.step);
    if !trigger && created_at < terms.maturity {
        return Err(TxError::InvalidTransaction(format!(
            "roll at step {} ({} bps of P0) is not due before \
             maturity {} and the reopened created_at {created_at} \
             precedes it; inside the +-30% band the vault rolls \
             only at maturity",
            payout.step, payout.price_bps, terms.maturity
        )));
    }
    let reopened = VaultTerms::new_with_class_and_grid(
        terms.user_pubkey,
        terms.hp_pubkey,
        terms.currency,
        payout.price_cents,
        terms.mint_cents,
        created_at,
        terms.leverage_class,
        terms.grid_version,
    )
    .map_err(|e| TxError::InvalidTransaction(format!("reopened terms invalid: {e}")))?;
    if reopened.vault_id == terms.vault_id {
        return Err(TxError::InvalidTransaction(
            "reopened vault id equals the settled vault's; the roll \
             needs a fresh created_at (or it reopens the same vault)"
                .to_string(),
        ));
    }
    Ok(reopened)
}

/// Build the unsigned WP6 manual-roll transaction: spend both CET
/// payout outputs plus one HP top-up UTXO into the reopened vault's
/// funding output (PHASE1_PLAN.md WP6).
///
/// Until now this transaction existed only hand-built in the regtest
/// example, with the fee left implicit in whatever top-up amount the
/// driver happened to fund and an `assert!` (a panic) when the
/// top-up came up short. Manual-roll operator error — wrong P1,
/// wrong top-up — is a named plan risk, so the arithmetic lives
/// here, fail-closed: the payout row is re-derived from the grid
/// step, the reopened terms from the settled terms and that row's
/// price, the CET fee comes off the HP share (as `cet_tx` built
/// it), and the top-up UTXO must carry exactly the satoshis the
/// reopened vault still needs after both payout inputs and the
/// explicit roll fee — one satoshi short or over is refused, never
/// folded silently into the fee. The top-up must pay the HP payout
/// script (the script `sign_roll_tx` can spend), the CET outpoints
/// must be vouts 0 and 1 of one transaction, and no input may be
/// offered twice. This is the top-up shape (price fell, HP tops
/// up); a roll where the HP share already covers the new HP side
/// needs a withdrawal/change shape and is refused here rather than
/// built wrong. Returns the transaction, the reopened terms, and
/// the three prevouts in input order (user payout, HP payout,
/// top-up) for sighash computation. Signs and broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn roll_tx(
    terms: &VaultTerms,
    step: u32,
    cet_txid: bitcoin::Txid,
    cet_fee_sats: u64,
    topup: &FundingInput,
    reopened_created_at: u64,
    roll_fee_sats: u64,
) -> Result<(Transaction, VaultTerms, [TxOut; 3]), TxError> {
    check_terms_valid(terms)?;
    if roll_fee_sats == 0 {
        return Err(TxError::InvalidTransaction(
            "roll fee is 0; the roll would not relay".to_string(),
        ));
    }
    let payout = crate::cet::cet_payout(terms, step).ok_or_else(|| {
        TxError::InvalidTransaction(format!("grid step {step} has no payout row"))
    })?;
    refuse_tail_roll(&payout)?;
    if payout.hp_sats < cet_fee_sats.saturating_add(P2TR_DUST_SATS) {
        return Err(TxError::InvalidTransaction(format!(
            "HP share {} does not cover the agreed CET fee {cet_fee_sats} plus \
             dust, so that CET is single-output to the user (audit C1/P0-1) \
             and has no HP payout output to roll; settle instead of rolling",
            payout.hp_sats
        )));
    }
    let user_in = payout.user_sats;
    let hp_in = payout.hp_sats - cet_fee_sats;
    for (side, amount) in [("user", user_in), ("HP", hp_in)] {
        if amount < P2TR_DUST_SATS {
            return Err(TxError::InvalidTransaction(format!(
                "{side} CET payout {amount} sats is below the \
                 {P2TR_DUST_SATS}-sat P2TR dust threshold; that CET \
                 could not have relayed, so there is nothing to roll"
            )));
        }
    }
    let reopened = reopened_terms(terms, &payout, reopened_created_at)?;
    // Exact top-up: reopened total + roll fee, minus what the two
    // payout inputs already bring. Signed arithmetic so a roll that
    // needs no top-up is a named refusal, not an underflow.
    let required =
        reopened.total_sats() as i128 + roll_fee_sats as i128 - user_in as i128 - hp_in as i128;
    if required <= 0 {
        return Err(TxError::InvalidTransaction(format!(
            "roll at step {step} needs no HP top-up (the payout \
             inputs already cover the reopened vault and fee by {} \
             sats); that is the withdrawal shape, not this builder",
            -required
        )));
    }
    let required = required as u64;
    if topup.txout.value.to_sat() != required {
        return Err(TxError::InvalidTransaction(format!(
            "top-up UTXO carries {} sats, the roll needs exactly \
             {required} (reopened total {} + roll fee {roll_fee_sats} \
             - user payout {user_in} - HP payout {hp_in}); adjust \
             the UTXO or the stated fee, the difference is not \
             folded into the fee silently",
            topup.txout.value.to_sat(),
            reopened.total_sats()
        )));
    }
    let hp_script = payout_script_pubkey(&terms.hp_pubkey)?;
    if topup.txout.script_pubkey != hp_script {
        return Err(TxError::InvalidTransaction(
            "top-up UTXO does not pay the HP payout script; the roll \
             signer could not spend it"
                .to_string(),
        ));
    }
    let cet_outpoints = [
        OutPoint {
            txid: cet_txid,
            vout: 0,
        },
        OutPoint {
            txid: cet_txid,
            vout: 1,
        },
    ];
    if cet_outpoints.contains(&topup.outpoint) {
        return Err(TxError::InvalidTransaction(
            "top-up UTXO is one of the CET payout outputs; it cannot \
             be spent twice in the roll"
                .to_string(),
        ));
    }
    let prevouts = [
        TxOut {
            value: Amount::from_sat(user_in),
            script_pubkey: payout_script_pubkey(&terms.user_pubkey)?,
        },
        TxOut {
            value: Amount::from_sat(hp_in),
            script_pubkey: hp_script,
        },
        topup.txout.clone(),
    ];
    let input = |outpoint: OutPoint| TxIn {
        previous_output: outpoint,
        script_sig: ScriptBuf::new(),
        sequence: Sequence::MAX,
        witness: Default::default(),
    };
    let tx = Transaction {
        version: Version(2),
        lock_time: LockTime::ZERO,
        input: vec![
            input(cet_outpoints[0]),
            input(cet_outpoints[1]),
            input(topup.outpoint),
        ],
        output: vec![expected_funding_txout(&reopened)?],
    };
    Ok((tx, reopened, prevouts))
}

/// The secret that spends one party's P2TR payout output: the payout
/// script tweaks the party's x-only key, so an odd-y party key is
/// negated first, then the TapTweak scalar is added.
fn payout_secret(sk: &SecretKey) -> Result<SecretKey, TxError> {
    let secp = Secp256k1::new();
    let pk = PublicKey::from_secret_key(&secp, sk);
    let base = if pk.serialize()[0] == 0x02 {
        *sk
    } else {
        sk.negate()
    };
    let xonly: [u8; 32] = pk.serialize()[1..]
        .try_into()
        .expect("33-byte key minus prefix");
    let tweak = secp256k1::Scalar::from_be_bytes(tap_tweak(&xonly))
        .map_err(|e| TxError::InvalidKeys(format!("payout tweak is not a scalar: {e}")))?;
    base.add_tweak(&tweak)
        .map_err(|e| TxError::InvalidKeys(format!("payout tweak failed: {e}")))
}

/// Build and sign the WP6 roll transaction (see `roll_tx` for the
/// arithmetic guards). Each input is a key-path spend of a party's
/// own payout output — user input under the user's key, HP payout
/// and top-up under the HP's — signed with the tweaked payout
/// secret and verified against its own sighash before returning,
/// so a wrong secret or prevout fails here, not at broadcast. The
/// signer secrets must be the terms' party keys in their named
/// roles, as everywhere else. In the real two-party flow each side
/// signs only its own inputs; this prototype form holds both
/// secrets, like `presign_all_cets`. Broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn sign_roll_tx(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    terms: &VaultTerms,
    step: u32,
    cet_txid: bitcoin::Txid,
    cet_fee_sats: u64,
    topup: &FundingInput,
    reopened_created_at: u64,
    roll_fee_sats: u64,
) -> Result<(Transaction, VaultTerms), TxError> {
    check_signers_match_terms(user_sk, hp_sk, terms)?;
    let (mut tx, reopened, prevouts) = roll_tx(
        terms,
        step,
        cet_txid,
        cet_fee_sats,
        topup,
        reopened_created_at,
        roll_fee_sats,
    )?;
    let secp = Secp256k1::new();
    let signers = [
        payout_secret(user_sk)?,
        payout_secret(hp_sk)?,
        payout_secret(hp_sk)?,
    ];
    let mut cache = SighashCache::new(&tx);
    let mut witnesses = Vec::with_capacity(3);
    for (i, sk) in signers.iter().enumerate() {
        let sighash = cache
            .taproot_key_spend_signature_hash(i, &Prevouts::All(&prevouts), TapSighashType::Default)
            .map_err(|e| TxError::InvalidTransaction(format!("roll sighash failed: {e}")))?;
        let keypair = Keypair::from_secret_key(&secp, sk);
        let sig = secp.sign_schnorr(sighash.as_ref(), &keypair);
        secp.verify_schnorr(&sig, sighash.as_ref(), &keypair.x_only_public_key().0)
            .map_err(|e| {
                TxError::SigningFailed(format!("roll input {i} signature does not verify: {e}"))
            })?;
        witnesses.push(bitcoin::Witness::from_slice(&[sig.to_byte_array()]));
    }
    for (input, witness) in tx.input.iter_mut().zip(witnesses) {
        input.witness = witness;
    }
    Ok((tx, reopened))
}

/// Build the unsigned withdrawal-shape roll: the price rose, so the
/// two CET payout outputs already cover the reopened vault and the
/// HP withdraws the excess instead of topping up (`roll_tx` refuses
/// this shape; the lifecycle driver records it as `hp_excess_sats`,
/// 55,385 sats gross on the prototype SATEUR vault at the +30%
/// trigger). Spends exactly the two CET payout outputs (vouts 0 and
/// 1 of `cet_txid`, CET fee off the HP share as `cet_tx` built it)
/// into the reopened vault's funding output plus one withdrawal
/// output paying the HP payout script. The withdrawal is derived,
/// never caller-supplied: payout inputs minus reopened total minus
/// the explicit roll fee, so no satoshi is folded silently into the
/// fee — at +30% with 200-sat CET and roll fees it is
/// 55,385 + 1 (the user's rounding excess, below dust as its own
/// output, exactly as it reduces the top-up in `roll_tx`) - 400 =
/// 54,986 sats. Refused by name: a zero roll fee, a step whose
/// payouts do not cover the reopened vault and fee (that is the
/// top-up shape, `roll_tx`), a withdrawal below the P2TR dust
/// threshold (it could not relay; raise the stated fee or settle
/// instead of rolling), dust payout inputs, and a reopened vault id
/// equal to the settled one. Returns the transaction, the reopened
/// terms, and the two prevouts in input order (user payout, HP
/// payout) for sighash computation. Signs and broadcasts nothing.
pub fn roll_withdraw_tx(
    terms: &VaultTerms,
    step: u32,
    cet_txid: bitcoin::Txid,
    cet_fee_sats: u64,
    reopened_created_at: u64,
    roll_fee_sats: u64,
) -> Result<(Transaction, VaultTerms, [TxOut; 2]), TxError> {
    check_terms_valid(terms)?;
    if roll_fee_sats == 0 {
        return Err(TxError::InvalidTransaction(
            "roll fee is 0; the roll would not relay".to_string(),
        ));
    }
    let payout = crate::cet::cet_payout(terms, step).ok_or_else(|| {
        TxError::InvalidTransaction(format!("grid step {step} has no payout row"))
    })?;
    refuse_tail_roll(&payout)?;
    if payout.hp_sats < cet_fee_sats.saturating_add(P2TR_DUST_SATS) {
        return Err(TxError::InvalidTransaction(format!(
            "HP share {} does not cover the agreed CET fee {cet_fee_sats} plus \
             dust, so that CET is single-output to the user (audit C1/P0-1) \
             and has no HP payout output to roll; settle instead of rolling",
            payout.hp_sats
        )));
    }
    let user_in = payout.user_sats;
    let hp_in = payout.hp_sats - cet_fee_sats;
    for (side, amount) in [("user", user_in), ("HP", hp_in)] {
        if amount < P2TR_DUST_SATS {
            return Err(TxError::InvalidTransaction(format!(
                "{side} CET payout {amount} sats is below the \
                 {P2TR_DUST_SATS}-sat P2TR dust threshold; that CET \
                 could not have relayed, so there is nothing to roll"
            )));
        }
    }
    let reopened = reopened_terms(terms, &payout, reopened_created_at)?;
    // Exact withdrawal: what the payout inputs bring beyond the
    // reopened total and the stated fee. Signed arithmetic so a
    // roll that needs a top-up is a named refusal, not an underflow.
    let withdrawal =
        user_in as i128 + hp_in as i128 - reopened.total_sats() as i128 - roll_fee_sats as i128;
    if withdrawal <= 0 {
        return Err(TxError::InvalidTransaction(format!(
            "roll at step {step} leaves no HP withdrawal (the payout \
             inputs fall {} sats short of the reopened vault and \
             fee); that is the top-up shape, not this builder",
            -withdrawal
        )));
    }
    let withdrawal = withdrawal as u64;
    if withdrawal < P2TR_DUST_SATS {
        return Err(TxError::InvalidTransaction(format!(
            "HP withdrawal {withdrawal} sats is below the \
             {P2TR_DUST_SATS}-sat P2TR dust threshold and could not \
             relay; raise the stated roll fee to absorb it \
             explicitly or settle instead of rolling"
        )));
    }
    let hp_script = payout_script_pubkey(&terms.hp_pubkey)?;
    let prevouts = [
        TxOut {
            value: Amount::from_sat(user_in),
            script_pubkey: payout_script_pubkey(&terms.user_pubkey)?,
        },
        TxOut {
            value: Amount::from_sat(hp_in),
            script_pubkey: hp_script.clone(),
        },
    ];
    let input = |vout: u32| TxIn {
        previous_output: OutPoint {
            txid: cet_txid,
            vout,
        },
        script_sig: ScriptBuf::new(),
        sequence: Sequence::MAX,
        witness: Default::default(),
    };
    let tx = Transaction {
        version: Version(2),
        lock_time: LockTime::ZERO,
        input: vec![input(0), input(1)],
        output: vec![
            expected_funding_txout(&reopened)?,
            TxOut {
                value: Amount::from_sat(withdrawal),
                script_pubkey: hp_script,
            },
        ],
    };
    Ok((tx, reopened, prevouts))
}

/// Build and sign the withdrawal-shape roll (see `roll_withdraw_tx`
/// for the arithmetic guards). Each input is a key-path spend of a
/// party's own payout output, signed with the tweaked payout secret
/// and verified against its own sighash before returning. The
/// signer secrets must be the terms' party keys in their named
/// roles. In the real two-party flow each side signs only its own
/// input; this prototype form holds both secrets, like
/// `sign_roll_tx`. Broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn sign_roll_withdraw_tx(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    terms: &VaultTerms,
    step: u32,
    cet_txid: bitcoin::Txid,
    cet_fee_sats: u64,
    reopened_created_at: u64,
    roll_fee_sats: u64,
) -> Result<(Transaction, VaultTerms), TxError> {
    check_signers_match_terms(user_sk, hp_sk, terms)?;
    let (mut tx, reopened, prevouts) = roll_withdraw_tx(
        terms,
        step,
        cet_txid,
        cet_fee_sats,
        reopened_created_at,
        roll_fee_sats,
    )?;
    let secp = Secp256k1::new();
    let signers = [payout_secret(user_sk)?, payout_secret(hp_sk)?];
    let mut cache = SighashCache::new(&tx);
    let mut witnesses = Vec::with_capacity(2);
    for (i, sk) in signers.iter().enumerate() {
        let sighash = cache
            .taproot_key_spend_signature_hash(i, &Prevouts::All(&prevouts), TapSighashType::Default)
            .map_err(|e| TxError::InvalidTransaction(format!("roll sighash failed: {e}")))?;
        let keypair = Keypair::from_secret_key(&secp, sk);
        let sig = secp.sign_schnorr(sighash.as_ref(), &keypair);
        secp.verify_schnorr(&sig, sighash.as_ref(), &keypair.x_only_public_key().0)
            .map_err(|e| {
                TxError::SigningFailed(format!("roll input {i} signature does not verify: {e}"))
            })?;
        witnesses.push(bitcoin::Witness::from_slice(&[sig.to_byte_array()]));
    }
    for (input, witness) in tx.input.iter_mut().zip(witnesses) {
        input.witness = witness;
    }
    Ok((tx, reopened))
}

/// Verify a received fully-signed roll transaction with no secrets —
/// the receiving party's gate before broadcast, mirroring
/// `verify_signed_refund` for the refund and `verify_presigned_cets`
/// for the CET set.
///
/// `sign_roll_tx` / `sign_roll_withdraw_tx` sign in a process
/// holding both party secrets; a party handed a signed roll holds
/// only its own key, and consensus rejecting a bad signature is
/// not the risk — the risk is a well-formed roll whose shape was
/// changed before signing (reopened output redirected or shrunk,
/// withdrawal paying the wrong script, a different CET's payouts
/// spent, the fee quietly enlarged), which consensus would happily
/// confirm. This re-derives everything from public inputs: the
/// transaction stripped of witnesses must equal the rebuilt roll
/// for the agreed terms, grid step, CET txid, CET fee, top-up (or
/// withdrawal shape), reopened `created_at`, and roll fee, and
/// every input witness must be exactly one 64-byte Schnorr
/// signature verifying against that input's party payout key over
/// the BIP-341 sighash with the re-derived prevouts. An unsigned
/// input, a swapped user/HP witness, an extra witness item, or a
/// 65-byte sighash-typed signature is refused — the prototype
/// shape is `SIGHASH_DEFAULT` only. Returns the reopened terms so
/// the caller records the vault that was actually verified, not
/// one it assumed — with one honest limit: `reopened_created_at`
/// is not committed in the transaction (same parties, price, and
/// mint reopen to the same funding output whatever it is), so the
/// returned terms carry the caller-supplied value and the parties
/// must agree it out of band, as the ledger does. Broadcasts
/// nothing.
fn verify_signed_roll_inputs(
    signed: &Transaction,
    expected: &Transaction,
    prevouts: &[TxOut],
    input_party_pubkeys: &[[u8; 33]],
) -> Result<(), TxError> {
    let mut stripped = signed.clone();
    for input in &mut stripped.input {
        input.witness = Default::default();
    }
    if stripped != *expected {
        return Err(TxError::InvalidTransaction(
            "signed roll differs from the rebuilt roll for the agreed \
             terms, step, CET txid, fees, and reopened vault"
                .to_string(),
        ));
    }
    for (i, party_pubkey) in input_party_pubkeys.iter().enumerate() {
        verify_roll_input_witness(
            expected,
            prevouts,
            i,
            party_pubkey,
            &signed.input[i].witness,
        )?;
    }
    Ok(())
}

/// Verify a received fully-signed top-up roll (see
/// `verify_signed_roll_inputs`). The top-up UTXO is a public input:
/// its outpoint and exact amount are part of the agreed shape, so a
/// roll spending a different top-up is refused even if its
/// signatures are valid for that other spend.
#[allow(clippy::too_many_arguments)]
pub fn verify_signed_roll(
    signed: &Transaction,
    terms: &VaultTerms,
    step: u32,
    cet_txid: bitcoin::Txid,
    cet_fee_sats: u64,
    topup: &FundingInput,
    reopened_created_at: u64,
    roll_fee_sats: u64,
) -> Result<VaultTerms, TxError> {
    let (expected, reopened, prevouts) = roll_tx(
        terms,
        step,
        cet_txid,
        cet_fee_sats,
        topup,
        reopened_created_at,
        roll_fee_sats,
    )?;
    verify_signed_roll_inputs(
        signed,
        &expected,
        &prevouts,
        &[terms.user_pubkey, terms.hp_pubkey, terms.hp_pubkey],
    )?;
    Ok(reopened)
}

/// Verify a received fully-signed withdrawal-shape roll (see
/// `verify_signed_roll_inputs`). The withdrawal output — exact
/// amount, HP payout script — is re-derived, so a roll paying the
/// excess anywhere else, or folding part of it into a larger fee,
/// is refused even with valid signatures.
pub fn verify_signed_roll_withdraw(
    signed: &Transaction,
    terms: &VaultTerms,
    step: u32,
    cet_txid: bitcoin::Txid,
    cet_fee_sats: u64,
    reopened_created_at: u64,
    roll_fee_sats: u64,
) -> Result<VaultTerms, TxError> {
    let (expected, reopened, prevouts) = roll_withdraw_tx(
        terms,
        step,
        cet_txid,
        cet_fee_sats,
        reopened_created_at,
        roll_fee_sats,
    )?;
    verify_signed_roll_inputs(
        signed,
        &expected,
        &prevouts,
        &[terms.user_pubkey, terms.hp_pubkey],
    )?;
    Ok(reopened)
}

/// The agreed shape of one leg of the WP6 roll pair, bundled the
/// way `VaultFundingPlan` bundles a funding leg so the pair gate
/// below takes two plans instead of sixteen loose arguments a
/// caller could cross-wire between the SATUSD and SATEUR legs.
/// `topup` is `Some` for the top-up shape (`roll_tx`) and `None`
/// for the withdrawal shape (`roll_withdraw_tx`); the shape is
/// part of the agreed leg, so a top-up roll presented under a
/// withdrawal plan (or the reverse) fails its leg verification.
#[derive(Debug, Clone, Copy)]
pub struct VaultRollPlan<'a> {
    /// The settled vault being rolled.
    pub terms: &'a VaultTerms,
    /// The attested grid step the vault settled at.
    pub step: u32,
    /// The CET transaction whose two payout outputs the roll spends.
    pub cet_txid: bitcoin::Txid,
    /// The fee the CET took from the HP share.
    pub cet_fee_sats: u64,
    /// The HP top-up UTXO, in the top-up shape only.
    pub topup: Option<&'a FundingInput>,
    /// The reopened vault's agreed `created_at` (not committed in
    /// the transaction; agreed out of band, as the ledger does).
    pub reopened_created_at: u64,
    /// The roll transaction's explicit fee.
    pub roll_fee_sats: u64,
}

impl VaultRollPlan<'_> {
    fn verify(&self, signed: &Transaction) -> Result<VaultTerms, TxError> {
        match self.topup {
            Some(topup) => verify_signed_roll(
                signed,
                self.terms,
                self.step,
                self.cet_txid,
                self.cet_fee_sats,
                topup,
                self.reopened_created_at,
                self.roll_fee_sats,
            ),
            None => verify_signed_roll_withdraw(
                signed,
                self.terms,
                self.step,
                self.cet_txid,
                self.cet_fee_sats,
                self.reopened_created_at,
                self.roll_fee_sats,
            ),
        }
    }
}

/// Pre-broadcast gate for the WP6 roll pair: both vaults settle
/// and roll as one pair (the cross-rate claim needs both legs
/// reopened), but `verify_signed_roll` /
/// `verify_signed_roll_withdraw` judge each leg in isolation.
/// The same HP top-up UTXO offered to both rolls therefore
/// passed each gate on its own — the two legs need different
/// top-up amounts, but a different stated roll fee absorbs the
/// difference exactly (reproduced 2026-12-13: the 103,256-sat
/// WP6 SATEUR top-up at roll fee 200 is also the exact SATUSD
/// top-up at roll fee 7,818, and both signed rolls verified).
/// Only one of the two could ever confirm; the other vault's
/// payout outputs would sit unrolled while both parties believed
/// the pair reopened, and its reopened terms would name a vault
/// that does not exist. The same hole let both legs name one
/// CET txid — each leg's claimed prevouts differ, so each
/// verifies, but both rolls spend the same two payout outpoints
/// — and let one leg's top-up be an output of its sibling roll,
/// chaining the pair so the second leg dies if the first never
/// confirms. Each leg must pass its own secret-free gate, the
/// pair must be the WP5 pair itself (`check_wp5_pair`), the two
/// roll transactions must be distinct, share no input outpoint,
/// and neither may spend an output of the other. Returns both
/// reopened terms, in the order the legs were handed in.
/// Broadcasts nothing.
pub fn verify_signed_roll_pair(
    first_tx: &Transaction,
    first: &VaultRollPlan,
    second_tx: &Transaction,
    second: &VaultRollPlan,
) -> Result<(VaultTerms, VaultTerms), TxError> {
    check_wp5_pair(first.terms, second.terms, "roll")?;
    let first_reopened = first.verify(first_tx)?;
    let second_reopened = second.verify(second_tx)?;
    let first_txid = first_tx.compute_txid();
    let second_txid = second_tx.compute_txid();
    if first_txid == second_txid {
        return Err(TxError::InvalidTransaction(
            "both roll legs are the same transaction; one \
             transaction cannot roll two vaults"
                .to_string(),
        ));
    }
    let mut seen: Vec<OutPoint> = Vec::new();
    for input in first_tx.input.iter().chain(second_tx.input.iter()) {
        if seen.contains(&input.previous_output) {
            return Err(TxError::InvalidTransaction(format!(
                "roll input {} is spent by both legs; only one roll \
                 could ever confirm and the other vault would stay \
                 unrolled while the pair looked reopened",
                input.previous_output
            )));
        }
        seen.push(input.previous_output);
    }
    for (tx, sibling_txid, name) in [
        (first_tx, second_txid, "first"),
        (second_tx, first_txid, "second"),
    ] {
        for input in &tx.input {
            if input.previous_output.txid == sibling_txid {
                return Err(TxError::InvalidTransaction(format!(
                    "{name} roll leg spends {}, an output of its \
                     sibling leg; a chained roll dies if the \
                     sibling never confirms",
                    input.previous_output
                )));
            }
        }
    }
    Ok((first_reopened, second_reopened))
}

/// The binding neither pair gate could see: a roll spends the two
/// payout outputs of `roll.cet_txid` at the payouts its own terms,
/// step, and CET fee re-derive, and the completed-CET gate proves
/// the broadcast-ready CET pays exactly the payouts its terms,
/// step, and fee re-derive — but nothing compared the two. The
/// completed-CET pair gate never sees the rolls, and the roll pair
/// gate accepts any distinct CET txids it cannot prove exist, so
/// rolls naming each other's CET (the SATUSD roll spending the
/// SATEUR CET's payouts and vice versa), a roll built for a
/// different grid step than the CET that will actually confirm, or
/// a roll assuming a different CET fee than the completed CET
/// took, passed every gate. Both vaults pay the same two payout
/// scripts, so the swapped roll even names spendable-looking
/// outputs — only the amounts differ, and the BIP 341 sighash
/// commits to the prevout amounts, so the roll would fail at
/// consensus after the CETs confirmed, leaving both payout pairs
/// unrolled while the pair looked reopened. Each roll leg must
/// name its own leg's completed CET: same vault, same step, same
/// CET fee, and `cet_txid` exactly that CET's txid.
fn check_roll_spends_completed_cet(
    name: &str,
    cet_tx: &Transaction,
    cet: &VaultCetPlan,
    roll: &VaultRollPlan,
) -> Result<(), TxError> {
    if roll.terms.vault_id != cet.terms.vault_id {
        return Err(TxError::InvalidTransaction(format!(
            "{name} roll leg rolls a different vault than its \
             completed-CET leg settles; the roll's payout inputs \
             are not the payouts that CET creates"
        )));
    }
    if roll.step != cet.step {
        return Err(TxError::InvalidTransaction(format!(
            "{name} roll leg is built for grid step {} but its \
             completed CET settles at step {}; the roll spends \
             payout amounts that CET never pays",
            roll.step, cet.step
        )));
    }
    if roll.cet_fee_sats != cet.fee_sats {
        return Err(TxError::InvalidTransaction(format!(
            "{name} roll leg assumes a {}-sat CET fee but its \
             completed CET takes {} sats from the HP share; the \
             roll's HP payout input is not the output that CET \
             creates",
            roll.cet_fee_sats, cet.fee_sats
        )));
    }
    let cet_txid = cet_tx.compute_txid();
    if roll.cet_txid != cet_txid {
        return Err(TxError::InvalidTransaction(format!(
            "{name} roll leg does not spend its completed CET: \
             it spends the payouts of {}, but this leg's \
             completed CET is {cet_txid}; a roll against any \
             other transaction spends outputs the settlement \
             never creates",
            roll.cet_txid
        )));
    }
    Ok(())
}

/// Pre-broadcast gate for the whole WP6 pair, settlement and rolls
/// together: the completed CETs pass `verify_completed_cet_pair`,
/// each roll leg spends its own leg's completed CET
/// (`check_roll_spends_completed_cet`), and the rolls pass
/// `verify_signed_roll_pair` — so terms, attested step, CET fee,
/// settlement transaction, and roll cannot be cross-wired between
/// the SATUSD and SATEUR legs. Run before either CET is broadcast
/// (after broadcast, a roll against the wrong CET cannot be
/// repaired without both parties re-signing). Returns both
/// reopened terms, in the order the legs were handed in.
/// Broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_completed_cet_roll_pair(
    first_cet_tx: &Transaction,
    first_cet: &VaultCetPlan,
    first_roll_tx: &Transaction,
    first_roll: &VaultRollPlan,
    second_cet_tx: &Transaction,
    second_cet: &VaultCetPlan,
    second_roll_tx: &Transaction,
    second_roll: &VaultRollPlan,
) -> Result<(VaultTerms, VaultTerms), TxError> {
    verify_completed_cet_pair(first_cet_tx, first_cet, second_cet_tx, second_cet)?;
    check_roll_spends_completed_cet("first", first_cet_tx, first_cet, first_roll)?;
    check_roll_spends_completed_cet("second", second_cet_tx, second_cet, second_roll)?;
    verify_signed_roll_pair(first_roll_tx, first_roll, second_roll_tx, second_roll)
}

/// Which party is signing its own inputs of a roll. The user owns
/// input 0 (its CET payout); the HP owns input 1 (its CET payout)
/// and, in the top-up shape, input 2 (the top-up UTXO).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RollParty {
    User,
    Hp,
}

/// Verify one roll input witness: exactly one 64-byte
/// `SIGHASH_DEFAULT` Schnorr signature by the input owner's payout
/// key over the BIP-341 sighash with the re-derived prevouts.
fn verify_roll_input_witness(
    expected: &Transaction,
    prevouts: &[TxOut],
    i: usize,
    party_pubkey: &[u8; 33],
    witness: &bitcoin::Witness,
) -> Result<(), TxError> {
    if witness.len() != 1 || witness[0].len() != 64 {
        return Err(TxError::InvalidTransaction(format!(
            "roll input {i} witness is not exactly one 64-byte \
             SIGHASH_DEFAULT signature"
        )));
    }
    let sig_bytes: [u8; 64] = witness[0]
        .try_into()
        .expect("witness item length checked above");
    let sig = secp256k1::schnorr::Signature::from_byte_array(sig_bytes);
    let xonly: [u8; 32] = party_pubkey[1..]
        .try_into()
        .expect("33-byte key minus prefix");
    let internal = XOnlyPublicKey::from_byte_array(xonly)
        .map_err(|e| TxError::InvalidKeys(format!("party key is not x-only: {e}")))?;
    let output_key = taproot_output_key(&internal)?;
    let mut cache = SighashCache::new(expected);
    let sighash = cache
        .taproot_key_spend_signature_hash(i, &Prevouts::All(prevouts), TapSighashType::Default)
        .map_err(|e| TxError::InvalidTransaction(format!("roll sighash failed: {e}")))?;
    Secp256k1::new()
        .verify_schnorr(&sig, sighash.as_ref(), &output_key)
        .map_err(|e| {
            TxError::SigningFailed(format!(
                "received roll input {i} signature does not verify: {e}"
            ))
        })
}

/// Sign only `party`'s own inputs of a received roll — the real
/// two-party flow `sign_roll_tx` / `sign_roll_withdraw_tx` shortcut
/// by holding both secrets. The received transaction (unsigned, or
/// already carrying the counterparty's signatures) is re-derived
/// from the agreed terms and shape first: a redirected or shrunken
/// reopened output, a different CET's payouts, or an enlarged fee
/// is refused before anything is signed, exactly as
/// `verify_funding_psbt` gates the funding PSBT. The signer's
/// secret must be the terms' key for its claimed role; its own
/// inputs must arrive unsigned (a pre-filled witness on an own
/// input is refused, never signed over); a counterparty witness
/// already present must verify, so a party never adds its
/// signature next to a forged one and hands back something that
/// looks complete. Returns the transaction with this party's
/// inputs signed; the counterparty then does the same and
/// `verify_signed_roll` / `verify_signed_roll_withdraw` gate the
/// result before broadcast. Broadcasts nothing.
fn sign_roll_party_inputs(
    received: &Transaction,
    expected: &Transaction,
    prevouts: &[TxOut],
    owners: &[RollParty],
    party: RollParty,
    sk: &SecretKey,
    terms: &VaultTerms,
) -> Result<Transaction, TxError> {
    let secp = Secp256k1::new();
    let (role_name, role_pubkey) = match party {
        RollParty::User => ("user", terms.user_pubkey),
        RollParty::Hp => ("HP", terms.hp_pubkey),
    };
    if PublicKey::from_secret_key(&secp, sk).serialize() != role_pubkey {
        return Err(TxError::InvalidKeys(format!(
            "{role_name} secret does not match the {role_name} key in the terms"
        )));
    }
    let mut stripped = received.clone();
    for input in &mut stripped.input {
        input.witness = Default::default();
    }
    if stripped != *expected {
        return Err(TxError::InvalidTransaction(
            "received roll differs from the rebuilt roll for the agreed \
             terms, step, CET txid, fees, and reopened vault; refusing \
             to sign it"
                .to_string(),
        ));
    }
    for (i, owner) in owners.iter().enumerate() {
        let witness = &received.input[i].witness;
        if *owner == party {
            if !witness.is_empty() {
                return Err(TxError::InvalidTransaction(format!(
                    "roll input {i} is the {role_name}'s own input but \
                     already carries a witness; refusing to sign over it"
                )));
            }
        } else if !witness.is_empty() {
            let counterparty_pubkey = match owner {
                RollParty::User => terms.user_pubkey,
                RollParty::Hp => terms.hp_pubkey,
            };
            verify_roll_input_witness(expected, prevouts, i, &counterparty_pubkey, witness)?;
        }
    }
    let mut tx = received.clone();
    let payout_sk = payout_secret(sk)?;
    let keypair = Keypair::from_secret_key(&secp, &payout_sk);
    let mut cache = SighashCache::new(expected);
    for (i, owner) in owners.iter().enumerate() {
        if *owner != party {
            continue;
        }
        let sighash = cache
            .taproot_key_spend_signature_hash(i, &Prevouts::All(prevouts), TapSighashType::Default)
            .map_err(|e| TxError::InvalidTransaction(format!("roll sighash failed: {e}")))?;
        let sig = secp.sign_schnorr(sighash.as_ref(), &keypair);
        secp.verify_schnorr(&sig, sighash.as_ref(), &keypair.x_only_public_key().0)
            .map_err(|e| {
                TxError::SigningFailed(format!("roll input {i} signature does not verify: {e}"))
            })?;
        tx.input[i].witness = bitcoin::Witness::from_slice(&[sig.to_byte_array()]);
    }
    Ok(tx)
}

/// Sign one party's own inputs of the top-up roll (see
/// `sign_roll_party_inputs`): the user signs input 0, the HP signs
/// inputs 1 and 2, in either order, each holding only its own
/// secret.
#[allow(clippy::too_many_arguments)]
pub fn sign_roll_as_party(
    received: &Transaction,
    party: RollParty,
    sk: &SecretKey,
    terms: &VaultTerms,
    step: u32,
    cet_txid: bitcoin::Txid,
    cet_fee_sats: u64,
    topup: &FundingInput,
    reopened_created_at: u64,
    roll_fee_sats: u64,
) -> Result<(Transaction, VaultTerms), TxError> {
    let (expected, reopened, prevouts) = roll_tx(
        terms,
        step,
        cet_txid,
        cet_fee_sats,
        topup,
        reopened_created_at,
        roll_fee_sats,
    )?;
    let tx = sign_roll_party_inputs(
        received,
        &expected,
        &prevouts,
        &[RollParty::User, RollParty::Hp, RollParty::Hp],
        party,
        sk,
        terms,
    )?;
    Ok((tx, reopened))
}

/// Sign one party's own input of the withdrawal-shape roll (see
/// `sign_roll_party_inputs`): the user signs input 0, the HP signs
/// input 1, in either order, each holding only its own secret.
#[allow(clippy::too_many_arguments)]
pub fn sign_roll_withdraw_as_party(
    received: &Transaction,
    party: RollParty,
    sk: &SecretKey,
    terms: &VaultTerms,
    step: u32,
    cet_txid: bitcoin::Txid,
    cet_fee_sats: u64,
    reopened_created_at: u64,
    roll_fee_sats: u64,
) -> Result<(Transaction, VaultTerms), TxError> {
    let (expected, reopened, prevouts) = roll_withdraw_tx(
        terms,
        step,
        cet_txid,
        cet_fee_sats,
        reopened_created_at,
        roll_fee_sats,
    )?;
    let tx = sign_roll_party_inputs(
        received,
        &expected,
        &prevouts,
        &[RollParty::User, RollParty::Hp],
        party,
        sk,
        terms,
    )?;
    Ok((tx, reopened))
}

/// One party's public MuSig2 nonces for the whole vault setup: one
/// per CET step (303, in step order) plus one for the refund. This
/// is the round-1 message each party sends the other; it carries no
/// secret material. 66 bytes each (the two compressed nonce points).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VaultPubNonces {
    pub cet: Vec<[u8; 66]>,
    pub refund: [u8; 66],
}

/// One party's partial signatures for the whole vault setup: one
/// adaptor partial per CET step (303, in step order) plus one plain
/// partial for the refund. The round-2 message; 32 bytes each.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VaultPartialSignatures {
    pub cet: Vec<[u8; 32]>,
    pub refund: [u8; 32],
}

/// The rebuilt signing inputs for the CET grid: payout row,
/// transaction, BIP-341 sighash, oracle outcome point, and the
/// effective fee, per step. Shared by the
/// per-party session and the secret-free aggregation so both sides
/// sign and check exactly the same bytes.
#[allow(clippy::type_complexity)]
fn cet_signing_inputs(
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    cet_locktime: u32,
) -> Result<Vec<(CetPayout, Transaction, [u8; 32], [u8; 33], u64)>, TxError> {
    let mut inputs = Vec::with_capacity(crate::cet::CET_COUNT);
    for payout in crate::cet::all_cets(terms) {
        let adaptor_point = oracle_outcome_adaptor_point(
            oracle_pk,
            oracle_nonce_pk,
            terms,
            &payout,
        )
        .ok_or_else(|| {
            TxError::InvalidKeys(format!("outcome point is infinity at step {}", payout.step))
        })?;
        let fee = cet_effective_fee_sats(&payout, fee_sats);
        let tx = cet_tx_with_locktime(
            funding_outpoint,
            funding_txout,
            &payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            fee,
            cet_locktime,
        )?;
        let sighash = cet_sighash(&tx, funding_txout)?;
        inputs.push((payout, tx, sighash, adaptor_point, fee));
    }
    Ok(inputs)
}

/// Parse and sanity-check a received set of public nonces: exactly
/// the 303 CET steps, every nonce a valid pair of points, and no
/// nonce repeated inside the set (a repeated public nonce across
/// two messages is the classic MuSig2 key-leak shape; refuse to
/// sign or aggregate next to it rather than help complete it).
fn parse_pubnonces(
    nonces: &VaultPubNonces,
    whose: &str,
) -> Result<(Vec<PubNonce>, PubNonce), TxError> {
    if nonces.cet.len() != crate::cet::CET_COUNT {
        return Err(TxError::InvalidTransaction(format!(
            "{whose} public nonces hold {} CET nonces, the grid needs {}",
            nonces.cet.len(),
            crate::cet::CET_COUNT
        )));
    }
    let mut seen = std::collections::HashSet::new();
    let mut cet = Vec::with_capacity(nonces.cet.len());
    for (step, bytes) in nonces.cet.iter().enumerate() {
        if !seen.insert(*bytes) {
            return Err(TxError::InvalidKeys(format!(
                "{whose} public nonce at step {step} repeats an earlier nonce"
            )));
        }
        cet.push(PubNonce::from_bytes(bytes).map_err(|e| {
            TxError::InvalidKeys(format!(
                "{whose} public nonce at step {step} is invalid: {e}"
            ))
        })?);
    }
    if !seen.insert(nonces.refund) {
        return Err(TxError::InvalidKeys(format!(
            "{whose} refund public nonce repeats a CET nonce"
        )));
    }
    let refund = PubNonce::from_bytes(&nonces.refund).map_err(|e| {
        TxError::InvalidKeys(format!("{whose} refund public nonce is invalid: {e}"))
    })?;
    Ok((cet, refund))
}

/// One party's half of the vault-setup co-signing: the real
/// two-party flow `presign_all_cets` + `sign_refund_tx` shortcut by
/// holding both party secrets in one process. In the real setup
/// neither side ever holds the other's secret, so until now the
/// setup exchange had no code path at all -- only the receiving
/// gates (`verify_presigned_cets`, `verify_signed_refund`) assumed
/// a set signed somehow.
///
/// Flow: each party calls `begin_vault_signing` with only its own
/// secret and sends the returned `VaultPubNonces` to the other;
/// each then calls `sign` with the counterparty's public nonces
/// and sends back its `VaultPartialSignatures`; either side (or a
/// third party) calls `aggregate_vault_signatures` with both
/// public-nonce sets and both partial sets to obtain the
/// pre-signed CET grid and the co-signed refund, already passed
/// through the secret-free receiving gates.
///
/// The session is bound at creation to the agreed terms, oracle
/// announcement, funding outpoint/output, CET fee, and refund
/// locktime/fee shares: `sign` re-derives every sighash and outcome
/// point from those, so a counterparty cannot get this party to
/// partial-sign a different split, fee, or refund by handing it
/// different bytes -- the only counterparty input is public
/// nonces, and a copied or repeated nonce is refused. `sign`
/// consumes the session, so its secret nonces can never sign
/// twice. The seed must still be fresh secret randomness per
/// vault/session (as in `presign_all_cets`): restarting a session
/// with the same seed against a different counterparty nonce set
/// would reuse secret nonces across different aggregate nonces.
pub struct VaultSigningSession {
    party: RollParty,
    sk: SecretKey,
    terms: VaultTerms,
    oracle_pk: PublicKey,
    oracle_nonce_pk: PublicKey,
    funding_outpoint: OutPoint,
    funding_txout: TxOut,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    cet_locktime: u32,
    cet_secnonces: Vec<SecNonce>,
    refund_secnonce: SecNonce,
    own_pubnonces: VaultPubNonces,
}

/// Begin one party's vault-setup signing session (see
/// `VaultSigningSession`). Returns the session and the public
/// nonces to send to the counterparty. The secret must be the
/// terms' key for the claimed role, the funding output must be
/// this vault's own class-total Taproot output, the oracle
/// announcement keys must pass the same parity guard as
/// pre-signing, and the refund parameters must build a valid
/// refund -- all checked before any nonce is generated, so a
/// session that exists is bound to an agreed, signable setup.
#[allow(clippy::too_many_arguments)]
pub fn begin_vault_signing(
    party: RollParty,
    sk: &SecretKey,
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    seed: [u8; 32],
) -> Result<(VaultSigningSession, VaultPubNonces), TxError> {
    begin_vault_signing_with_locktime(
        party,
        sk,
        terms,
        oracle_pk,
        oracle_nonce_pk,
        funding_outpoint,
        funding_txout,
        fee_sats,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
        seed,
        0,
    )
}

#[allow(clippy::too_many_arguments)]
fn begin_vault_signing_with_locktime(
    party: RollParty,
    sk: &SecretKey,
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    seed: [u8; 32],
    cet_locktime: u32,
) -> Result<(VaultSigningSession, VaultPubNonces), TxError> {
    check_oracle_announcement_keys(oracle_pk, oracle_nonce_pk)?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    // The refund must be buildable under the agreed parameters
    // before nonces exist for it.
    refund_tx(
        terms,
        funding_outpoint,
        funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    let secp = Secp256k1::new();
    let (role_name, role_pubkey) = match party {
        RollParty::User => ("user", terms.user_pubkey),
        RollParty::Hp => ("HP", terms.hp_pubkey),
    };
    let own_pk = PublicKey::from_secret_key(&secp, sk);
    if own_pk.serialize() != role_pubkey {
        return Err(TxError::InvalidKeys(format!(
            "{role_name} secret does not match the {role_name} key in the terms"
        )));
    }
    let derive_seed = |domain: &[u8], step: u32| -> [u8; 32] {
        let mut hasher = Sha256::new();
        hasher.update(domain);
        hasher.update(seed);
        hasher.update(terms.vault_id);
        hasher.update(step.to_be_bytes());
        hasher.finalize().into()
    };
    let mut cet_secnonces = Vec::with_capacity(crate::cet::CET_COUNT);
    let mut cet_pubnonces = Vec::with_capacity(crate::cet::CET_COUNT);
    for payout in crate::cet::all_cets(terms) {
        let secnonce =
            SecNonce::build_with_pubkey(derive_seed(b"sfd-cet-nonce-seed-v1", payout.step), own_pk)
                .build();
        cet_pubnonces.push(secnonce.public_nonce().serialize());
        cet_secnonces.push(secnonce);
    }
    let refund_secnonce =
        SecNonce::build_with_pubkey(derive_seed(b"sfd-refund-nonce-seed-v1", 0), own_pk).build();
    let own_pubnonces = VaultPubNonces {
        cet: cet_pubnonces,
        refund: refund_secnonce.public_nonce().serialize(),
    };
    let session = VaultSigningSession {
        party,
        sk: *sk,
        terms: terms.clone(),
        oracle_pk: *oracle_pk,
        oracle_nonce_pk: *oracle_nonce_pk,
        funding_outpoint,
        funding_txout: funding_txout.clone(),
        fee_sats,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
        cet_locktime,
        cet_secnonces,
        refund_secnonce,
        own_pubnonces: own_pubnonces.clone(),
    };
    Ok((session, own_pubnonces))
}

impl VaultSigningSession {
    /// This party's public nonces, as sent to the counterparty.
    pub fn pubnonces(&self) -> VaultPubNonces {
        self.own_pubnonces.clone()
    }

    /// Produce this party's partial signatures against the
    /// counterparty's public nonces, consuming the session (its
    /// secret nonces sign exactly once). Every sighash and oracle
    /// outcome point is re-derived from the terms the session was
    /// bound to at creation; the counterparty's nonces must be
    /// the full 303-step set, valid, unrepeated, and not a copy
    /// of this party's own. Each partial is verified before it is
    /// returned, so a bad partial fails here, named by step.
    pub fn sign(self, counterparty: &VaultPubNonces) -> Result<VaultPartialSignatures, TxError> {
        let (counter_cet, counter_refund) = parse_pubnonces(counterparty, "counterparty")?;
        let own_set: std::collections::HashSet<[u8; 66]> = self
            .own_pubnonces
            .cet
            .iter()
            .copied()
            .chain([self.own_pubnonces.refund])
            .collect();
        for (step, bytes) in counterparty.cet.iter().enumerate() {
            if own_set.contains(bytes) {
                return Err(TxError::InvalidKeys(format!(
                    "counterparty public nonce at step {step} copies this party's own nonce"
                )));
            }
        }
        if own_set.contains(&counterparty.refund) {
            return Err(TxError::InvalidKeys(
                "counterparty refund public nonce copies this party's own nonce".to_string(),
            ));
        }
        let (user_pk, hp_pk) = terms_party_keys(&self.terms)?;
        let own_pk = match self.party {
            RollParty::User => user_pk,
            RollParty::Hp => hp_pk,
        };
        let ctx = tweaked_key_agg_context(&user_pk, &hp_pk)?;
        let scalar: Scalar = self.sk.into();
        let inputs = cet_signing_inputs(
            &self.terms,
            &self.oracle_pk,
            &self.oracle_nonce_pk,
            self.funding_outpoint,
            &self.funding_txout,
            self.fee_sats,
            self.cet_locktime,
        )?;
        let mut cet_partials = Vec::with_capacity(inputs.len());
        for ((payout, _tx, sighash, adaptor_point_bytes, _fee), (secnonce, counter_nonce)) in inputs
            .into_iter()
            .zip(self.cet_secnonces.into_iter().zip(counter_cet.iter()))
        {
            let own_nonce = secnonce.public_nonce();
            let aggnonce = AggNonce::sum([&own_nonce, counter_nonce]);
            let adaptor_pk = PublicKey::from_slice(&adaptor_point_bytes).map_err(|e| {
                TxError::InvalidKeys(format!("bad adaptor point at step {}: {e}", payout.step))
            })?;
            let adaptor_point: Point = adaptor_pk.into();
            let partial: PartialSignature =
                sign_partial_adaptor(&ctx, scalar, secnonce, &aggnonce, adaptor_point, sighash)
                    .map_err(|e| {
                        TxError::SigningFailed(format!(
                            "partial signing failed at step {}: {e:?}",
                            payout.step
                        ))
                    })?;
            verify_partial_adaptor(
                &ctx,
                partial,
                &aggnonce,
                adaptor_point,
                own_pk,
                &own_nonce,
                sighash,
            )
            .map_err(|e| {
                TxError::SigningFailed(format!(
                    "own partial rejected at step {}: {e:?}",
                    payout.step
                ))
            })?;
            cet_partials.push(partial.serialize());
        }
        let refund = refund_tx(
            &self.terms,
            self.funding_outpoint,
            &self.funding_txout,
            self.refund_locktime,
            self.user_fee_sats,
            self.hp_fee_sats,
        )?;
        let refund_sighash = cet_sighash(&refund, &self.funding_txout)?;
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
        Ok(VaultPartialSignatures {
            cet: cet_partials,
            refund: refund_partial.serialize(),
        })
    }
}

/// Aggregate both parties' partial signatures into the pre-signed
/// CET grid and the co-signed refund -- with no secrets at all, so
/// either party (or a coordinator holding neither key) can run it.
/// Every partial is verified against its party's key and public
/// nonce before aggregation, so a forged or misattributed partial
/// is refused by party and step instead of surfacing as a bad
/// aggregate; the two nonce sets must be complete, unrepeated, and
/// disjoint. The result is passed through `verify_presigned_cets`
/// and `verify_signed_refund` before it is returned: what comes
/// back is exactly the set the receiving gates accept, ready to
/// hold before the funding transaction is broadcast.
#[allow(clippy::too_many_arguments)]
pub fn aggregate_vault_signatures(
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    user_pubnonces: &VaultPubNonces,
    hp_pubnonces: &VaultPubNonces,
    user_partials: &VaultPartialSignatures,
    hp_partials: &VaultPartialSignatures,
) -> Result<(Vec<PresignedCet>, Transaction, LiftedSignature), TxError> {
    aggregate_vault_signatures_with_locktime(
        terms,
        oracle_pk,
        oracle_nonce_pk,
        funding_outpoint,
        funding_txout,
        fee_sats,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
        user_pubnonces,
        hp_pubnonces,
        user_partials,
        hp_partials,
        0,
    )
}

#[allow(clippy::too_many_arguments)]
fn aggregate_vault_signatures_with_locktime(
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    user_pubnonces: &VaultPubNonces,
    hp_pubnonces: &VaultPubNonces,
    user_partials: &VaultPartialSignatures,
    hp_partials: &VaultPartialSignatures,
    cet_locktime: u32,
) -> Result<(Vec<PresignedCet>, Transaction, LiftedSignature), TxError> {
    check_oracle_announcement_keys(oracle_pk, oracle_nonce_pk)?;
    check_funding_txout_is_vaults(terms, funding_txout)?;
    let (user_cet_nonces, user_refund_nonce) = parse_pubnonces(user_pubnonces, "user")?;
    let (hp_cet_nonces, hp_refund_nonce) = parse_pubnonces(hp_pubnonces, "HP")?;
    let user_set: std::collections::HashSet<[u8; 66]> = user_pubnonces
        .cet
        .iter()
        .copied()
        .chain([user_pubnonces.refund])
        .collect();
    for bytes in hp_pubnonces.cet.iter().chain([&hp_pubnonces.refund]) {
        if user_set.contains(bytes) {
            return Err(TxError::InvalidKeys(
                "HP public nonce copies a user public nonce".to_string(),
            ));
        }
    }
    for (whose, partials) in [("user", user_partials), ("HP", hp_partials)] {
        if partials.cet.len() != crate::cet::CET_COUNT {
            return Err(TxError::InvalidTransaction(format!(
                "{whose} partial signatures hold {} CET partials, the grid needs {}",
                partials.cet.len(),
                crate::cet::CET_COUNT
            )));
        }
    }
    let parse_partial =
        |bytes: &[u8; 32], whose: &str, what: &str| -> Result<PartialSignature, TxError> {
            MaybeScalar::from_slice(bytes).map_err(|e| {
                TxError::InvalidKeys(format!("{whose} {what} partial signature is invalid: {e}"))
            })
        };
    let (user_pk, hp_pk) = terms_party_keys(terms)?;
    let ctx = tweaked_key_agg_context(&user_pk, &hp_pk)?;
    let inputs = cet_signing_inputs(
        terms,
        oracle_pk,
        oracle_nonce_pk,
        funding_outpoint,
        funding_txout,
        fee_sats,
        cet_locktime,
    )?;
    let mut presigned = Vec::with_capacity(inputs.len());
    for (i, (payout, tx, sighash, adaptor_point_bytes, fee)) in inputs.into_iter().enumerate() {
        let aggnonce = AggNonce::sum([&user_cet_nonces[i], &hp_cet_nonces[i]]);
        let adaptor_pk = PublicKey::from_slice(&adaptor_point_bytes).map_err(|e| {
            TxError::InvalidKeys(format!("bad adaptor point at step {}: {e}", payout.step))
        })?;
        let adaptor_point: Point = adaptor_pk.into();
        let mut partials = Vec::with_capacity(2);
        for (whose, pk, nonce, bytes) in [
            ("user", user_pk, &user_cet_nonces[i], &user_partials.cet[i]),
            ("HP", hp_pk, &hp_cet_nonces[i], &hp_partials.cet[i]),
        ] {
            let partial = parse_partial(bytes, whose, &format!("step {}", payout.step))?;
            verify_partial_adaptor(&ctx, partial, &aggnonce, adaptor_point, pk, nonce, sighash)
                .map_err(|e| {
                    TxError::SigningFailed(format!(
                        "{whose} partial rejected at step {}: {e:?}",
                        payout.step
                    ))
                })?;
            partials.push(partial);
        }
        let adaptor_sig =
            aggregate_adaptor_partials(&ctx, &aggnonce, adaptor_point, partials, sighash).map_err(
                |e| {
                    TxError::SigningFailed(format!(
                        "aggregation failed at step {}: {e:?}",
                        payout.step
                    ))
                },
            )?;
        presigned.push(PresignedCet {
            payout,
            tx,
            adaptor_sig,
            adaptor_point: adaptor_point_bytes,
            fee_sats: fee,
        });
    }
    let refund = refund_tx(
        terms,
        funding_outpoint,
        funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    let refund_sighash = cet_sighash(&refund, funding_txout)?;
    let refund_aggnonce = AggNonce::sum([&user_refund_nonce, &hp_refund_nonce]);
    let mut refund_partials = Vec::with_capacity(2);
    for (whose, pk, nonce, bytes) in [
        ("user", user_pk, &user_refund_nonce, &user_partials.refund),
        ("HP", hp_pk, &hp_refund_nonce, &hp_partials.refund),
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
    verify_presigned_cets_with_locktime(
        &presigned,
        oracle_pk,
        oracle_nonce_pk,
        terms,
        funding_outpoint,
        funding_txout,
        fee_sats,
        cet_locktime,
    )?;
    verify_signed_refund(
        &refund,
        &refund_sig,
        terms,
        funding_outpoint,
        funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    Ok((presigned, refund, refund_sig))
}

/// Wire/storage encoding for the vault-setup exchange, 2026-12-13:
/// until now `VaultPubNonces`, `VaultPartialSignatures`, and the
/// aggregated pre-signed set existed only as in-process values, so
/// the two-party flow could not actually cross between machines,
/// and the pre-signed CET grid could not be persisted before the
/// funding broadcast — a process restart after funding would lose
/// every CET and leave only the refund timelock. This is the same
/// shape the DLC specification's contract messages use (the
/// accept/sign messages carry one adaptor signature per CET plus
/// the refund signature, the receiver rebuilds the transaction set
/// from the agreed terms, and funding must not broadcast before a
/// valid sign message is held), adapted to this prototype's
/// MuSig2/Schnorr adaptor signatures; it is not wire-compatible
/// with the ECDSA-based DLC specification.
///
/// Format (all integers big-endian, exact length, no optional or
/// trailing fields): magic `SFD1`, one kind byte (1 = public
/// nonces, 2 = partial signatures, 3 = pre-signed setup), then a
/// header binding the bytes to one vault (and, for kinds 1-2, one
/// party role), then fixed-size records in grid order. Decoding
/// is fail-closed: wrong magic/kind, another vault's id, the other
/// party's role byte, a truncated or over-long buffer, an invalid
/// or repeated public nonce, and an out-of-range partial scalar
/// are all refused by name. Kind 3 stores only what cannot be
/// re-derived — the 303 adaptor signatures (65 bytes each) and the
/// refund signature (64 bytes) — plus the public parameters needed
/// to rebuild (oracle announcement keys, funding outpoint, CET fee,
/// refund locktime and fee shares); payouts, transactions, and
/// adaptor points are rebuilt from the terms, and the decoded set
/// is returned only after `verify_presigned_cets` and
/// `verify_signed_refund` accept it, so a corrupted or swapped
/// stored signature is refused at load, not at settlement. The
/// encoding carries no secret material.
const SETUP_MAGIC: &[u8; 4] = b"SFD1";
const SETUP_KIND_PUBNONCES: u8 = 1;
const SETUP_KIND_PARTIALS: u8 = 2;
const SETUP_KIND_PRESIGNED: u8 = 3;
// Phase 2 oracle-set kinds, under the same SFD1 magic: the kind
// byte already discriminates every message shape, so a new magic
// would add a second family for decoders to confuse. Phase 1
// decoders refuse kinds 4-6 (kind and exact-length checks) and
// the oracle-set decoders refuse kinds 1-3 the same way.
const SETUP_KIND_ORACLE_SET_PUBNONCES: u8 = 4;
const SETUP_KIND_ORACLE_SET_PARTIALS: u8 = 5;
const SETUP_KIND_ORACLE_SET_PRESIGNED: u8 = 6;

pub(crate) fn party_tag(party: RollParty) -> u8 {
    match party {
        RollParty::User => 0,
        RollParty::Hp => 1,
    }
}

pub(crate) fn party_name(party: RollParty) -> &'static str {
    match party {
        RollParty::User => "user",
        RollParty::Hp => "HP",
    }
}

/// The shared header of a kind-1/2 setup message: magic, kind,
/// vault id, party role. 38 bytes.
fn setup_party_header(kind: u8, party: RollParty, terms: &VaultTerms) -> Vec<u8> {
    let mut out = Vec::with_capacity(38);
    out.extend_from_slice(SETUP_MAGIC);
    out.push(kind);
    out.extend_from_slice(&terms.vault_id);
    out.push(party_tag(party));
    out
}

fn check_setup_party_header(
    bytes: &[u8],
    kind: u8,
    what: &str,
    party: RollParty,
    terms: &VaultTerms,
    expected_len: usize,
) -> Result<(), TxError> {
    check_terms_valid(terms)?;
    if bytes.len() != expected_len {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message is {} bytes, the exact encoding is {expected_len}",
            bytes.len()
        )));
    }
    if &bytes[..4] != SETUP_MAGIC {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message does not start with the SFD1 magic"
        )));
    }
    if bytes[4] != kind {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message carries kind byte {}, expected {kind}",
            bytes[4]
        )));
    }
    if bytes[5..37] != terms.vault_id {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message is bound to a different vault id"
        )));
    }
    if bytes[37] != party_tag(party) {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message is bound to the other party's role, not the {}",
            party_name(party)
        )));
    }
    Ok(())
}

/// Encode one party's public nonces (the round-1 setup message)
/// for transport or storage, bound to this vault and party role.
/// Refuses a nonce set `sign`/`aggregate_vault_signatures` would
/// refuse (wrong count, invalid or repeated nonce) rather than
/// encoding garbage for the counterparty to reject.
pub fn encode_vault_pubnonces(
    party: RollParty,
    terms: &VaultTerms,
    nonces: &VaultPubNonces,
) -> Result<Vec<u8>, TxError> {
    check_terms_valid(terms)?;
    parse_pubnonces(nonces, party_name(party))?;
    let mut out = setup_party_header(SETUP_KIND_PUBNONCES, party, terms);
    for nonce in nonces.cet.iter().chain([&nonces.refund]) {
        out.extend_from_slice(nonce);
    }
    Ok(out)
}

/// Decode a received round-1 message. The caller states which
/// vault and which party it expects; bytes bound to another vault
/// or role, or carrying an invalid/repeated nonce, are refused
/// before they can reach `VaultSigningSession::sign`.
pub fn decode_vault_pubnonces(
    bytes: &[u8],
    party: RollParty,
    terms: &VaultTerms,
) -> Result<VaultPubNonces, TxError> {
    let expected_len = 38 + (crate::cet::CET_COUNT + 1) * 66;
    check_setup_party_header(
        bytes,
        SETUP_KIND_PUBNONCES,
        "public-nonce",
        party,
        terms,
        expected_len,
    )?;
    let mut cet = Vec::with_capacity(crate::cet::CET_COUNT);
    for i in 0..crate::cet::CET_COUNT {
        let start = 38 + i * 66;
        cet.push(
            bytes[start..start + 66]
                .try_into()
                .expect("66-byte nonce slice"),
        );
    }
    let refund_start = 38 + crate::cet::CET_COUNT * 66;
    let nonces = VaultPubNonces {
        cet,
        refund: bytes[refund_start..refund_start + 66]
            .try_into()
            .expect("66-byte nonce slice"),
    };
    parse_pubnonces(&nonces, party_name(party))?;
    Ok(nonces)
}

fn check_partial_scalars(
    party: RollParty,
    partials: &VaultPartialSignatures,
) -> Result<(), TxError> {
    if partials.cet.len() != crate::cet::CET_COUNT {
        return Err(TxError::InvalidTransaction(format!(
            "{} partial signatures hold {} CET partials, the grid needs {}",
            party_name(party),
            partials.cet.len(),
            crate::cet::CET_COUNT
        )));
    }
    for (i, bytes) in partials.cet.iter().chain([&partials.refund]).enumerate() {
        MaybeScalar::from_slice(bytes).map_err(|e| {
            let what = if i < crate::cet::CET_COUNT {
                format!("step {i}")
            } else {
                "refund".to_string()
            };
            TxError::InvalidKeys(format!(
                "{} {what} partial signature is invalid: {e}",
                party_name(party)
            ))
        })?;
    }
    Ok(())
}

/// Encode one party's partial signatures (the round-2 setup
/// message), bound to this vault and party role.
pub fn encode_vault_partial_signatures(
    party: RollParty,
    terms: &VaultTerms,
    partials: &VaultPartialSignatures,
) -> Result<Vec<u8>, TxError> {
    check_terms_valid(terms)?;
    check_partial_scalars(party, partials)?;
    let mut out = setup_party_header(SETUP_KIND_PARTIALS, party, terms);
    for partial in partials.cet.iter().chain([&partials.refund]) {
        out.extend_from_slice(partial);
    }
    Ok(out)
}

/// Decode a received round-2 message, with the same binding and
/// fail-closed checks as `decode_vault_pubnonces`. A decoded
/// partial is only a well-formed scalar; that it is this party's
/// signature over the agreed CETs is still proven by
/// `aggregate_vault_signatures` before anything is accepted.
pub fn decode_vault_partial_signatures(
    bytes: &[u8],
    party: RollParty,
    terms: &VaultTerms,
) -> Result<VaultPartialSignatures, TxError> {
    let expected_len = 38 + (crate::cet::CET_COUNT + 1) * 32;
    check_setup_party_header(
        bytes,
        SETUP_KIND_PARTIALS,
        "partial-signature",
        party,
        terms,
        expected_len,
    )?;
    let mut cet = Vec::with_capacity(crate::cet::CET_COUNT);
    for i in 0..crate::cet::CET_COUNT {
        let start = 38 + i * 32;
        cet.push(
            bytes[start..start + 32]
                .try_into()
                .expect("32-byte partial slice"),
        );
    }
    let refund_start = 38 + crate::cet::CET_COUNT * 32;
    let partials = VaultPartialSignatures {
        cet,
        refund: bytes[refund_start..refund_start + 32]
            .try_into()
            .expect("32-byte partial slice"),
    };
    check_partial_scalars(party, &partials)?;
    Ok(partials)
}

/// A decoded pre-signed setup (kind 3): the verified CET grid and
/// co-signed refund, plus the public parameters they were rebuilt
/// from, ready for `complete_cet` / `complete_signed_refund` at
/// settlement.
#[derive(Debug, Clone)]
pub struct PresignedSetup {
    pub presigned: Vec<PresignedCet>,
    pub refund: Transaction,
    pub refund_sig: LiftedSignature,
    pub oracle_pk: PublicKey,
    pub oracle_nonce_pk: PublicKey,
    pub funding_outpoint: OutPoint,
    pub fee_sats: u64,
    pub refund_locktime: u32,
    pub user_fee_sats: u64,
    pub hp_fee_sats: u64,
}

/// Encode the aggregated pre-signed setup for storage (or for
/// handing the whole set to the counterparty) before the funding
/// transaction is broadcast. The set is verified first: an
/// unverified grid or refund signature is refused rather than
/// persisted as if it were the agreed exit.
#[allow(clippy::too_many_arguments)]
pub fn encode_presigned_setup(
    terms: &VaultTerms,
    oracle_pk: &PublicKey,
    oracle_nonce_pk: &PublicKey,
    funding_outpoint: OutPoint,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    presigned: &[PresignedCet],
    refund_sig: &LiftedSignature,
) -> Result<Vec<u8>, TxError> {
    let funding_txout = expected_funding_txout(terms)?;
    verify_presigned_cets(
        presigned,
        oracle_pk,
        oracle_nonce_pk,
        terms,
        funding_outpoint,
        &funding_txout,
        fee_sats,
    )?;
    let refund = refund_tx(
        terms,
        funding_outpoint,
        &funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    verify_signed_refund(
        &refund,
        refund_sig,
        terms,
        funding_outpoint,
        &funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    let mut out = Vec::new();
    out.extend_from_slice(SETUP_MAGIC);
    out.push(SETUP_KIND_PRESIGNED);
    out.extend_from_slice(&terms.vault_id);
    out.extend_from_slice(&oracle_pk.serialize());
    out.extend_from_slice(&oracle_nonce_pk.serialize());
    out.extend_from_slice(&funding_outpoint.txid.to_byte_array());
    out.extend_from_slice(&funding_outpoint.vout.to_be_bytes());
    out.extend_from_slice(&fee_sats.to_be_bytes());
    out.extend_from_slice(&refund_locktime.to_be_bytes());
    out.extend_from_slice(&user_fee_sats.to_be_bytes());
    out.extend_from_slice(&hp_fee_sats.to_be_bytes());
    for cet in presigned {
        out.extend_from_slice(&cet.adaptor_sig.to_bytes());
    }
    out.extend_from_slice(&refund_sig.to_bytes());
    Ok(out)
}

/// Decode a stored pre-signed setup for this vault. Everything
/// re-derivable is rebuilt from the terms and the header
/// parameters, and the result is returned only after the
/// secret-free receiving gates accept the whole grid and the
/// refund: a swapped, corrupted, or foreign signature, a tampered
/// fee/locktime/outpoint/oracle key in the header, and a truncated
/// or over-long buffer are all refused here, while the funding
/// transaction can still be withheld — not at settlement, when
/// the CET is the only exit.
pub fn decode_presigned_setup(bytes: &[u8], terms: &VaultTerms) -> Result<PresignedSetup, TxError> {
    // Header: magic 4 + kind 1 + vault id 32 + oracle keys 33+33
    // + funding txid 32 + vout 4 + fee 8 + locktime 4 + fees 8+8.
    const HEADER_LEN: usize = 4 + 1 + 32 + 33 + 33 + 32 + 4 + 8 + 4 + 8 + 8;
    let expected_len = HEADER_LEN + crate::cet::CET_COUNT * 65 + 64;
    if bytes.len() != expected_len {
        return Err(TxError::InvalidTransaction(format!(
            "pre-signed setup is {} bytes, the exact encoding is {expected_len}",
            bytes.len()
        )));
    }
    if &bytes[..4] != SETUP_MAGIC {
        return Err(TxError::InvalidTransaction(
            "pre-signed setup does not start with the SFD1 magic".to_string(),
        ));
    }
    if bytes[4] != SETUP_KIND_PRESIGNED {
        return Err(TxError::InvalidTransaction(format!(
            "pre-signed setup carries kind byte {}, expected {SETUP_KIND_PRESIGNED}",
            bytes[4]
        )));
    }
    if bytes[5..37] != terms.vault_id {
        return Err(TxError::InvalidTransaction(
            "pre-signed setup is bound to a different vault id".to_string(),
        ));
    }
    let oracle_pk = PublicKey::from_slice(&bytes[37..70]).map_err(|e| {
        TxError::InvalidKeys(format!("stored oracle key is not a curve point: {e}"))
    })?;
    let oracle_nonce_pk = PublicKey::from_slice(&bytes[70..103]).map_err(|e| {
        TxError::InvalidKeys(format!("stored oracle nonce key is not a curve point: {e}"))
    })?;
    check_oracle_announcement_keys(&oracle_pk, &oracle_nonce_pk)?;
    let txid_bytes: [u8; 32] = bytes[103..135].try_into().expect("32-byte txid slice");
    let funding_outpoint = OutPoint {
        txid: bitcoin::Txid::from_byte_array(txid_bytes),
        vout: u32::from_be_bytes(bytes[135..139].try_into().expect("4-byte vout slice")),
    };
    let fee_sats = u64::from_be_bytes(bytes[139..147].try_into().expect("8-byte fee slice"));
    let refund_locktime =
        u32::from_be_bytes(bytes[147..151].try_into().expect("4-byte locktime slice"));
    let user_fee_sats = u64::from_be_bytes(bytes[151..159].try_into().expect("8-byte fee slice"));
    let hp_fee_sats = u64::from_be_bytes(bytes[159..167].try_into().expect("8-byte fee slice"));
    debug_assert_eq!(HEADER_LEN, 167);

    let funding_txout = expected_funding_txout(terms)?;
    let inputs = cet_signing_inputs(
        terms,
        &oracle_pk,
        &oracle_nonce_pk,
        funding_outpoint,
        &funding_txout,
        fee_sats,
        0,
    )?;
    let mut presigned = Vec::with_capacity(inputs.len());
    for (i, (payout, tx, _sighash, adaptor_point, fee)) in inputs.into_iter().enumerate() {
        let start = HEADER_LEN + i * 65;
        let adaptor_sig = AdaptorSignature::from_bytes(&bytes[start..start + 65]).map_err(|e| {
            TxError::InvalidKeys(format!(
                "stored adaptor signature at step {} is malformed: {e:?}",
                payout.step
            ))
        })?;
        presigned.push(PresignedCet {
            payout,
            tx,
            adaptor_sig,
            adaptor_point,
            fee_sats: fee,
        });
    }
    let refund_sig_start = HEADER_LEN + crate::cet::CET_COUNT * 65;
    let refund_sig = LiftedSignature::from_bytes(&bytes[refund_sig_start..]).map_err(|e| {
        TxError::InvalidKeys(format!("stored refund signature is malformed: {e:?}"))
    })?;
    let refund = refund_tx(
        terms,
        funding_outpoint,
        &funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    verify_presigned_cets(
        &presigned,
        &oracle_pk,
        &oracle_nonce_pk,
        terms,
        funding_outpoint,
        &funding_txout,
        fee_sats,
    )?;
    verify_signed_refund(
        &refund,
        &refund_sig,
        terms,
        funding_outpoint,
        &funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    Ok(PresignedSetup {
        presigned,
        refund,
        refund_sig,
        oracle_pk,
        oracle_nonce_pk,
        funding_outpoint,
        fee_sats,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    })
}

/// One party's public MuSig2 nonces for the Phase 2 oracle-set
/// setup: one per CET step in EACH tier grid (303 normal + 303
/// stress, in grid order) plus one for the refund. The round-1
/// message of the oracle-set exchange; no secret material.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OracleSetPubNonces {
    pub normal: Vec<[u8; 66]>,
    pub stress: Vec<[u8; 66]>,
    pub refund: [u8; 66],
}

/// One party's partial signatures for the oracle-set setup: one
/// adaptor partial per CET step in each tier grid plus one plain
/// partial for the refund. The round-2 message; 32 bytes each.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OracleSetPartialSignatures {
    pub normal: Vec<[u8; 32]>,
    pub stress: Vec<[u8; 32]>,
    pub refund: [u8; 32],
}

/// Validate a received oracle-set public-nonce set as ONE set:
/// both grids complete, every nonce a valid pair of points, and
/// no nonce repeated anywhere across the two grids and the
/// refund. The cross-tier repeat is the new failure shape Phase 2
/// adds: a nonce repeated between the normal and stress grids is
/// the same MuSig2 key-leak shape as a repeat inside one grid,
/// because the two grids share vault, steps and CET transactions
/// and differ only in the adaptor point.
fn parse_oracle_set_pubnonces(nonces: &OracleSetPubNonces, whose: &str) -> Result<(), TxError> {
    let mut seen = std::collections::HashSet::new();
    for (tier, grid) in [("normal", &nonces.normal), ("stress", &nonces.stress)] {
        if grid.len() != crate::cet::CET_COUNT {
            return Err(TxError::InvalidTransaction(format!(
                "{whose} oracle-set public nonces hold {} {tier} CET nonces, \
                 the grid needs {}",
                grid.len(),
                crate::cet::CET_COUNT
            )));
        }
        for (step, bytes) in grid.iter().enumerate() {
            if !seen.insert(*bytes) {
                return Err(TxError::InvalidKeys(format!(
                    "{whose} oracle-set public nonce at {tier} step {step} \
                     repeats an earlier nonce (cross-tier repeats included)"
                )));
            }
            PubNonce::from_bytes(bytes).map_err(|e| {
                TxError::InvalidKeys(format!(
                    "{whose} oracle-set public nonce at {tier} step {step} \
                     is invalid: {e}"
                ))
            })?;
        }
    }
    if !seen.insert(nonces.refund) {
        return Err(TxError::InvalidKeys(format!(
            "{whose} oracle-set refund public nonce repeats a CET nonce"
        )));
    }
    PubNonce::from_bytes(&nonces.refund).map_err(|e| {
        TxError::InvalidKeys(format!(
            "{whose} oracle-set refund public nonce is invalid: {e}"
        ))
    })?;
    Ok(())
}

fn check_oracle_set_partial_scalars(
    whose: &str,
    partials: &OracleSetPartialSignatures,
) -> Result<(), TxError> {
    for (tier, grid) in [("normal", &partials.normal), ("stress", &partials.stress)] {
        if grid.len() != crate::cet::CET_COUNT {
            return Err(TxError::InvalidTransaction(format!(
                "{whose} oracle-set partial signatures hold {} {tier} CET \
                 partials, the grid needs {}",
                grid.len(),
                crate::cet::CET_COUNT
            )));
        }
        for (step, bytes) in grid.iter().enumerate() {
            MaybeScalar::from_slice(bytes).map_err(|e| {
                TxError::InvalidKeys(format!(
                    "{whose} oracle-set {tier} step {step} partial signature \
                     is invalid: {e}"
                ))
            })?;
        }
    }
    MaybeScalar::from_slice(&partials.refund).map_err(|e| {
        TxError::InvalidKeys(format!(
            "{whose} oracle-set refund partial signature is invalid: {e}"
        ))
    })?;
    Ok(())
}

/// One party's half of the Phase 2 oracle-set co-signing: the
/// two-party flow for BOTH tier grids plus the refund, where each
/// side holds only its own secret and the pinned
/// [`crate::oracle_set::OracleSet`]. Until now the two tier grids
/// could only be pre-signed by `presign_oracle_set_cets`, which
/// holds both party secrets in one process; the real setup had
/// no code path.
///
/// Construction: two Phase 1 `VaultSigningSession`s, one per
/// tier, each begun from the domain-separated tier seed
/// ([`crate::oracle_set::OracleSet::tier_seed`] bound to the
/// oracle set id and tier). That separation is load-bearing, not
/// hygiene: the grids share vault, steps and CET transactions,
/// so signing both from the raw master seed would reuse every
/// MuSig2 secret nonce across two adaptor signatures and leak
/// the party key. Because the tier sessions derive their CET
/// nonces exactly as `presign_oracle_set_cets` does, aggregating
/// this exchange reproduces that function's grids byte for byte
/// for the same master seeds (pinned by test).
///
/// Refund: signed exactly once. The refund nonce and partial
/// exposed by this session are the normal-tier session's (its
/// refund seed derives from the normal tier seed, so it cannot
/// collide with either grid's nonce stream or with a Phase 1
/// refund from the raw seed); the stress session's bundled
/// refund partial is computed only because the Phase 1 session
/// shape bundles one, and is dropped here -- it never leaves
/// this process, and the oracle-set types and wire kinds carry
/// exactly one refund nonce and one refund partial, so no second
/// refund partial exists for a counterparty to combine with the
/// first. `sign` consumes the session, so its secret nonces can
/// never sign twice; the master seed must still be fresh secret
/// randomness per vault/session.
pub struct OracleSetSigningSession {
    normal: VaultSigningSession,
    stress: VaultSigningSession,
    own_pubnonces: OracleSetPubNonces,
}

/// Begin one party's oracle-set signing session (see
/// `OracleSetSigningSession`). The set must announce this vault
/// and its grids must be disjoint, checked before any nonce is
/// generated; the secret must be the terms' key for the claimed
/// role and the refund parameters must build a valid refund
/// (both inherited from `begin_vault_signing` per tier).
#[allow(clippy::too_many_arguments)]
pub fn begin_oracle_set_signing(
    party: RollParty,
    sk: &SecretKey,
    set: &crate::oracle_set::OracleSet,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    seed: [u8; 32],
) -> Result<(OracleSetSigningSession, OracleSetPubNonces), TxError> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    set.verify_grids_disjoint(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    check_tier_refund_window(terms, refund_locktime)?;
    let mut sessions = Vec::with_capacity(2);
    for tier in [
        crate::oracle_set::OracleTier::Normal,
        crate::oracle_set::OracleTier::Stress,
    ] {
        let ann = set.announcement(tier);
        let oracle_pk = PublicKey::from_slice(&ann.oracle_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} oracle key: {e}", tier.name())))?;
        let nonce_pk = PublicKey::from_slice(&ann.nonce_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} nonce key: {e}", tier.name())))?;
        let (session, _pubnonces) = begin_vault_signing_with_locktime(
            party,
            sk,
            terms,
            &oracle_pk,
            &nonce_pk,
            funding_outpoint,
            funding_txout,
            fee_sats,
            refund_locktime,
            user_fee_sats,
            hp_fee_sats,
            set.tier_seed(&seed, tier),
            crate::oracle_set::tier_cet_locktime(tier, terms.maturity)
                .map_err(|e| TxError::InvalidTransaction(e.to_string()))?,
        )?;
        sessions.push(session);
    }
    let stress = sessions.pop().expect("two tier sessions begun");
    let normal = sessions.pop().expect("two tier sessions begun");
    let own_pubnonces = OracleSetPubNonces {
        normal: normal.pubnonces().cet,
        stress: stress.pubnonces().cet,
        // The single refund nonce: the normal session's (see the
        // session docs). The stress session's refund nonce is
        // never published.
        refund: normal.pubnonces().refund,
    };
    // Fail closed if the two nonce streams ever collide (they
    // derive from domain-separated seeds, so this is a guard
    // against a future derivation change, not an expected path).
    parse_oracle_set_pubnonces(&own_pubnonces, "own")?;
    let session = OracleSetSigningSession {
        normal,
        stress,
        own_pubnonces: own_pubnonces.clone(),
    };
    Ok((session, own_pubnonces))
}

impl OracleSetSigningSession {
    /// This party's public nonces for both grids and the refund,
    /// as sent to the counterparty.
    pub fn pubnonces(&self) -> OracleSetPubNonces {
        self.own_pubnonces.clone()
    }

    /// Produce this party's partial signatures for both grids
    /// and the refund against the counterparty's public nonces,
    /// consuming the session. The counterparty set is judged as
    /// one set first: complete in both grids, valid, no repeat
    /// across either grid or the refund, and no nonce copied
    /// from this party's own set in ANY tier (a copy across
    /// tiers is refused here, where the per-tier sessions alone
    /// could not see it). Each tier then signs through its
    /// Phase 1 session, which re-derives every sighash and
    /// outcome point from the bound terms and set.
    pub fn sign(
        self,
        counterparty: &OracleSetPubNonces,
    ) -> Result<OracleSetPartialSignatures, TxError> {
        parse_oracle_set_pubnonces(counterparty, "counterparty")?;
        let own_set: std::collections::HashSet<[u8; 66]> = self
            .own_pubnonces
            .normal
            .iter()
            .chain(self.own_pubnonces.stress.iter())
            .copied()
            .chain([self.own_pubnonces.refund])
            .collect();
        for (tier, grid) in [
            ("normal", &counterparty.normal),
            ("stress", &counterparty.stress),
        ] {
            for (step, bytes) in grid.iter().enumerate() {
                if own_set.contains(bytes) {
                    return Err(TxError::InvalidKeys(format!(
                        "counterparty oracle-set public nonce at {tier} step \
                         {step} copies this party's own nonce"
                    )));
                }
            }
        }
        if own_set.contains(&counterparty.refund) {
            return Err(TxError::InvalidKeys(
                "counterparty oracle-set refund public nonce copies this \
                 party's own nonce"
                    .to_string(),
            ));
        }
        let normal_partials = self.normal.sign(&VaultPubNonces {
            cet: counterparty.normal.clone(),
            refund: counterparty.refund,
        })?;
        let stress_partials = self.stress.sign(&VaultPubNonces {
            cet: counterparty.stress.clone(),
            refund: counterparty.refund,
        })?;
        Ok(OracleSetPartialSignatures {
            normal: normal_partials.cet,
            stress: stress_partials.cet,
            // Signed once: the normal session's refund partial.
            // `stress_partials.refund` is dropped unpublished
            // (see the session docs).
            refund: normal_partials.refund,
        })
    }
}

/// Aggregate both parties' oracle-set partial signatures into
/// the two pre-signed tier grids and the co-signed refund, with
/// no secrets at all. Both nonce sets are judged as single sets
/// (complete, valid, unrepeated across tiers) and must be
/// disjoint from each other across BOTH grids and the refund --
/// an HP nonce copied from a user nonce in the other tier is
/// refused, where per-tier aggregation alone would miss it.
/// Each grid then aggregates through `aggregate_vault_signatures`
/// (every partial verified against its party key and nonce, so
/// normal/stress counterparty sets or partials presented swapped
/// fail partial verification instead of producing a valid
/// aggregate for the claimed tiers), the refund aggregates
/// identically from the single refund nonce/partial pair, and
/// the result is returned only after
/// `verify_presigned_oracle_set_cets` and `verify_signed_refund`
/// accept it.
#[allow(clippy::too_many_arguments)]
pub fn aggregate_oracle_set_signatures(
    set: &crate::oracle_set::OracleSet,
    terms: &VaultTerms,
    funding_outpoint: OutPoint,
    funding_txout: &TxOut,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    user_pubnonces: &OracleSetPubNonces,
    hp_pubnonces: &OracleSetPubNonces,
    user_partials: &OracleSetPartialSignatures,
    hp_partials: &OracleSetPartialSignatures,
) -> Result<
    (
        Vec<PresignedCet>,
        Vec<PresignedCet>,
        Transaction,
        LiftedSignature,
    ),
    TxError,
> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    set.verify_grids_disjoint(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    check_tier_refund_window(terms, refund_locktime)?;
    parse_oracle_set_pubnonces(user_pubnonces, "user")?;
    parse_oracle_set_pubnonces(hp_pubnonces, "HP")?;
    let user_set: std::collections::HashSet<[u8; 66]> = user_pubnonces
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
                "HP oracle-set public nonce copies a user public nonce \
                 (cross-tier copies included)"
                    .to_string(),
            ));
        }
    }
    check_oracle_set_partial_scalars("user", user_partials)?;
    check_oracle_set_partial_scalars("HP", hp_partials)?;

    let mut grids = Vec::with_capacity(2);
    let mut refunds = Vec::with_capacity(2);
    for tier in [
        crate::oracle_set::OracleTier::Normal,
        crate::oracle_set::OracleTier::Stress,
    ] {
        let ann = set.announcement(tier);
        let oracle_pk = PublicKey::from_slice(&ann.oracle_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} oracle key: {e}", tier.name())))?;
        let nonce_pk = PublicKey::from_slice(&ann.nonce_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} nonce key: {e}", tier.name())))?;
        let (user_grid, hp_grid, user_grid_partials, hp_grid_partials) = match tier {
            crate::oracle_set::OracleTier::Normal => (
                &user_pubnonces.normal,
                &hp_pubnonces.normal,
                &user_partials.normal,
                &hp_partials.normal,
            ),
            crate::oracle_set::OracleTier::Stress => (
                &user_pubnonces.stress,
                &hp_pubnonces.stress,
                &user_partials.stress,
                &hp_partials.stress,
            ),
        };
        let (grid, refund, refund_sig) = aggregate_vault_signatures_with_locktime(
            terms,
            &oracle_pk,
            &nonce_pk,
            funding_outpoint,
            funding_txout,
            fee_sats,
            refund_locktime,
            user_fee_sats,
            hp_fee_sats,
            &VaultPubNonces {
                cet: user_grid.clone(),
                refund: user_pubnonces.refund,
            },
            &VaultPubNonces {
                cet: hp_grid.clone(),
                refund: hp_pubnonces.refund,
            },
            &VaultPartialSignatures {
                cet: user_grid_partials.clone(),
                refund: user_partials.refund,
            },
            &VaultPartialSignatures {
                cet: hp_grid_partials.clone(),
                refund: hp_partials.refund,
            },
            crate::oracle_set::tier_cet_locktime(tier, terms.maturity)
                .map_err(|e| TxError::InvalidTransaction(e.to_string()))?,
        )
        .map_err(|e| match e {
            TxError::InvalidKeys(m) => TxError::InvalidKeys(format!("{} grid: {m}", tier.name())),
            TxError::InvalidTransaction(m) => {
                TxError::InvalidTransaction(format!("{} grid: {m}", tier.name()))
            }
            TxError::SigningFailed(m) => {
                TxError::SigningFailed(format!("{} grid: {m}", tier.name()))
            }
        })?;
        grids.push(grid);
        refunds.push((refund, refund_sig));
    }
    // One refund nonce/partial pair aggregates deterministically
    // to one refund; the two per-tier aggregations must agree.
    let (stress_refund, stress_refund_sig) = refunds.pop().expect("two aggregations");
    let (refund, refund_sig) = refunds.pop().expect("two aggregations");
    if refund != stress_refund || refund_sig.to_bytes() != stress_refund_sig.to_bytes() {
        return Err(TxError::SigningFailed(
            "oracle-set refund aggregated differently per tier".to_string(),
        ));
    }
    let stress = grids.pop().expect("two grids aggregated");
    let normal = grids.pop().expect("two grids aggregated");
    verify_presigned_oracle_set_cets(
        &normal,
        &stress,
        set,
        terms,
        funding_outpoint,
        funding_txout,
        fee_sats,
    )?;
    verify_signed_refund(
        &refund,
        &refund_sig,
        terms,
        funding_outpoint,
        funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    Ok((normal, stress, refund, refund_sig))
}

/// Wire/storage encoding for the Phase 2 oracle-set exchange,
/// kinds 4-6 under the existing SFD1 magic (the kind byte
/// discriminates; see the kind constants). Same shape as kinds
/// 1-3 -- exact length, no optional or trailing fields, records
/// in grid order (normal grid, stress grid, refund) -- with the
/// header binding the bytes to one vault AND one oracle set
/// (`oracle_set_id`, so nonces/partials/grids for a different
/// announcement pair cannot be replayed into this setup), plus
/// the party role for kinds 4-5. Decoding is fail-closed: wrong
/// magic/kind, another vault id, another oracle set id, the
/// other party's role, truncated or over-long buffers, invalid
/// or repeated nonces (cross-tier repeats included), and
/// out-of-range partial scalars are all refused by name. Kind 6
/// stores only what cannot be re-derived -- both grids' adaptor
/// signatures and the refund signature -- plus the public
/// parameters needed to rebuild (both tiers' announcement keys,
/// checked against the pinned set so swapped tier keys in the
/// header are refused by name, funding outpoint, CET fee,
/// refund locktime and fee shares); the decoded setup is
/// returned only after `verify_presigned_oracle_set_cets` and
/// `verify_signed_refund` accept it, so swapped grids or a
/// corrupted signature are refused at load. No secret material.

/// The shared header of a kind-4/5 oracle-set message: magic,
/// kind, vault id, oracle set id, party role. 70 bytes.
fn oracle_set_party_header(
    kind: u8,
    party: RollParty,
    terms: &VaultTerms,
    set: &crate::oracle_set::OracleSet,
) -> Vec<u8> {
    let mut out = Vec::with_capacity(70);
    out.extend_from_slice(SETUP_MAGIC);
    out.push(kind);
    out.extend_from_slice(&terms.vault_id);
    out.extend_from_slice(&set.oracle_set_id());
    out.push(party_tag(party));
    out
}

#[allow(clippy::too_many_arguments)]
fn check_oracle_set_party_header(
    bytes: &[u8],
    kind: u8,
    what: &str,
    party: RollParty,
    terms: &VaultTerms,
    set: &crate::oracle_set::OracleSet,
    expected_len: usize,
) -> Result<(), TxError> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    if bytes.len() != expected_len {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message is {} bytes, the exact encoding is {expected_len}",
            bytes.len()
        )));
    }
    if &bytes[..4] != SETUP_MAGIC {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message does not start with the SFD1 magic"
        )));
    }
    if bytes[4] != kind {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message carries kind byte {}, expected {kind}",
            bytes[4]
        )));
    }
    if bytes[5..37] != terms.vault_id {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message is bound to a different vault id"
        )));
    }
    if bytes[37..69] != set.oracle_set_id() {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message is bound to a different oracle set id"
        )));
    }
    if bytes[69] != party_tag(party) {
        return Err(TxError::InvalidTransaction(format!(
            "{what} message is bound to the other party's role, not the {}",
            party_name(party)
        )));
    }
    Ok(())
}

/// Encode one party's oracle-set public nonces (kind 4, the
/// round-1 message for both grids plus the refund), bound to
/// this vault, oracle set and party role. Refuses a nonce set
/// `sign`/aggregation would refuse rather than encoding garbage
/// for the counterparty to reject.
pub fn encode_oracle_set_pubnonces(
    party: RollParty,
    terms: &VaultTerms,
    set: &crate::oracle_set::OracleSet,
    nonces: &OracleSetPubNonces,
) -> Result<Vec<u8>, TxError> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    parse_oracle_set_pubnonces(nonces, party_name(party))?;
    let mut out = oracle_set_party_header(SETUP_KIND_ORACLE_SET_PUBNONCES, party, terms, set);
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

/// Decode a received kind-4 message. The caller states which
/// vault, oracle set and party it expects; bytes bound to
/// another vault, set or role, or carrying an invalid/repeated
/// nonce (cross-tier repeats included), are refused before they
/// can reach `OracleSetSigningSession::sign`.
pub fn decode_oracle_set_pubnonces(
    bytes: &[u8],
    party: RollParty,
    terms: &VaultTerms,
    set: &crate::oracle_set::OracleSet,
) -> Result<OracleSetPubNonces, TxError> {
    let expected_len = 70 + (2 * crate::cet::CET_COUNT + 1) * 66;
    check_oracle_set_party_header(
        bytes,
        SETUP_KIND_ORACLE_SET_PUBNONCES,
        "oracle-set public-nonce",
        party,
        terms,
        set,
        expected_len,
    )?;
    let record = |i: usize| -> [u8; 66] {
        let start = 70 + i * 66;
        bytes[start..start + 66]
            .try_into()
            .expect("66-byte nonce slice")
    };
    let nonces = OracleSetPubNonces {
        normal: (0..crate::cet::CET_COUNT).map(record).collect(),
        stress: (0..crate::cet::CET_COUNT)
            .map(|i| record(crate::cet::CET_COUNT + i))
            .collect(),
        refund: record(2 * crate::cet::CET_COUNT),
    };
    parse_oracle_set_pubnonces(&nonces, party_name(party))?;
    Ok(nonces)
}

/// Encode one party's oracle-set partial signatures (kind 5,
/// the round-2 message for both grids plus the refund), bound
/// to this vault, oracle set and party role.
pub fn encode_oracle_set_partial_signatures(
    party: RollParty,
    terms: &VaultTerms,
    set: &crate::oracle_set::OracleSet,
    partials: &OracleSetPartialSignatures,
) -> Result<Vec<u8>, TxError> {
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    check_oracle_set_partial_scalars(party_name(party), partials)?;
    let mut out = oracle_set_party_header(SETUP_KIND_ORACLE_SET_PARTIALS, party, terms, set);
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

/// Decode a received kind-5 message, with the same binding and
/// fail-closed checks as `decode_oracle_set_pubnonces`. A
/// decoded partial is only a well-formed scalar; that it is
/// this party's signature over the agreed CETs is still proven
/// by `aggregate_oracle_set_signatures`.
pub fn decode_oracle_set_partial_signatures(
    bytes: &[u8],
    party: RollParty,
    terms: &VaultTerms,
    set: &crate::oracle_set::OracleSet,
) -> Result<OracleSetPartialSignatures, TxError> {
    let expected_len = 70 + (2 * crate::cet::CET_COUNT + 1) * 32;
    check_oracle_set_party_header(
        bytes,
        SETUP_KIND_ORACLE_SET_PARTIALS,
        "oracle-set partial-signature",
        party,
        terms,
        set,
        expected_len,
    )?;
    let record = |i: usize| -> [u8; 32] {
        let start = 70 + i * 32;
        bytes[start..start + 32]
            .try_into()
            .expect("32-byte partial slice")
    };
    let partials = OracleSetPartialSignatures {
        normal: (0..crate::cet::CET_COUNT).map(record).collect(),
        stress: (0..crate::cet::CET_COUNT)
            .map(|i| record(crate::cet::CET_COUNT + i))
            .collect(),
        refund: record(2 * crate::cet::CET_COUNT),
    };
    check_oracle_set_partial_scalars(party_name(party), &partials)?;
    Ok(partials)
}

/// A decoded oracle-set pre-signed setup (kind 6): both verified
/// tier grids and the co-signed refund, plus the public
/// parameters they were rebuilt from.
#[derive(Debug, Clone)]
pub struct OracleSetPresignedSetup {
    pub normal: Vec<PresignedCet>,
    pub stress: Vec<PresignedCet>,
    pub refund: Transaction,
    pub refund_sig: LiftedSignature,
    pub oracle_set_id: [u8; 32],
    pub funding_outpoint: OutPoint,
    pub fee_sats: u64,
    pub refund_locktime: u32,
    pub user_fee_sats: u64,
    pub hp_fee_sats: u64,
}

/// Encode the aggregated oracle-set pre-signed setup (kind 6)
/// for storage or for handing both grids to the counterparty
/// before the funding transaction is broadcast. Both grids and
/// the refund are verified first: an unverified set is refused
/// rather than persisted as if it were the agreed exit.
#[allow(clippy::too_many_arguments)]
pub fn encode_oracle_set_presigned_setup(
    terms: &VaultTerms,
    set: &crate::oracle_set::OracleSet,
    funding_outpoint: OutPoint,
    fee_sats: u64,
    refund_locktime: u32,
    user_fee_sats: u64,
    hp_fee_sats: u64,
    normal: &[PresignedCet],
    stress: &[PresignedCet],
    refund_sig: &LiftedSignature,
) -> Result<Vec<u8>, TxError> {
    let funding_txout = expected_funding_txout(terms)?;
    verify_presigned_oracle_set_cets(
        normal,
        stress,
        set,
        terms,
        funding_outpoint,
        &funding_txout,
        fee_sats,
    )?;
    let refund = refund_tx(
        terms,
        funding_outpoint,
        &funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    verify_signed_refund(
        &refund,
        refund_sig,
        terms,
        funding_outpoint,
        &funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    let mut out = Vec::new();
    out.extend_from_slice(SETUP_MAGIC);
    out.push(SETUP_KIND_ORACLE_SET_PRESIGNED);
    out.extend_from_slice(&terms.vault_id);
    out.extend_from_slice(&set.oracle_set_id());
    for tier in [
        crate::oracle_set::OracleTier::Normal,
        crate::oracle_set::OracleTier::Stress,
    ] {
        let ann = set.announcement(tier);
        out.extend_from_slice(&ann.oracle_pubkey);
        out.extend_from_slice(&ann.nonce_pubkey);
    }
    out.extend_from_slice(&funding_outpoint.txid.to_byte_array());
    out.extend_from_slice(&funding_outpoint.vout.to_be_bytes());
    out.extend_from_slice(&fee_sats.to_be_bytes());
    out.extend_from_slice(&refund_locktime.to_be_bytes());
    out.extend_from_slice(&user_fee_sats.to_be_bytes());
    out.extend_from_slice(&hp_fee_sats.to_be_bytes());
    for cet in normal.iter().chain(stress.iter()) {
        out.extend_from_slice(&cet.adaptor_sig.to_bytes());
    }
    out.extend_from_slice(&refund_sig.to_bytes());
    Ok(out)
}

/// Decode a stored kind-6 oracle-set pre-signed setup for this
/// vault and pinned oracle set. Everything re-derivable is
/// rebuilt from the terms, the set and the header parameters,
/// and the result is returned only after
/// `verify_presigned_oracle_set_cets` and `verify_signed_refund`
/// accept both grids and the refund: swapped grids, swapped
/// tier keys in the header, a corrupted or foreign signature, a
/// tampered fee/locktime/outpoint, another vault or oracle set
/// id, and a truncated or over-long buffer are all refused
/// here, while the funding transaction can still be withheld.
pub fn decode_oracle_set_presigned_setup(
    bytes: &[u8],
    terms: &VaultTerms,
    set: &crate::oracle_set::OracleSet,
) -> Result<OracleSetPresignedSetup, TxError> {
    // Header: magic 4 + kind 1 + vault id 32 + oracle set id 32
    // + tier keys (33+33) x2 + funding txid 32 + vout 4 + fee 8
    // + locktime 4 + fee shares 8+8.
    const HEADER_LEN: usize = 4 + 1 + 32 + 32 + 2 * (33 + 33) + 32 + 4 + 8 + 4 + 8 + 8;
    set.validate_for_terms(terms)
        .map_err(|e| TxError::InvalidKeys(e.to_string()))?;
    let expected_len = HEADER_LEN + 2 * crate::cet::CET_COUNT * 65 + 64;
    if bytes.len() != expected_len {
        return Err(TxError::InvalidTransaction(format!(
            "oracle-set pre-signed setup is {} bytes, the exact encoding \
             is {expected_len}",
            bytes.len()
        )));
    }
    if &bytes[..4] != SETUP_MAGIC {
        return Err(TxError::InvalidTransaction(
            "oracle-set pre-signed setup does not start with the SFD1 magic".to_string(),
        ));
    }
    if bytes[4] != SETUP_KIND_ORACLE_SET_PRESIGNED {
        return Err(TxError::InvalidTransaction(format!(
            "oracle-set pre-signed setup carries kind byte {}, expected \
             {SETUP_KIND_ORACLE_SET_PRESIGNED}",
            bytes[4]
        )));
    }
    if bytes[5..37] != terms.vault_id {
        return Err(TxError::InvalidTransaction(
            "oracle-set pre-signed setup is bound to a different vault id".to_string(),
        ));
    }
    if bytes[37..69] != set.oracle_set_id() {
        return Err(TxError::InvalidTransaction(
            "oracle-set pre-signed setup is bound to a different oracle set id".to_string(),
        ));
    }
    // Header tier keys must be the pinned set's, tier by tier:
    // swapped normal/stress keys are refused by name here rather
    // than surfacing as 606 signature failures below.
    for (i, tier) in [
        crate::oracle_set::OracleTier::Normal,
        crate::oracle_set::OracleTier::Stress,
    ]
    .into_iter()
    .enumerate()
    {
        let ann = set.announcement(tier);
        let start = 69 + i * 66;
        if bytes[start..start + 33] != ann.oracle_pubkey
            || bytes[start + 33..start + 66] != ann.nonce_pubkey
        {
            return Err(TxError::InvalidKeys(format!(
                "oracle-set pre-signed setup header {} tier keys differ \
                 from the pinned oracle set",
                tier.name()
            )));
        }
    }
    let txid_bytes: [u8; 32] = bytes[201..233].try_into().expect("32-byte txid slice");
    let funding_outpoint = OutPoint {
        txid: bitcoin::Txid::from_byte_array(txid_bytes),
        vout: u32::from_be_bytes(bytes[233..237].try_into().expect("4-byte vout slice")),
    };
    let fee_sats = u64::from_be_bytes(bytes[237..245].try_into().expect("8-byte fee slice"));
    let refund_locktime =
        u32::from_be_bytes(bytes[245..249].try_into().expect("4-byte locktime slice"));
    let user_fee_sats = u64::from_be_bytes(bytes[249..257].try_into().expect("8-byte fee slice"));
    let hp_fee_sats = u64::from_be_bytes(bytes[257..265].try_into().expect("8-byte fee slice"));
    debug_assert_eq!(HEADER_LEN, 265);

    let funding_txout = expected_funding_txout(terms)?;
    let mut grids = Vec::with_capacity(2);
    for (grid_index, tier) in [
        crate::oracle_set::OracleTier::Normal,
        crate::oracle_set::OracleTier::Stress,
    ]
    .into_iter()
    .enumerate()
    {
        let ann = set.announcement(tier);
        let oracle_pk = PublicKey::from_slice(&ann.oracle_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} oracle key: {e}", tier.name())))?;
        let nonce_pk = PublicKey::from_slice(&ann.nonce_pubkey)
            .map_err(|e| TxError::InvalidKeys(format!("bad {} nonce key: {e}", tier.name())))?;
        let inputs = cet_signing_inputs(
            terms,
            &oracle_pk,
            &nonce_pk,
            funding_outpoint,
            &funding_txout,
            fee_sats,
            crate::oracle_set::tier_cet_locktime(tier, terms.maturity)
                .map_err(|e| TxError::InvalidTransaction(e.to_string()))?,
        )?;
        let mut grid = Vec::with_capacity(inputs.len());
        for (i, (payout, tx, _sighash, adaptor_point, fee)) in inputs.into_iter().enumerate() {
            let start = HEADER_LEN + (grid_index * crate::cet::CET_COUNT + i) * 65;
            let adaptor_sig =
                AdaptorSignature::from_bytes(&bytes[start..start + 65]).map_err(|e| {
                    TxError::InvalidKeys(format!(
                        "stored {} adaptor signature at step {} is malformed: {e:?}",
                        tier.name(),
                        payout.step
                    ))
                })?;
            grid.push(PresignedCet {
                payout,
                tx,
                adaptor_sig,
                adaptor_point,
                fee_sats: fee,
            });
        }
        grids.push(grid);
    }
    let stress = grids.pop().expect("two grids rebuilt");
    let normal = grids.pop().expect("two grids rebuilt");
    let refund_sig_start = HEADER_LEN + 2 * crate::cet::CET_COUNT * 65;
    let refund_sig = LiftedSignature::from_bytes(&bytes[refund_sig_start..]).map_err(|e| {
        TxError::InvalidKeys(format!("stored refund signature is malformed: {e:?}"))
    })?;
    let refund = refund_tx(
        terms,
        funding_outpoint,
        &funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    verify_presigned_oracle_set_cets(
        &normal,
        &stress,
        set,
        terms,
        funding_outpoint,
        &funding_txout,
        fee_sats,
    )?;
    verify_signed_refund(
        &refund,
        &refund_sig,
        terms,
        funding_outpoint,
        &funding_txout,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    )?;
    Ok(OracleSetPresignedSetup {
        normal,
        stress,
        refund,
        refund_sig,
        oracle_set_id: set.oracle_set_id(),
        funding_outpoint,
        fee_sats,
        refund_locktime,
        user_fee_sats,
        hp_fee_sats,
    })
}

/// Re-verify one decoded pre-signed setup against its terms. The
/// struct's fields are public and a decoded set can be hand-edited
/// after `decode_presigned_setup` accepted it, so a gate that takes
/// the struct cannot trust that it was ever verified.
fn verify_presigned_setup_leg(terms: &VaultTerms, setup: &PresignedSetup) -> Result<(), TxError> {
    let funding_txout = expected_funding_txout(terms)?;
    verify_presigned_cets(
        &setup.presigned,
        &setup.oracle_pk,
        &setup.oracle_nonce_pk,
        terms,
        setup.funding_outpoint,
        &funding_txout,
        setup.fee_sats,
    )?;
    verify_signed_refund(
        &setup.refund,
        &setup.refund_sig,
        terms,
        setup.funding_outpoint,
        &funding_txout,
        setup.refund_locktime,
        setup.user_fee_sats,
        setup.hp_fee_sats,
    )
}

/// Pre-funding gate for the WP5 setup pair: both vaults' pre-signed
/// CET grids and refunds, judged together. Each single-vault gate
/// judges its leg in isolation, so a pair that is fatal together
/// passed twice. The fatal sharings, all refused here:
///
/// - the same vault named twice (one leg of WP5 unbuilt, looking
///   complete), two vaults in one currency, or legs naming
///   different user/HP keys (`check_wp5_pair` — the pair must be
///   the SATUSD+SATEUR pair the same two wallets fund);
/// - two different oracle keys (Phase 1 is one oracle announcing
///   per vault; a second oracle key in one leg is an attester nobody
///   pinned, and the WP6 cross-rate claim — both vaults settled
///   from one oracle round — would be meaningless);
/// - the same oracle nonce point in both legs. The outcome message
///   binds the vault id, so settling both vaults under one announced
///   nonce reveals two secrets `s_1 = k + e_1*x` and
///   `s_2 = k + e_2*x` with `e_1 != e_2`, and
///   `x = (s_1 - s_2) / (e_1 - e_2)` recovers the oracle key —
///   anyone holding it can then attest any outcome for either
///   vault. The WP3 used-nonce registry would refuse the second
///   reveal instead, stranding that vault on its refund timelock;
///   either way the pair must never be funded. A fresh nonce per
///   vault is the rule (see `oracle_outcome_adaptor_point`);
/// - the same funding outpoint in both legs: both CET grids and
///   both refunds spend one output, so at most one vault's worth of
///   collateral exists and the other grid is dead on arrival. The
///   same funding *transaction* at two different vouts is fine —
///   one batched transaction may fund both vaults.
///
/// The cheap cross-checks run before either leg is re-verified
/// (each leg is then passed through `verify_presigned_cets` and
/// `verify_signed_refund` against its own terms, so a set
/// hand-edited after decoding is refused here too). Run after both
/// setups are held and before either funding transaction is
/// broadcast. Broadcasts nothing.
pub fn verify_presigned_setup_pair(
    first_terms: &VaultTerms,
    first: &PresignedSetup,
    second_terms: &VaultTerms,
    second: &PresignedSetup,
) -> Result<(), TxError> {
    check_wp5_pair(first_terms, second_terms, "setup")?;
    if first.oracle_pk != second.oracle_pk {
        return Err(TxError::InvalidKeys(
            "setup pair names two different oracle keys; Phase 1 is \
             one oracle announcing a fresh nonce per vault"
                .to_string(),
        ));
    }
    if first.oracle_nonce_pk == second.oracle_nonce_pk {
        return Err(TxError::InvalidKeys(
            "both setups share one oracle nonce point; settling both \
             vaults under it would reveal two attestation secrets \
             and recover the oracle key"
                .to_string(),
        ));
    }
    if first.funding_outpoint == second.funding_outpoint {
        return Err(TxError::InvalidTransaction(format!(
            "both setups spend the same funding outpoint {}; only \
             one vault's collateral can exist there and the other \
             CET grid would be dead on arrival",
            first.funding_outpoint
        )));
    }
    verify_presigned_setup_leg(first_terms, first)?;
    verify_presigned_setup_leg(second_terms, second)
}

/// Which leg, if either, re-announces an oracle nonce point an
/// earlier generation already used. Shared by every
/// cross-generation oracle-nonce freshness gate below; each
/// caller words the refusal for its own stage. The check is
/// deliberately conservative — a point is refused even if it was
/// announced under a different oracle key, because a fresh nonce
/// is always available and Phase 1 is one oracle.
fn oracle_nonce_reused_leg<'a>(
    first: &'a PresignedSetup,
    second: &'a PresignedSetup,
    prior_oracle_nonce_pks: &[PublicKey],
) -> Option<&'static str> {
    for (name, setup) in [("first", first), ("second", second)] {
        if prior_oracle_nonce_pks.contains(&setup.oracle_nonce_pk) {
            return Some(name);
        }
    }
    None
}

/// Cross-generation oracle-nonce freshness gate for opening a
/// pair: `verify_presigned_setup_pair` plus the rule that neither
/// leg may announce an oracle nonce point any earlier generation
/// of this pair already used. The setup pair gate only compares
/// the two legs with each other, and the roll freshness gate
/// (`verify_signed_roll_setup_pair_fresh`) only guards the WP6
/// roll path — so a brand-new pair opened after the previous one
/// settled without rolling, re-announcing the settled vault's
/// oracle nonce (a restored oracle backup, a reused announcement,
/// an operator handing back the old setup), passed every gate.
/// That is the same key-recovery hole the pair gate closes
/// within one generation, one generation later: the settled
/// vault's attestation revealed `s_1 = k + e_1*x` under nonce
/// `k`, the new vault's outcome message binds a different vault
/// id, so its attestation would reveal `s_2 = k + e_2*x` with
/// `e_1 != e_2`, and `x = (s_1 - s_2) / (e_1 - e_2)` recovers
/// the oracle key — anyone holding it can then attest any
/// outcome for either new vault. The WP3 used-nonce registry
/// would instead refuse the second reveal, stranding the new
/// vault on its refund timelock; either way the pair must never
/// be funded. `prior_oracle_nonce_pks` is every oracle nonce
/// point announced for earlier generations of this pair (both
/// legs, every opening and roll so far). The freshness check
/// runs before the setup pair gate so a reused nonce is named
/// as such, not masked by a later error. Signs and broadcasts
/// nothing.
pub fn verify_presigned_setup_pair_fresh(
    first_terms: &VaultTerms,
    first: &PresignedSetup,
    second_terms: &VaultTerms,
    second: &PresignedSetup,
    prior_oracle_nonce_pks: &[PublicKey],
) -> Result<(), TxError> {
    if let Some(name) = oracle_nonce_reused_leg(first, second, prior_oracle_nonce_pks) {
        return Err(TxError::InvalidKeys(format!(
            "{name} setup re-announces an oracle nonce point an \
             earlier generation of this pair already used; settling \
             this vault under it would reveal a second attestation \
             secret under one nonce and recover the oracle key, so \
             neither leg may be funded"
        )));
    }
    verify_presigned_setup_pair(first_terms, first, second_terms, second)
}

/// Pre-signing gate for the WP5 round-1 pair: both vaults' public
/// MuSig2 nonce sets, judged together before either party
/// partial-signs either leg. Each single-vault check judges its
/// leg in isolation — `parse_pubnonces` refuses a nonce repeated
/// inside one set, `VaultSigningSession::sign` refuses a
/// counterparty nonce copying this party's own, and
/// `aggregate_vault_signatures` refuses the two parties sharing a
/// nonce within one vault — but nothing compared the two vaults.
/// WP5 runs both setups with the same two party keys, so a party
/// that sends the same nonce set for SATUSD and SATEUR (a buggy
/// seed, a replayed round-1 message, a malicious counterparty
/// reusing its own nonces on purpose) passed every gate twice.
/// Signing both legs under one secret nonce with different
/// aggregate nonces and sighashes is the classic MuSig2 key leak:
/// two partials under one secret nonce solve for that party's
/// secret key, and whoever recovers it can co-sign any CET,
/// refund, or roll for either vault alone. By the time
/// `verify_presigned_setup_pair` runs, the partials have already
/// been exchanged and the leak has already happened, so the
/// refusal has to happen here, on the round-1 messages, before
/// `sign` is called on either session. Every nonce in all four
/// sets (user and HP, both vaults, CET steps and refunds) must
/// be distinct; each set must also pass `parse_pubnonces` on its
/// own, and the pair must be the WP5 pair itself — one SATUSD,
/// one SATEUR, same user and HP keys (`check_wp5_pair`).
/// Broadcasts
/// and signs nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_pubnonce_pair(
    first_terms: &VaultTerms,
    first_user: &VaultPubNonces,
    first_hp: &VaultPubNonces,
    second_terms: &VaultTerms,
    second_user: &VaultPubNonces,
    second_hp: &VaultPubNonces,
) -> Result<(), TxError> {
    check_wp5_pair(first_terms, second_terms, "pubnonce")?;
    let sets = [
        ("first vault user", first_user),
        ("first vault HP", first_hp),
        ("second vault user", second_user),
        ("second vault HP", second_hp),
    ];
    for (whose, nonces) in sets {
        parse_pubnonces(nonces, whose)?;
    }
    let mut seen: std::collections::HashMap<[u8; 66], String> = std::collections::HashMap::new();
    for (whose, nonces) in sets {
        let named = nonces
            .cet
            .iter()
            .enumerate()
            .map(|(step, bytes)| (format!("{whose} CET step {step}"), bytes))
            .chain([(format!("{whose} refund"), &nonces.refund)]);
        for (where_, bytes) in named {
            if let Some(earlier) = seen.insert(*bytes, where_.clone()) {
                return Err(TxError::InvalidKeys(format!(
                    "public nonce at {where_} repeats the nonce at \
                     {earlier}; one secret nonce signing two vaults \
                     (or two parties) leaks that party's secret key, \
                     so neither leg may be signed"
                )));
            }
        }
    }
    Ok(())
}

/// Cross-generation party-pubnonce freshness gate for the WP6
/// roll setup: `verify_pubnonce_pair` plus the rule that no
/// round-1 nonce of either reopened vault may repeat a nonce any
/// earlier generation of this pair already partial-signed under.
/// The pair gate only compares the four sets of one generation,
/// so a settled generation's round-1 message replayed into the
/// reopened setup — a restored backup, a reused seed, a
/// counterparty handing back the old set — passed every gate.
/// The reopened CETs bind a different vault id, funding
/// outpoint, and sighashes, so the second partial under one
/// secret MuSig2 nonce solves for that party's secret key,
/// exactly as within one generation; whoever recovers it can
/// co-sign any CET, refund, or roll alone. This is the
/// party-side twin of the oracle-nonce freshness gate
/// (`verify_signed_roll_setup_pair_fresh`), checked at round 1,
/// before either reopened session signs — by setup time the
/// partials already exist and the leak has happened.
/// `prior_pubnonces` is every round-1 nonce of every earlier
/// generation of this pair (both parties, both legs, CET steps
/// and refunds); the check is deliberately conservative — a
/// nonce is refused whoever used it before, because fresh
/// nonces are always available. A malformed prior entry refuses
/// too: a corrupted registry must not silently shrink. The
/// freshness check runs first so a reused nonce is named as
/// such, not masked by a later error. Signs and broadcasts
/// nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_pubnonce_pair_fresh(
    first_terms: &VaultTerms,
    first_user: &VaultPubNonces,
    first_hp: &VaultPubNonces,
    second_terms: &VaultTerms,
    second_user: &VaultPubNonces,
    second_hp: &VaultPubNonces,
    prior_pubnonces: &[[u8; 66]],
) -> Result<(), TxError> {
    let mut prior = std::collections::HashSet::new();
    for (index, bytes) in prior_pubnonces.iter().enumerate() {
        PubNonce::from_bytes(bytes).map_err(|e| {
            TxError::InvalidKeys(format!(
                "prior-generation public nonce {index} does not parse ({e}); \
                 refusing to judge freshness against a corrupted registry"
            ))
        })?;
        prior.insert(*bytes);
    }
    let sets = [
        ("first vault user", first_user),
        ("first vault HP", first_hp),
        ("second vault user", second_user),
        ("second vault HP", second_hp),
    ];
    for (whose, nonces) in sets {
        let named = nonces
            .cet
            .iter()
            .enumerate()
            .map(|(step, bytes)| (format!("{whose} CET step {step}"), bytes))
            .chain([(format!("{whose} refund"), &nonces.refund)]);
        for (where_, bytes) in named {
            if prior.contains(bytes) {
                return Err(TxError::InvalidKeys(format!(
                    "public nonce at {where_} repeats a nonce an \
                     earlier generation of this pair already \
                     partial-signed under; a second partial under \
                     one secret MuSig2 nonce leaks that party's \
                     secret key, so neither reopened leg may be \
                     signed"
                )));
            }
        }
    }
    verify_pubnonce_pair(
        first_terms,
        first_user,
        first_hp,
        second_terms,
        second_user,
        second_hp,
    )
}

/// The binding neither pair gate could see: a setup's CET grid and
/// refund spend `setup.funding_outpoint`, and the funding gates
/// prove output 0 of the funding transaction is this vault's
/// class-total output — but nothing compared the two. The setup pair
/// gate accepts any distinct outpoints (it cannot prove they
/// exist), and the funding pair gate never sees the setups, so a
/// SATUSD grid pre-signed against the SATEUR funding output (and
/// vice versa), or against an outpoint no funding transaction
/// creates, passed every gate. Both vaults share one aggregate
/// key, so the swapped output even carries the right script —
/// only the amount differs (222,222 vs 240,000 sats), and the
/// BIP 341 sighash commits to the prevout amount, so every CET
/// and the refund would fail at consensus and the collateral
/// would sit in the funding output with no protocol exit, only
/// a cooperative re-sign either party could refuse. The setup
/// must spend exactly output 0 of its own leg's funding
/// transaction — the output `funding_psbt` fixes.
fn check_setup_spends_funding_output(
    name: &str,
    setup: &PresignedSetup,
    funding_txid: bitcoin::Txid,
) -> Result<(), TxError> {
    let expected = OutPoint::new(funding_txid, 0);
    if setup.funding_outpoint != expected {
        return Err(TxError::InvalidTransaction(format!(
            "{name} setup does not spend its funding output: the \
             CET grid and refund spend {}, but this leg's funding \
             transaction creates the vault output at {expected}; \
             pre-signed exits against any other outpoint can never \
             spend the funded collateral",
            setup.funding_outpoint
        )));
    }
    Ok(())
}

/// Pre-signing gate for the whole WP5 pair, funding and exits
/// together: each funding PSBT passes `verify_funding_psbt_pair`,
/// each setup spends output 0 of its own leg's funding
/// transaction (`check_setup_spends_funding_output`), and the
/// setups pass `verify_presigned_setup_pair` against the funding
/// plans' terms — so terms, funding transaction, and pre-signed
/// exits cannot be cross-wired between the SATUSD and SATEUR
/// legs. Run before either wallet signs either PSBT. Signs and
/// broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_funding_psbt_setup_pair(
    first_psbt: &Psbt,
    first: &VaultFundingPlan,
    first_setup: &PresignedSetup,
    second_psbt: &Psbt,
    second: &VaultFundingPlan,
    second_setup: &PresignedSetup,
) -> Result<(), TxError> {
    verify_funding_psbt_pair(first_psbt, first, second_psbt, second)?;
    check_setup_spends_funding_output("first", first_setup, first_psbt.unsigned_tx.compute_txid())?;
    check_setup_spends_funding_output(
        "second",
        second_setup,
        second_psbt.unsigned_tx.compute_txid(),
    )?;
    verify_presigned_setup_pair(first.terms, first_setup, second.terms, second_setup)
}

/// Pre-broadcast gate for the whole WP5 pair: the finalized
/// funding transactions pass `verify_final_funding_tx_pair`, each
/// setup spends output 0 of its own leg's finalized funding
/// transaction, and the setups pass `verify_presigned_setup_pair`
/// against the funding plans' terms. The last check before
/// either funding transaction is broadcast — after broadcast, a
/// grid pre-signed against the wrong outpoint cannot be repaired
/// without the counterparty's cooperation. Broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_final_funding_setup_pair(
    first_tx: &Transaction,
    first: &VaultFundingPlan,
    first_setup: &PresignedSetup,
    second_tx: &Transaction,
    second: &VaultFundingPlan,
    second_setup: &PresignedSetup,
) -> Result<(), TxError> {
    verify_final_funding_tx_pair(first_tx, first, second_tx, second)?;
    check_setup_spends_funding_output("first", first_setup, first_tx.compute_txid())?;
    check_setup_spends_funding_output("second", second_setup, second_tx.compute_txid())?;
    verify_presigned_setup_pair(first.terms, first_setup, second.terms, second_setup)
}

/// Cross-generation oracle-nonce freshness gate for the WP5
/// funding pair at the PSBT stage: `verify_funding_psbt_setup_pair`
/// plus the rule that neither setup may announce an oracle nonce
/// point any earlier generation of this pair already used (see
/// `verify_presigned_setup_pair_fresh` for the key-recovery
/// argument). The roll path has its freshness gate at broadcast;
/// a pair opened fresh after the previous one settled had none at
/// any stage, so the reused announcement reached wallet signing
/// unrefused. The freshness check runs first so a reused nonce
/// is named as such, not masked by a later error. Run before
/// either wallet signs either PSBT. Signs and broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_funding_psbt_setup_pair_fresh(
    first_psbt: &Psbt,
    first: &VaultFundingPlan,
    first_setup: &PresignedSetup,
    second_psbt: &Psbt,
    second: &VaultFundingPlan,
    second_setup: &PresignedSetup,
    prior_oracle_nonce_pks: &[PublicKey],
) -> Result<(), TxError> {
    if let Some(name) = oracle_nonce_reused_leg(first_setup, second_setup, prior_oracle_nonce_pks) {
        return Err(TxError::InvalidKeys(format!(
            "{name} setup re-announces an oracle nonce point an \
             earlier generation of this pair already used; settling \
             this vault under it would reveal a second attestation \
             secret under one nonce and recover the oracle key, so \
             neither funding PSBT may be signed"
        )));
    }
    verify_funding_psbt_setup_pair(
        first_psbt,
        first,
        first_setup,
        second_psbt,
        second,
        second_setup,
    )
}

/// Cross-generation oracle-nonce freshness gate for the WP5
/// funding pair at the pre-broadcast stage:
/// `verify_final_funding_setup_pair` plus the rule that neither
/// setup may announce an oracle nonce point any earlier
/// generation of this pair already used (see
/// `verify_presigned_setup_pair_fresh`). This is the last check
/// before either funding transaction is broadcast — after
/// broadcast, a vault whose settlement would recover the oracle
/// key (or strand on its refund timelock when the WP3 registry
/// refuses the second reveal) cannot be unfunded. The freshness
/// check runs first so a reused nonce is named as such, not
/// masked by a later error. Broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_final_funding_setup_pair_fresh(
    first_tx: &Transaction,
    first: &VaultFundingPlan,
    first_setup: &PresignedSetup,
    second_tx: &Transaction,
    second: &VaultFundingPlan,
    second_setup: &PresignedSetup,
    prior_oracle_nonce_pks: &[PublicKey],
) -> Result<(), TxError> {
    if let Some(name) = oracle_nonce_reused_leg(first_setup, second_setup, prior_oracle_nonce_pks) {
        return Err(TxError::InvalidKeys(format!(
            "{name} setup re-announces an oracle nonce point an \
             earlier generation of this pair already used; settling \
             this vault under it would reveal a second attestation \
             secret under one nonce and recover the oracle key, so \
             neither funding transaction may be broadcast"
        )));
    }
    verify_final_funding_setup_pair(
        first_tx,
        first,
        first_setup,
        second_tx,
        second,
        second_setup,
    )
}

/// Pre-broadcast gate for the WP6 roll pair and the reopened
/// vaults' pre-signed exits together. A roll is the reopened
/// vault's funding transaction: output 0 is the new class total
/// aggregate output, so the funding invariant — never fund the
/// 2-of-2 without its exits already pre-signed against that
/// exact outpoint — applies again at the roll. Neither existing
/// gate could see the binding: the roll pair gate returns the
/// reopened terms but never sees their setups, and the setup
/// pair gate accepts any distinct outpoints it cannot prove
/// exist, so a reopened SATUSD grid pre-signed against the
/// SATEUR roll's output (and vice versa), or against the
/// withdrawal output instead of the reopened vault, passed
/// every gate. Both reopened vaults share one aggregate key, so
/// the swapped output carries the right script — only the
/// amount differs (202,020 vs 218,180 sats at the +10% step) —
/// and the BIP 341 sighash commits to the prevout amount, so
/// every reopened CET and refund would fail at consensus with
/// the rolled collateral locked and no protocol exit, only a
/// cooperative re-sign either party could refuse. The rolls
/// pass `verify_signed_roll_pair`, each reopened setup spends
/// output 0 of its own leg's roll transaction, and the setups
/// pass `verify_presigned_setup_pair` against the reopened
/// terms the rolls re-derive — so a setup built for other
/// reopened terms (another entry price or `created_at`, hence
/// another vault id) is refused too. Run before either roll is
/// broadcast. Returns both reopened terms, in the order the
/// legs were handed in. Broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_signed_roll_setup_pair(
    first_roll_tx: &Transaction,
    first_roll: &VaultRollPlan,
    first_setup: &PresignedSetup,
    second_roll_tx: &Transaction,
    second_roll: &VaultRollPlan,
    second_setup: &PresignedSetup,
) -> Result<(VaultTerms, VaultTerms), TxError> {
    let (first_reopened, second_reopened) =
        verify_signed_roll_pair(first_roll_tx, first_roll, second_roll_tx, second_roll)?;
    check_setup_spends_funding_output("first", first_setup, first_roll_tx.compute_txid())?;
    check_setup_spends_funding_output("second", second_setup, second_roll_tx.compute_txid())?;
    verify_presigned_setup_pair(&first_reopened, first_setup, &second_reopened, second_setup)?;
    Ok((first_reopened, second_reopened))
}

/// Cross-generation oracle-nonce freshness gate for the WP6 roll:
/// `verify_signed_roll_setup_pair` plus the rule that neither
/// reopened setup may announce an oracle nonce point any earlier
/// generation of this pair already used. The setup pair gate only
/// compares the two reopened legs with each other, so a reopened
/// vault re-announcing the settled vault's oracle nonce passed
/// every gate. That is the same key-recovery hole the pair gate
/// closes within one generation, one generation later: the
/// settled vault's attestation revealed `s_1 = k + e_1*x` under
/// nonce `k`, the reopened vault's outcome message binds a
/// different vault id, so its attestation would reveal
/// `s_2 = k + e_2*x` with `e_1 != e_2`, and
/// `x = (s_1 - s_2) / (e_1 - e_2)` recovers the oracle key —
/// anyone holding it can then attest any outcome for either
/// reopened vault. The WP3 used-nonce registry would instead
/// refuse the second reveal, stranding the reopened vault on its
/// refund timelock; either way the roll must not be broadcast.
/// `prior_oracle_nonce_pks` is every oracle nonce point announced
/// for earlier generations of this pair (both legs, every roll so
/// far); the check is deliberately conservative — a point is
/// refused even if it was announced under a different oracle key,
/// because a fresh nonce is always available and Phase 1 is one
/// oracle. The freshness check runs before the roll/setup gate so
/// a reused nonce is named as such, not masked by a later error.
/// Run before either roll is broadcast. Returns both reopened
/// terms, in the order the legs were handed in. Broadcasts
/// nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_signed_roll_setup_pair_fresh(
    first_roll_tx: &Transaction,
    first_roll: &VaultRollPlan,
    first_setup: &PresignedSetup,
    second_roll_tx: &Transaction,
    second_roll: &VaultRollPlan,
    second_setup: &PresignedSetup,
    prior_oracle_nonce_pks: &[PublicKey],
) -> Result<(VaultTerms, VaultTerms), TxError> {
    if let Some(name) = oracle_nonce_reused_leg(first_setup, second_setup, prior_oracle_nonce_pks) {
        return Err(TxError::InvalidKeys(format!(
            "{name} reopened setup re-announces an oracle nonce \
             point an earlier generation of this pair already \
             used; settling the reopened vault under it would \
             reveal a second attestation secret under one nonce \
             and recover the oracle key, so neither roll may be \
             broadcast"
        )));
    }
    verify_signed_roll_setup_pair(
        first_roll_tx,
        first_roll,
        first_setup,
        second_roll_tx,
        second_roll,
        second_setup,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cet::cet_payout;
    use crate::terms::tests::{
        satbrl_prototype, sateur_prototype, satusd_1_5x_prototype, satusd_prototype,
    };
    use bitcoin::consensus::encode::serialize;
    use bitcoin::hashes::sha256d;
    use bitcoin::Txid;
    use secp256k1::Secp256k1;
    use std::str::FromStr;

    fn secret(byte: u8) -> SecretKey {
        let mut b = [0u8; 32];
        b[31] = byte;
        SecretKey::from_byte_array(b).expect("valid test secret")
    }

    fn pubkey_of(sk: &SecretKey) -> PublicKey {
        PublicKey::from_secret_key(&Secp256k1::new(), sk)
    }

    fn xonly_from_hex(s: &str) -> XOnlyPublicKey {
        let bytes: [u8; 32] = hex::decode(s)
            .expect("fixed hex")
            .try_into()
            .expect("32 bytes");
        XOnlyPublicKey::from_byte_array(bytes).expect("fixed x-only key")
    }

    fn hex32(s: &str) -> [u8; 32] {
        hex::decode(s)
            .expect("fixed hex")
            .try_into()
            .expect("32 bytes")
    }

    /// BIP 341 wallet test vector, first entry (key-path-only,
    /// `scriptTree: null`). Source: bitcoin/bips
    /// `bip-0341/wallet-test-vectors.json`.
    const VECTOR_INTERNAL: &str =
        "d6889cb081036e0faefa3a35157ad71086b123b2b144b649798b494c300a961d";
    const VECTOR_TWEAK: &str = "b86e7be8f39bab32a6f2c0443abbc210f0edac0e2c53d501b36b64437d9c6c70";
    const VECTOR_TWEAKED: &str = "53a1f6e454df1aa2776a2814a721372d6258050de330b3c6d10ee8f4e0dda343";
    const VECTOR_SCRIPT_PUBKEY: &str =
        "512053a1f6e454df1aa2776a2814a721372d6258050de330b3c6d10ee8f4e0dda343";
    const VECTOR_MAINNET_ADDRESS: &str =
        "bc1p2wsldez5mud2yam29q22wgfh9439spgduvct83k3pm50fcxa5dps59h4z5";

    /// Canonical funding outpoint for the tests: a fixed fake txid
    /// (the CETs here are built offline and never broadcast).
    fn funding_outpoint() -> OutPoint {
        OutPoint::new(
            Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xab; 32])),
            0,
        )
    }

    /// The +10% §3.3 CET of one vault as a transaction: fee 0, so the
    /// outputs are exactly the §3.3 row.
    fn plus_ten_percent_cet(terms: &VaultTerms) -> (Transaction, TxOut) {
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let funding = funding_txout(terms, &internal).expect("funding output works");
        let payout = cet_payout(terms, 120).expect("step 120 exists");
        let tx = cet_tx(
            funding_outpoint(),
            &funding,
            &payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            0,
        )
        .expect("CET builds");
        (tx, funding)
    }

    /// Independent BIP 341 sighash: the tagged hash "TapSighash" over
    /// the preimage the BIP specifies for a key-path spend with
    /// SIGHASH_DEFAULT, built from the transaction's consensus
    /// serialization — no sighash code from the `bitcoin` crate is
    /// used, so agreement with `cet_sighash` cross-checks the crate.
    fn manual_taproot_sighash(tx: &Transaction, prevout: &TxOut) -> [u8; 32] {
        let mut preimage = Vec::new();
        preimage.push(0u8); // epoch
        preimage.push(0u8); // hash_type = SIGHASH_DEFAULT
        preimage.extend_from_slice(&serialize(&tx.version));
        preimage.extend_from_slice(&serialize(&tx.lock_time));
        // sha_prevouts: SHA256 of the concatenation of all input outpoints.
        let mut prevouts = Vec::new();
        for input in &tx.input {
            prevouts.extend_from_slice(&serialize(&input.previous_output));
        }
        preimage.extend_from_slice(&Sha256::digest(&prevouts));
        // sha_amounts: SHA256 of the concatenation of all spent amounts.
        let mut amounts = Vec::new();
        amounts.extend_from_slice(&serialize(&prevout.value));
        preimage.extend_from_slice(&Sha256::digest(&amounts));
        // sha_scriptpubkeys: SHA256 of the concatenation of all spent
        // scriptPubKeys, each serialized as a script (compact-size prefix).
        let mut spks = Vec::new();
        spks.extend_from_slice(&serialize(&prevout.script_pubkey));
        preimage.extend_from_slice(&Sha256::digest(&spks));
        // sha_sequences: SHA256 of the concatenation of all input sequences.
        let mut seqs = Vec::new();
        for input in &tx.input {
            seqs.extend_from_slice(&serialize(&input.sequence));
        }
        preimage.extend_from_slice(&Sha256::digest(&seqs));
        // sha_outputs: SHA256 of the concatenation of all outputs.
        let mut outputs = Vec::new();
        for output in &tx.output {
            outputs.extend_from_slice(&serialize(output));
        }
        preimage.extend_from_slice(&Sha256::digest(&outputs));
        preimage.push(0u8); // spend_type: key-path, no annex
        preimage.extend_from_slice(&0u32.to_le_bytes()); // input index
        tagged_hash("TapSighash", &preimage)
    }

    #[test]
    fn bip341_key_path_only_vector() {
        let internal = xonly_from_hex(VECTOR_INTERNAL);

        // The tweak itself reproduces the vector's intermediary value.
        assert_eq!(tap_tweak(&internal.serialize()), hex32(VECTOR_TWEAK));

        // Both tweak implementations reproduce the vector's output key.
        let expected = xonly_from_hex(VECTOR_TWEAKED);
        let secp = Secp256k1::new();
        assert_eq!(
            taproot_output_key_manual(&secp, &internal).expect("manual tweak works"),
            expected,
            "manual tweak must match the BIP 341 vector"
        );
        assert_eq!(
            taproot_output_key(&internal).expect("bitcoin-crate tweak works"),
            expected,
            "bitcoin-crate tweak must match the BIP 341 vector"
        );

        // The mainnet address and scriptPubKey reproduce the vector.
        let address = funding_address(&internal, Network::Bitcoin).expect("address works");
        assert_eq!(address.to_string(), VECTOR_MAINNET_ADDRESS);
        assert_eq!(
            hex::encode(address.script_pubkey().as_bytes()),
            VECTOR_SCRIPT_PUBKEY,
            "scriptPubKey is OP_1 <32-byte output key>"
        );
    }

    #[test]
    fn all_three_tweak_paths_agree_on_the_musig_aggregate_both_vaults() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let user_pk = pubkey_of(&secret(1));
            let hp_pk = pubkey_of(&secret(2));
            let internal = aggregate_internal_key(&user_pk, &hp_pk).expect("aggregate works");

            // Manual and bitcoin-crate tweaks agree.
            let secp = Secp256k1::new();
            let manual = taproot_output_key_manual(&secp, &internal).expect("manual tweak works");
            let via_crate = taproot_output_key(&internal).expect("bitcoin-crate tweak works");
            assert_eq!(manual, via_crate, "manual and crate tweaks must agree");
            assert_ne!(manual, internal, "tweaking must change the key");

            // The musig2 tweaked aggregate is the same output key: the
            // signing context spends exactly the funding output built here.
            let tweaked_bytes = tweaked_aggregate_pubkey(&user_pk, &hp_pk).expect("tweak works");
            assert_eq!(
                &tweaked_bytes[1..],
                manual.serialize(),
                "musig2 tweaked aggregate must equal the Taproot output key"
            );
            // And the funding scriptPubKey commits to that same key.
            let funding = funding_txout(&terms, &internal).expect("funding works");
            assert_eq!(
                hex::encode(funding.script_pubkey.as_bytes()),
                format!("5120{}", hex::encode(manual.serialize())),
                "funding output is OP_1 <tweaked output key>"
            );
        }
    }

    #[test]
    fn funding_address_is_signet_bech32m_and_round_trips_both_vaults() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            let signet = funding_address(&internal, Network::Signet).expect("address works");
            let signet_str = signet.to_string();
            assert!(
                signet_str.starts_with("tb1p"),
                "Signet P2TR address starts tb1p"
            );
            assert_eq!(signet_str.len(), 62, "bech32m P2TR address is 62 chars");

            // The same vault on mainnet differs only in the human-readable part.
            let mainnet = funding_address(&internal, Network::Bitcoin).expect("address works");
            assert!(mainnet.to_string().starts_with("bc1p"));
            assert_eq!(
                signet.script_pubkey().as_bytes(),
                mainnet.script_pubkey().as_bytes(),
                "the witness program is network-independent; only the hrp changes"
            );

            // The address parses back to the same scriptPubKey.
            let parsed = Address::from_str(&signet_str)
                .expect("address parses")
                .assume_checked();
            assert_eq!(parsed.script_pubkey(), signet.script_pubkey());

            // The scriptPubKey is a v1 witness program: OP_1 + 32 bytes.
            let spk = signet.script_pubkey();
            assert_eq!(spk.as_bytes()[0], 0x51, "OP_1");
            assert_eq!(spk.as_bytes()[1], 0x20, "32-byte push");
            assert_eq!(spk.as_bytes().len(), 34);

            // The two vaults share parties but differ in terms, so
            // their funding values differ (222,222 vs 240,000 sats)
            // while the aggregate key — and therefore the address —
            // is the same: the address commits to the parties, not to
            // the amounts. The funding outputs differ in value only.
            let funding = funding_txout(&terms, &internal).expect("funding works");
            assert_eq!(funding.value.to_sat(), terms.total_sats());
        }
    }

    #[test]
    fn cet_tx_plus_ten_percent_row_matches_section_3_3_both_vaults() {
        for (terms, user, hp) in [
            (satusd_prototype(), 101_010u64, 121_212u64),
            (sateur_prototype(), 109_091u64, 130_909u64),
        ] {
            let (tx, funding) = plus_ten_percent_cet(&terms);

            assert_eq!(tx.version, Version(2));
            assert_eq!(tx.lock_time, LockTime::ZERO);
            assert_eq!(tx.input.len(), 1);
            assert_eq!(tx.input[0].previous_output, funding_outpoint());
            assert_eq!(tx.input[0].sequence, Sequence::MAX);
            assert!(tx.input[0].script_sig.is_empty());
            assert!(tx.input[0].witness.is_empty());

            // Fee 0: the outputs are exactly the §3.3 row.
            assert_eq!(tx.output.len(), 2);
            assert_eq!(tx.output[0].value.to_sat(), user);
            assert_eq!(tx.output[1].value.to_sat(), hp);
            // Conservation: outputs sum to the funding value.
            let out_sum: u64 = tx.output.iter().map(|o| o.value.to_sat()).sum();
            assert_eq!(out_sum, funding.value.to_sat());
            assert_eq!(out_sum, terms.total_sats());

            // The payout outputs are P2TR to each party's own key.
            assert_eq!(
                tx.output[0].script_pubkey,
                payout_script_pubkey(&terms.user_pubkey).expect("user payout output works")
            );
            assert_eq!(
                tx.output[1].script_pubkey,
                payout_script_pubkey(&terms.hp_pubkey).expect("hp payout output works")
            );
        }
    }

    #[test]
    fn cet_tx_fee_comes_from_the_hp_share_both_vaults() {
        for (terms, user, hp) in [
            (satusd_prototype(), 101_010u64, 121_212u64),
            (sateur_prototype(), 109_091u64, 130_909u64),
        ] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            let funding = funding_txout(&terms, &internal).expect("funding works");
            let payout = cet_payout(&terms, 120).expect("step 120 exists");

            // A 1,000-sat fee leaves the user's output untouched.
            let tx = cet_tx(
                funding_outpoint(),
                &funding,
                &payout,
                &terms.user_pubkey,
                &terms.hp_pubkey,
                1_000,
            )
            .expect("CET builds with a fee");
            assert_eq!(tx.output[0].value.to_sat(), user);
            assert_eq!(tx.output[1].value.to_sat(), hp - 1_000);
            let out_sum: u64 = tx.output.iter().map(|o| o.value.to_sat()).sum();
            assert_eq!(out_sum + 1_000, funding.value.to_sat());
        }
    }

    #[test]
    fn cet_tx_rejects_a_dust_user_output_and_a_bad_payout() {
        let terms = satusd_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let funding = funding_txout(&terms, &internal).expect("funding works");
        let payout = cet_payout(&terms, 120).expect("step 120 exists");

        // A fee above the HP's share is no longer an error by
        // itself -- refusing it was the floor deadlock (audit
        // C1/P0-1): the CET becomes single-output and the user
        // pays the shortfall. What still refuses is a fee that
        // would leave the user's own output below dust.
        let single = cet_tx(
            funding_outpoint(),
            &funding,
            &payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            121_213,
        )
        .expect("fee above the HP share builds single-output");
        assert_eq!(single.output.len(), 1);
        assert_eq!(
            single.output[0].value.to_sat(),
            terms.total_sats() - 121_213
        );
        assert!(cet_tx(
            funding_outpoint(),
            &funding,
            &payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            terms.total_sats() - P2TR_DUST_SATS + 1,
        )
        .is_err());
        // A payout that does not sum to the funding value is rejected.
        let mut bad = payout;
        bad.user_sats += 1;
        assert!(cet_tx(
            funding_outpoint(),
            &funding,
            &bad,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            0,
        )
        .is_err());
    }

    #[test]
    fn section_3_3_cets_conserve_both_vaults() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            let funding = funding_txout(&terms, &internal).expect("funding works");
            // Steps for the §3.3 rows plus +30% (160): -10% (80),
            // +10% (120), floor (0), cap (300), +30% (160).
            for step in [80u32, 120, 0, 300, 160] {
                let payout = cet_payout(&terms, step).expect("step exists");
                let tx = cet_tx(
                    funding_outpoint(),
                    &funding,
                    &payout,
                    &terms.user_pubkey,
                    &terms.hp_pubkey,
                    0,
                )
                .expect("CET builds");
                assert_eq!(tx.output[0].value.to_sat(), payout.user_sats);
                if step == 0 {
                    // Floor: no zero-value HP output (audit C1/P0-1);
                    // with fee 0 the single output is the whole 2C.
                    assert_eq!(tx.output.len(), 1);
                } else {
                    assert_eq!(tx.output[1].value.to_sat(), payout.hp_sats);
                }
                let out_sum: u64 = tx.output.iter().map(|o| o.value.to_sat()).sum();
                assert_eq!(out_sum, terms.total_sats(), "step {step}");
            }
        }
    }

    #[test]
    fn sighash_matches_the_manual_bip341_preimage_both_vaults() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let (tx, funding) = plus_ten_percent_cet(&terms);
            let via_crate = cet_sighash(&tx, &funding).expect("sighash works");
            let manual = manual_taproot_sighash(&tx, &funding);
            assert_eq!(
                via_crate, manual,
                "the bitcoin crate's sighash must equal the hand-built BIP 341 preimage"
            );
            // Deterministic: same transaction, same sighash.
            assert_eq!(
                via_crate,
                cet_sighash(&tx, &funding).expect("sighash works")
            );
        }
    }

    #[test]
    fn sighash_binds_the_cet_payouts_fee_and_funding_outpoint() {
        let terms = satusd_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let funding = funding_txout(&terms, &internal).expect("funding works");
        let (base_tx, _) = plus_ten_percent_cet(&terms);
        let base = cet_sighash(&base_tx, &funding).expect("sighash works");

        // A different CET step (different payouts) has a different sighash.
        let other_payout = cet_payout(&terms, 80).expect("-10% CET");
        let other_tx = cet_tx(
            funding_outpoint(),
            &funding,
            &other_payout,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            0,
        )
        .expect("CET builds");
        assert_ne!(
            base,
            cet_sighash(&other_tx, &funding).expect("sighash works")
        );

        // The same CET with a fee has a different sighash.
        let fee_tx = cet_tx(
            funding_outpoint(),
            &funding,
            &cet_payout(&terms, 120).expect("step 120 exists"),
            &terms.user_pubkey,
            &terms.hp_pubkey,
            1_000,
        )
        .expect("CET builds");
        assert_ne!(base, cet_sighash(&fee_tx, &funding).expect("sighash works"));

        // The same CET spending a different funding outpoint differs.
        let moved = cet_tx(
            OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xcd; 32])),
                1,
            ),
            &funding,
            &cet_payout(&terms, 120).expect("step 120 exists"),
            &terms.user_pubkey,
            &terms.hp_pubkey,
            0,
        )
        .expect("CET builds");
        assert_ne!(base, cet_sighash(&moved, &funding).expect("sighash works"));

        // The same CET on the other vault (different funding value and
        // payout outputs) has a different sighash.
        let eur = sateur_prototype();
        let (eur_tx, eur_funding) = plus_ten_percent_cet(&eur);
        assert_ne!(
            base,
            cet_sighash(&eur_tx, &eur_funding).expect("sighash works")
        );
    }

    #[test]
    fn adaptor_round_trip_on_the_real_sighash_both_vaults() {
        for (terms, user, hp) in [
            (satusd_prototype(), 101_010u64, 121_212u64),
            (sateur_prototype(), 109_091u64, 130_909u64),
        ] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            let funding = funding_txout(&terms, &internal).expect("funding works");
            let payout = cet_payout(&terms, 120).expect("step 120 exists");

            let (tx, sig) = sign_cet_tx_adaptor(
                &secret(1),
                &secret(2),
                &secret(3),
                &terms,
                &payout,
                funding_outpoint(),
                &funding,
                0,
                [0x11; 32],
                [0x22; 32],
            )
            .expect("adaptor signing works");
            assert_eq!(tx.output[0].value.to_sat(), user);
            assert_eq!(tx.output[1].value.to_sat(), hp);

            let sighash = cet_sighash(&tx, &funding).expect("sighash works");
            let tweaked_bytes =
                tweaked_aggregate_pubkey(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                    .expect("tweaked key works");
            let tweaked_pk = PublicKey::from_slice(&tweaked_bytes).expect("valid tweaked key");
            let oracle_pk = pubkey_of(&secret(3));

            // The adaptor signature verifies against the tweaked aggregate
            // key (the Taproot output key), the real sighash, and the
            // oracle adaptor point.
            crate::adaptor::verify_cet_adaptor(&tweaked_pk, &sig, &sighash, &oracle_pk)
                .expect("adaptor verifies over the sighash");

            // Adapting with the oracle secret yields a valid Schnorr
            // signature over the sighash under the tweaked key — a valid
            // key-path witness for the CET.
            let adapted = crate::adaptor::adapt_cet_signature(&sig, &secret(3))
                .expect("adapts with the secret");
            crate::adaptor::verify_cet_signature(&tweaked_pk, &adapted, &sighash)
                .expect("adapted signature verifies over the sighash");

            // The pair reveals the oracle secret, as in the prototype flow.
            assert_eq!(
                crate::adaptor::reveal_oracle_secret(&sig, &adapted),
                Some(secret(3).secret_bytes())
            );
        }
    }

    #[test]
    fn wrong_oracle_secret_does_not_adapt_the_real_sighash() {
        let terms = satusd_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let funding = funding_txout(&terms, &internal).expect("funding works");
        let payout = cet_payout(&terms, 120).expect("step 120 exists");
        let (tx, sig) = sign_cet_tx_adaptor(
            &secret(1),
            &secret(2),
            &secret(3),
            &terms,
            &payout,
            funding_outpoint(),
            &funding,
            0,
            [0x11; 32],
            [0x22; 32],
        )
        .expect("signs");
        let sighash = cet_sighash(&tx, &funding).expect("sighash works");
        let tweaked_bytes =
            tweaked_aggregate_pubkey(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("tweaked key works");
        let tweaked_pk = PublicKey::from_slice(&tweaked_bytes).expect("valid tweaked key");
        // Adapting with a different secret produces a signature that
        // does not verify over the sighash under the tweaked key.
        let wrong = crate::adaptor::adapt_cet_signature(&sig, &secret(4))
            .expect("adapt returns a signature");
        assert!(crate::adaptor::verify_cet_signature(&tweaked_pk, &wrong, &sighash).is_err());
    }

    /// A P2WPKH wallet output (the `tb1q…` shape of the WP1 wallets)
    /// holding `sats`, as a funding input from a fixed fake txid.
    fn wallet_input(tag: u8, vout: u32, sats: u64) -> FundingInput {
        let hash = bitcoin::WPubkeyHash::from_byte_array([tag; 20]);
        FundingInput {
            outpoint: OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([tag; 32])),
                vout,
            ),
            txout: TxOut {
                value: Amount::from_sat(sats),
                script_pubkey: ScriptBuf::new_p2wpkh(&hash),
            },
        }
    }

    fn change_script(tag: u8) -> ScriptBuf {
        ScriptBuf::new_p2wpkh(&bitcoin::WPubkeyHash::from_byte_array([tag; 20]))
    }

    #[test]
    fn funding_psbt_both_vaults_conserves_and_fixes_output_zero() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            // Each side offers one UTXO above collateral + its 500-sat
            // fee share; the excess returns as that side's change.
            let user_in = wallet_input(0x11, 0, terms.collateral_sats + 10_500);
            let hp_in = wallet_input(0x22, 1, terms.collateral_sats + 20_500);
            let psbt = funding_psbt(
                &terms,
                &internal,
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
            .expect("funding PSBT builds");

            let tx = &psbt.unsigned_tx;
            assert_eq!(tx.version, Version(2));
            assert_eq!(tx.lock_time, LockTime::ZERO);
            // User inputs first, then HP; final sequence (no RBF — a
            // replacement would invalidate the pre-signed CETs).
            assert_eq!(tx.input.len(), 2);
            assert_eq!(tx.input[0].previous_output, user_in.outpoint);
            assert_eq!(tx.input[1].previous_output, hp_in.outpoint);
            assert!(tx.input.iter().all(|i| i.sequence == Sequence::MAX));
            assert!(tx.input.iter().all(|i| i.witness.is_empty()));
            // Output 0 is the funding output the CETs spend: 2*C to
            // the vault key. Then user change, then HP change.
            assert_eq!(tx.output.len(), 3);
            assert_eq!(tx.output[0].value.to_sat(), terms.total_sats());
            assert_eq!(
                tx.output[0],
                funding_txout(&terms, &internal).expect("funding output works")
            );
            assert_eq!(tx.output[1].value.to_sat(), 10_000);
            assert_eq!(tx.output[1].script_pubkey, change_script(0x33));
            assert_eq!(tx.output[2].value.to_sat(), 20_000);
            assert_eq!(tx.output[2].script_pubkey, change_script(0x44));
            // Each PSBT input carries its witness UTXO (BIP 174), and
            // the PSBT fee is exactly the two stated shares.
            assert_eq!(psbt.inputs[0].witness_utxo.as_ref(), Some(&user_in.txout));
            assert_eq!(psbt.inputs[1].witness_utxo.as_ref(), Some(&hp_in.txout));
            assert_eq!(psbt.fee().expect("fee computes").to_sat(), 1_000);
            // Serializes as a PSBT (magic `psbt\xff`) for the wallets.
            assert_eq!(&psbt.serialize()[..5], b"psbt\xff");
        }
    }

    #[test]
    fn funding_psbt_exact_inputs_omit_change_and_accept_many_inputs() {
        let terms = sateur_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        // User: two faucet-sized UTXOs summing to collateral + fee
        // exactly (120,000 + 500) — no change output. HP: one exact.
        let psbt = funding_psbt(
            &terms,
            &internal,
            &[wallet_input(0x11, 0, 60_250), wallet_input(0x12, 0, 60_250)],
            &[wallet_input(0x22, 0, 120_500)],
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("exact funding builds");
        assert_eq!(psbt.unsigned_tx.input.len(), 3);
        assert_eq!(psbt.unsigned_tx.output.len(), 1);
        assert_eq!(psbt.unsigned_tx.output[0].value.to_sat(), 240_000);
        assert_eq!(psbt.fee().expect("fee computes").to_sat(), 1_000);
    }

    #[test]
    fn funding_psbt_refuses_a_short_side_even_if_the_other_overfunds() {
        let terms = satusd_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        // User is 1 sat short of collateral + fee; HP offers double.
        // The vault is C + C: HP overfunding must not cover the user.
        let err = funding_psbt(
            &terms,
            &internal,
            &[wallet_input(0x11, 0, 111_111 + 499)],
            &[wallet_input(0x22, 0, 500_000)],
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect_err("short side refused");
        assert!(err.to_string().contains("user inputs total"), "{err}");
        // An empty side is refused too.
        assert!(funding_psbt(
            &terms,
            &internal,
            &[],
            &[wallet_input(0x22, 0, 500_000)],
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .is_err());
    }

    #[test]
    fn funding_psbt_refuses_the_same_utxo_offered_twice() {
        let terms = satusd_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        // One UTXO big enough for both sides, offered by both: counted
        // twice it would "fund" the vault while spending once.
        let shared = wallet_input(0x11, 0, 500_000);
        let err = funding_psbt(
            &terms,
            &internal,
            std::slice::from_ref(&shared),
            std::slice::from_ref(&shared),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect_err("duplicate UTXO refused");
        assert!(err.to_string().contains("more than once"), "{err}");
    }

    #[test]
    fn funding_psbt_refuses_dust_change_and_non_segwit_inputs() {
        let terms = satusd_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        // Change of 100 sats to a P2WPKH script is below the 294-sat
        // dust threshold: the funding tx would not relay.
        let err = funding_psbt(
            &terms,
            &internal,
            &[wallet_input(0x11, 0, 111_111 + 500 + 100)],
            &[wallet_input(0x22, 0, 111_111 + 500)],
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect_err("dust change refused");
        assert!(err.to_string().contains("dust"), "{err}");
        // A legacy P2PKH input cannot ride in a witness-UTXO PSBT.
        let legacy = FundingInput {
            outpoint: wallet_input(0x11, 0, 200_000).outpoint,
            txout: TxOut {
                value: Amount::from_sat(200_000),
                script_pubkey: ScriptBuf::new_p2pkh(&bitcoin::PubkeyHash::from_byte_array(
                    [0x11; 20],
                )),
            },
        };
        assert!(funding_psbt(
            &terms,
            &internal,
            &[legacy],
            &[wallet_input(0x22, 0, 111_111 + 500)],
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .is_err());
        // Change back into the vault key itself is refused: it would
        // lock as a second, unaccounted output to the aggregate.
        let funding_script = funding_txout(&terms, &internal)
            .expect("funding output works")
            .script_pubkey;
        assert!(funding_psbt(
            &terms,
            &internal,
            &[wallet_input(0x11, 0, 200_000)],
            &[wallet_input(0x22, 0, 111_111 + 500)],
            &funding_script,
            &change_script(0x44),
            500,
            500,
        )
        .is_err());
    }

    #[test]
    fn verify_funding_psbt_accepts_received_psbt_no_secrets() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            let user_in = wallet_input(0x11, 0, terms.collateral_sats + 10_500);
            let hp_in = wallet_input(0x22, 1, terms.collateral_sats + 20_500);
            let psbt = funding_psbt(
                &terms,
                &internal,
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
            .expect("funding PSBT builds");
            // The receiving party holds no secrets: terms, the agreed
            // inputs, change scripts, and fee shares are all public.
            // A serialize/deserialize round trip (the bytes actually
            // handed over) verifies too.
            let received = Psbt::deserialize(&psbt.serialize()).expect("PSBT round-trips");
            verify_funding_psbt(
                &received,
                &terms,
                &internal,
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
            .expect("received funding PSBT verifies");
            // One side may pay the whole fee; zero in total may not
            // be built (or verified) at all.
            assert!(funding_psbt(
                &terms,
                &internal,
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                0,
                0,
            )
            .is_err());
        }
    }

    #[test]
    fn verify_funding_psbt_refuses_tampered_psbts() {
        let terms = sateur_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let user_in = wallet_input(0x11, 0, terms.collateral_sats + 10_500);
        let hp_in = wallet_input(0x22, 1, terms.collateral_sats + 20_500);
        let agreed = funding_psbt(
            &terms,
            &internal,
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("funding PSBT builds");
        let verify = |psbt: &Psbt| {
            verify_funding_psbt(
                psbt,
                &terms,
                &internal,
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
        };
        assert!(verify(&agreed).is_ok());
        // Change redirected to another script.
        let mut tampered = agreed.clone();
        tampered.unsigned_tx.output[1].script_pubkey = change_script(0x55);
        assert!(verify(&tampered).is_err());
        // One satoshi shaved off the change into the fee.
        let mut tampered = agreed.clone();
        tampered.unsigned_tx.output[1].value = Amount::from_sat(9_999);
        assert!(verify(&tampered).is_err());
        // An extra output appended.
        let mut tampered = agreed.clone();
        tampered.unsigned_tx.output.push(TxOut {
            value: Amount::from_sat(1_000),
            script_pubkey: change_script(0x55),
        });
        tampered.outputs.push(Default::default());
        assert!(verify(&tampered).is_err());
        // RBF signalling: a replacement funding tx would change the
        // txid and invalidate every pre-signed CET.
        let mut tampered = agreed.clone();
        tampered.unsigned_tx.input[0].sequence = Sequence(0xFFFFFFFD);
        assert!(verify(&tampered).is_err());
        // Inputs swapped (HP first).
        let mut tampered = agreed.clone();
        tampered.unsigned_tx.input.swap(0, 1);
        tampered.inputs.swap(0, 1);
        assert!(verify(&tampered).is_err());
        // Witness UTXO amount inflated: the fee a signer computes
        // from the PSBT would lie about what is being spent.
        let mut tampered = agreed.clone();
        tampered.inputs[0]
            .witness_utxo
            .as_mut()
            .expect("witness UTXO")
            .value = Amount::from_sat(terms.collateral_sats + 110_500);
        assert!(verify(&tampered).is_err());
        // A sighash type asking the wallet to sign less than the
        // whole transaction.
        let mut tampered = agreed.clone();
        tampered.inputs[0].sighash_type =
            Some(bitcoin::sighash::EcdsaSighashType::SinglePlusAnyoneCanPay.into());
        assert!(verify(&tampered).is_err());
        // An unknown global key-value riding along.
        let mut tampered = agreed.clone();
        tampered.unknown.insert(
            bitcoin::psbt::raw::Key {
                type_value: 0x99,
                key: vec![0x01],
            },
            vec![0x02],
        );
        assert!(verify(&tampered).is_err());
        // Agreed fee shares the PSBT does not match.
        assert!(verify_funding_psbt(
            &agreed,
            &terms,
            &internal,
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            501,
            500,
        )
        .is_err());
    }

    /// A P2WPKH funding input owned by `sk`, and a P2TR one: the two
    /// wallet shapes the final-funding gate verifies.
    fn owned_p2wpkh_input(sk: &SecretKey, tag: u8, sats: u64) -> FundingInput {
        let pk = pubkey_of(sk).serialize();
        FundingInput {
            outpoint: OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([tag; 32])),
                0,
            ),
            txout: TxOut {
                value: Amount::from_sat(sats),
                script_pubkey: ScriptBuf::new_p2wpkh(&bitcoin::WPubkeyHash::from_byte_array(
                    hash160::Hash::hash(&pk).to_byte_array(),
                )),
            },
        }
    }

    fn owned_p2tr_input(sk: &SecretKey, tag: u8, sats: u64) -> FundingInput {
        FundingInput {
            outpoint: OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([tag; 32])),
                1,
            ),
            txout: TxOut {
                value: Amount::from_sat(sats),
                script_pubkey: payout_script_pubkey(&pubkey_of(sk).serialize())
                    .expect("payout script works"),
            },
        }
    }

    /// Sign input 0 as P2WPKH under `user_sk` and input 1 as P2TR
    /// key-path under `hp_sk`, the way the two wallets + finalizer
    /// would hand the transaction back.
    fn sign_final_funding(
        tx: &mut Transaction,
        user_in: &FundingInput,
        hp_in: &FundingInput,
        user_sk: &SecretKey,
        hp_sk: &SecretKey,
    ) {
        let secp = Secp256k1::new();
        let prevouts = vec![user_in.txout.clone(), hp_in.txout.clone()];
        let mut cache = SighashCache::new(&*tx);
        let user_pk = pubkey_of(user_sk).serialize();
        let sighash = cache
            .p2wpkh_signature_hash(
                0,
                &user_in.txout.script_pubkey,
                user_in.txout.value,
                EcdsaSighashType::All,
            )
            .expect("BIP 143 sighash works");
        let sig = secp.sign_ecdsa(secp256k1::Message::from_digest(*sighash.as_ref()), user_sk);
        let mut sig_item = sig.serialize_der().to_vec();
        sig_item.push(0x01);
        let sighash = cache
            .taproot_key_spend_signature_hash(1, &Prevouts::All(&prevouts), TapSighashType::Default)
            .expect("BIP 341 sighash works");
        let keypair =
            Keypair::from_secret_key(&secp, &payout_secret(hp_sk).expect("payout secret works"));
        let sig = secp.sign_schnorr(sighash.as_ref(), &keypair);
        tx.input[0].witness = bitcoin::Witness::from_slice(&[sig_item, user_pk.to_vec()]);
        tx.input[1].witness = bitcoin::Witness::from_slice(&[sig.to_byte_array()]);
    }

    #[test]
    fn verify_final_funding_tx_accepts_wallet_signed_tx_both_vaults() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            let (user_sk, hp_sk) = (secret(11), secret(12));
            let user_in = owned_p2wpkh_input(&user_sk, 0x51, terms.collateral_sats + 10_500);
            let hp_in = owned_p2tr_input(&hp_sk, 0x52, terms.collateral_sats + 20_500);
            let mut tx = funding_psbt(
                &terms,
                &internal,
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
            .expect("funding PSBT builds")
            .unsigned_tx;
            let agreed_txid = tx.compute_txid();
            sign_final_funding(&mut tx, &user_in, &hp_in, &user_sk, &hp_sk);
            // Witnesses do not move the txid the CETs spend.
            assert_eq!(tx.compute_txid(), agreed_txid);
            verify_final_funding_tx(
                &tx,
                &terms,
                &internal,
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
            .expect("wallet-signed final funding tx verifies");
        }
    }

    #[test]
    fn verify_final_funding_tx_refuses_tampered_or_unsigned() {
        let terms = sateur_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let (user_sk, hp_sk) = (secret(11), secret(12));
        let user_in = owned_p2wpkh_input(&user_sk, 0x51, terms.collateral_sats + 10_500);
        let hp_in = owned_p2tr_input(&hp_sk, 0x52, terms.collateral_sats + 20_500);
        let unsigned = funding_psbt(
            &terms,
            &internal,
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("funding PSBT builds")
        .unsigned_tx;
        let check = |tx: &Transaction| {
            verify_final_funding_tx(
                tx,
                &terms,
                &internal,
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
        };
        let mut signed = unsigned.clone();
        sign_final_funding(&mut signed, &user_in, &hp_in, &user_sk, &hp_sk);
        assert!(check(&signed).is_ok());

        // Unsigned / half-signed: a finalizer that returned early.
        assert!(check(&unsigned).is_err());
        let mut half = signed.clone();
        half.input[1].witness = Default::default();
        assert!(check(&half).is_err());

        // Redirected change and a 1-sat fee shave: stripped tx no
        // longer equals the agreed one, txid would move.
        let mut redirected = signed.clone();
        redirected.output[1].script_pubkey = change_script(0x99);
        assert!(check(&redirected).is_err());
        let mut shaved = signed.clone();
        shaved.output[1].value -= Amount::from_sat(1);
        assert!(check(&shaved).is_err());
        // RBF sequence sneaked back in.
        let mut rbf = signed.clone();
        rbf.input[0].sequence = Sequence(0xfffffffd);
        assert!(check(&rbf).is_err());

        // Swapped witnesses, a foreign pubkey, and a weaker sighash
        // byte on an otherwise valid signature.
        let mut swapped = signed.clone();
        let w0 = swapped.input[0].witness.clone();
        swapped.input[0].witness = swapped.input[1].witness.clone();
        swapped.input[1].witness = w0;
        assert!(check(&swapped).is_err());
        let mut foreign = signed.clone();
        let foreign_pk = pubkey_of(&secret(13)).serialize();
        foreign.input[0].witness = bitcoin::Witness::from_slice(&[
            signed.input[0].witness[0].to_vec(),
            foreign_pk.to_vec(),
        ]);
        assert!(check(&foreign).is_err());
        let mut weak = signed.clone();
        let mut weak_sig = signed.input[0].witness[0].to_vec();
        *weak_sig.last_mut().expect("sig item nonempty") = 0x83;
        weak.input[0].witness =
            bitcoin::Witness::from_slice(&[weak_sig, signed.input[0].witness[1].to_vec()]);
        assert!(check(&weak).is_err());

        // A P2WSH funding input is refused as unsupported, never
        // waved through: build the agreed tx with one and sign
        // nothing — the gate must name the shape, not pass it.
        let mut wsh_in = owned_p2wpkh_input(&user_sk, 0x53, terms.collateral_sats + 10_500);
        wsh_in.txout.script_pubkey =
            ScriptBuf::new_p2wsh(&bitcoin::WScriptHash::from_byte_array([0x54; 32]));
        let wsh_tx = funding_psbt(
            &terms,
            &internal,
            std::slice::from_ref(&wsh_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("funding PSBT builds")
        .unsigned_tx;
        let err = verify_final_funding_tx(
            &wsh_tx,
            &terms,
            &internal,
            std::slice::from_ref(&wsh_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect_err("P2WSH input refused");
        assert!(err.to_string().contains("cannot verify"), "{err}");
    }

    #[test]
    fn funding_pair_gates_refuse_a_utxo_spent_by_both_vaults() {
        // WP5 funds SATUSD and SATEUR from the same two wallets.
        // Each leg below passes its single-vault gate on its own —
        // the shared user UTXO is counted once per transaction —
        // but both funding transactions spend it, so only one could
        // ever confirm. The pair gates must refuse what the
        // single-vault gates cannot see.
        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let (user_sk, hp_sk) = (secret(11), secret(12));
        let user_change = change_script(0x33);
        let hp_change = change_script(0x44);
        // One user UTXO big enough to fund either vault alone.
        let shared_user = owned_p2wpkh_input(&user_sk, 0x61, 200_000);
        let usd_hp = owned_p2tr_input(&hp_sk, 0x62, usd.collateral_sats + 20_500);
        let eur_hp = owned_p2tr_input(&hp_sk, 0x63, eur.collateral_sats + 20_500);
        let usd_plan = VaultFundingPlan {
            terms: &usd,
            internal: &internal,
            user_inputs: std::slice::from_ref(&shared_user),
            hp_inputs: std::slice::from_ref(&usd_hp),
            user_change_script: &user_change,
            hp_change_script: &hp_change,
            user_fee_sats: 500,
            hp_fee_sats: 500,
        };
        let eur_plan = VaultFundingPlan {
            terms: &eur,
            internal: &internal,
            user_inputs: std::slice::from_ref(&shared_user),
            hp_inputs: std::slice::from_ref(&eur_hp),
            user_change_script: &user_change,
            hp_change_script: &hp_change,
            user_fee_sats: 500,
            hp_fee_sats: 500,
        };
        let build = |plan: &VaultFundingPlan| {
            funding_psbt(
                plan.terms,
                plan.internal,
                plan.user_inputs,
                plan.hp_inputs,
                plan.user_change_script,
                plan.hp_change_script,
                plan.user_fee_sats,
                plan.hp_fee_sats,
            )
            .expect("funding PSBT builds")
        };
        let usd_psbt = build(&usd_plan);
        let eur_psbt = build(&eur_plan);
        // Premise: each leg verifies alone, txids differ.
        assert!(usd_plan.verify_psbt(&usd_psbt).is_ok());
        assert!(eur_plan.verify_psbt(&eur_psbt).is_ok());
        assert_ne!(
            usd_psbt.unsigned_tx.compute_txid(),
            eur_psbt.unsigned_tx.compute_txid()
        );
        let err = verify_funding_psbt_pair(&usd_psbt, &usd_plan, &eur_psbt, &eur_plan)
            .expect_err("shared UTXO refused at the PSBT pair gate");
        assert!(err.to_string().contains("both vaults"), "{err}");

        // Same double-spend, finalized and wallet-signed: each leg
        // passes the final gate alone, the pair gate refuses.
        let mut usd_tx = usd_psbt.unsigned_tx.clone();
        sign_final_funding(&mut usd_tx, &shared_user, &usd_hp, &user_sk, &hp_sk);
        let mut eur_tx = eur_psbt.unsigned_tx.clone();
        sign_final_funding(&mut eur_tx, &shared_user, &eur_hp, &user_sk, &hp_sk);
        assert!(usd_plan.verify_final_tx(&usd_tx).is_ok());
        assert!(eur_plan.verify_final_tx(&eur_tx).is_ok());
        assert!(verify_final_funding_tx_pair(&usd_tx, &usd_plan, &eur_tx, &eur_plan).is_err());

        // Clean pair: a distinct user UTXO for the EUR leg passes
        // both pair gates, PSBT and finalized.
        let eur_user = owned_p2wpkh_input(&user_sk, 0x64, 200_000);
        let eur_clean_plan = VaultFundingPlan {
            user_inputs: std::slice::from_ref(&eur_user),
            ..eur_plan
        };
        let eur_clean_psbt = build(&eur_clean_plan);
        verify_funding_psbt_pair(&usd_psbt, &usd_plan, &eur_clean_psbt, &eur_clean_plan)
            .expect("clean funding pair verifies");
        let mut eur_clean_tx = eur_clean_psbt.unsigned_tx.clone();
        sign_final_funding(&mut eur_clean_tx, &eur_user, &eur_hp, &user_sk, &hp_sk);
        verify_final_funding_tx_pair(&usd_tx, &usd_plan, &eur_clean_tx, &eur_clean_plan)
            .expect("clean finalized funding pair verifies");

        // The same vault named twice is not a pair.
        assert!(verify_funding_psbt_pair(&usd_psbt, &usd_plan, &usd_psbt, &usd_plan).is_err());

        // Chained leg: the EUR leg spending the USD leg's change
        // output (by txid) verifies alone but dies if the sibling
        // never confirms; the pair gate refuses it.
        let chained_user = FundingInput {
            outpoint: OutPoint::new(usd_psbt.unsigned_tx.compute_txid(), 1),
            txout: eur_user.txout.clone(),
        };
        let chained_plan = VaultFundingPlan {
            user_inputs: std::slice::from_ref(&chained_user),
            ..eur_plan
        };
        let chained_psbt = build(&chained_plan);
        assert!(chained_plan.verify_psbt(&chained_psbt).is_ok());
        let err = verify_funding_psbt_pair(&usd_psbt, &usd_plan, &chained_psbt, &chained_plan)
            .expect_err("chained funding leg refused");
        assert!(err.to_string().contains("sibling"), "{err}");
    }

    #[test]
    fn cet_size_is_measured_for_the_roll_cost_estimate_both_vaults() {
        // The plan's ~370 vB/roll on-chain estimate (§9) is a budget
        // figure; the CET leg is now measured, not estimated. This
        // test builds the +10% CET of each vault, adaptor-signs it,
        // adapts the signature with the oracle secret, and attaches
        // the resulting Schnorr signature as the key-path witness —
        // so the signed size is a real measurement of a spendable
        // CET, not a formula. The bands pin the shape: a future
        // change to the CET (extra inputs, different outputs) shows
        // up here. Both vaults have the same shape (1 key-path input,
        // 2 P2TR outputs), so both measure 137 / 154 vB.
        for (terms, user, hp) in [
            (satusd_prototype(), 101_010u64, 121_212u64),
            (sateur_prototype(), 109_091u64, 130_909u64),
        ] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            let funding = funding_txout(&terms, &internal).expect("funding works");
            let payout = cet_payout(&terms, 120).expect("step 120 exists");
            let (mut tx, sig) = sign_cet_tx_adaptor(
                &secret(1),
                &secret(2),
                &secret(3),
                &terms,
                &payout,
                funding_outpoint(),
                &funding,
                0,
                [0x11; 32],
                [0x22; 32],
            )
            .expect("adaptor signing works");

            let unsigned_vsize = tx.vsize();
            assert_eq!(
                unsigned_vsize, 137,
                "unsigned CET vsize must stay 137 vB (1 key-path input, 2 P2TR outputs)"
            );

            let adapted = crate::adaptor::adapt_cet_signature(&sig, &secret(3))
                .expect("adapts with the secret");
            let sig_bytes: [u8; 64] =
                secp256k1::schnorr::Signature::from(adapted.compact()).to_byte_array();
            tx.input[0].witness = bitcoin::Witness::from_slice(&[sig_bytes]);

            let signed_vsize = tx.vsize();
            assert_eq!(
                signed_vsize, 154,
                "signed CET vsize must stay 154 vB (137 + 17 for the key-path witness)"
            );
            // The signed CET is one key-path input + two P2TR outputs;
            // the witness costs 17 vB over the unsigned form.
            assert_eq!(signed_vsize - unsigned_vsize, 17);
            assert_eq!(tx.output[0].value.to_sat(), user);
            assert_eq!(tx.output[1].value.to_sat(), hp);
        }
    }

    fn funding_for(terms: &VaultTerms) -> TxOut {
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        funding_txout(terms, &internal).expect("funding output works")
    }

    #[test]
    fn refund_returns_exact_collateral_both_vaults_timelocked() {
        // Maturity + 1 day grace, as a Unix timestamp locktime.
        for terms in [satusd_prototype(), sateur_prototype()] {
            let funding = funding_for(&terms);
            let locktime = (terms.maturity + 86_400) as u32;
            let tx = refund_tx(&terms, funding_outpoint(), &funding, locktime, 0, 0)
                .expect("refund builds");
            assert_eq!(tx.lock_time.to_consensus_u32(), locktime);
            // ENABLE_LOCKTIME, not final: Sequence::MAX would disable
            // nLockTime and make the refund spendable immediately.
            assert_eq!(tx.input[0].sequence, Sequence(0xFFFF_FFFE));
            assert_ne!(tx.input[0].sequence, Sequence::MAX);
            assert_eq!(tx.output[0].value.to_sat(), terms.collateral_sats);
            assert_eq!(tx.output[1].value.to_sat(), terms.collateral_sats);
            assert_eq!(
                tx.output.iter().map(|o| o.value.to_sat()).sum::<u64>(),
                terms.total_sats()
            );
            // Same shape as a CET: 137 vB unsigned / 154 vB signed.
            assert_eq!(tx.vsize(), 137);
        }
        // The exact prototype collaterals: SATUSD 111,111, SATEUR 120,000.
        assert_eq!(satusd_prototype().collateral_sats, 111_111);
        assert_eq!(sateur_prototype().collateral_sats, 120_000);
    }

    #[test]
    fn refund_fee_shares_come_out_of_each_side_only() {
        let terms = sateur_prototype();
        let funding = funding_for(&terms);
        let tx = refund_tx(
            &terms,
            funding_outpoint(),
            &funding,
            1_700_691_200,
            154,
            308,
        )
        .expect("refund with fees builds");
        assert_eq!(tx.output[0].value.to_sat(), 120_000 - 154);
        assert_eq!(tx.output[1].value.to_sat(), 120_000 - 308);
    }

    #[test]
    fn refund_refuses_zero_locktime_dust_and_wrong_input() {
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        assert!(refund_tx(&terms, funding_outpoint(), &funding, 0, 0, 0).is_err());
        // Fee leaving exactly dust-1, and fee eating the whole side.
        assert!(refund_tx(
            &terms,
            funding_outpoint(),
            &funding,
            1_700_691_200,
            terms.collateral_sats - P2TR_DUST_SATS + 1,
            0
        )
        .is_err());
        assert!(refund_tx(
            &terms,
            funding_outpoint(),
            &funding,
            1_700_691_200,
            0,
            terms.collateral_sats
        )
        .is_err());
        let mut wrong = funding.clone();
        wrong.value = Amount::from_sat(terms.total_sats() - 1);
        assert!(refund_tx(&terms, funding_outpoint(), &wrong, 1_700_691_200, 0, 0).is_err());
    }

    #[test]
    fn refund_locktime_must_sit_after_maturity() {
        // Only zero was refused before: a locktime at or before
        // maturity, or a block height the chain had already passed,
        // built, co-signed, and verified — so the refund was
        // broadcastable from funding and the losing party could
        // unwind at par instead of settling. The gate sits in
        // `refund_tx`, which every signing and receiving path
        // rebuilds through.
        for terms in [satusd_prototype(), sateur_prototype()] {
            let funding = funding_for(&terms);
            let maturity = terms.maturity as u32;
            for early in [1, 335_092, 499_999_999, terms.created_at as u32, maturity] {
                assert!(
                    refund_tx(&terms, funding_outpoint(), &funding, early, 0, 0).is_err(),
                    "locktime {early} must be refused"
                );
                assert!(sign_refund_tx(
                    &secret(1),
                    &secret(2),
                    &terms,
                    funding_outpoint(),
                    &funding,
                    early,
                    0,
                    0,
                    [0x41; 32],
                    [0x42; 32],
                )
                .is_err());
            }
            // Minimum grace (C8 remainder 6): until 2026-12-17
            // one second after maturity built here, while every
            // driver fixed 86,400 s -- so the raw library let a
            // counterparty negotiate a refund that races the
            // attestation, the normal tier's 3,600 s delay and
            // any keeper retry, and unwind at par in a crash.
            // The builder floor is now the drivers' grace day
            // itself; +3,601 (past the tier window check) and
            // +86,399 refuse by name, +86,400 builds.
            for short in [maturity + 1, maturity + 3_600, maturity + 3_601, maturity + 86_399] {
                let err = refund_tx(&terms, funding_outpoint(), &funding, short, 0, 0)
                    .expect_err("refund grace below one day refused");
                assert!(err.to_string().contains("grace"), "{err}");
                assert!(sign_refund_tx(
                    &secret(1),
                    &secret(2),
                    &terms,
                    funding_outpoint(),
                    &funding,
                    short,
                    0,
                    0,
                    [0x41; 32],
                    [0x42; 32],
                )
                .is_err());
            }
            assert!(refund_tx(&terms, funding_outpoint(), &funding, maturity + 86_400, 0, 0).is_ok());
            // The window also has a ceiling: one more vault cycle
            // (7 days) after maturity is the latest legal locktime.
            // Beyond it a silent oracle locks both collaterals far
            // past the timeout the refund exists for — before this
            // gate a locktime ten years out built, co-signed, and
            // verified (reproduced 2026-12-14).
            assert!(refund_tx(
                &terms,
                funding_outpoint(),
                &funding,
                maturity + 604_800,
                0,
                0
            )
            .is_ok());
            for late in [maturity + 604_801, maturity + 10 * 365 * 86_400] {
                let err = refund_tx(&terms, funding_outpoint(), &funding, late, 0, 0)
                    .expect_err("far-future refund locktime refused");
                assert!(err.to_string().contains("locks both collaterals"), "{err}");
                assert!(sign_refund_tx(
                    &secret(1),
                    &secret(2),
                    &terms,
                    funding_outpoint(),
                    &funding,
                    late,
                    0,
                    0,
                    [0x41; 32],
                    [0x42; 32],
                )
                .is_err());
            }
            let (tx, sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                &terms,
                funding_outpoint(),
                &funding,
                maturity + 86_400,
                0,
                0,
                [0x41; 32],
                [0x42; 32],
            )
            .expect("refund after maturity co-signs");
            // The receiving gate inherits the refusal: the same
            // signed refund judged against an early agreed locktime
            // is refused, not merely mismatched.
            assert!(verify_signed_refund(
                &tx,
                &sig,
                &terms,
                funding_outpoint(),
                &funding,
                maturity,
                0,
                0,
            )
            .is_err());
        }
    }

    #[test]
    fn refund_cosigned_at_setup_verifies_and_locktime_is_committed() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let funding = funding_for(&terms);
            let locktime = (terms.maturity + 86_400) as u32;
            let (tx, sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                0,
                0,
                [0x33; 32],
                [0x44; 32],
            )
            .expect("refund co-signing works");
            // No oracle secret: the signature is already a valid
            // BIP-340 signature under the tweaked aggregate key.
            let agg = tweaked_aggregate_pubkey(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("tweak works");
            let agg_pk = PublicKey::from_slice(&agg).expect("aggregate parses");
            let sighash = cet_sighash(&tx, &funding).expect("sighash works");
            crate::adaptor::verify_cet_signature(&agg_pk, &sig, &sighash)
                .expect("refund signature verifies at setup");
            // Sighash cross-check, as for CETs.
            assert_eq!(sighash, manual_taproot_sighash(&tx, &funding));
            // Moving the locktime earlier invalidates the signature:
            // neither party can pull the refund forward alone.
            let mut early = tx.clone();
            early.lock_time = LockTime::from_consensus(locktime - 86_400);
            let early_sighash = cet_sighash(&early, &funding).expect("sighash works");
            assert!(crate::adaptor::verify_cet_signature(&agg_pk, &sig, &early_sighash).is_err());
            // Signed size matches the CET measurement.
            let mut signed = tx.clone();
            let sig_bytes: [u8; 64] =
                secp256k1::schnorr::Signature::from(sig.compact()).to_byte_array();
            signed.input[0].witness = bitcoin::Witness::from_slice(&[sig_bytes]);
            assert_eq!(signed.vsize(), 154);
        }
    }

    #[test]
    fn verify_signed_refund_accepts_received_refund_no_secrets() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let funding = funding_for(&terms);
            let locktime = (terms.maturity + 86_400) as u32;
            let (tx, sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
                [0x33; 32],
                [0x44; 32],
            )
            .expect("refund co-signing works");
            verify_signed_refund(
                &tx,
                &sig,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .expect("received refund verifies from public inputs only");
        }
    }

    #[test]
    fn verify_signed_refund_refuses_tampered_terms() {
        let terms = sateur_prototype();
        let funding = funding_for(&terms);
        let locktime = (terms.maturity + 86_400) as u32;
        let (tx, sig) = sign_refund_tx(
            &secret(1),
            &secret(2),
            &terms,
            funding_outpoint(),
            &funding,
            locktime,
            100,
            100,
            [0x33; 32],
            [0x44; 32],
        )
        .expect("refund co-signing works");
        let check = |tx: &Transaction, funding: &TxOut, lock: u32, uf: u64, hf: u64| {
            verify_signed_refund(tx, &sig, &terms, funding_outpoint(), funding, lock, uf, hf)
        };
        // Agreed terms differ from what was signed: earlier locktime,
        // a fee split moved onto the other side, zero fees.
        assert!(check(&tx, &funding, locktime - 86_400, 100, 100).is_err());
        assert!(check(&tx, &funding, locktime, 200, 0).is_err());
        assert!(check(&tx, &funding, locktime, 0, 0).is_err());
        // Tampered transaction: one satoshi moved user -> HP, final
        // sequence (timelock disabled), witness already attached.
        let mut moved = tx.clone();
        moved.output[0].value = Amount::from_sat(moved.output[0].value.to_sat() - 1);
        moved.output[1].value = Amount::from_sat(moved.output[1].value.to_sat() + 1);
        assert!(check(&moved, &funding, locktime, 100, 100).is_err());
        let mut final_seq = tx.clone();
        final_seq.input[0].sequence = Sequence::MAX;
        assert!(check(&final_seq, &funding, locktime, 100, 100).is_err());
        let mut witnessed = tx.clone();
        witnessed.input[0].witness = bitcoin::Witness::from_slice(&[[7u8; 64]]);
        assert!(check(&witnessed, &funding, locktime, 100, 100).is_err());
        // Funding output of the right value but another vault's script.
        // (Both prototype vaults share party keys, so another vault's
        // funding differs only in value; use other keys for the script.)
        let other_internal = aggregate_internal_key(&pubkey_of(&secret(3)), &pubkey_of(&secret(4)))
            .expect("aggregate works");
        let mut wrong_script = funding.clone();
        wrong_script.script_pubkey =
            p2tr_script_pubkey(&other_internal).expect("foreign script works");
        assert!(check(&tx, &wrong_script, locktime, 100, 100).is_err());
        // Wrong funding outpoint.
        let other_outpoint = OutPoint::new(funding_outpoint().txid, 1);
        assert!(verify_signed_refund(
            &tx,
            &sig,
            &terms,
            other_outpoint,
            &funding,
            locktime,
            100,
            100,
        )
        .is_err());
        // Signature over a different message (the other vault's refund).
        let usd = satusd_prototype();
        let usd_funding = funding_for(&usd);
        let (_, other_sig) = sign_refund_tx(
            &secret(1),
            &secret(2),
            &usd,
            funding_outpoint(),
            &usd_funding,
            locktime,
            100,
            100,
            [0x55; 32],
            [0x66; 32],
        )
        .expect("other refund co-signing works");
        assert!(verify_signed_refund(
            &tx,
            &other_sig,
            &terms,
            funding_outpoint(),
            &funding,
            locktime,
            100,
            100,
        )
        .is_err());
    }

    #[test]
    fn complete_signed_refund_attaches_witness_after_verification() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let funding = funding_for(&terms);
            let locktime = (terms.maturity + 86_400) as u32;
            let (tx, sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
                [0x33; 32],
                [0x44; 32],
            )
            .expect("refund co-signing works");
            let done = complete_signed_refund(
                &tx,
                &sig,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .expect("verified refund completes");
            // Only the witness changed: locktime, sequence, outputs kept.
            assert_eq!(done.lock_time, tx.lock_time);
            assert_eq!(done.input[0].sequence, Sequence(0xFFFF_FFFE));
            assert_eq!(done.output, tx.output);
            assert_eq!(done.input[0].witness.len(), 1);
            assert_eq!(done.input[0].witness[0].len(), 64);
            assert_eq!(done.vsize(), 154);
            // One side may carry the whole fee.
            let (tx2, sig2) = sign_refund_tx(
                &secret(1),
                &secret(2),
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                200,
                0,
                [0x35; 32],
                [0x46; 32],
            )
            .expect("refund co-signing works");
            assert!(complete_signed_refund(
                &tx2,
                &sig2,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                200,
                0,
            )
            .is_ok());
        }
    }

    #[test]
    fn complete_signed_refund_refuses_zero_fee_and_tampered() {
        let terms = sateur_prototype();
        let funding = funding_for(&terms);
        let locktime = (terms.maturity + 86_400) as u32;
        // Zero total fee verifies as agreed terms but must not be
        // handed back as broadcast-ready (it would not relay).
        let (tx0, sig0) = sign_refund_tx(
            &secret(1),
            &secret(2),
            &terms,
            funding_outpoint(),
            &funding,
            locktime,
            0,
            0,
            [0x33; 32],
            [0x44; 32],
        )
        .expect("refund co-signing works");
        assert!(complete_signed_refund(
            &tx0,
            &sig0,
            &terms,
            funding_outpoint(),
            &funding,
            locktime,
            0,
            0,
        )
        .is_err());
        let (tx, sig) = sign_refund_tx(
            &secret(1),
            &secret(2),
            &terms,
            funding_outpoint(),
            &funding,
            locktime,
            100,
            100,
            [0x33; 32],
            [0x44; 32],
        )
        .expect("refund co-signing works");
        // Earlier agreed locktime than signed, and a 1-sat redirect:
        // verification runs before any witness is attached.
        assert!(complete_signed_refund(
            &tx,
            &sig,
            &terms,
            funding_outpoint(),
            &funding,
            locktime - 86_400,
            100,
            100,
        )
        .is_err());
        let mut moved = tx.clone();
        moved.output[0].value = Amount::from_sat(moved.output[0].value.to_sat() - 1);
        moved.output[1].value = Amount::from_sat(moved.output[1].value.to_sat() + 1);
        assert!(complete_signed_refund(
            &moved,
            &sig,
            &terms,
            funding_outpoint(),
            &funding,
            locktime,
            100,
            100,
        )
        .is_err());
    }

    #[test]
    fn presign_all_cets_covers_the_grid_with_distinct_outcome_points() {
        // Oracle key secret(3), announced nonce secret(4) — test
        // values only; production nonce is fresh per settlement
        // event and its secret never leaves the oracle until the
        // attestation reveal.
        for terms in [satusd_prototype(), sateur_prototype()] {
            let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
                .expect("aggregate works");
            let funding = funding_txout(&terms, &internal).expect("funding works");
            let presigned = presign_all_cets(
                &secret(1),
                &secret(2),
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                &terms,
                funding_outpoint(),
                &funding,
                1_000,
                [0x51; 32],
                [0x52; 32],
            )
            .expect("whole grid pre-signs and verifies");
            assert_eq!(presigned.len(), crate::cet::CET_COUNT);
            // Every step has its own adaptor point: no shared secret
            // can complete two CETs.
            let mut points: Vec<[u8; 33]> = presigned.iter().map(|c| c.adaptor_point).collect();
            points.sort();
            points.dedup();
            assert_eq!(points.len(), crate::cet::CET_COUNT);
            // The floor CET (HP 0) carries the full agreed fee out
            // of the user's 2C as a single output (audit C1/P0-1);
            // the +10% CET carries it out of the HP share.
            assert_eq!(presigned[0].payout.hp_sats, 0);
            assert_eq!(presigned[0].fee_sats, 1_000);
            assert_eq!(presigned[0].tx.output.len(), 1);
            assert_eq!(
                presigned[0].tx.output[0].value.to_sat(),
                terms.total_sats() - 1_000
            );
            assert_eq!(presigned[120].fee_sats, 1_000);
            assert_eq!(
                presigned[120].tx.output[1].value.to_sat(),
                presigned[120].payout.hp_sats - 1_000
            );
        }
    }

    #[test]
    fn presign_oracle_set_cets_signs_both_tier_grids() {
        // Phase 2: the pinned oracle set (vector keys are secrets
        // 3/4 normal, 5/7 stress) pre-signs two disjoint 303-CET
        // grids over the same funding output. Each tier's
        // attestation secret completes its own grid's CET and no
        // CET of the other tier, and the receiving gate refuses
        // the grids swapped -- the stress threshold cannot be
        // downgraded by presenting the normal grid in its place.
        let terms = satusd_prototype();
        let set = crate::oracle_set::tests::vector_set();
        let funding = funding_for(&terms);
        let (normal, stress) = presign_oracle_set_cets(
            &secret(1),
            &secret(2),
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            [0x61; 32],
            [0x62; 32],
        )
        .expect("both tier grids pre-sign and verify");
        assert_eq!(normal.len(), crate::cet::CET_COUNT);
        assert_eq!(stress.len(), crate::cet::CET_COUNT);
        // Same payout rows and outputs, different points -- and,
        // since audit C2/P0-3, different absolute locktimes: the
        // normal CET is non-final for an hour after the stress CET
        // can already spend the funding output.
        for step in [0usize, 100, 300] {
            assert_eq!(normal[step].payout, stress[step].payout);
            assert_eq!(normal[step].tx.output, stress[step].tx.output);
            assert_eq!(
                normal[step].tx.lock_time.to_consensus_u32(),
                stress[step].tx.lock_time.to_consensus_u32() + 3_600
            );
            assert_ne!(normal[step].adaptor_point, stress[step].adaptor_point);
        }
        verify_presigned_oracle_set_cets(
            &normal,
            &stress,
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
        )
        .expect("receiving gate accepts both grids with no secrets");
        assert!(
            verify_presigned_oracle_set_cets(
                &stress,
                &normal,
                &set,
                &terms,
                funding_outpoint(),
                &funding,
                1_000,
            )
            .is_err(),
            "swapped tier grids refused"
        );

        // Step 100 (par): each tier's reveal completes only its
        // own CET. In production the reveal is the threshold
        // aggregate s_m from threshold_dlc.py; here the tier
        // secrets are the vector's, which is exactly the point:
        // the completed CET cannot tell the difference.
        let payout = cet_payout(&terms, 100).expect("step 100 exists");
        let normal_secret =
            crate::adaptor::oracle_attestation_secret(&secret(3), &secret(4), &terms, &payout)
                .expect("normal attestation secret");
        let stress_secret =
            crate::adaptor::oracle_attestation_secret(&secret(5), &secret(7), &terms, &payout)
                .expect("stress attestation secret");
        complete_oracle_set_cet(
            &normal[100],
            &set,
            crate::oracle_set::OracleTier::Normal,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            &normal_secret,
        )
        .expect("normal reveal completes the normal CET");
        complete_oracle_set_cet(
            &stress[100],
            &set,
            crate::oracle_set::OracleTier::Stress,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            &stress_secret,
        )
        .expect("stress reveal completes the stress CET");
        assert!(
            complete_oracle_set_cet(
                &stress[100],
                &set,
                crate::oracle_set::OracleTier::Stress,
                &terms,
                funding_outpoint(),
                &funding,
                1_000,
                &normal_secret,
            )
            .is_err(),
            "normal reveal completes no stress CET"
        );

        // A set announcing another vault signs nothing.
        let mut foreign = set.clone();
        foreign.vault_id = [0x42; 32];
        assert!(presign_oracle_set_cets(
            &secret(1),
            &secret(2),
            &foreign,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            [0x61; 32],
            [0x62; 32],
        )
        .is_err());
    }

    #[test]
    fn presign_refuses_odd_y_oracle_or_nonce_keys() {
        // Secret 6's point has odd y (0x03 compressed). The WP3
        // oracle announces even-y keys and reveals from
        // parity-normalized secrets, so pre-signing under the
        // odd-y form would encrypt the grid under points the
        // reveal never completes. Refused at setup, both roles.
        assert_eq!(pubkey_of(&secret(6)).serialize()[0], 0x03);
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        for (oracle, nonce) in [(secret(6), secret(4)), (secret(3), secret(6))] {
            let err = presign_all_cets(
                &secret(1),
                &secret(2),
                &pubkey_of(&oracle),
                &pubkey_of(&nonce),
                &terms,
                funding_outpoint(),
                &funding,
                0,
                [0x71; 32],
                [0x72; 32],
            )
            .expect_err("odd-y oracle/nonce key refused");
            assert!(err.to_string().contains("even-y"), "{err}");
        }
        // Nonce key equal to the oracle key is refused too.
        assert!(presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(3)),
            &terms,
            funding_outpoint(),
            &funding,
            0,
            [0x71; 32],
            [0x72; 32],
        )
        .is_err());
    }

    fn presigned_set(terms: &VaultTerms) -> (Vec<PresignedCet>, TxOut) {
        let funding = funding_for(terms);
        let presigned = presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            terms,
            funding_outpoint(),
            &funding,
            200,
            [0x91; 32],
            [0x92; 32],
        )
        .expect("whole grid pre-signs");
        (presigned, funding)
    }

    #[test]
    fn verify_presigned_cets_accepts_the_grid_with_no_secrets() {
        // The receiving party's gate: public inputs only (terms,
        // announced oracle keys, funding outpoint/output, agreed
        // fee) re-derive and verify all 303 CETs, both vaults.
        for terms in [satusd_prototype(), sateur_prototype()] {
            let (presigned, funding) = presigned_set(&terms);
            verify_presigned_cets(
                &presigned,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                &terms,
                funding_outpoint(),
                &funding,
                200,
            )
            .expect("received set verifies");
        }
    }

    #[test]
    fn verify_presigned_cets_refuses_tampered_sets() {
        let terms = satusd_prototype();
        let (presigned, funding) = presigned_set(&terms);
        let verify = |set: &[PresignedCet], fee: u64| {
            verify_presigned_cets(
                set,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                &terms,
                funding_outpoint(),
                &funding,
                fee,
            )
        };

        // A missing CET is the refusal-after-funding hole: the set
        // must be the whole 303 -- not 300, not the pre-tail
        // 301-CET grid alone, and not 302 with one tail missing.
        assert!(verify(&presigned[..300], 200).is_err());
        assert!(verify(&presigned[..301], 200).is_err());
        assert!(verify(&presigned[..302], 200).is_err());
        // Reordered neighbours: position is the step.
        let mut swapped = presigned.clone();
        swapped.swap(119, 120);
        assert!(verify(&swapped, 200).is_err());
        // One satoshi moved in the recorded payout.
        let mut payout = presigned.clone();
        payout[120].payout.user_sats += 1;
        payout[120].payout.hp_sats -= 1;
        assert!(verify(&payout, 200).is_err());
        // Fee inflated beyond the agreed cap.
        let mut fee = presigned.clone();
        fee[120].fee_sats = 201;
        assert!(verify(&fee, 200).is_err());
        // Agreed fee itself misreported to the verifier.
        assert!(verify(&presigned, 201).is_err());
        // Transaction output pays the HP one satoshi more.
        let mut tx = presigned.clone();
        let hp_value = tx[120].tx.output[1].value.to_sat();
        tx[120].tx.output[1].value = Amount::from_sat(hp_value + 1);
        assert!(verify(&tx, 200).is_err());
        // Adaptor point of the neighbouring step.
        let mut point = presigned.clone();
        point[120].adaptor_point = presigned[121].adaptor_point;
        assert!(verify(&point, 200).is_err());
        // Adaptor signature of the neighbouring step.
        let mut sig = presigned.clone();
        sig[120].adaptor_sig = presigned[121].adaptor_sig;
        assert!(verify(&sig, 200).is_err());
        // Funding output that is not this vault's (one satoshi up).
        let mut wrong_funding = funding.clone();
        wrong_funding.value = Amount::from_sat(wrong_funding.value.to_sat() + 1);
        assert!(verify_presigned_cets(
            &presigned,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &wrong_funding,
            200,
        )
        .is_err());
        // Odd-y announced oracle key: same parity guard as signing.
        assert!(verify_presigned_cets(
            &presigned,
            &pubkey_of(&secret(6)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
        )
        .is_err());
    }

    #[test]
    fn attestation_secret_completes_only_the_attested_step() {
        let terms = satusd_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let funding = funding_txout(&terms, &internal).expect("funding works");
        let presigned = presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            0,
            [0x61; 32],
            [0x62; 32],
        )
        .expect("whole grid pre-signs");
        let agg = tweaked_aggregate_pubkey(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("tweak works");
        let agg_pk = PublicKey::from_slice(&agg).expect("aggregate parses");

        // The oracle attests the +10% step (120): only that secret
        // is revealed.
        let revealed = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &presigned[120].payout,
        )
        .expect("attestation secret exists");
        // It is not the oracle key, and its point is step 120's
        // adaptor point.
        assert_ne!(revealed, {
            let mut b = [0u8; 32];
            b[31] = 3;
            b
        });
        let revealed_pk =
            pubkey_of(&SecretKey::from_byte_array(revealed).expect("revealed secret is valid"));
        assert_eq!(revealed_pk.serialize(), presigned[120].adaptor_point);

        // Step 120 adapts into a valid witness signature...
        let sighash120 = cet_sighash(&presigned[120].tx, &funding).expect("sighash works");
        let adapted =
            crate::adaptor::adapt_cet_signature_bytes(&presigned[120].adaptor_sig, &revealed)
                .expect("attested step adapts");
        crate::adaptor::verify_cet_signature(&agg_pk, &adapted, &sighash120)
            .expect("adapted signature verifies");

        // ...but the same revealed secret does not complete the
        // neighbouring steps (the single-secret prototype would
        // have completed every CET in the grid).
        for step in [0usize, 119, 121, 300] {
            let sighash = cet_sighash(&presigned[step].tx, &funding).expect("sighash works");
            let wrong =
                crate::adaptor::adapt_cet_signature_bytes(&presigned[step].adaptor_sig, &revealed);
            let verifies = wrong
                .map(|sig| crate::adaptor::verify_cet_signature(&agg_pk, &sig, &sighash).is_ok())
                .unwrap_or(false);
            assert!(
                !verifies,
                "step {step} must not complete with step 120's secret"
            );
        }
    }

    #[test]
    fn complete_cet_returns_broadcast_ready_tx_and_refuses_wrong_outcome() {
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        // 200-sat fee out of the HP share: above relay minimum for
        // the 154-vB signed CET.
        let presigned = presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0x81; 32],
            [0x82; 32],
        )
        .expect("whole grid pre-signs");
        let revealed = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &presigned[120].payout,
        )
        .expect("attestation secret exists");

        let completed = complete_cet(
            &presigned[120],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &revealed,
        )
        .expect("attested CET completes");
        // Broadcast-ready shape: 154 vB, one 64-byte key-path
        // witness, user paid the exact section 3.3 +10% row, HP
        // paid its row minus the recorded 200-sat fee.
        assert_eq!(completed.vsize(), 154);
        assert_eq!(completed.input[0].witness.len(), 1);
        assert_eq!(completed.input[0].witness[0].len(), 64);
        assert_eq!(completed.output[0].value.to_sat(), 101_010);
        assert_eq!(completed.output[1].value.to_sat(), 121_212 - 200);
        assert_eq!(
            completed
                .output
                .iter()
                .map(|o| o.value.to_sat())
                .sum::<u64>()
                + 200,
            funding.value.to_sat()
        );

        // The same reveal refuses the neighbouring step by name,
        // and a garbage secret is refused too.
        assert!(complete_cet(
            &presigned[121],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &revealed,
        )
        .is_err());
        assert!(complete_cet(
            &presigned[120],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &[0u8; 32],
        )
        .is_err());
        // A funding output that is not this vault's script refuses.
        let mut wrong_funding = funding.clone();
        wrong_funding.script_pubkey =
            payout_script_pubkey(&pubkey_of(&secret(1)).serialize()).expect("payout script works");
        assert!(complete_cet(
            &presigned[120],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &wrong_funding,
            200,
            &revealed,
        )
        .is_err());
    }

    #[test]
    fn complete_cet_refuses_zero_agreed_fee_and_smuggled_floor() {
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let presigned = presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0x91; 32],
            [0x92; 32],
        )
        .expect("whole grid pre-signs");
        // Floor step: HP share 0, but the CET now carries the
        // agreed fee as a single output to the user (audit
        // C1/P0-1) and completes; only a zero agreed fee or a
        // hand-edited record refuses.
        let floor_secret = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &presigned[0].payout,
        )
        .expect("floor attestation secret exists");
        assert_eq!(presigned[0].fee_sats, 200);
        let completed = complete_cet(
            &presigned[0],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &floor_secret,
        )
        .expect("floor CET completes relayable");
        assert_eq!(completed.output.len(), 1);
        assert_eq!(completed.output[0].value.to_sat(), terms.total_sats() - 200);
        // A zero agreed fee still refuses: no fee, no relay.
        assert!(complete_cet(
            &presigned[0],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            0,
            &floor_secret,
        )
        .is_err());
        // A hand-edited fee record cannot smuggle a different fee
        // past the gate either.
        let mut smuggled = presigned[0].clone();
        smuggled.fee_sats = 199;
        assert!(complete_cet(
            &smuggled,
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &floor_secret,
        )
        .is_err());
    }

    #[test]
    fn complete_cet_refuses_a_cet_that_is_not_the_agreed_one() {
        // Internally consistent is not agreed: a grid pre-signed at
        // ten times the agreed fee, a payout record edited after
        // signing, and the other vault's CET (same parties, same
        // funding script) all completed before complete_cet took
        // terms. Each must now refuse under the agreed terms/fee.
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let oracle_pk = pubkey_of(&secret(3));
        let nonce_pk = pubkey_of(&secret(4));
        let presign = |t: &VaultTerms, fee: u64| {
            presign_all_cets(
                &secret(1),
                &secret(2),
                &oracle_pk,
                &nonce_pk,
                t,
                funding_outpoint(),
                &funding_for(t),
                fee,
                [0xa1; 32],
                [0xa2; 32],
            )
            .expect("whole grid pre-signs")
        };
        let revealed = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &cet_payout(&terms, 120).expect("row 120"),
        )
        .expect("attestation secret exists");
        let attempt = |cet: &PresignedCet, t: &VaultTerms, fee: u64| {
            complete_cet(
                cet,
                t,
                &oracle_pk,
                &nonce_pk,
                funding_outpoint(),
                &funding,
                fee,
                &revealed,
            )
        };
        // Agreed fee 200, pre-signed at 2,000: HP would lose 1,800
        // sats nobody agreed to.
        let pricey = presign(&terms, 2_000);
        assert!(attempt(&pricey[120], &terms, 200).is_err());
        // Payout metadata edited to the neighbouring row.
        let agreed = presign(&terms, 200);
        let mut edited = agreed[120].clone();
        edited.payout = cet_payout(&terms, 121).expect("row 121");
        assert!(attempt(&edited, &terms, 200).is_err());
        // The other vault's CET under this vault's terms.
        let other = presign(&sateur_prototype(), 200);
        assert!(attempt(&other[120], &terms, 200).is_err());
        // Control: the agreed CET still completes.
        assert!(attempt(&agreed[120], &terms, 200).is_ok());
    }

    #[test]
    fn funding_builders_refuse_an_internal_key_that_is_not_the_terms_aggregate() {
        // The funding output is the one output both wallets pay into.
        // A caller-supplied internal key that is not the MuSig2
        // aggregate of the terms' party keys would lock 2 * C to
        // somebody else's key (a single party's, in the worst case)
        // while every amount still looked right.
        let terms = satusd_prototype();
        let foreign = aggregate_internal_key(&pubkey_of(&secret(3)), &pubkey_of(&secret(4)))
            .expect("aggregate works");
        assert!(funding_txout(&terms, &foreign).is_err());
        // One party's own x-only key as "internal" is refused too.
        let solo = XOnlyPublicKey::from_byte_array(
            pubkey_of(&secret(1)).serialize()[1..]
                .try_into()
                .expect("x-only half"),
        )
        .expect("x-only key");
        assert!(funding_txout(&terms, &solo).is_err());
        let err = funding_psbt(
            &terms,
            &foreign,
            &[wallet_input(0x11, 0, 200_000)],
            &[wallet_input(0x22, 0, 200_000)],
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect_err("foreign internal key refused");
        assert!(err.to_string().contains("terms"), "{err}");
    }

    #[test]
    fn signing_refuses_keys_and_funding_that_do_not_match_the_terms() {
        // Pre-signing and refund co-signing ran under whatever secret
        // keys the caller passed, against whatever funding output it
        // passed: a swapped or foreign key produced signatures under
        // an aggregate that cannot spend this vault's funding output,
        // discovered only at settlement (or when the oracle went
        // silent) if the receiving-party gate was skipped.
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let locktime = (terms.maturity + 86_400) as u32;
        // Swapped party secrets, and one foreign secret.
        for (user_sk, hp_sk) in [(secret(2), secret(1)), (secret(1), secret(9))] {
            assert!(presign_all_cets(
                &user_sk,
                &hp_sk,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                &terms,
                funding_outpoint(),
                &funding,
                200,
                [0xa1; 32],
                [0xa2; 32],
            )
            .is_err());
            assert!(sign_refund_tx(
                &user_sk,
                &hp_sk,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
                [0xa3; 32],
                [0xa4; 32],
            )
            .is_err());
        }
        // Right keys, but the funding output is another script's
        // (right value) or one satoshi off.
        let foreign = aggregate_internal_key(&pubkey_of(&secret(3)), &pubkey_of(&secret(4)))
            .expect("aggregate works");
        let mut wrong_script = funding.clone();
        wrong_script.script_pubkey = p2tr_script_pubkey(&foreign).expect("foreign script works");
        let mut wrong_value = funding.clone();
        wrong_value.value = Amount::from_sat(wrong_value.value.to_sat() + 1);
        for bad_funding in [&wrong_script, &wrong_value] {
            assert!(presign_all_cets(
                &secret(1),
                &secret(2),
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                &terms,
                funding_outpoint(),
                bad_funding,
                200,
                [0xa5; 32],
                [0xa6; 32],
            )
            .is_err());
            assert!(sign_refund_tx(
                &secret(1),
                &secret(2),
                &terms,
                funding_outpoint(),
                bad_funding,
                locktime,
                100,
                100,
                [0xa7; 32],
                [0xa8; 32],
            )
            .is_err());
            // The single-CET adaptor signer is bound the same way.
            let payout = cet_payout(&terms, 120).expect("grid row");
            assert!(sign_cet_tx_adaptor_point(
                &secret(1),
                &secret(2),
                &pubkey_of(&secret(3)).serialize(),
                &terms,
                &payout,
                funding_outpoint(),
                bad_funding,
                200,
                [0xa9; 32],
                [0xaa; 32],
            )
            .is_err());
        }
        assert!(sign_cet_tx_adaptor_point(
            &secret(2),
            &secret(1),
            &pubkey_of(&secret(3)).serialize(),
            &terms,
            &cet_payout(&terms, 120).expect("grid row"),
            funding_outpoint(),
            &funding,
            200,
            [0xab; 32],
            [0xac; 32],
        )
        .is_err());
    }

    /// WP6 roll fixture: SATEUR settled at step 40 (-30%), CET fee
    /// 200, roll fee 200, top-up UTXO of exactly the required
    /// 103,256 sats paying the HP payout script.
    fn wp6_roll_topup(terms: &VaultTerms, sats: u64) -> FundingInput {
        FundingInput {
            outpoint: OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xcd; 32])),
                1,
            ),
            txout: TxOut {
                value: Amount::from_sat(sats),
                script_pubkey: payout_script_pubkey(&terms.hp_pubkey).expect("hp script"),
            },
        }
    }

    fn cet_txid() -> Txid {
        Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xef; 32]))
    }

    #[test]
    fn roll_tx_reproduces_the_wp6_numbers_and_signs() {
        let terms = sateur_prototype();
        let topup = wp6_roll_topup(&terms, 103_256);
        let (tx, reopened, prevouts) = roll_tx(
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            terms.created_at + 604_800,
            200,
        )
        .expect("WP6 roll builds");
        // Step 40: user 171,429, HP 68,571 - 200 CET fee; reopened
        // collateral floor 171,428 per side, total 342,856.
        assert_eq!(prevouts[0].value.to_sat(), 171_429);
        assert_eq!(prevouts[1].value.to_sat(), 68_371);
        assert_eq!(prevouts[2].value.to_sat(), 103_256);
        assert_eq!(reopened.collateral_sats, 171_428);
        assert_eq!(reopened.p0_cents, 5_833_333);
        assert_eq!(tx.output.len(), 1);
        assert_eq!(tx.output[0].value.to_sat(), 342_856);
        assert_eq!(tx.output[0], expected_funding_txout(&reopened).unwrap());
        assert_eq!(tx.input.len(), 3);
        assert_eq!(tx.input[0].previous_output.vout, 0);
        assert_eq!(tx.input[1].previous_output.vout, 1);
        // Conservation: inputs - output = the stated roll fee.
        let inputs: u64 = prevouts.iter().map(|o| o.value.to_sat()).sum();
        assert_eq!(inputs - tx.output[0].value.to_sat(), 200);

        let (signed, _) = sign_roll_tx(
            &secret(1),
            &secret(2),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            terms.created_at + 604_800,
            200,
        )
        .expect("WP6 roll signs");
        for input in &signed.input {
            assert_eq!(input.witness.len(), 1);
            assert_eq!(input.witness[0].len(), 64);
        }
        // Same unsigned shape as the builder's output.
        let mut unsigned = signed.clone();
        for input in &mut unsigned.input {
            input.witness = Default::default();
        }
        assert_eq!(unsigned, tx);
    }

    #[test]
    fn roll_tx_refuses_wrong_topup_script_reuse_and_shape() {
        let terms = sateur_prototype();
        let created = terms.created_at + 604_800;
        // One satoshi short or over: refused, not folded into the fee.
        for sats in [103_255, 103_257] {
            assert!(roll_tx(
                &terms,
                40,
                cet_txid(),
                200,
                &wp6_roll_topup(&terms, sats),
                created,
                200,
            )
            .is_err());
        }
        // Top-up paying the user script: the HP signer cannot spend it.
        let mut wrong_script = wp6_roll_topup(&terms, 103_256);
        wrong_script.txout.script_pubkey =
            payout_script_pubkey(&terms.user_pubkey).expect("user script");
        assert!(roll_tx(&terms, 40, cet_txid(), 200, &wrong_script, created, 200).is_err());
        // Top-up reusing a CET payout outpoint.
        let mut reused = wp6_roll_topup(&terms, 103_256);
        reused.outpoint = OutPoint::new(cet_txid(), 1);
        assert!(roll_tx(&terms, 40, cet_txid(), 200, &reused, created, 200).is_err());
        // Zero roll fee would not relay.
        assert!(roll_tx(
            &terms,
            40,
            cet_txid(),
            200,
            &wp6_roll_topup(&terms, 103_056),
            created,
            0,
        )
        .is_err());
        // Step 200 (+50%): payout inputs already cover the reopened
        // vault — the withdrawal shape, refused by name.
        assert!(roll_tx(
            &terms,
            200,
            cet_txid(),
            200,
            &wp6_roll_topup(&terms, 1_000),
            created,
            200,
        )
        .is_err());
        // Reopening with the settled vault's own id (same price step
        // 100, same created_at) is refused.
        assert!(roll_tx(
            &terms,
            100,
            cet_txid(),
            200,
            &wp6_roll_topup(&terms, 400),
            terms.created_at,
            200,
        )
        .is_err());
        // Foreign / swapped signer secrets.
        let topup = wp6_roll_topup(&terms, 103_256);
        assert!(sign_roll_tx(
            &secret(2),
            &secret(1),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200,
        )
        .is_err());
        assert!(sign_roll_tx(
            &secret(9),
            &secret(2),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200,
        )
        .is_err());
    }

    #[test]
    fn roll_refuses_a_backdated_reopened_vault() {
        // Premise (reproduced 2026-12-14): `reopened_created_at`
        // was checked only for a fresh vault id, so a roll could
        // reopen the vault in 1985 (created_at 500,000,000). Its
        // maturity and a refund locktime one second after it both
        // sit decades in the past yet pass the refund gate (a
        // timestamp strictly after maturity), so the reopened
        // refund is broadcastable the moment the roll confirms
        // and the party the price moved against unwinds the
        // reopened vault at par instead of settling. The Python
        // ledger already refuses a successor predating the
        // attestation and a roll that is not due (whitepaper
        // sections 3.2/9: the +-30% trigger or maturity); the
        // Rust builders, signers, and receiving gates now refuse
        // the same shapes from the terms alone.
        let terms = sateur_prototype();
        let topup = wp6_roll_topup(&terms, 103_256);
        // Backdated before the settled vault existed, at the
        // -30% trigger step: refused even though the trigger
        // allows an early roll.
        let err = roll_tx(&terms, 40, cet_txid(), 200, &topup, 500_000_000, 200)
            .expect_err("backdated reopened vault refused");
        assert!(err.to_string().contains("predates"), "{err}");
        // One second before the settled vault's creation is
        // already too early: the attestation that priced the
        // roll cannot precede the vault it settles.
        assert!(roll_tx(
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            terms.created_at - 1,
            200,
        )
        .is_err());
        // Inside the +-30% band the roll is due only at
        // maturity, so a successor created a day after minting
        // (step 90, -5%) is refused; the same roll created at
        // maturity builds. Step 90: user 126,316, HP 113,684 -
        // 200 CET fee; reopened total 252,630; exact top-up
        // 252,630 + 200 - 126,316 - 113,484 = 13,030.
        let err = roll_tx(
            &terms,
            90,
            cet_txid(),
            200,
            &wp6_roll_topup(&terms, 13_030),
            terms.created_at + 86_400,
            200,
        )
        .expect_err("early non-trigger roll refused");
        assert!(err.to_string().contains("not due"), "{err}");
        assert!(roll_tx(
            &terms,
            90,
            cet_txid(),
            200,
            &wp6_roll_topup(&terms, 13_030),
            terms.maturity,
            200,
        )
        .is_ok());
        // The trigger shapes stay early-rollable: -30% a day
        // after minting and +30% (withdrawal shape) likewise.
        assert!(roll_tx(
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            terms.created_at + 86_400,
            200,
        )
        .is_ok());
        assert!(
            roll_withdraw_tx(&terms, 160, cet_txid(), 200, terms.created_at + 86_400, 200,).is_ok()
        );
        // And the withdrawal shape refuses backdating too.
        assert!(roll_withdraw_tx(&terms, 160, cet_txid(), 200, 500_000_000, 200,).is_err());
    }

    #[test]
    fn grid_v2_trigger_edge_rolls_early_by_step_not_label() {
        // docs/early-v2-edge-council.md: a close at exactly 0.7x
        // P0 settles v2 step 73, labelled 7,006 bps. The label
        // test refused its early roll until maturity; the step
        // set -- the early event's own zone -- allows 73 and 207
        // a day after minting and still refuses 74 and 206.
        let base = crate::terms::tests::satusd_prototype();
        let terms = VaultTerms::new_with_class_and_grid(
            base.user_pubkey,
            base.hp_pubkey,
            base.currency,
            base.p0_cents,
            base.mint_cents,
            base.created_at,
            base.leverage_class,
            crate::terms::GridVersion::V2Geometric,
        )
        .unwrap();
        for (step, early) in [(73, true), (74, false), (206, false), (207, true)] {
            let row = cet_payout(&terms, step).unwrap();
            let result = reopened_terms(&terms, &row, terms.created_at + 86_400);
            assert_eq!(result.is_ok(), early, "step {step}: {result:?}");
            assert!(reopened_terms(&terms, &row, terms.maturity).is_ok());
        }
        assert_eq!(cet_payout(&terms, 73).unwrap().price_bps, 7_006);
    }

    #[test]
    fn roll_withdraw_tx_reproduces_the_plus30_numbers_and_signs() {
        let terms = sateur_prototype();
        // Step 160 = +30% trigger: user 92,308, HP 147,692 (the
        // lifecycle driver's roll-up row); reopened collateral
        // floor 92,307 per side, total 184,614.
        let (tx, reopened, prevouts) = roll_withdraw_tx(
            &terms,
            160,
            cet_txid(),
            200,
            terms.created_at + 604_800,
            200,
        )
        .expect("+30% withdrawal roll builds");
        assert_eq!(prevouts[0].value.to_sat(), 92_308);
        assert_eq!(prevouts[1].value.to_sat(), 147_492);
        assert_eq!(reopened.collateral_sats, 92_307);
        assert_eq!(reopened.p0_cents, 10_833_333);
        assert_eq!(tx.input.len(), 2);
        assert_eq!(tx.output.len(), 2);
        assert_eq!(tx.output[0].value.to_sat(), 184_614);
        assert_eq!(tx.output[0], expected_funding_txout(&reopened).unwrap());
        // Withdrawal: gross HP excess 55,385 + user rounding excess
        // 1 - CET fee 200 - roll fee 200, paying the HP script.
        assert_eq!(tx.output[1].value.to_sat(), 54_986);
        assert_eq!(
            tx.output[1].script_pubkey,
            payout_script_pubkey(&terms.hp_pubkey).unwrap()
        );
        // Conservation: inputs - outputs = the stated roll fee.
        let inputs: u64 = prevouts.iter().map(|o| o.value.to_sat()).sum();
        let outputs: u64 = tx.output.iter().map(|o| o.value.to_sat()).sum();
        assert_eq!(inputs - outputs, 200);

        let (signed, _) = sign_roll_withdraw_tx(
            &secret(1),
            &secret(2),
            &terms,
            160,
            cet_txid(),
            200,
            terms.created_at + 604_800,
            200,
        )
        .expect("+30% withdrawal roll signs");
        for input in &signed.input {
            assert_eq!(input.witness.len(), 1);
            assert_eq!(input.witness[0].len(), 64);
        }
        let mut unsigned = signed.clone();
        for input in &mut unsigned.input {
            input.witness = Default::default();
        }
        assert_eq!(unsigned, tx);
    }

    #[test]
    fn roll_withdraw_tx_refuses_topup_shape_dust_and_bad_signers() {
        let terms = sateur_prototype();
        let created = terms.created_at + 604_800;
        // Step 40 (-30%): payouts fall short — the top-up shape.
        assert!(roll_withdraw_tx(&terms, 40, cet_txid(), 200, created, 200).is_err());
        // Zero roll fee would not relay.
        assert!(roll_withdraw_tx(&terms, 160, cet_txid(), 200, created, 0).is_err());
        // A roll fee that leaves a dust withdrawal (54,986 + 200 -
        // fee = 329) is refused, not built unrelayable.
        assert!(roll_withdraw_tx(&terms, 160, cet_txid(), 200, created, 54_857).is_err());
        // CET fee above the HP share.
        assert!(roll_withdraw_tx(&terms, 160, cet_txid(), 147_693, created, 200).is_err());
        // Step beyond the tails. (The tails themselves are refused
        // by name in the tail test below.)
        assert!(roll_withdraw_tx(&terms, 303, cet_txid(), 200, created, 200).is_err());
        // Foreign / swapped signer secrets.
        assert!(sign_roll_withdraw_tx(
            &secret(2),
            &secret(1),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200,
        )
        .is_err());
        assert!(sign_roll_withdraw_tx(
            &secret(1),
            &secret(9),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200,
        )
        .is_err());
    }

    #[test]
    fn verify_signed_roll_accepts_wp6_and_refuses_tampering() {
        let terms = sateur_prototype();
        let created = terms.created_at + 604_800;
        let topup = wp6_roll_topup(&terms, 103_256);
        let (signed, reopened) = sign_roll_tx(
            &secret(1),
            &secret(2),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200,
        )
        .expect("WP6 roll signs");
        // No secrets: the verified reopened terms are the signer's.
        let verified =
            verify_signed_roll(&signed, &terms, 40, cet_txid(), 200, &topup, created, 200)
                .expect("received WP6 roll verifies");
        assert_eq!(verified.vault_id, reopened.vault_id);
        assert_eq!(verified.collateral_sats, 171_428);

        // One satoshi shaved off the reopened output (folded into
        // the fee): shape mismatch, refused before any broadcast.
        let mut shaved = signed.clone();
        shaved.output[0].value = Amount::from_sat(342_855);
        assert!(
            verify_signed_roll(&shaved, &terms, 40, cet_txid(), 200, &topup, created, 200).is_err()
        );
        // Reopened output redirected to the HP payout script.
        let mut redirected = signed.clone();
        redirected.output[0].script_pubkey =
            payout_script_pubkey(&terms.hp_pubkey).expect("hp script");
        assert!(verify_signed_roll(
            &redirected,
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
        // User and HP witnesses swapped: each signature is real,
        // neither verifies for the other's input.
        let mut swapped = signed.clone();
        swapped.input.swap(0, 1);
        // (swap also swaps outpoints, so restore those: witnesses only)
        let mut swapped_witnesses = signed.clone();
        swapped_witnesses.input[0].witness = signed.input[1].witness.clone();
        swapped_witnesses.input[1].witness = signed.input[0].witness.clone();
        assert!(verify_signed_roll(
            &swapped_witnesses,
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
        assert!(
            verify_signed_roll(&swapped, &terms, 40, cet_txid(), 200, &topup, created, 200)
                .is_err()
        );
        // Unsigned top-up input: not broadcast-ready, refused.
        let mut unsigned_input = signed.clone();
        unsigned_input.input[2].witness = Default::default();
        assert!(verify_signed_roll(
            &unsigned_input,
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
        // Extra witness item and 65-byte sighash-typed signature:
        // not the prototype shape.
        let mut extra = signed.clone();
        extra.input[0].witness =
            bitcoin::Witness::from_slice(&[signed.input[0].witness[0].to_vec(), vec![0x01]]);
        assert!(
            verify_signed_roll(&extra, &terms, 40, cet_txid(), 200, &topup, created, 200).is_err()
        );
        let mut typed = signed.clone();
        let mut sig65 = signed.input[0].witness[0].to_vec();
        sig65.push(0x01);
        typed.input[0].witness = bitcoin::Witness::from_slice(&[sig65]);
        assert!(
            verify_signed_roll(&typed, &terms, 40, cet_txid(), 200, &topup, created, 200).is_err()
        );
        // Agreed shape differs: other CET txid, other roll fee,
        // other reopened created_at — the same signed transaction
        // is refused against each.
        let other_txid = Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xee; 32]));
        assert!(
            verify_signed_roll(&signed, &terms, 40, other_txid, 200, &topup, created, 200).is_err()
        );
        assert!(
            verify_signed_roll(&signed, &terms, 40, cet_txid(), 200, &topup, created, 201).is_err()
        );
        // `created_at` is NOT committed in the transaction (same
        // parties, price, and mint reopen to the same funding
        // output), so the verifier cannot distinguish it: the
        // returned terms carry the caller-supplied value and the
        // parties must agree it out of band, as the ledger does.
        let other_created = verify_signed_roll(
            &signed,
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created + 1,
            200,
        )
        .expect("created_at is not in the transaction");
        assert_ne!(other_created.vault_id, reopened.vault_id);
    }

    #[test]
    fn verify_signed_roll_withdraw_accepts_plus30_and_refuses_tampering() {
        let terms = sateur_prototype();
        let created = terms.created_at + 604_800;
        let (signed, reopened) = sign_roll_withdraw_tx(
            &secret(1),
            &secret(2),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200,
        )
        .expect("+30% withdrawal roll signs");
        let verified =
            verify_signed_roll_withdraw(&signed, &terms, 160, cet_txid(), 200, created, 200)
                .expect("received withdrawal roll verifies");
        assert_eq!(verified.vault_id, reopened.vault_id);
        assert_eq!(verified.collateral_sats, 92_307);

        // Withdrawal redirected to the user script, and withdrawal
        // shaved by one satoshi into the fee.
        let mut redirected = signed.clone();
        redirected.output[1].script_pubkey =
            payout_script_pubkey(&terms.user_pubkey).expect("user script");
        assert!(verify_signed_roll_withdraw(
            &redirected,
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200
        )
        .is_err());
        let mut shaved = signed.clone();
        shaved.output[1].value = Amount::from_sat(54_985);
        assert!(
            verify_signed_roll_withdraw(&shaved, &terms, 160, cet_txid(), 200, created, 200)
                .is_err()
        );
        // Swapped witnesses and an unsigned HP input.
        let mut swapped = signed.clone();
        swapped.input[0].witness = signed.input[1].witness.clone();
        swapped.input[1].witness = signed.input[0].witness.clone();
        assert!(
            verify_signed_roll_withdraw(&swapped, &terms, 160, cet_txid(), 200, created, 200)
                .is_err()
        );
        let mut unsigned_input = signed.clone();
        unsigned_input.input[1].witness = Default::default();
        assert!(verify_signed_roll_withdraw(
            &unsigned_input,
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200
        )
        .is_err());
        // The top-up shape's verifier refuses this transaction and
        // vice versa: step 40 rebuilds a different roll entirely.
        assert!(
            verify_signed_roll_withdraw(&signed, &terms, 40, cet_txid(), 200, created, 200)
                .is_err()
        );
    }

    #[test]
    fn verify_signed_roll_pair_refuses_shared_topup_cet_and_chain() {
        // Premise (reproduced 2026-12-13): the roll gates judged
        // each leg alone, so the same HP top-up UTXO offered to
        // both vaults' rolls passed both — the legs need
        // different top-up amounts, but a different stated roll
        // fee absorbs the difference exactly. The 103,256-sat
        // WP6 SATEUR top-up (step 40, roll fee 200) is also the
        // exact SATUSD top-up at step 40 with roll fee 7,818;
        // both signed rolls verified on their own, yet only one
        // could ever confirm. Both legs naming one CET txid, and
        // one leg's top-up chained on its sibling roll, passed
        // the same way.
        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let created = usd.created_at + 604_800;
        let eur_cet = cet_txid();
        let usd_cet = Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xee; 32]));
        let eur_topup = wp6_roll_topup(&eur, 103_256);
        let (eur_roll, _) = sign_roll_tx(
            &secret(1),
            &secret(2),
            &eur,
            40,
            eur_cet,
            200,
            &eur_topup,
            created,
            200,
        )
        .expect("SATEUR roll signs");
        let eur_plan = VaultRollPlan {
            terms: &eur,
            step: 40,
            cet_txid: eur_cet,
            cet_fee_sats: 200,
            topup: Some(&eur_topup),
            reopened_created_at: created,
            roll_fee_sats: 200,
        };
        // Clean SATUSD leg: its own top-up UTXO (95,638 sats at
        // roll fee 200), its own CET txid.
        let mut usd_topup = wp6_roll_topup(&usd, 95_638);
        usd_topup.outpoint = OutPoint::new(
            Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xcc; 32])),
            0,
        );
        let (usd_roll, _) = sign_roll_tx(
            &secret(1),
            &secret(2),
            &usd,
            40,
            usd_cet,
            200,
            &usd_topup,
            created,
            200,
        )
        .expect("SATUSD roll signs");
        let usd_plan = VaultRollPlan {
            terms: &usd,
            step: 40,
            cet_txid: usd_cet,
            cet_fee_sats: 200,
            topup: Some(&usd_topup),
            reopened_created_at: created,
            roll_fee_sats: 200,
        };
        let (reopened_usd, reopened_eur) =
            verify_signed_roll_pair(&usd_roll, &usd_plan, &eur_roll, &eur_plan)
                .expect("clean roll pair passes");
        assert_eq!(reopened_usd.collateral_sats, 158_730);
        assert_eq!(reopened_eur.collateral_sats, 171_428);
        verify_signed_roll_pair(&eur_roll, &eur_plan, &usd_roll, &usd_plan)
            .expect("clean roll pair passes in reverse order");

        // Mixed shapes are a legitimate pair: SATEUR withdraws at
        // +30% (step 160, no top-up) while SATUSD tops up.
        let (eur_withdraw, _) = sign_roll_withdraw_tx(
            &secret(1),
            &secret(2),
            &eur,
            160,
            eur_cet,
            200,
            created,
            200,
        )
        .expect("SATEUR withdrawal roll signs");
        let eur_withdraw_plan = VaultRollPlan {
            step: 160,
            topup: None,
            ..eur_plan
        };
        let (_, reopened_eur) =
            verify_signed_roll_pair(&usd_roll, &usd_plan, &eur_withdraw, &eur_withdraw_plan)
                .expect("mixed-shape roll pair passes");
        assert_eq!(reopened_eur.collateral_sats, 92_307);

        // The shared top-up: each leg verifies alone, the pair
        // refuses.
        let (usd_shared, _) = sign_roll_tx(
            &secret(1),
            &secret(2),
            &usd,
            40,
            usd_cet,
            200,
            &eur_topup,
            created,
            7_818,
        )
        .expect("SATUSD roll on the shared top-up signs");
        verify_signed_roll(
            &usd_shared,
            &usd,
            40,
            usd_cet,
            200,
            &eur_topup,
            created,
            7_818,
        )
        .expect("shared-top-up leg verifies alone (the premise)");
        let usd_shared_plan = VaultRollPlan {
            topup: Some(&eur_topup),
            roll_fee_sats: 7_818,
            ..usd_plan
        };
        let err = verify_signed_roll_pair(&usd_shared, &usd_shared_plan, &eur_roll, &eur_plan)
            .expect_err("shared top-up refused");
        assert!(err.to_string().contains("spent by both legs"), "{err}");

        // One CET txid named by both legs: both rolls spend the
        // same two payout outpoints.
        let (usd_same_cet, _) = sign_roll_tx(
            &secret(1),
            &secret(2),
            &usd,
            40,
            eur_cet,
            200,
            &usd_topup,
            created,
            200,
        )
        .expect("SATUSD roll on the SATEUR CET signs");
        let usd_same_cet_plan = VaultRollPlan {
            cet_txid: eur_cet,
            ..usd_plan
        };
        let err = verify_signed_roll_pair(&usd_same_cet, &usd_same_cet_plan, &eur_roll, &eur_plan)
            .expect_err("shared CET outpoints refused");
        assert!(err.to_string().contains("spent by both legs"), "{err}");

        // A top-up chained on the sibling roll's reopened output.
        let mut chained_topup = wp6_roll_topup(&usd, 95_638);
        chained_topup.outpoint = OutPoint::new(eur_roll.compute_txid(), 0);
        let (usd_chained, _) = sign_roll_tx(
            &secret(1),
            &secret(2),
            &usd,
            40,
            usd_cet,
            200,
            &chained_topup,
            created,
            200,
        )
        .expect("chained SATUSD roll signs");
        verify_signed_roll(
            &usd_chained,
            &usd,
            40,
            usd_cet,
            200,
            &chained_topup,
            created,
            200,
        )
        .expect("chained leg verifies alone (the premise)");
        let usd_chained_plan = VaultRollPlan {
            topup: Some(&chained_topup),
            ..usd_plan
        };
        let err = verify_signed_roll_pair(&usd_chained, &usd_chained_plan, &eur_roll, &eur_plan)
            .expect_err("chained roll refused");
        assert!(err.to_string().contains("sibling"), "{err}");

        // Two dollar legs are not the WP5 pair, however clean.
        let err = verify_signed_roll_pair(&usd_roll, &usd_plan, &usd_roll, &usd_plan)
            .expect_err("two USD legs refused");
        assert!(
            err.to_string().contains("one SATUSD and one SATEUR")
                || err.to_string().contains("same vault twice"),
            "{err}"
        );
    }

    #[test]
    fn sign_roll_as_party_two_party_flow_and_refusals() {
        let terms = sateur_prototype();
        let created = terms.created_at + 604_800;
        let topup = wp6_roll_topup(&terms, 103_256);
        let (unsigned, _, _) =
            roll_tx(&terms, 40, cet_txid(), 200, &topup, created, 200).expect("WP6 roll builds");
        // User first, holding only its own secret: input 0 signed,
        // the HP's inputs untouched.
        let (half, _) = sign_roll_as_party(
            &unsigned,
            RollParty::User,
            &secret(1),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200,
        )
        .expect("user signs its own input");
        assert_eq!(half.input[0].witness.len(), 1);
        assert!(half.input[1].witness.is_empty());
        assert!(half.input[2].witness.is_empty());
        // HP completes from the received half-signed transaction;
        // the secret-free gate accepts the result.
        let (full, reopened) = sign_roll_as_party(
            &half,
            RollParty::Hp,
            &secret(2),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200,
        )
        .expect("HP signs its own inputs");
        let verified = verify_signed_roll(&full, &terms, 40, cet_txid(), 200, &topup, created, 200)
            .expect("two-party roll verifies");
        assert_eq!(verified.vault_id, reopened.vault_id);
        // Reverse order works too.
        let (half_hp, _) = sign_roll_as_party(
            &unsigned,
            RollParty::Hp,
            &secret(2),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200,
        )
        .expect("HP signs first");
        assert!(half_hp.input[0].witness.is_empty());
        let (full2, _) = sign_roll_as_party(
            &half_hp,
            RollParty::User,
            &secret(1),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200,
        )
        .expect("user completes");
        assert!(
            verify_signed_roll(&full2, &terms, 40, cet_txid(), 200, &topup, created, 200).is_ok()
        );

        // Wrong secret for the claimed role, and the counterparty's
        // secret claimed as one's own.
        assert!(sign_roll_as_party(
            &unsigned,
            RollParty::User,
            &secret(2),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
        assert!(sign_roll_as_party(
            &unsigned,
            RollParty::Hp,
            &secret(1),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
        // Tampered shape refused before signing: one satoshi shaved
        // off the reopened output, reopened output redirected.
        let mut shaved = unsigned.clone();
        shaved.output[0].value = Amount::from_sat(342_855);
        assert!(sign_roll_as_party(
            &shaved,
            RollParty::User,
            &secret(1),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
        let mut redirected = unsigned.clone();
        redirected.output[0].script_pubkey =
            payout_script_pubkey(&terms.hp_pubkey).expect("hp script");
        assert!(sign_roll_as_party(
            &redirected,
            RollParty::Hp,
            &secret(2),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
        // Own input arriving pre-signed: refused, never signed over
        // (here the full transaction handed back to the user).
        assert!(sign_roll_as_party(
            &full,
            RollParty::User,
            &secret(1),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
        // Forged counterparty witness: the HP's signature copied
        // onto the user's input does not verify there, so the HP
        // refuses to add its own next to it.
        let mut forged = unsigned.clone();
        forged.input[0].witness = full.input[1].witness.clone();
        assert!(sign_roll_as_party(
            &forged,
            RollParty::Hp,
            &secret(2),
            &terms,
            40,
            cet_txid(),
            200,
            &topup,
            created,
            200
        )
        .is_err());
    }

    #[test]
    fn sign_roll_withdraw_as_party_two_party_flow_and_refusals() {
        let terms = sateur_prototype();
        let created = terms.created_at + 604_800;
        let (unsigned, _, _) =
            roll_withdraw_tx(&terms, 160, cet_txid(), 200, created, 200).expect("roll builds");
        let (half, _) = sign_roll_withdraw_as_party(
            &unsigned,
            RollParty::Hp,
            &secret(2),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200,
        )
        .expect("HP signs its own input");
        assert!(half.input[0].witness.is_empty());
        assert_eq!(half.input[1].witness.len(), 1);
        let (full, reopened) = sign_roll_withdraw_as_party(
            &half,
            RollParty::User,
            &secret(1),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200,
        )
        .expect("user completes");
        let verified =
            verify_signed_roll_withdraw(&full, &terms, 160, cet_txid(), 200, created, 200)
                .expect("two-party withdrawal roll verifies");
        assert_eq!(verified.vault_id, reopened.vault_id);
        // Wrong role secret, tampered withdrawal output, own input
        // pre-signed, forged counterparty witness.
        assert!(sign_roll_withdraw_as_party(
            &unsigned,
            RollParty::User,
            &secret(2),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200
        )
        .is_err());
        let mut shaved = unsigned.clone();
        let last = shaved.output.len() - 1;
        let value = shaved.output[last].value.to_sat();
        shaved.output[last].value = Amount::from_sat(value - 1);
        assert!(sign_roll_withdraw_as_party(
            &shaved,
            RollParty::User,
            &secret(1),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200
        )
        .is_err());
        assert!(sign_roll_withdraw_as_party(
            &full,
            RollParty::Hp,
            &secret(2),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200
        )
        .is_err());
        let mut forged = unsigned.clone();
        forged.input[1].witness = full.input[0].witness.clone();
        assert!(sign_roll_withdraw_as_party(
            &forged,
            RollParty::User,
            &secret(1),
            &terms,
            160,
            cet_txid(),
            200,
            created,
            200
        )
        .is_err());
    }
    /// Run the two-party setup exchange for one vault: each session
    /// holds only its own secret; only public nonces and partial
    /// signatures cross between them.
    fn two_party_setup(
        terms: &VaultTerms,
    ) -> (
        Vec<PresignedCet>,
        Transaction,
        LiftedSignature,
        TxOut,
        VaultPubNonces,
        VaultPubNonces,
        VaultPartialSignatures,
        VaultPartialSignatures,
    ) {
        let funding = funding_for(terms);
        let (user_session, user_nonces) = begin_vault_signing(
            RollParty::User,
            &secret(1),
            terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            1_700_691_200,
            100,
            100,
            [0x91; 32],
        )
        .expect("user session begins");
        let (hp_session, hp_nonces) = begin_vault_signing(
            RollParty::Hp,
            &secret(2),
            terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            1_700_691_200,
            100,
            100,
            [0x92; 32],
        )
        .expect("HP session begins");
        assert_eq!(user_session.pubnonces(), user_nonces);
        let user_partials = user_session.sign(&hp_nonces).expect("user partials");
        let hp_partials = hp_session.sign(&user_nonces).expect("HP partials");
        let (presigned, refund, refund_sig) = aggregate_vault_signatures(
            terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            1_700_691_200,
            100,
            100,
            &user_nonces,
            &hp_nonces,
            &user_partials,
            &hp_partials,
        )
        .expect("aggregation passes the receiving gates");
        (
            presigned,
            refund,
            refund_sig,
            funding,
            user_nonces,
            hp_nonces,
            user_partials,
            hp_partials,
        )
    }

    #[test]
    fn two_party_session_presigns_grid_and_refund_both_vaults() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let (presigned, refund, refund_sig, funding, ..) = two_party_setup(&terms);
            assert_eq!(presigned.len(), 303);
            // The aggregated set is the one the secret-free gates
            // accept, and the attested +10% CET completes from it.
            verify_presigned_cets(
                &presigned,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                &terms,
                funding_outpoint(),
                &funding,
                200,
            )
            .expect("grid verifies with no secrets");
            verify_signed_refund(
                &refund,
                &refund_sig,
                &terms,
                funding_outpoint(),
                &funding,
                1_700_691_200,
                100,
                100,
            )
            .expect("refund verifies with no secrets");
            let revealed = crate::adaptor::oracle_attestation_secret(
                &secret(3),
                &secret(4),
                &terms,
                &presigned[120].payout,
            )
            .expect("attestation secret exists");
            let completed = complete_cet(
                &presigned[120],
                &terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                funding_outpoint(),
                &funding,
                200,
                &revealed,
            )
            .expect("attested CET completes");
            assert_eq!(completed.vsize(), 154);
            assert_eq!(
                completed.output[0].value.to_sat(),
                presigned[120].payout.user_sats
            );
            let completed_refund = complete_signed_refund(
                &refund,
                &refund_sig,
                &terms,
                funding_outpoint(),
                &funding,
                1_700_691_200,
                100,
                100,
            )
            .expect("refund completes");
            assert_eq!(completed_refund.vsize(), 154);
            assert_eq!(completed_refund.lock_time.to_consensus_u32(), 1_700_691_200);
        }
    }

    #[test]
    fn two_party_session_refuses_wrong_role_and_bad_counterparty_nonces() {
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let begin = |party: RollParty, sk: &SecretKey| {
            begin_vault_signing(
                party,
                sk,
                &terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                funding_outpoint(),
                &funding,
                200,
                1_700_691_200,
                100,
                100,
                [0xa1; 32],
            )
        };
        // Swapped secrets: each role must present its own key.
        assert!(begin(RollParty::User, &secret(2)).is_err());
        assert!(begin(RollParty::Hp, &secret(1)).is_err());
        assert!(begin(RollParty::User, &secret(9)).is_err());

        let (session, own) = begin(RollParty::User, &secret(1)).expect("session begins");
        // A counterparty set copied from this party's own nonces.
        assert!(session.sign(&own).is_err());

        let (session, _own) = begin(RollParty::User, &secret(1)).expect("session begins");
        let (_hp, hp_nonces) = begin_vault_signing(
            RollParty::Hp,
            &secret(2),
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            1_700_691_200,
            100,
            100,
            [0xa2; 32],
        )
        .expect("HP session begins");
        // Truncated set: 302 of 303 steps (one tail missing).
        let mut truncated = hp_nonces.clone();
        truncated.cet.pop();
        assert!(session.sign(&truncated).is_err());

        let (session, _own) = begin(RollParty::User, &secret(1)).expect("session begins");
        // Repeated nonce inside the counterparty set.
        let mut repeated = hp_nonces.clone();
        repeated.cet[121] = repeated.cet[120];
        assert!(session.sign(&repeated).is_err());

        let (session, _own) = begin(RollParty::User, &secret(1)).expect("session begins");
        // Garbage nonce bytes.
        let mut garbage = hp_nonces.clone();
        garbage.cet[120] = [0xff; 66];
        assert!(session.sign(&garbage).is_err());
    }

    #[test]
    fn aggregate_vault_signatures_refuses_forged_or_misattributed_partials() {
        let terms = satusd_prototype();
        let (_p, _r, _s, funding, user_nonces, hp_nonces, user_partials, hp_partials) =
            two_party_setup(&terms);
        let aggregate = |un: &VaultPubNonces,
                         hn: &VaultPubNonces,
                         up: &VaultPartialSignatures,
                         hp: &VaultPartialSignatures| {
            aggregate_vault_signatures(
                &terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                funding_outpoint(),
                &funding,
                200,
                1_700_691_200,
                100,
                100,
                un,
                hn,
                up,
                hp,
            )
        };
        // Neighbouring step's partial in this step's slot.
        let mut swapped = hp_partials.clone();
        swapped.cet.swap(120, 121);
        assert!(aggregate(&user_nonces, &hp_nonces, &user_partials, &swapped).is_err());
        // The user's partials presented as the HP's.
        assert!(aggregate(&user_nonces, &hp_nonces, &user_partials, &user_partials).is_err());
        // Nonce sets swapped between the parties.
        assert!(aggregate(&hp_nonces, &user_nonces, &user_partials, &hp_partials).is_err());
        // Refund partial replaced by a CET partial.
        let mut bad_refund = user_partials.clone();
        bad_refund.refund = bad_refund.cet[120];
        assert!(aggregate(&user_nonces, &hp_nonces, &bad_refund, &hp_partials).is_err());
        // Truncated partial set.
        let mut truncated = hp_partials.clone();
        truncated.cet.pop();
        assert!(aggregate(&user_nonces, &hp_nonces, &user_partials, &truncated).is_err());
        // Out-of-range scalar bytes.
        let mut garbage = hp_partials.clone();
        garbage.cet[120] = [0xff; 32];
        assert!(aggregate(&user_nonces, &hp_nonces, &user_partials, &garbage).is_err());
    }

    #[test]
    fn setup_exchange_and_persistence_round_trip_through_bytes() {
        // The whole two-party setup crosses as bytes only, as it
        // would between two machines: round-1 nonces, round-2
        // partials, then the aggregated set is stored and reloaded
        // (as after a restart) before the attested CET and the
        // refund are completed from the reloaded bytes.
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let (user_session, user_nonces) = begin_vault_signing(
            RollParty::User,
            &secret(1),
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            1_700_691_200,
            100,
            100,
            [0xb1; 32],
        )
        .expect("user session begins");
        let (hp_session, hp_nonces) = begin_vault_signing(
            RollParty::Hp,
            &secret(2),
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            1_700_691_200,
            100,
            100,
            [0xb2; 32],
        )
        .expect("HP session begins");
        let user_nonce_bytes =
            encode_vault_pubnonces(RollParty::User, &terms, &user_nonces).expect("encode nonces");
        let hp_nonce_bytes =
            encode_vault_pubnonces(RollParty::Hp, &terms, &hp_nonces).expect("encode nonces");
        assert_eq!(user_nonce_bytes.len(), 38 + 304 * 66);
        let user_nonces_rx =
            decode_vault_pubnonces(&user_nonce_bytes, RollParty::User, &terms).expect("decode");
        let hp_nonces_rx =
            decode_vault_pubnonces(&hp_nonce_bytes, RollParty::Hp, &terms).expect("decode");
        assert_eq!(user_nonces_rx, user_nonces);
        assert_eq!(hp_nonces_rx, hp_nonces);

        let user_partials = user_session.sign(&hp_nonces_rx).expect("user partials");
        let hp_partials = hp_session.sign(&user_nonces_rx).expect("HP partials");
        let user_partial_bytes =
            encode_vault_partial_signatures(RollParty::User, &terms, &user_partials)
                .expect("encode partials");
        let hp_partial_bytes = encode_vault_partial_signatures(RollParty::Hp, &terms, &hp_partials)
            .expect("encode partials");
        assert_eq!(user_partial_bytes.len(), 38 + 304 * 32);
        let user_partials_rx =
            decode_vault_partial_signatures(&user_partial_bytes, RollParty::User, &terms)
                .expect("decode partials");
        let hp_partials_rx =
            decode_vault_partial_signatures(&hp_partial_bytes, RollParty::Hp, &terms)
                .expect("decode partials");
        assert_eq!(user_partials_rx, user_partials);
        assert_eq!(hp_partials_rx, hp_partials);

        let (presigned, _refund, refund_sig) = aggregate_vault_signatures(
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            1_700_691_200,
            100,
            100,
            &user_nonces_rx,
            &hp_nonces_rx,
            &user_partials_rx,
            &hp_partials_rx,
        )
        .expect("aggregation from decoded bytes");
        let stored = encode_presigned_setup(
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            200,
            1_700_691_200,
            100,
            100,
            &presigned,
            &refund_sig,
        )
        .expect("encode pre-signed setup");
        assert_eq!(stored.len(), 167 + 303 * 65 + 64);
        let loaded = decode_presigned_setup(&stored, &terms).expect("reload stored setup");
        assert_eq!(loaded.presigned.len(), 303);
        assert_eq!(loaded.funding_outpoint, funding_outpoint());
        assert_eq!(loaded.fee_sats, 200);
        assert_eq!(loaded.refund_locktime, 1_700_691_200);
        for (reloaded, original) in loaded.presigned.iter().zip(presigned.iter()) {
            assert_eq!(reloaded.payout, original.payout);
            assert_eq!(reloaded.tx, original.tx);
            assert_eq!(reloaded.adaptor_point, original.adaptor_point);
            assert_eq!(reloaded.fee_sats, original.fee_sats);
            assert_eq!(
                reloaded.adaptor_sig.to_bytes(),
                original.adaptor_sig.to_bytes()
            );
        }
        // Settlement and the refund complete from the reloaded set.
        let revealed = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &loaded.presigned[120].payout,
        )
        .expect("attestation secret exists");
        let completed = complete_cet(
            &loaded.presigned[120],
            &terms,
            &loaded.oracle_pk,
            &loaded.oracle_nonce_pk,
            loaded.funding_outpoint,
            &funding,
            loaded.fee_sats,
            &revealed,
        )
        .expect("attested CET completes from stored bytes");
        assert_eq!(completed.vsize(), 154);
        assert_eq!(
            completed.output[0].value.to_sat(),
            loaded.presigned[120].payout.user_sats
        );
        let completed_refund = complete_signed_refund(
            &loaded.refund,
            &loaded.refund_sig,
            &terms,
            loaded.funding_outpoint,
            &funding,
            loaded.refund_locktime,
            loaded.user_fee_sats,
            loaded.hp_fee_sats,
        )
        .expect("refund completes from stored bytes");
        assert_eq!(completed_refund.vsize(), 154);
    }

    #[test]
    fn setup_message_decode_refuses_tampering_and_confusion() {
        let terms = satusd_prototype();
        let other = sateur_prototype();
        let (_p, _r, _s, _f, user_nonces, hp_nonces, user_partials, _hp_partials) =
            two_party_setup(&terms);
        let nonce_bytes =
            encode_vault_pubnonces(RollParty::User, &terms, &user_nonces).expect("encode");
        let partial_bytes =
            encode_vault_partial_signatures(RollParty::User, &terms, &user_partials)
                .expect("encode");
        // Bound to the other party's role.
        assert!(decode_vault_pubnonces(&nonce_bytes, RollParty::Hp, &terms).is_err());
        assert!(decode_vault_partial_signatures(&partial_bytes, RollParty::Hp, &terms).is_err());
        // Bound to another vault.
        assert!(decode_vault_pubnonces(&nonce_bytes, RollParty::User, &other).is_err());
        // Kind confusion: nonces fed to the partial decoder and back.
        assert!(decode_vault_partial_signatures(&nonce_bytes, RollParty::User, &terms).is_err());
        assert!(decode_vault_pubnonces(&partial_bytes, RollParty::User, &terms).is_err());
        // Truncated and over-long buffers.
        assert!(decode_vault_pubnonces(
            &nonce_bytes[..nonce_bytes.len() - 1],
            RollParty::User,
            &terms
        )
        .is_err());
        let mut over_long = nonce_bytes.clone();
        over_long.push(0);
        assert!(decode_vault_pubnonces(&over_long, RollParty::User, &terms).is_err());
        // Garbage nonce point and a repeated nonce inside the bytes.
        let mut garbage = nonce_bytes.clone();
        garbage[38..38 + 66].copy_from_slice(&[0xff; 66]);
        assert!(decode_vault_pubnonces(&garbage, RollParty::User, &terms).is_err());
        let mut repeated = nonce_bytes.clone();
        let first: Vec<u8> = repeated[38..38 + 66].to_vec();
        repeated[38 + 66..38 + 132].copy_from_slice(&first);
        assert!(decode_vault_pubnonces(&repeated, RollParty::User, &terms).is_err());
        // Out-of-range partial scalar.
        let mut bad_scalar = partial_bytes.clone();
        bad_scalar[38..38 + 32].copy_from_slice(&[0xff; 32]);
        assert!(decode_vault_partial_signatures(&bad_scalar, RollParty::User, &terms).is_err());
        // Encoding refuses what decoding would: truncated sets and
        // the HP's nonces under the user's role are still encodable
        // only as their own role, and a short set never encodes.
        let mut truncated = hp_nonces.clone();
        truncated.cet.pop();
        assert!(encode_vault_pubnonces(RollParty::Hp, &terms, &truncated).is_err());
        let mut truncated_partials = user_partials.clone();
        truncated_partials.cet.pop();
        assert!(
            encode_vault_partial_signatures(RollParty::User, &terms, &truncated_partials).is_err()
        );
    }

    #[test]
    fn presigned_setup_storage_refuses_tampering() {
        let terms = sateur_prototype();
        let (presigned, _refund, refund_sig, _funding, ..) = two_party_setup(&terms);
        let stored = encode_presigned_setup(
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            200,
            1_700_691_200,
            100,
            100,
            &presigned,
            &refund_sig,
        )
        .expect("encode pre-signed setup");
        assert!(decode_presigned_setup(&stored, &terms).is_ok());
        // Another vault's terms.
        assert!(decode_presigned_setup(&stored, &satusd_prototype()).is_err());
        // Truncated / over-long.
        assert!(decode_presigned_setup(&stored[..stored.len() - 1], &terms).is_err());
        let mut over_long = stored.clone();
        over_long.push(0);
        assert!(decode_presigned_setup(&over_long, &terms).is_err());
        // Neighbouring steps' adaptor signatures swapped in storage.
        let mut swapped = stored.clone();
        let step120: Vec<u8> = swapped[167 + 120 * 65..167 + 121 * 65].to_vec();
        let step121: Vec<u8> = swapped[167 + 121 * 65..167 + 122 * 65].to_vec();
        swapped[167 + 120 * 65..167 + 121 * 65].copy_from_slice(&step121);
        swapped[167 + 121 * 65..167 + 122 * 65].copy_from_slice(&step120);
        assert!(decode_presigned_setup(&swapped, &terms).is_err());
        // One corrupted byte inside an adaptor signature.
        let mut corrupted = stored.clone();
        corrupted[167 + 120 * 65 + 40] ^= 1;
        assert!(decode_presigned_setup(&corrupted, &terms).is_err());
        // Header tampering: CET fee 200 -> 201, refund locktime
        // moved earlier, funding vout changed. Each rebuilds a
        // different transaction than the signatures cover.
        let mut fee_tampered = stored.clone();
        fee_tampered[146] = 201;
        assert!(decode_presigned_setup(&fee_tampered, &terms).is_err());
        let mut locktime_tampered = stored.clone();
        locktime_tampered[147] ^= 1;
        assert!(decode_presigned_setup(&locktime_tampered, &terms).is_err());
        let mut outpoint_tampered = stored.clone();
        outpoint_tampered[138] ^= 1;
        assert!(decode_presigned_setup(&outpoint_tampered, &terms).is_err());
        // Encoding an unverified set is refused: the refund
        // signature of a different locktime never gets persisted.
        let (_p2, _r2, other_refund_sig, ..) = two_party_setup(&terms);
        let mut wrong_sig = other_refund_sig.to_bytes();
        wrong_sig[40] ^= 1;
        let wrong_sig = LiftedSignature::from_bytes(&wrong_sig).expect("still a scalar");
        assert!(encode_presigned_setup(
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            200,
            1_700_691_200,
            100,
            100,
            &presigned,
            &wrong_sig,
        )
        .is_err());
    }

    /// Run the oracle-set two-party exchange in memory: each
    /// session holds only its own secret and the pinned set.
    #[allow(clippy::type_complexity)]
    fn oracle_set_two_party(
        terms: &VaultTerms,
        set: &crate::oracle_set::OracleSet,
    ) -> (
        Vec<PresignedCet>,
        Vec<PresignedCet>,
        Transaction,
        LiftedSignature,
        TxOut,
        OracleSetPubNonces,
        OracleSetPubNonces,
        OracleSetPartialSignatures,
        OracleSetPartialSignatures,
    ) {
        let funding = funding_for(terms);
        let (user_session, user_nonces) = begin_oracle_set_signing(
            RollParty::User,
            &secret(1),
            set,
            terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            [0xc1; 32],
        )
        .expect("user oracle-set session begins");
        let (hp_session, hp_nonces) = begin_oracle_set_signing(
            RollParty::Hp,
            &secret(2),
            set,
            terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            [0xc2; 32],
        )
        .expect("HP oracle-set session begins");
        assert_eq!(user_session.pubnonces(), user_nonces);
        let user_partials = user_session.sign(&hp_nonces).expect("user partials");
        let hp_partials = hp_session.sign(&user_nonces).expect("HP partials");
        let (normal, stress, refund, refund_sig) = aggregate_oracle_set_signatures(
            set,
            terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            &user_nonces,
            &hp_nonces,
            &user_partials,
            &hp_partials,
        )
        .expect("oracle-set aggregation passes the receiving gates");
        (
            normal,
            stress,
            refund,
            refund_sig,
            funding,
            user_nonces,
            hp_nonces,
            user_partials,
            hp_partials,
        )
    }

    #[test]
    fn oracle_set_pubnonces_are_domain_separated_per_tier() {
        // Same party, same master seed: the normal and stress
        // nonce streams must differ at every step (signing both
        // grids from one stream would reuse secret nonces across
        // adaptor signatures and leak the party key), the single
        // refund nonce must collide with neither grid, and each
        // tier's stream is exactly the Phase 1 session begun
        // from that tier's domain-separated seed -- with the
        // refund taken from the normal session only.
        let terms = satusd_prototype();
        let set = crate::oracle_set::tests::vector_set();
        let funding = funding_for(&terms);
        let (_session, nonces) = begin_oracle_set_signing(
            RollParty::User,
            &secret(1),
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            [0xc1; 32],
        )
        .expect("oracle-set session begins");
        for step in 0..crate::cet::CET_COUNT {
            assert_ne!(nonces.normal[step], nonces.stress[step], "step {step}");
        }
        assert!(!nonces.normal.contains(&nonces.refund));
        assert!(!nonces.stress.contains(&nonces.refund));

        for (tier, grid) in [
            (crate::oracle_set::OracleTier::Normal, &nonces.normal),
            (crate::oracle_set::OracleTier::Stress, &nonces.stress),
        ] {
            let ann = set.announcement(tier);
            let (_phase1, phase1_nonces) = begin_vault_signing(
                RollParty::User,
                &secret(1),
                &terms,
                &PublicKey::from_slice(&ann.oracle_pubkey).expect("tier oracle key"),
                &PublicKey::from_slice(&ann.nonce_pubkey).expect("tier nonce key"),
                funding_outpoint(),
                &funding,
                1_000,
                1_700_691_200,
                100,
                100,
                set.tier_seed(&[0xc1; 32], tier),
            )
            .expect("tier session begins");
            assert_eq!(&phase1_nonces.cet, grid, "{} grid stream", tier.name());
            if tier == crate::oracle_set::OracleTier::Normal {
                assert_eq!(phase1_nonces.refund, nonces.refund);
            } else {
                assert_ne!(phase1_nonces.refund, nonces.refund);
            }
        }
    }

    #[test]
    fn oracle_set_two_party_exchange_crosses_as_bytes_only() {
        // The whole Phase 2 setup crosses as bytes only, as it
        // would between two machines: kind-4 nonces, kind-5
        // partials, aggregation, then kind-6 storage and reload
        // before each tier's attestation completes its own CET.
        let terms = satusd_prototype();
        let set = crate::oracle_set::tests::vector_set();
        let funding = funding_for(&terms);
        let (user_session, user_nonces) = begin_oracle_set_signing(
            RollParty::User,
            &secret(1),
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            [0xc1; 32],
        )
        .expect("user session begins");
        let (hp_session, hp_nonces) = begin_oracle_set_signing(
            RollParty::Hp,
            &secret(2),
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            [0xc2; 32],
        )
        .expect("HP session begins");

        let user_nonce_bytes =
            encode_oracle_set_pubnonces(RollParty::User, &terms, &set, &user_nonces)
                .expect("encode user nonces");
        let hp_nonce_bytes = encode_oracle_set_pubnonces(RollParty::Hp, &terms, &set, &hp_nonces)
            .expect("encode HP nonces");
        assert_eq!(user_nonce_bytes.len(), 70 + 607 * 66);
        assert_eq!(&user_nonce_bytes[..4], b"SFD1");
        assert_eq!(user_nonce_bytes[4], 4);
        let user_nonces_rx =
            decode_oracle_set_pubnonces(&user_nonce_bytes, RollParty::User, &terms, &set)
                .expect("decode user nonces");
        let hp_nonces_rx =
            decode_oracle_set_pubnonces(&hp_nonce_bytes, RollParty::Hp, &terms, &set)
                .expect("decode HP nonces");
        assert_eq!(user_nonces_rx, user_nonces);
        assert_eq!(hp_nonces_rx, hp_nonces);

        let user_partials = user_session.sign(&hp_nonces_rx).expect("user partials");
        let hp_partials = hp_session.sign(&user_nonces_rx).expect("HP partials");
        let user_partial_bytes =
            encode_oracle_set_partial_signatures(RollParty::User, &terms, &set, &user_partials)
                .expect("encode user partials");
        let hp_partial_bytes =
            encode_oracle_set_partial_signatures(RollParty::Hp, &terms, &set, &hp_partials)
                .expect("encode HP partials");
        assert_eq!(user_partial_bytes.len(), 70 + 607 * 32);
        assert_eq!(user_partial_bytes[4], 5);
        let user_partials_rx = decode_oracle_set_partial_signatures(
            &user_partial_bytes,
            RollParty::User,
            &terms,
            &set,
        )
        .expect("decode user partials");
        let hp_partials_rx =
            decode_oracle_set_partial_signatures(&hp_partial_bytes, RollParty::Hp, &terms, &set)
                .expect("decode HP partials");
        assert_eq!(user_partials_rx, user_partials);
        assert_eq!(hp_partials_rx, hp_partials);

        let (normal, stress, refund, refund_sig) = aggregate_oracle_set_signatures(
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            &user_nonces_rx,
            &hp_nonces_rx,
            &user_partials_rx,
            &hp_partials_rx,
        )
        .expect("aggregation from decoded bytes");
        assert_eq!(normal.len(), crate::cet::CET_COUNT);
        assert_eq!(stress.len(), crate::cet::CET_COUNT);
        verify_signed_refund(
            &refund,
            &refund_sig,
            &terms,
            funding_outpoint(),
            &funding,
            1_700_691_200,
            100,
            100,
        )
        .expect("single refund verifies");

        // The two-party aggregate is byte-identical to the
        // both-secrets pre-signing for the same master seeds:
        // the tier sessions derive nonces exactly as
        // `presign_oracle_set_cets` does.
        let (presigned_normal, presigned_stress) = presign_oracle_set_cets(
            &secret(1),
            &secret(2),
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            [0xc1; 32],
            [0xc2; 32],
        )
        .expect("both-secrets pre-signing");
        for (aggregated, presigned) in normal
            .iter()
            .zip(presigned_normal.iter())
            .chain(stress.iter().zip(presigned_stress.iter()))
        {
            assert_eq!(aggregated.tx, presigned.tx);
            assert_eq!(aggregated.adaptor_point, presigned.adaptor_point);
            assert_eq!(
                aggregated.adaptor_sig.to_bytes(),
                presigned.adaptor_sig.to_bytes()
            );
        }

        let stored = encode_oracle_set_presigned_setup(
            &terms,
            &set,
            funding_outpoint(),
            1_000,
            1_700_691_200,
            100,
            100,
            &normal,
            &stress,
            &refund_sig,
        )
        .expect("encode oracle-set pre-signed setup");
        assert_eq!(stored.len(), 265 + 606 * 65 + 64);
        assert_eq!(stored[4], 6);
        let loaded = decode_oracle_set_presigned_setup(&stored, &terms, &set)
            .expect("reload stored oracle-set setup");
        assert_eq!(loaded.oracle_set_id, set.oracle_set_id());
        assert_eq!(loaded.normal.len(), crate::cet::CET_COUNT);
        assert_eq!(loaded.stress.len(), crate::cet::CET_COUNT);
        for (reloaded, original) in loaded
            .normal
            .iter()
            .zip(normal.iter())
            .chain(loaded.stress.iter().zip(stress.iter()))
        {
            assert_eq!(reloaded.tx, original.tx);
            assert_eq!(
                reloaded.adaptor_sig.to_bytes(),
                original.adaptor_sig.to_bytes()
            );
        }

        // Each tier's attestation secret completes only its own
        // reloaded CET (vector tier secrets 3/4 normal, 5/7
        // stress, as in the presign test).
        let payout = cet_payout(&terms, 100).expect("step 100 exists");
        let normal_secret =
            crate::adaptor::oracle_attestation_secret(&secret(3), &secret(4), &terms, &payout)
                .expect("normal attestation secret");
        let stress_secret =
            crate::adaptor::oracle_attestation_secret(&secret(5), &secret(7), &terms, &payout)
                .expect("stress attestation secret");
        complete_oracle_set_cet(
            &loaded.normal[100],
            &set,
            crate::oracle_set::OracleTier::Normal,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            &normal_secret,
        )
        .expect("normal reveal completes the normal CET");
        complete_oracle_set_cet(
            &loaded.stress[100],
            &set,
            crate::oracle_set::OracleTier::Stress,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            &stress_secret,
        )
        .expect("stress reveal completes the stress CET");
        assert!(
            complete_oracle_set_cet(
                &loaded.stress[100],
                &set,
                crate::oracle_set::OracleTier::Stress,
                &terms,
                funding_outpoint(),
                &funding,
                1_000,
                &normal_secret,
            )
            .is_err(),
            "normal reveal completes no stress CET"
        );
        assert!(
            complete_oracle_set_cet(
                &loaded.normal[100],
                &set,
                crate::oracle_set::OracleTier::Normal,
                &terms,
                funding_outpoint(),
                &funding,
                1_000,
                &stress_secret,
            )
            .is_err(),
            "stress reveal completes no normal CET"
        );
        let completed_refund = complete_signed_refund(
            &loaded.refund,
            &loaded.refund_sig,
            &terms,
            loaded.funding_outpoint,
            &funding,
            loaded.refund_locktime,
            loaded.user_fee_sats,
            loaded.hp_fee_sats,
        )
        .expect("refund completes from stored bytes");
        assert_eq!(completed_refund.lock_time.to_consensus_u32(), 1_700_691_200);
    }

    #[test]
    fn oracle_set_session_and_aggregate_refuse_copy_repeat_and_swaps() {
        let terms = satusd_prototype();
        let set = crate::oracle_set::tests::vector_set();
        let funding = funding_for(&terms);
        let begin_user = || {
            begin_oracle_set_signing(
                RollParty::User,
                &secret(1),
                &set,
                &terms,
                funding_outpoint(),
                &funding,
                1_000,
                1_700_691_200,
                100,
                100,
                [0xc1; 32],
            )
            .expect("user session begins")
        };
        // Wrong role secret, and a set announcing another vault.
        assert!(begin_oracle_set_signing(
            RollParty::User,
            &secret(2),
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            [0xc1; 32],
        )
        .is_err());
        let mut foreign = set.clone();
        foreign.vault_id = [0x42; 32];
        assert!(begin_oracle_set_signing(
            RollParty::User,
            &secret(1),
            &foreign,
            &terms,
            funding_outpoint(),
            &funding,
            1_000,
            1_700_691_200,
            100,
            100,
            [0xc1; 32],
        )
        .is_err());

        let (_n, _s, _r, _rs, _f, user_nonces, hp_nonces, user_partials, hp_partials) =
            oracle_set_two_party(&terms, &set);

        // Counterparty nonce copied across tiers from this
        // party's own set (HP normal slot carries the user's
        // stress nonce): refused at sign, where a per-tier
        // session alone could not see it.
        let (session, _own) = begin_user();
        let mut copied = hp_nonces.clone();
        copied.normal[0] = user_nonces.stress[0];
        let err = session.sign(&copied).expect_err("cross-tier copy refused");
        assert!(err.to_string().contains("copies"), "{err}");
        // Counterparty repeat across its own tiers.
        let (session, _own) = begin_user();
        let mut repeated = hp_nonces.clone();
        repeated.stress[0] = repeated.normal[0];
        assert!(session.sign(&repeated).is_err());
        // Counterparty refund nonce copying a CET nonce of ours.
        let (session, _own) = begin_user();
        let mut refund_copy = hp_nonces.clone();
        refund_copy.refund = user_nonces.stress[5];
        assert!(session.sign(&refund_copy).is_err());
        // Truncated stress grid.
        let (session, _own) = begin_user();
        let mut truncated = hp_nonces.clone();
        truncated.stress.pop();
        assert!(session.sign(&truncated).is_err());

        let aggregate = |un: &OracleSetPubNonces,
                         hn: &OracleSetPubNonces,
                         up: &OracleSetPartialSignatures,
                         hp: &OracleSetPartialSignatures| {
            aggregate_oracle_set_signatures(
                &set,
                &terms,
                funding_outpoint(),
                &funding,
                1_000,
                1_700_691_200,
                100,
                100,
                un,
                hn,
                up,
                hp,
            )
        };
        // Swapped normal/stress counterparty nonce sets: the
        // partials were made against the unswapped sets, so
        // aggregation must not produce a valid aggregate for
        // the claimed tiers.
        let mut swapped_nonces = hp_nonces.clone();
        std::mem::swap(&mut swapped_nonces.normal, &mut swapped_nonces.stress);
        assert!(
            aggregate(&user_nonces, &swapped_nonces, &user_partials, &hp_partials).is_err(),
            "swapped counterparty nonce sets refused at aggregation"
        );
        // Swapped normal/stress partial sets.
        let mut swapped_partials = hp_partials.clone();
        std::mem::swap(&mut swapped_partials.normal, &mut swapped_partials.stress);
        assert!(
            aggregate(&user_nonces, &hp_nonces, &user_partials, &swapped_partials).is_err(),
            "swapped partial sets refused at aggregation"
        );
        // HP nonce copied from a user nonce in the other tier.
        let mut cross_copy = hp_nonces.clone();
        cross_copy.stress[0] = user_nonces.normal[0];
        assert!(
            aggregate(&user_nonces, &cross_copy, &user_partials, &hp_partials).is_err(),
            "cross-tier nonce copy refused at aggregation"
        );
        // The user's partials presented as the HP's.
        assert!(aggregate(&user_nonces, &hp_nonces, &user_partials, &user_partials).is_err());
    }

    #[test]
    fn oracle_set_wire_decode_refuses_tampering_and_phase1_confusion() {
        let terms = satusd_prototype();
        let set = crate::oracle_set::tests::vector_set();
        let (normal, stress, _refund, refund_sig, _f, user_nonces, _hn, user_partials, _hp) =
            oracle_set_two_party(&terms, &set);
        let nonce_bytes = encode_oracle_set_pubnonces(RollParty::User, &terms, &set, &user_nonces)
            .expect("encode nonces");
        let partial_bytes =
            encode_oracle_set_partial_signatures(RollParty::User, &terms, &set, &user_partials)
                .expect("encode partials");
        let stored = encode_oracle_set_presigned_setup(
            &terms,
            &set,
            funding_outpoint(),
            1_000,
            1_700_691_200,
            100,
            100,
            &normal,
            &stress,
            &refund_sig,
        )
        .expect("encode pre-signed setup");
        assert!(decode_oracle_set_pubnonces(&nonce_bytes, RollParty::User, &terms, &set).is_ok());
        assert!(decode_oracle_set_partial_signatures(
            &partial_bytes,
            RollParty::User,
            &terms,
            &set
        )
        .is_ok());
        assert!(decode_oracle_set_presigned_setup(&stored, &terms, &set).is_ok());

        // Wrong role.
        assert!(decode_oracle_set_pubnonces(&nonce_bytes, RollParty::Hp, &terms, &set).is_err());
        assert!(
            decode_oracle_set_partial_signatures(&partial_bytes, RollParty::Hp, &terms, &set)
                .is_err()
        );
        // Wrong oracle set: same vault, different announcement
        // event, so a different oracle_set_id.
        let mut other_set = set.clone();
        other_set.event_id = "sfd-phase2-vector-other".to_string();
        let err = decode_oracle_set_pubnonces(&nonce_bytes, RollParty::User, &terms, &other_set)
            .expect_err("wrong oracle set refused");
        assert!(err.to_string().contains("oracle set id"), "{err}");
        assert!(decode_oracle_set_presigned_setup(&stored, &terms, &other_set).is_err());
        // Tampered header bindings: vault id byte, set id byte,
        // kind byte, magic.
        let mut vault_tampered = nonce_bytes.clone();
        vault_tampered[5] ^= 1;
        assert!(
            decode_oracle_set_pubnonces(&vault_tampered, RollParty::User, &terms, &set).is_err()
        );
        let mut set_tampered = stored.clone();
        set_tampered[37] ^= 1;
        let err = decode_oracle_set_presigned_setup(&set_tampered, &terms, &set)
            .expect_err("tampered set id refused");
        assert!(err.to_string().contains("oracle set id"), "{err}");
        let mut kind_tampered = nonce_bytes.clone();
        kind_tampered[4] = 5;
        assert!(
            decode_oracle_set_pubnonces(&kind_tampered, RollParty::User, &terms, &set).is_err()
        );
        let mut magic_tampered = partial_bytes.clone();
        magic_tampered[0] = b'X';
        assert!(decode_oracle_set_partial_signatures(
            &magic_tampered,
            RollParty::User,
            &terms,
            &set
        )
        .is_err());
        // Truncated and over-long, all three kinds.
        for bytes in [&nonce_bytes, &partial_bytes, &stored] {
            assert!(decode_oracle_set_pubnonces(
                &bytes[..bytes.len() - 1],
                RollParty::User,
                &terms,
                &set
            )
            .is_err());
        }
        let mut over_long = stored.clone();
        over_long.push(0);
        assert!(decode_oracle_set_presigned_setup(&over_long, &terms, &set).is_err());
        // Cross-tier repeated nonce inside the bytes: normal
        // step 0 copied over stress step 0.
        let mut repeated = nonce_bytes.clone();
        let first: Vec<u8> = repeated[70..70 + 66].to_vec();
        let stress0 = 70 + crate::cet::CET_COUNT * 66;
        repeated[stress0..stress0 + 66].copy_from_slice(&first);
        let err = decode_oracle_set_pubnonces(&repeated, RollParty::User, &terms, &set)
            .expect_err("cross-tier repeated nonce refused");
        assert!(err.to_string().contains("repeats"), "{err}");
        // Garbage nonce point, out-of-range partial scalar.
        let mut garbage = nonce_bytes.clone();
        garbage[70..70 + 66].copy_from_slice(&[0xff; 66]);
        assert!(decode_oracle_set_pubnonces(&garbage, RollParty::User, &terms, &set).is_err());
        let mut bad_scalar = partial_bytes.clone();
        let stress_partial0 = 70 + crate::cet::CET_COUNT * 32;
        bad_scalar[stress_partial0..stress_partial0 + 32].copy_from_slice(&[0xff; 32]);
        assert!(
            decode_oracle_set_partial_signatures(&bad_scalar, RollParty::User, &terms, &set)
                .is_err()
        );
        // Swapped grids in storage, swapped tier keys in the
        // header, one corrupted adaptor-signature byte, and a
        // tampered CET fee in the header.
        let grid_len = crate::cet::CET_COUNT * 65;
        let mut swapped_grids = stored.clone();
        let normal_block: Vec<u8> = swapped_grids[265..265 + grid_len].to_vec();
        let stress_block: Vec<u8> = swapped_grids[265 + grid_len..265 + 2 * grid_len].to_vec();
        swapped_grids[265..265 + grid_len].copy_from_slice(&stress_block);
        swapped_grids[265 + grid_len..265 + 2 * grid_len].copy_from_slice(&normal_block);
        assert!(
            decode_oracle_set_presigned_setup(&swapped_grids, &terms, &set).is_err(),
            "swapped grids refused at load"
        );
        let mut swapped_keys = stored.clone();
        let normal_keys: Vec<u8> = swapped_keys[69..135].to_vec();
        let stress_keys: Vec<u8> = swapped_keys[135..201].to_vec();
        swapped_keys[69..135].copy_from_slice(&stress_keys);
        swapped_keys[135..201].copy_from_slice(&normal_keys);
        assert!(decode_oracle_set_presigned_setup(&swapped_keys, &terms, &set).is_err());
        let mut corrupted = stored.clone();
        corrupted[265 + 100 * 65 + 40] ^= 1;
        assert!(decode_oracle_set_presigned_setup(&corrupted, &terms, &set).is_err());
        let mut fee_tampered = stored.clone();
        fee_tampered[244] ^= 1;
        assert!(decode_oracle_set_presigned_setup(&fee_tampered, &terms, &set).is_err());
        // Encoding refuses what decoding would.
        let mut truncated = user_nonces.clone();
        truncated.stress.pop();
        assert!(encode_oracle_set_pubnonces(RollParty::User, &terms, &set, &truncated).is_err());
        let mut repeat_encode = user_nonces.clone();
        repeat_encode.stress[0] = repeat_encode.normal[0];
        assert!(
            encode_oracle_set_pubnonces(RollParty::User, &terms, &set, &repeat_encode).is_err()
        );

        // Phase 1 confusion, both directions: kinds 1-3 bytes
        // are refused by the oracle-set decoders and kinds 4-6
        // bytes by the Phase 1 decoders.
        let (phase1, _r, phase1_refund_sig, _f, phase1_nonces, _hn, phase1_partials, _hp) =
            two_party_setup(&terms);
        let phase1_nonce_bytes =
            encode_vault_pubnonces(RollParty::User, &terms, &phase1_nonces).expect("encode");
        let phase1_partial_bytes =
            encode_vault_partial_signatures(RollParty::User, &terms, &phase1_partials)
                .expect("encode");
        let phase1_stored = encode_presigned_setup(
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            200,
            1_700_691_200,
            100,
            100,
            &phase1,
            &phase1_refund_sig,
        )
        .expect("encode Phase 1 setup");
        assert!(
            decode_oracle_set_pubnonces(&phase1_nonce_bytes, RollParty::User, &terms, &set)
                .is_err()
        );
        assert!(decode_oracle_set_partial_signatures(
            &phase1_partial_bytes,
            RollParty::User,
            &terms,
            &set
        )
        .is_err());
        assert!(decode_oracle_set_presigned_setup(&phase1_stored, &terms, &set).is_err());
        assert!(decode_vault_pubnonces(&nonce_bytes, RollParty::User, &terms).is_err());
        assert!(decode_vault_partial_signatures(&partial_bytes, RollParty::User, &terms).is_err());
        assert!(decode_presigned_setup(&stored, &terms).is_err());
    }

    #[test]
    fn verify_completed_cet_gates_the_received_settlement() {
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let presigned = presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0xa1; 32],
            [0xa2; 32],
        )
        .expect("whole grid pre-signs");
        let revealed = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &presigned[120].payout,
        )
        .expect("attestation secret exists");
        let completed = complete_cet(
            &presigned[120],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &revealed,
        )
        .expect("attested CET completes");

        // The genuine finalized CET passes with no secrets.
        assert!(
            verify_completed_cet(&completed, &terms, 120, funding_outpoint(), &funding, 200,)
                .is_ok()
        );

        // Claimed as the neighbouring step: refused even though the
        // witness is valid for step 120.
        assert!(
            verify_completed_cet(&completed, &terms, 121, funding_outpoint(), &funding, 200,)
                .is_err()
        );
        // A different agreed fee than the one baked in: refused.
        assert!(
            verify_completed_cet(&completed, &terms, 120, funding_outpoint(), &funding, 201,)
                .is_err()
        );
        // Zero agreed fee: refused as non-relaying.
        assert!(
            verify_completed_cet(&completed, &terms, 120, funding_outpoint(), &funding, 0,)
                .is_err()
        );
        // Another vault's terms / wrong funding outpoint: refused.
        assert!(verify_completed_cet(
            &completed,
            &sateur_prototype(),
            120,
            funding_outpoint(),
            &funding,
            200,
        )
        .is_err());
        let mut wrong_outpoint = funding_outpoint();
        wrong_outpoint.vout += 1;
        assert!(
            verify_completed_cet(&completed, &terms, 120, wrong_outpoint, &funding, 200,).is_err()
        );

        // One satoshi shaved from the user into the fee.
        let mut shaved = completed.clone();
        shaved.output[0].value = Amount::from_sat(shaved.output[0].value.to_sat() - 1);
        assert!(
            verify_completed_cet(&shaved, &terms, 120, funding_outpoint(), &funding, 200,).is_err()
        );
        // Payout redirected to another script.
        let mut redirected = completed.clone();
        redirected.output[0].script_pubkey =
            payout_script_pubkey(&pubkey_of(&secret(9)).serialize()).expect("payout script works");
        assert!(
            verify_completed_cet(&redirected, &terms, 120, funding_outpoint(), &funding, 200,)
                .is_err()
        );
        // Unsigned, corrupted signature, and a 65-byte witness
        // carrying an explicit sighash byte: all refused.
        let mut unsigned = completed.clone();
        unsigned.input[0].witness = Default::default();
        assert!(
            verify_completed_cet(&unsigned, &terms, 120, funding_outpoint(), &funding, 200,)
                .is_err()
        );
        let mut corrupted = completed.clone();
        let mut sig = corrupted.input[0].witness[0].to_vec();
        sig[40] ^= 1;
        corrupted.input[0].witness = bitcoin::Witness::from_slice(&[sig]);
        assert!(
            verify_completed_cet(&corrupted, &terms, 120, funding_outpoint(), &funding, 200,)
                .is_err()
        );
        let mut explicit_sighash = completed.clone();
        let mut sig65 = explicit_sighash.input[0].witness[0].to_vec();
        sig65.push(0x01);
        explicit_sighash.input[0].witness = bitcoin::Witness::from_slice(&[sig65]);
        assert!(verify_completed_cet(
            &explicit_sighash,
            &terms,
            120,
            funding_outpoint(),
            &funding,
            200,
        )
        .is_err());
    }

    #[test]
    fn verify_completed_refund_gates_the_received_exit() {
        for terms in [satusd_prototype(), sateur_prototype()] {
            let funding = funding_for(&terms);
            let locktime = (terms.maturity + 86_400) as u32;
            let (tx, sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
                [0x33; 32],
                [0x44; 32],
            )
            .expect("refund co-signing works");
            let done = complete_signed_refund(
                &tx,
                &sig,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .expect("verified refund completes");

            // The genuine finalized refund passes with no secrets.
            assert!(verify_completed_refund(
                &done,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .is_ok());
            // Claimed under a different locktime or fee split: refused
            // even though the witness is valid for the agreed refund.
            assert!(verify_completed_refund(
                &done,
                &terms,
                funding_outpoint(),
                &funding,
                locktime - 86_400,
                100,
                100,
            )
            .is_err());
            assert!(verify_completed_refund(
                &done,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                200,
                0,
            )
            .is_err());
            // Zero total fee: refused as non-relaying.
            assert!(verify_completed_refund(
                &done,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                0,
                0,
            )
            .is_err());
            // Wrong funding outpoint: refused.
            let mut wrong_outpoint = funding_outpoint();
            wrong_outpoint.vout += 1;
            assert!(verify_completed_refund(
                &done,
                &terms,
                wrong_outpoint,
                &funding,
                locktime,
                100,
                100,
            )
            .is_err());

            // An earlier locktime baked in (early unwind), the final
            // sequence that disables nLockTime, a one-satoshi shave,
            // and a redirected payout: all refused.
            let mut early = done.clone();
            early.lock_time = bitcoin::absolute::LockTime::from_consensus(locktime - 86_400);
            assert!(verify_completed_refund(
                &early,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .is_err());
            let mut final_seq = done.clone();
            final_seq.input[0].sequence = Sequence(0xFFFF_FFFF);
            assert!(verify_completed_refund(
                &final_seq,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .is_err());
            let mut shaved = done.clone();
            shaved.output[0].value = Amount::from_sat(shaved.output[0].value.to_sat() - 1);
            assert!(verify_completed_refund(
                &shaved,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .is_err());
            let mut redirected = done.clone();
            redirected.output[1].script_pubkey =
                payout_script_pubkey(&pubkey_of(&secret(9)).serialize())
                    .expect("payout script works");
            assert!(verify_completed_refund(
                &redirected,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .is_err());
            // Unsigned, corrupted signature, and a 65-byte witness
            // carrying an explicit sighash byte: all refused.
            let mut unsigned = done.clone();
            unsigned.input[0].witness = Default::default();
            assert!(verify_completed_refund(
                &unsigned,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .is_err());
            let mut corrupted = done.clone();
            let mut sig_bytes = corrupted.input[0].witness[0].to_vec();
            sig_bytes[40] ^= 1;
            corrupted.input[0].witness = bitcoin::Witness::from_slice(&[sig_bytes]);
            assert!(verify_completed_refund(
                &corrupted,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .is_err());
            let mut explicit_sighash = done.clone();
            let mut sig65 = explicit_sighash.input[0].witness[0].to_vec();
            sig65.push(0x01);
            explicit_sighash.input[0].witness = bitcoin::Witness::from_slice(&[sig65]);
            assert!(verify_completed_refund(
                &explicit_sighash,
                &terms,
                funding_outpoint(),
                &funding,
                locktime,
                100,
                100,
            )
            .is_err());
        }
        // Another vault's terms against a genuine refund: refused.
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let locktime = (terms.maturity + 86_400) as u32;
        let (tx, sig) = sign_refund_tx(
            &secret(1),
            &secret(2),
            &terms,
            funding_outpoint(),
            &funding,
            locktime,
            100,
            100,
            [0x33; 32],
            [0x44; 32],
        )
        .expect("refund co-signing works");
        let done = complete_signed_refund(
            &tx,
            &sig,
            &terms,
            funding_outpoint(),
            &funding,
            locktime,
            100,
            100,
        )
        .expect("verified refund completes");
        assert!(verify_completed_refund(
            &done,
            &sateur_prototype(),
            funding_outpoint(),
            &funding,
            locktime,
            100,
            100,
        )
        .is_err());
    }

    #[test]
    fn completed_pair_gates_refuse_a_funding_outpoint_spent_by_both_vaults() {
        // One vault's completed +10% CET at a claimed funding
        // outpoint, completed from its own oracle nonce.
        fn completed_cet(
            terms: &VaultTerms,
            nonce_byte: u8,
            outpoint: OutPoint,
            seeds: [u8; 2],
        ) -> (Transaction, TxOut) {
            let funding = funding_for(terms);
            let presigned = presign_all_cets(
                &secret(1),
                &secret(2),
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(nonce_byte)),
                terms,
                outpoint,
                &funding,
                200,
                [seeds[0]; 32],
                [seeds[1]; 32],
            )
            .expect("whole grid pre-signs");
            let revealed = crate::adaptor::oracle_attestation_secret(
                &secret(3),
                &secret(nonce_byte),
                terms,
                &presigned[120].payout,
            )
            .expect("attestation secret exists");
            let completed = complete_cet(
                &presigned[120],
                terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(nonce_byte)),
                outpoint,
                &funding,
                200,
                &revealed,
            )
            .expect("attested CET completes");
            (completed, funding)
        }
        fn completed_refund(
            terms: &VaultTerms,
            outpoint: OutPoint,
            seeds: [u8; 2],
        ) -> (Transaction, TxOut, u32) {
            let funding = funding_for(terms);
            let locktime = (terms.maturity + 86_400) as u32;
            let (tx, sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                terms,
                outpoint,
                &funding,
                locktime,
                100,
                100,
                [seeds[0]; 32],
                [seeds[1]; 32],
            )
            .expect("refund co-signing works");
            let done =
                complete_signed_refund(&tx, &sig, terms, outpoint, &funding, locktime, 100, 100)
                    .expect("verified refund completes");
            (done, funding, locktime)
        }

        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let usd_outpoint = funding_outpoint();
        // Same funding transaction, second vout: legitimate.
        let mut eur_outpoint = funding_outpoint();
        eur_outpoint.vout = 1;

        // The genuine settlement and refund pairs pass, either order.
        let (usd_cet, usd_funding) = completed_cet(&usd, 4, usd_outpoint, [0xa1, 0xa2]);
        let (eur_cet, eur_funding) = completed_cet(&eur, 5, eur_outpoint, [0xb1, 0xb2]);
        let usd_cet_plan = VaultCetPlan {
            terms: &usd,
            step: 120,
            funding_outpoint: usd_outpoint,
            funding_txout: &usd_funding,
            fee_sats: 200,
        };
        let eur_cet_plan = VaultCetPlan {
            terms: &eur,
            step: 120,
            funding_outpoint: eur_outpoint,
            funding_txout: &eur_funding,
            fee_sats: 200,
        };
        assert!(
            verify_completed_cet_pair(&usd_cet, &usd_cet_plan, &eur_cet, &eur_cet_plan).is_ok()
        );
        assert!(
            verify_completed_cet_pair(&eur_cet, &eur_cet_plan, &usd_cet, &usd_cet_plan).is_ok()
        );
        let (usd_refund, _, usd_locktime) = completed_refund(&usd, usd_outpoint, [0x33, 0x44]);
        let (eur_refund, _, eur_locktime) = completed_refund(&eur, eur_outpoint, [0x55, 0x66]);
        let usd_refund_plan = VaultRefundPlan {
            terms: &usd,
            funding_outpoint: usd_outpoint,
            funding_output: &usd_funding,
            refund_locktime: usd_locktime,
            user_fee_sats: 100,
            hp_fee_sats: 100,
        };
        let eur_refund_plan = VaultRefundPlan {
            terms: &eur,
            funding_outpoint: eur_outpoint,
            funding_output: &eur_funding,
            refund_locktime: eur_locktime,
            user_fee_sats: 100,
            hp_fee_sats: 100,
        };
        assert!(verify_completed_refund_pair(
            &usd_refund,
            &usd_refund_plan,
            &eur_refund,
            &eur_refund_plan
        )
        .is_ok());

        // One shared funding outpoint: each leg passes alone under
        // its own vault's funding value, the pair is refused.
        let (eur_cet_shared, _) = completed_cet(&eur, 5, usd_outpoint, [0xb1, 0xb2]);
        let eur_shared_plan = VaultCetPlan {
            funding_outpoint: usd_outpoint,
            ..eur_cet_plan
        };
        assert!(
            verify_completed_cet(&eur_cet_shared, &eur, 120, usd_outpoint, &eur_funding, 200)
                .is_ok()
        );
        let err =
            verify_completed_cet_pair(&usd_cet, &usd_cet_plan, &eur_cet_shared, &eur_shared_plan)
                .expect_err("shared funding outpoint must be refused");
        assert!(
            err.to_string().contains("spent by both legs"),
            "unexpected refusal: {err}"
        );
        let (eur_refund_shared, _, _) = completed_refund(&eur, usd_outpoint, [0x55, 0x66]);
        let eur_refund_shared_plan = VaultRefundPlan {
            funding_outpoint: usd_outpoint,
            ..eur_refund_plan
        };
        assert!(verify_completed_refund(
            &eur_refund_shared,
            &eur,
            usd_outpoint,
            &eur_funding,
            eur_locktime,
            100,
            100
        )
        .is_ok());
        assert!(verify_completed_refund_pair(
            &usd_refund,
            &usd_refund_plan,
            &eur_refund_shared,
            &eur_refund_shared_plan
        )
        .is_err());

        // A leg chained on its sibling's output: passes alone, the
        // pair refuses it.
        let chained_outpoint = OutPoint::new(usd_cet.compute_txid(), 0);
        let (eur_cet_chained, _) = completed_cet(&eur, 5, chained_outpoint, [0xb1, 0xb2]);
        let eur_chained_plan = VaultCetPlan {
            funding_outpoint: chained_outpoint,
            ..eur_cet_plan
        };
        assert!(verify_completed_cet(
            &eur_cet_chained,
            &eur,
            120,
            chained_outpoint,
            &eur_funding,
            200
        )
        .is_ok());
        let err =
            verify_completed_cet_pair(&usd_cet, &usd_cet_plan, &eur_cet_chained, &eur_chained_plan)
                .expect_err("chained leg must be refused");
        assert!(
            err.to_string().contains("output of its sibling"),
            "unexpected refusal: {err}"
        );

        // The same leg handed in twice is not a pair.
        assert!(
            verify_completed_cet_pair(&usd_cet, &usd_cet_plan, &usd_cet, &usd_cet_plan).is_err()
        );
        assert!(verify_completed_refund_pair(
            &usd_refund,
            &usd_refund_plan,
            &usd_refund,
            &usd_refund_plan
        )
        .is_err());
    }

    #[test]
    fn completed_cet_roll_pair_refuses_rolls_bound_to_the_wrong_cet() {
        // Premise: the completed-CET pair gate never sees the
        // rolls and the roll pair gate accepts any distinct CET
        // txids, so rolls naming each other's CET — each spending
        // the sibling vault's payout outputs, which pay the same
        // two scripts at different amounts — passed both pair
        // gates, as did a roll built for a different step or CET
        // fee than the CET that will confirm. The BIP 341 sighash
        // commits to prevout amounts, so every such roll fails at
        // consensus after settlement, leaving the pair unrolled.
        fn completed_cet(
            terms: &VaultTerms,
            nonce_byte: u8,
            outpoint: OutPoint,
            seeds: [u8; 2],
        ) -> (Transaction, TxOut) {
            let funding = funding_for(terms);
            let presigned = presign_all_cets(
                &secret(1),
                &secret(2),
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(nonce_byte)),
                terms,
                outpoint,
                &funding,
                200,
                [seeds[0]; 32],
                [seeds[1]; 32],
            )
            .expect("whole grid pre-signs");
            let revealed = crate::adaptor::oracle_attestation_secret(
                &secret(3),
                &secret(nonce_byte),
                terms,
                &presigned[120].payout,
            )
            .expect("attestation secret exists");
            let completed = complete_cet(
                &presigned[120],
                terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(nonce_byte)),
                outpoint,
                &funding,
                200,
                &revealed,
            )
            .expect("attested CET completes");
            (completed, funding)
        }

        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let created = usd.created_at + 604_800;
        let usd_outpoint = funding_outpoint();
        let mut eur_outpoint = funding_outpoint();
        eur_outpoint.vout = 1;
        let (usd_cet, usd_funding) = completed_cet(&usd, 4, usd_outpoint, [0xa1, 0xa2]);
        let (eur_cet, eur_funding) = completed_cet(&eur, 5, eur_outpoint, [0xb1, 0xb2]);
        let usd_cet_plan = VaultCetPlan {
            terms: &usd,
            step: 120,
            funding_outpoint: usd_outpoint,
            funding_txout: &usd_funding,
            fee_sats: 200,
        };
        let eur_cet_plan = VaultCetPlan {
            terms: &eur,
            step: 120,
            funding_outpoint: eur_outpoint,
            funding_txout: &eur_funding,
            fee_sats: 200,
        };
        // Step 120 is the +10% row: both rolls are the withdrawal
        // shape, each naming its own CET.
        let roll = |terms: &VaultTerms, step: u32, cet_txid: Txid, cet_fee: u64| {
            sign_roll_withdraw_tx(
                &secret(1),
                &secret(2),
                terms,
                step,
                cet_txid,
                cet_fee,
                created,
                200,
            )
            .expect("withdrawal roll signs")
            .0
        };
        let usd_roll = roll(&usd, 120, usd_cet.compute_txid(), 200);
        let eur_roll = roll(&eur, 120, eur_cet.compute_txid(), 200);
        let usd_roll_plan = VaultRollPlan {
            terms: &usd,
            step: 120,
            cet_txid: usd_cet.compute_txid(),
            cet_fee_sats: 200,
            topup: None,
            reopened_created_at: created,
            roll_fee_sats: 200,
        };
        let eur_roll_plan = VaultRollPlan {
            terms: &eur,
            step: 120,
            cet_txid: eur_cet.compute_txid(),
            cet_fee_sats: 200,
            topup: None,
            reopened_created_at: created,
            roll_fee_sats: 200,
        };
        let (reopened_usd, reopened_eur) = verify_completed_cet_roll_pair(
            &usd_cet,
            &usd_cet_plan,
            &usd_roll,
            &usd_roll_plan,
            &eur_cet,
            &eur_cet_plan,
            &eur_roll,
            &eur_roll_plan,
        )
        .expect("clean settlement+roll pair passes");
        assert_eq!(reopened_usd.collateral_sats, 101_010);
        assert_eq!(reopened_eur.collateral_sats, 109_090);
        verify_completed_cet_roll_pair(
            &eur_cet,
            &eur_cet_plan,
            &eur_roll,
            &eur_roll_plan,
            &usd_cet,
            &usd_cet_plan,
            &usd_roll,
            &usd_roll_plan,
        )
        .expect("clean settlement+roll pair passes in reverse order");

        // Swapped CET binding: each roll spends its sibling's CET
        // payouts. Both pair gates pass on their own (the
        // premise); the combined gate refuses.
        let usd_roll_swapped = roll(&usd, 120, eur_cet.compute_txid(), 200);
        let eur_roll_swapped = roll(&eur, 120, usd_cet.compute_txid(), 200);
        let usd_swapped_plan = VaultRollPlan {
            cet_txid: eur_cet.compute_txid(),
            ..usd_roll_plan
        };
        let eur_swapped_plan = VaultRollPlan {
            cet_txid: usd_cet.compute_txid(),
            ..eur_roll_plan
        };
        verify_completed_cet_pair(&usd_cet, &usd_cet_plan, &eur_cet, &eur_cet_plan)
            .expect("completed pair passes alone (the premise)");
        verify_signed_roll_pair(
            &usd_roll_swapped,
            &usd_swapped_plan,
            &eur_roll_swapped,
            &eur_swapped_plan,
        )
        .expect("swapped roll pair passes alone (the premise)");
        let err = verify_completed_cet_roll_pair(
            &usd_cet,
            &usd_cet_plan,
            &usd_roll_swapped,
            &usd_swapped_plan,
            &eur_cet,
            &eur_cet_plan,
            &eur_roll_swapped,
            &eur_swapped_plan,
        )
        .expect_err("swapped CET binding refused");
        assert!(
            err.to_string().contains("does not spend its completed CET"),
            "{err}"
        );

        // A roll built for a different step than the completed
        // CET, naming the right txid.
        let usd_roll_step = roll(&usd, 160, usd_cet.compute_txid(), 200);
        let usd_step_plan = VaultRollPlan {
            step: 160,
            ..usd_roll_plan
        };
        verify_signed_roll_pair(&usd_roll_step, &usd_step_plan, &eur_roll, &eur_roll_plan)
            .expect("wrong-step roll pair passes alone (the premise)");
        let err = verify_completed_cet_roll_pair(
            &usd_cet,
            &usd_cet_plan,
            &usd_roll_step,
            &usd_step_plan,
            &eur_cet,
            &eur_cet_plan,
            &eur_roll,
            &eur_roll_plan,
        )
        .expect_err("wrong-step roll refused");
        assert!(err.to_string().contains("grid step"), "{err}");

        // A roll assuming a different CET fee than the completed
        // CET took.
        let usd_roll_fee = roll(&usd, 120, usd_cet.compute_txid(), 201);
        let usd_fee_plan = VaultRollPlan {
            cet_fee_sats: 201,
            ..usd_roll_plan
        };
        let err = verify_completed_cet_roll_pair(
            &usd_cet,
            &usd_cet_plan,
            &usd_roll_fee,
            &usd_fee_plan,
            &eur_cet,
            &eur_cet_plan,
            &eur_roll,
            &eur_roll_plan,
        )
        .expect_err("wrong-fee roll refused");
        assert!(err.to_string().contains("CET fee"), "{err}");
    }

    #[test]
    fn signed_roll_setup_pair_refuses_reopened_exits_bound_to_the_wrong_roll() {
        // Premise: a roll is the reopened vault's funding
        // transaction, but the roll pair gate never saw the
        // reopened setups and the setup pair gate accepted any
        // distinct outpoints, so reopened grids pre-signed
        // against each other's roll output passed every gate.
        // Both reopened vaults share one aggregate key — only
        // the amount differs (202,020 vs 218,180 sats) — and the
        // BIP 341 sighash commits to the prevout amount, so
        // every reopened CET and refund would fail at consensus
        // with the rolled collateral locked and no protocol
        // exit. The combined gate binds each reopened setup to
        // output 0 of its own leg's roll, against the reopened
        // terms the roll re-derives.
        fn build_setup(
            terms: &VaultTerms,
            nonce_byte: u8,
            outpoint: OutPoint,
            seed_byte: u8,
        ) -> PresignedSetup {
            let funding = funding_for(terms);
            let oracle_pk = pubkey_of(&secret(3));
            let oracle_nonce_pk = pubkey_of(&secret(nonce_byte));
            let presigned = presign_all_cets(
                &secret(1),
                &secret(2),
                &oracle_pk,
                &oracle_nonce_pk,
                terms,
                outpoint,
                &funding,
                200,
                [seed_byte; 32],
                [seed_byte.wrapping_add(1); 32],
            )
            .expect("reopened grid pre-signs");
            let (refund, refund_sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                terms,
                outpoint,
                &funding,
                1_701_296_000,
                100,
                100,
                [seed_byte.wrapping_add(2); 32],
                [seed_byte.wrapping_add(3); 32],
            )
            .expect("reopened refund co-signs");
            PresignedSetup {
                presigned,
                refund,
                refund_sig,
                oracle_pk,
                oracle_nonce_pk,
                funding_outpoint: outpoint,
                fee_sats: 200,
                refund_locktime: 1_701_296_000,
                user_fee_sats: 100,
                hp_fee_sats: 100,
            }
        }

        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let created = usd.created_at + 604_800;
        // Step 120 is the +10% row: both rolls are the
        // withdrawal shape, naming distinct CET txids.
        let usd_cet_txid = Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xc1; 32]));
        let eur_cet_txid = Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xc2; 32]));
        let roll = |terms: &VaultTerms, cet_txid: Txid| {
            sign_roll_withdraw_tx(
                &secret(1),
                &secret(2),
                terms,
                120,
                cet_txid,
                200,
                created,
                200,
            )
            .expect("withdrawal roll signs")
        };
        let (usd_roll, reopened_usd) = roll(&usd, usd_cet_txid);
        let (eur_roll, reopened_eur) = roll(&eur, eur_cet_txid);
        assert_eq!(reopened_usd.collateral_sats, 101_010);
        assert_eq!(reopened_eur.collateral_sats, 109_090);
        let usd_plan = VaultRollPlan {
            terms: &usd,
            step: 120,
            cet_txid: usd_cet_txid,
            cet_fee_sats: 200,
            topup: None,
            reopened_created_at: created,
            roll_fee_sats: 200,
        };
        let eur_plan = VaultRollPlan {
            terms: &eur,
            step: 120,
            cet_txid: eur_cet_txid,
            cet_fee_sats: 200,
            topup: None,
            reopened_created_at: created,
            roll_fee_sats: 200,
        };
        let usd_outpoint = OutPoint::new(usd_roll.compute_txid(), 0);
        let eur_outpoint = OutPoint::new(eur_roll.compute_txid(), 0);

        // Clean pair: each reopened setup bound to output 0 of
        // its own leg's roll passes, in either order.
        let usd_setup = build_setup(&reopened_usd, 4, usd_outpoint, 0xa5);
        let eur_setup = build_setup(&reopened_eur, 5, eur_outpoint, 0xb5);
        let (got_usd, got_eur) = verify_signed_roll_setup_pair(
            &usd_roll, &usd_plan, &usd_setup, &eur_roll, &eur_plan, &eur_setup,
        )
        .expect("clean roll+reopened-setup pair verifies");
        assert_eq!(got_usd.vault_id, reopened_usd.vault_id);
        assert_eq!(got_eur.vault_id, reopened_eur.vault_id);
        verify_signed_roll_setup_pair(
            &eur_roll, &eur_plan, &eur_setup, &usd_roll, &usd_plan, &usd_setup,
        )
        .expect("clean roll+reopened-setup pair verifies in reverse order");

        // Swapped binding: each reopened grid pre-signed
        // against the other leg's roll output. Premise: the
        // roll pair gate and the setup pair gate each pass on
        // their own — only the combined gate sees it.
        let usd_setup_swapped = build_setup(&reopened_usd, 4, eur_outpoint, 0xa9);
        let eur_setup_swapped = build_setup(&reopened_eur, 5, usd_outpoint, 0xb9);
        verify_signed_roll_pair(&usd_roll, &usd_plan, &eur_roll, &eur_plan)
            .expect("roll pair alone passes (the premise)");
        verify_presigned_setup_pair(
            &reopened_usd,
            &usd_setup_swapped,
            &reopened_eur,
            &eur_setup_swapped,
        )
        .expect("reopened setup pair alone passes (the premise)");
        let err = verify_signed_roll_setup_pair(
            &usd_roll,
            &usd_plan,
            &usd_setup_swapped,
            &eur_roll,
            &eur_plan,
            &eur_setup_swapped,
        )
        .expect_err("swapped reopened binding refused");
        assert!(err.to_string().contains("does not spend"), "{err}");

        // Right roll, wrong output: output 1 is the HP
        // withdrawal, not the reopened vault.
        let eur_setup_withdrawal =
            build_setup(&reopened_eur, 5, OutPoint::new(eur_outpoint.txid, 1), 0xbd);
        assert!(verify_signed_roll_setup_pair(
            &usd_roll,
            &usd_plan,
            &usd_setup,
            &eur_roll,
            &eur_plan,
            &eur_setup_withdrawal,
        )
        .is_err());
    }

    #[test]
    fn signed_roll_setup_pair_fresh_refuses_oracle_nonce_reused_across_generations() {
        // Premise: the setup pair gate compares only the two
        // reopened legs, so a reopened vault re-announcing the
        // settled generation's oracle nonce passed every gate.
        // Settling it would reveal a second attestation secret
        // under one nonce (the outcome message binds a different
        // vault id, so the challenges differ) and recover the
        // oracle key. The fresh gate takes every earlier
        // generation's nonce points and refuses any repeat.
        fn build_setup(
            terms: &VaultTerms,
            nonce_byte: u8,
            outpoint: OutPoint,
            seed_byte: u8,
        ) -> PresignedSetup {
            let funding = funding_for(terms);
            let oracle_pk = pubkey_of(&secret(3));
            let oracle_nonce_pk = pubkey_of(&secret(nonce_byte));
            let presigned = presign_all_cets(
                &secret(1),
                &secret(2),
                &oracle_pk,
                &oracle_nonce_pk,
                terms,
                outpoint,
                &funding,
                200,
                [seed_byte; 32],
                [seed_byte.wrapping_add(1); 32],
            )
            .expect("reopened grid pre-signs");
            let (refund, refund_sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                terms,
                outpoint,
                &funding,
                1_701_296_000,
                100,
                100,
                [seed_byte.wrapping_add(2); 32],
                [seed_byte.wrapping_add(3); 32],
            )
            .expect("reopened refund co-signs");
            PresignedSetup {
                presigned,
                refund,
                refund_sig,
                oracle_pk,
                oracle_nonce_pk,
                funding_outpoint: outpoint,
                fee_sats: 200,
                refund_locktime: 1_701_296_000,
                user_fee_sats: 100,
                hp_fee_sats: 100,
            }
        }

        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let created = usd.created_at + 604_800;
        let usd_cet_txid = Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xc1; 32]));
        let eur_cet_txid = Txid::from_raw_hash(sha256d::Hash::from_byte_array([0xc2; 32]));
        let roll = |terms: &VaultTerms, cet_txid: Txid| {
            sign_roll_withdraw_tx(
                &secret(1),
                &secret(2),
                terms,
                120,
                cet_txid,
                200,
                created,
                200,
            )
            .expect("withdrawal roll signs")
        };
        let (usd_roll, reopened_usd) = roll(&usd, usd_cet_txid);
        let (eur_roll, reopened_eur) = roll(&eur, eur_cet_txid);
        let usd_plan = VaultRollPlan {
            terms: &usd,
            step: 120,
            cet_txid: usd_cet_txid,
            cet_fee_sats: 200,
            topup: None,
            reopened_created_at: created,
            roll_fee_sats: 200,
        };
        let eur_plan = VaultRollPlan {
            terms: &eur,
            step: 120,
            cet_txid: eur_cet_txid,
            cet_fee_sats: 200,
            topup: None,
            reopened_created_at: created,
            roll_fee_sats: 200,
        };
        let usd_setup = build_setup(
            &reopened_usd,
            4,
            OutPoint::new(usd_roll.compute_txid(), 0),
            0xa5,
        );
        let eur_setup = build_setup(
            &reopened_eur,
            5,
            OutPoint::new(eur_roll.compute_txid(), 0),
            0xb5,
        );

        // Premise: without the prior-generation list, the pair
        // verifies even though nonce points 4 and 5 are exactly
        // what the settled generation announced.
        verify_signed_roll_setup_pair(
            &usd_roll, &usd_plan, &usd_setup, &eur_roll, &eur_plan, &eur_setup,
        )
        .expect("roll+setup pair alone passes (the premise)");

        // Fresh prior points (an earlier generation that used
        // other nonces) pass, in either leg order.
        let prior_fresh = [pubkey_of(&secret(6)), pubkey_of(&secret(7))];
        verify_signed_roll_setup_pair_fresh(
            &usd_roll,
            &usd_plan,
            &usd_setup,
            &eur_roll,
            &eur_plan,
            &eur_setup,
            &prior_fresh,
        )
        .expect("fresh oracle nonces verify");
        verify_signed_roll_setup_pair_fresh(
            &eur_roll,
            &eur_plan,
            &eur_setup,
            &usd_roll,
            &usd_plan,
            &usd_setup,
            &[],
        )
        .expect("no prior generation verifies");

        // Either leg re-announcing a prior point is refused and
        // named, whichever leg carries the repeat.
        for prior in [
            [pubkey_of(&secret(4))].as_slice(),
            [pubkey_of(&secret(6)), pubkey_of(&secret(5))].as_slice(),
        ] {
            let err = verify_signed_roll_setup_pair_fresh(
                &usd_roll, &usd_plan, &usd_setup, &eur_roll, &eur_plan, &eur_setup, prior,
            )
            .expect_err("reused oracle nonce refused");
            assert!(err.to_string().contains("re-announces"), "{err}");
        }
    }

    #[test]
    fn presigned_setup_pair_refuses_shared_oracle_nonce_and_outpoint() {
        // Each leg below verifies alone (encode_presigned_setup runs
        // the single-vault gates); the pair gate is what refuses the
        // sharings that are fatal only together. Secrets 3/4/5/7 all
        // have even-y public keys, as the announcement guard needs.
        fn build_setup(
            terms: &VaultTerms,
            oracle_byte: u8,
            nonce_byte: u8,
            outpoint: OutPoint,
            seed_byte: u8,
        ) -> PresignedSetup {
            let funding = funding_for(terms);
            let oracle_pk = pubkey_of(&secret(oracle_byte));
            let oracle_nonce_pk = pubkey_of(&secret(nonce_byte));
            let presigned = presign_all_cets(
                &secret(1),
                &secret(2),
                &oracle_pk,
                &oracle_nonce_pk,
                terms,
                outpoint,
                &funding,
                200,
                [seed_byte; 32],
                [seed_byte.wrapping_add(1); 32],
            )
            .expect("grid pre-signs");
            let (refund, refund_sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                terms,
                outpoint,
                &funding,
                1_700_691_200,
                100,
                100,
                [seed_byte.wrapping_add(2); 32],
                [seed_byte.wrapping_add(3); 32],
            )
            .expect("refund co-signs");
            // The leg alone passes the single-vault gates.
            encode_presigned_setup(
                terms,
                &oracle_pk,
                &oracle_nonce_pk,
                outpoint,
                200,
                1_700_691_200,
                100,
                100,
                &presigned,
                &refund_sig,
            )
            .expect("leg verifies alone");
            PresignedSetup {
                presigned,
                refund,
                refund_sig,
                oracle_pk,
                oracle_nonce_pk,
                funding_outpoint: outpoint,
                fee_sats: 200,
                refund_locktime: 1_700_691_200,
                user_fee_sats: 100,
                hp_fee_sats: 100,
            }
        }

        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let usd_outpoint = funding_outpoint();
        // Same funding transaction, second output: one batched
        // transaction funding both vaults is legitimate.
        let eur_outpoint = OutPoint::new(usd_outpoint.txid, 1);
        let usd_setup = build_setup(&usd, 3, 4, usd_outpoint, 0xc1);
        let eur_setup = build_setup(&eur, 3, 5, eur_outpoint, 0xd1);
        verify_presigned_setup_pair(&usd, &usd_setup, &eur, &eur_setup).expect("clean pair passes");

        // One oracle nonce announced for both vaults: settling both
        // reveals s_1 and s_2 under one k and recovers the oracle
        // key (the outcome message binds the vault id, so the
        // challenges differ).
        let eur_shared_nonce = build_setup(&eur, 3, 4, eur_outpoint, 0xd5);
        let err = verify_presigned_setup_pair(&usd, &usd_setup, &eur, &eur_shared_nonce)
            .expect_err("shared oracle nonce refused");
        assert!(err.to_string().contains("oracle nonce"), "{err}");

        // Both grids spending one funding output.
        let eur_shared_outpoint = build_setup(&eur, 3, 5, usd_outpoint, 0xd9);
        let err = verify_presigned_setup_pair(&usd, &usd_setup, &eur, &eur_shared_outpoint)
            .expect_err("shared funding outpoint refused");
        assert!(err.to_string().contains("funding outpoint"), "{err}");

        // A second, unpinned oracle key in one leg.
        let eur_other_oracle = build_setup(&eur, 7, 5, eur_outpoint, 0xdd);
        let err = verify_presigned_setup_pair(&usd, &usd_setup, &eur, &eur_other_oracle)
            .expect_err("different oracle refused");
        assert!(err.to_string().contains("different oracle"), "{err}");

        // The same vault handed in twice.
        let err = verify_presigned_setup_pair(&usd, &usd_setup, &usd, &usd_setup)
            .expect_err("same vault twice refused");
        assert!(err.to_string().contains("same vault"), "{err}");

        // A leg hand-edited after decoding is re-verified, not
        // trusted because it once passed.
        let mut eur_tampered = eur_setup.clone();
        eur_tampered.presigned[120].fee_sats += 1;
        assert!(verify_presigned_setup_pair(&usd, &usd_setup, &eur, &eur_tampered).is_err());
    }

    #[test]
    fn funding_setup_pair_gates_refuse_exits_bound_to_the_wrong_funding_output() {
        // Premise (reproduced 2026-12-14): the funding pair gate
        // never saw the setups and the setup pair gate accepted
        // any distinct outpoints, so a SATUSD grid pre-signed
        // against the SATEUR funding output (and vice versa)
        // passed every gate. Both vaults share one aggregate key,
        // so the swapped output carries the right script — only
        // the amount differs (222,222 vs 240,000 sats) — and the
        // BIP 341 sighash commits to the prevout amount, so every
        // CET and the refund would fail at consensus with the
        // collateral locked and no protocol exit. The combined
        // gates bind each setup to output 0 of its own leg's
        // funding transaction.
        fn build_setup(
            terms: &VaultTerms,
            nonce_byte: u8,
            outpoint: OutPoint,
            seed_byte: u8,
        ) -> PresignedSetup {
            let funding = funding_for(terms);
            let oracle_pk = pubkey_of(&secret(3));
            let oracle_nonce_pk = pubkey_of(&secret(nonce_byte));
            let presigned = presign_all_cets(
                &secret(1),
                &secret(2),
                &oracle_pk,
                &oracle_nonce_pk,
                terms,
                outpoint,
                &funding,
                200,
                [seed_byte; 32],
                [seed_byte.wrapping_add(1); 32],
            )
            .expect("grid pre-signs");
            let (refund, refund_sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                terms,
                outpoint,
                &funding,
                1_700_691_200,
                100,
                100,
                [seed_byte.wrapping_add(2); 32],
                [seed_byte.wrapping_add(3); 32],
            )
            .expect("refund co-signs");
            PresignedSetup {
                presigned,
                refund,
                refund_sig,
                oracle_pk,
                oracle_nonce_pk,
                funding_outpoint: outpoint,
                fee_sats: 200,
                refund_locktime: 1_700_691_200,
                user_fee_sats: 100,
                hp_fee_sats: 100,
            }
        }

        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let (user_sk, hp_sk) = (secret(11), secret(12));
        let user_change = change_script(0x33);
        let hp_change = change_script(0x44);
        let usd_user = owned_p2wpkh_input(&user_sk, 0x71, 200_000);
        let usd_hp = owned_p2tr_input(&hp_sk, 0x72, usd.collateral_sats + 20_500);
        let eur_user = owned_p2wpkh_input(&user_sk, 0x73, 200_000);
        let eur_hp = owned_p2tr_input(&hp_sk, 0x74, eur.collateral_sats + 20_500);
        let usd_plan = VaultFundingPlan {
            terms: &usd,
            internal: &internal,
            user_inputs: std::slice::from_ref(&usd_user),
            hp_inputs: std::slice::from_ref(&usd_hp),
            user_change_script: &user_change,
            hp_change_script: &hp_change,
            user_fee_sats: 500,
            hp_fee_sats: 500,
        };
        let eur_plan = VaultFundingPlan {
            terms: &eur,
            internal: &internal,
            user_inputs: std::slice::from_ref(&eur_user),
            hp_inputs: std::slice::from_ref(&eur_hp),
            user_change_script: &user_change,
            hp_change_script: &hp_change,
            user_fee_sats: 500,
            hp_fee_sats: 500,
        };
        let build = |plan: &VaultFundingPlan| {
            funding_psbt(
                plan.terms,
                plan.internal,
                plan.user_inputs,
                plan.hp_inputs,
                plan.user_change_script,
                plan.hp_change_script,
                plan.user_fee_sats,
                plan.hp_fee_sats,
            )
            .expect("funding PSBT builds")
        };
        let usd_psbt = build(&usd_plan);
        let eur_psbt = build(&eur_plan);
        let usd_outpoint = OutPoint::new(usd_psbt.unsigned_tx.compute_txid(), 0);
        let eur_outpoint = OutPoint::new(eur_psbt.unsigned_tx.compute_txid(), 0);
        assert_ne!(usd_outpoint, eur_outpoint);

        // Clean pair: each setup bound to its own funding output
        // passes both combined gates, PSBT and finalized.
        let usd_setup = build_setup(&usd, 4, usd_outpoint, 0xe1);
        let eur_setup = build_setup(&eur, 5, eur_outpoint, 0xf1);
        verify_funding_psbt_setup_pair(
            &usd_psbt, &usd_plan, &usd_setup, &eur_psbt, &eur_plan, &eur_setup,
        )
        .expect("clean funding+setup pair verifies");
        let mut usd_tx = usd_psbt.unsigned_tx.clone();
        sign_final_funding(&mut usd_tx, &usd_user, &usd_hp, &user_sk, &hp_sk);
        let mut eur_tx = eur_psbt.unsigned_tx.clone();
        sign_final_funding(&mut eur_tx, &eur_user, &eur_hp, &user_sk, &hp_sk);
        verify_final_funding_setup_pair(
            &usd_tx, &usd_plan, &usd_setup, &eur_tx, &eur_plan, &eur_setup,
        )
        .expect("clean finalized funding+setup pair verifies");

        // Swapped binding: each grid pre-signed against the other
        // vault's funding output. Premise: the funding pair gate
        // and the setup pair gate each pass on their own — only
        // the combined gates see the cross-wiring.
        let usd_setup_swapped = build_setup(&usd, 4, eur_outpoint, 0xe5);
        let eur_setup_swapped = build_setup(&eur, 5, usd_outpoint, 0xf5);
        verify_funding_psbt_pair(&usd_psbt, &usd_plan, &eur_psbt, &eur_plan)
            .expect("funding pair alone passes");
        verify_presigned_setup_pair(&usd, &usd_setup_swapped, &eur, &eur_setup_swapped)
            .expect("setup pair alone passes");
        let err = verify_funding_psbt_setup_pair(
            &usd_psbt,
            &usd_plan,
            &usd_setup_swapped,
            &eur_psbt,
            &eur_plan,
            &eur_setup_swapped,
        )
        .expect_err("swapped funding binding refused before signing");
        assert!(err.to_string().contains("does not spend"), "{err}");
        let err = verify_final_funding_setup_pair(
            &usd_tx,
            &usd_plan,
            &usd_setup_swapped,
            &eur_tx,
            &eur_plan,
            &eur_setup_swapped,
        )
        .expect_err("swapped funding binding refused before broadcast");
        assert!(err.to_string().contains("does not spend"), "{err}");

        // Right transaction, wrong output: output 1 is the user's
        // change, not the vault.
        let eur_setup_change = build_setup(&eur, 5, OutPoint::new(eur_outpoint.txid, 1), 0xf9);
        assert!(verify_funding_psbt_setup_pair(
            &usd_psbt,
            &usd_plan,
            &usd_setup,
            &eur_psbt,
            &eur_plan,
            &eur_setup_change,
        )
        .is_err());
    }

    #[test]
    fn funding_setup_pair_fresh_refuses_oracle_nonce_reused_across_generations() {
        // Premise (reproduced 2026-12-14): oracle-nonce freshness
        // was gated only on the WP6 roll path, so a brand-new pair
        // opened after the previous one settled without rolling,
        // re-announcing the settled vault's oracle nonce, passed
        // the setup pair gate and both funding+setup pair gates.
        // Settling the new vault under that nonce would reveal a
        // second attestation secret under one nonce (the outcome
        // message binds a different vault id) and recover the
        // oracle key; the WP3 registry refusing the second reveal
        // would instead strand the vault on its refund timelock.
        // The fresh gates refuse the reused announcement at the
        // setup, PSBT, and pre-broadcast stages.
        fn build_setup(
            terms: &VaultTerms,
            nonce_byte: u8,
            outpoint: OutPoint,
            seed_byte: u8,
        ) -> PresignedSetup {
            let funding = funding_for(terms);
            let oracle_pk = pubkey_of(&secret(3));
            let oracle_nonce_pk = pubkey_of(&secret(nonce_byte));
            let presigned = presign_all_cets(
                &secret(1),
                &secret(2),
                &oracle_pk,
                &oracle_nonce_pk,
                terms,
                outpoint,
                &funding,
                200,
                [seed_byte; 32],
                [seed_byte.wrapping_add(1); 32],
            )
            .expect("grid pre-signs");
            let (refund, refund_sig) = sign_refund_tx(
                &secret(1),
                &secret(2),
                terms,
                outpoint,
                &funding,
                1_700_691_200,
                100,
                100,
                [seed_byte.wrapping_add(2); 32],
                [seed_byte.wrapping_add(3); 32],
            )
            .expect("refund co-signs");
            PresignedSetup {
                presigned,
                refund,
                refund_sig,
                oracle_pk,
                oracle_nonce_pk,
                funding_outpoint: outpoint,
                fee_sats: 200,
                refund_locktime: 1_700_691_200,
                user_fee_sats: 100,
                hp_fee_sats: 100,
            }
        }

        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let (user_sk, hp_sk) = (secret(11), secret(12));
        let user_change = change_script(0x33);
        let hp_change = change_script(0x44);
        let usd_user = owned_p2wpkh_input(&user_sk, 0x71, 200_000);
        let usd_hp = owned_p2tr_input(&hp_sk, 0x72, usd.collateral_sats + 20_500);
        let eur_user = owned_p2wpkh_input(&user_sk, 0x73, 200_000);
        let eur_hp = owned_p2tr_input(&hp_sk, 0x74, eur.collateral_sats + 20_500);
        let usd_plan = VaultFundingPlan {
            terms: &usd,
            internal: &internal,
            user_inputs: std::slice::from_ref(&usd_user),
            hp_inputs: std::slice::from_ref(&usd_hp),
            user_change_script: &user_change,
            hp_change_script: &hp_change,
            user_fee_sats: 500,
            hp_fee_sats: 500,
        };
        let eur_plan = VaultFundingPlan {
            terms: &eur,
            internal: &internal,
            user_inputs: std::slice::from_ref(&eur_user),
            hp_inputs: std::slice::from_ref(&eur_hp),
            user_change_script: &user_change,
            hp_change_script: &hp_change,
            user_fee_sats: 500,
            hp_fee_sats: 500,
        };
        let build = |plan: &VaultFundingPlan| {
            funding_psbt(
                plan.terms,
                plan.internal,
                plan.user_inputs,
                plan.hp_inputs,
                plan.user_change_script,
                plan.hp_change_script,
                plan.user_fee_sats,
                plan.hp_fee_sats,
            )
            .expect("funding PSBT builds")
        };
        let usd_psbt = build(&usd_plan);
        let eur_psbt = build(&eur_plan);
        let usd_outpoint = OutPoint::new(usd_psbt.unsigned_tx.compute_txid(), 0);
        let eur_outpoint = OutPoint::new(eur_psbt.unsigned_tx.compute_txid(), 0);
        // The new pair: SATUSD announces nonce secret 4, SATEUR
        // nonce secret 5.
        let usd_setup = build_setup(&usd, 4, usd_outpoint, 0xe1);
        let eur_setup = build_setup(&eur, 5, eur_outpoint, 0xf1);
        let mut usd_tx = usd_psbt.unsigned_tx.clone();
        sign_final_funding(&mut usd_tx, &usd_user, &usd_hp, &user_sk, &hp_sk);
        let mut eur_tx = eur_psbt.unsigned_tx.clone();
        sign_final_funding(&mut eur_tx, &eur_user, &eur_hp, &user_sk, &hp_sk);

        // Premise: without a prior-generation registry, every
        // existing gate passes this pair — nothing asked whether
        // either announcement was already used.
        verify_presigned_setup_pair(&usd, &usd_setup, &eur, &eur_setup)
            .expect("setup pair alone passes");
        verify_funding_psbt_setup_pair(
            &usd_psbt, &usd_plan, &usd_setup, &eur_psbt, &eur_plan, &eur_setup,
        )
        .expect("funding PSBT+setup pair alone passes");
        verify_final_funding_setup_pair(
            &usd_tx, &usd_plan, &usd_setup, &eur_tx, &eur_plan, &eur_setup,
        )
        .expect("final funding+setup pair alone passes");

        // Fresh announcements (earlier generations used other
        // nonces) pass all three fresh gates.
        let prior_fresh = [pubkey_of(&secret(6)), pubkey_of(&secret(7))];
        verify_presigned_setup_pair_fresh(&usd, &usd_setup, &eur, &eur_setup, &prior_fresh)
            .expect("fresh oracle nonces verify at setup");
        verify_funding_psbt_setup_pair_fresh(
            &usd_psbt,
            &usd_plan,
            &usd_setup,
            &eur_psbt,
            &eur_plan,
            &eur_setup,
            &prior_fresh,
        )
        .expect("fresh oracle nonces verify at PSBT");
        verify_final_funding_setup_pair_fresh(
            &usd_tx,
            &usd_plan,
            &usd_setup,
            &eur_tx,
            &eur_plan,
            &eur_setup,
            &prior_fresh,
        )
        .expect("fresh oracle nonces verify before broadcast");

        // The settled generation already used the SATEUR leg's
        // nonce (secret 5): every fresh gate refuses, naming the
        // second leg, before funding.
        let prior_reused_eur = [pubkey_of(&secret(5))];
        let err = verify_presigned_setup_pair_fresh(
            &usd,
            &usd_setup,
            &eur,
            &eur_setup,
            &prior_reused_eur,
        )
        .expect_err("reused oracle nonce refused at setup");
        assert!(err.to_string().contains("second setup"), "{err}");
        assert!(err.to_string().contains("recover the oracle key"), "{err}");
        let err = verify_funding_psbt_setup_pair_fresh(
            &usd_psbt,
            &usd_plan,
            &usd_setup,
            &eur_psbt,
            &eur_plan,
            &eur_setup,
            &prior_reused_eur,
        )
        .expect_err("reused oracle nonce refused at PSBT");
        assert!(err.to_string().contains("second setup"), "{err}");
        let err = verify_final_funding_setup_pair_fresh(
            &usd_tx,
            &usd_plan,
            &usd_setup,
            &eur_tx,
            &eur_plan,
            &eur_setup,
            &prior_reused_eur,
        )
        .expect_err("reused oracle nonce refused before broadcast");
        assert!(err.to_string().contains("second setup"), "{err}");

        // Same for the SATUSD leg's nonce (secret 4).
        let prior_reused_usd = [pubkey_of(&secret(4))];
        let err = verify_presigned_setup_pair_fresh(
            &usd,
            &usd_setup,
            &eur,
            &eur_setup,
            &prior_reused_usd,
        )
        .expect_err("reused oracle nonce refused on first leg");
        assert!(err.to_string().contains("first setup"), "{err}");
    }

    #[test]
    fn pubnonce_pair_gate_refuses_a_nonce_shared_across_vaults() {
        // Premise (reproduced 2026-12-13): the HP's SATUSD
        // round-1 nonce set, handed verbatim to the user's
        // SATEUR session as the counterparty message, was
        // partial-signed without any refusal — every nonce check
        // stopped at one vault. Had the HP signed both legs
        // under those secret nonces, two partials under one
        // secret nonce would solve for the HP secret key. The
        // pair gate now judges all four round-1 sets together,
        // before either session signs.
        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let nonces_for = |terms: &VaultTerms, party: RollParty, seed: u8| {
            let (sk, outpoint) = match party {
                RollParty::User => (secret(1), funding_outpoint()),
                RollParty::Hp => (secret(2), OutPoint::new(funding_outpoint().txid, 1)),
            };
            begin_vault_signing(
                party,
                &sk,
                terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                outpoint,
                &funding_for(terms),
                200,
                1_700_691_200,
                100,
                100,
                [seed; 32],
            )
            .expect("session begins")
            .1
        };
        let usd_user = nonces_for(&usd, RollParty::User, 0x91);
        let usd_hp = nonces_for(&usd, RollParty::Hp, 0x92);
        let eur_user = nonces_for(&eur, RollParty::User, 0x93);
        let eur_hp = nonces_for(&eur, RollParty::Hp, 0x94);
        verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &eur, &eur_user, &eur_hp)
            .expect("clean pair passes");

        // The reproduced attack: the HP's SATUSD set replayed as
        // its SATEUR round-1 message.
        let err = verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &eur, &eur_user, &usd_hp)
            .expect_err("HP nonce set shared across vaults refused");
        assert!(err.to_string().contains("leaks"), "{err}");

        // One nonce copied across vaults and parties (user SATUSD
        // step 0 appearing as HP SATEUR refund).
        let mut eur_hp_copied = eur_hp.clone();
        eur_hp_copied.refund = usd_user.cet[0];
        let err = verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &eur, &eur_user, &eur_hp_copied)
            .expect_err("single copied nonce refused");
        assert!(err.to_string().contains("second vault HP refund"), "{err}");

        // The two parties sharing a nonce inside one vault is
        // refused here too, before signing, not only at
        // aggregation.
        let err = verify_pubnonce_pair(&usd, &usd_user, &usd_user, &eur, &eur_user, &eur_hp)
            .expect_err("parties sharing a nonce set refused");
        assert!(err.to_string().contains("leaks"), "{err}");

        // The same vault handed in twice, and a malformed set
        // (truncated grid) in any leg.
        let err = verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &usd, &eur_user, &eur_hp)
            .expect_err("same vault twice refused");
        assert!(err.to_string().contains("same vault"), "{err}");
        let mut eur_user_short = eur_user.clone();
        eur_user_short.cet.pop();
        assert!(
            verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &eur, &eur_user_short, &eur_hp).is_err()
        );
    }

    #[test]
    fn pubnonce_pair_fresh_refuses_a_nonce_reused_across_generations() {
        // Premise: the pubnonce pair gate compares only the four
        // sets of one generation, so the settled generation's
        // round-1 message replayed into the reopened setup (a
        // restored backup, a reused seed, the counterparty
        // handing back the old set) passed every gate. The
        // reopened CETs bind a different vault id and sighashes,
        // so the second partial under one secret MuSig2 nonce
        // solves for that party's secret key. The fresh gate
        // takes every earlier generation's round-1 nonces and
        // refuses any repeat, before either reopened session
        // signs.
        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let nonces_for = |terms: &VaultTerms, party: RollParty, seed: u8| {
            let (sk, outpoint) = match party {
                RollParty::User => (secret(1), funding_outpoint()),
                RollParty::Hp => (secret(2), OutPoint::new(funding_outpoint().txid, 1)),
            };
            begin_vault_signing(
                party,
                &sk,
                terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                outpoint,
                &funding_for(terms),
                200,
                (terms.maturity + 86_400) as u32,
                100,
                100,
                [seed; 32],
            )
            .expect("session begins")
            .1
        };
        // Settled generation: all four sets become the registry.
        let gen1 = [
            nonces_for(&usd, RollParty::User, 0xb1),
            nonces_for(&usd, RollParty::Hp, 0xb2),
            nonces_for(&eur, RollParty::User, 0xb3),
            nonces_for(&eur, RollParty::Hp, 0xb4),
        ];
        let prior: Vec<[u8; 66]> = gen1
            .iter()
            .flat_map(|set| set.cet.iter().copied().chain([set.refund]))
            .collect();
        assert_eq!(prior.len(), 4 * 304);

        // Reopened generation, one week later, fresh seeds.
        let reopened = |terms: &VaultTerms| {
            VaultTerms::new(
                terms.user_pubkey,
                terms.hp_pubkey,
                terms.currency,
                terms.p0_cents,
                terms.mint_cents,
                terms.created_at + 604_800,
            )
            .expect("reopened terms")
        };
        let usd2 = reopened(&usd);
        let eur2 = reopened(&eur);
        let usd2_user = nonces_for(&usd2, RollParty::User, 0xc1);
        let usd2_hp = nonces_for(&usd2, RollParty::Hp, 0xc2);
        let eur2_user = nonces_for(&eur2, RollParty::User, 0xc3);
        let eur2_hp = nonces_for(&eur2, RollParty::Hp, 0xc4);
        verify_pubnonce_pair_fresh(
            &usd2, &usd2_user, &usd2_hp, &eur2, &eur2_user, &eur2_hp, &prior,
        )
        .expect("fresh reopened pair passes");
        verify_pubnonce_pair_fresh(
            &usd2,
            &usd2_user,
            &usd2_hp,
            &eur2,
            &eur2_user,
            &eur2_hp,
            &[],
        )
        .expect("no prior generation passes");

        // The reproduced replay: the user's settled SATUSD set
        // handed in again for the reopened SATUSD. Within the
        // reopened generation every set is still distinct, so
        // the pair gate alone passes it.
        verify_pubnonce_pair(&usd2, &gen1[0], &usd2_hp, &eur2, &eur2_user, &eur2_hp)
            .expect("premise: pair gate alone passes the replayed set");
        let err = verify_pubnonce_pair_fresh(
            &usd2, &gen1[0], &usd2_hp, &eur2, &eur2_user, &eur2_hp, &prior,
        )
        .expect_err("replayed round-1 set refused");
        assert!(err.to_string().contains("earlier generation"), "{err}");
        assert!(err.to_string().contains("first vault user"), "{err}");

        // One nonce repeated is enough, whoever used it before:
        // the user's settled step-0 nonce as the HP's reopened
        // SATEUR refund nonce.
        let mut eur2_hp_copied = eur2_hp.clone();
        eur2_hp_copied.refund = gen1[0].cet[0];
        let err = verify_pubnonce_pair_fresh(
            &usd2,
            &usd2_user,
            &usd2_hp,
            &eur2,
            &eur2_user,
            &eur2_hp_copied,
            &prior,
        )
        .expect_err("single repeated nonce refused");
        assert!(err.to_string().contains("second vault HP refund"), "{err}");

        // A corrupted registry refuses instead of silently
        // shrinking.
        let err = verify_pubnonce_pair_fresh(
            &usd2,
            &usd2_user,
            &usd2_hp,
            &eur2,
            &eur2_user,
            &eur2_hp,
            &[[0u8; 66]],
        )
        .expect_err("malformed prior nonce refused");
        assert!(err.to_string().contains("does not parse"), "{err}");
    }

    #[test]
    fn pair_gates_refuse_two_vaults_that_are_not_the_wp5_pair() {
        // Premise (reproduced 2026-12-13): the pair gates checked
        // only that the two vault ids differ, so a second SATUSD
        // vault (same parties, created one second later) paired
        // with the first passed the pubnonce gate — WP5 would
        // pre-sign two dollar vaults, never build SATEUR, and the
        // WP6 cross-rate claim would have no euro leg. A SATEUR
        // leg naming a different HP (or the parties swapped)
        // passed too, although WP5 funds both vaults from the
        // same two wallets and settles them as one pair. Every
        // pair gate now requires the actual WP5 pair: one USD
        // vault, one EUR vault, same user key, same HP key.
        let usd = satusd_prototype();
        let eur = sateur_prototype();
        let nonces_for = |terms: &VaultTerms, party: RollParty, seed: u8| {
            let (sk, outpoint) = match party {
                RollParty::User => (secret(1), funding_outpoint()),
                RollParty::Hp => (secret(2), OutPoint::new(funding_outpoint().txid, 1)),
            };
            begin_vault_signing(
                party,
                &sk,
                terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                outpoint,
                &funding_for(terms),
                200,
                1_700_691_200,
                100,
                100,
                [seed; 32],
            )
            .expect("session begins")
            .1
        };
        let usd_user = nonces_for(&usd, RollParty::User, 0xa1);
        let usd_hp = nonces_for(&usd, RollParty::Hp, 0xa2);
        let eur_user = nonces_for(&eur, RollParty::User, 0xa3);
        let eur_hp = nonces_for(&eur, RollParty::Hp, 0xa4);
        // Clean pair, either order.
        verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &eur, &eur_user, &eur_hp)
            .expect("clean pair passes");
        verify_pubnonce_pair(&eur, &eur_user, &eur_hp, &usd, &usd_user, &usd_hp)
            .expect("clean pair passes in reverse order");

        // Two dollar vaults are not the WP5 pair.
        let usd_again = VaultTerms::new(
            usd.user_pubkey,
            usd.hp_pubkey,
            crate::terms::Currency::Usd,
            usd.p0_cents,
            usd.mint_cents,
            usd.created_at + 1,
        )
        .expect("second USD terms valid");
        let err = verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &usd_again, &eur_user, &eur_hp)
            .expect_err("two USD vaults refused");
        assert!(
            err.to_string().contains("one SATUSD and one SATEUR"),
            "{err}"
        );

        // A SATBRL leg is not a WP5 leg either (Phase 2 widening):
        // USD/BRL and EUR/BRL pairings are refused by name, in
        // release builds too -- the pair check is explicit, not a
        // debug_assert behind a same-currency check.
        let brl = satbrl_prototype();
        for (first, first_user, first_hp) in
            [(&usd, &usd_user, &usd_hp), (&eur, &eur_user, &eur_hp)]
        {
            let err = verify_pubnonce_pair(first, first_user, first_hp, &brl, &eur_user, &eur_hp)
                .expect_err("BRL leg refused as a WP5 pair leg");
            assert!(
                err.to_string().contains("one SATUSD and one SATEUR"),
                "{err}"
            );
        }

        // A euro leg with a different HP, and one with the
        // parties swapped, are not the pair the two wallets fund.
        let eur_other_hp = VaultTerms::new(
            eur.user_pubkey,
            pubkey_of(&secret(7)).serialize(),
            crate::terms::Currency::Eur,
            eur.p0_cents,
            eur.mint_cents,
            eur.created_at,
        )
        .expect("other-HP EUR terms valid");
        let err = verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &eur_other_hp, &eur_user, &eur_hp)
            .expect_err("different HP refused");
        assert!(err.to_string().contains("same user and HP"), "{err}");
        let eur_swapped = VaultTerms::new(
            eur.hp_pubkey,
            eur.user_pubkey,
            crate::terms::Currency::Eur,
            eur.p0_cents,
            eur.mint_cents,
            eur.created_at,
        )
        .expect("swapped EUR terms valid");
        let err = verify_pubnonce_pair(&usd, &usd_user, &usd_hp, &eur_swapped, &eur_user, &eur_hp)
            .expect_err("swapped parties refused");
        assert!(err.to_string().contains("same user and HP"), "{err}");
    }

    #[test]
    fn edited_terms_are_refused_at_every_builder_and_gate() {
        // Premise (reproduced 2026-12-13): the agreed SATUSD
        // economics with collateral_sats doubled passed funding,
        // refund, and the CET grid — the funding output carried
        // 444,444 sats instead of 222,222, the user's +10% share
        // stayed 101,010, and the HP's grew 121,212 -> 343,434, so
        // whoever proposed the edited terms kept the invented
        // excess. A fake vault_id likewise passed, binding the
        // oracle outcome message to a vault never announced. Terms
        // are public-field data; every builder, signer, and gate
        // now re-derives them first.
        let honest = satusd_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let funding = funding_txout(&honest, &internal).expect("honest funding output");
        let locktime = (honest.maturity + 86_400) as u32;

        let mut inflated = honest.clone();
        inflated.collateral_sats *= 2;
        let mut fake_id = honest.clone();
        fake_id.vault_id = [0x42; 32];
        let mut early = honest.clone();
        early.maturity -= 86_400;

        for (name, terms) in [
            ("inflated collateral", &inflated),
            ("fake vault id", &fake_id),
            ("moved maturity", &early),
        ] {
            let err = funding_txout(terms, &internal).expect_err(name);
            assert!(
                err.to_string().contains("not self-consistent"),
                "{name}: {err}"
            );
            assert!(
                refund_tx(terms, funding_outpoint(), &funding, locktime, 100, 100).is_err(),
                "{name}: refund refused"
            );
            let topup = FundingInput {
                outpoint: OutPoint::new(
                    Txid::from_raw_hash(sha256d::Hash::from_byte_array([0x77; 32])),
                    0,
                ),
                txout: TxOut {
                    value: Amount::from_sat(102_857),
                    script_pubkey: payout_script_pubkey(&terms.hp_pubkey)
                        .expect("HP payout script"),
                },
            };
            assert!(
                roll_tx(
                    terms,
                    40,
                    Txid::from_raw_hash(sha256d::Hash::from_byte_array([0x88; 32])),
                    200,
                    &topup,
                    honest.created_at + 86_400,
                    200,
                )
                .is_err(),
                "{name}: roll refused"
            );
            assert!(
                begin_vault_signing(
                    RollParty::User,
                    &secret(1),
                    terms,
                    &pubkey_of(&secret(3)),
                    &pubkey_of(&secret(4)),
                    funding_outpoint(),
                    &funding,
                    200,
                    locktime,
                    100,
                    100,
                    [0x11; 32],
                )
                .is_err(),
                "{name}: setup signing refused"
            );
            // The setup-message encoders bind bytes to the vault id;
            // a fake id must not get well-formed bytes either.
            let nonces = VaultPubNonces {
                cet: vec![[0x02; 66]; crate::cet::CET_COUNT],
                refund: [0x02; 66],
            };
            assert!(
                encode_vault_pubnonces(RollParty::User, terms, &nonces).is_err(),
                "{name}: nonce encoding refused"
            );
        }

        // Honest terms still build at the same entry points.
        refund_tx(&honest, funding_outpoint(), &funding, locktime, 100, 100)
            .expect("honest refund builds");
    }

    #[test]
    fn floor_cet_is_single_output_relayable_and_completes() {
        // Adversarial-audit C1/P0-1 regression: step 0 (-50%) used to
        // carry fee 0 and a zero-value HP output, so complete_cet
        // refused it and no relayable settlement existed exactly at
        // the peg's worst case. It must now be a single-output CET
        // paying the user 2C - agreed fee, and every grid CET must
        // relay (fee > 0, no dust output, exact conservation).
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let presigned = presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0x91; 32],
            [0x92; 32],
        )
        .expect("whole grid pre-signs");
        for cet in &presigned {
            assert!(cet.fee_sats > 0, "step {} fee", cet.payout.step);
            assert!(
                cet.tx
                    .output
                    .iter()
                    .all(|o| o.value.to_sat() >= P2TR_DUST_SATS),
                "step {} has a dust output",
                cet.payout.step
            );
            assert_eq!(
                cet.tx.output.iter().map(|o| o.value.to_sat()).sum::<u64>() + cet.fee_sats,
                terms.total_sats(),
                "step {} conservation",
                cet.payout.step
            );
        }
        assert_eq!(presigned[0].payout.hp_sats, 0);
        assert_eq!(presigned[0].fee_sats, 200);
        assert_eq!(presigned[0].tx.output.len(), 1);
        assert_eq!(
            presigned[0].tx.output[0].value.to_sat(),
            terms.total_sats() - 200
        );
        assert_eq!(
            presigned[0].tx.output[0].script_pubkey,
            payout_script_pubkey(&terms.user_pubkey).expect("user script")
        );
        // Steps whose HP share covers fee + dust still pay the user
        // the exact grid row (the peg is untouched there).
        assert_eq!(
            presigned[120].tx.output[0].value.to_sat(),
            presigned[120].payout.user_sats
        );
        let revealed = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &presigned[0].payout,
        )
        .expect("floor attestation exists");
        let completed = complete_cet(
            &presigned[0],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &revealed,
        )
        .expect("floor CET completes");
        assert_eq!(completed.output.len(), 1);
        assert_eq!(completed.input[0].witness[0].len(), 64);
        verify_completed_cet(&completed, &terms, 0, funding_outpoint(), &funding, 200)
            .expect("received floor CET verifies");
        // Dust boundary, synthetic rows over the same funding value:
        // HP 400 with fee 200 would leave a 200-sat dust output, so
        // the HP output is omitted and its whole share is the fee
        // (user exact); HP 100 cannot cover the fee, so the user
        // pays only the 100-sat shortfall; HP 530 leaves exactly
        // the 330-sat dust threshold and keeps two outputs.
        let row = |hp: u64| CetPayout {
            step: 0,
            price_bps: 5_000,
            price_cents: 1,
            user_sats: terms.total_sats() - hp,
            hp_sats: hp,
        };
        let tx = cet_tx(
            funding_outpoint(),
            &funding,
            &row(400),
            &terms.user_pubkey,
            &terms.hp_pubkey,
            200,
        )
        .expect("hp 400 builds");
        assert_eq!(tx.output.len(), 1);
        assert_eq!(tx.output[0].value.to_sat(), terms.total_sats() - 400);
        let tx = cet_tx(
            funding_outpoint(),
            &funding,
            &row(100),
            &terms.user_pubkey,
            &terms.hp_pubkey,
            200,
        )
        .expect("hp 100 builds");
        assert_eq!(tx.output.len(), 1);
        assert_eq!(tx.output[0].value.to_sat(), terms.total_sats() - 200);
        let tx = cet_tx(
            funding_outpoint(),
            &funding,
            &row(530),
            &terms.user_pubkey,
            &terms.hp_pubkey,
            200,
        )
        .expect("hp 530 builds");
        assert_eq!(tx.output.len(), 2);
        assert_eq!(tx.output[1].value.to_sat(), 330);
    }

    #[test]
    fn tier_cets_carry_asymmetric_absolute_locktimes() {
        // Audit C2/P0-3 regression. A relative CSV 6 on the funding
        // output would delay nothing: the vault lives 604,800 s
        // (~1,008 blocks) between funding and maturity, so the CSV
        // is satisfied ~1,002 blocks before settlement. The grids
        // therefore carry absolute locktimes: stress at maturity,
        // normal an hour later, both with the locktime-enabling
        // sequence, committed by the BIP-341 sighash.
        let terms = satusd_prototype();
        assert_eq!(terms.maturity - terms.created_at, 604_800);
        assert!(604_800 / 600 > 100 * 6, "CSV 6 from funding is theatre");
        let set = crate::oracle_set::tests::vector_set();
        let funding = funding_for(&terms);
        let (normal, stress) = presign_oracle_set_cets(
            &secret(1),
            &secret(2),
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0x71; 32],
            [0x72; 32],
        )
        .expect("tier grids pre-sign");
        for cet in &stress {
            assert_eq!(cet.tx.lock_time.to_consensus_u32(), terms.maturity as u32);
            assert_eq!(cet.tx.input[0].sequence, Sequence(0xFFFF_FFFE));
        }
        for cet in &normal {
            assert_eq!(
                cet.tx.lock_time.to_consensus_u32(),
                (terms.maturity + crate::oracle_set::NORMAL_CET_DELAY_SECONDS) as u32
            );
            assert_eq!(cet.tx.input[0].sequence, Sequence(0xFFFF_FFFE));
        }
        // The floor is relayable in both tiers too.
        assert_eq!(stress[0].tx.output.len(), 1);
        assert_eq!(normal[0].tx.output.len(), 1);
        // Phase 1 completion (locktime 0) refuses a tier CET, and a
        // normal CET presented as stress is refused by the rebuilt
        // transaction, even with a valid reveal for its own tier.
        let payout = cet_payout(&terms, 100).expect("step 100");
        let revealed =
            crate::adaptor::oracle_attestation_secret(&secret(3), &secret(4), &terms, &payout)
                .expect("normal reveal");
        assert!(complete_cet(
            &normal[100],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &revealed
        )
        .is_err());
        assert!(complete_oracle_set_cet(
            &normal[100],
            &set,
            crate::oracle_set::OracleTier::Stress,
            &terms,
            funding_outpoint(),
            &funding,
            200,
            &revealed
        )
        .is_err());
        let done = complete_oracle_set_cet(
            &normal[100],
            &set,
            crate::oracle_set::OracleTier::Normal,
            &terms,
            funding_outpoint(),
            &funding,
            200,
            &revealed,
        )
        .expect("normal CET completes in its tier");
        verify_completed_oracle_set_cet(
            &done,
            &set,
            crate::oracle_set::OracleTier::Normal,
            &terms,
            100,
            funding_outpoint(),
            &funding,
            200,
        )
        .expect("received tier CET verifies");
        // A refund inside the stress window is refused at setup.
        assert!(check_tier_refund_window(&terms, (terms.maturity + 60) as u32).is_err());
        assert!(check_tier_refund_window(&terms, (terms.maturity + 86_400) as u32).is_ok());
        // The tier window alone would pass maturity + 3,601; the
        // builder's one-day grace floor is what closes threshold
        // and cohort too, since both setups rebuild the refund
        // through `refund_tx` (C8 remainder 6, checked not assumed).
        assert!(check_tier_refund_window(&terms, (terms.maturity + 3_601) as u32).is_ok());
        assert!(refund_tx(
            &terms,
            funding_outpoint(),
            &funding,
            (terms.maturity + 3_601) as u32,
            0,
            0
        )
        .is_err());
    }

    #[test]
    fn one_point_five_x_funding_refund_and_cet_values_read_from_built_txs() {
        // Slice B10, USD 1.5x prototype: C = 111,111, HP 222,222,
        // total 333,333. Every amount below is read back from a built
        // transaction, not from the terms that asked for it.
        let terms = satusd_1_5x_prototype();
        let internal = aggregate_internal_key(&pubkey_of(&secret(1)), &pubkey_of(&secret(2)))
            .expect("aggregate works");
        let user_in = wallet_input(0x11, 0, 111_111 + 10_500);
        let hp_in = wallet_input(0x22, 1, 222_222 + 20_500);
        let psbt = funding_psbt(
            &terms,
            &internal,
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("1.5x funding PSBT builds");
        let tx = &psbt.unsigned_tx;
        assert_eq!(tx.output[0].value.to_sat(), 333_333);
        assert_eq!(tx.output[1].value.to_sat(), 10_000, "user change");
        assert_eq!(tx.output[2].value.to_sat(), 20_000, "HP change");
        assert_eq!(psbt.fee().expect("fee computes").to_sat(), 1_000);
        verify_funding_psbt(
            &psbt,
            &terms,
            &internal,
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("secret-free funding gate accepts the 1.5x PSBT");
        // The HP offering its 2x share (C + fee + change) is short by
        // exactly C and refused, never topped up out of the user's
        // change or built as a 2C vault under 1.5x terms.
        let hp_2x_share = wallet_input(0x22, 1, 111_111 + 20_500);
        let err = funding_psbt(
            &terms,
            &internal,
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_2x_share),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .unwrap_err();
        assert!(format!("{err:?}").contains("222222"), "{err:?}");

        // Refund: each side recovers what it locked, minus its own
        // fee share -- and the HP share is judged against 2C, so a
        // share larger than the user's whole C still builds.
        let funding = funding_for(&terms);
        assert_eq!(funding.value.to_sat(), 333_333);
        let refund = refund_tx(
            &terms,
            funding_outpoint(),
            &funding,
            1_700_691_200,
            154,
            308,
        )
        .expect("1.5x refund builds");
        assert_eq!(refund.output[0].value.to_sat(), 111_111 - 154);
        assert_eq!(refund.output[1].value.to_sat(), 222_222 - 308);
        assert_eq!(
            refund.output.iter().map(|o| o.value.to_sat()).sum::<u64>() + 154 + 308,
            333_333
        );
        let hp_carries = refund_tx(
            &terms,
            funding_outpoint(),
            &funding,
            1_700_691_200,
            0,
            150_000,
        )
        .expect("HP fee share above C builds against 2C");
        assert_eq!(hp_carries.output[1].value.to_sat(), 72_222);
        // A 2C funding output under 1.5x terms is not this vault.
        let mut two_c = funding.clone();
        two_c.value = Amount::from_sat(222_222);
        assert!(refund_tx(&terms, funding_outpoint(), &two_c, 1_700_691_200, 0, 0).is_err());

        // Floor CET (step 0, P0/3): single output, whole total minus
        // the agreed fee. Peg CET (step 120): user C exact, HP 2C
        // minus the fee. A price the 2x grid has no CET for (step 20,
        // 4,000,000 cents) is an ordinary two-output CET here.
        let floor = cet_payout(&terms, 0).expect("floor row");
        let floor_tx = cet_tx(
            funding_outpoint(),
            &funding,
            &floor,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            200,
        )
        .expect("floor CET builds");
        assert_eq!(floor_tx.output.len(), 1);
        assert_eq!(floor_tx.output[0].value.to_sat(), 333_133);
        let peg = cet_payout(&terms, 120).expect("peg row");
        let peg_tx = cet_tx(
            funding_outpoint(),
            &funding,
            &peg,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            200,
        )
        .expect("peg CET builds");
        assert_eq!(peg_tx.output[0].value.to_sat(), 111_111);
        assert_eq!(peg_tx.output[1].value.to_sat(), 222_022);
        let cushion = cet_payout(&terms, 20).expect("step 20 row");
        assert_eq!(cushion.price_cents, 4_000_000);
        let cushion_tx = cet_tx(
            funding_outpoint(),
            &funding,
            &cushion,
            &terms.user_pubkey,
            &terms.hp_pubkey,
            200,
        )
        .expect("cushion CET builds");
        assert_eq!(cushion_tx.output[0].value.to_sat(), 250_000);
        assert_eq!(cushion_tx.output[1].value.to_sat(), 83_333 - 200);
    }

    #[test]
    fn one_point_five_x_roll_keeps_the_class_in_both_shapes() {
        // Top-up shape at the -30% trigger (step 66, 6,300,000
        // cents): user 158,730, HP 174,603 - 200 CET fee, successor
        // C = 158,730 in the SAME class, total 476,190, so the exact
        // top-up is 476,190 + 200 roll fee - 158,730 - 174,403 =
        // 143,257 (the pure 142,857 top-up plus both fees). A 2x
        // successor would total 317,460 and need no top-up at all --
        // the silent class change this pins against.
        let terms = satusd_1_5x_prototype();
        let created = terms.created_at + 604_800;
        let topup = wp6_roll_topup(&terms, 143_257);
        let (tx, reopened, prevouts) = roll_tx(&terms, 66, cet_txid(), 200, &topup, created, 200)
            .expect("1.5x top-up roll builds");
        assert_eq!(prevouts[0].value.to_sat(), 158_730);
        assert_eq!(prevouts[1].value.to_sat(), 174_403);
        assert_eq!(prevouts[2].value.to_sat(), 143_257);
        assert_eq!(
            reopened.leverage_class,
            crate::terms::LeverageClass::OnePointFiveX
        );
        assert_eq!(reopened.collateral_sats, 158_730);
        assert_eq!(reopened.hp_collateral_sats(), 317_460);
        assert_eq!(tx.output.len(), 1);
        assert_eq!(tx.output[0].value.to_sat(), 476_190);
        assert_eq!(tx.output[0], expected_funding_txout(&reopened).unwrap());
        let (signed, _) = sign_roll_tx(
            &secret(1),
            &secret(2),
            &terms,
            66,
            cet_txid(),
            200,
            &topup,
            created,
            200,
        )
        .expect("1.5x roll signs");
        let verified =
            verify_signed_roll(&signed, &terms, 66, cet_txid(), 200, &topup, created, 200)
                .expect("secret-free roll gate accepts");
        assert_eq!(verified, reopened);
        // One satoshi short is refused, as at 2x.
        assert!(roll_tx(
            &terms,
            66,
            cet_txid(),
            200,
            &wp6_roll_topup(&terms, 143_256),
            created,
            200,
        )
        .is_err());
        // The trigger boundary is exact in this class: step 66
        // (7,000 bps) may roll early, step 67 (7,056 bps, inside the
        // band) may not roll before maturity.
        assert!(roll_tx(
            &terms,
            66,
            cet_txid(),
            200,
            &topup,
            terms.created_at + 1,
            200,
        )
        .is_ok());
        assert!(roll_tx(
            &terms,
            67,
            cet_txid(),
            200,
            &wp6_roll_topup(&terms, 1_000),
            terms.created_at + 1,
            200,
        )
        .is_err());

        // Withdrawal shape at +30% (step 174, 11,700,000 cents):
        // user 85,470, HP 247,863 - 200, successor C = 85,470, total
        // 256,410, withdrawal 85,470 + 247,663 - 256,410 - 200 =
        // 76,523 to the HP script.
        let (tx, reopened, prevouts) = roll_withdraw_tx(&terms, 174, cet_txid(), 200, created, 200)
            .expect("1.5x withdrawal roll builds");
        assert_eq!(prevouts[0].value.to_sat(), 85_470);
        assert_eq!(prevouts[1].value.to_sat(), 247_663);
        assert_eq!(
            reopened.leverage_class,
            crate::terms::LeverageClass::OnePointFiveX
        );
        assert_eq!(tx.output[0].value.to_sat(), 256_410);
        assert_eq!(tx.output[1].value.to_sat(), 76_523);
        assert_eq!(
            tx.output[1].script_pubkey,
            payout_script_pubkey(&terms.hp_pubkey).expect("hp script")
        );
        let (signed, _) = sign_roll_withdraw_tx(
            &secret(1),
            &secret(2),
            &terms,
            174,
            cet_txid(),
            200,
            created,
            200,
        )
        .expect("1.5x withdrawal roll signs");
        assert_eq!(
            verify_signed_roll_withdraw(&signed, &terms, 174, cet_txid(), 200, created, 200)
                .expect("secret-free withdrawal gate accepts"),
            reopened
        );
    }

    #[test]
    fn one_point_five_x_grid_presigns_stores_and_completes_on_the_single_oracle_path() {
        // The shared 303 count (301 grid + 2 tails) is what carries
        // the class through every shape
        // and encoding: the whole 1.5x grid pre-signs under per-step
        // outcome points, passes the secret-free receiving gate,
        // round-trips the kind-3 setup encoding at the same byte
        // length as 2x, and the floor CET completes relayable. The
        // same bytes under the 2x terms of the same numbers refuse --
        // the class-tagged vault id is in the header.
        let terms = satusd_1_5x_prototype();
        let funding = funding_for(&terms);
        let presigned = presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0xa1; 32],
            [0xa2; 32],
        )
        .expect("whole 1.5x grid pre-signs");
        assert_eq!(presigned.len(), 303);
        assert_eq!(presigned[120].tx.output[0].value.to_sat(), 111_111);
        assert_eq!(presigned[120].tx.output[1].value.to_sat(), 222_022);
        verify_presigned_cets(
            &presigned,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
        )
        .expect("secret-free grid gate accepts the 1.5x grid");
        assert!(verify_presigned_cets(
            &presigned,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &satusd_prototype(),
            funding_outpoint(),
            &funding_for(&satusd_prototype()),
            200,
        )
        .is_err());

        let (_, refund_sig) = sign_refund_tx(
            &secret(1),
            &secret(2),
            &terms,
            funding_outpoint(),
            &funding,
            1_700_691_200,
            154,
            308,
            [0xa3; 32],
            [0xa4; 32],
        )
        .expect("1.5x refund co-signs");
        let bytes = encode_presigned_setup(
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            200,
            1_700_691_200,
            154,
            308,
            &presigned,
            &refund_sig,
        )
        .expect("1.5x setup encodes");
        let loaded = decode_presigned_setup(&bytes, &terms).expect("1.5x setup decodes");
        assert_eq!(loaded.presigned.len(), 303);
        assert_eq!(loaded.refund.output[0].value.to_sat(), 111_111 - 154);
        assert_eq!(loaded.refund.output[1].value.to_sat(), 222_222 - 308);
        assert!(
            decode_presigned_setup(&bytes, &satusd_prototype()).is_err(),
            "1.5x setup bytes refuse under the 2x terms of the same numbers"
        );

        // Floor attestation completes the single-output CET for the
        // whole 3C total minus the agreed fee, and that reveal
        // completes no neighbouring step.
        let revealed = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &presigned[0].payout,
        )
        .expect("floor attestation secret exists");
        let completed = complete_cet(
            &presigned[0],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &revealed,
        )
        .expect("1.5x floor CET completes");
        assert_eq!(completed.output.len(), 1);
        assert_eq!(completed.output[0].value.to_sat(), 333_133);
        assert!(complete_cet(
            &presigned[1],
            &terms,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            funding_outpoint(),
            &funding,
            200,
            &revealed,
        )
        .is_err());
    }

    #[test]
    fn one_point_five_x_oracle_set_presigns_both_tiers() {
        // Slice B10, threshold path: the 1.5x announcement (class
        // named in the grid descriptor, cross-language vector in
        // oracle_set.rs) pre-signs both tier grids over the 3C
        // funding output and passes the secret-free receiving gate.
        // A set announcing the other class refuses before any nonce
        // exists, in either direction.
        let terms = satusd_1_5x_prototype();
        let set = crate::oracle_set::tests::vector_set_1_5x();
        let funding = funding_for(&terms);
        assert!(presign_oracle_set_cets(
            &secret(1),
            &secret(2),
            &crate::oracle_set::tests::vector_set(),
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0xb1; 32],
            [0xb2; 32],
        )
        .is_err());
        let (normal, stress) = presign_oracle_set_cets(
            &secret(1),
            &secret(2),
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0xb1; 32],
            [0xb2; 32],
        )
        .expect("both 1.5x tier grids pre-sign");
        assert_eq!(normal.len(), crate::cet::CET_COUNT);
        assert_eq!(stress.len(), crate::cet::CET_COUNT);
        for grid in [&normal, &stress] {
            // Floor single output of 3C minus the fee; peg user C,
            // HP 2C minus the fee -- read from the signed txs.
            assert_eq!(grid[0].tx.output.len(), 1);
            assert_eq!(grid[0].tx.output[0].value.to_sat(), 333_133);
            assert_eq!(grid[120].tx.output[0].value.to_sat(), 111_111);
            assert_eq!(grid[120].tx.output[1].value.to_sat(), 222_022);
        }
        assert_eq!(
            normal[120].tx.lock_time.to_consensus_u32(),
            stress[120].tx.lock_time.to_consensus_u32() + 3_600
        );
        assert_ne!(normal[120].adaptor_point, stress[120].adaptor_point);
        verify_presigned_oracle_set_cets(
            &normal,
            &stress,
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            200,
        )
        .expect("receiving gate accepts both 1.5x grids with no secrets");
        assert!(verify_presigned_oracle_set_cets(
            &stress,
            &normal,
            &set,
            &terms,
            funding_outpoint(),
            &funding,
            200,
        )
        .is_err());
    }
    #[test]
    fn tail_cets_presign_complete_refuse_rolls_and_old_encodings() {
        // The two enumerated tails (crate::cet) end to end on the
        // USD prototype, agreed CET fee 200: pre-signed with the
        // grid under their own outcome points, relayable under the
        // existing C1/P0-1 fee rule, completed only by their own
        // attestation secret, unrollable, and never readable out of
        // a pre-tail encoding.
        let terms = satusd_prototype();
        let funding = funding_for(&terms);
        let presigned = presign_all_cets(
            &secret(1),
            &secret(2),
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
            [0xc1; 32],
            [0xc2; 32],
        )
        .expect("grid plus tails pre-sign and verify");
        assert_eq!(presigned.len(), 303);
        // Every outcome point distinct, tails against the whole
        // grid included: no revealed secret completes two outcomes.
        let mut points: Vec<[u8; 33]> = presigned.iter().map(|c| c.adaptor_point).collect();
        points.sort();
        points.dedup();
        assert_eq!(points.len(), 303);

        // Step 301 (below the floor, HP 0): the fee comes off the
        // user side exactly as at step 0 -- one output of
        // 222,222 - 200. Step 302: the cap split, fee off the HP
        // share -- 55,556 and 166,666 - 200. The transactions are
        // byte-identical to the floor/cap CETs by construction
        // (same outputs); the outcome point and the per-step nonce
        // seed are what differ, so the adaptor signatures differ
        // too. Both relay: no dust output, outputs + fee = total.
        let below = &presigned[301];
        assert_eq!((below.payout.step, below.payout.price_bps), (301, 0));
        assert_eq!(below.fee_sats, 200);
        assert_eq!(below.tx.output.len(), 1);
        assert_eq!(below.tx.output[0].value.to_sat(), 222_022);
        assert_eq!(below.tx, presigned[0].tx);
        assert_ne!(below.adaptor_point, presigned[0].adaptor_point);
        assert_ne!(
            below.adaptor_sig.to_bytes(),
            presigned[0].adaptor_sig.to_bytes()
        );
        let above = &presigned[302];
        assert_eq!((above.payout.step, above.payout.price_bps), (302, u32::MAX));
        assert_eq!(above.fee_sats, 200);
        assert_eq!(above.tx.output.len(), 2);
        assert_eq!(above.tx.output[0].value.to_sat(), 55_556);
        assert_eq!(above.tx.output[1].value.to_sat(), 166_466);
        assert_eq!(above.tx, presigned[300].tx);
        assert_ne!(above.adaptor_point, presigned[300].adaptor_point);
        for tail in [below, above] {
            let outputs: u64 = tail.tx.output.iter().map(|o| o.value.to_sat()).sum();
            assert_eq!(outputs + tail.fee_sats, terms.total_sats());
            assert!(tail
                .tx
                .output
                .iter()
                .all(|o| o.value.to_sat() >= P2TR_DUST_SATS));
        }
        // The secret-free receiving gate accepts the whole 303.
        verify_presigned_cets(
            &presigned,
            &pubkey_of(&secret(3)),
            &pubkey_of(&secret(4)),
            &terms,
            funding_outpoint(),
            &funding,
            200,
        )
        .expect("303-CET set verifies with no secrets");

        // The 301 reveal completes 301 and nothing else -- not step
        // 0, whose transaction it shares (complete_cet gates on the
        // outcome point, and economically there is nothing to gain:
        // the outputs are the same), and not the other tail. The
        // 302 reveal likewise, against step 300.
        let complete = |cet: &PresignedCet, revealed: &[u8; 32]| {
            complete_cet(
                cet,
                &terms,
                &pubkey_of(&secret(3)),
                &pubkey_of(&secret(4)),
                funding_outpoint(),
                &funding,
                200,
                revealed,
            )
        };
        let revealed_301 = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &below.payout,
        )
        .expect("tail attestation secret exists");
        // Secret/point match, stated directly.
        assert_eq!(
            pubkey_of(&SecretKey::from_byte_array(revealed_301).expect("valid secret")).serialize(),
            below.adaptor_point
        );
        let completed = complete(below, &revealed_301).expect("below-floor tail completes");
        assert_eq!(completed.output.len(), 1);
        assert_eq!(completed.output[0].value.to_sat(), 222_022);
        assert_eq!(completed.input[0].witness.len(), 1);
        assert!(complete(&presigned[0], &revealed_301).is_err());
        assert!(complete(above, &revealed_301).is_err());
        let revealed_302 = crate::adaptor::oracle_attestation_secret(
            &secret(3),
            &secret(4),
            &terms,
            &above.payout,
        )
        .expect("tail attestation secret exists");
        let completed = complete(above, &revealed_302).expect("above-cap tail completes");
        assert_eq!(completed.output[0].value.to_sat(), 55_556);
        assert_eq!(completed.output[1].value.to_sat(), 166_466);
        assert!(complete(&presigned[300], &revealed_302).is_err());
        assert!(complete(below, &revealed_302).is_err());

        // 1.5x tail transactions under the same fee rule, built
        // directly: 301 single output 333,333 - 200, 302 the cap
        // split 55,556 / 277,777 - 200.
        let terms_1_5x = satusd_1_5x_prototype();
        let funding_1_5x = funding_for(&terms_1_5x);
        for (step, expected) in [(301u32, vec![333_133u64]), (302, vec![55_556, 277_577])] {
            let payout = cet_payout(&terms_1_5x, step).expect("tail row");
            let tx = cet_tx(
                funding_outpoint(),
                &funding_1_5x,
                &payout,
                &terms_1_5x.user_pubkey,
                &terms_1_5x.hp_pubkey,
                200,
            )
            .expect("tail CET builds relayable");
            let values: Vec<u64> = tx.output.iter().map(|o| o.value.to_sat()).collect();
            assert_eq!(values, expected, "1.5x step {step}");
        }

        // A roll from a tail is refused BY NAME in both shapes (and
        // so in every signer/gate that funnels through them): the
        // actual price is unknown, only the boundary. Step 301 must
        // not be masked by the single-output shape check.
        let created = terms.created_at + 604_800;
        for step in [301u32, 302] {
            let err = roll_tx(
                &terms,
                step,
                cet_txid(),
                200,
                &wp6_roll_topup(&terms, 1_000),
                created,
                200,
            )
            .expect_err("tail top-up roll refused");
            assert!(
                err.to_string().contains("tail outcome"),
                "step {step}: {err}"
            );
            assert!(err.to_string().contains("actual price is unknown"), "{err}");
            let err = roll_withdraw_tx(&terms, step, cet_txid(), 200, created, 200)
                .expect_err("tail withdrawal roll refused");
            assert!(
                err.to_string().contains("tail outcome"),
                "step {step}: {err}"
            );
            assert!(err.to_string().contains("settle the tail CET"), "{err}");
        }
        assert!(sign_roll_withdraw_tx(
            &secret(1),
            &secret(2),
            &terms,
            302,
            cet_txid(),
            200,
            created,
            200,
        )
        .expect_err("tail roll signer refused")
        .to_string()
        .contains("tail outcome"));

        // Pre-tail SFD1 encodings (301 records) fail closed by
        // length -- setup, public nonces and partials alike --
        // before any header byte is read, so an old grid-only setup
        // can never be loaded as if it committed the tails.
        let err = decode_presigned_setup(&vec![0u8; 167 + 301 * 65 + 64], &terms)
            .expect_err("pre-tail setup refused");
        assert!(err.to_string().contains("exact encoding"), "{err}");
        let err = decode_vault_pubnonces(&vec![0u8; 38 + 302 * 66], RollParty::User, &terms)
            .expect_err("pre-tail nonces refused");
        assert!(err.to_string().contains("exact encoding"), "{err}");
        let err =
            decode_vault_partial_signatures(&vec![0u8; 38 + 302 * 32], RollParty::User, &terms)
                .expect_err("pre-tail partials refused");
        assert!(err.to_string().contains("exact encoding"), "{err}");
    }
}
