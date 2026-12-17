//! WP5 Signet acceptance driver (PHASE1_PLAN.md WP5): the real-key
//! counterpart of the regtest example. It builds one vault's whole
//! pre-broadcast setup -- funding PSBT, pre-signed CET grid, signed
//! refund -- from party secret files and an oracle announcement, and
//! completes a CET once the oracle reveals its attestation secret.
//! A SATBRL vault (Phase 2) builds through the same modes with
//! currency `brl`; it is a separate vault, not a WP5 pair leg.
//! It broadcasts nothing and touches no network; the Python driver
//! (`prototype/wp5.py`) owns prices, announcements, wallet signing,
//! and broadcast. Signet only; never mainnet, never real funds.
//!
//! 2x only (slice B10): no mode takes a leverage class, and every
//! terms value here goes through `VaultTerms::new`, the 2x default.
//! The library supports 1.5x funding/CET/refund/roll, but a driver
//! mode for it -- class argument, unequal fee shares, HP UTXO sized
//! for `2C` -- is not wired, and nothing here silently builds a 1.5x
//! vault from 2x arguments or the reverse.
//!
//! Usage:
//!   wp5_setup keygen <secret-file>
//!   wp5_setup pubkey <secret-file>
//!   wp5_setup setup <usd|eur|brl> <p0_cents> <mint_cents> <created_at>
//!       <user-secret-file> <hp-secret-file>
//!       <oracle-pubkey33-hex> <oracle-nonce-pubkey33-hex>
//!       <cet-fee-sats> <refund-locktime> <refund-fee-each-sats>
//!       <funding-fee-each-sats>
//!       <user-utxo txid:vout:value_sats:script_hex>
//!       <hp-utxo txid:vout:value_sats:script_hex>
//!       <user-change-script-hex> <hp-change-script-hex>
//!       <setup-out-file>
//!   wp5_setup verify-funding <usd|eur|brl> <p0_cents> <mint_cents>
//!       <created_at> <user-pubkey33-hex> <hp-pubkey33-hex>
//!       <funding-fee-each-sats>
//!       <user-utxo txid:vout:value_sats:script_hex>
//!       <hp-utxo txid:vout:value_sats:script_hex>
//!       <user-change-script-hex> <hp-change-script-hex>
//!       <finalized-tx-hex>
//!   wp5_setup complete <usd|eur|brl> <p0_cents> <mint_cents>
//!       <created_at> <user-pubkey33-hex> <hp-pubkey33-hex>
//!       <setup-file> <step>   (attestation secret hex on stdin)
//!   wp5_setup roll-setup <usd|eur|brl> <p0_cents> <mint_cents>
//!       <created_at> <user-secret-file> <hp-secret-file>
//!       <oracle-pubkey33-hex> <oracle-nonce-pubkey33-hex>
//!       <cet-fee-sats> <step> <cet-txid>
//!       <topup-utxo txid:vout:value_sats:script_hex>
//!       <reopened-created-at> <roll-fee-sats>
//!       <refund-locktime> <refund-fee-each-sats> <setup-out-file>
//!       (WP6 manual roll: signed roll tx spending both CET payouts
//!       plus the exact HP top-up into the reopened vault, whose
//!       CET grid + refund are pre-signed under a fresh oracle
//!       announcement before the roll is broadcast)
//!   wp5_setup roll-withdraw-setup <usd|eur|brl> <p0_cents> <mint_cents>
//!       <created_at> <user-secret-file> <hp-secret-file>
//!       <oracle-pubkey33-hex> <oracle-nonce-pubkey33-hex>
//!       <cet-fee-sats> <step> <cet-txid>
//!       <reopened-created-at> <roll-fee-sats>
//!       <refund-locktime> <refund-fee-each-sats> <setup-out-file>
//!       (WP6 withdrawal shape: no top-up input; the HP excess
//!       after the roll fee returns as output 1 to the HP payout
//!       script, exact amount re-derived, never folded into fee)
//!
//! Secret files hold one 64-char hex secret, mode 0600, outside the
//! repo; keygen creates them exclusively and never overwrites. The
//! setup file (encoded pre-signed grid + refund) is also written
//! exclusively at mode 0600: it carries no secrets, but a swapped
//! setup must fail loudly, not silently replace the agreed one.

use bitcoin::consensus::encode::{deserialize, serialize_hex};
use bitcoin::Transaction;
use bitcoin::{Amount, Network, OutPoint, ScriptBuf, TxOut, Txid};
use secp256k1::{PublicKey, Secp256k1, SecretKey};
use sha2::{Digest, Sha256};
use std::io::Read;
use std::str::FromStr;

use sfd_vault::{
    aggregate_internal_key, complete_cet, complete_signed_refund, decode_presigned_setup,
    encode_presigned_setup, funding_address, funding_psbt, funding_txout, payout_script_pubkey,
    presign_all_cets, sign_refund_tx, sign_roll_tx, sign_roll_withdraw_tx, verify_final_funding_tx,
    verify_signed_roll, verify_signed_roll_withdraw, Currency, FundingInput, VaultTerms,
};

fn fail(msg: &str) -> ! {
    eprintln!("wp5_setup: {msg}");
    std::process::exit(1);
}

fn hex_bytes(s: &str, what: &str) -> Vec<u8> {
    if s.len() % 2 != 0 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        fail(&format!("{what} is not even-length hex"));
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).expect("hex checked"))
        .collect()
}

fn hex_string(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn write_exclusive_0600(path: &str, data: &[u8], what: &str) {
    use std::os::unix::fs::OpenOptionsExt;
    let mut f = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(path)
        .unwrap_or_else(|e| fail(&format!("cannot create {what} {path}: {e}")));
    use std::io::Write;
    f.write_all(data)
        .unwrap_or_else(|e| fail(&format!("cannot write {what} {path}: {e}")));
    f.sync_all()
        .unwrap_or_else(|e| fail(&format!("cannot sync {what} {path}: {e}")));
}

fn load_secret(path: &str) -> SecretKey {
    use std::os::unix::fs::MetadataExt;
    let meta = std::fs::metadata(path)
        .unwrap_or_else(|e| fail(&format!("cannot stat secret file {path}: {e}")));
    if meta.mode() & 0o077 != 0 {
        fail(&format!(
            "secret file {path} is group/other-accessible; chmod 0600 it"
        ));
    }
    let text = std::fs::read_to_string(path)
        .unwrap_or_else(|e| fail(&format!("cannot read secret file {path}: {e}")));
    let raw = hex_bytes(text.trim(), "secret file");
    let arr: [u8; 32] = raw
        .try_into()
        .unwrap_or_else(|_| fail("secret file must hold exactly 32 bytes hex"));
    SecretKey::from_byte_array(arr).unwrap_or_else(|_| fail("secret file is not a valid secret"))
}

fn pubkey(sk: &SecretKey) -> PublicKey {
    PublicKey::from_secret_key(&Secp256k1::new(), sk)
}

fn parse_pubkey33(s: &str, what: &str) -> PublicKey {
    let raw = hex_bytes(s, what);
    PublicKey::from_slice(&raw).unwrap_or_else(|_| fail(&format!("{what} is not a pubkey point")))
}

fn currency(s: &str) -> Currency {
    // BRL is a separate SATBRL vault on the same pre-broadcast
    // path (Phase 2, WHITEPAPER.md section 3.5), never a WP5
    // pair leg: the library pair gate still requires exactly
    // one SATUSD + one SATEUR and refuses a BRL leg by name.
    match s {
        "usd" => Currency::Usd,
        "eur" => Currency::Eur,
        "brl" => Currency::Brl,
        other => fail(&format!("unknown currency {other} (usd|eur|brl)")),
    }
}

fn parse_u64(s: &str, what: &str) -> u64 {
    s.parse()
        .unwrap_or_else(|_| fail(&format!("{what} is not an unsigned integer")))
}

fn parse_utxo(s: &str, what: &str) -> FundingInput {
    let parts: Vec<&str> = s.split(':').collect();
    if parts.len() != 4 {
        fail(&format!("{what} must be txid:vout:value_sats:script_hex"));
    }
    FundingInput {
        outpoint: OutPoint {
            txid: Txid::from_str(parts[0])
                .unwrap_or_else(|_| fail(&format!("{what} txid is malformed"))),
            vout: parts[1]
                .parse()
                .unwrap_or_else(|_| fail(&format!("{what} vout is malformed"))),
        },
        txout: TxOut {
            value: Amount::from_sat(parse_u64(parts[2], &format!("{what} value"))),
            script_pubkey: ScriptBuf::from_bytes(hex_bytes(parts[3], &format!("{what} script"))),
        },
    }
}

/// Per-party MuSig2 nonce seed, bound to the party secret and the
/// purpose. The library derives a distinct per-step seed from it
/// (bound to vault id and step), so one seed per party per purpose
/// never reuses a nonce across CETs or vaults.
fn base64_encode(data: &[u8]) -> String {
    const ALPHABET: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::new();
    for chunk in data.chunks(3) {
        let b = [
            chunk[0],
            *chunk.get(1).unwrap_or(&0),
            *chunk.get(2).unwrap_or(&0),
        ];
        let n = ((b[0] as u32) << 16) | ((b[1] as u32) << 8) | b[2] as u32;
        out.push(ALPHABET[(n >> 18) as usize & 63] as char);
        out.push(ALPHABET[(n >> 12) as usize & 63] as char);
        out.push(if chunk.len() > 1 {
            ALPHABET[(n >> 6) as usize & 63] as char
        } else {
            '='
        });
        out.push(if chunk.len() > 2 {
            ALPHABET[n as usize & 63] as char
        } else {
            '='
        });
    }
    out
}

fn nonce_seed(sk: &SecretKey, purpose: &str) -> [u8; 32] {
    let mut h = Sha256::new();
    h.update(b"sfd-wp5-nonce-seed-v1");
    h.update(purpose.as_bytes());
    h.update(sk.secret_bytes());
    h.finalize().into()
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        fail("usage: wp5_setup keygen|pubkey|setup|verify-funding|complete|roll-setup|roll-withdraw-setup ...");
    }
    match args[0].as_str() {
        "keygen" => {
            if args.len() != 2 {
                fail("usage: wp5_setup keygen <secret-file>");
            }
            // Fresh secret from the OS RNG; retry the (astronomically
            // unlikely) invalid scalar instead of trusting one draw.
            let sk = loop {
                let mut buf = [0u8; 32];
                std::fs::File::open("/dev/urandom")
                    .and_then(|mut f| f.read_exact(&mut buf))
                    .unwrap_or_else(|e| fail(&format!("cannot read /dev/urandom: {e}")));
                if let Ok(sk) = SecretKey::from_byte_array(buf) {
                    break sk;
                }
            };
            write_exclusive_0600(
                &args[1],
                format!("{}\n", hex_string(&sk.secret_bytes())).as_bytes(),
                "secret file",
            );
            println!("pubkey={}", hex_string(&pubkey(&sk).serialize()));
        }
        "pubkey" => {
            if args.len() != 2 {
                fail("usage: wp5_setup pubkey <secret-file>");
            }
            println!(
                "pubkey={}",
                hex_string(&pubkey(&load_secret(&args[1])).serialize())
            );
        }
        "setup" => {
            if args.len() != 18 {
                fail(
                    "usage: wp5_setup setup <usd|eur|brl> <p0> <mint> <created_at> \
                      <user-secret> <hp-secret> <oracle-pk> <nonce-pk> <cet-fee> \
                      <refund-locktime> <refund-fee-each> <funding-fee-each> \
                      <user-utxo> <hp-utxo> <user-change-script> <hp-change-script> \
                      <setup-out>",
                );
            }
            let user_sk = load_secret(&args[5]);
            let hp_sk = load_secret(&args[6]);
            let user_pk = pubkey(&user_sk);
            let hp_pk = pubkey(&hp_sk);
            let terms = VaultTerms::new(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
            )
            .unwrap_or_else(|e| fail(&format!("vault terms refused: {e}")));
            let oracle_pk = parse_pubkey33(&args[7], "oracle pubkey");
            let nonce_pk = parse_pubkey33(&args[8], "oracle nonce pubkey");
            let cet_fee = parse_u64(&args[9], "cet fee");
            let refund_locktime: u32 = args[10]
                .parse()
                .unwrap_or_else(|_| fail("refund locktime is not a u32"));
            let refund_fee_each = parse_u64(&args[11], "refund fee each");
            let funding_fee_each = parse_u64(&args[12], "funding fee each");
            let user_input = parse_utxo(&args[13], "user utxo");
            let hp_input = parse_utxo(&args[14], "hp utxo");
            let user_change = ScriptBuf::from_bytes(hex_bytes(&args[15], "user change script"));
            let hp_change = ScriptBuf::from_bytes(hex_bytes(&args[16], "hp change script"));

            let internal = aggregate_internal_key(&user_pk, &hp_pk)
                .unwrap_or_else(|e| fail(&format!("aggregate key failed: {e}")));
            let psbt = funding_psbt(
                &terms,
                &internal,
                std::slice::from_ref(&user_input),
                std::slice::from_ref(&hp_input),
                &user_change,
                &hp_change,
                funding_fee_each,
                funding_fee_each,
            )
            .unwrap_or_else(|e| fail(&format!("funding PSBT refused: {e}")));
            let funding_txid = psbt.unsigned_tx.compute_txid();
            let funding_outpoint = OutPoint {
                txid: funding_txid,
                vout: 0,
            };
            let funding = funding_txout(&terms, &internal)
                .unwrap_or_else(|e| fail(&format!("funding txout failed: {e}")));
            let presigned = presign_all_cets(
                &user_sk,
                &hp_sk,
                &oracle_pk,
                &nonce_pk,
                &terms,
                funding_outpoint,
                &funding,
                cet_fee,
                nonce_seed(&user_sk, "cet"),
                nonce_seed(&hp_sk, "cet"),
            )
            .unwrap_or_else(|e| fail(&format!("CET pre-signing refused: {e}")));
            let (refund_tx, refund_sig) = sign_refund_tx(
                &user_sk,
                &hp_sk,
                &terms,
                funding_outpoint,
                &funding,
                refund_locktime,
                refund_fee_each,
                refund_fee_each,
                nonce_seed(&user_sk, "refund"),
                nonce_seed(&hp_sk, "refund"),
            )
            .unwrap_or_else(|e| fail(&format!("refund signing refused: {e}")));
            let refund_done = complete_signed_refund(
                &refund_tx,
                &refund_sig,
                &terms,
                funding_outpoint,
                &funding,
                refund_locktime,
                refund_fee_each,
                refund_fee_each,
            )
            .unwrap_or_else(|e| fail(&format!("refund completion refused: {e}")));
            let setup = encode_presigned_setup(
                &terms,
                &oracle_pk,
                &nonce_pk,
                funding_outpoint,
                cet_fee,
                refund_locktime,
                refund_fee_each,
                refund_fee_each,
                &presigned,
                &refund_sig,
            )
            .unwrap_or_else(|e| fail(&format!("setup encoding refused: {e}")));
            write_exclusive_0600(&args[17], &setup, "setup file");

            let vault_address = funding_address(&internal, Network::Signet)
                .unwrap_or_else(|e| fail(&format!("funding address failed: {e}")));
            let user_payout = payout_script_pubkey(&user_pk.serialize())
                .unwrap_or_else(|e| fail(&format!("user payout script failed: {e}")));
            let hp_payout = payout_script_pubkey(&hp_pk.serialize())
                .unwrap_or_else(|e| fail(&format!("hp payout script failed: {e}")));
            println!("vault_id={}", hex_string(&terms.vault_id));
            println!("collateral_sats={}", terms.collateral_sats);
            println!("total_sats={}", terms.total_sats());
            println!("maturity={}", terms.maturity);
            println!("user_pubkey={}", hex_string(&user_pk.serialize()));
            println!("hp_pubkey={}", hex_string(&hp_pk.serialize()));
            println!("vault_address={vault_address}");
            println!(
                "vault_script_hex={}",
                hex_string(funding.script_pubkey.as_bytes())
            );
            println!(
                "user_payout_script_hex={}",
                hex_string(user_payout.as_bytes())
            );
            println!("hp_payout_script_hex={}", hex_string(hp_payout.as_bytes()));
            println!("funding_txid={funding_txid}");
            println!("funding_psbt={}", base64_encode(&psbt.serialize()));
            println!("refund_txid={}", refund_done.compute_txid());
            println!("refund_tx_hex={}", serialize_hex(&refund_done));
            println!("cet_count={}", presigned.len());
        }
        "verify-funding" => {
            if args.len() != 13 {
                fail(
                    "usage: wp5_setup verify-funding <usd|eur|brl> <p0> <mint> \
                      <created_at> <user-pk> <hp-pk> <funding-fee-each> \
                      <user-utxo> <hp-utxo> <user-change-script> \
                      <hp-change-script> <finalized-tx-hex>",
                );
            }
            let user_pk = parse_pubkey33(&args[5], "user pubkey");
            let hp_pk = parse_pubkey33(&args[6], "hp pubkey");
            let terms = VaultTerms::new(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
            )
            .unwrap_or_else(|e| fail(&format!("vault terms refused: {e}")));
            let funding_fee_each = parse_u64(&args[7], "funding fee each");
            let user_input = parse_utxo(&args[8], "user utxo");
            let hp_input = parse_utxo(&args[9], "hp utxo");
            let user_change = ScriptBuf::from_bytes(hex_bytes(&args[10], "user change script"));
            let hp_change = ScriptBuf::from_bytes(hex_bytes(&args[11], "hp change script"));
            let tx: Transaction = deserialize(&hex_bytes(&args[12], "finalized tx"))
                .unwrap_or_else(|e| fail(&format!("finalized tx does not parse: {e}")));
            let internal = aggregate_internal_key(&user_pk, &hp_pk)
                .unwrap_or_else(|e| fail(&format!("aggregate key failed: {e}")));
            verify_final_funding_tx(
                &tx,
                &terms,
                &internal,
                std::slice::from_ref(&user_input),
                std::slice::from_ref(&hp_input),
                &user_change,
                &hp_change,
                funding_fee_each,
                funding_fee_each,
            )
            .unwrap_or_else(|e| fail(&format!("final funding tx refused: {e}")));
            println!("funding_txid={}", tx.compute_txid());
            println!("verified=true");
        }
        "complete" => {
            if args.len() != 9 {
                fail(
                    "usage: wp5_setup complete <usd|eur|brl> <p0> <mint> <created_at> \
                      <user-pk> <hp-pk> <setup-file> <step>  (secret hex on stdin)",
                );
            }
            let user_pk = parse_pubkey33(&args[5], "user pubkey");
            let hp_pk = parse_pubkey33(&args[6], "hp pubkey");
            let terms = VaultTerms::new(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
            )
            .unwrap_or_else(|e| fail(&format!("vault terms refused: {e}")));
            let setup_bytes = std::fs::read(&args[7])
                .unwrap_or_else(|e| fail(&format!("cannot read setup file: {e}")));
            let setup = decode_presigned_setup(&setup_bytes, &terms)
                .unwrap_or_else(|e| fail(&format!("setup refused: {e}")));
            let step: usize = args[8]
                .parse()
                .unwrap_or_else(|_| fail("step is not an unsigned integer"));
            let target = setup
                .presigned
                .get(step)
                .unwrap_or_else(|| fail("step outside the CET grid"));
            let mut secret_hex = String::new();
            std::io::stdin()
                .read_to_string(&mut secret_hex)
                .unwrap_or_else(|e| fail(&format!("cannot read attestation secret: {e}")));
            let raw = hex_bytes(secret_hex.trim(), "attestation secret");
            let secret_arr: [u8; 32] = raw
                .try_into()
                .unwrap_or_else(|_| fail("attestation secret must be 32 bytes hex"));
            let internal = aggregate_internal_key(&user_pk, &hp_pk)
                .unwrap_or_else(|e| fail(&format!("aggregate key failed: {e}")));
            let funding = funding_txout(&terms, &internal)
                .unwrap_or_else(|e| fail(&format!("funding txout failed: {e}")));
            let tx = complete_cet(
                target,
                &terms,
                &setup.oracle_pk,
                &setup.oracle_nonce_pk,
                setup.funding_outpoint,
                &funding,
                setup.fee_sats,
                &secret_arr,
            )
            .unwrap_or_else(|e| fail(&format!("CET completion refused: {e}")));
            println!("cet_txid={}", tx.compute_txid());
            println!("cet_tx_hex={}", serialize_hex(&tx));
            println!("step={}", target.payout.step);
            println!("price_cents={}", target.payout.price_cents);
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
        }

        "roll-setup" | "roll-withdraw-setup" => {
            let withdrawal = args[0] == "roll-withdraw-setup";
            if args.len() != if withdrawal { 17 } else { 18 } {
                fail(
                    "usage: wp5_setup roll-setup|roll-withdraw-setup <usd|eur|brl> <p0> \
                      <mint> <created_at> <user-secret> <hp-secret> <oracle-pk> \
                      <nonce-pk> <cet-fee> <step> <cet-txid> [<topup-utxo>] \
                      <reopened-created-at> <roll-fee> <refund-locktime> \
                      <refund-fee-each> <setup-out>",
                );
            }
            let user_sk = load_secret(&args[5]);
            let hp_sk = load_secret(&args[6]);
            let user_pk = pubkey(&user_sk);
            let hp_pk = pubkey(&hp_sk);
            let terms = VaultTerms::new(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
            )
            .unwrap_or_else(|e| fail(&format!("vault terms refused: {e}")));
            let oracle_pk = parse_pubkey33(&args[7], "oracle pubkey");
            let nonce_pk = parse_pubkey33(&args[8], "oracle nonce pubkey");
            let cet_fee = parse_u64(&args[9], "cet fee");
            let step: u32 = args[10]
                .parse()
                .unwrap_or_else(|_| fail("step is not an unsigned integer"));
            let cet_txid =
                Txid::from_str(&args[11]).unwrap_or_else(|_| fail("cet txid is malformed"));
            let shift = if withdrawal { 0 } else { 1 };
            let topup = if withdrawal {
                None
            } else {
                Some(parse_utxo(&args[12], "topup utxo"))
            };
            let reopened_created_at = parse_u64(&args[12 + shift], "reopened created_at");
            let roll_fee = parse_u64(&args[13 + shift], "roll fee");
            let refund_locktime: u32 = args[14 + shift]
                .parse()
                .unwrap_or_else(|_| fail("refund locktime is not a u32"));
            let refund_fee_each = parse_u64(&args[15 + shift], "refund fee each");
            let setup_out = &args[16 + shift];

            // The roll builder re-derives the reopened terms and the
            // exact top-up and refuses a roll that is not due
            // (inside the +-30% band before maturity), a top-up one
            // satoshi short/over, or the withdrawal shape. The
            // signed roll then passes the secret-free received-roll
            // gate before anything is written, as a receiving party
            // would check it before broadcast.
            let (roll_tx, reopened) = match &topup {
                Some(topup) => sign_roll_tx(
                    &user_sk,
                    &hp_sk,
                    &terms,
                    step,
                    cet_txid,
                    cet_fee,
                    topup,
                    reopened_created_at,
                    roll_fee,
                ),
                None => sign_roll_withdraw_tx(
                    &user_sk,
                    &hp_sk,
                    &terms,
                    step,
                    cet_txid,
                    cet_fee,
                    reopened_created_at,
                    roll_fee,
                ),
            }
            .unwrap_or_else(|e| fail(&format!("roll signing refused: {e}")));
            let verified = match &topup {
                Some(topup) => verify_signed_roll(
                    &roll_tx,
                    &terms,
                    step,
                    cet_txid,
                    cet_fee,
                    topup,
                    reopened_created_at,
                    roll_fee,
                ),
                None => verify_signed_roll_withdraw(
                    &roll_tx,
                    &terms,
                    step,
                    cet_txid,
                    cet_fee,
                    reopened_created_at,
                    roll_fee,
                ),
            }
            .unwrap_or_else(|e| fail(&format!("signed roll refused by verify gate: {e}")));
            if verified.vault_id != reopened.vault_id {
                fail("verify gate reopened vault id disagrees with signer");
            }
            let roll_txid = roll_tx.compute_txid();
            let funding_outpoint = OutPoint {
                txid: roll_txid,
                vout: 0,
            };
            let internal = aggregate_internal_key(&user_pk, &hp_pk)
                .unwrap_or_else(|e| fail(&format!("aggregate key failed: {e}")));
            let funding = funding_txout(&reopened, &internal)
                .unwrap_or_else(|e| fail(&format!("funding txout failed: {e}")));
            if roll_tx.output.is_empty() || roll_tx.output[0] != funding {
                fail("roll output 0 is not the reopened funding output");
            }
            // Withdrawal shape: exactly one more output, the exact
            // HP excess to the HP payout script (the verify gate
            // already re-derived it; name it for the driver).
            let withdrawal_sats = if withdrawal {
                if roll_tx.output.len() != 2 {
                    fail("withdrawal roll must have exactly 2 outputs");
                }
                let hp_script = payout_script_pubkey(&terms.hp_pubkey)
                    .unwrap_or_else(|e| fail(&format!("HP payout script failed: {e}")));
                if roll_tx.output[1].script_pubkey != hp_script {
                    fail("withdrawal output does not pay the HP payout script");
                }
                roll_tx.output[1].value.to_sat()
            } else {
                if roll_tx.output.len() != 1 {
                    fail("top-up roll must have exactly 1 output");
                }
                0
            };
            // Pre-sign the reopened vault's whole CET grid and its
            // refund under the fresh announcement before the roll
            // broadcasts, exactly as setup does before funding: a
            // party that has not co-signed can refuse afterwards
            // and strand the reopened vault on the refund timelock.
            let presigned = presign_all_cets(
                &user_sk,
                &hp_sk,
                &oracle_pk,
                &nonce_pk,
                &reopened,
                funding_outpoint,
                &funding,
                cet_fee,
                nonce_seed(&user_sk, "cet"),
                nonce_seed(&hp_sk, "cet"),
            )
            .unwrap_or_else(|e| fail(&format!("CET pre-signing refused: {e}")));
            let (refund_tx, refund_sig) = sign_refund_tx(
                &user_sk,
                &hp_sk,
                &reopened,
                funding_outpoint,
                &funding,
                refund_locktime,
                refund_fee_each,
                refund_fee_each,
                nonce_seed(&user_sk, "refund"),
                nonce_seed(&hp_sk, "refund"),
            )
            .unwrap_or_else(|e| fail(&format!("refund signing refused: {e}")));
            let refund_done = complete_signed_refund(
                &refund_tx,
                &refund_sig,
                &reopened,
                funding_outpoint,
                &funding,
                refund_locktime,
                refund_fee_each,
                refund_fee_each,
            )
            .unwrap_or_else(|e| fail(&format!("refund completion refused: {e}")));
            let setup = encode_presigned_setup(
                &reopened,
                &oracle_pk,
                &nonce_pk,
                funding_outpoint,
                cet_fee,
                refund_locktime,
                refund_fee_each,
                refund_fee_each,
                &presigned,
                &refund_sig,
            )
            .unwrap_or_else(|e| fail(&format!("setup encoding refused: {e}")));
            write_exclusive_0600(setup_out, &setup, "setup file");

            let vault_address = funding_address(&internal, Network::Signet)
                .unwrap_or_else(|e| fail(&format!("funding address failed: {e}")));
            println!("reopened_vault_id={}", hex_string(&reopened.vault_id));
            println!("reopened_p0_cents={}", reopened.p0_cents);
            println!("reopened_collateral_sats={}", reopened.collateral_sats);
            println!("reopened_maturity={}", reopened.maturity);
            println!("roll_txid={roll_txid}");
            println!("roll_tx_hex={}", serialize_hex(&roll_tx));
            println!(
                "topup_sats={}",
                topup.as_ref().map_or(0, |t| t.txout.value.to_sat())
            );
            println!("shape={}", if withdrawal { "withdrawal" } else { "top-up" });
            println!("withdrawal_sats={withdrawal_sats}");
            println!("roll_fee_sats={roll_fee}");
            println!("vault_address={vault_address}");
            println!(
                "vault_script_hex={}",
                hex_string(funding.script_pubkey.as_bytes())
            );
            println!("refund_txid={}", refund_done.compute_txid());
            println!("refund_tx_hex={}", serialize_hex(&refund_done));
            println!("cet_count={}", presigned.len());
        }
        other => fail(&format!("unknown command {other}")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn currency_parses_brl_as_a_separate_satbrl_vault() {
        assert_eq!(currency("usd"), Currency::Usd);
        assert_eq!(currency("eur"), Currency::Eur);
        assert_eq!(currency("brl"), Currency::Brl);
        // Design-rate SATBRL terms at the wp5.py prototype scale:
        // R$ 100 mint (10,000 centavos) at BTC/BRL R$ 511,200
        // (51,120,000 centavos) locks floor(10,000 * 1e8 /
        // 51,120,000) = floor(19,561.81...) = 19,561 sats per
        // side, the COLLATERAL_CAP_SATS["BRL"] literal pinned in
        // prototype/tests/test_wp5.py.
        let user_sk = SecretKey::from_byte_array([1u8; 32]).expect("valid secret");
        let hp_sk = SecretKey::from_byte_array([2u8; 32]).expect("valid secret");
        let terms = VaultTerms::new(
            pubkey(&user_sk).serialize(),
            pubkey(&hp_sk).serialize(),
            currency("brl"),
            51_120_000,
            10_000,
            1_700_000_000,
        )
        .expect("design-rate SATBRL terms are valid");
        assert_eq!(terms.currency, Currency::Brl);
        assert_eq!(terms.collateral_sats, 19_561);
        assert_eq!(terms.total_sats(), 39_122);
    }
}
