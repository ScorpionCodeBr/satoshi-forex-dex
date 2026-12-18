//! SFD Phase 1 vault crate (PHASE1_PLAN.md WP2).
//!
//! Integer-satoshi implementation of the vault terms (WHITEPAPER.md
//! section 3.3) and the CET payout grid for both prototype vaults —
//! SATUSD (US$ 100 at BTC/USD 90,000) and SATEUR (EUR 100 at BTC/EUR
//! 83,333.33). The Python simulation (`simulate.py`) is the reference:
//! every payout here must match `settle()` within 1 satoshi. All money
//! math is integer arithmetic in cents (prices, notional, in the vault
//! currency) and satoshis (collateral); no floats.
//!
//! Signet only. No mainnet transaction, no real BTC, no token.

pub mod adaptor;
pub mod cet;
pub mod cohort;
pub mod cohort_tx;
pub mod early_settle;
pub mod early_wire;
pub mod fund_fee;
pub mod grid_v2;
pub mod keys;
pub mod oracle_set;
pub mod terms;
pub mod tx;

pub use adaptor::{
    adapt_cet_signature, adapt_cet_signature_bytes, cet_message, oracle_adaptor_point,
    oracle_attestation_secret, oracle_outcome_adaptor_point, reveal_oracle_secret,
    sign_cet_adaptor, verify_cet_adaptor, verify_cet_adaptor_point, verify_cet_signature,
    AdaptorError,
};
pub use cet::{
    all_cets, cet_for_price, cet_payout, is_tail_step, roll_top_up_sats, settle_sats, CetPayout,
    CET_COUNT, CET_STEP_BPS, GRID_COUNT, TAIL_ABOVE_CAP_STEP, TAIL_BELOW_FLOOR_STEP, TAIL_COUNT,
};
pub use cohort_tx::{
    aggregate_cohort_signatures, begin_cohort_signing, complete_cohort_cet,
    decode_cohort_partial_signatures, decode_cohort_presigned_setup, decode_cohort_pubnonces,
    encode_cohort_partial_signatures, encode_cohort_presigned_setup, encode_cohort_pubnonces,
    presign_cohort_setup, verify_cohort_presigned_setup, verify_completed_cohort_cet,
    verify_presigned_cohort_cets, CohortPartialSignatures, CohortPresignedSetup, CohortPubNonces,
    CohortSet, CohortSetupParameters, CohortSigningSession, CohortTierAnnouncement,
    PresignedCohortCet, COHORT_DAY_SECONDS, COHORT_ENCODING_MAGIC, COHORT_ENCODING_VERSION,
    COHORT_MIN_LEAD_DAYS,
};
pub use early_settle::{
    complete_early_cet, early_outcome_message, early_threshold_outcomes, early_trigger_edges,
    early_trigger_steps, is_trigger_step, presign_early_cets, verify_presigned_early_cets,
    EarlyOutcome, PresignedEarlyCet,
};
pub use early_wire::{
    aggregate_early_signatures, begin_early_signing, decode_early_partial_signatures,
    decode_early_presigned, decode_early_pubnonces, early_encoded_len, early_plan_id,
    encode_early_partial_signatures, encode_early_presigned, encode_early_pubnonces,
    pad_early_message, unpad_early_message, EarlyPartialSignatures, EarlyPubNonces,
    EarlySetupParameters, EarlySigningSession, EARLY_ENCODING_MAGIC, EARLY_ENCODING_VERSION,
    EARLY_KIND_PARTIALS, EARLY_KIND_PRESIGNED, EARLY_KIND_PUBNONCES, EARLY_PADDED_ROWS_1_5X,
    EARLY_PADDED_ROWS_2X,
};
pub use fund_fee::{
    derive_fund_script, epoch_premium_sats, funding_psbt_insured, verify_fund_script, insured_vault_id, verify_final_funding_tx_insured,
    verify_funding_psbt_insured, EpochPremium, InsuredVaultTerms, FUND_FEE_OUTPUT_VOUT,
    INSURED_TERMS_VERSION,
};
pub use keys::{aggregate_keys, KeyAggError};
pub use oracle_set::{
    tier_cet_locktime, OracleSet, OracleTier, TierAnnouncement, NORMAL_CET_DELAY_SECONDS,
    ORACLE_PARTICIPANTS,
};
pub use terms::{
    Currency, GridVersion, LeverageClass, VaultTerms, MONEY_CAP_SATS, RANGE_MAX_BPS, RANGE_MIN_BPS,
    REFUND_LOCKTIME_MAX_DELAY_SECONDS, REFUND_LOCKTIME_MIN_GRACE_SECONDS,
};
pub use tx::{
    aggregate_internal_key, aggregate_oracle_set_signatures, aggregate_vault_signatures,
    begin_oracle_set_signing, begin_vault_signing, cet_effective_fee_sats, cet_sighash, cet_tx,
    cet_tx_with_locktime, complete_cet, complete_oracle_set_cet, complete_signed_refund,
    decode_oracle_set_partial_signatures, decode_oracle_set_presigned_setup,
    decode_oracle_set_pubnonces, decode_presigned_setup, decode_vault_partial_signatures,
    decode_vault_pubnonces, encode_oracle_set_partial_signatures,
    encode_oracle_set_presigned_setup, encode_oracle_set_pubnonces, encode_presigned_setup,
    encode_vault_partial_signatures, encode_vault_pubnonces, funding_address, funding_psbt,
    funding_txout, p2tr_script_pubkey, payout_script_pubkey, presign_all_cets,
    presign_oracle_set_cets, refund_tx, roll_tx, roll_withdraw_tx, sign_cet_tx_adaptor,
    sign_cet_tx_adaptor_point, sign_refund_tx, sign_roll_as_party, sign_roll_tx,
    sign_roll_withdraw_as_party, sign_roll_withdraw_tx, tap_tweak, taproot_output_key,
    taproot_output_key_manual, tweaked_aggregate_pubkey, verify_completed_cet,
    verify_completed_cet_pair, verify_completed_cet_roll_pair, verify_completed_oracle_set_cet,
    verify_completed_refund, verify_completed_refund_pair, verify_final_funding_setup_pair,
    verify_final_funding_setup_pair_fresh, verify_final_funding_tx, verify_final_funding_tx_pair,
    verify_funding_psbt, verify_funding_psbt_pair, verify_funding_psbt_setup_pair,
    verify_funding_psbt_setup_pair_fresh, verify_presigned_cets, verify_presigned_oracle_set_cets,
    verify_presigned_setup_pair, verify_presigned_setup_pair_fresh, verify_pubnonce_pair,
    verify_pubnonce_pair_fresh, verify_signed_refund, verify_signed_roll, verify_signed_roll_pair,
    verify_signed_roll_setup_pair, verify_signed_roll_setup_pair_fresh,
    verify_signed_roll_withdraw, FundingInput, OracleSetPartialSignatures, OracleSetPresignedSetup,
    OracleSetPubNonces, OracleSetSigningSession, PresignedCet, PresignedSetup, RollParty, TxError,
    VaultCetPlan, VaultFundingPlan, VaultPartialSignatures, VaultPubNonces, VaultRefundPlan,
    VaultRollPlan, VaultSigningSession, P2TR_DUST_SATS,
};
