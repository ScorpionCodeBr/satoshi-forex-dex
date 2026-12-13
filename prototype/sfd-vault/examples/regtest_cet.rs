//! Regtest rehearsal helper (PHASE1_PLAN.md WP5/WP6): emits the
//! vault funding address and broadcast-ready CET / refund hex for
//! the Python driver in `prototype/regtest/rehearse_wp5.py`, which
//! validates them under real consensus rules on a throwaway
//! regtest node. Test keys only (secrets 1/2 parties, 3/4 oracle
//! and nonce, parity-normalized to even-y). Never mainnet.
//!
//! Usage:
//!   regtest_cet address <usd|eur>
//!   regtest_cet cet <usd|eur> <funding_txid> <vout> <step> <fee_sats> [bad-step]
//!   regtest_cet refund <usd|eur> <funding_txid> <vout> <locktime> <fee_each>
//!   regtest_cet payout-address <user|hp>
//!   regtest_cet roll <cet_txid> <cet_fee_sats> <topup_txid> <topup_vout> <topup_sats>
//!
//! `roll` is the WP6 manual roll of the SATEUR vault at the -30%
//! early-roll trigger (grid step 40): it spends both CET payout
//! outputs plus one HP top-up UTXO (paid to the HP payout address)
//! into the reopened vault's funding output at the attested price,
//! signing each party's key-path inputs with that party's test key.

use bitcoin::consensus::encode::serialize_hex;
use bitcoin::sighash::{Prevouts, SighashCache, TapSighashType};
use bitcoin::{
    absolute::LockTime, transaction::Version, Address, Amount, Network, OutPoint, ScriptBuf,
    Sequence, Transaction, TxIn, TxOut, Txid, Witness,
};
use secp256k1::{Keypair, PublicKey, Secp256k1, SecretKey};
use sfd_vault::{
    adapt_cet_signature_bytes, aggregate_internal_key, cet_payout, complete_cet,
    complete_signed_refund, funding_address, funding_txout, oracle_attestation_secret,
    payout_script_pubkey, presign_all_cets, roll_top_up_sats, sign_refund_tx, tap_tweak, Currency,
    VaultTerms,
};
use std::str::FromStr;

fn secret(byte: u8) -> SecretKey {
    let mut b = [0u8; 32];
    b[31] = byte;
    SecretKey::from_byte_array(b).expect("valid test secret")
}

/// Negate the secret if its pubkey is odd-y, so the compressed form
/// is the even-y (0x02) one the oracle announcement carries.
fn even_y_secret(byte: u8) -> SecretKey {
    let sk = secret(byte);
    let pk = PublicKey::from_secret_key(&Secp256k1::new(), &sk);
    if pk.serialize()[0] == 0x02 {
        sk
    } else {
        sk.negate()
    }
}

fn pubkey(sk: &SecretKey) -> PublicKey {
    PublicKey::from_secret_key(&Secp256k1::new(), sk)
}

/// The secret that spends a party's P2TR payout output: the payout
/// script tweaks the party's x-only key, so an odd-y party key is
/// negated first, then the TapTweak scalar is added.
fn payout_secret(sk: &SecretKey) -> SecretKey {
    let pk = pubkey(sk);
    let base = if pk.serialize()[0] == 0x02 {
        *sk
    } else {
        sk.negate()
    };
    let xonly: [u8; 32] = pk.serialize()[1..].try_into().expect("x-only half");
    let tweak = secp256k1::Scalar::from_be_bytes(tap_tweak(&xonly)).expect("tweak scalar");
    base.add_tweak(&tweak).expect("tweaked secret")
}

fn payout_address(pk: &PublicKey) -> Address {
    let script = payout_script_pubkey(&pk.serialize()).expect("payout script");
    Address::from_script(&script, Network::Regtest).expect("regtest payout address")
}

fn terms(currency: &str) -> VaultTerms {
    let (cur, p0) = match currency {
        "usd" => (Currency::Usd, 9_000_000),
        "eur" => (Currency::Eur, 8_333_333),
        other => panic!("unknown currency {other}"),
    };
    VaultTerms::new(
        pubkey(&secret(1)).serialize(),
        pubkey(&secret(2)).serialize(),
        cur,
        p0,
        10_000,
        1_700_000_000,
    )
    .expect("prototype terms valid")
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let user_sk = secret(1);
    let hp_sk = secret(2);
    let user_pk = pubkey(&user_sk);
    let hp_pk = pubkey(&hp_sk);
    match args[0].as_str() {
        "address" => {
            let t = terms(&args[1]);
            let internal = aggregate_internal_key(&user_pk, &hp_pk).expect("aggregate");
            let addr = funding_address(&internal, Network::Regtest).expect("address");
            println!("address={addr}");
            println!("collateral_sats={}", t.collateral_sats);
            println!("total_sats={}", t.total_sats());
        }
        "cet" => {
            let t = terms(&args[1]);
            let outpoint = OutPoint {
                txid: Txid::from_str(&args[2]).expect("txid"),
                vout: args[3].parse().expect("vout"),
            };
            let step: u32 = args[4].parse().expect("step");
            let fee: u64 = args[5].parse().expect("fee");
            let bad_step: Option<u32> = args.get(6).map(|s| s.parse().expect("bad step"));
            let internal = aggregate_internal_key(&user_pk, &hp_pk).expect("aggregate");
            let funding = funding_txout(&t, &internal).expect("funding txout");
            let oracle_sk = even_y_secret(3);
            let nonce_sk = even_y_secret(4);
            let presigned = presign_all_cets(
                &user_sk,
                &hp_sk,
                &pubkey(&oracle_sk),
                &pubkey(&nonce_sk),
                &t,
                outpoint,
                &funding,
                fee,
                [0x11; 32],
                [0x22; 32],
            )
            .expect("presign whole grid");
            let target = &presigned[step as usize];
            // Attest `bad_step` instead of `step` for the negative
            // control: adapt directly, bypassing complete_cet's
            // guard, so consensus itself must reject the witness.
            let attest_step = bad_step.unwrap_or(step);
            let payout = cet_payout(&t, attest_step).expect("payout");
            let revealed =
                oracle_attestation_secret(&oracle_sk, &nonce_sk, &t, &payout).expect("reveal");
            let tx = if bad_step.is_some() {
                let adapted = adapt_cet_signature_bytes(&target.adaptor_sig, &revealed)
                    .expect("adapt with wrong-step secret");
                let mut tx = target.tx.clone();
                tx.input[0].witness =
                    bitcoin::Witness::from_slice(&[secp256k1::schnorr::Signature::from(
                        adapted.compact(),
                    )
                    .to_byte_array()]);
                tx
            } else {
                complete_cet(target, &funding, &user_pk, &hp_pk, &revealed).expect("complete CET")
            };
            println!("tx_hex={}", serialize_hex(&tx));
            println!("user_sats={}", target.payout.user_sats);
            println!("hp_sats={}", target.payout.hp_sats - target.fee_sats);
            println!("fee_sats={}", target.fee_sats);
            println!("price_cents={}", target.payout.price_cents);
        }
        "refund" => {
            let t = terms(&args[1]);
            let outpoint = OutPoint {
                txid: Txid::from_str(&args[2]).expect("txid"),
                vout: args[3].parse().expect("vout"),
            };
            let locktime: u32 = args[4].parse().expect("locktime");
            let fee_each: u64 = args[5].parse().expect("fee each");
            let internal = aggregate_internal_key(&user_pk, &hp_pk).expect("aggregate");
            let funding = funding_txout(&t, &internal).expect("funding txout");
            let (tx, sig) = sign_refund_tx(
                &user_sk, &hp_sk, &t, outpoint, &funding, locktime, fee_each, fee_each, [0x33; 32],
                [0x44; 32],
            )
            .expect("sign refund");
            // Verify-then-witness, never hand-attached: the same gate
            // a receiving party runs before funding.
            let tx = complete_signed_refund(
                &tx, &sig, &t, outpoint, &funding, locktime, fee_each, fee_each,
            )
            .expect("complete verified refund");
            println!("tx_hex={}", serialize_hex(&tx));
            println!("each_sats={}", t.collateral_sats - fee_each);
        }
        "payout-address" => {
            let pk = match args[1].as_str() {
                "user" => user_pk,
                "hp" => hp_pk,
                other => panic!("unknown party {other}"),
            };
            println!("address={}", payout_address(&pk));
        }
        "roll" => {
            // WP6: SATEUR settled at step 40 (-30%, P1 = 5,833,333
            // cents); reopen at P1. Inputs: user CET output (vout 0),
            // HP CET output (vout 1, net of the CET fee), and the HP
            // top-up UTXO. Output: the new vault's funding output.
            let t = terms("eur");
            let cet_txid = Txid::from_str(&args[1]).expect("cet txid");
            let cet_fee: u64 = args[2].parse().expect("cet fee");
            let topup_outpoint = OutPoint {
                txid: Txid::from_str(&args[3]).expect("topup txid"),
                vout: args[4].parse().expect("topup vout"),
            };
            let topup_sats: u64 = args[5].parse().expect("topup sats");
            let payout = cet_payout(&t, 40).expect("step 40 payout");
            let user_in = payout.user_sats;
            let hp_in = payout.hp_sats - cet_fee;
            let reopened = VaultTerms::new(
                user_pk.serialize(),
                hp_pk.serialize(),
                Currency::Eur,
                payout.price_cents,
                t.mint_cents,
                t.created_at + 604_800,
            )
            .expect("reopened terms valid");
            let internal = aggregate_internal_key(&user_pk, &hp_pk).expect("aggregate");
            let funding = funding_txout(&reopened, &internal).expect("funding txout");
            let new_total = reopened.total_sats();
            let fee = user_in + hp_in + topup_sats - new_total;
            assert!(fee > 0, "roll fee must be positive, got {fee}");
            let user_script: ScriptBuf =
                payout_script_pubkey(&user_pk.serialize()).expect("user payout script");
            let hp_script: ScriptBuf =
                payout_script_pubkey(&hp_pk.serialize()).expect("hp payout script");
            let prevouts = vec![
                TxOut {
                    value: Amount::from_sat(user_in),
                    script_pubkey: user_script,
                },
                TxOut {
                    value: Amount::from_sat(hp_in),
                    script_pubkey: hp_script.clone(),
                },
                TxOut {
                    value: Amount::from_sat(topup_sats),
                    script_pubkey: hp_script,
                },
            ];
            let input = |outpoint: OutPoint| TxIn {
                previous_output: outpoint,
                script_sig: ScriptBuf::new(),
                sequence: Sequence::MAX,
                witness: Witness::new(),
            };
            let mut tx = Transaction {
                version: Version::TWO,
                lock_time: LockTime::ZERO,
                input: vec![
                    input(OutPoint {
                        txid: cet_txid,
                        vout: 0,
                    }),
                    input(OutPoint {
                        txid: cet_txid,
                        vout: 1,
                    }),
                    input(topup_outpoint),
                ],
                output: vec![funding],
            };
            let secp = Secp256k1::new();
            let signers = [
                payout_secret(&user_sk),
                payout_secret(&hp_sk),
                payout_secret(&hp_sk),
            ];
            let mut cache = SighashCache::new(&tx);
            let mut witnesses = Vec::new();
            for (i, sk) in signers.iter().enumerate() {
                let sighash = cache
                    .taproot_key_spend_signature_hash(
                        i,
                        &Prevouts::All(&prevouts),
                        TapSighashType::Default,
                    )
                    .expect("roll sighash");
                let keypair = Keypair::from_secret_key(&secp, sk);
                let sig = secp.sign_schnorr(sighash.as_ref(), &keypair);
                witnesses.push(Witness::from_slice(&[sig.to_byte_array()]));
            }
            for (input, witness) in tx.input.iter_mut().zip(witnesses) {
                input.witness = witness;
            }
            println!("tx_hex={}", serialize_hex(&tx));
            println!("price_cents={}", payout.price_cents);
            println!("user_in_sats={user_in}");
            println!("hp_in_sats={hp_in}");
            println!(
                "gross_top_up_sats={}",
                roll_top_up_sats(&t, payout.price_cents)
            );
            println!("new_collateral_sats={}", reopened.collateral_sats);
            println!("new_total_sats={new_total}");
            println!("user_excess_sats={}", user_in - reopened.collateral_sats);
            println!("fee_sats={fee}");
        }
        other => panic!("unknown command {other}"),
    }
}
