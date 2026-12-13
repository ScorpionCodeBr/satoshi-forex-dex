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

use bitcoin::consensus::encode::serialize_hex;
use bitcoin::{Network, OutPoint, Txid};
use secp256k1::{PublicKey, Secp256k1, SecretKey};
use sfd_vault::{
    adapt_cet_signature_bytes, aggregate_internal_key, cet_payout, complete_cet, funding_address,
    funding_txout, oracle_attestation_secret, presign_all_cets, sign_refund_tx, Currency,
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
            let (mut tx, sig) = sign_refund_tx(
                &user_sk, &hp_sk, &t, outpoint, &funding, locktime, fee_each, fee_each, [0x33; 32],
                [0x44; 32],
            )
            .expect("sign refund");
            tx.input[0].witness = bitcoin::Witness::from_slice(&[
                secp256k1::schnorr::Signature::from(sig.compact()).to_byte_array(),
            ]);
            println!("tx_hex={}", serialize_hex(&tx));
            println!("each_sats={}", t.collateral_sats - fee_each);
        }
        other => panic!("unknown command {other}"),
    }
}
