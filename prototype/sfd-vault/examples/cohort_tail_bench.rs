//! Measured cost of one cohort vault setup, for the cohort-tail
//! council (`docs/cohort-tail-council.md`): real two-party MuSig2
//! pre-signing of both tiers plus the refund, the secret-free
//! receiving gate, and the encoded storage size, on the prototype
//! USD vault with the test keys of `cohort_tx`'s own tests.
//!
//! Run in release; debug numbers say nothing about a wallet:
//! `cargo run --offline --release --example cohort_tail_bench`
//!
//! Test keys only. No mainnet, no real funds.

use std::time::Instant;

use bitcoin::hashes::Hash;
use bitcoin::OutPoint;
use secp256k1::{PublicKey, Secp256k1, SecretKey};
use sfd_vault::cohort_tx::CohortTierAnnouncement;
use sfd_vault::{
    encode_cohort_presigned_setup, presign_cohort_setup, verify_cohort_presigned_setup,
    CohortSet, CohortSetupParameters, Currency, LeverageClass, OracleTier, VaultTerms,
    COHORT_DAY_SECONDS,
};

const MATURITY: u64 = 1_799_712_000;

fn secret(n: u8) -> SecretKey {
    let mut b = [0u8; 32];
    b[31] = n;
    SecretKey::from_byte_array(b).unwrap()
}

fn even_secret(n: u8) -> SecretKey {
    let mut sk = secret(n);
    if PublicKey::from_secret_key(&Secp256k1::new(), &sk).serialize()[0] != 0x02 {
        sk = sk.negate();
    }
    sk
}

fn pk(sk: &SecretKey) -> [u8; 33] {
    PublicKey::from_secret_key(&Secp256k1::new(), sk).serialize()
}

/// Process CPU seconds (user+system, /proc/self/stat): the honest
/// unit on a shared machine, where wall clock measures neighbours.
fn cpu_secs() -> f64 {
    let stat = std::fs::read_to_string("/proc/self/stat").unwrap_or_default();
    let fields: Vec<&str> = stat.rsplit(") ").next().unwrap_or("").split_whitespace().collect();
    // After the comm field, utime/stime are fields 12/13 (0-based
    // here), in clock ticks; 100 ticks per second on Linux.
    let ticks: u64 = fields
        .get(11)
        .and_then(|v| v.parse::<u64>().ok())
        .unwrap_or(0)
        + fields
            .get(12)
            .and_then(|v| v.parse::<u64>().ok())
            .unwrap_or(0);
    ticks as f64 / 100.0
}

fn main() {
    let set = CohortSet::new(
        Currency::Usd,
        MATURITY,
        CohortTierAnnouncement {
            tier: OracleTier::Normal,
            oracle_pubkey: pk(&even_secret(3)),
            nonce_pubkey: pk(&even_secret(4)),
            announced_at: MATURITY - 9 * COHORT_DAY_SECONDS,
        },
        CohortTierAnnouncement {
            tier: OracleTier::Stress,
            oracle_pubkey: pk(&even_secret(5)),
            nonce_pubkey: pk(&even_secret(6)),
            announced_at: MATURITY - 9 * COHORT_DAY_SECONDS + 7,
        },
    )
    .unwrap();
    let params = CohortSetupParameters {
        funding_outpoint: OutPoint {
            txid: bitcoin::Txid::from_byte_array([7u8; 32]),
            vout: 1,
        },
        cet_fee_sats: 200,
        refund_locktime: (MATURITY + COHORT_DAY_SECONDS) as u32,
        refund_user_fee_sats: 100,
        refund_hp_fee_sats: 100,
    };
    for (name, class) in [
        ("2x", LeverageClass::TwoX),
        ("1.5x", LeverageClass::OnePointFiveX),
    ] {
        let terms = VaultTerms::new_with_leverage_class(
            pk(&secret(1)),
            pk(&secret(2)),
            Currency::Usd,
            9_000_000,
            10_000,
            MATURITY - 604_800,
            class,
        )
        .unwrap();
        let (t0, c0) = (Instant::now(), cpu_secs());
        let setup = presign_cohort_setup(
            &secret(1),
            &secret(2),
            &set,
            &terms,
            &params,
            [11u8; 32],
            [22u8; 32],
        )
        .expect("cohort setup");
        let presign = t0.elapsed();
        let presign_cpu = cpu_secs() - c0;
        let (t0, c0) = (Instant::now(), cpu_secs());
        verify_cohort_presigned_setup(&setup, &set, &terms).expect("receiving gate");
        let verify = t0.elapsed();
        let verify_cpu = cpu_secs() - c0;
        // Encoding re-runs the receiving gate; only its length is read.
        let encoded = encode_cohort_presigned_setup(&setup, &terms, &set).expect("encode");
        let per_tier = setup.normal.len();
        let total = setup.normal.len() + setup.stress.len();
        println!(
            "{name}: {per_tier} CETs/tier, {total} CETs + 1 refund; \
             two-party presign {presign:.3?} ({:.3} ms/CET, both parties and \
             aggregation included); receiving gate {verify:.3?} \
             ({:.3} ms/CET); CPU presign {presign_cpu:.3} s \
             ({:.3} ms/CET), gate {verify_cpu:.3} s ({:.3} ms/CET); \
             encoded setup {} bytes",
            presign.as_secs_f64() * 1000.0 / total as f64,
            verify.as_secs_f64() * 1000.0 / total as f64,
            presign_cpu * 1000.0 / total as f64,
            verify_cpu * 1000.0 / total as f64,
            encoded.len(),
        );
        // The one transaction that ever confirms: vsize of a band
        // CET, the lowest bucket, and the highest bucket, each with
        // a 64-byte key-path witness added the way completion does.
        for (label, cet) in [
            ("lowest", &setup.normal[0]),
            ("middle", &setup.normal[per_tier / 2]),
            ("highest", setup.normal.last().unwrap()),
        ] {
            let mut tx = cet.tx.clone();
            tx.input[0].witness.push([0u8; 64]);
            println!(
                "  {label} bucket {}: {} outputs, {} vB, fee {} sats, \
                 user {} hp {}",
                cet.cet.bucket,
                tx.output.len(),
                tx.vsize(),
                cet.fee_sats,
                cet.cet.user_sats,
                cet.cet.hp_sats,
            );
        }
    }
}
