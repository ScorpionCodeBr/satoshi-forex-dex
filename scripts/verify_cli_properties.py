#!/usr/bin/env python3
"""Adversarial property verification of the SFD lifecycle CLI.

Phase 3 preparation (ROADMAP.md: formal verification), done
locally ahead of that phase and mirroring the other
scripts/verify_*_properties.py verifiers. This is property
verification over a deterministic grid -- it is NOT a formal
proof and NOT an independent audit; both Phase 3 audits and
any mainnet step remain future and owner-gated.

The subject is prototype/cli.py, the only small prototype
module that had no property verifier and no tests of its own:
the WP4 dry-run driver (pin-oracle / mint / status / settle /
roll / cross-check over the hash-chained ledger) plus the
read-only chain-view commands. The ledger, lifecycle and
chain-view arithmetic are verified by their own scripts; this
one verifies the CLI's own contract, as a user and as an
attacker:

- every command's exit code tells the truth: 0 only when the
  named work was done and (for status) the ledger is sound,
  2 for a refused command line, 1 for a refused operation,
  3 for a chain view that is not ready, 4 for a cross-check
  outside tolerance, 5 for an unsound ledger. A refusal
  writes nothing, calls no chain endpoint, prints no
  traceback and never echoes unbounded or control-character
  input back at the terminal.
- the command line is unambiguous: a single-value option
  given twice is refused instead of last-wins (the same rule
  strict_json_loads applies to duplicate JSON names), option
  abbreviations are not guessed, and numbers and keys are
  canonical -- ASCII decimal with no sign games, underscores,
  surrounding space, leading zeros or non-ASCII digits, hex
  with no embedded space. Money fields that Python's int()
  and bytes.fromhex() would quietly accept in another
  spelling are refused at the parser.
- --broadcast is refused for every command before anything
  is read, written or fetched; an unlabelled operator P0, an
  attestation without its key (or the reverse), and an empty
  string standing in for either are all refused.
- valid work is deterministic (the same mint in two fresh
  directories is byte-identical), writes exactly the ledger,
  and the recorded collateral satisfies the documented floor
  interval judged with exact fractions, never recomputed by
  the implementation's own formula.

Chain commands are network commands by design (read-only
Signet public APIs); here their three entry points are
replaced by recording stubs, so this script makes no network
call and can assert that a refused command line never
reaches an endpoint. What the stubs return is judged only
for the CLI's exit-code and argument-forwarding contract,
never as chain evidence. A subprocess section re-checks the
load-bearing exit codes through the real interpreter, where
an uncaught exception would show as a traceback.
"""

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "prototype"))

import chainview  # noqa: E402
import cli  # noqa: E402
import lifecycle  # noqa: E402

USER = ("0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959"
        "f2815b16f81798")
HP = ("02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09"
      "b95c709ee5")
ORACLE = USER[2:]
CHECKS = 0
FAILURES = []
CALLS = []
READY = {"value": True}


def check(name, ok, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILURES.append((name, detail))


def _stub(name):
    def fn(*args, **kwargs):
        CALLS.append((name, args, kwargs))
        return {"ready": READY["value"], "stub": name}
    return fn


chainview.funding_status = _stub("funding_status")
chainview.utxo_status = _stub("utxo_status")
chainview.tx_status = _stub("tx_status")


def run(argv):
    """cli.main in-process: (exit code, stdout, stderr).

    An uncaught exception is reported as code 'crash' so the
    grid records it as a failure instead of dying on it.
    """
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    except Exception as exc:  # noqa: BLE001 - judged, not hidden
        code = f"crash:{type(exc).__name__}"
    return code, out.getvalue(), err.getvalue()


class Case:
    """One fresh directory per case, so writes are attributable."""

    def __init__(self, base, name):
        self.dir = Path(base) / name
        self.dir.mkdir(parents=True)
        self.ledger = self.dir / "sfd.jsonl"

    def run(self, argv, ledger=True):
        prefix = ["--ledger", str(self.ledger)] if ledger else []
        return run(prefix + list(argv))

    def files(self):
        return sorted(p.name for p in self.dir.iterdir())


def mint_argv(**over):
    fields = {"--currency": "USD", "--p0-cents": "10000000",
              "--mint-cents": "10000", "--user-pubkey": USER,
              "--hp-pubkey": HP, "--created-at": "1700000000"}
    fields.update(over)
    argv = ["mint"]
    for key, value in fields.items():
        if value is not None:
            argv += [key, value]
    return argv + ["--operator-p0"]


def refused(case, name, argv, codes=(1, 2), ledger=True):
    before = len(CALLS)
    code, out, err = case.run(argv, ledger=ledger)
    check(name + ":code", code in codes, f"{argv} -> {code} {err[:200]}")
    check(name + ":no-traceback", "Traceback" not in err + out)
    check(name + ":bounded-error", len(err) < 1200, str(len(err)))
    check(name + ":no-control-echo",
          all(c in "\n\t" or c >= " " for c in err), repr(err[:200]))
    check(name + ":no-endpoint", len(CALLS) == before)
    return code, out, err


def main():
    base = tempfile.mkdtemp(prefix="sfd-cli-verify-")
    n = [0]

    def fresh():
        n[0] += 1
        return Case(base, f"c{n[0]}")

    # -- valid work: deterministic, exact, only the ledger ----
    entries = {}
    for currency in ("USD", "EUR", "BRL"):
        case = fresh()
        code, out, err = case.run(mint_argv(**{"--currency": currency}))
        check(f"mint-{currency}:code", code == 0, err)
        entry = json.loads(out)
        entries[currency] = (case, entry)
        exact = Fraction(10_000 * 10**8, 10_000_000)
        check(f"mint-{currency}:collateral-floor",
              entry["collateral_sats_per_side"] <= exact
              < entry["collateral_sats_per_side"] + 1)
        check(f"mint-{currency}:total",
              entry["total_sats"] == 2 * entry["collateral_sats_per_side"])
        check(f"mint-{currency}:labelled",
              entry["p0_source"] == "operator-asserted-fixture"
              and entry["mode"] == "dry-run")
        check(f"mint-{currency}:one-line",
              len(case.ledger.read_text().splitlines()) == 1)
        check(f"mint-{currency}:only-ledger",
              case.files() == ["sfd.jsonl"], str(case.files()))
        code, out, _ = case.run(["status"])
        check(f"status-sound-{currency}", code == 0
              and json.loads(out)["entries"] == 1)
    twin = fresh()
    code, _, _ = twin.run(mint_argv())
    check("determinism", code == 0 and twin.ledger.read_bytes()
          == entries["USD"][0].ledger.read_bytes())
    # A missing ledger is a refusal, never an empty book: the
    # hidden clients found a typo'd path exiting 0 with zero
    # entries, and DECISIONS.md section 53 counts the fix among
    # the C7 client findings closed ("missing ledger refused",
    # 2026-12-18; MANUAL.md promises the same non-zero exit).
    # This grid predates that decision and used to demand
    # the old empty success. The
    # decided rule, exact: every command that reads an existing
    # ledger (status / cross-check / settle / roll) refuses a
    # ledger that does not exist with code 1, by name, printing
    # no success output and creating nothing -- only pin-oracle
    # or mint creates one (both proved on fresh directories in
    # this grid). The settle/roll attestation path does not exist
    # either, so the ledger refusal is also proved to come first.
    for name, argv in (
            ("status", ["status"]),
            ("cross-check", ["cross-check"]),
            ("settle", ["settle", "--vault-id", "v1",
                        "--attestation", "nope.json",
                        "--oracle-pubkey", ORACLE]),
            ("roll", ["roll", "--vault-id", "v1",
                      "--attestation", "nope.json",
                      "--oracle-pubkey", ORACLE])):
        case = fresh()
        _, out, err = refused(case, f"{name}-missing-ledger", argv,
                              codes=(1,))
        check(f"{name}-missing-ledger:named",
              "does not exist" in err
              and "only pin-oracle or mint creates one" in err,
              err[:200])
        check(f"{name}-missing-ledger:no-success-output",
              out == "", out[:200])
        check(f"{name}-missing-ledger:stays-absent",
              case.files() == [], str(case.files()))

    # -- status must not fake success on an unsound ledger ----
    case = fresh()
    case.run(mint_argv())
    entry = json.loads(case.ledger.read_text())
    entry["p0_cents"] = 1
    entry.pop("entry_hash")
    entry["entry_hash"] = hashlib.sha256(
        lifecycle._canonical(entry)).hexdigest()
    case.ledger.write_text(json.dumps(entry, sort_keys=True) + "\n")
    code, out, _ = case.run(["status"])
    check("status-tampered:flagged",
          json.loads(out)["mint_record_mismatch_vaults"] != [])
    check("status-tampered:code", code == 5,
          f"rechained tamper exited {code}, not 5")
    case = fresh()
    case.ledger.write_text("not json\n")
    refused(case, "status-corrupt", ["status"], codes=(1,))
    case = fresh()
    target = case.dir / "elsewhere.jsonl"
    target.write_text("")
    os.symlink(target, case.ledger)
    refused(case, "status-symlink", ["status"], codes=(1,))

    # -- non-canonical numbers never reach the ledger ---------
    bad_numbers = ["1.0", "1e7", "0x10", "0b101", "0o17", "10_000",
                   "+100", " 100", "100 ", "0100", "-0", "", "1,000",
                   "NaN", "inf", "1.5", "100\n", "١٠٠", "²", "१००",
                   "１２３", "1" * 21, "9" * 5000, "--5", "1-1"]
    for field in ("--p0-cents", "--mint-cents", "--created-at"):
        for value in bad_numbers:
            case = fresh()
            refused(case, f"number{field}={value[:12]!r}",
                    mint_argv(**{field: value}), codes=(2,))
            check(f"number{field}={value[:12]!r}:nothing-written",
                  case.files() == [])
    for value in bad_numbers:
        case = fresh()
        refused(case, f"number--now={value[:12]!r}",
                mint_argv() + ["--now", value], codes=(2,))
    for field, value in (("--p0-cents", "0"), ("--p0-cents", "-1"),
                         ("--mint-cents", "0"), ("--mint-cents", "-5"),
                         ("--created-at", "-5"),
                         ("--p0-cents", str(2**64)),
                         ("--mint-cents", str(2**64))):
        case = fresh()
        refused(case, f"range{field}={value}",
                mint_argv(**{field: value}), codes=(1,))
        check(f"range{field}={value}:nothing-written", case.files() == [])

    # -- ambiguity: duplicates and abbreviations --------------
    dupes = [
        ["mint", "--p0-cents", "20000000"],
        ["mint", "--currency", "EUR"],
        ["mint", "--user-pubkey", HP],
        ["mint", "--created-at", "1"],
        ["mint", "--operator-p0"],
        ["mint", "--p0-cents=20000000"],
    ]
    for extra in dupes:
        case = fresh()
        refused(case, f"duplicate{extra[1]}",
                mint_argv() + extra[1:], codes=(2,))
        check(f"duplicate{extra[1]}:nothing-written", case.files() == [])
    case = fresh()
    refused(case, "duplicate-ledger",
            ["--ledger", str(case.dir / "a.jsonl"),
             "--ledger", str(case.dir / "b.jsonl"), "status"],
            codes=(2,), ledger=False)
    check("duplicate-ledger:nothing-written", case.files() == [])
    for argv in (["mint", "--curr", "USD"], ["mint", "--p0", "1"],
                 ["mint", "--operator"], ["mint", "--user", USER],
                 ["pin-oracle", "--oracle", ORACLE],
                 ["chain-tx", "a" * 64, "--expect-v", "2"]):
        refused(fresh(), f"abbreviation{argv[-2] if len(argv) > 2 else argv}",
                argv, codes=(2,))
    refused(fresh(), "abbreviation-ledger",
            ["--led", "x.jsonl", "status"], codes=(2,), ledger=False)
    refused(fresh(), "abbreviation-broadcast",
            ["--broad", "status"], codes=(2,), ledger=False)

    # -- shape of the command line ----------------------------
    for name, argv in (
            ("no-command", []), ("bad-command", ["deploy"]),
            ("case-command", ["MINT"]), ("unknown-flag",
             mint_argv() + ["--mainnet"]),
            ("extra-positional", ["status", "extra"]),
            ("lowercase-currency", mint_argv(**{"--currency": "usd"})),
            ("other-currency", mint_argv(**{"--currency": "JPY"})),
            ("huge-currency", mint_argv(**{"--currency": "U" * 100_000})),
            ("escape-currency",
             mint_argv(**{"--currency": "\x1b[31mUSD\x07"})),
            ("escape-unknown", ["status", "--\x1b[31mx"]),
            ("missing-p0", mint_argv(**{"--p0-cents": None})),
            ("missing-user", mint_argv(**{"--user-pubkey": None})),
            ("missing-value", ["mint", "--currency"]),
            ("unlabelled-p0", mint_argv()[:-1]),
            ("settle-missing-key", ["settle", "--vault-id", "a" * 64,
                                    "--attestation", "x.json"])):
        case = fresh()
        refused(case, name, argv)
        check(name + ":nothing-written", case.files() == [])

    # -- keys: canonical hex, real points, distinct parties ---
    bad_keys = [" ".join(USER[i:i + 2] for i in range(0, len(USER), 2)),
                "0x" + USER, USER[:-1], USER + "00", "", "zz" * 33,
                USER.upper().replace("A", "G", 1), "02" + "ff" * 32,
                "05" + USER[2:], USER + "\n", " " + USER]
    for value in bad_keys:
        case = fresh()
        refused(case, f"user-key={value[:14]!r}",
                mint_argv(**{"--user-pubkey": value}))
        check(f"user-key={value[:14]!r}:nothing-written",
              case.files() == [])
    case = fresh()
    refused(case, "same-party", mint_argv(**{"--hp-pubkey": USER}),
            codes=(1,))
    case = fresh()
    code, _, err = case.run(["pin-oracle", "--oracle-pubkey", ORACLE])
    check("pin", code == 0, err)
    code, out, _ = case.run(["pin-oracle", "--oracle-pubkey", ORACLE])
    check("pin-idempotent", code == 0
          and json.loads(out).get("already_pinned") is True)
    refused(case, "pin-rotation",
            ["pin-oracle", "--oracle-pubkey", HP[2:]], codes=(1,))
    refused(fresh(), "pin-spaced-hex",
            ["pin-oracle", "--oracle-pubkey",
             " ".join(ORACLE[i:i + 2] for i in range(0, 64, 2))])

    # -- attestations: files that are not there, not JSON -----
    att = ["mint", "--currency", "USD", "--p0-cents", "10000000",
           "--user-pubkey", USER, "--hp-pubkey", HP]
    case = fresh()
    refused(case, "attestation-missing-file",
            att + ["--attestation", str(case.dir / "nope.json"),
                   "--oracle-pubkey", ORACLE], codes=(1,))
    refused(case, "attestation-directory",
            att + ["--attestation", str(case.dir),
                   "--oracle-pubkey", ORACLE], codes=(1,))
    for name, blob in (("not-utf8", b"\xff\xfe{}"),
                       ("not-json", b"{"),
                       ("duplicate-keys", b'{"a": 1, "a": 2}'),
                       ("nan", b'{"a": NaN}'), ("empty", b""),
                       ("a-list", b"[]"), ("huge", b"{" + b" " * 200_000)):
        case = fresh()
        (case.dir / "round.json").write_bytes(blob)
        refused(case, f"attestation-{name}",
                att + ["--attestation", str(case.dir / "round.json"),
                       "--oracle-pubkey", ORACLE], codes=(1,))
        check(f"attestation-{name}:no-ledger",
              not case.ledger.exists())
    refused(fresh(), "attestation-without-key",
            att + ["--attestation", "x.json"], codes=(2,))
    refused(fresh(), "key-without-attestation",
            att + ["--oracle-pubkey", ORACLE], codes=(2,))
    refused(fresh(), "attestation-and-operator",
            att + ["--attestation", "x.json",
                   "--oracle-pubkey", ORACLE, "--operator-p0"], codes=(2,))
    for name, extra in (("empty-attestation", ["--attestation", ""]),
                        ("empty-oracle-key", ["--oracle-pubkey", ""]),
                        ("empty-both", ["--attestation", "",
                                        "--oracle-pubkey", ""])):
        case = fresh()
        refused(case, name, mint_argv() + extra)
        check(name + ":nothing-written", case.files() == [],
              "an empty string must not pass as an absent option")
    case = fresh()
    (case.dir / "round.json").write_text("{}")
    for command in ("settle", "roll"):
        refused(case, f"{command}-unknown-vault",
                [command, "--vault-id", "a" * 64, "--attestation",
                 str(case.dir / "round.json"),
                 "--oracle-pubkey", ORACLE], codes=(1,))
        refused(case, f"{command}-missing-file",
                [command, "--vault-id", "a" * 64, "--attestation",
                 str(case.dir / "nope.json"),
                 "--oracle-pubkey", ORACLE], codes=(1,))

    # -- broadcast: refused first, for every command ----------
    for argv in (["status"], ["cross-check"], mint_argv(),
                 ["pin-oracle", "--oracle-pubkey", ORACLE],
                 ["chain-status"], ["chain-utxos"],
                 ["chain-tx", "a" * 64]):
        case = fresh()
        code, _, err = refused(case, f"broadcast-{argv[0]}",
                               ["--broadcast", "--ledger",
                                str(case.ledger)] + argv,
                               codes=(2,), ledger=False)
        check(f"broadcast-{argv[0]}:nothing-written", case.files() == [])

    # -- chain commands: stubbed endpoints, exact forwarding --
    READY["value"] = True
    for command, fn in (("chain-status", "funding_status"),
                        ("chain-utxos", "utxo_status")):
        code, out, _ = fresh().run([command])
        check(f"{command}-ready", code == 0 and CALLS[-1][0] == fn)
        READY["value"] = False
        code, _, _ = fresh().run([command])
        check(f"{command}-not-ready", code == 3, str(code))
        READY["value"] = True
    code, _, _ = fresh().run(
        ["chain-tx", "a" * 64, "--require-unspent-vout", "0",
         "--expect-output", "0:5120" + "ab" * 32 + ":200000",
         "--expect-output", "1:0014" + "cd" * 20 + ":7",
         "--expect-input", "0:" + "b" * 64 + ":1:0014" + "cd" * 20 + ":9",
         "--expect-version", "2", "--expect-locktime", "0",
         "--expect-sequence", "0xffffffff", "--expect-sequence", "0"])
    kwargs = CALLS[-1][2]
    check("chain-tx-forwarding", code == 0
          and kwargs["require_unspent_vout"] == 0
          and kwargs["expected_outputs"][0][0] == 0
          and kwargs["expected_outputs"][0][2] == 200000
          and kwargs["expected_outputs"][1][2] == 7
          and kwargs["expected_inputs"][0][:3] == (0, "b" * 64, 1)
          and kwargs["expected_version"] == 2
          and kwargs["expected_locktime"] == 0
          and kwargs["expected_sequences"] == [0xFFFFFFFF, 0],
          str(kwargs))
    READY["value"] = False
    code, _, _ = fresh().run(["chain-tx", "a" * 64])
    check("chain-tx-not-ready", code == 3)
    READY["value"] = True
    bad_expect = ["", "0", "0:aa", "0:aa:1:2", "-1:aa:1", "0:aa:-1",
                  "00:aa:1", "0:aa:01", "١:aa:1", "0:aa:١٠٠",
                  "1_0:aa:1", "+0:aa:1", " 0:aa:1", "0:aa:1.0",
                  "x" * 100_000, "\x1b[31m:aa:1", "0:aa:" + "9" * 5000]
    for value in bad_expect:
        refused(fresh(), f"expect-output={value[:12]!r}",
                ["chain-tx", "a" * 64, "--expect-output", value],
                codes=(2,))
        refused(fresh(), f"expect-input={value[:12]!r}",
                ["chain-tx", "a" * 64, "--expect-input",
                 value if value.count(":") != 2 else value + ":aa:1"],
                codes=(2,))
    for name, argv in (
            ("expect-partial", ["--expect-vout", "0"]),
            ("expect-partial-2", ["--expect-vout", "0",
                                  "--expect-script", "aa"]),
            ("expect-combined", ["--expect-vout", "0",
                                 "--expect-script", "aa",
                                 "--expect-value-sats", "1",
                                 "--expect-output", "0:aa:1"]),
            ("sequence-octal", ["--expect-sequence", "0o17"]),
            ("sequence-binary", ["--expect-sequence", "0b101"]),
            ("sequence-underscore", ["--expect-sequence", "0xffff_ffff"]),
            ("sequence-negative", ["--expect-sequence", "-1"]),
            ("sequence-plus", ["--expect-sequence", "+1"]),
            ("sequence-spaces", ["--expect-sequence", " 1 "]),
            ("version-underscore", ["--expect-version", "1_0"]),
            ("locktime-unicode", ["--expect-locktime", "١٠٠"]),
            ("vout-float", ["--require-unspent-vout", "0.0"])):
        refused(fresh(), name, ["chain-tx", "a" * 64] + argv, codes=(2,))

    # -- help --------------------------------------------------
    for argv in (["--help"], ["mint", "--help"], ["chain-tx", "--help"],
                 ["status", "--help"]):
        code, out, _ = run(argv)
        check(f"help{argv}", code == 0 and "usage" in out)

    # -- the real interpreter: codes and tracebacks ------------
    def sub(argv, case):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "prototype" / "cli.py"),
             "--ledger", str(case.ledger)] + argv,
            capture_output=True, text=True, timeout=120)
        return proc.returncode, proc.stdout, proc.stderr

    case = fresh()
    code, out, err = sub(mint_argv(), case)
    check("subprocess-mint", code == 0 and json.loads(out)["kind"]
          == "mint", err)
    entry = json.loads(case.ledger.read_text())
    entry["p0_cents"] = 1
    entry.pop("entry_hash")
    entry["entry_hash"] = hashlib.sha256(
        lifecycle._canonical(entry)).hexdigest()
    case.ledger.write_text(json.dumps(entry, sort_keys=True) + "\n")
    code, out, err = sub(["status"], case)
    check("subprocess-status-tampered", code == 5, f"{code} {err[:200]}")
    case = fresh()
    code, _, err = sub(att + ["--attestation", str(case.dir / "nope.json"),
                              "--oracle-pubkey", ORACLE], case)
    check("subprocess-missing-attestation",
          code == 1 and "Traceback" not in err, err[:300])
    code, _, err = sub(mint_argv(**{"--p0-cents": "10_000_000"}), fresh())
    check("subprocess-non-canonical", code == 2
          and "Traceback" not in err, err[:300])
    code, _, err = sub(["deploy"], fresh())
    check("subprocess-bad-command", code == 2
          and "Traceback" not in err)

    print(f"SFD CLI properties: {CHECKS} checks, "
          f"{len(FAILURES)} failures")
    for name, detail in FAILURES[:40]:
        print(f"FAIL {name}: {detail}", file=sys.stderr)
    if FAILURES:
        return 1
    print("All properties hold on the grid. Honest limits: "
          "property verification over a grid is not a formal "
          "proof and not an independent audit (Phase 3); the "
          "chain commands ran against recording stubs, so no "
          "endpoint was contacted and nothing here is chain "
          "evidence; settle/roll success paths need a signed "
          "oracle round and are covered by the lifecycle "
          "verifier, only their refusals are judged here; the "
          "CLI is dry-run only, builds no transaction and "
          "holds no private key.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
