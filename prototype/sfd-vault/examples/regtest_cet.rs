//! Regtest rehearsal helper (PHASE1_PLAN.md WP5/WP6): emits the
//! vault funding address and broadcast-ready CET / refund hex for
//! the Python driver in `prototype/regtest/rehearse_wp5.py`, which
//! validates them under real consensus rules on a throwaway
//! regtest node. Test keys only (secrets 1/2 parties, 3/4 oracle
//! and nonce, parity-normalized to even-y). Never mainnet.
//! 2x only (slice B10): the fixed prototype terms go through
//! `VaultTerms::new`, so `each_sats` and the step-40/160 triggers
//! below keep their 2x meaning; no 1.5x regtest rehearsal is wired
//! here yet, and none is faked by relabelling these vaults.
//!
//! Usage:
//!   regtest_cet address <usd|eur|brl>
//!   regtest_cet cet <usd|eur|brl> <funding_txid> <vout> <step> <fee_sats> [bad-step]
//!   regtest_cet refund <usd|eur|brl> <funding_txid> <vout> <locktime> <fee_each>
//!   regtest_cet payout-address <user|hp>
//!   regtest_cet roll <cet_txid> <cet_fee_sats> <topup_txid> <topup_vout> <topup_sats>
//!   regtest_cet roll-withdraw <cet_txid> <cet_fee_sats>
//!   regtest_cet roll-at <usd|eur|brl> <step> <cet_txid> <cet_fee_sats>
//!       <topup_txid> <topup_vout> <topup_sats>
//!   regtest_cet roll-withdraw-at <usd|eur|brl> <step> <cet_txid> <cet_fee_sats>
//!   regtest_cet terms-info <usd|eur|brl> <step>
//!   regtest_cet tier-cet-external <usd|eur> <normal|stress> <funding_txid>
//!       <vout> <step> <fee_sats> <event_id> <announced_at>
//!       <normal_oracle_hex> <normal_nonce_hex> <stress_oracle_hex>
//!       <stress_nonce_hex> [raw-adapt]   (attestation secret hex on stdin)
//!
//! `tier-cet-external` is the v1.0 slice A9 bridge: the four pinned
//! points come from the real threshold DKGs in
//! `prototype/oracle/threshold_dlc.py` (no test tier secret exists on
//! this side, and none is needed -- pre-signing needs only public
//! points) and the stdin line is the attestation secret aggregated
//! from actual 5-of-7 / 6-of-7 shares. That secret is public by
//! design once revealed; it still travels on stdin, never argv, so
//! the rehearsal does not normalise secrets in process lists. Both
//! tier grids are pre-signed and run through the secret-free
//! receiving gate before the CET is completed, and the completed CET
//! through `verify_completed_oracle_set_cet`. `raw-adapt` exists
//! only for the negative control: it adapts directly, bypassing
//! `complete_oracle_set_cet`'s guard, so consensus itself -- not our
//! code -- must reject e.g. a cross-tier secret.
//!
//! `roll` is the WP6 manual roll of the SATEUR vault at the -30%
//! early-roll trigger (grid step 40): it spends both CET payout
//! outputs plus one HP top-up UTXO (paid to the HP payout address)
//! into the reopened vault's funding output at the attested price,
//! signing each party's key-path inputs with that party's test key.
//! `roll-withdraw` is the mirror shape at the +30% trigger (grid
//! step 160): the two CET payout outputs alone fund the reopened
//! vault, and the HP excess leaves as a withdrawal output. The
//! signed roll passes the secret-free `verify_signed_roll_withdraw`
//! gate before its hex is emitted, as a receiving party would run
//! it before broadcast. `roll-at` / `roll-withdraw-at` are the same
//! two shapes for a named currency and grid step (v1.0 slice A11:
//! the SATBRL vault in `prototype/regtest/rehearse_satbrl.py`); the
//! un-suffixed commands keep their SATEUR step-40/160 meaning for
//! `rehearse_wp5.py`. Both shapes now pass their secret-free
//! receiving gate (`verify_signed_roll` /
//! `verify_signed_roll_withdraw`) before any hex is emitted.

use bitcoin::consensus::encode::serialize_hex;
use bitcoin::{Address, Amount, Network, OutPoint, TxOut, Txid};
use secp256k1::{PublicKey, Secp256k1, SecretKey};

use sfd_vault::{
    adapt_cet_signature_bytes, aggregate_internal_key, cet_payout, complete_cet,
    complete_oracle_set_cet, complete_signed_refund, funding_address, funding_txout,
    oracle_attestation_secret, payout_script_pubkey, presign_all_cets, presign_oracle_set_cets,
    roll_top_up_sats, sign_refund_tx, sign_roll_tx, sign_roll_withdraw_tx,
    verify_completed_oracle_set_cet, verify_presigned_oracle_set_cets, verify_signed_roll,
    verify_signed_roll_withdraw, Currency, FundingInput, OracleSet, OracleTier, TierAnnouncement,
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

fn payout_address(pk: &PublicKey) -> Address {
    let script = payout_script_pubkey(&pk.serialize()).expect("payout script");
    Address::from_script(&script, Network::Regtest).expect("regtest payout address")
}

fn terms(currency: &str) -> VaultTerms {
    // BRL is the pinned prototype SATBRL vault (terms.rs
    // `satbrl_prototype`, WHITEPAPER.md section 3.5): a R$ 10,000
    // mint (1,000,000 centavos) at the live spot median
    // R$ 513,000.00 (51,300,000 centavos) a mint binds to -- not
    // the PTAX fix, which binds settlement/roll (brl_leg.py).
    // 1,949,317 sats per side. USD/EUR keep the $100 / EUR 100
    // prototype scale.
    let (cur, p0, mint) = match currency {
        "usd" => (Currency::Usd, 9_000_000, 10_000),
        "eur" => (Currency::Eur, 8_333_333, 10_000),
        "brl" => (Currency::Brl, 51_300_000, 1_000_000),
        other => panic!("unknown currency {other}"),
    };
    VaultTerms::new(
        pubkey(&secret(1)).serialize(),
        pubkey(&secret(2)).serialize(),
        cur,
        p0,
        mint,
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

/// Top-up-shape roll of `t` settled at `step`: spends both CET
/// payouts plus the HP top-up UTXO into the reopened vault, runs
/// the secret-free receiving gate, and prints the hex and the
/// exact who-pays ledger (integer satoshis throughout).
fn emit_roll(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    t: &VaultTerms,
    step: u32,
    cet_txid: Txid,
    cet_fee: u64,
    topup_outpoint: OutPoint,
    topup_sats: u64,
) {
    let payout = cet_payout(t, step).expect("step in grid");
    let user_in = payout.user_sats;
    let hp_in = payout.hp_sats - cet_fee;
    let topup = FundingInput {
        outpoint: topup_outpoint,
        txout: TxOut {
            value: Amount::from_sat(topup_sats),
            script_pubkey: payout_script_pubkey(&pubkey(hp_sk).serialize())
                .expect("hp payout script"),
        },
    };
    let reopened_created_at = t.created_at + 604_800;
    let (tx, reopened) = sign_roll_tx(
        user_sk,
        hp_sk,
        t,
        step,
        cet_txid,
        cet_fee,
        &topup,
        reopened_created_at,
        200,
    )
    .expect("library roll builder/sign");
    // Receiving-party gate, no secrets, before any hex leaves.
    let verified = verify_signed_roll(
        &tx,
        t,
        step,
        cet_txid,
        cet_fee,
        &topup,
        reopened_created_at,
        200,
    )
    .expect("secret-free roll verification");
    assert_eq!(verified, reopened);
    let new_total = reopened.total_sats();
    let fee = user_in + hp_in + topup_sats - new_total;
    println!("tx_hex={}", serialize_hex(&tx));
    println!("price_cents={}", payout.price_cents);
    println!("user_in_sats={user_in}");
    println!("hp_in_sats={hp_in}");
    println!(
        "gross_top_up_sats={}",
        roll_top_up_sats(t, payout.price_cents)
    );
    println!("new_collateral_sats={}", reopened.collateral_sats);
    println!("new_total_sats={new_total}");
    println!("user_excess_sats={}", user_in - reopened.collateral_sats);
    println!("fee_sats={fee}");
}

/// Withdrawal-shape mirror: the two CET payouts alone fund the
/// reopened vault and the HP excess leaves as a withdrawal
/// output, behind the same secret-free receiving gate.
fn emit_roll_withdraw(
    user_sk: &SecretKey,
    hp_sk: &SecretKey,
    t: &VaultTerms,
    step: u32,
    cet_txid: Txid,
    cet_fee: u64,
) {
    let payout = cet_payout(t, step).expect("step in grid");
    let user_in = payout.user_sats;
    let hp_in = payout.hp_sats - cet_fee;
    let reopened_created_at = t.created_at + 604_800;
    let (tx, reopened) = sign_roll_withdraw_tx(
        user_sk,
        hp_sk,
        t,
        step,
        cet_txid,
        cet_fee,
        reopened_created_at,
        200,
    )
    .expect("library withdrawal-roll builder/sign");
    let verified =
        verify_signed_roll_withdraw(&tx, t, step, cet_txid, cet_fee, reopened_created_at, 200)
            .expect("secret-free withdrawal-roll verification");
    assert_eq!(verified, reopened);
    let withdrawal_sats = tx.output[1].value.to_sat();
    let fee = user_in + hp_in - reopened.total_sats() - withdrawal_sats;
    println!("tx_hex={}", serialize_hex(&tx));
    println!("price_cents={}", payout.price_cents);
    println!("user_in_sats={user_in}");
    println!("hp_in_sats={hp_in}");
    println!("new_collateral_sats={}", reopened.collateral_sats);
    println!("new_total_sats={}", reopened.total_sats());
    println!("user_excess_sats={}", user_in - reopened.collateral_sats);
    println!("withdrawal_sats={withdrawal_sats}");
    println!("fee_sats={fee}");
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
                complete_cet(
                    target,
                    &t,
                    &pubkey(&oracle_sk),
                    &pubkey(&nonce_sk),
                    outpoint,
                    &funding,
                    fee,
                    &revealed,
                )
                .expect("complete CET")
            };
            println!("tx_hex={}", serialize_hex(&tx));
            println!("user_sats={}", target.payout.user_sats);
            println!(
                "hp_sats={}",
                target
                    .tx
                    .output
                    .get(1)
                    .map(|o| o.value.to_sat())
                    .unwrap_or(0)
            );
            println!("outputs={}", target.tx.output.len());
            println!("user_output_sats={}", target.tx.output[0].value.to_sat());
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
        "roll" | "roll-at" => {
            // `roll`: WP6 SATEUR at step 40 (-30%). `roll-at`: the
            // same top-up shape for a named currency/step (A11).
            let (t, step, a) = if args[0] == "roll" {
                (terms("eur"), 40, 1)
            } else {
                (terms(&args[1]), args[2].parse().expect("step"), 3)
            };
            emit_roll(
                &user_sk,
                &hp_sk,
                &t,
                step,
                Txid::from_str(&args[a]).expect("cet txid"),
                args[a + 1].parse().expect("cet fee"),
                OutPoint {
                    txid: Txid::from_str(&args[a + 2]).expect("topup txid"),
                    vout: args[a + 3].parse().expect("topup vout"),
                },
                args[a + 4].parse().expect("topup sats"),
            );
        }
        "roll-withdraw" | "roll-withdraw-at" => {
            let (t, step, a) = if args[0] == "roll-withdraw" {
                (terms("eur"), 160, 1)
            } else {
                (terms(&args[1]), args[2].parse().expect("step"), 3)
            };
            emit_roll_withdraw(
                &user_sk,
                &hp_sk,
                &t,
                step,
                Txid::from_str(&args[a]).expect("cet txid"),
                args[a + 1].parse().expect("cet fee"),
            );
        }

        "tier-cet" => {
            // Audit C2/P0-3: one Phase 2 tier CET (normal 5-of-7 or
            // stress 6-of-7) for the SATUSD prototype vault, with the
            // tier's absolute locktime. Test tier secrets 3/4 and 5/7.
            let t = terms("usd");
            let tier = match args[1].as_str() {
                "normal" => OracleTier::Normal,
                "stress" => OracleTier::Stress,
                other => panic!("unknown tier {other}"),
            };
            let outpoint = OutPoint {
                txid: Txid::from_str(&args[2]).expect("txid"),
                vout: args[3].parse().expect("vout"),
            };
            let step: u32 = args[4].parse().expect("step");
            let fee: u64 = args[5].parse().expect("fee");
            let ann = |tier, o: u8, n: u8| TierAnnouncement {
                tier,
                oracle_pubkey: pubkey(&even_y_secret(o)).serialize(),
                nonce_pubkey: pubkey(&even_y_secret(n)).serialize(),
            };
            let set = OracleSet::new(
                "sfd-regtest-tier".to_string(),
                t.vault_id,
                t.currency,
                t.maturity,
                t.created_at,
                ann(OracleTier::Normal, 3, 4),
                ann(OracleTier::Stress, 5, 7),
            )
            .expect("oracle set valid");
            let internal = aggregate_internal_key(&user_pk, &hp_pk).expect("aggregate");
            let funding = funding_txout(&t, &internal).expect("funding txout");
            let (normal, stress) = presign_oracle_set_cets(
                &user_sk, &hp_sk, &set, &t, outpoint, &funding, fee, [0x11; 32], [0x22; 32],
            )
            .expect("presign tier grids");
            let (grid, o, n) = match tier {
                OracleTier::Normal => (&normal, 3u8, 4u8),
                OracleTier::Stress => (&stress, 5u8, 7u8),
            };
            let target = &grid[step as usize];
            let revealed =
                oracle_attestation_secret(&even_y_secret(o), &even_y_secret(n), &t, &target.payout)
                    .expect("reveal");
            let tx =
                complete_oracle_set_cet(target, &set, tier, &t, outpoint, &funding, fee, &revealed)
                    .expect("complete tier CET");
            println!("tx_hex={}", serialize_hex(&tx));
            println!("locktime={}", tx.lock_time.to_consensus_u32());
            println!("user_output_sats={}", tx.output[0].value.to_sat());
            println!("outputs={}", tx.output.len());
        }

        "terms-info" => {
            // Public terms a threshold driver needs before its DKGs:
            // the vault the announcements must pin and one grid row.
            let t = terms(&args[1]);
            let step: u32 = args[2].parse().expect("step");
            let payout = cet_payout(&t, step).expect("step in grid");
            println!("vault_id={}", to_hex(&t.vault_id));
            println!("created_at={}", t.created_at);
            println!("maturity={}", t.maturity);
            println!("collateral_sats={}", t.collateral_sats);
            println!("total_sats={}", t.total_sats());
            println!("p0_cents={}", t.p0_cents);
            println!("mint_cents={}", t.mint_cents);
            println!("step={}", payout.step);
            println!("price_bps={}", payout.price_bps);
            println!("price_cents={}", payout.price_cents);
            println!("user_sats={}", payout.user_sats);
            println!("hp_sats={}", payout.hp_sats);
        }
        "tier-cet-external" => {
            let t = terms(&args[1]);
            let tier = match args[2].as_str() {
                "normal" => OracleTier::Normal,
                "stress" => OracleTier::Stress,
                other => panic!("unknown tier {other}"),
            };
            let outpoint = OutPoint {
                txid: Txid::from_str(&args[3]).expect("txid"),
                vout: args[4].parse().expect("vout"),
            };
            let step: u32 = args[5].parse().expect("step");
            let fee: u64 = args[6].parse().expect("fee");
            let announced_at: u64 = args[8].parse().expect("announced_at");
            let raw_adapt = match args.get(13).map(|a| a.as_str()) {
                None => false,
                Some("raw-adapt") => true,
                Some(other) => panic!("unknown mode {other}"),
            };
            let set = OracleSet::new(
                args[7].clone(),
                t.vault_id,
                t.currency,
                t.maturity,
                announced_at,
                TierAnnouncement {
                    tier: OracleTier::Normal,
                    oracle_pubkey: hex_bytes(&args[9], "normal oracle key"),
                    nonce_pubkey: hex_bytes(&args[10], "normal nonce key"),
                },
                TierAnnouncement {
                    tier: OracleTier::Stress,
                    oracle_pubkey: hex_bytes(&args[11], "stress oracle key"),
                    nonce_pubkey: hex_bytes(&args[12], "stress nonce key"),
                },
            )
            .expect("external oracle set valid");
            let mut secret_line = String::new();
            std::io::stdin()
                .read_line(&mut secret_line)
                .expect("attestation secret on stdin");
            let revealed: [u8; 32] = hex_bytes(&secret_line, "attestation secret");
            let internal = aggregate_internal_key(&user_pk, &hp_pk).expect("aggregate");
            let funding = funding_txout(&t, &internal).expect("funding txout");
            let (normal, stress) = presign_oracle_set_cets(
                &user_sk, &hp_sk, &set, &t, outpoint, &funding, fee, [0x11; 32], [0x22; 32],
            )
            .expect("presign tier grids under external points");
            // Receiving gate, no secrets: both grids disjoint, each
            // CET encrypted under its own tier's announced point.
            verify_presigned_oracle_set_cets(&normal, &stress, &set, &t, outpoint, &funding, fee)
                .expect("secret-free presigned-grid verification");
            let grid = match tier {
                OracleTier::Normal => &normal,
                OracleTier::Stress => &stress,
            };
            let target = &grid[step as usize];
            let tx = if raw_adapt {
                let adapted = adapt_cet_signature_bytes(&target.adaptor_sig, &revealed)
                    .expect("raw adapt (negative control only)");
                let mut tx = target.tx.clone();
                tx.input[0].witness =
                    bitcoin::Witness::from_slice(&[secp256k1::schnorr::Signature::from(
                        adapted.compact(),
                    )
                    .to_byte_array()]);
                tx
            } else {
                let tx = complete_oracle_set_cet(
                    target, &set, tier, &t, outpoint, &funding, fee, &revealed,
                )
                .expect("complete tier CET from threshold attestation");
                verify_completed_oracle_set_cet(&tx, &set, tier, &t, step, outpoint, &funding, fee)
                    .expect("secret-free completed-CET verification");
                tx
            };
            println!("tx_hex={}", serialize_hex(&tx));
            println!("oracle_set_id={}", set.oracle_set_id_hex());
            println!("adaptor_point={}", to_hex(&target.adaptor_point));
            println!("locktime={}", tx.lock_time.to_consensus_u32());
            println!("user_sats={}", target.payout.user_sats);
            println!("hp_sats={}", target.payout.hp_sats);
            println!("user_output_sats={}", tx.output[0].value.to_sat());
            println!(
                "hp_output_sats={}",
                tx.output.get(1).map(|o| o.value.to_sat()).unwrap_or(0)
            );
            println!("outputs={}", tx.output.len());
            println!("fee_sats={}", target.fee_sats);
        }
        other => panic!("unknown command {other}"),
    }
}
