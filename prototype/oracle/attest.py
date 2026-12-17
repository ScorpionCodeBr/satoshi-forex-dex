# SFD oracle CLI (PHASE1_PLAN.md WP3): keygen / attest / verify.
#
# The oracle test key lives OUTSIDE the repo
# (~/.config/sfd-oracle/oracle_key.json, mode 0600) and is never
# committed, printed, or logged. Only its public key is recorded
# (in the run output and RUNBOOK.md). Signet prototype only.

import argparse
import datetime
import json
import os
import secrets
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import btc_brl_feed  # noqa: E402
import oracle  # noqa: E402
import ptax_feed  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

KEY_PATH = Path.home() / ".config" / "sfd-oracle" / "oracle_key.json"
RUNS_DIR = Path(__file__).resolve().parent / "runs"


def _write_exclusive(path, text, mode=0o600):
    # Create-only durable write. keygen used to check exists()
    # and then write_text: a dangling symlink at the key path
    # read as "does not exist", so the secret was written
    # through the link to its target; the file also sat at the
    # umask default mode (group-readable here) until the chmod
    # after the write, and two concurrent keygens both passed
    # the check, the second silently replacing the key whose
    # public half the first had just printed for pinning. The
    # run evidence had the same shape: a second attest in the
    # same second (or a planted symlink at that second's name)
    # overwrote the first attestation/halt record. O_EXCL with
    # O_NOFOLLOW makes creation itself the check -- an existing
    # file or any symlink refuses -- the mode applies from the
    # first byte, and file + directory are fsynced before the
    # caller claims the record exists. Reproduced 2026-12-14.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                 | os.O_NOFOLLOW, mode)
    try:
        data = text.encode("utf-8")
        while data:
            data = data[os.write(fd, data):]
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        os.unlink(path)
        raise
    os.close(fd)
    dir_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _write_evidence(stem, record):
    # Evidence names carry one-second resolution; a collision
    # (same-second rerun, planted symlink) takes the next free
    # suffix instead of overwriting or following the link.
    text = json.dumps(record, indent=2, sort_keys=True,
                      allow_nan=False)
    for n in range(1, 101):
        name = f"{stem}.json" if n == 1 else f"{stem}-{n}.json"
        path = RUNS_DIR / name
        try:
            _write_exclusive(path, text, 0o644)
            return path
        except FileExistsError:
            continue
    raise FileExistsError(f"no free evidence name for {stem}")


def load_secret():
    # Strict load + exact writer shape: a key file carrying
    # "secret_hex" twice used to sign under whichever secret
    # came last, silently (reproduced 2026-12-13) -- the
    # attestation then fails the pin downstream, or worse,
    # matches a pin taken from the wrong key. Anything but the
    # one field keygen writes refuses.
    # A symlinked key path or a group/other-readable key file
    # refuses: the runbook's mode-0600 promise is checked, not
    # assumed, before anything signs under the secret.
    fd = os.open(KEY_PATH, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if os.fstat(fd).st_mode & 0o077:
            raise ValueError(
                "oracle key file is group/other-accessible; "
                "chmod 0600 it before signing")
        chunks = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(fd)
    data = oracle.strict_json_loads(b"".join(chunks).decode("utf-8"),
                                    "oracle key file")
    if not isinstance(data, dict) or set(data) != {"secret_hex"} \
            or not isinstance(data["secret_hex"], str):
        raise ValueError(
            "oracle key file is malformed; refusing to sign")
    secret = bytes.fromhex(data["secret_hex"])
    if len(secret) != 32:
        raise ValueError("oracle secret must be 32 bytes; refusing")
    return secret


def cmd_keygen(_args):
    secret = secrets.token_bytes(32)
    KEY_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        _write_exclusive(KEY_PATH,
                         json.dumps({"secret_hex": secret.hex()}))
    except FileExistsError:
        print(f"refusing to overwrite existing key at {KEY_PATH}")
        return 1
    print(f"oracle key written to {KEY_PATH} (mode 0600, outside the repo)")
    print(f"oracle public key: {pubkey_from_secret(secret).hex()}")
    return 0


def collect_brl_inputs(today=None, spot_fetcher=None,
                       ptax_fetcher=None):
    """SATBRL inputs for oracle.build_round (--with-brl).

    Returns (build_round_kwargs, spot_prices, spot_errors,
    halt_reasons). On success build_round_kwargs carries
    the PTAX buy/sell micro pair, ptax_date and
    btc_brl_spot_prices, and halt_reasons is empty. A PTAX
    fetch failure is a halt here, not a build_round input:
    there is no fix to judge, so kwargs is None and
    halt_reasons names the failure -- the caller records
    the halt and issues no signature. Spot failures are
    not decided here: prices/errors pass through as the
    other legs' do, and fewer than 3 venues halts inside
    build_round by name. `today` defaults to the current
    America/Sao_Paulo date (PTAX is a Brasilia fixing;
    the walk back over weekend/holiday no-fix days is
    ptax_feed.fetch_latest_ptax's). Both fetchers are
    injectable so this is unit-testable with no key and
    no network: spot_fetcher() -> (prices, errors),
    ptax_fetcher(today) -> the ptax_feed fix dict.
    """
    if today is None:
        today = datetime.datetime.now(
            ZoneInfo("America/Sao_Paulo")).date()
    try:
        spot_prices, spot_errors = (
            spot_fetcher or btc_brl_feed.fetch_btc_brl_spot)()
    except Exception as exc:  # noqa: BLE001 - halt via build_round
        spot_prices = {}
        spot_errors = {"btc_brl_spot": str(exc) or repr(exc)}
    try:
        fix = (ptax_fetcher
               or ptax_feed.fetch_latest_ptax)(today)
        kwargs = {
            "ptax_buy_usd_brl_micro":
                fix["ptax_buy_usd_brl_micro"],
            "ptax_sell_usd_brl_micro":
                fix["ptax_sell_usd_brl_micro"],
            "ptax_date": fix["ptax_date"],
            "btc_brl_spot_prices": spot_prices,
        }
    except Exception as exc:  # noqa: BLE001 - named halt, no signature
        return None, spot_prices, spot_errors, [
            f"brl: PTAX fetch failed: {exc}"]
    return kwargs, spot_prices, spot_errors, []


def cmd_attest(args):
    secret = load_secret()
    pubkey = pubkey_from_secret(secret)
    samples = oracle.fetch_minute_medians(minutes=90)
    window = oracle.latest_full_window(samples)
    if window is None:
        print("HALT: no fully covered 1-hour TWAP window from candle medians")
        return 2
    start, end, window_samples = window
    btc_twap = oracle.twap(window_samples, start, end)
    btc_spot, btc_err = oracle.fetch_btc_usd_spot()
    btc_eur_spot, be_err = oracle.fetch_btc_eur_spot()
    eur_usd, eur_err, ecb_date = oracle.fetch_eur_usd()
    print(f"btc_usd spot: {btc_spot} errors: {btc_err}")
    print(f"btc_eur spot: {btc_eur_spot} errors: {be_err}")
    print(f"eur_usd: {eur_usd} ecb_date: {ecb_date} errors: {eur_err}")
    brl_kwargs = {}
    if getattr(args, "with_brl", False):
        brl_kwargs, brl_spot, brl_err, brl_halts = \
            collect_brl_inputs()
        print(f"btc_brl spot: {brl_spot} errors: {brl_err}")
        if brl_halts:
            # No PTAX fix, no round: halt evidence with
            # round None, no signature -- the same record
            # shape a build_round precondition halt takes.
            RUNS_DIR.mkdir(exist_ok=True)
            stamp = time.strftime("%Y-%m-%dT%H%M%SZ",
                                  time.gmtime())
            record = {"halted": True,
                      "halt_reasons": brl_halts,
                      "round": None}
            path = _write_evidence(f"halt-{stamp}", record)
            print(f"HALT (no signature issued): {brl_halts}")
            print(f"halt record: {path}")
            return 2
        print(f"ptax: buy {brl_kwargs['ptax_buy_usd_brl_micro']} "
              f"sell {brl_kwargs['ptax_sell_usd_brl_micro']} "
              f"micro date {brl_kwargs['ptax_date']}")
    print(f"btc_usd 1h TWAP: {btc_twap:.2f} window {start}..{end} "
          f"({len(window_samples)} minute medians)")
    rnd, halts = oracle.build_round(
        btc_usd_twap=btc_twap, twap_start=start, twap_end=end,
        btc_usd_spot_prices=btc_spot, btc_eur_spot_prices=btc_eur_spot,
        eur_usd_prices=eur_usd, ecb_date=ecb_date, **brl_kwargs)
    RUNS_DIR.mkdir(exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H%M%SZ", time.gmtime())
    if halts:
        record = {"halted": True, "halt_reasons": halts, "round": rnd}
        path = _write_evidence(f"halt-{stamp}", record)
        print(f"HALT (no signature issued): {halts}")
        print(f"halt record: {path}")
        return 2
    signed = oracle.sign_round(rnd, secret)
    failures = oracle.verify_round(signed, pubkey)
    path = _write_evidence(f"attestation-{stamp}", signed)
    print(f"attestation: {path}")
    print(json.dumps(signed, indent=2, sort_keys=True, allow_nan=False))
    print(f"oracle public key: {pubkey.hex()}")
    print(f"self-verify failures: {failures}")
    return 0 if not failures else 3


def cmd_verify(args):
    try:
        signed = oracle.strict_json_loads(
            Path(args.file).read_text(), "attestation file")
    except (OSError, ValueError) as exc:
        # Same strict load as the lifecycle CLI: a file with a
        # duplicated field must not verify OK here while the
        # ledger refuses it there.
        print(f"FAIL: {exc}")
        return 1
    pubkey = bytes.fromhex(args.pubkey) if args.pubkey else pubkey_from_secret(load_secret())
    failures = oracle.verify_round(signed, pubkey)
    if failures:
        print("FAIL:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("OK: signature, freshness, sources, divergence and derived "
          "BTC/EUR all verify")
    return 0


def main():
    parser = argparse.ArgumentParser(description="SFD Phase 1 oracle (WP3)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    attest_parser = sub.add_parser("attest")
    attest_parser.add_argument(
        "--with-brl", action="store_true",
        help="carry the Phase 2 SATBRL leg: fetch the PTAX "
             "fix (walking back over no-fix days) and live "
             "BTC/BRL spot; a PTAX failure halts with no "
             "signature")
    verify = sub.add_parser("verify")
    verify.add_argument("file")
    verify.add_argument("--pubkey", help="oracle public key hex (default: local key)")
    args = parser.parse_args()
    return {"keygen": cmd_keygen, "attest": cmd_attest,
            "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
