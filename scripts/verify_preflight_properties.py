#!/usr/bin/env python3
"""Exhaustive property verification of the SFD WP5 preflight:
adversarial input types, verdict integrity and fail-closed gates.

Phase 3 preparation (ROADMAP.md: formal verification), done
locally ahead of that phase and mirroring
scripts/verify_policy_properties.py and its predecessors. This
is property verification over broad deterministic grids -- it
is NOT a formal proof and NOT an independent audit; both
Phase 3 audits and any mainnet step remain future and
owner-gated.

The subject is prototype/preflight.py (PHASE1_PLAN.md WP7
runbook, step 0): tools present, both Signet wallets funded
with at least 241,111 confirmed sats in corroborated, bound
UTXOs (mempool never counts), the local ledger replaying and
re-deriving cleanly, and the oracle test key present at mode
0600 without its secret ever being read. Exit 0 only when
every check passes; any error is a failed check, never a crash
and never a silent pass.

Angles verified here, with the module header and the runbook
figures as oracle (hand literals below), never the code under
test re-called as its own oracle. Endpoint labels, the two WP1
addresses and their scripts are identity data taken from
chainview, not decision logic; every expected verdict is
derived from the stated rules:

- Funding grids: confirmed sums around the need (+-1 sat
  flips), split UTXO sets, one/two/three answering endpoints,
  bound subsets, agreement and disagreement (a higher second
  figure, a corroborated flag that does not hold), mempool
  amounts that never count, exact shortfall arithmetic, tip
  boundaries, and the claimed "ready" flag in both directions.
- Adversarial malformed input at every position of the chain
  view (result, wallets, every wallet figure, every confirmed
  and mempool UTXO field, both roles): equal-valued type flips
  (float/Decimal/Fraction/int-subclass/bool for a strict int),
  strings, bytes, containers, NaN/infinity, objects whose
  __repr__ or __eq__ raises, a 100,000-character string, a
  100,000-element list, ints with 5,000 digits. Every one must
  be a failed check with a bounded detail -- no crash, no leak.
- Cross-wallet identity: one outpoint across both wallets in
  every confirmed/mempool combination, one status per
  transaction, one block per height and one height per block
  hash; two outputs of one confirmed transaction, one per
  wallet, stay legitimate.
- Range boundaries +-1: vout, value, block height/time, tip
  height, endpoint-error count and length, bound counts.
- Tools over every subset of the four required tools, broken
  lookups (raising, empty string, directory, non-executable),
  extra-directory fallback and precedence. Ledger and oracle
  key over absent/symlink/dangling/FIFO/directory shapes, every
  permission mode 0o000..0o777 for the key, tampered and
  unsound ledgers, malformed path types, and the flag tuple
  against the hand-listed status() flags.
- Verdict integrity: all 16 pass/fail combinations of the four
  named checks, and empty/partial/extra/duplicated/reordered/
  forged check lists (ok=1, ok="yes", unknown names, extra or
  missing keys) never reading ready. Offline-flag types,
  purity/determinism (inputs unmutated, details are copies,
  constants never move), and hostile exceptions whose __str__
  raises or floods.

Defects found by this verification and fixed in preflight.py,
each with regression tests (all reproduced 2026-12-17):
(1) corroboration was attendance, not agreement -- endpoints
disagreeing on the confirmed set (minimum at the need, another
higher, corroborated False) passed funding; readiness now
requires every answering endpoint to report the same figure
and the bound view's corroborated flag as a necessary
condition. (2) evaluate([]) and any partial/forged check list
read ready; the verdict now shape-checks exactly the four
named checks with strict bools. (3) a raising tool lookup
crashed and an empty-string path read as found; only a real
executable counts and lookup errors fail closed. (4) bool/
float counts, shortfall and funding need travelled as figures;
every figure is a strict int and containers/strings are exact
types. (5) a mempool outpoint claimed by both wallets, a
transaction confirmed in one view and mempool in another, and
one block hash at two heights all passed. (6) error details
rendered malformed UTXOs with a bare repr and exceptions with
a bare str, so huge values flooded the verdict and a hostile
__str__ crashed it; details are bounded and failure-proof.
(7) a non-str/Path ledger or key path crashed instead of
failing closed, and a non-bool offline flag was truthiness.

Honest scope: the chain view's cryptographic binding reads,
the ledger's own replay rules and the signer's key loading are
verified in their own modules; here their reported shapes are
judged, not re-proven. Same-sum set disagreement is visible
only through the corroborated flag, which is therefore a
necessary condition, not evidence by itself. A key file's
contents and ownership are deliberately not read. Signet/test
design only: no mainnet, no token, no real funds, no network.

Usage: python3 scripts/verify_preflight_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic, offline.
"""

import copy
import itertools
import os
import sys
import tempfile
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))

import chainview  # noqa: E402
import lifecycle  # noqa: E402
import preflight  # noqa: E402

# Specification literals, by hand from the preflight header and
# PHASE1_PLAN.md: 241,111 sats per wallet, two-of-three quorum.
NEED = 241_111
MIN_SOURCES = 2
MAX_MONEY = 21_000_000 * 100_000_000
MAX_UTXOS = 5_000
TOOLS = ("bitcoind", "bitcoin-cli", "cargo", "rustc")
CHECK_NAMES = ("tools", "funding", "ledger", "oracle-key")
ROLES = ("sfd-user", "sfd-hp")
LEDGER_FLAGS = {"invalid_party_key_vaults",
                "mint_record_mismatch_vaults",
                "close_record_mismatch_vaults",
                "oracle_pin_mismatch_entries",
                "unknown_record_entries",
                "unaudited_field_entries",
                "oracle_unpinned_vaults",
                "oracle_key_mismatch_vaults"}
MAX_DETAIL_LEN = 2_500
LABELS = [label for label, _ in chainview.ENDPOINTS]
# Generator points 1G / 2G, compressed -- real curve points.
USER_PK = bytes.fromhex(
    "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798")
HP_PK = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")


class Results:
    """Per-property check counts and failures. Refused/failed
    checks are counted separately, never as property passes."""

    def __init__(self):
        self.counts = {}
        self.refusals = {}
        self.failures = []

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok:
            self.failures.append((name, counterexample))

    def refusal(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


class _BadRepr:
    def __repr__(self):
        raise RuntimeError("hostile repr")


class _BadEq:
    def __eq__(self, other):
        raise RuntimeError("hostile eq")

    __hash__ = object.__hash__


class _IntSub(int):
    pass


class _StrSub(str):
    pass


def _hostile(original):
    """Values that must never pass at a position whose honest
    value is `original`, including equal-valued type flips."""
    values = [True, False, 1.0, 0.0, float("nan"), float("inf"),
              "1", "", b"1", None, Decimal(1), Fraction(1),
              _IntSub(1), [1], {"a": 1}, {1}, (1,), _BadRepr(),
              _BadEq(), "x" * 100_000, [0] * 100_000, -1,
              -(10 ** 5000), 10 ** 5000]
    if type(original) is int:
        values += [float(original), _IntSub(original),
                   Fraction(original), Decimal(original),
                   str(original)]
    if type(original) is str:
        values += [_StrSub(original), original + "x"]
    return [v for v in values
            if not (type(v) is type(original) and v == original)]


def _wallet(role, index, amounts=(NEED,), n_sources=2,
            source_values=None, bound_n=None, corroborated=True,
            mempool_amounts=(), height=100, tip=101, counts="full",
            block_hash="ab" * 32, block_time=1_700_000_000):
    confirmed = sum(amounts)
    utxos = [{"txid": f"{index * 1000 + j + 1:064x}", "vout": 0,
              "value_sats": a, "block_height": height,
              "block_hash": block_hash, "block_time": block_time}
             for j, a in enumerate(amounts)]
    mempool = [{"txid": f"{index * 1000 + 500 + j:064x}", "vout": 1,
                "value_sats": a}
               for j, a in enumerate(mempool_amounts)]
    labels = LABELS[:n_sources]
    values = source_values or [confirmed] * n_sources
    if bound_n is None:
        bound_n = n_sources if counts == "full" else 0
    full = counts == "full"
    address = chainview.DEFAULT_ADDRESSES[role]
    return {"address": address,
            "script_pubkey_hex":
                chainview.script_pubkey_hex(address),
            "confirmed_utxos": utxos, "mempool_utxos": mempool,
            "confirmed_sats": confirmed,
            "shortfall_sats": max(0, NEED - confirmed),
            "funding_need_sats": NEED, "source": labels[0],
            "sources": dict(zip(labels, values, strict=True)),
            "tip_heights": {label: tip for label in labels},
            "utxos_bound": len(utxos) + len(mempool) if full else 0,
            "utxo_inclusions_bound": len(utxos) if full else 0,
            "utxos_unspent_bound":
                len(utxos) + len(mempool) if full else 0,
            "utxos_mature_bound":
                len(utxos) + len(mempool) if full else 0,
            "utxos_final_bound": len(utxos) if full else 0,
            "utxos_value_bound":
                len(utxos) + len(mempool) if full else 0,
            "utxos_spend_shape_bound":
                len(utxos) + len(mempool) if full else 0,
            "corroborated": corroborated,
            "bound_sources": labels[:bound_n],
            "endpoint_errors": [], "ready": True}


def _view(user=None, hp=None, **kw):
    return {"wallets": {"sfd-user": user or _wallet("sfd-user", 1, **kw),
                        "sfd-hp": hp or _wallet("sfd-hp", 2, **kw)},
            "ready": True}


def _funding(view):
    return preflight.check_funding(lambda: view)


def verify_constants(r):
    r.check("constants", chainview.FUNDING_NEED_SATS == NEED)
    r.check("constants",
            chainview.MIN_CORROBORATING_SOURCES == MIN_SOURCES)
    r.check("constants", chainview.MAX_MONEY_SATS == MAX_MONEY)
    r.check("constants", chainview.MAX_UTXOS == MAX_UTXOS)
    r.check("constants", preflight.REQUIRED_TOOLS == TOOLS)
    r.check("constants", preflight.CHECK_NAMES == CHECK_NAMES)
    r.check("constants", tuple(chainview.DEFAULT_ADDRESSES) == ROLES)
    r.check("constants", len(LABELS) == 3 and len(set(LABELS)) == 3)
    r.check("constants", set(preflight._LEDGER_FLAGS) == LEDGER_FLAGS)


def verify_funding_grids(r):
    # Confirmed sums: ready iff both wallets reach the need;
    # shortfall is the exact hand arithmetic either way.
    amounts = [0, 1, NEED // 2, NEED - 2, NEED - 1, NEED, NEED + 1,
               NEED + 100_000]
    for a, b in itertools.product(amounts, amounts):
        view = _view(_wallet("sfd-user", 1, (a,) if a else ()),
                     _wallet("sfd-hp", 2, (b,) if b else ()))
        check = _funding(view)
        r.check("funding_need_grid",
                check["ok"] is (a >= NEED and b >= NEED), f"{a} {b}")
        for role, amount in (("sfd-user", a), ("sfd-hp", b)):
            detail = check["detail"][role]
            r.check("shortfall_exact",
                    detail["shortfall_sats"] == max(0, NEED - amount)
                    and detail["confirmed_sats"] == amount,
                    f"{role} {amount}")
    # Split sets sum exactly; one sat moved across the boundary.
    for n in (1, 2, 3, 7, 25):
        base, rem = divmod(NEED, n)
        split = tuple(base + (1 if j < rem else 0) for j in range(n))
        r.check("split_utxos",
                _funding(_view(amounts=split))["ok"] is True, str(n))
        short = split[:-1] + (split[-1] - 1,)
        r.check("split_utxos",
                _funding(_view(amounts=short))["ok"] is False, str(n))
    # Quorum, binding, agreement: expected from the stated rule
    # (>= 2 endpoints, all figures equal, corroborated, >= 1
    # bound source including the conservative one).
    for n in (1, 2, 3):
        for bound_n in range(n + 1):
            for agree in (True, False):
                for corr in (True, False):
                    if bound_n == 0:
                        kw = dict(counts="none", bound_n=0)
                    else:
                        kw = dict(bound_n=bound_n)
                    values = [NEED] * n
                    if not agree and n > 1:
                        values[-1] = NEED + 58_889
                    view = _view(n_sources=n, source_values=values,
                                 corroborated=corr, **kw)
                    expected = (n >= MIN_SOURCES and bound_n >= 1
                                and corr
                                and len(set(values)) == 1)
                    r.check("quorum_grid",
                            _funding(view)["ok"] is expected,
                            f"n={n} bound={bound_n} agree={agree} "
                            f"corr={corr}")
    # Mempool never counts, however large; confirmed decides.
    for mem in (0, 1, NEED, NEED * 10, MAX_MONEY):
        for conf in (NEED - 1, NEED):
            view = _view(amounts=(conf,),
                         mempool_amounts=(mem,) if mem else ())
            r.check("mempool_never_counts",
                    _funding(view)["ok"] is (conf >= NEED),
                    f"mem={mem} conf={conf}")
    # The claimed ready flag decides nothing, in either direction.
    for claimed in (True, False, "yes", None, 1):
        view = _view()
        view["ready"] = claimed
        for w in view["wallets"].values():
            w["ready"] = claimed
        r.check("claimed_flag_ignored", _funding(view)["ok"] is True)
        view = _view(amounts=(NEED - 1,))
        view["ready"] = claimed
        r.check("claimed_flag_ignored", _funding(view)["ok"] is False)
    # Tip boundary: a UTXO at the tip passes, one above any
    # answering tip is an inconsistency (string detail).
    for height, tip, ok in ((100, 100, True), (100, 99, False),
                            (0, 0, True), (10_000_000, 10_000_000, True)):
        check = _funding(_view(height=height, tip=tip))
        r.check("tip_boundary", check["ok"] is ok, f"{height} {tip}")
    view = _view()
    view["wallets"]["sfd-user"]["tip_heights"][LABELS[1]] = 99
    check = _funding(view)
    r.check("tip_boundary", check["ok"] is False
            and type(check["detail"]) is str)


def _positions(view, role):
    """(label, original, setter) for every judged position."""
    w = view["wallets"][role]
    out = []
    for key in ("address", "script_pubkey_hex", "confirmed_utxos",
                "mempool_utxos", "confirmed_sats", "shortfall_sats",
                "funding_need_sats", "source", "sources",
                "tip_heights", "utxos_bound", "utxo_inclusions_bound",
                "utxos_unspent_bound", "utxos_mature_bound",
                "utxos_final_bound", "utxos_value_bound",
                "utxos_spend_shape_bound", "corroborated",
                "bound_sources", "endpoint_errors"):
        out.append((f"{role}.{key}", w[key],
                    lambda v, k=key, w=w: w.__setitem__(k, v)))
    for key in ("txid", "vout", "value_sats", "block_height",
                "block_hash", "block_time"):
        utxo = w["confirmed_utxos"][0]
        out.append((f"{role}.confirmed.{key}", utxo[key],
                    lambda v, k=key, u=utxo: u.__setitem__(k, v)))
    for key in ("txid", "vout", "value_sats"):
        utxo = w["mempool_utxos"][0]
        out.append((f"{role}.mempool.{key}", utxo[key],
                    lambda v, k=key, u=utxo: u.__setitem__(k, v)))
    out.append((f"{role}.sources.value", w["sources"][LABELS[0]],
                lambda v, w=w: w["sources"].__setitem__(LABELS[0], v)))
    out.append((f"{role}.tips.value", w["tip_heights"][LABELS[0]],
                lambda v, w=w: w["tip_heights"].__setitem__(LABELS[0], v)))
    return out


def verify_adversarial(r):
    # Honest base has a mempool UTXO so every position exists.
    base = _view(mempool_amounts=(5_000,))
    assert _funding(copy.deepcopy(base))["ok"] is True
    for role in ROLES:
        # Positions are re-derived per copy; labels/originals first.
        labels = [(label, original)
                  for label, original, _ in _positions(base, role)]
        for i, (label, original) in enumerate(labels):
            for value in _hostile(original):
                view = copy.deepcopy(base)
                _positions(view, role)[i][2](value)
                check = _funding(view)
                r.refusal("funding_position")
                r.check("adversarial_funding",
                        check["ok"] is False
                        and len(str(check["detail"])) <= MAX_DETAIL_LEN,
                        f"{label} <- {type(value).__name__}")
            # Deleting the position also fails closed.
            view = copy.deepcopy(base)
            w = view["wallets"][role]
            parts = label.split(".")
            if len(parts) == 2:
                del w[parts[1]]
                r.refusal("funding_missing")
                r.check("adversarial_funding",
                        _funding(view)["ok"] is False, f"del {label}")
    # Result / wallets shape itself.
    for bad in _hostile({}) + [{}, {"wallets": {}}, {"wallets": []},
                               {"wallets": {"sfd-user": {}}},
                               {"wallets": {"sfd-user": {}, "sfd-hp": {},
                                            "extra": {}}},
                               {"ready": True}]:
        r.refusal("funding_shape")
        check = _funding(bad)
        r.check("adversarial_funding", check["ok"] is False
                and len(str(check["detail"])) <= MAX_DETAIL_LEN)
    # Extra UTXO keys, unknown/duplicate sources, stray tips.
    mutations = [
        lambda w: w["confirmed_utxos"][0].update(extra=1),
        lambda w: w["mempool_utxos"][0].update(block_height=100),
        lambda w: w["sources"].update({"unknown.example": NEED}),
        lambda w: w["tip_heights"].pop(LABELS[1]),
        lambda w: w["tip_heights"].update({LABELS[2]: 101}),
        lambda w: w.update(bound_sources=[LABELS[0], LABELS[0]]),
        lambda w: w.update(bound_sources=[LABELS[1]]),
        lambda w: w.update(source=LABELS[2]),
        lambda w: w["confirmed_utxos"].append(
            dict(w["confirmed_utxos"][0])),
        lambda w: w.update(confirmed_utxos=
                           w["confirmed_utxos"] * (MAX_UTXOS + 1)),
    ]
    for mutate in mutations:
        view = copy.deepcopy(base)
        mutate(view["wallets"]["sfd-user"])
        r.refusal("funding_shape")
        r.check("adversarial_funding", _funding(view)["ok"] is False)
    # Hostile exceptions from the chain view itself.
    class _BadStr(Exception):
        def __str__(self):
            raise RuntimeError("hostile str")

    for exc in (_BadStr(), RuntimeError("x" * 100_000),
                ValueError(10 ** 5000), KeyError("wallets")):
        def boom(exc=exc):
            raise exc
        check = preflight.check_funding(boom)
        r.refusal("funding_exception")
        r.check("error_leaks", check["ok"] is False
                and len(check["detail"]) <= 600, type(exc).__name__)


def verify_boundaries_and_identity(r):
    base = _view(mempool_amounts=(5_000,))

    def variant(mutate):
        view = copy.deepcopy(base)
        mutate(view["wallets"])
        return _funding(view)["ok"]

    user = lambda w: w["sfd-user"]  # noqa: E731
    cases = [
        # (mutation, expected ok)
        (lambda w: user(w)["mempool_utxos"][0].update(vout=2**32 - 1), True),
        (lambda w: user(w)["mempool_utxos"][0].update(vout=2**32), False),
        (lambda w: user(w)["mempool_utxos"][0].update(value_sats=MAX_MONEY), True),
        (lambda w: user(w)["mempool_utxos"][0].update(value_sats=MAX_MONEY + 1), False),
        (lambda w: user(w)["mempool_utxos"][0].update(value_sats=0), True),
        (lambda w: user(w)["confirmed_utxos"][0].update(block_time=0), False),
        (lambda w: user(w)["confirmed_utxos"][0].update(block_time=2**32), False),
        (lambda w: user(w)["confirmed_utxos"][0].update(block_height=10_000_001), False),
        (lambda w: user(w).update(endpoint_errors=["e"] * 16), True),
        (lambda w: user(w).update(endpoint_errors=["e"] * 17), False),
        (lambda w: user(w).update(endpoint_errors=["e" * 512]), True),
        (lambda w: user(w).update(endpoint_errors=["e" * 513]), False),
        (lambda w: user(w).update(utxos_bound=MAX_UTXOS), True),
        (lambda w: user(w).update(utxos_bound=MAX_UTXOS + 1), False),
        (lambda w: user(w).update(utxos_bound=1), False),  # set is 2
        (lambda w: user(w).update(utxo_inclusions_bound=2), False),
        (lambda w: user(w)["confirmed_utxos"][0].update(txid="AB" * 32), False),
        (lambda w: user(w)["confirmed_utxos"][0].update(txid="a" * 63), False),
        (lambda w: user(w)["confirmed_utxos"][0].update(txid="a" * 65), False),
    ]
    for i, (mutate, expected) in enumerate(cases):
        r.check("range_boundaries", variant(mutate) is expected, str(i))
    # One block time at the extremes, both wallets together.
    for when in (1, 2**32 - 1):
        r.check("range_boundaries",
                _funding(_view(block_time=when))["ok"] is True)
    # Cross-wallet identity, every combination.
    def steal(dst_list, src_list, vout=None):
        def mutate(w):
            utxo = dict(w["sfd-hp"][dst_list][0])
            src = w["sfd-user"][src_list][0]
            utxo["txid"] = src["txid"]
            utxo["vout"] = src["vout"] if vout is None else vout
            w["sfd-hp"][dst_list][0] = utxo
        return mutate

    for dst in ("confirmed_utxos", "mempool_utxos"):
        for src in ("confirmed_utxos", "mempool_utxos"):
            r.check("cross_wallet_outpoint",
                    variant(steal(dst, src)) is False, f"{dst} {src}")
            if dst != src:
                # Same transaction, other output, other status.
                r.check("cross_wallet_status",
                        variant(steal(dst, src, vout=7)) is False,
                        f"{dst} {src}")
    # Two outputs of one confirmed transaction, one per wallet,
    # same block: legitimate and ready.
    r.check("cross_wallet_status",
            variant(steal("confirmed_utxos", "confirmed_utxos",
                          vout=7)) is True)
    # One height, two blocks; one hash, two heights/times.
    r.check("block_identity", variant(
        lambda w: w["sfd-hp"]["confirmed_utxos"][0].update(
            block_hash="cd" * 32)) is False)
    r.check("block_identity", variant(
        lambda w: w["sfd-hp"]["confirmed_utxos"][0].update(
            block_height=99)) is False)
    r.check("block_identity", variant(
        lambda w: w["sfd-hp"]["confirmed_utxos"][0].update(
            block_time=1_700_000_001)) is False)


def verify_tools(r, tmp):
    bin_dir = Path(tmp) / "bin"
    bin_dir.mkdir()
    paths = {}
    for tool in TOOLS:
        p = bin_dir / tool
        p.write_text("#!/bin/sh\n")
        os.chmod(p, 0o755)
        paths[tool] = str(p)
    for mask in range(16):
        present = {t for i, t in enumerate(TOOLS) if mask >> i & 1}
        check = preflight.check_tools(
            which=lambda t, p=present: paths[t] if t in p else None,
            extra_dirs=())
        r.check("tools_subsets", check["ok"] is (mask == 15), str(mask))
        if mask != 15:
            missing = check["detail"].removeprefix("missing: ").split(", ")
            r.check("tools_subsets",
                    missing == [t for t in TOOLS if t not in present])
        else:
            r.check("tools_subsets", check["detail"] == paths)
    # Extra-directory fallback, precedence, non-executable skip.
    check = preflight.check_tools(which=lambda t: None,
                                  extra_dirs=(str(bin_dir),))
    r.check("tools_fallback", check["ok"] is True
            and check["detail"] == paths)
    other = Path(tmp) / "other"
    other.mkdir()
    for tool in TOOLS:
        p = other / tool
        p.write_text("x")
        os.chmod(p, 0o755)
    check = preflight.check_tools(which=lambda t: paths[t],
                                  extra_dirs=(str(other),))
    r.check("tools_fallback", check["detail"] == paths)
    os.chmod(other / "cargo", 0o644)
    check = preflight.check_tools(which=lambda t: None,
                                  extra_dirs=(str(other),))
    r.check("tools_fallback", check["ok"] is False
            and check["detail"] == "missing: cargo")
    # Broken lookups never pass and never crash.
    broken = [lambda t: "", lambda t: str(bin_dir),
              lambda t: str(other / "cargo"), lambda t: 42,
              lambda t: None, lambda t: _BadRepr(),
              lambda t: "/nonexistent/" + t]
    for which in broken:
        r.refusal("tools_broken")
        r.check("tools_broken", preflight.check_tools(
            which=which, extra_dirs=())["ok"] is False)
    def raising(t):
        raise RuntimeError("lookup down")
    check = preflight.check_tools(which=raising, extra_dirs=())
    r.check("tools_broken", check["ok"] is False
            and "lookup down" in check["detail"])
    for dirs in ("x", 42, None, (42,), [None], {str(bin_dir)}):
        r.refusal("tools_broken")
        r.check("tools_broken", preflight.check_tools(
            which=lambda t: paths[t], extra_dirs=dirs)["ok"] is False)


def verify_ledger_and_key(r, tmp):
    tmp = Path(tmp)
    key = tmp / "oracle_key.json"
    key.write_text("{}")
    for mode in range(0o1000):
        os.chmod(key, mode)
        r.check("key_modes",
                preflight.check_oracle_key(key)["ok"] is (mode == 0o600),
                oct(mode))
    os.chmod(key, 0o600)
    ledger = tmp / "sfd.jsonl"
    shapes = {}
    link = tmp / "link"
    link.symlink_to(key)
    dangling = tmp / "dangling"
    dangling.symlink_to(tmp / "nowhere")
    fifo = tmp / "fifo"
    os.mkfifo(fifo, 0o600)
    shapes = {"symlink": link, "dangling": dangling, "fifo": fifo,
              "directory": tmp}
    for label, path in shapes.items():
        r.check("path_shapes",
                preflight.check_oracle_key(path)["ok"] is False, label)
        r.check("path_shapes",
                preflight.check_ledger(path)["ok"] is False, label)
    r.check("path_shapes",
            preflight.check_oracle_key(tmp / "absent")["ok"] is False)
    check = preflight.check_ledger(ledger)
    r.check("path_shapes", check["ok"] is True
            and "absent" in check["detail"])
    for bad in (None, 1, 1.0, b"x", ["x"], {"x": 1}, True, _BadRepr()):
        r.refusal("path_type")
        r.check("path_types", preflight.check_ledger(bad)["ok"] is False)
        r.check("path_types",
                preflight.check_oracle_key(bad)["ok"] is False)
    # Tampered / corrupt ledgers fail closed with bounded detail.
    for i, content in enumerate(
            ('{"seq": 0, "hash": "00"}\n', "not json\n",
             '{"seq": 0}\n' * 3, "x" * 100_000, "[1, 2]\n")):
        bad = tmp / f"bad{i}.jsonl"
        bad.write_text(content)
        check = preflight.check_ledger(bad)
        r.refusal("ledger_tampered")
        r.check("ledger_tampered", check["ok"] is False
                and len(str(check["detail"])) <= MAX_DETAIL_LEN, str(i))
    empty = tmp / "empty.jsonl"
    for content in ("", "\n\n"):  # lifecycle: blank is empty
        empty.write_text(content)
        r.check("ledger_tampered",
                preflight.check_ledger(empty)["ok"] is True)
    # A sound ledger passes; its status() flags are exactly the
    # hand-listed tuple; one unsound record blocks readiness.
    book = lifecycle.Ledger(ledger)
    lifecycle.mint(book, currency="USD", p0_cents=4_500_000,
                   mint_cents=10_000, user_pubkey=USER_PK,
                   hp_pubkey=HP_PK, created_at=1_700_000_000)
    status = lifecycle.Ledger(ledger).status()
    r.check("ledger_flags", LEDGER_FLAGS <= set(status)
            and set(status) - LEDGER_FLAGS
            == {"entries", "pinned_oracle_pubkey", "vaults"})
    check = preflight.check_ledger(ledger)
    r.check("ledger_sound", check["ok"] is True
            and check["detail"] == {"entries": 1, "vaults": 1})
    book.append({"kind": "transfer", "mode": "live",
                 "vault_id": "x", "amount_sats": 222_222})
    check = preflight.check_ledger(ledger)
    r.check("ledger_sound", check["ok"] is False
            and check["detail"]["flags"]["unknown_record_entries"]
            == [1])


def verify_verdict_and_purity(r, tmp):
    def checks(oks):
        return [{"name": name, "ok": ok, "detail": "d"}
                for name, ok in zip(CHECK_NAMES, oks, strict=True)]

    for mask in range(16):
        oks = tuple(bool(mask >> i & 1) for i in range(4))
        result = preflight.evaluate(checks(oks))
        r.check("verdict_grid", result["ready_for_wp5"] is (mask == 15)
                and result["checks"] == checks(oks), str(mask))
    good = checks((True,) * 4)
    forged = [[], good[:1], good[:3], good + good[:1],
              good[::-1], [good[0]] * 4, None, "checks", 42,
              tuple(good), {"checks": good}]
    for i in range(4):
        for ok in (1, "yes", None, 1.0, [True], _IntSub(1)):
            bad = copy.deepcopy(good)
            bad[i]["ok"] = ok
            forged.append(bad)
        for mutate in (lambda c: c.update(name="extra"),
                       lambda c: c.pop("detail"),
                       lambda c: c.update(extra=1),
                       lambda c: c.pop("ok")):
            bad = copy.deepcopy(good)
            mutate(bad[i])
            forged.append(bad)
    for bad in forged:
        r.refusal("verdict_forged")
        r.check("verdict_integrity",
                preflight.evaluate(bad)["ready_for_wp5"] is False)
    # Offline flag: strict bool only, offline never ready, and a
    # malformed flag never reaches the (here injected) network.
    tmp = Path(tmp)
    key = tmp / "k.json"
    key.write_text("{}")
    os.chmod(key, 0o600)
    called = []
    for flag in ("yes", 1, 0, None, 1.0, [True]):
        result = preflight.run(
            ledger_path=str(tmp / "absent.jsonl"), offline=flag,
            utxo_status=lambda: called.append(1) or _view(),
            oracle_key_path=key)
        r.check("offline_flag", result["ready_for_wp5"] is False
                and result["checks"][1]["ok"] is False)
    r.check("offline_flag", called == [])
    result = preflight.run(ledger_path=str(tmp / "absent.jsonl"),
                           offline=True, oracle_key_path=key)
    r.check("offline_flag", result["ready_for_wp5"] is False
            and "not checked" in result["checks"][1]["detail"]
            and tuple(c["name"] for c in result["checks"])
            == CHECK_NAMES)
    # Purity: the view is unmutated, details are copies, a failed
    # call changes nothing, constants never move.
    view = _view(mempool_amounts=(5_000,))
    snapshot = copy.deepcopy(view)
    first = _funding(view)
    r.check("purity", view == snapshot)
    first["detail"]["sfd-user"]["sources"].clear()
    first["detail"]["sfd-user"]["bound_sources"].clear()
    r.check("purity", view == snapshot and _funding(view)["ok"] is True)
    _funding({"wallets": {}})
    r.check("purity", _funding(view) == _funding(snapshot))
    r.check("purity", preflight.REQUIRED_TOOLS == TOOLS
            and preflight.CHECK_NAMES == CHECK_NAMES
            and chainview.FUNDING_NEED_SATS == NEED)


def main():
    r = Results()
    verify_constants(r)
    verify_funding_grids(r)
    verify_adversarial(r)
    verify_boundaries_and_identity(r)
    with tempfile.TemporaryDirectory() as tmp:
        verify_tools(r, tmp)
        verify_ledger_and_key(r, tmp)
        verify_verdict_and_purity(r, tmp)
    total = sum(r.counts.values())
    print("SFD preflight property verification (oracle: the "
          "preflight header and PHASE1_PLAN.md WP7 figures; "
          "funding/quorum grids, adversarial types at every "
          "position, identity, tools, ledger/key shapes, verdict "
          "integrity, purity; offline)")
    for name in sorted(r.counts):
        print(f"  {name}: {r.counts[name]} checks")
    for kind in sorted(r.refusals):
        print(f"  refusals[{kind}]: {r.refusals[kind]} "
              f"(counted separately, not property passes)")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures[:40]:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        return 1
    print("All properties hold. Honest limits: property "
          "verification is not a formal proof and not an "
          "independent audit (Phase 3); the chain view's binding "
          "reads and the ledger's replay rules are verified in "
          "their own modules, their reported shapes judged here; "
          "same-sum set disagreement shows only through the "
          "corroborated flag, a necessary condition; the key "
          "file's contents are deliberately never read.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
