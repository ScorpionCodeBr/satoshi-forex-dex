//! Insured terms v2 in the transaction builder: the epoch fund's
//! fee output on the vault funding transaction (DECISIONS.md
//! section 43, `docs/fund-l1-carrier-council-2026-12-17.md`).
//!
//! The design, the fund itself and its draws live in
//! `prototype/fund_l1.py`: a closed insured cohort epoch fund,
//! members n-of-n under a dead Taproot key path, draws enumerated
//! per cohort bucket and adaptor-locked to the same attestation
//! that settles the vaults. That module specified the v2 fee
//! output and rehearsed it on chain with placeholder collateral,
//! because this builder did not emit it. This module is that
//! wiring, and only that wiring:
//!
//! * [`InsuredVaultTerms`] wraps one vault's [`VaultTerms`] with
//!   the epoch it insured into -- epoch id, the epoch's n-of-n
//!   fund script, the epoch length, the stability rate, whether
//!   the vault is new and whether the section-5 roll ceiling
//!   charges this epoch -- and derives the premium and the
//!   insured id from those fields. Nothing about the premium is
//!   caller-asserted.
//! * [`epoch_premium_sats`] is the ledger's own arithmetic,
//!   floor for floor (`fund_l1.epoch_premium_sats`, which calls
//!   `lifecycle.fee_sats`, `amm.split_fee_amount` and
//!   `insurance.stability_fee_sats`): the fund's slice of the
//!   10 bp mint fee when the vault is new (floor 50% direct plus
//!   the insurance remainder of the other half), floor 20% of the
//!   epoch's stability accrual, and floor 50% of the 1 bp roll
//!   fee when charged. US$ 10,000 at 90,000 for one week:
//!   6,667 + 1,278 + 555 = 8,500 sats new, 1,833 recurring. The
//!   tests pin those and a sweep of other ledger vectors, and the
//!   Python suite re-checks this binary against `fund_l1.py`
//!   directly, so the two implementations cannot drift silently.
//! * [`derive_fund_script`] / [`verify_fund_script`] (M3,
//!   2026-12-18) re-derive the NUMS + n-of-n fund output and its
//!   leaf hash from the member keys, byte for byte the Python
//!   `fund_l1.fund_output`, so a caller holding the terms can
//!   refuse a single-key P2TR wearing the fund's shape. The WP5
//!   driver block still carries only the script hex; wiring the
//!   member keys through that CLI is a named remainder, and the
//!   Python terms (which carry the keys) are the gate until then.
//! * [`funding_psbt_insured`] builds through the one shared
//!   funding builder (`crate::tx`): output 0 the class total to
//!   the vault key, output 1 the exact premium to the fund script
//!   itself -- no intermediate address a keeper controls -- then
//!   change. The USER side carries the premium (mint, stability
//!   and the section-5 roll fee are all user-paid in the ledger);
//!   the HP side, the class total and the miner-fee shares do not
//!   move. A premium below Taproot dust refuses by name at terms
//!   construction: a vault that small is told it is uninsured,
//!   never silently uninsured.
//! * Secret-free gates mirror the v1 pair:
//!   [`verify_funding_psbt_insured`] before any wallet signs,
//!   [`verify_final_funding_tx_insured`] over the finalized
//!   transaction, both re-deriving the expected transaction from
//!   the insured terms and refusing a shaved premium, a
//!   redirected fund output or a dropped one exactly as the v1
//!   gates refuse a shaved change output.
//!
//! Identity, precisely. The vault id is unchanged -- the CET
//! grids, encodings and cohort pin name vaults by it, and an
//! insured vault settles on the same grid as its uninsured twin.
//! What cannot collide is everything money binds to: the insured
//! id hashes the vault id with every insurance field and the
//! derived premium under a v2 domain (two epochs, two fund
//! scripts or two rates are two insured vaults, and no v1 vault
//! has an insured id at all), and the funding transaction differs
//! in outputs, so its txid -- the outpoint every CET, refund,
//! consolidation and draw pre-signs against -- is never the v1
//! twin's. A driver that records insured vaults keys them by the
//! insured id beside the vault id; the WP5 driver does.
//!
//! Honest edges. This builder cannot know the fund script really
//! is the epoch's n-of-n leaf (it checks the P2TR shape and that
//! the program is a point; the setup session in `fund_l1.py`
//! derives the script from the member keys and every member
//! recomputes it before signing), cannot know the epoch formed
//! under the cap, and cannot make insurance compulsory --
//! section 43 proves a global cap and a compulsory fee impossible
//! in Bitcoin today, and the v1 builder beside this one is that
//! proof in code. The roll transaction does not yet carry a v2
//! fee output: a successor funded by `roll_tx` rather than a
//! fresh funding transaction pays its next epoch's premium only
//! if the epoch re-forms around a funding transaction, a named
//! remainder, not a silent claim. One epoch of premiums is
//! 0.078% of a -55% shortfall; nothing here makes the peg safe.
//! Signet/regtest only. No mainnet, no real funds, no token.

use bitcoin::psbt::Psbt;
use bitcoin::{Amount, ScriptBuf, Transaction, TxOut};
use secp256k1::XOnlyPublicKey;
use sha2::{Digest, Sha256};

use crate::terms::VaultTerms;
use crate::tx::{
    funding_psbt_carrying, tagged_hash, verify_final_funding_tx_against,
    verify_funding_psbt_against, FundingInput, TxError, P2TR_DUST_SATS,
};

/// Insured terms version: v1 is the legacy bilateral vault with no
/// fee output (`fund_l1.INSURED_TERMS_VERSION`).
pub const INSURED_TERMS_VERSION: u8 = 2;

/// The fee output's index in the funding transaction: output 0 is
/// the vault every CET spends, output 1 the fund premium the
/// consolidation spends. Fixed, so the setup session names the
/// fee outpoint before anything is broadcast.
pub const FUND_FEE_OUTPUT_VOUT: u32 = 1;

// The ledger's constants, named where they live so a change there
// that is not made here fails the parity vectors instead of
// drifting: lifecycle.MINT_FEE_BPS, insurance.FEE_FUND_PERCENT /
// STABILITY_FUND_PERCENT / STABILITY_MIN_BPS / STABILITY_MAX_BPS /
// ROLL_FEE_BPS / ROLL_FEE_FUND_PERCENT / SECONDS_PER_YEAR,
// amm.FEE_SPLIT_LP_PERCENT (the protocol percent is 0, so the
// insurance remainder of the unallocated half is the half minus
// the floored LP slice).
const MINT_FEE_BPS: u128 = 10;
const FEE_FUND_PERCENT: u128 = 50;
const FEE_SPLIT_LP_PERCENT: u128 = 80;
const STABILITY_FUND_PERCENT: u128 = 20;
const STABILITY_MIN_BPS: u32 = 100;
/// M2 (2026-12-18): the premium band reaches the funding curve's
/// 1,200 bp cap; the legacy journal forgery bound (800) is a
/// different quantity and is not widened anywhere.
const STABILITY_MAX_BPS: u32 = 1_200;
const ROLL_FEE_BPS: u128 = 1;
const ROLL_FEE_FUND_PERCENT: u128 = 50;
const SECONDS_PER_YEAR: u128 = 365 * 86_400;
const INSURED_ID_DOMAIN: &[u8] = b"sfd-insured-vault-terms-v2\x00";
/// Longest epoch id the terms carry: an identifier, not a document.
const MAX_EPOCH_ID_BYTES: usize = 128;

/// One epoch's fund premium for one vault, by slice and total.
/// The total is what the fee output must carry, exactly.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EpochPremium {
    /// Fund slice of the mint fee (0 for a recurring vault).
    pub mint_fund_sats: u64,
    /// Fund slice (floor 20%) of the epoch's stability accrual.
    pub stability_fund_sats: u64,
    /// Fund half of the 1 bp roll fee (0 when the section-5
    /// ceiling does not charge this epoch).
    pub roll_fund_sats: u64,
    /// The fee output's amount: the three slices, summed exact.
    pub total_sats: u64,
}

fn invalid(message: String) -> TxError {
    TxError::InvalidTransaction(message)
}

fn check_terms(terms: &VaultTerms) -> Result<(), TxError> {
    terms
        .validate()
        .map_err(|e| invalid(format!("vault terms are not self-consistent: {e}")))
}

/// The fund slice of one epoch's decided fees for one vault,
/// exact, mirroring `fund_l1.epoch_premium_sats` floor for floor
/// over the user collateral `C` (the same `C` in both classes, so
/// a 1.5x vault's premium equals its 2x twin's -- the HP's extra
/// cushion is not insured notional). `roll_charged` is the
/// section-5 ceiling's answer for this lineage and epoch,
/// supplied by the caller who holds the charge history. Redeem
/// fees are deliberately absent, as in the ledger: a redeem that
/// has not happened cannot be pre-collected.
///
/// A dust total is returned, not refused, exactly as the ledger
/// returns it; [`InsuredVaultTerms::new`] is where a premium too
/// small to exist on chain refuses by name.
pub fn epoch_premium_sats(
    terms: &VaultTerms,
    epoch_seconds: u64,
    stability_rate_bps: u32,
    new_vault: bool,
    roll_charged: bool,
) -> Result<EpochPremium, TxError> {
    check_terms(terms)?;
    if terms.collateral_sats == 0 {
        return Err(invalid(
            "collateral rounds to 0 sats; mint too small for a cohort vault".to_string(),
        ));
    }
    if epoch_seconds == 0 {
        return Err(invalid("epoch_seconds is below 1".to_string()));
    }
    if !(STABILITY_MIN_BPS..=STABILITY_MAX_BPS).contains(&stability_rate_bps) {
        return Err(invalid(format!(
            "stability rate {stability_rate_bps} bps outside the decided band \
             {STABILITY_MIN_BPS}..={STABILITY_MAX_BPS}"
        )));
    }
    let coll = terms.collateral_sats as u128;
    let mint_fund = if new_vault {
        let fee = coll * MINT_FEE_BPS / 10_000;
        let direct = fee * FEE_FUND_PERCENT / 100;
        let rest = fee - direct;
        direct + (rest - rest * FEE_SPLIT_LP_PERCENT / 100)
    } else {
        0
    };
    // u128 cannot overflow here: C is at most half the money cap,
    // the rate at most 800, the epoch a u64 -- the product stays
    // an order of magnitude under 2^128. A total past u64 (an
    // epoch of geological length) refuses below instead of
    // truncating into a plausible premium.
    let stability =
        coll * stability_rate_bps as u128 * epoch_seconds as u128 / (10_000 * SECONDS_PER_YEAR);
    let stability_fund = stability * STABILITY_FUND_PERCENT / 100;
    let roll_fund = if roll_charged {
        coll * ROLL_FEE_BPS / 10_000 * ROLL_FEE_FUND_PERCENT / 100
    } else {
        0
    };
    let sats = |value: u128, what: &str| {
        u64::try_from(value).map_err(|_| invalid(format!("{what} exceeds u64 satoshis")))
    };
    Ok(EpochPremium {
        mint_fund_sats: sats(mint_fund, "mint fund slice")?,
        stability_fund_sats: sats(stability_fund, "stability fund slice")?,
        roll_fund_sats: sats(roll_fund, "roll fund slice")?,
        total_sats: sats(mint_fund + stability_fund + roll_fund, "epoch premium")?,
    })
}

/// M3: the epoch fund output derived from the member x-only keys
/// -- NUMS internal key, the one n-of-n CHECKSIGADD leaf, nothing
/// else -- with the leaf hash the terms carry. Byte for byte
/// `fund_l1.fund_output`; a test pins the Python vector. Shape
/// was never custody: a P2TR over one known key passes every
/// shape check and its key path spends the premium.
pub fn derive_fund_script(
    member_xonly_keys: &[[u8; 32]],
) -> Result<(ScriptBuf, [u8; 32]), TxError> {
    if member_xonly_keys.is_empty() || member_xonly_keys.len() > 64 {
        return Err(invalid("cohort outside 1..=64 members".to_string()));
    }
    let mut seen = std::collections::HashSet::new();
    let mut leaf = Vec::new();
    for (i, key) in member_xonly_keys.iter().enumerate() {
        XOnlyPublicKey::from_byte_array(*key)
            .map_err(|_| invalid("member key is not an x-only point".to_string()))?;
        if !seen.insert(*key) {
            return Err(invalid("duplicate member key".to_string()));
        }
        leaf.push(0x20);
        leaf.extend_from_slice(key);
        leaf.push(if i == 0 { 0xac } else { 0xba }); // CHECKSIG / CHECKSIGADD
    }
    let n = member_xonly_keys.len();
    if (1..=16).contains(&n) {
        leaf.push(0x50 + n as u8);
    } else {
        leaf.extend_from_slice(&[1, n as u8]);
    }
    leaf.push(0x9c); // NUMEQUAL
    let mut leaf_preimage = vec![0xc0];
    if leaf.len() < 0xfd {
        leaf_preimage.push(leaf.len() as u8);
    } else {
        leaf_preimage.push(0xfd);
        leaf_preimage.extend_from_slice(&(leaf.len() as u16).to_le_bytes());
    }
    leaf_preimage.extend_from_slice(&leaf);
    let leaf_hash = tagged_hash("TapLeaf", &leaf_preimage);
    // NUMS: first SHA256(domain || counter) that lifts (fund_l1).
    let internal = (0u32..)
        .find_map(|counter| {
            let mut h = Sha256::new();
            h.update(b"sfd-fund-l1-nums-v1\x00");
            h.update(counter.to_be_bytes());
            let x: [u8; 32] = h.finalize().into();
            XOnlyPublicKey::from_byte_array(x).ok()
        })
        .expect("a NUMS counter lifts");
    let mut tweak_preimage = internal.serialize().to_vec();
    tweak_preimage.extend_from_slice(&leaf_hash);
    let scalar = secp256k1::Scalar::from_be_bytes(tagged_hash("TapTweak", &tweak_preimage))
        .map_err(|e| invalid(format!("tap tweak is not a valid scalar: {e}")))?;
    let (tweaked, _parity) = internal
        .add_tweak(&secp256k1::Secp256k1::new(), &scalar)
        .map_err(|e| invalid(format!("taproot tweak failed: {e}")))?;
    let mut script = vec![0x51, 0x20];
    script.extend_from_slice(&tweaked.serialize());
    Ok((ScriptBuf::from_bytes(script), leaf_hash))
}

/// True only if `script` is exactly the n-of-n output of these
/// members -- the gate a setup session runs before a premium is
/// placed (M3).
pub fn verify_fund_script(member_xonly_keys: &[[u8; 32]], script: &ScriptBuf) -> bool {
    derive_fund_script(member_xonly_keys)
        .map(|(derived, _)| derived == *script)
        .unwrap_or(false)
}

/// The insured id: SHA-256 under the v2 domain over the vault id,
/// the length-prefixed epoch id, the fund script, the epoch
/// length, the stability rate, the new/recurring and roll flags
/// and the derived premium total. `fund_l1.insured_vault_id` is
/// the same preimage in Python; the driver suite locks them equal.
#[allow(clippy::too_many_arguments)]
pub fn insured_vault_id(
    vault_id: &[u8; 32],
    epoch_id: &str,
    fund_script_pubkey: &[u8],
    epoch_seconds: u64,
    stability_rate_bps: u32,
    new_vault: bool,
    roll_charged: bool,
    premium_total_sats: u64,
) -> [u8; 32] {
    let mut hasher = Sha256::new();
    hasher.update(INSURED_ID_DOMAIN);
    hasher.update(vault_id);
    hasher.update((epoch_id.len() as u32).to_be_bytes());
    hasher.update(epoch_id.as_bytes());
    hasher.update(fund_script_pubkey);
    hasher.update(epoch_seconds.to_be_bytes());
    hasher.update(stability_rate_bps.to_be_bytes());
    hasher.update([new_vault as u8, roll_charged as u8]);
    hasher.update(premium_total_sats.to_be_bytes());
    hasher.finalize().into()
}

/// Versioned insured-vault terms (v2): one vault plus the epoch
/// it insured into, with the premium and the insured id derived,
/// never asserted. Public fields, as [`VaultTerms`] are, so
/// [`InsuredVaultTerms::validate`] re-derives everything and
/// every builder and gate here calls it -- terms a counterparty
/// handed over with an edited premium, script or id refuse
/// before a satoshi is placed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InsuredVaultTerms {
    /// The vault itself, unchanged: same id, grid and class total
    /// as its uninsured twin.
    pub terms: VaultTerms,
    /// The cohort epoch insured into (one cohort maturity).
    pub epoch_id: String,
    /// The epoch's n-of-n fund scriptPubKey, paid directly.
    pub fund_script_pubkey: ScriptBuf,
    /// The epoch's length the stability accrual runs over.
    pub epoch_seconds: u64,
    /// The decided stability rate, basis points per year.
    pub stability_rate_bps: u32,
    /// New vault (mint slice due) or recurring.
    pub new_vault: bool,
    /// Whether the section-5 ceiling charges this epoch's roll.
    pub roll_charged: bool,
    /// Derived premium; `validate` re-derives it.
    pub premium: EpochPremium,
    /// Derived insured id; `validate` re-derives it.
    pub insured_id: [u8; 32],
}

impl InsuredVaultTerms {
    /// Build insured terms, refusing by name: terms that do not
    /// re-derive, an empty/oversize/control-carrying epoch id, a
    /// fund script that is not a P2TR program over a real point
    /// (the n-of-n leaf's output shape; a P2WPKH fund address is
    /// one key, which is a custodian), a stability rate outside
    /// the decided band, and a premium below Taproot dust.
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        terms: VaultTerms,
        epoch_id: String,
        fund_script_pubkey: ScriptBuf,
        epoch_seconds: u64,
        stability_rate_bps: u32,
        new_vault: bool,
        roll_charged: bool,
    ) -> Result<Self, TxError> {
        check_terms(&terms)?;
        if epoch_id.is_empty()
            || epoch_id.len() > MAX_EPOCH_ID_BYTES
            || epoch_id.chars().any(char::is_control)
        {
            return Err(invalid(format!(
                "epoch_id is not 1..={MAX_EPOCH_ID_BYTES} bytes without control characters"
            )));
        }
        let script = fund_script_pubkey.as_bytes();
        if script.len() != 34 || script[0] != 0x51 || script[1] != 0x20 {
            return Err(invalid(
                "fund script is not a P2TR program (OP_1 <32 bytes>); the epoch \
                 fund is one Taproot n-of-n output, never a single-key address"
                    .to_string(),
            ));
        }
        XOnlyPublicKey::from_byte_array(script[2..34].try_into().expect("32-byte program"))
            .map_err(|_| invalid("fund script program is not an x-only point".to_string()))?;
        let premium = epoch_premium_sats(
            &terms,
            epoch_seconds,
            stability_rate_bps,
            new_vault,
            roll_charged,
        )?;
        if premium.total_sats < P2TR_DUST_SATS {
            return Err(invalid(format!(
                "premium {} sats is dust; a vault this small cannot buy on-chain \
                 insurance this epoch and must be told so, not silently uninsured",
                premium.total_sats
            )));
        }
        let insured_id = insured_vault_id(
            &terms.vault_id,
            &epoch_id,
            script,
            epoch_seconds,
            stability_rate_bps,
            new_vault,
            roll_charged,
            premium.total_sats,
        );
        Ok(Self {
            terms,
            epoch_id,
            fund_script_pubkey,
            epoch_seconds,
            stability_rate_bps,
            new_vault,
            roll_charged,
            premium,
            insured_id,
        })
    }

    /// 2, always: the version is the type, and a v1 vault has no
    /// insured terms to ask.
    pub fn version(&self) -> u8 {
        INSURED_TERMS_VERSION
    }

    /// Re-derive the whole record through the constructor and
    /// require equality, so no edited field -- premium, script,
    /// rate, flags, id -- reaches a builder.
    pub fn validate(&self) -> Result<(), TxError> {
        let rebuilt = Self::new(
            self.terms.clone(),
            self.epoch_id.clone(),
            self.fund_script_pubkey.clone(),
            self.epoch_seconds,
            self.stability_rate_bps,
            self.new_vault,
            self.roll_charged,
        )?;
        if rebuilt != *self {
            return Err(invalid(
                "insured terms are not self-consistent: the premium or the \
                 insured id does not re-derive from the defining fields"
                    .to_string(),
            ));
        }
        Ok(())
    }

    /// The exact fee output the funding transaction must carry at
    /// [`FUND_FEE_OUTPUT_VOUT`]: the derived premium to the fund
    /// script itself.
    pub fn fee_output(&self) -> Result<TxOut, TxError> {
        self.validate()?;
        Ok(TxOut {
            value: Amount::from_sat(self.premium.total_sats),
            script_pubkey: self.fund_script_pubkey.clone(),
        })
    }
}

/// The insured funding PSBT: the v1 builder carrying the fee
/// output on the user side (see the module header). Signs and
/// broadcasts nothing; its txid is known in the setup session,
/// which is what lets the consolidation and every draw pre-sign
/// against the fee outpoint before any broadcast.
#[allow(clippy::too_many_arguments)]
pub fn funding_psbt_insured(
    insured: &InsuredVaultTerms,
    internal: &XOnlyPublicKey,
    user_inputs: &[FundingInput],
    hp_inputs: &[FundingInput],
    user_change_script: &ScriptBuf,
    hp_change_script: &ScriptBuf,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<Psbt, TxError> {
    let fee_output = insured.fee_output()?;
    funding_psbt_carrying(
        &insured.terms,
        internal,
        user_inputs,
        hp_inputs,
        user_change_script,
        hp_change_script,
        user_fee_sats,
        hp_fee_sats,
        Some((&fee_output, "fund fee")),
    )
}

/// The receiving party's secret-free gate for an insured funding
/// PSBT, the v1 gate's exactness over the v2 shape: the expected
/// PSBT is re-derived from the insured terms and the agreed
/// inputs, change scripts and fee shares, and the received PSBT
/// must be that PSBT and nothing else -- a dropped, shaved or
/// redirected premium is a different unsigned transaction and
/// refuses here, before any wallet signs. Same honest limit as
/// v1: the caller takes its own inputs from its own wallet or the
/// corroborated chain view, never out of the received PSBT.
#[allow(clippy::too_many_arguments)]
pub fn verify_funding_psbt_insured(
    psbt: &Psbt,
    insured: &InsuredVaultTerms,
    internal: &XOnlyPublicKey,
    user_inputs: &[FundingInput],
    hp_inputs: &[FundingInput],
    user_change_script: &ScriptBuf,
    hp_change_script: &ScriptBuf,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<(), TxError> {
    let expected = funding_psbt_insured(
        insured,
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

/// The pre-broadcast gate for the finalized insured funding
/// transaction: witnesses stripped it must equal the re-derived
/// v2 transaction exactly (so its txid is the outpoint the CET
/// set, the refund and the fund consolidation were pre-signed
/// against, fee output included), and every input must carry a
/// full-commitment witness that spends its agreed UTXO. A
/// finalized v1 twin -- same vault, premium quietly dropped by a
/// combiner -- is a different transaction and refuses by that
/// equality. Broadcasts nothing.
#[allow(clippy::too_many_arguments)]
pub fn verify_final_funding_tx_insured(
    tx: &Transaction,
    insured: &InsuredVaultTerms,
    internal: &XOnlyPublicKey,
    user_inputs: &[FundingInput],
    hp_inputs: &[FundingInput],
    user_change_script: &ScriptBuf,
    hp_change_script: &ScriptBuf,
    user_fee_sats: u64,
    hp_fee_sats: u64,
) -> Result<(), TxError> {
    let expected = funding_psbt_insured(
        insured,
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::terms::{Currency, LeverageClass};
    use crate::tx::{aggregate_internal_key, funding_psbt, funding_txout};
    use bitcoin::hashes::{hash160, sha256d, Hash};
    use bitcoin::sighash::{EcdsaSighashType, SighashCache};
    use bitcoin::{OutPoint, Txid};
    use secp256k1::{PublicKey, Secp256k1, SecretKey};

    fn secret(byte: u8) -> SecretKey {
        let mut b = [0u8; 32];
        b[31] = byte;
        SecretKey::from_byte_array(b).expect("valid test secret")
    }

    fn pk(byte: u8) -> PublicKey {
        PublicKey::from_secret_key(&Secp256k1::new(), &secret(byte))
    }

    /// US$ 10,000 at 90,000, created one week before 1,800,000,000:
    /// the council document's worked example.
    fn terms() -> VaultTerms {
        VaultTerms::new(
            pk(1).serialize(),
            pk(2).serialize(),
            Currency::Usd,
            9_000_000,
            1_000_000,
            1_799_395_200,
        )
        .expect("terms build")
    }

    fn fund_script() -> ScriptBuf {
        let mut script = vec![0x51, 0x20];
        script.extend_from_slice(&pk(9).serialize()[1..]);
        ScriptBuf::from_bytes(script)
    }

    fn insured() -> InsuredVaultTerms {
        InsuredVaultTerms::new(
            terms(),
            "usd-1800000000".to_string(),
            fund_script(),
            604_800,
            300,
            true,
            true,
        )
        .expect("insured terms build")
    }

    fn change_script(tag: u8) -> ScriptBuf {
        ScriptBuf::new_p2wpkh(&bitcoin::WPubkeyHash::from_byte_array([tag; 20]))
    }

    fn wallet_input(tag: u8, vout: u32, sats: u64) -> FundingInput {
        FundingInput {
            outpoint: OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([tag; 32])),
                vout,
            ),
            txout: TxOut {
                value: Amount::from_sat(sats),
                script_pubkey: change_script(tag),
            },
        }
    }

    fn internal() -> XOnlyPublicKey {
        aggregate_internal_key(&pk(1), &pk(2)).expect("aggregate works")
    }

    #[test]
    fn premium_matches_the_ledgers_own_vectors() {
        // Every row computed by fund_l1.epoch_premium_sats (the
        // ledger functions) before this module existed; the Python
        // suite re-checks the binary against fund_l1.py live.
        // (mint, p0, class, epoch s, bps, new, roll) ->
        // (mint slice, stability slice, roll slice, total)
        let cases: &[(
            (u64, u64, LeverageClass, u64, u32, bool, bool),
            (u64, u64, u64, u64),
        )] = &[
            (
                (
                    1_000_000,
                    9_000_000,
                    LeverageClass::TwoX,
                    604_800,
                    300,
                    true,
                    true,
                ),
                (6_667, 1_278, 555, 8_500),
            ),
            (
                (
                    1_000_000,
                    9_000_000,
                    LeverageClass::TwoX,
                    604_800,
                    300,
                    false,
                    true,
                ),
                (0, 1_278, 555, 1_833),
            ),
            (
                (
                    1_000_000,
                    9_000_000,
                    LeverageClass::OnePointFiveX,
                    604_800,
                    300,
                    true,
                    true,
                ),
                (6_667, 1_278, 555, 8_500),
            ),
            (
                (
                    500_000,
                    7_200_000,
                    LeverageClass::TwoX,
                    604_800,
                    300,
                    true,
                    true,
                ),
                (4_167, 799, 347, 5_313),
            ),
            (
                (
                    1_234_567,
                    8_333_333,
                    LeverageClass::TwoX,
                    604_800,
                    517,
                    true,
                    false,
                ),
                (8_889, 2_937, 0, 11_826),
            ),
            (
                (
                    999_999,
                    51_120_000,
                    LeverageClass::TwoX,
                    86_400,
                    800,
                    true,
                    true,
                ),
                (1_174, 85, 97, 1_356),
            ),
            (
                (
                    10_000_000,
                    9_000_000,
                    LeverageClass::TwoX,
                    2_592_000,
                    100,
                    false,
                    false,
                ),
                (0, 18_264, 0, 18_264),
            ),
            (
                (
                    777_777,
                    1_234_567,
                    LeverageClass::OnePointFiveX,
                    604_800,
                    300,
                    true,
                    true,
                ),
                (37_799, 7_249, 3_149, 48_197),
            ),
        ];
        for ((mint, p0, class, epoch, bps, new, roll), want) in cases {
            let t = VaultTerms::new_with_leverage_class(
                pk(1).serialize(),
                pk(2).serialize(),
                Currency::Usd,
                *p0,
                *mint,
                1_799_395_200,
                *class,
            )
            .expect("terms build");
            let premium =
                epoch_premium_sats(&t, *epoch, *bps, *new, *roll).expect("premium computes");
            assert_eq!(
                (
                    premium.mint_fund_sats,
                    premium.stability_fund_sats,
                    premium.roll_fund_sats,
                    premium.total_sats
                ),
                *want,
                "mint {mint} p0 {p0}"
            );
        }
    }

    #[test]
    fn dust_premium_and_bad_fields_refuse_by_name() {
        // The WP5 prototype scale itself: US$ 100 capped collateral
        // earns an 84-sat premium, below dust. Told, not insured.
        let small = VaultTerms::new(
            pk(1).serialize(),
            pk(2).serialize(),
            Currency::Usd,
            9_000_000,
            10_000,
            1_799_395_200,
        )
        .expect("terms build");
        assert_eq!(
            epoch_premium_sats(&small, 604_800, 300, true, true)
                .expect("dust total still computes")
                .total_sats,
            84
        );
        let err = InsuredVaultTerms::new(
            small,
            "usd-x".to_string(),
            fund_script(),
            604_800,
            300,
            true,
            true,
        )
        .expect_err("dust refuses");
        assert!(err.to_string().contains("84 sats is dust"), "{err}");
        for (epoch_id, script, bps) in [
            ("".to_string(), fund_script(), 300),
            ("x".repeat(129), fund_script(), 300),
            ("usd\nx".to_string(), fund_script(), 300),
            ("usd-x".to_string(), change_script(0x33), 300),
            (
                "usd-x".to_string(),
                ScriptBuf::from_bytes(vec![0x51, 0x20, 0xFF]),
                300,
            ),
            ("usd-x".to_string(), fund_script(), 99),
            ("usd-x".to_string(), fund_script(), 1_201),
        ] {
            assert!(
                InsuredVaultTerms::new(terms(), epoch_id, script, 604_800, bps, true, true)
                    .is_err()
            );
        }
        assert!(epoch_premium_sats(&terms(), 0, 300, true, true).is_err());
    }

    #[test]
    fn insured_id_separates_every_insurance_field() {
        let base = insured();
        assert_eq!(base.version(), 2);
        assert_ne!(base.insured_id, base.terms.vault_id);
        let mut other_script = vec![0x51, 0x20];
        other_script.extend_from_slice(&pk(10).serialize()[1..]);
        let variants = [
            (
                "usd-other".to_string(),
                fund_script(),
                604_800,
                300,
                true,
                true,
            ),
            (
                "usd-1800000000".to_string(),
                ScriptBuf::from_bytes(other_script),
                604_800,
                300,
                true,
                true,
            ),
            (
                "usd-1800000000".to_string(),
                fund_script(),
                604_801,
                300,
                true,
                true,
            ),
            (
                "usd-1800000000".to_string(),
                fund_script(),
                604_800,
                301,
                true,
                true,
            ),
            (
                "usd-1800000000".to_string(),
                fund_script(),
                604_800,
                300,
                false,
                true,
            ),
            (
                "usd-1800000000".to_string(),
                fund_script(),
                604_800,
                300,
                true,
                false,
            ),
        ];
        let mut ids = vec![base.insured_id];
        for (epoch_id, script, epoch, bps, new, roll) in variants {
            let v = InsuredVaultTerms::new(terms(), epoch_id, script, epoch, bps, new, roll)
                .expect("variant builds");
            assert_eq!(v.terms.vault_id, base.terms.vault_id, "same vault");
            assert!(!ids.contains(&v.insured_id), "insured ids must not collide");
            ids.push(v.insured_id);
        }
        // An edited record does not validate, whichever field moved.
        let mut edited = base.clone();
        edited.premium.total_sats += 1;
        assert!(edited.validate().is_err());
        let mut edited = base.clone();
        edited.insured_id[0] ^= 1;
        assert!(edited.validate().is_err());
        let mut edited = base;
        edited.stability_rate_bps = 301;
        assert!(edited.validate().is_err());
    }

    #[test]
    fn v1_funding_psbt_is_byte_identical_to_the_base_commit() {
        // Captured at 5cb3f21, before the shared builder learned
        // to carry an output: same terms, inputs, change and fee
        // shares as the insured tests below.
        let psbt = funding_psbt(
            &terms(),
            &internal(),
            &[wallet_input(0x11, 0, 11_200_000)],
            &[wallet_input(0x22, 1, 11_200_000)],
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("v1 builds");
        assert_eq!(
            hex::encode(psbt.serialize()),
            "70736274ff0100c5020000000211111111111111111111111111111111111111111111111111111111111111110000000000ffffffff22222222222222222222222222222222222222222222222222222222222222220100000000ffffffff038e15530100000000225120abe9374e60e4518ffbc619b0dcbd8e56a58a253dcd2afed1f8deb094e0c682ec4559010000000000160014333333333333333333333333333333333333333345590100000000001600144444444444444444444444444444444444444444000000000001011f00e6aa000000000016001411111111111111111111111111111111111111110001011f00e6aa0000000000160014222222222222222222222222222222222222222200000000"
        );
        assert_eq!(
            psbt.unsigned_tx.compute_txid().to_string(),
            "5e6a7e1a16bfc9ff9a2a9f886c5759461382983da28528c538e21afc10433203"
        );
    }

    #[test]
    fn insured_funding_places_the_exact_fee_output_on_the_user() {
        let insured = insured();
        let user_in = wallet_input(0x11, 0, 11_200_000);
        let hp_in = wallet_input(0x22, 1, 11_200_000);
        let psbt = funding_psbt_insured(
            &insured,
            &internal(),
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("insured funding builds");
        let tx = &psbt.unsigned_tx;
        assert_eq!(tx.output.len(), 4);
        assert_eq!(
            tx.output[0],
            funding_txout(&insured.terms, &internal()).expect("vault output"),
            "output 0 is still the class total the CETs spend"
        );
        assert_eq!(tx.output[0].value.to_sat(), 22_222_222);
        assert_eq!(
            tx.output[FUND_FEE_OUTPUT_VOUT as usize].value.to_sat(),
            8_500
        );
        assert_eq!(tx.output[1].script_pubkey, fund_script());
        // The user carried the premium: v1 change 88,389 minus
        // 8,500; the HP change did not move a satoshi.
        assert_eq!(
            tx.output[2].value.to_sat(),
            11_200_000 - 11_111_111 - 8_500 - 500
        );
        assert_eq!(tx.output[3].value.to_sat(), 11_200_000 - 11_111_111 - 500);
        assert_eq!(psbt.fee().expect("fee computes").to_sat(), 1_000);
        // Not the v1 twin's txid: no CET, refund or consolidation
        // pre-signed for one can ever spend the other.
        assert_ne!(
            tx.compute_txid().to_string(),
            "5e6a7e1a16bfc9ff9a2a9f886c5759461382983da28528c538e21afc10433203"
        );
        // A user side short by the premium alone refuses, naming it.
        let short = wallet_input(0x11, 0, 11_111_111 + 500 + 8_499);
        let err = funding_psbt_insured(
            &insured,
            &internal(),
            std::slice::from_ref(&short),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect_err("short by one premium satoshi");
        assert!(
            err.to_string().contains("collateral + fund premium"),
            "{err}"
        );
        // Premium to the vault script or a change script refuses.
        let vault_script = tx.output[0].script_pubkey.clone();
        let to_vault = InsuredVaultTerms::new(
            terms(),
            "usd-1800000000".to_string(),
            vault_script,
            604_800,
            300,
            true,
            true,
        )
        .expect("shape alone cannot know");
        assert!(funding_psbt_insured(
            &to_vault,
            &internal(),
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .is_err());
        assert!(funding_psbt_insured(
            &insured,
            &internal(),
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &fund_script(),
            &change_script(0x44),
            500,
            500,
        )
        .is_err());
    }

    #[test]
    fn secret_free_gates_refuse_a_dropped_shaved_or_redirected_premium() {
        let insured = insured();
        let user_in = wallet_input(0x11, 0, 11_200_000);
        let hp_in = wallet_input(0x22, 1, 11_200_000);
        let build = |insured: &InsuredVaultTerms| {
            funding_psbt_insured(
                insured,
                &internal(),
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
            .expect("builds")
        };
        let verify = |psbt: &Psbt| {
            verify_funding_psbt_insured(
                psbt,
                &insured,
                &internal(),
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
        };
        let agreed = build(&insured);
        assert!(verify(&agreed).is_ok());
        // The v1 twin handed to the v2 gate.
        let v1 = funding_psbt(
            &insured.terms,
            &internal(),
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("v1 builds");
        assert!(verify(&v1).is_err());
        // One premium satoshi shaved into the fee.
        let mut tampered = agreed.clone();
        tampered.unsigned_tx.output[1].value = Amount::from_sat(8_499);
        assert!(verify(&tampered).is_err());
        // Premium redirected to another Taproot script.
        let mut tampered = agreed.clone();
        let mut other = vec![0x51, 0x20];
        other.extend_from_slice(&pk(10).serialize()[1..]);
        tampered.unsigned_tx.output[1].script_pubkey = ScriptBuf::from_bytes(other);
        assert!(verify(&tampered).is_err());
        // A recurring premium where the terms say new.
        let recurring = InsuredVaultTerms::new(
            terms(),
            "usd-1800000000".to_string(),
            fund_script(),
            604_800,
            300,
            false,
            true,
        )
        .expect("recurring builds");
        assert_eq!(recurring.premium.total_sats, 1_833);
        assert!(verify(&build(&recurring)).is_err());
        // A smuggled sighash type, as the v1 gate refuses.
        let mut tampered = agreed;
        tampered.inputs[0].sighash_type =
            Some(bitcoin::sighash::EcdsaSighashType::SinglePlusAnyoneCanPay.into());
        assert!(verify(&tampered).is_err());
    }

    #[test]
    fn final_gate_accepts_the_signed_v2_tx_and_refuses_the_v1_twin() {
        let insured = insured();
        let owned = |sk: &SecretKey, tag: u8, vout: u32, sats: u64| FundingInput {
            outpoint: OutPoint::new(
                Txid::from_raw_hash(sha256d::Hash::from_byte_array([tag; 32])),
                vout,
            ),
            txout: TxOut {
                value: Amount::from_sat(sats),
                script_pubkey: ScriptBuf::new_p2wpkh(&bitcoin::WPubkeyHash::from_byte_array(
                    hash160::Hash::hash(
                        &PublicKey::from_secret_key(&Secp256k1::new(), sk).serialize(),
                    )
                    .to_byte_array(),
                )),
            },
        };
        let (user_sk, hp_sk) = (secret(11), secret(12));
        let user_in = owned(&user_sk, 0x51, 0, 11_200_000);
        let hp_in = owned(&hp_sk, 0x52, 1, 11_200_000);
        let sign = |tx: &mut Transaction| {
            let secp = Secp256k1::new();
            let mut cache = SighashCache::new(&*tx);
            let mut witnesses = Vec::new();
            for (index, (input, sk)) in [(&user_in, &user_sk), (&hp_in, &hp_sk)]
                .into_iter()
                .enumerate()
            {
                let sighash = cache
                    .p2wpkh_signature_hash(
                        index,
                        &input.txout.script_pubkey,
                        input.txout.value,
                        EcdsaSighashType::All,
                    )
                    .expect("BIP 143 sighash");
                let sig = secp.sign_ecdsa(secp256k1::Message::from_digest(*sighash.as_ref()), sk);
                let mut item = sig.serialize_der().to_vec();
                item.push(0x01);
                witnesses.push(bitcoin::Witness::from_slice(&[
                    item,
                    PublicKey::from_secret_key(&secp, sk).serialize().to_vec(),
                ]));
            }
            for (input, witness) in tx.input.iter_mut().zip(witnesses) {
                input.witness = witness;
            }
        };
        let gate = |tx: &Transaction| {
            verify_final_funding_tx_insured(
                tx,
                &insured,
                &internal(),
                std::slice::from_ref(&user_in),
                std::slice::from_ref(&hp_in),
                &change_script(0x33),
                &change_script(0x44),
                500,
                500,
            )
        };
        let mut tx = funding_psbt_insured(
            &insured,
            &internal(),
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("v2 builds")
        .unsigned_tx;
        sign(&mut tx);
        assert!(gate(&tx).is_ok());
        // The same wallets signing the premium away: valid
        // signatures over the v1 twin, refused by equality.
        let mut twin = funding_psbt(
            &insured.terms,
            &internal(),
            std::slice::from_ref(&user_in),
            std::slice::from_ref(&hp_in),
            &change_script(0x33),
            &change_script(0x44),
            500,
            500,
        )
        .expect("v1 builds")
        .unsigned_tx;
        sign(&mut twin);
        assert!(gate(&twin).is_err());
        // A witness stripped after signing refuses too.
        let mut unsigned = tx;
        unsigned.input[0].witness = Default::default();
        assert!(gate(&unsigned).is_err());
    }

    #[test]
    fn fund_script_derives_from_members_python_vector() {
        let hex = |s: &str| -> [u8; 32] {
            let mut out = [0u8; 32];
            for i in 0..32 {
                out[i] = u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap();
            }
            out
        };
        let keys = [
            hex("f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9"),
            hex("2f8bde4d1a07209355b4a7250a5c5128e88b84bddc619ab7cba8d569b240efe4"),
            hex("5cbdf0646e5db4eaa398f365f2ea7a0e3d419b7e0330e39ce92bddedcac4f9bc"),
        ];
        let (script, leaf_hash) = derive_fund_script(&keys).unwrap();
        assert_eq!(
            script.to_hex_string(),
            "51201e0c5c7711cc15ee35486de9f7d1da8a023b9742fb3170ea1f5f002d220241d0"
        );
        assert_eq!(
            leaf_hash,
            hex("5be67d3a64420026668b5e4545e147bf87802c11dc307a71bd7b8121ee006015")
        );
        assert!(verify_fund_script(&keys, &script));
        // One known key wearing the fund's shape refuses.
        let mut own = vec![0x51, 0x20];
        own.extend_from_slice(&keys[0]);
        assert!(!verify_fund_script(&keys, &ScriptBuf::from_bytes(own)));
    }

    #[test]
    fn funding_curve_top_prices_an_epoch() {
        // M2: 975 bp (9,500 bp utilisation) and the 1,200 cap.
        assert_eq!(
            epoch_premium_sats(&terms(), 604_800, 975, true, true)
                .unwrap()
                .total_sats,
            11_377
        );
        assert_eq!(
            epoch_premium_sats(&terms(), 604_800, 1_200, true, true)
                .unwrap()
                .total_sats,
            12_336
        );
        assert!(epoch_premium_sats(&terms(), 604_800, 1_201, true, true).is_err());
    }
}
