#!/usr/bin/env python3
"""Exhaustive property verification of the SFD WP5/WP6 driver.

Phase 3 preparation (ROADMAP.md: formal verification), done
locally ahead of that phase and mirroring
scripts/verify_lifecycle_properties.py and its predecessors.
This is property verification over broad deterministic grids --
it is NOT a formal proof and NOT an independent audit; both
Phase 3 audits and any mainnet step remain future and
owner-gated.

The subject is prototype/wp5.py, the Signet acceptance driver:
scaled-mint and plan arithmetic (USD/EUR/BRL caps), operator
UTXO specs, top-up transaction/PSBT construction and txid
derivation, the state machine over state.json (discard,
confirm-funding/CET/refund/top-up/roll against injected bound
chain reads, broadcast gates against injected endpoints,
complete refusals before the oracle nonce burn), the WP6 roll
plan, and the allowlisted status summary.

The oracle is the specification, not the implementation:
scaled mints are judged by the exact rational cap relation
(Fraction: the mint fits, one cent more does not), CET payouts
in fixtures are derived here from the whitepaper grid (301
steps of 0.5% over [0.5x, 2.0x] of P0, round-half-up split
clamped to the vault total), txids by double-SHA256 of the
stripped serialization this script itself builds, PSBTs by an
independent BIP 174 walk, and every confirmation by the exact
expectations the recorded terms imply. No wp5 formula is
reimplemented as its own oracle. Refusal atomicity is judged
against the state file bytes. Stored records are adversarial:
equal-valued type flips (200.0 for 200, true for 1), edited
payouts, unknown roll shapes, non-conserving recordings and
malformed chain views must refuse by name (Wp5Error), never
leak a raw KeyError/TypeError/AttributeError and never settle.

Honest scope: offline only. Chain reads and broadcast POSTs
are injected fixtures; nothing is fetched, signed with real
keys, or broadcast, and the Rust setup/complete/roll builders
are covered by prototype/tests/test_wp5.py, not here. A lying
endpoint can still record a broadcast (never settle a vault),
exactly as the driver header states; state.json itself is
operator-trusted storage, so re-derivation catches corruption
and edits that break the terms, not an operator who rewrites
the terms consistently. Signet/test design only: no mainnet,
no token, no real funds.

Usage: python3 scripts/verify_wp5_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import base64
import copy
import hashlib
import json
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))

import wp5  # noqa: E402

# Specification literals, by hand: design-rate collateral caps
# (PHASE1_PLAN WP5, whitepaper 3.5 for BRL), funded wallets,
# fee schedule, CET grid, +-30% roll trigger, refund grace.
CAPS = {"USD": 111_111, "EUR": 120_000, "BRL": 19_561}
WALLET = 241_111
FEE_PER_VAULT = 200 + 200 + 100
CET_FEE = 200
ROLL_FEE = 300
SATS = 100_000_000
GRACE = 86_400
USER_SCRIPT = "0014" + "11" * 20
HP_SCRIPT = "0014" + "22" * 20
VAULT_SCRIPT = "5120" + "33" * 32
MATURITY = 1_800_604_800
_TMP = tempfile.TemporaryDirectory()
_SEQ = [0]


class Results:
    def __init__(self):
        self.counts, self.refusals, self.failures = {}, {}, []

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok and len(self.failures) < 25:
            self.failures.append((name, counterexample))
        return ok

    def refuse(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1

    def expect_refusal(self, kind, fn, what=""):
        """fn must raise Wp5Error specifically: a raw leak or a
        silent success is a failure, not a refusal."""
        try:
            fn()
        except wp5.Wp5Error:
            self.refuse(kind)
            return True
        except Exception as exc:  # noqa: BLE001 - leak detector
            return self.check(kind, False,
                              f"{what}: leaked "
                              f"{type(exc).__name__}: {exc}")
        return self.check(kind, False, f"{what}: not refused")


def spec_payout(p0, mint, total, step):
    """Whitepaper CET grid, derived independently: price is
    (0.5 + 0.005*step) of P0 rounded half up to cents; the user
    share is the mint's sat value at that price, round half up,
    clamped to the vault total."""
    bps = 5_000 + 50 * step
    price = int(Fraction(p0 * bps, 10_000) + Fraction(1, 2))
    user = int(Fraction(mint * SATS, price) + Fraction(1, 2))
    user = min(user, total)
    return {"step": step, "price_bps": bps, "price_cents": price,
            "user_sats": user, "hp_sats": total - user}


def vault_record(step=100, status="cet-confirmed", currency="USD",
                 p0=9_000_000, mint=10_000, collateral=111_111):
    record = {
        "currency": currency, "status": status, "p0_cents": p0,
        "mint_cents": mint, "collateral_sats_per_side": collateral,
        "created_at": MATURITY - 604_800, "maturity": MATURITY,
        "vault_id": "ab" * 32, "funding_txid": "bb" * 32,
        "refund_txid": "cc" * 32, "refund_tx_hex": "00",
        "vault_script_hex": VAULT_SCRIPT,
        "user_payout_script_hex": USER_SCRIPT,
        "hp_payout_script_hex": HP_SCRIPT,
        "cet_fee_sats": CET_FEE, "refund_fee_each_sats": 100,
        "funding_fee_each_sats": 200,
        "user_utxo": f"{'aa' * 32}:0:241111:{USER_SCRIPT}",
        "hp_utxo": f"{'dd' * 32}:1:241111:{HP_SCRIPT}",
        "user_change_script_hex": USER_SCRIPT,
        "hp_change_script_hex": HP_SCRIPT,
        "cet": {"cet_txid": "ee" * 32, "cet_tx_hex": "00"},
    }
    if step is not None:
        record["payout"] = spec_payout(p0, mint, 2 * collateral,
                                       step)
    return record


def run_dir(record=None, currency="USD", raw=None):
    _SEQ[0] += 1
    path = Path(_TMP.name) / f"run-{_SEQ[0]}"
    path.mkdir()
    if raw is not None:
        (path / "state.json").write_text(raw)
    elif record is not None:
        (path / "state.json").write_text(json.dumps(
            {"vaults": {currency: record}}))
    return path


def state_bytes(path):
    return (path / "state.json").read_bytes()


def ready_view(**over):
    view = {"ready": True, "confirmations": 2,
            "status": {"confirmed": True, "block_height": 335_000,
                       "block_hash": "ab" * 32},
            "sources": {"endpoint-a": 2, "endpoint-b": 2}}
    view.update(over)
    return view


def capturing_read(seen, view=None):
    def read(txid, **kwargs):
        seen["txid"] = txid
        seen.update(kwargs)
        return ready_view() if view is None else view
    return read


# ----------------------------------------------------------------
def check_scaled_mint_and_plan(r):
    for currency, cap in CAPS.items():
        prices = list(range(50_000, 60_000_001, 37_777)) + \
            [1, 899, 900, 4_477_543, 9_000_000, 51_120_000,
             2 ** 64 - 1]
        for p0 in prices:
            try:
                mint, collateral = wp5.scaled_mint(p0, currency)
            except wp5.Wp5Error:
                # Refusal is sound only if even 1 cent breaks cap.
                r.check("scaled-mint-refusal-sound",
                        Fraction(SATS, p0) >= cap + 1,
                        f"{currency} p0={p0}")
                r.refuse("scaled-mint-too-low")
                continue
            fits = Fraction(mint * SATS, p0)
            r.check("scaled-mint-maximal",
                    type(mint) is int and type(collateral) is int
                    and collateral == int(fits) <= cap
                    and Fraction((mint + 1) * SATS, p0) >= cap + 1,
                    f"{currency} p0={p0} mint={mint} "
                    f"collateral={collateral}")
    for bad in (0, -1, True, 9_000_000.0, "9000000", None, [1],
                2 ** 64):
        r.expect_refusal("scaled-mint-type",
                         lambda b=bad: wp5.scaled_mint(b, "USD"),
                         repr(bad))
    for bad in ("usd", "JPY", "", None, 1, ["USD"], {"USD": 1}):
        r.expect_refusal("scaled-mint-currency",
                         lambda b=bad: wp5.scaled_mint(9_000_000, b),
                         repr(bad))
    for usd in range(2_000_000, 12_000_001, 733_331):
        for brl in (None, 25_560_000, 51_120_000, 90_000_000):
            result = wp5.plan(usd, usd * 25 // 27, brl)
            per = sum(v["collateral_sats_per_side"]
                      for v in result["vaults"].values())
            fees = len(result["vaults"]) * FEE_PER_VAULT
            r.check("plan-conservation",
                    result["collateral_per_wallet_sats"] == per
                    and result["fee_budget_sats"] == fees
                    and result["headroom_sats"]
                    == WALLET - per - fees
                    and result["additional_sats_needed_per_wallet"]
                    == max(0, per + fees - WALLET)
                    and result["feasible"]
                    == (per + fees <= WALLET)
                    and all(v["total_sats"]
                            == 2 * v["collateral_sats_per_side"]
                            and v["collateral_sats_per_side"]
                            <= CAPS[c]
                            for c, v in result["vaults"].items())
                    and ("BRL" in result["vaults"]) == (brl is not None),
                    f"usd={usd} brl={brl}")
    r.check("plan-brl-labelled",
            wp5.plan(9_000_000, 8_333_333, 51_120_000)["vaults"]
            ["BRL"]["p0_price_source"]
            == "live-btc-brl-spot-median")


def check_utxo_specs(r):
    for vout in (0, 1, 7, 65_535, 0xFFFFFFFE):
        for value in (1, 330, 241_111, 21_000_000 * SATS):
            spec = f"{'AB' * 32}:{vout}:{value}:{'0014' + 'CD' * 20}"
            got = wp5._parse_utxo_spec(spec, "x")
            r.check("utxo-spec-canonical",
                    got == ("ab" * 32, vout, value,
                            "0014" + "cd" * 20), spec)
    good = f"{'aa' * 32}:0:1000:{USER_SCRIPT}"
    bad_specs = [
        "zz" * 32 + f":0:1000:{USER_SCRIPT}", "aa" * 31
        + f":0:1000:{USER_SCRIPT}", f"{'aa' * 32}:0:1000:",
        f"{'aa' * 32}:0:1000:zz", f"{'aa' * 32}:0:1000:001",
        f"{'aa' * 32}:0:0:{USER_SCRIPT}",
        f"{'aa' * 32}:0:{21_000_000 * SATS + 1}:{USER_SCRIPT}",
        f"{'aa' * 32}:4294967295:1000:{USER_SCRIPT}",
        f"{'aa' * 32}:-1:1000:{USER_SCRIPT}",
        f"{'aa' * 32}:+1:1000:{USER_SCRIPT}",
        f"{'aa' * 32}:²:1000:{USER_SCRIPT}",
        f"{'aa' * 32}:0:1_000:{USER_SCRIPT}",
        f"{'aa' * 32}:0:1000:{USER_SCRIPT}:extra",
        f"{'aa' * 32}:0:1000", "", None, 7, [good],
        f"{'aa' * 32}:0:1000:{'11' * 10_001}",
        f" {'aa' * 32}:0:1000:{USER_SCRIPT}",
    ]
    for spec in bad_specs:
        r.expect_refusal("utxo-spec-malformed",
                         lambda s=spec: wp5._parse_utxo_spec(s, "x"),
                         repr(spec)[:80])


def build_tx(inputs, outputs, witnesses=None, version=2,
             locktime=0):
    """Independent serialization; returns (hex, stripped bytes)."""
    def varint(n):
        if n < 0xFD:
            return bytes([n])
        if n <= 0xFFFF:
            return b"\xfd" + n.to_bytes(2, "little")
        return b"\xfe" + n.to_bytes(4, "little")
    body = varint(len(inputs))
    for txid, vout, script, sequence in inputs:
        body += bytes.fromhex(txid)[::-1]
        body += vout.to_bytes(4, "little")
        body += varint(len(script)) + script
        body += sequence.to_bytes(4, "little")
    body += varint(len(outputs))
    for value, script in outputs:
        body += value.to_bytes(8, "little")
        body += varint(len(script)) + script
    head = version.to_bytes(4, "little")
    tail = locktime.to_bytes(4, "little")
    if witnesses is None:
        raw = head + body + tail
    else:
        raw = head + b"\x00\x01" + body
        for stack in witnesses:
            raw += varint(len(stack))
            for item in stack:
                raw += varint(len(item)) + item
        raw += tail
    return raw.hex(), head + body + tail


def check_txid(r):
    script = bytes.fromhex(USER_SCRIPT)
    for n_in in (1, 2, 3):
        for n_out in (1, 2, 5):
            inputs = [("aa" * 32, i, b"", 0xFFFFFFFF)
                      for i in range(n_in)]
            outputs = [(1_000 + i, script) for i in range(n_out)]
            for witnesses in (None, [[b"\x30" * 71, b"\x02" * 33]]
                              * n_in, [[b""]] * n_in):
                hex_tx, stripped = build_tx(inputs, outputs,
                                            witnesses)
                digest = hashlib.sha256(
                    hashlib.sha256(stripped).digest()).digest()
                r.check("txid-double-sha256",
                        wp5._tx_txid(hex_tx)
                        == digest[::-1].hex(),
                        f"in={n_in} out={n_out} wit={witnesses is not None}")
    legacy, _ = build_tx([("aa" * 32, 0, b"", 0xFFFFFFFF)],
                         [(1_000, script)])
    raw = bytes.fromhex(legacy)
    bad = ["", "zz", legacy[:-2], legacy + "00", legacy[:-1],
           None, 7,
           (2).to_bytes(4, "little").hex() + "0000" + "00000000",
           (2).to_bytes(4, "little").hex() + "fd0000" + "00"
           + "00000000",
           # non-canonical input count, otherwise well formed
           (raw[:4] + b"\xfd\x01\x00" + raw[5:]).hex(),
           # zero outputs
           build_tx([("aa" * 32, 0, b"", 0xFFFFFFFF)], [])[0],
           # truncated varint
           (raw[:4] + b"\xfd\x01").hex()]
    for tx in bad:
        r.expect_refusal("txid-malformed",
                         lambda t=tx: wp5._tx_txid(t), repr(tx)[:60])


def check_roll_plan(r):
    for step in range(1, 301):
        record = vault_record(step=step)
        plan = wp5._roll_plan_record(record, ROLL_FEE)
        payout = record["payout"]
        reopened = int(Fraction(record["mint_cents"] * SATS,
                                payout["price_cents"]))
        inputs = payout["user_sats"] + payout["hp_sats"] - CET_FEE
        r.check("roll-plan-conservation",
                plan["reopened_collateral_sats_per_side"] == reopened
                and inputs + plan["hp_top_up_sats"]
                == 2 * reopened + ROLL_FEE + plan["hp_excess_sats"]
                and (plan["hp_top_up_sats"] == 0
                     or plan["hp_excess_sats"] == 0)
                and plan["shape"] == ("top-up"
                                      if plan["hp_top_up_sats"]
                                      else "withdrawal")
                and plan["trigger"]
                == (payout["price_bps"] <= 7_000
                    or payout["price_bps"] >= 13_000)
                and all(type(plan[k]) is int for k in
                        ("hp_top_up_sats", "hp_excess_sats",
                         "user_payout_sats", "hp_payout_net_sats")),
                f"step={step} plan={plan}")
    # Corrupted stored payout / fees: every field, type and value.
    base = vault_record(step=100)
    mutations = []
    for field in ("step", "price_bps", "price_cents", "user_sats",
                  "hp_sats"):
        for bad in (float(base["payout"][field]), True, "1", None,
                    base["payout"][field] + 1,
                    -abs(base["payout"][field]) - 1):
            m = copy.deepcopy(base)
            m["payout"][field] = bad
            mutations.append((f"payout.{field}={bad!r}", m))
    for name, bad in (("cet_fee_sats", 200.0), ("cet_fee_sats", True),
                      ("cet_fee_sats", "200"), ("maturity", None),
                      ("maturity", 1.0), ("payout", "x"),
                      ("payout", []), ("payout", None),
                      ("collateral_sats_per_side", 111_111.0),
                      ("mint_cents", True)):
        m = copy.deepcopy(base)
        m[name] = bad
        mutations.append((f"{name}={bad!r}", m))
    m = copy.deepcopy(base)
    del m["p0_cents"]
    mutations.append(("p0 missing", m))
    for what, m in mutations:
        r.expect_refusal("roll-plan-corrupted",
                         lambda m=m: wp5._roll_plan_record(m, ROLL_FEE),
                         what)
    for bad in (0, -1, True, 300.0, "300", None):
        r.expect_refusal("roll-fee-type",
                         lambda b=bad: wp5._roll_plan_record(base, b),
                         repr(bad))
    # Due discipline through the public read-only plan.
    path = run_dir(vault_record(step=100))
    before = state_bytes(path)
    r.check("roll-plan-due",
            wp5.roll_plan(path, currency="USD",
                          now=MATURITY - 1)["due"] is False
            and wp5.roll_plan(path, currency="USD",
                              now=MATURITY)["due"] is True
            and state_bytes(path) == before)
    r.expect_refusal("roll-plan-now-type",
                     lambda: wp5.roll_plan(path, currency="USD",
                                           now="now"), "now=str")


def malformed_views():
    return [[], "ready", None, {"ready": 1}, {"ready": "true"},
            {"ready": True}, {"ready": True, "confirmations": 2.0,
                              "status": {}, "sources": {}},
            ready_view(confirmations=0),
            ready_view(confirmations=True),
            ready_view(sources={}), ready_view(sources={"a": 2.0}),
            ready_view(status={"confirmed": True,
                               "block_height": -1,
                               "block_hash": "ab" * 32}),
            ready_view(status={"confirmed": True,
                               "block_height": 1,
                               "block_hash": "zz" * 32}),
            {"ready": False, "status": None},
            {"ready": False, "corroborated": False}]


def check_confirmations(r):
    cases = []
    rec = vault_record(status="funding-verified-awaiting-broadcast")
    cases.append(("funding", rec, wp5.confirm_funding))
    cases.append(("cet", vault_record(
        status="cet-completed-awaiting-broadcast"), wp5.confirm_cet))
    cases.append(("refund", vault_record(status="funding-confirmed"),
                  wp5.confirm_refund))
    for name, record, fn in cases:
        seen = {}
        path = run_dir(copy.deepcopy(record))
        out = fn(path, currency="USD",
                 tx_status_fn=capturing_read(seen))
        collateral = record["collateral_sats_per_side"]
        r.check(f"confirm-{name}-binds",
                out["status"].endswith("confirmed")
                and seen["expected_version"] == 2
                and all(type(o[2]) is int
                        for o in seen["expected_outputs"])
                and all(type(i[4]) is int
                        for i in seen["expected_inputs"]),
                str(seen)[:200])
        if name == "cet":
            p = record["payout"]
            r.check("confirm-cet-exact",
                    seen["expected_outputs"] == [
                        (0, USER_SCRIPT, p["user_sats"]),
                        (1, HP_SCRIPT, p["hp_sats"] - CET_FEE)]
                    and seen["expected_inputs"] == [
                        (0, "bb" * 32, 0, VAULT_SCRIPT,
                         2 * collateral)])
        if name == "refund":
            r.check("confirm-refund-exact",
                    seen["expected_locktime"] == MATURITY + GRACE
                    and seen["expected_sequences"] == [0xFFFFFFFE]
                    and [o[2] for o in seen["expected_outputs"]]
                    == [collateral - 100] * 2)
        # Idempotent repeat: no second chain read.
        def forbidden(*a, **k):
            raise AssertionError("re-read")
        r.check(f"confirm-{name}-idempotent",
                fn(path, currency="USD",
                   tx_status_fn=forbidden)["status"]
                == out["status"])
        for view in malformed_views():
            path = run_dir(copy.deepcopy(record))
            before = state_bytes(path)
            r.expect_refusal(
                f"confirm-{name}-malformed-view",
                lambda p=path, v=view, f=fn: f(
                    p, currency="USD",
                    tx_status_fn=lambda *a, **k: v),
                repr(view)[:80])
            r.check(f"confirm-{name}-atomic",
                    state_bytes(path) == before)
    # Stored type flips in money fields refuse before any read.
    for name, record, fn, field, bad in (
            ("cet", vault_record(
                status="cet-completed-awaiting-broadcast"),
             wp5.confirm_cet, "cet_fee_sats", 200.0),
            ("refund", vault_record(status="funding-confirmed"),
             wp5.confirm_refund, "refund_fee_each_sats", True),
            ("funding", vault_record(
                status="funding-verified-awaiting-broadcast"),
             wp5.confirm_funding, "collateral_sats_per_side",
             111_111.0)):
        record[field] = bad
        path = run_dir(record)
        r.expect_refusal(f"confirm-{name}-stored-type",
                         lambda p=path, f=fn: f(
                             p, currency="USD",
                             tx_status_fn=capturing_read({})),
                         field)


def check_confirm_roll(r):
    for shape, topup, excess in (("top-up", 500, 0),
                                 ("withdrawal", 0, 400)):
        record = vault_record(step=100)
        user, hp = 100_000, 90_000
        total_in = user + hp + topup
        reopened = (total_in - ROLL_FEE - excess) // 2
        assert 2 * reopened + ROLL_FEE + excess == total_in
        record["roll"] = {
            "status": "roll-setup-built-not-broadcast",
            "roll_tx_hex": "00", "shape": shape,
            "cet_txid": "ee" * 32, "roll_txid": "ff" * 32,
            "user_payout_sats": user, "hp_payout_net_sats": hp,
            "vault_script_hex": VAULT_SCRIPT,
            "reopened_collateral_sats_per_side": reopened,
            "hp_excess_sats": excess, "hp_top_up_sats": topup,
            "roll_fee_sats": ROLL_FEE,
            "topup_utxo": f"{'aa' * 32}:0:{topup}:{HP_SCRIPT}"
            if topup else None}
        seen = {}
        path = run_dir(copy.deepcopy(record))
        out = wp5.confirm_roll(path, currency="USD",
                               tx_status_fn=capturing_read(seen))
        r.check(f"confirm-roll-{shape}",
                out["status"] == "roll-confirmed"
                and len(seen["expected_inputs"])
                == (3 if shape == "top-up" else 2)
                and len(seen["expected_outputs"])
                == (1 if shape == "top-up" else 2))
        for what, mutate in (
                ("unknown shape",
                 lambda m: m["roll"].update(shape="evil")),
                ("non-conserving",
                 lambda m: m["roll"].update(
                     reopened_collateral_sats_per_side=
                     m["roll"]["reopened_collateral_sats_per_side"]
                     + 1)),
                ("float payout",
                 lambda m: m["roll"].update(
                     user_payout_sats=100_000.0)),
                ("bool fee",
                 lambda m: m["roll"].update(roll_fee_sats=True)),
                ("roll string", lambda m: m.update(roll="x"))):
            m = copy.deepcopy(record)
            mutate(m)
            path = run_dir(m)
            before = state_bytes(path)
            r.expect_refusal("confirm-roll-corrupted",
                             lambda p=path: wp5.confirm_roll(
                                 p, currency="USD",
                                 tx_status_fn=capturing_read({})),
                             f"{shape} {what}")
            r.check("confirm-roll-atomic",
                    state_bytes(path) == before)


def check_topup(r):
    # Step 100 is the top-up shape at par (CET+roll fees short).
    record = vault_record(step=100)
    path = run_dir(copy.deepcopy(record))
    topup = wp5.topup_setup(
        path, currency="USD",
        change_utxo=f"{'aa' * 32}:2:100000:{HP_SCRIPT}",
        tx_status_fn=lambda *a, **k: {"ready": True})
    amount = topup["amount_sats"]
    r.check("topup-conservation",
            amount + topup["change_sats"] + topup["fee_sats"]
            == 100_000 and amount == CET_FEE + ROLL_FEE,
            str(topup))
    # Independent BIP 174 walk: magic, global unsigned tx, one
    # input map with witnessUtxo, two empty output maps.
    raw = base64.b64decode(topup["psbt_b64"])
    r.check("topup-psbt-magic", raw[:5] == b"psbt\xff"
            and raw[-3:] == b"\x00\x00\x00")
    unsigned, _ = build_tx(
        [("aa" * 32, 2, b"", 0xFFFFFFFF)],
        [(amount, bytes.fromhex(HP_SCRIPT)),
         (topup["change_sats"], bytes.fromhex(HP_SCRIPT))])
    r.check("topup-psbt-tx", bytes.fromhex(unsigned) in raw
            and topup["txid"] == wp5._tx_txid(unsigned))
    signed, _ = build_tx(
        [("aa" * 32, 2, b"", 0xFFFFFFFF)],
        [(amount, bytes.fromhex(HP_SCRIPT)),
         (topup["change_sats"], bytes.fromhex(HP_SCRIPT))],
        witnesses=[[b"\x30" * 71, b"\x02" * 33]])
    # Mutations refuse and leave the recording untouched.
    variants = {
        "redirected": build_tx(
            [("aa" * 32, 2, b"", 0xFFFFFFFF)],
            [(amount, bytes.fromhex(USER_SCRIPT)),
             (topup["change_sats"], bytes.fromhex(HP_SCRIPT))],
            witnesses=[[b"\x30" * 71]])[0],
        "shaved": build_tx(
            [("aa" * 32, 2, b"", 0xFFFFFFFF)],
            [(amount - 1, bytes.fromhex(HP_SCRIPT)),
             (topup["change_sats"] + 1, bytes.fromhex(HP_SCRIPT))],
            witnesses=[[b"\x30" * 71]])[0],
        "unsigned": unsigned,
        "wrong input": build_tx(
            [("bb" * 32, 2, b"", 0xFFFFFFFF)],
            [(amount, bytes.fromhex(HP_SCRIPT)),
             (topup["change_sats"], bytes.fromhex(HP_SCRIPT))],
            witnesses=[[b"\x30" * 71]])[0],
        "locktime": build_tx(
            [("aa" * 32, 2, b"", 0xFFFFFFFF)],
            [(amount, bytes.fromhex(HP_SCRIPT)),
             (topup["change_sats"], bytes.fromhex(HP_SCRIPT))],
            witnesses=[[b"\x30" * 71]], locktime=9)[0],
        "garbage": "00ff", "non-hex": "zz", "odd": "abc",
    }
    for what, tx in variants.items():
        before = state_bytes(path)
        r.expect_refusal("record-topup-mutation",
                         lambda t=tx: wp5.record_topup(
                             path, currency="USD", tx_hex=t), what)
        r.check("record-topup-atomic", state_bytes(path) == before)
    out = wp5.record_topup(path, currency="USD", tx_hex=signed)
    r.check("record-topup-ok",
            out["status"] == "recorded-awaiting-broadcast"
            and wp5.record_topup(path, currency="USD",
                                 tx_hex=signed)["txid"] == out["txid"])
    seen = {}
    out = wp5.confirm_topup(path, currency="USD",
                            tx_status_fn=capturing_read(seen))
    r.check("confirm-topup-ok", out["status"] == "confirmed"
            and out["utxo_spec"]
            == f"{out['txid']}:0:{amount}:{HP_SCRIPT}"
            and seen["require_unspent_vout"] == 0)
    # Dust, fee types, second setup, withdrawal shape.
    path = run_dir(vault_record(step=100))
    for what, kwargs in (
            ("dust", {"change_utxo":
                      f"{'aa' * 32}:2:800:{HP_SCRIPT}"}),
            ("float fee", {"change_utxo":
                           f"{'aa' * 32}:2:100000:{HP_SCRIPT}",
                           "fee_sats": 200.0}),
            ("bool fee", {"change_utxo":
                          f"{'aa' * 32}:2:100000:{HP_SCRIPT}",
                          "fee_sats": True}),
            ("non-hex txid", {"change_utxo":
                              f"{'zz' * 32}:2:100000:{HP_SCRIPT}"}),
            ("oversize vout", {"change_utxo":
                               f"{'aa' * 32}:9999999999:100000:"
                               f"{HP_SCRIPT}"})):
        r.expect_refusal("topup-setup-refusal",
                         lambda k=kwargs: wp5.topup_setup(
                             path, currency="USD",
                             tx_status_fn=lambda *a, **x:
                             {"ready": True}, **k), what)


def check_broadcast_and_gates(r):
    record = vault_record(
        status="funding-verified-awaiting-broadcast")
    record["funding_tx_hex"] = "00"
    answers = {
        "rejection": (400, "bad-txns-inputs-missingorspent"),
        "wrong txid": (200, "ff" * 32),
        "server error": (500, "boom"),
        "malformed body": (200, None),
        "malformed code": ("200", "bb" * 32),
        "bool code": (True, "bb" * 32),
    }
    for what, answer in answers.items():
        path = run_dir(copy.deepcopy(record))
        before = state_bytes(path)
        r.expect_refusal("broadcast-answer",
                         lambda p=path, a=answer: wp5.broadcast(
                             p, currency="USD", what="funding",
                             post_fn=lambda u, h: a), what)
        r.check("broadcast-atomic", state_bytes(path) == before)
    path = run_dir(copy.deepcopy(record))
    calls = []
    def flaky(url, hex_tx):
        calls.append(url)
        if len(calls) == 1:
            raise OSError("dropped")
        return 200, "bb" * 32
    out = wp5.broadcast(path, currency="USD", what="funding",
                        post_fn=flaky)
    r.check("broadcast-transport-next",
            len(calls) == 2 and out["status"] == record["status"]
            and out["funding_broadcast_already_known"] is False)
    out = wp5.broadcast(
        path, currency="USD", what="funding",
        post_fn=lambda u, h: (400, "txn-already-in-mempool"))
    r.check("broadcast-already-known",
            out["funding_broadcast_already_known"] is True
            and out["status"] == record["status"])
    # Refund timelock and status gates, unknown target.
    path = run_dir(vault_record(status="funding-confirmed"))
    r.expect_refusal("broadcast-refund-early",
                     lambda: wp5.broadcast(
                         path, currency="USD", what="refund",
                         post_fn=lambda u, h: (200, "cc" * 32),
                         now=MATURITY + GRACE - 1), "early")
    r.expect_refusal("broadcast-now-type",
                     lambda: wp5.broadcast(
                         path, currency="USD", what="refund",
                         post_fn=lambda u, h: (200, "cc" * 32),
                         now="later"), "now=str")
    r.expect_refusal("broadcast-unknown",
                     lambda: wp5.broadcast(path, currency="USD",
                                           what="evil"), "evil")
    # Complete refusals happen before any attestation/burn.
    # Since the tails (DECISIONS sections 37/40) every positive
    # price is a real outcome -- 301 below the floor, 302 above
    # the cap, the grid floor itself -- so a price no longer
    # refuses; the first hosted dispatch (2026-12-18) proved
    # this fixture, which lacks the setup fields a real record
    # carries, then leaked a raw KeyError 'user_pubkey' out of
    # complete(). What must refuse, by name and atomically, is
    # the partial recording -- at the tails and the floor too.
    for p1, step in ((1, 301), (90_000_000, 302), (4_500_000, 0)):
        r.check("complete-tail-is-an-outcome",
                wp5.lifecycle.outcome_for_price(
                    9_000_000, 10_000, 222_222, p1)["step"] == step,
                f"p1={p1} is step {step}, not a refusal")
    for status, p1, extra in (
            ("setup-built-not-broadcast", 9_000_000, {}),
            ("funding-confirmed", 9_000_000.0, {}),
            ("funding-confirmed", True, {}),
            ("funding-confirmed", 1, {}),          # tail, partial
            ("funding-confirmed", 90_000_000, {}),  # tail, partial
            ("funding-confirmed", 4_500_000, {}),   # floor, partial
            ("funding-confirmed", 9_000_000,
             {"refund_broadcast_at": 1})):
        rec = vault_record(status=status)
        rec.update(extra)
        path = run_dir(rec)
        before = state_bytes(path)
        r.expect_refusal("complete-gate",
                         lambda p=path, x=p1: wp5.complete(
                             p, currency="USD", p1_cents=x),
                         f"{status} p1={p1!r} {extra}")
        r.check("complete-atomic", state_bytes(path) == before)
    # Discard only a never-broadcast setup.
    for status, extra in (("funding-confirmed", {}),
                          ("cet-confirmed", {}),
                          ("setup-built-not-broadcast",
                           {"funding_broadcast_at": 1}),
                          ("unknown-status", {})):
        rec = vault_record(status=status)
        rec.update(extra)
        path = run_dir(rec)
        r.expect_refusal("discard-gate",
                         lambda p=path: wp5.discard_vault(
                             p, currency="USD"), status)
    path = run_dir(vault_record(status="setup-built-not-broadcast"))
    r.check("discard-ok",
            wp5.discard_vault(path, currency="USD")
            ["discarded_status"] == "setup-built-not-broadcast"
            and wp5.status_summary(path)["vaults"] == {})


def check_state_and_status(r):
    raws = ["{}", "[]", '{"vaults": []}', '{"vaults": {"USD": "x"}}',
            "{", "", "null", '{"vaults": null}']
    entry_points = [
        lambda p: wp5.status_summary(p),
        lambda p: wp5.discard_vault(p, currency="USD"),
        lambda p: wp5.confirm_cet(p, currency="USD",
                                  tx_status_fn=capturing_read({})),
        lambda p: wp5.roll_plan(p, currency="USD"),
        lambda p: wp5.broadcast(p, currency="USD", what="cet"),
    ]
    for raw in raws:
        for i, fn in enumerate(entry_points):
            path = run_dir(raw=raw)
            r.expect_refusal("malformed-state",
                             lambda p=path, f=fn: f(p),
                             f"{raw!r} entry {i}")
    missing = run_dir()
    r.check("status-missing-empty",
            wp5.status_summary(missing)["vaults"] == {})
    r.expect_refusal("missing-state",
                     lambda: wp5.discard_vault(missing,
                                               currency="USD"),
                     "missing")
    for bad in ("usd", "../USD", None, ["USD"]):
        path = run_dir(vault_record())
        r.expect_refusal("currency-gate",
                         lambda p=path, b=bad: wp5.discard_vault(
                             p, currency=b), repr(bad))
    # Allowlist: no secret-shaped field reaches the summary.
    record = vault_record()
    record.update({"attestation": {"secret": "SECRET-VALUE"},
                   "funding_psbt": "PSBT-VALUE",
                   "funding_tx_hex": "TXHEX-VALUE",
                   "setup_file": "/private/setup.bin"})
    record["cet"]["cet_tx_hex"] = "CETHEX-VALUE"
    summary = wp5.status_summary(run_dir(record))
    text = json.dumps(summary)
    r.check("status-allowlist",
            all(v not in text for v in
                ("SECRET-VALUE", "PSBT-VALUE", "TXHEX-VALUE",
                 "CETHEX-VALUE", "/private/"))
            and summary["vaults"]["USD"]["refund_locktime"]
            == MATURITY + GRACE)
    record = vault_record()
    record["maturity"] = True
    r.check("status-bool-maturity",
            "refund_locktime" not in
            wp5.status_summary(run_dir(record))["vaults"]["USD"])
    record = vault_record(status="mystery")
    r.check("status-unknown",
            "do not act" in wp5.status_summary(run_dir(record))
            ["vaults"]["USD"]["next_step"])


def main():
    r = Results()
    check_scaled_mint_and_plan(r)
    check_utxo_specs(r)
    check_txid(r)
    check_roll_plan(r)
    check_confirmations(r)
    check_confirm_roll(r)
    check_topup(r)
    check_broadcast_and_gates(r)
    check_state_and_status(r)
    total = sum(r.counts.values())
    for name in sorted(r.counts):
        print(f"  {name}: {r.counts[name]} checks")
    for kind in sorted(r.refusals):
        print(f"  refusals[{kind}]: {r.refusals[kind]} "
              "(counted separately, not property passes)")
    print(f"  TOTAL: {total} checks, "
          f"{sum(r.refusals.values())} refusals, "
          f"{len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}",
                  file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limits: "
          "property verification over a grid is not a formal "
          "proof and not an independent audit (Phase 3); chain "
          "reads and broadcasts are injected fixtures, the Rust "
          "builders are covered by the unit tests, a lying "
          "endpoint can record a broadcast but never settle, "
          "and state.json is operator-trusted storage whose "
          "consistent rewrite no local check can catch.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
