//! Early-settlement regtest helper (C8 remainder 2): the SATUSD 2x
//! prototype vault, its per-vault first-passage plan pre-signed and
//! gated whole, one CET completed from a threshold reveal on stdin.
//! The oracle points come from the real 6-of-7 DKGs in
//! `prototype/oracle/early_settlement.py`; no oracle secret exists
//! on this side, and the public reveal travels on stdin, never argv.
//! `raw-adapt` bypasses the completion guard for the negative
//! control, so consensus itself refuses a wrong-step secret.
//! Test party keys only (secrets 1/2). Never mainnet.
//!
//! Usage:
//!   early_cet info <step>
//!   early_cet cet <funding_txid> <vout> <step> <fee> <starts_at>
//!       <oracle_hex> <nonce_hex> [raw-adapt]   (reveal hex on stdin)
//!   early_cet generic <funding_txid> <vout> <id> <fee> [raw-adapt]
//!       (stdin: reveal hex, then one CSV row an outcome --
//!       id,locktime,price_cents,user_sats,hp_sats,adaptor_hex --
//!       the cohort checkpoint plan built in Python; the whole plan
//!       is pre-signed and gated here, never just the spent row)

use std::io::Read;
use std::str::FromStr;

use bitcoin::consensus::encode::serialize_hex;
use bitcoin::{Network, OutPoint, Txid};
use secp256k1::{PublicKey, Secp256k1, SecretKey};
use sfd_vault::{
    adapt_cet_signature_bytes, aggregate_internal_key, cet_payout, complete_early_cet,
    early_threshold_outcomes, funding_address, funding_txout, presign_early_cets,
    verify_presigned_early_cets, CetPayout, Currency, EarlyOutcome, VaultTerms,
};

fn secret(byte: u8) -> SecretKey {
    let mut b = [0u8; 32];
    b[31] = byte;
    SecretKey::from_byte_array(b).expect("valid test secret")
}

fn pk(sk: &SecretKey) -> PublicKey {
    PublicKey::from_secret_key(&Secp256k1::new(), sk)
}

fn terms() -> VaultTerms {
    VaultTerms::new(
        pk(&secret(1)).serialize(),
        pk(&secret(2)).serialize(),
        Currency::Usd,
        9_000_000,
        10_000,
        1_700_000_000,
    )
    .expect("prototype terms valid")
}

fn hex_bytes<const N: usize>(text: &str, what: &str) -> [u8; N] {
    let text = text.trim();
    assert_eq!(text.len(), 2 * N, "{what} must be {N} bytes hex");
    let mut out = [0u8; N];
    for (i, byte) in out.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&text[2 * i..2 * i + 2], 16)
            .unwrap_or_else(|_| panic!("{what} is not hex"));
    }
    out
}

fn to_hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let t = terms();
    match args.get(1).map(String::as_str) {
        Some("info") => {
            let step: u32 = args[2].parse().expect("step");
            let row = cet_payout(&t, step).expect("step has a row");
            let internal = aggregate_internal_key(&pk(&secret(1)), &pk(&secret(2))).unwrap();
            println!(
                "address={}",
                funding_address(&internal, Network::Regtest).unwrap()
            );
            println!("vault_id={}", to_hex(&t.vault_id));
            println!("total_sats={}", t.total_sats());
            println!("maturity={}", t.maturity);
            println!("created_at={}", t.created_at);
            println!("user_sats={}", row.user_sats);
            println!("hp_sats={}", row.hp_sats);
            println!("price_cents={}", row.price_cents);
        }
        Some("cet") => {
            let outpoint = OutPoint::new(
                Txid::from_str(&args[2]).expect("txid"),
                args[3].parse().expect("vout"),
            );
            let step: u64 = args[4].parse().expect("step");
            let fee: u64 = args[5].parse().expect("fee");
            let starts_at: u64 = args[6].parse().expect("starts_at");
            let oracle = PublicKey::from_slice(&hex_bytes::<33>(&args[7], "oracle")).unwrap();
            let nonce = PublicKey::from_slice(&hex_bytes::<33>(&args[8], "nonce")).unwrap();
            let raw_adapt = args.get(9).map(String::as_str) == Some("raw-adapt");
            let mut reveal_hex = String::new();
            std::io::stdin().read_to_string(&mut reveal_hex).unwrap();
            let reveal = hex_bytes::<32>(&reveal_hex, "reveal");

            let internal = aggregate_internal_key(&pk(&secret(1)), &pk(&secret(2))).unwrap();
            let txout = funding_txout(&t, &internal).unwrap();
            let outcomes = early_threshold_outcomes(&t, &oracle, &nonce, starts_at).unwrap();
            let presigned = presign_early_cets(
                &secret(1),
                &secret(2),
                &t,
                &outcomes,
                outpoint,
                &txout,
                fee,
                [21; 32],
                [22; 32],
            )
            .unwrap();
            verify_presigned_early_cets(&presigned, &t, &outcomes, outpoint, &txout, fee).unwrap();
            let cet = presigned
                .iter()
                .find(|c| c.outcome.id == step)
                .expect("step is in the early outcome set");
            println!("outcomes={}", outcomes.len());
            println!("adaptor_point={}", to_hex(&cet.outcome.adaptor_point));
            println!("locktime={}", cet.outcome.locktime);
            let done = if raw_adapt {
                let adapted = adapt_cet_signature_bytes(&cet.adaptor_sig, &reveal)
                    .expect("raw adapt produces bytes");
                let mut tx = cet.tx.clone();
                let sig: [u8; 64] =
                    secp256k1::schnorr::Signature::from(adapted.compact()).to_byte_array();
                tx.input[0].witness = bitcoin::Witness::from_slice(&[sig]);
                tx
            } else {
                complete_early_cet(cet, &t, outpoint, &txout, fee, &reveal).unwrap()
            };
            println!("tx_hex={}", serialize_hex(&done));
        }

        Some("generic") => {
            let outpoint = OutPoint::new(
                Txid::from_str(&args[2]).expect("txid"),
                args[3].parse().expect("vout"),
            );
            let id: u64 = args[4].parse().expect("id");
            let fee: u64 = args[5].parse().expect("fee");
            let raw_adapt = args.get(6).map(String::as_str) == Some("raw-adapt");
            let mut input = String::new();
            std::io::stdin().read_to_string(&mut input).unwrap();
            let mut lines = input.lines().filter(|l| !l.trim().is_empty());
            let reveal = hex_bytes::<32>(lines.next().expect("reveal line"), "reveal");
            let outcomes: Vec<EarlyOutcome> = lines
                .map(|line| {
                    let f: Vec<&str> = line.trim().split(',').collect();
                    assert_eq!(f.len(), 6, "generic row has six fields: {line}");
                    EarlyOutcome {
                        id: f[0].parse().expect("row id"),
                        locktime: f[1].parse().expect("row locktime"),
                        // A cohort row is not a grid step: step/bps
                        // carry no meaning here and stay zero, so
                        // nothing downstream can read a step price
                        // out of a bucket row. The price is the
                        // bucket representative Python judged.
                        payout: CetPayout {
                            step: 0,
                            price_bps: 0,
                            price_cents: f[2].parse().expect("row price"),
                            user_sats: f[3].parse().expect("row user"),
                            hp_sats: f[4].parse().expect("row hp"),
                        },
                        adaptor_point: hex_bytes::<33>(f[5], "adaptor"),
                    }
                })
                .collect();
            let internal = aggregate_internal_key(&pk(&secret(1)), &pk(&secret(2))).unwrap();
            let txout = funding_txout(&t, &internal).unwrap();
            let presigned = presign_early_cets(
                &secret(1),
                &secret(2),
                &t,
                &outcomes,
                outpoint,
                &txout,
                fee,
                [23; 32],
                [24; 32],
            )
            .unwrap();
            verify_presigned_early_cets(&presigned, &t, &outcomes, outpoint, &txout, fee).unwrap();
            let cet = presigned
                .iter()
                .find(|c| c.outcome.id == id)
                .expect("id is in the generic plan");
            println!("outcomes={}", outcomes.len());
            println!("adaptor_point={}", to_hex(&cet.outcome.adaptor_point));
            println!("locktime={}", cet.outcome.locktime);
            let done = if raw_adapt {
                let adapted = adapt_cet_signature_bytes(&cet.adaptor_sig, &reveal)
                    .expect("raw adapt produces bytes");
                let mut tx = cet.tx.clone();
                let sig: [u8; 64] =
                    secp256k1::schnorr::Signature::from(adapted.compact()).to_byte_array();
                tx.input[0].witness = bitcoin::Witness::from_slice(&[sig]);
                tx
            } else {
                complete_early_cet(cet, &t, outpoint, &txout, fee, &reveal).unwrap()
            };
            println!("tx_hex={}", serialize_hex(&done));
        }
        _ => panic!("usage: early_cet info <step> | cet ... | generic ..."),
    }
}
