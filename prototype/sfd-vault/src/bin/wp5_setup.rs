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
//! 2x only (slice B10): no mode takes a leverage class. The
//! per-vault modes take one optional trailing `grid-v2` token
//! (DECISIONS.md section 39, the geometric grid); absent is the
//! legacy linear grid, and the cohort modes refuse the token.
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
//!   wp5_setup check-cet <same arguments as complete, no stdin>
//!       secret-free cross-check of one pre-signed outcome (grid
//!       or tail 301/302): decode re-derives and verifies the
//!       whole setup, then this prints the row and the actual
//!       transaction outputs, so the driver can refuse a
//!       disagreement BEFORE attesting burns the oracle nonce
//!   wp5_setup cohort-setup <usd|eur|brl> <p0_cents> <mint_cents>
//!       <created_at> <user-secret-file> <hp-secret-file>
//!       <cohort-maturity>
//!       <normal-oracle-pubkey33-hex> <normal-nonce-pubkey33-hex>
//!       <normal-announced-at>
//!       <stress-oracle-pubkey33-hex> <stress-nonce-pubkey33-hex>
//!       <stress-announced-at> <expected-cohort-set-id-hex|->
//!       <cet-fee-sats> <refund-locktime> <refund-fee-each-sats>
//!       <funding-fee-each-sats>
//!       <user-utxo txid:vout:value_sats:script_hex>
//!       <hp-utxo txid:vout:value_sats:script_hex>
//!       <user-change-script-hex> <hp-change-script-hex>
//!       <setup-out-file>
//!       (A15 cohort vault: the pinned two-tier cohort set, no
//!       vault id in any oracle material, variable-length SFDC
//!       setup; created_at must be the cohort maturity minus one
//!       week, the terms rule, and a supplied expected set id
//!       that disagrees refuses before anything is signed)
//!   wp5_setup verify-cohort-setup <usd|eur|brl> <p0_cents>
//!       <mint_cents> <created_at> <user-pubkey33-hex>
//!       <hp-pubkey33-hex> <cohort-maturity>
//!       <normal-oracle-pubkey33-hex> <normal-nonce-pubkey33-hex>
//!       <normal-announced-at>
//!       <stress-oracle-pubkey33-hex> <stress-nonce-pubkey33-hex>
//!       <stress-announced-at> <expected-cohort-set-id-hex|->
//!       <setup-file>
//!       (secret-free reopening gate: decode the SFDC blob, which
//!       re-derives the plan and verifies both tier grids and the
//!       refund, and print the parameters it was bound to)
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
//! Insured terms v2 (DECISIONS.md section 43, `fund_fee.rs`):
//! `cohort-setup` and `verify-funding` take one optional trailing
//! block, and two secret-free modes require it --
//!   insured-v2 <epoch-id> <fund-script-hex> <epoch-seconds>
//!       <stability-bps> <new|recurring> <roll-charged|roll-waived>
//! The funding transaction then carries output 1, the exact
//! ledger premium to the epoch's n-of-n fund script, on the user
//! side; absent is the legacy v1 funding, byte for byte. The
//! funding modes require the epoch to be the vault's own
//! (maturity minus creation), so no driver prices a week of
//! insurance over a year of accrual. A premium below dust
//! refuses by name. `grid-v2` and `insured-v2` refuse together:
//! the fund is a cohort epoch, and the cohort table is its own
//! grid.
//!   wp5_setup insured-terms <usd|eur|brl> <p0_cents> <mint_cents>
//!       <created_at> <user-pubkey33-hex> <hp-pubkey33-hex>
//!       insured-v2 ...   (secret-free: derived premium, insured
//!       id and fee output only; the epoch length is the caller's
//!       stated one, because no transaction is built)
//!   wp5_setup insured-funding-psbt <usd|eur|brl> <p0_cents>
//!       <mint_cents> <created_at> <user-pubkey33-hex>
//!       <hp-pubkey33-hex> <funding-fee-each-sats> <user-utxo>
//!       <hp-utxo> <user-change-script-hex> <hp-change-script-hex>
//!       insured-v2 ...   (secret-free: the setup session needs
//!       every funding txid and fee outpoint before the
//!       consolidation and draws are pre-signed, and a PSBT needs
//!       no secret to exist)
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
    aggregate_internal_key, complete_cet, complete_signed_refund, decode_cohort_presigned_setup,
    decode_presigned_setup, encode_cohort_presigned_setup, encode_presigned_setup, funding_address,
    funding_psbt, funding_psbt_insured, funding_txout, payout_script_pubkey, presign_all_cets,
    presign_cohort_setup, sign_refund_tx, sign_roll_tx, sign_roll_withdraw_tx,
    verify_final_funding_tx, verify_final_funding_tx_insured, verify_signed_roll,
    verify_signed_roll_withdraw, CohortSet, CohortSetupParameters, CohortTierAnnouncement,
    Currency, FundingInput, GridVersion, InsuredVaultTerms, LeverageClass, OracleTier, VaultTerms,
    FUND_FEE_OUTPUT_VOUT,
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

/// Fresh secret randomness for one cohort signing session.
///
/// Deliberately NOT `nonce_seed`: the per-vault seed is
/// deterministic in the party secret and the library binds it to
/// the vault id, which was unique to the second a vault was
/// created. A cohort vault's terms are standardized -- created
/// exactly one week before a 00:00 UTC maturity -- so the same
/// parties rebuilding the same currency, entry and mint in one
/// cohort (a discarded setup retried against different funding
/// UTXOs, say) reproduce the same vault id under a different
/// funding outpoint. A deterministic master seed would then
/// reuse every MuSig2 secret nonce across different sighashes,
/// the key-leak shape `begin_cohort_signing` warns about ("the
/// master seed must still be fresh secret randomness per
/// vault/session"). One OS draw per party per invocation is
/// that contract, kept here rather than assumed of the caller.
fn fresh_session_seed() -> [u8; 32] {
    loop {
        let mut buf = [0u8; 32];
        std::fs::File::open("/dev/urandom")
            .and_then(|mut f| f.read_exact(&mut buf))
            .unwrap_or_else(|e| fail(&format!("cannot read /dev/urandom: {e}")));
        if buf != [0u8; 32] {
            return buf;
        }
    }
}

/// One announced tier point: exactly the 33 compressed bytes the
/// pin carries. An uncompressed or padded spelling of the same
/// point is refused rather than normalized, because
/// `cohort_set_id` hashes the compressed hex the operators
/// signed -- normalizing here could make two different pins name
/// one set.
fn parse_point33(s: &str, what: &str) -> [u8; 33] {
    let raw = hex_bytes(s, what);
    let arr: [u8; 33] = raw
        .try_into()
        .unwrap_or_else(|_| fail(&format!("{what} must be exactly 33 bytes hex")));
    if PublicKey::from_slice(&arr).is_err() {
        fail(&format!("{what} is not a pubkey point"));
    }
    arr
}

/// The pinned cohort set from the seven cohort arguments
/// (maturity, then oracle key / nonce point / announced-at per
/// tier) plus the expected-set-id argument that follows them.
/// The set validates its own schedule and points; a supplied
/// expected id (anything but `-`) must be the id these points
/// actually hash to, so a driver that pinned one cohort can
/// never be handed a setup for another by a crossed argument.
fn parse_cohort_set(args: &[String], at: usize, cur: Currency) -> CohortSet {
    let maturity = parse_u64(&args[at], "cohort maturity");
    let tier = |tier: OracleTier, base: usize, name: &str| CohortTierAnnouncement {
        tier,
        oracle_pubkey: parse_point33(&args[base], &format!("{name} oracle pubkey")),
        nonce_pubkey: parse_point33(&args[base + 1], &format!("{name} nonce pubkey")),
        announced_at: parse_u64(&args[base + 2], &format!("{name} announced_at")),
    };
    let set = CohortSet::new(
        cur,
        maturity,
        tier(OracleTier::Normal, at + 1, "normal"),
        tier(OracleTier::Stress, at + 4, "stress"),
    )
    .unwrap_or_else(|e| fail(&format!("cohort set refused: {e}")));
    let expected = &args[at + 7];
    if expected != "-" && expected.to_ascii_lowercase() != set.cohort_set_id_hex() {
        fail(&format!(
            "cohort points hash to cohort_set_id {}, not the expected \
             {expected}; refusing to build or verify a setup for a \
             cohort nobody pinned",
            set.cohort_set_id_hex()
        ));
    }
    set
}

/// The trailing `insured-v2` block over one vault's terms. The
/// library derives the premium and the insured id and refuses
/// dust, a non-Taproot fund script and a rate outside the decided
/// band; `funding` additionally requires the epoch to be the
/// vault's own length, because a transaction is about to carry
/// the premium.
fn parse_insured(block: &[String], terms: &VaultTerms, funding: bool) -> InsuredVaultTerms {
    let flag = |value: &str, yes: &str, no: &str| match value {
        v if v == yes => true,
        v if v == no => false,
        other => fail(&format!("insured-v2 flag {other} is not {yes}|{no}")),
    };
    let epoch_seconds = parse_u64(&block[3], "epoch seconds");
    if funding && epoch_seconds != terms.maturity - terms.created_at {
        fail(&format!(
            "insured epoch {epoch_seconds}s is not the vault's own {}s \
             (maturity minus creation); refusing to price one epoch \
             and fund another",
            terms.maturity - terms.created_at
        ));
    }
    InsuredVaultTerms::new(
        terms.clone(),
        block[1].clone(),
        ScriptBuf::from_bytes(hex_bytes(&block[2], "fund script")),
        epoch_seconds,
        block[4]
            .parse()
            .unwrap_or_else(|_| fail("stability bps is not a u32")),
        flag(&block[5], "new", "recurring"),
        flag(&block[6], "roll-charged", "roll-waived"),
    )
    .unwrap_or_else(|e| fail(&format!("insured terms refused: {e}")))
}

/// The v2 fields every insured mode prints, so a driver checks the
/// premium it computed from the ledger against the one the
/// builder placed, satoshi for satoshi.
fn print_insured(insured: &InsuredVaultTerms) {
    println!("insured_terms_version={}", insured.version());
    println!("insured_id={}", hex_string(&insured.insured_id));
    println!("epoch_id={}", insured.epoch_id);
    println!("premium_mint_fund_sats={}", insured.premium.mint_fund_sats);
    println!(
        "premium_stability_fund_sats={}",
        insured.premium.stability_fund_sats
    );
    println!("premium_roll_fund_sats={}", insured.premium.roll_fund_sats);
    println!("premium_sats={}", insured.premium.total_sats);
    println!("fund_fee_vout={FUND_FEE_OUTPUT_VOUT}");
    println!(
        "fund_script_hex={}",
        hex_string(insured.fund_script_pubkey.as_bytes())
    );
}

fn main() {
    let mut args: Vec<String> = std::env::args().skip(1).collect();
    // Grid v2 (DECISIONS.md section 39): one optional trailing
    // `grid-v2` token on the per-vault modes only. Absent is the
    // legacy linear grid, every existing invocation unchanged;
    // the cohort modes refuse it by name (the cohort table is its
    // own already-geometric grid, and a v2 tag byte would only
    // rename the vault under a pin that never named it), as do
    // keygen/pubkey, which build no terms at all.
    let grid_version = if args.last().map(String::as_str) == Some("grid-v2") {
        args.pop();
        GridVersion::V2Geometric
    } else {
        GridVersion::V1Linear
    };
    if grid_version == GridVersion::V2Geometric
        && !matches!(
            args.first().map(String::as_str),
            Some(
                "setup"
                    | "verify-funding"
                    | "complete"
                    | "check-cet"
                    | "roll-setup"
                    | "roll-withdraw-setup"
            )
        )
    {
        fail("grid-v2 names the per-vault grid only; cohort and key modes refuse it");
    }
    // Insured terms v2: one optional trailing seven-token block,
    // after any grid token is popped, so the two can be refused
    // together by name rather than one hiding the other.
    let insured_block = if args.len() >= 7 && args[args.len() - 7] == "insured-v2" {
        Some(args.split_off(args.len() - 7))
    } else {
        None
    };
    if insured_block.is_some() && grid_version == GridVersion::V2Geometric {
        fail("grid-v2 and insured-v2 refuse together; the epoch fund is a cohort, and the cohort table is its own grid");
    }
    if insured_block.is_some()
        && !matches!(
            args.first().map(String::as_str),
            Some("cohort-setup" | "verify-funding" | "insured-terms" | "insured-funding-psbt")
        )
    {
        fail("insured-v2 names the cohort funding path only (cohort-setup, verify-funding, insured-terms, insured-funding-psbt)");
    }
    if args.is_empty() {
        fail("usage: wp5_setup keygen|pubkey|setup|verify-funding|complete|cohort-setup|verify-cohort-setup|insured-terms|insured-funding-psbt|roll-setup|roll-withdraw-setup ...");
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
            let terms = VaultTerms::new_with_class_and_grid(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
                LeverageClass::TwoX,
                grid_version,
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
            let terms = VaultTerms::new_with_class_and_grid(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
                LeverageClass::TwoX,
                grid_version,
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
            let insured = insured_block
                .as_deref()
                .map(|block| parse_insured(block, &terms, true));
            match &insured {
                Some(insured) => verify_final_funding_tx_insured(
                    &tx,
                    insured,
                    &internal,
                    std::slice::from_ref(&user_input),
                    std::slice::from_ref(&hp_input),
                    &user_change,
                    &hp_change,
                    funding_fee_each,
                    funding_fee_each,
                ),
                None => verify_final_funding_tx(
                    &tx,
                    &terms,
                    &internal,
                    std::slice::from_ref(&user_input),
                    std::slice::from_ref(&hp_input),
                    &user_change,
                    &hp_change,
                    funding_fee_each,
                    funding_fee_each,
                ),
            }
            .unwrap_or_else(|e| fail(&format!("final funding tx refused: {e}")));
            println!("funding_txid={}", tx.compute_txid());
            if let Some(insured) = &insured {
                print_insured(insured);
            }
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
            let terms = VaultTerms::new_with_class_and_grid(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
                LeverageClass::TwoX,
                grid_version,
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

        "check-cet" => {
            // C8 remainder 5a: the pre-burn cross-check. Same
            // arguments as `complete`, no secret read at all.
            if args.len() != 9 {
                fail(
                    "usage: wp5_setup check-cet <usd|eur|brl> <p0> <mint> <created_at> \
                      <user-pk> <hp-pk> <setup-file> <step>",
                );
            }
            let user_pk = parse_pubkey33(&args[5], "user pubkey");
            let hp_pk = parse_pubkey33(&args[6], "hp pubkey");
            let terms = VaultTerms::new_with_class_and_grid(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
                LeverageClass::TwoX,
                grid_version,
            )
            .unwrap_or_else(|e| fail(&format!("vault terms refused: {e}")));
            let setup_bytes = std::fs::read(&args[7])
                .unwrap_or_else(|e| fail(&format!("cannot read setup file: {e}")));
            // Decode re-derives every outcome transaction and
            // verifies every adaptor signature and the refund;
            // a tampered or pre-tail setup refuses here, before
            // any nonce is at risk.
            let setup = decode_presigned_setup(&setup_bytes, &terms)
                .unwrap_or_else(|e| fail(&format!("setup refused: {e}")));
            let step: usize = args[8]
                .parse()
                .unwrap_or_else(|_| fail("step is not an unsigned integer"));
            let target = setup
                .presigned
                .get(step)
                .unwrap_or_else(|| fail("step outside the announced outcomes"));
            println!("step={}", target.payout.step);
            println!("price_cents={}", target.payout.price_cents);
            println!("user_sats={}", target.payout.user_sats);
            println!("hp_sats={}", target.payout.hp_sats);
            println!("outputs={}", target.tx.output.len());
            println!("user_output_sats={}", target.tx.output[0].value.to_sat());
            println!(
                "hp_output_sats={}",
                target
                    .tx
                    .output
                    .get(1)
                    .map(|o| o.value.to_sat())
                    .unwrap_or(0)
            );
            println!("fee_sats={}", target.fee_sats);
            println!("outcomes={}", setup.presigned.len());
        }

        "cohort-setup" => {
            if args.len() != 24 {
                fail(
                    "usage: wp5_setup cohort-setup <usd|eur|brl> <p0> <mint> \
                      <created_at> <user-secret> <hp-secret> <cohort-maturity> \
                      <normal-pk> <normal-nonce-pk> <normal-announced-at> \
                      <stress-pk> <stress-nonce-pk> <stress-announced-at> \
                      <expected-cohort-set-id|-> <cet-fee> <refund-locktime> \
                      <refund-fee-each> <funding-fee-each> <user-utxo> \
                      <hp-utxo> <user-change-script> <hp-change-script> \
                      <setup-out>",
                );
            }
            let cur = currency(&args[1]);
            let user_sk = load_secret(&args[5]);
            let hp_sk = load_secret(&args[6]);
            let user_pk = pubkey(&user_sk);
            let hp_pk = pubkey(&hp_sk);
            // 2x only, as every mode here: VaultTerms::new is the
            // 2x default and no argument names a class, so a 1.5x
            // cohort vault cannot be built from these arguments
            // by accident (the driver refuses a 1.5x pin by name
            // before it ever calls this).
            let terms = VaultTerms::new(
                user_pk.serialize(),
                hp_pk.serialize(),
                cur,
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
            )
            .unwrap_or_else(|e| fail(&format!("vault terms refused: {e}")));
            let set = parse_cohort_set(&args, 7, cur);
            // The set must be this vault's cohort before any PSBT
            // exists: same currency, and the vault's maturity the
            // cohort's 00:00 UTC (terms created exactly one week
            // before it), never a silently re-timed vault.
            set.validate_for_terms(&terms)
                .unwrap_or_else(|e| fail(&format!("cohort set is not this vault's: {e}")));
            let cet_fee = parse_u64(&args[15], "cet fee");
            let refund_locktime: u32 = args[16]
                .parse()
                .unwrap_or_else(|_| fail("refund locktime is not a u32"));
            let refund_fee_each = parse_u64(&args[17], "refund fee each");
            let funding_fee_each = parse_u64(&args[18], "funding fee each");
            let user_input = parse_utxo(&args[19], "user utxo");
            let hp_input = parse_utxo(&args[20], "hp utxo");
            let user_change = ScriptBuf::from_bytes(hex_bytes(&args[21], "user change script"));
            let hp_change = ScriptBuf::from_bytes(hex_bytes(&args[22], "hp change script"));

            let internal = aggregate_internal_key(&user_pk, &hp_pk)
                .unwrap_or_else(|e| fail(&format!("aggregate key failed: {e}")));
            // Insured v2 or legacy v1, one builder: output 0 is
            // the vault either way, so the cohort grids and refund
            // below pre-sign against whichever funding txid the
            // parties actually agreed, premium included or not.
            let insured = insured_block
                .as_deref()
                .map(|block| parse_insured(block, &terms, true));
            let psbt = match &insured {
                Some(insured) => funding_psbt_insured(
                    insured,
                    &internal,
                    std::slice::from_ref(&user_input),
                    std::slice::from_ref(&hp_input),
                    &user_change,
                    &hp_change,
                    funding_fee_each,
                    funding_fee_each,
                ),
                None => funding_psbt(
                    &terms,
                    &internal,
                    std::slice::from_ref(&user_input),
                    std::slice::from_ref(&hp_input),
                    &user_change,
                    &hp_change,
                    funding_fee_each,
                    funding_fee_each,
                ),
            }
            .unwrap_or_else(|e| fail(&format!("funding PSBT refused: {e}")));
            let funding_txid = psbt.unsigned_tx.compute_txid();
            let funding_outpoint = OutPoint {
                txid: funding_txid,
                vout: 0,
            };
            let funding = funding_txout(&terms, &internal)
                .unwrap_or_else(|e| fail(&format!("funding txout failed: {e}")));
            let parameters = CohortSetupParameters {
                funding_outpoint,
                cet_fee_sats: cet_fee,
                refund_locktime,
                refund_user_fee_sats: refund_fee_each,
                refund_hp_fee_sats: refund_fee_each,
            };
            let user_seed = fresh_session_seed();
            let mut hp_seed = fresh_session_seed();
            while hp_seed == user_seed {
                hp_seed = fresh_session_seed();
            }
            // Both secrets in one process, exactly the prototype
            // shape the per-vault setup already has; the library
            // runs the two real MuSig2 sessions and the
            // secret-free aggregation gate inside, so the
            // shortcut cannot drift from the exchange. A real
            // two-party setup exchanges pubnonces/partials
            // instead -- not this driver's claim.
            let presigned = presign_cohort_setup(
                &user_sk,
                &hp_sk,
                &set,
                &terms,
                &parameters,
                user_seed,
                hp_seed,
            )
            .unwrap_or_else(|e| fail(&format!("cohort pre-signing refused: {e}")));
            let setup = encode_cohort_presigned_setup(&presigned, &terms, &set)
                .unwrap_or_else(|e| fail(&format!("cohort setup encoding refused: {e}")));
            // Secret-free receiving gate over the exact bytes
            // about to be written, before they are written: the
            // decoder re-derives the plan, points, transactions
            // and fees from the terms and the pinned set and
            // verifies both grids and the refund, so what lands
            // on disk is what a reopening party with no secrets
            // would accept -- and the parameters it reports must
            // be the ones just signed, not merely some valid set.
            let reopened = decode_cohort_presigned_setup(&setup, &terms, &set)
                .unwrap_or_else(|e| fail(&format!("cohort setup refused by reopening gate: {e}")));
            if reopened.parameters != parameters
                || reopened.cohort_set_id != set.cohort_set_id()
                || reopened.normal.len() != presigned.normal.len()
                || reopened.stress.len() != presigned.stress.len()
            {
                fail("reopening gate disagrees with the signed cohort setup");
            }
            let refund_done = complete_signed_refund(
                &reopened.refund,
                &reopened.refund_sig,
                &terms,
                funding_outpoint,
                &funding,
                refund_locktime,
                refund_fee_each,
                refund_fee_each,
            )
            .unwrap_or_else(|e| fail(&format!("refund completion refused: {e}")));
            write_exclusive_0600(&args[23], &setup, "cohort setup file");

            let vault_address = funding_address(&internal, Network::Signet)
                .unwrap_or_else(|e| fail(&format!("funding address failed: {e}")));
            let user_payout = payout_script_pubkey(&user_pk.serialize())
                .unwrap_or_else(|e| fail(&format!("user payout script failed: {e}")));
            let hp_payout = payout_script_pubkey(&hp_pk.serialize())
                .unwrap_or_else(|e| fail(&format!("hp payout script failed: {e}")));
            println!("vault_id={}", hex_string(&terms.vault_id));
            println!("collateral_sats={}", terms.collateral_sats);
            println!("total_sats={}", terms.total_sats());
            println!("created_at={}", terms.created_at);
            println!("maturity={}", terms.maturity);
            println!("cohort_set_id={}", set.cohort_set_id_hex());
            println!("cohort_event_id={}", set.event_id());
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
            println!("refund_locktime={refund_locktime}");
            println!("cet_count_per_tier={}", reopened.normal.len());
            println!("normal_cet_count={}", reopened.normal.len());
            println!("stress_cet_count={}", reopened.stress.len());
            println!(
                "cet_count={}",
                reopened.normal.len() + reopened.stress.len()
            );
            println!(
                "bucket_min={}",
                reopened.normal.first().map_or(0, |c| c.cet.bucket)
            );
            println!(
                "bucket_max={}",
                reopened.normal.last().map_or(0, |c| c.cet.bucket)
            );
            println!("setup_bytes={}", setup.len());
            if let Some(insured) = &insured {
                print_insured(insured);
            }
        }
        "insured-terms" | "insured-funding-psbt" => {
            let mode = args[0].clone();
            let Some(block) = &insured_block else {
                fail(&format!("{mode} requires the trailing insured-v2 block"));
            };
            let want = if mode == "insured-terms" { 7 } else { 12 };
            if args.len() != want {
                fail(
                    "usage: wp5_setup insured-terms <usd|eur|brl> <p0> <mint> \
                      <created_at> <user-pk> <hp-pk> insured-v2 ... | \
                      insured-funding-psbt <usd|eur|brl> <p0> <mint> \
                      <created_at> <user-pk> <hp-pk> <funding-fee-each> \
                      <user-utxo> <hp-utxo> <user-change-script> \
                      <hp-change-script> insured-v2 ...",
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
            let insured = parse_insured(block, &terms, mode != "insured-terms");
            println!("vault_id={}", hex_string(&terms.vault_id));
            println!("collateral_sats={}", terms.collateral_sats);
            println!("total_sats={}", terms.total_sats());
            println!("created_at={}", terms.created_at);
            println!("maturity={}", terms.maturity);
            if mode == "insured-funding-psbt" {
                let funding_fee_each = parse_u64(&args[7], "funding fee each");
                let user_input = parse_utxo(&args[8], "user utxo");
                let hp_input = parse_utxo(&args[9], "hp utxo");
                let user_change = ScriptBuf::from_bytes(hex_bytes(&args[10], "user change script"));
                let hp_change = ScriptBuf::from_bytes(hex_bytes(&args[11], "hp change script"));
                let internal = aggregate_internal_key(&user_pk, &hp_pk)
                    .unwrap_or_else(|e| fail(&format!("aggregate key failed: {e}")));
                let psbt = funding_psbt_insured(
                    &insured,
                    &internal,
                    std::slice::from_ref(&user_input),
                    std::slice::from_ref(&hp_input),
                    &user_change,
                    &hp_change,
                    funding_fee_each,
                    funding_fee_each,
                )
                .unwrap_or_else(|e| fail(&format!("funding PSBT refused: {e}")));
                let funding = funding_txout(&terms, &internal)
                    .unwrap_or_else(|e| fail(&format!("funding txout failed: {e}")));
                println!(
                    "vault_script_hex={}",
                    hex_string(funding.script_pubkey.as_bytes())
                );
                println!("funding_txid={}", psbt.unsigned_tx.compute_txid());
                println!("funding_psbt={}", base64_encode(&psbt.serialize()));
                println!("output_count={}", psbt.unsigned_tx.output.len());
            }
            print_insured(&insured);
        }
        "verify-cohort-setup" => {
            if args.len() != 16 {
                fail(
                    "usage: wp5_setup verify-cohort-setup <usd|eur|brl> <p0> \
                      <mint> <created_at> <user-pk> <hp-pk> <cohort-maturity> \
                      <normal-pk> <normal-nonce-pk> <normal-announced-at> \
                      <stress-pk> <stress-nonce-pk> <stress-announced-at> \
                      <expected-cohort-set-id|-> <setup-file>",
                );
            }
            let cur = currency(&args[1]);
            let user_pk = parse_pubkey33(&args[5], "user pubkey");
            let hp_pk = parse_pubkey33(&args[6], "hp pubkey");
            let terms = VaultTerms::new(
                user_pk.serialize(),
                hp_pk.serialize(),
                cur,
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
            )
            .unwrap_or_else(|e| fail(&format!("vault terms refused: {e}")));
            let set = parse_cohort_set(&args, 7, cur);
            let setup_bytes = std::fs::read(&args[15])
                .unwrap_or_else(|e| fail(&format!("cannot read cohort setup file: {e}")));
            // The decoder is the gate: exact SFDC length for the
            // re-derived plan, vault and set ids in the header,
            // every bucket in band and in plan order, both grids
            // and the refund verified with no secrets. A tampered
            // signature, a swapped cohort and per-vault SFD1
            // bytes all refuse here by name.
            let setup = decode_cohort_presigned_setup(&setup_bytes, &terms, &set)
                .unwrap_or_else(|e| fail(&format!("cohort setup refused: {e}")));
            let p = setup.parameters;
            let internal = aggregate_internal_key(&user_pk, &hp_pk)
                .unwrap_or_else(|e| fail(&format!("aggregate key failed: {e}")));
            let funding = funding_txout(&terms, &internal)
                .unwrap_or_else(|e| fail(&format!("funding txout failed: {e}")));
            let refund_done = complete_signed_refund(
                &setup.refund,
                &setup.refund_sig,
                &terms,
                p.funding_outpoint,
                &funding,
                p.refund_locktime,
                p.refund_user_fee_sats,
                p.refund_hp_fee_sats,
            )
            .unwrap_or_else(|e| fail(&format!("refund completion refused: {e}")));
            println!("verified=true");
            println!("vault_id={}", hex_string(&terms.vault_id));
            println!("cohort_set_id={}", set.cohort_set_id_hex());
            println!("cohort_event_id={}", set.event_id());
            println!("created_at={}", terms.created_at);
            println!("maturity={}", terms.maturity);
            println!("collateral_sats={}", terms.collateral_sats);
            println!("total_sats={}", terms.total_sats());
            println!("funding_txid={}", p.funding_outpoint.txid);
            println!("funding_vout={}", p.funding_outpoint.vout);
            println!("cet_fee_sats={}", p.cet_fee_sats);
            println!("refund_locktime={}", p.refund_locktime);
            println!("refund_user_fee_sats={}", p.refund_user_fee_sats);
            println!("refund_hp_fee_sats={}", p.refund_hp_fee_sats);
            println!("refund_txid={}", refund_done.compute_txid());
            println!("refund_tx_hex={}", serialize_hex(&refund_done));
            println!("cet_count_per_tier={}", setup.normal.len());
            println!("normal_cet_count={}", setup.normal.len());
            println!("stress_cet_count={}", setup.stress.len());
            println!("cet_count={}", setup.normal.len() + setup.stress.len());
            println!(
                "bucket_min={}",
                setup.normal.first().map_or(0, |c| c.cet.bucket)
            );
            println!(
                "bucket_max={}",
                setup.normal.last().map_or(0, |c| c.cet.bucket)
            );
            println!("setup_bytes={}", setup_bytes.len());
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
            let terms = VaultTerms::new_with_class_and_grid(
                user_pk.serialize(),
                hp_pk.serialize(),
                currency(&args[1]),
                parse_u64(&args[2], "p0_cents"),
                parse_u64(&args[3], "mint_cents"),
                parse_u64(&args[4], "created_at"),
                LeverageClass::TwoX,
                grid_version,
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
