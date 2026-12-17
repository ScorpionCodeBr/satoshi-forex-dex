# SOL-10 emulation: deterministic pre-FROST price agreement, QC
# finalization, conflicting-QC halt evidence, quorum roster rotation.
#
# Correction to the audit text this implements (2026-12-17, SOL-10):
# "the first q valid reports" is NOT a canonical set. Arrival order
# differs per node, so honest nodes can build different QCs for the
# same epoch and a halt-on-conflict rule would halt honest operation.
# What is sound, and implemented here, is:
#   * determinism GIVEN an agreed report set (sorted by operator_id,
#     median-lower, one domain-separated digest everyone recomputes);
#   * a canonical candidate rule for a common view (the q smallest
#     operator ids among valid reports -- never arrival order);
#   * vote-once round-2 votes (an honest operator signs at most one
#     digest per (feed, sequence)); finalization needs >=5 distinct
#     roster signatures (6 in stress, so stress is never weaker);
#   * two FINALIZED different digests for one (feed, sequence) then
#     prove double-signing by at least 2*threshold-7 operators
#     (3 for 5-of-7, 5 for 6-of-7) and yield verifiable HALT evidence.
#
# Honest limits: this is safety + determinism in-process, not a full
# BFT consensus protocol. There is no leader election, view change,
# timeout or network, so LIVENESS under partition / divergent views
# is not proven: honest operators who never obtain a common view may
# finalize nothing (fail-closed), they cannot finalize two prices
# without the double-signing above. Noise_XX transport is specified
# in docs/sol10-noise-xx.md and NOT implemented (no Noise library is
# available offline here; hand-rolling it would be worse than none).
# Identity rotation does not rotate FROST shares: a rotated operator
# still needs resharing / re-DKG before it can threshold-sign.
# Test only. No mainnet keys, no real funds.

import functools
import json

from . import transport
from .bip340 import _tagged_hash, pubkey_from_secret, schnorr_sign, schnorr_verify

OPERATORS = 7
THRESHOLDS = {"normal": 5, "stress": 6}


class ConsensusError(Exception):
    pass


@functools.lru_cache(maxsize=4096)
def _verify_sig(pubkey, digest, sig):
    """Schnorr verification is a pure function of its bytes; a
    bounded cache keeps dissemination (the same signed report or
    vote arriving over many paths, liveness.py) from re-verifying
    identical bytes. Every distinct triple is still verified by
    bip340 itself the first time; the bound keeps hostile unique
    signatures from growing memory without limit."""
    return schnorr_verify(pubkey, digest, sig)


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def _check_roster(roster):
    if len(roster.pubkeys) != OPERATORS:
        raise ConsensusError("SOL-10 roster must have exactly 7 operators")


def _int(v, name, lo=0):
    if isinstance(v, bool) or not isinstance(v, int) or v < lo:
        raise ConsensusError(f"{name} must be an int >= {lo}")
    return v


def _feed(feed):
    if not isinstance(feed, str) or not feed or feed != feed.strip():
        raise ConsensusError("feed must be a non-empty trimmed string")
    return feed


def median_lower(prices):
    """Lower median: sorted[(n-1)//2]. For n=6 that is index 2, never
    an average, so the result is always a price someone reported."""
    prices = list(prices)
    if not prices:
        raise ConsensusError("median of nothing")
    for p in prices:
        _int(p, "price_cents", 1)
    s = sorted(prices)
    return s[(len(s) - 1) // 2]


# --- round 1: signed reports -------------------------------------------

def _report_digest(roster, feed, sequence, tier, oid, price_cents):
    return _tagged_hash("SFD-SOL10-REPORT", _canon({
        "roster_id": roster.roster_id, "feed": feed, "sequence": sequence,
        "tier": tier, "operator_id": oid, "price_cents": price_cents}))


def sign_report(roster, secret, feed, sequence, tier, oid, price_cents):
    _check_roster(roster); _feed(feed); _int(sequence, "sequence")
    _int(price_cents, "price_cents", 1)
    if tier not in THRESHOLDS or oid not in roster.pubkeys:
        raise ConsensusError("bad tier or operator")
    if pubkey_from_secret(secret) != roster.pubkeys[oid]:
        raise ConsensusError("secret does not match roster key")
    d = _report_digest(roster, feed, sequence, tier, oid, price_cents)
    return {"feed": feed, "sequence": sequence, "tier": tier,
            "operator_id": oid, "price_cents": price_cents,
            "sig": schnorr_sign(secret, d, b"\x00" * 32).hex()}


def _verify_report(roster, r, feed, sequence, tier):
    if not isinstance(r, dict) or set(r) != {
            "feed", "sequence", "tier", "operator_id", "price_cents", "sig"}:
        raise ConsensusError("report shape")
    if (r["feed"], r["sequence"], r["tier"]) != (feed, sequence, tier):
        raise ConsensusError("report for another round")
    _int(r["price_cents"], "price_cents", 1)
    oid = r["operator_id"]
    if isinstance(oid, bool) or oid not in roster.pubkeys:
        raise ConsensusError("report from non-roster operator")
    try:
        sig = bytes.fromhex(r["sig"])
    except (ValueError, TypeError):
        raise ConsensusError("bad signature encoding") from None
    d = _report_digest(roster, feed, sequence, tier, oid, r["price_cents"])
    if not _verify_sig(roster.pubkeys[oid], d, sig):
        raise ConsensusError("report signature does not verify")
    return r


def verify_report(roster, r, feed, sequence, tier):
    """Public single-report check (shape, round binding, roster
    membership, signature), for dissemination layers that must
    judge reports one at a time as they arrive (liveness.py)
    instead of handing a whole view to canonical_candidate."""
    _check_roster(roster); _feed(feed); _int(sequence, "sequence")
    if tier not in THRESHOLDS:
        raise ConsensusError("bad tier")
    return _verify_report(roster, r, feed, sequence, tier)


def canonical_candidate(roster, reports, feed, sequence, tier):
    """Deterministic candidate from a view: valid reports only, one
    per operator (conflicting reports from one operator refuse the
    whole candidate -- equivocation is evidence, not a choice), the
    q smallest operator ids. Same view -> same QC, any input order."""
    _check_roster(roster); _feed(feed); _int(sequence, "sequence")
    if tier not in THRESHOLDS:
        raise ConsensusError("bad tier")
    by_oid = {}
    for r in reports:
        _verify_report(roster, r, feed, sequence, tier)
        prior = by_oid.get(r["operator_id"])
        if prior is not None and prior["price_cents"] != r["price_cents"]:
            raise ConsensusError(
                f"operator {r['operator_id']} equivocated in round 1")
        by_oid[r["operator_id"]] = r
    q = THRESHOLDS[tier]
    if len(by_oid) < q:
        raise ConsensusError(f"need {q} distinct reports, have {len(by_oid)}")
    chosen = [by_oid[i] for i in sorted(by_oid)[:q]]
    return build_qc(roster, chosen, feed, sequence, tier)


def build_qc(roster, reports, feed, sequence, tier):
    _check_roster(roster)
    q = THRESHOLDS.get(tier)
    if q is None or len(reports) != q:
        raise ConsensusError("QC must contain exactly the tier threshold")
    reports = sorted((_verify_report(roster, r, feed, sequence, tier)
                      for r in reports), key=lambda r: r["operator_id"])
    if len({r["operator_id"] for r in reports}) != q:
        raise ConsensusError("duplicate operator in QC")
    price = median_lower([r["price_cents"] for r in reports])
    qc = {"feed": feed, "sequence": sequence, "tier": tier,
          "price_cents": price, "reports": reports}
    qc["digest"] = qc_digest(roster, qc)
    return qc


def qc_digest(roster, qc):
    """The single digest round 2 / FROST signs. Recomputed, never
    trusted from storage; binds roster, round, price and report set."""
    return _tagged_hash("SFD-SOL10-ROUND-V2", _canon({
        "roster_id": roster.roster_id, "feed": qc["feed"],
        "sequence": qc["sequence"], "tier": qc["tier"],
        "price_cents": qc["price_cents"],
        "reports": [[r["operator_id"], r["price_cents"], r["sig"]]
                    for r in qc["reports"]]})).hex()


def verify_qc(roster, qc):
    rebuilt = build_qc(roster, qc["reports"], qc["feed"],
                       qc["sequence"], qc["tier"])
    if rebuilt["price_cents"] != qc.get("price_cents") \
            or rebuilt["digest"] != qc.get("digest"):
        raise ConsensusError("QC price/digest does not recompute")
    return rebuilt


# --- round 2: vote-once, finalization, halt ----------------------------

class VoteOnceLedger:
    """Local honest-operator rule: at most one digest per (feed,
    sequence). A Byzantine operator can bypass its own ledger; that
    is exactly what halt evidence then proves from signatures."""

    def __init__(self):
        self._voted = {}

    def vote(self, roster, secret, oid, qc):
        qc = verify_qc(roster, qc)
        key = (qc["feed"], qc["sequence"])
        if self._voted.get(key, qc["digest"]) != qc["digest"]:
            raise ConsensusError("vote-once: already voted another digest")
        self._voted[key] = qc["digest"]
        return sign_vote(roster, secret, oid, qc)


def sign_vote(roster, secret, oid, qc):
    if oid not in roster.pubkeys or \
            pubkey_from_secret(secret) != roster.pubkeys[oid]:
        raise ConsensusError("voter key mismatch")
    d = _tagged_hash("SFD-SOL10-VOTE", bytes.fromhex(qc["digest"]))
    return {"operator_id": oid, "digest": qc["digest"],
            "sig": schnorr_sign(secret, d, b"\x00" * 32).hex()}


def verify_vote(roster, v, digest):
    """Public single-vote check (roster membership, digest binding,
    signature), for dissemination layers that must reject a forged
    ballot on arrival instead of letting it sit beside honest votes
    and poison finalize's all-or-nothing check (liveness.py)."""
    oid = v.get("operator_id") if isinstance(v, dict) else None
    if isinstance(oid, bool) or not isinstance(oid, int) \
            or oid not in roster.pubkeys \
            or v.get("digest") != digest:
        raise ConsensusError("vote for another digest / non-roster")
    d = _tagged_hash("SFD-SOL10-VOTE", bytes.fromhex(digest))
    try:
        ok = _verify_sig(roster.pubkeys[oid], d,
                         bytes.fromhex(v["sig"]))
    except (ValueError, TypeError, KeyError):
        ok = False
    if not ok:
        raise ConsensusError("vote signature does not verify")
    return v


def finalize(roster, qc, votes):
    """Bulletin finalization: >= threshold distinct valid roster
    votes on this exact digest. Returns the finalized record."""
    qc = verify_qc(roster, qc)
    seen = {}
    for v in votes:
        verify_vote(roster, v, qc["digest"])
        seen[v["operator_id"]] = v
    need = THRESHOLDS[qc["tier"]]
    if len(seen) < need:
        raise ConsensusError(f"not finalized: {len(seen)} < {need} votes")
    return {"qc": qc, "voters": sorted(seen),
            "votes": [seen[i] for i in sorted(seen)]}


def halt_evidence(roster, a, b):
    """Two finalized records: HALT iff same (feed, sequence) and
    different digests. Both are re-verified from the roster alone;
    returns the proven double-signers, or None if no conflict."""
    a, b = finalize(roster, a["qc"], a["votes"]), finalize(roster, b["qc"], b["votes"])
    if (a["qc"]["feed"], a["qc"]["sequence"]) != \
            (b["qc"]["feed"], b["qc"]["sequence"]) \
            or a["qc"]["digest"] == b["qc"]["digest"]:
        return None
    both = sorted(set(a["voters"]) & set(b["voters"]))
    return {"halt": True, "feed": a["qc"]["feed"],
            "sequence": a["qc"]["sequence"],
            "digests": [a["qc"]["digest"], b["qc"]["digest"]],
            "double_signers": both,
            "minimum_double_signers":
                len(a["voters"]) + len(b["voters"]) - OPERATORS}


# --- quorum roster rotation (5-of-7 + new-key possession) -------------

def _rotation_digest(roster, epoch, oid, new_pub):
    return _tagged_hash("SFD-SOL10-ROTATION", _canon({
        "roster_id": roster.roster_id, "epoch": epoch,
        "operator_id": oid, "new_pubkey": new_pub.hex()}))


def sign_rotation(roster, secret, epoch, oid, new_pub):
    return schnorr_sign(secret, _rotation_digest(roster, epoch, oid, new_pub),
                        b"\x00" * 32).hex()


def apply_quorum_rotation(roster, epoch, oid, new_pub, approvals, new_key_sig):
    """approvals: {operator_id: sig hex}. Needs >=5 distinct CURRENT
    roster signatures plus proof the new key is held. One compromised
    key cannot rotate anyone; a lost key can be replaced by the other
    six. Identity only -- FROST shares need resharing/re-DKG after."""
    _check_roster(roster); _int(epoch, "epoch", 1)
    if oid not in roster.pubkeys or not isinstance(new_pub, (bytes, bytearray)) \
            or len(new_pub) != 32:
        raise ConsensusError("bad rotation target/key")
    new_pub = bytes(new_pub)
    if new_pub in roster.pubkeys.values():
        raise ConsensusError("new key aliases an existing operator")
    d = _rotation_digest(roster, epoch, oid, new_pub)
    valid = set()
    for approver, sig in approvals.items():
        if isinstance(approver, bool) or approver not in roster.pubkeys:
            raise ConsensusError("approval from non-roster operator")
        try:
            ok = _verify_sig(roster.pubkeys[approver], d, bytes.fromhex(sig))
        except (ValueError, TypeError):
            ok = False
        if not ok:
            raise ConsensusError("rotation approval does not verify")
        valid.add(approver)
    if len(valid) < 5:
        raise ConsensusError(f"rotation needs 5-of-7, have {len(valid)}")
    try:
        pop = _verify_sig(new_pub, d, bytes.fromhex(new_key_sig))
    except (ValueError, TypeError):
        pop = False
    if not pop:
        raise ConsensusError("new key possession not proven")
    keys = dict(roster.pubkeys); keys[oid] = new_pub
    return transport.Roster(keys)
