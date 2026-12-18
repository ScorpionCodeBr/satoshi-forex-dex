//! Grid v2 regtest helper (cycle 3, `docs/early-v2-edge-council.md`):
//! the SATUSD prototype vault on the geometric grid, either class,
//! spent two ways by `prototype/regtest/rehearse_grid_v2.py` -- the
//! maturity threshold CET near the 1.5x floor (both tier grids
//! pre-signed and gated whole under external DKG points) and the
//! unilateral early CET at the 2x trigger edge step 73 (the whole
//! 170-outcome plan pre-signed and gated). No oracle secret exists
//! on this side; the public reveal travels on stdin, never argv.
//! `raw-adapt` bypasses the completion guard for the negative
//! controls, so consensus itself refuses a wrong-step secret.
//! Test party keys only (secrets 1/2). Never mainnet.
//!
//! Usage:
//!   grid_v2_cet info <2x|1.5x> <step>
//!   grid_v2_cet tier <2x|1.5x> <normal|stress> <txid> <vout> <step>
//!       <fee> <event_id> <announced_at> <normal_oracle> <normal_nonce>
//!       <stress_oracle> <stress_nonce> [raw-adapt]  (reveal on stdin)
//!   grid_v2_cet early <2x|1.5x> <txid> <vout> <step> <fee> <starts_at>
//!       <oracle_hex> <nonce_hex> [raw-adapt]        (reveal on stdin)

use std::io::Read;
use std::str::FromStr;

use bitcoin::consensus::encode::serialize_hex;
use bitcoin::{Network, OutPoint, Txid};
use secp256k1::{PublicKey, Secp256k1, SecretKey};
use sfd_vault::{
    adapt_cet_signature_bytes, aggregate_internal_key, cet_payout, complete_early_cet,
    complete_oracle_set_cet, early_threshold_outcomes, funding_address, funding_txout,
    presign_early_cets, presign_oracle_set_cets, verify_completed_oracle_set_cet,
    verify_presigned_early_cets, verify_presigned_oracle_set_cets, Currency, GridVersion,
    LeverageClass, OracleSet, OracleTier, TierAnnouncement, VaultTerms,
};

fn secret(byte: u8) -> SecretKey {
    let mut b = [0u8; 32];
    b[31] = byte;
    SecretKey::from_byte_array(b).expect("valid test secret")
}

fn pk(sk: &SecretKey) -> PublicKey {
    PublicKey::from_secret_key(&Secp256k1::new(), sk)
}

fn class(name: &str) -> LeverageClass {
    match name {
        "2x" => LeverageClass::TwoX,
        "1.5x" => LeverageClass::OnePointFiveX,
        other => panic!("unknown leverage class {other}"),
    }
}

fn terms(name: &str) -> VaultTerms {
    VaultTerms::new_with_class_and_grid(
        pk(&secret(1)).serialize(),
        pk(&secret(2)).serialize(),
        Currency::Usd,
        9_000_000,
        10_000,
        1_700_000_000,
        class(name),
        GridVersion::V2Geometric,
    )
    .expect("prototype v2 terms valid")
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

fn reveal() -> [u8; 32] {
    let mut text = String::new();
    std::io::stdin().read_to_string(&mut text).unwrap();
    hex_bytes(&text, "reveal")
}

fn raw_adapted(
    tx: &bitcoin::Transaction,
    sig: &musig2::AdaptorSignature,
    reveal: &[u8; 32],
) -> bitcoin::Transaction {
    let adapted = adapt_cet_signature_bytes(sig, reveal).expect("raw adapt produces bytes");
    let mut tx = tx.clone();
    let sig: [u8; 64] = secp256k1::schnorr::Signature::from(adapted.compact()).to_byte_array();
    tx.input[0].witness = bitcoin::Witness::from_slice(&[sig]);
    tx
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let t = terms(&args[2]);
    let internal = aggregate_internal_key(&pk(&secret(1)), &pk(&secret(2))).unwrap();
    match args.get(1).map(String::as_str) {
        Some("info") => {
            let step: u32 = args[3].parse().expect("step");
            let row = cet_payout(&t, step).expect("step has a row");
            println!(
                "address={}",
                funding_address(&internal, Network::Regtest).unwrap()
            );
            println!("vault_id={}", to_hex(&t.vault_id));
            println!("total_sats={}", t.total_sats());
            println!("maturity={}", t.maturity);
            println!("created_at={}", t.created_at);
            println!("price_bps={}", row.price_bps);
            println!("price_cents={}", row.price_cents);
            println!("user_sats={}", row.user_sats);
            println!("hp_sats={}", row.hp_sats);
        }
        Some("tier") => {
            let tier = match args[3].as_str() {
                "normal" => OracleTier::Normal,
                "stress" => OracleTier::Stress,
                other => panic!("unknown tier {other}"),
            };
            let outpoint = OutPoint::new(
                Txid::from_str(&args[4]).expect("txid"),
                args[5].parse().expect("vout"),
            );
            let step: u32 = args[6].parse().expect("step");
            let fee: u64 = args[7].parse().expect("fee");
            let raw = args.get(14).map(String::as_str) == Some("raw-adapt");
            let set = OracleSet::new_with_class_and_grid(
                args[8].clone(),
                t.vault_id,
                t.currency,
                t.maturity,
                args[9].parse().expect("announced_at"),
                TierAnnouncement {
                    tier: OracleTier::Normal,
                    oracle_pubkey: hex_bytes(&args[10], "normal oracle"),
                    nonce_pubkey: hex_bytes(&args[11], "normal nonce"),
                },
                TierAnnouncement {
                    tier: OracleTier::Stress,
                    oracle_pubkey: hex_bytes(&args[12], "stress oracle"),
                    nonce_pubkey: hex_bytes(&args[13], "stress nonce"),
                },
                t.leverage_class,
                t.grid_version,
            )
            .expect("external v2 oracle set valid");
            let reveal = reveal();
            let txout = funding_txout(&t, &internal).unwrap();
            let (normal, stress) = presign_oracle_set_cets(
                &secret(1),
                &secret(2),
                &set,
                &t,
                outpoint,
                &txout,
                fee,
                [31; 32],
                [32; 32],
            )
            .expect("presign both v2 tier grids");
            verify_presigned_oracle_set_cets(&normal, &stress, &set, &t, outpoint, &txout, fee)
                .expect("secret-free presigned-grid verification");
            let grid = match tier {
                OracleTier::Normal => &normal,
                OracleTier::Stress => &stress,
            };
            let target = &grid[step as usize];
            println!("outcomes={}", grid.len());
            println!("oracle_set_id={}", set.oracle_set_id_hex());
            println!("adaptor_point={}", to_hex(&target.adaptor_point));
            println!("locktime={}", target.tx.lock_time.to_consensus_u32());
            let done = if raw {
                raw_adapted(&target.tx, &target.adaptor_sig, &reveal)
            } else {
                let tx =
                    complete_oracle_set_cet(target, &set, tier, &t, outpoint, &txout, fee, &reveal)
                        .expect("complete v2 tier CET");
                verify_completed_oracle_set_cet(&tx, &set, tier, &t, step, outpoint, &txout, fee)
                    .expect("secret-free completed-CET verification");
                tx
            };
            println!("tx_hex={}", serialize_hex(&done));
        }
        Some("early") => {
            let outpoint = OutPoint::new(
                Txid::from_str(&args[3]).expect("txid"),
                args[4].parse().expect("vout"),
            );
            let step: u64 = args[5].parse().expect("step");
            let fee: u64 = args[6].parse().expect("fee");
            let starts_at: u64 = args[7].parse().expect("starts_at");
            let oracle = PublicKey::from_slice(&hex_bytes::<33>(&args[8], "oracle")).unwrap();
            let nonce = PublicKey::from_slice(&hex_bytes::<33>(&args[9], "nonce")).unwrap();
            let raw = args.get(10).map(String::as_str) == Some("raw-adapt");
            let reveal = reveal();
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
                [33; 32],
                [34; 32],
            )
            .unwrap();
            verify_presigned_early_cets(&presigned, &t, &outcomes, outpoint, &txout, fee).unwrap();
            let cet = presigned
                .iter()
                .find(|c| c.outcome.id == step)
                .expect("step is in the v2 early outcome set");
            println!("outcomes={}", outcomes.len());
            println!("adaptor_point={}", to_hex(&cet.outcome.adaptor_point));
            println!("locktime={}", cet.outcome.locktime);
            let done = if raw {
                raw_adapted(&cet.tx, &cet.adaptor_sig, &reveal)
            } else {
                complete_early_cet(cet, &t, outpoint, &txout, fee, &reveal).unwrap()
            };
            println!("tx_hex={}", serialize_hex(&done));
        }
        _ => panic!("usage: grid_v2_cet info|tier|early ..."),
    }
}
