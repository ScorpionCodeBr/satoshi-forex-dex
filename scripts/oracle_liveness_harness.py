# A14 oracle liveness harness: deterministic fault patterns over
# prototype/oracle/liveness.py (emulated carrier, virtual clock),
# measuring where a price round finalizes and where it fails
# closed. Every report, vote and finalization is real
# consensus_qc cryptography; fault parameters are declared here,
# never measured deployment, and virtual seconds are schedule
# units (12 phases of 10), not a network constant.
#
# Exhaustive where the space is small (crash boundaries, every
# bipartition, every single dropped link), structured where it is
# not (ring/line topologies, delay boundary, timed partition,
# equivocation count, late injection, split vote), plus seeded
# random drop graphs checked against the stated sufficient
# condition: five honest operators in one strongly connected
# component must finalize a normal round. Safety is asserted by
# liveness.run_round itself (two finalized digests raise).
#
# Run: python3 scripts/oracle_liveness_harness.py [--quick]
# Test only. No mainnet keys, no real funds.

import hashlib
import itertools
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prototype.oracle import consensus_qc as cq, liveness as lv
from prototype.oracle import transport
from prototype.oracle.bip340 import pubkey_from_secret

SECRETS = {i: hashlib.sha256(f"sol10-op-{i}".encode()).digest()
           for i in range(1, 8)}
ROSTER = transport.Roster(
    {i: pubkey_from_secret(s) for i, s in SECRETS.items()})
PRICES = {1: 9000000, 2: 9000100, 3: 8999900, 4: 9000200,
          5: 8999800, 6: 9100000, 7: 8900000}
FEED, SEQ = "BTC/USD", 42
ALL = list(range(1, 8))
LINKS = [(a, b) for a in ALL for b in ALL if a != b]
CACHE = {}
_SIGNED = {}


def signed(tier, seq=SEQ):
    if (tier, seq) not in _SIGNED:
        _SIGNED[(tier, seq)] = {
            i: cq.sign_report(ROSTER, SECRETS[i], FEED, seq, tier,
                              i, PRICES[i]) for i in ALL}
    return _SIGNED[(tier, seq)]


def run(tier="normal", seq=SEQ, prices=None, **kw):
    kw.setdefault("cache", CACHE)
    kw.setdefault("signed_reports", signed(tier, seq))
    return lv.run_round(ROSTER, SECRETS, FEED, seq, tier,
                        PRICES if prices is None else prices, **kw)


def ok(r):
    return bool(r["finalized_by"])


def crashes(tier, dead_count):
    cases = list(itertools.combinations(ALL, dead_count))
    done = sum(ok(run(tier, live=[i for i in ALL if i not in dead]))
               for dead in cases)
    return {"tier": tier, "dead": dead_count, "finalized": done,
            "cases": len(cases)}


def bipartitions(tier):
    """Every split into two non-empty groups, counted once."""
    seen, rows = set(), {}
    for k in range(1, 7):
        for group in itertools.combinations(ALL, k):
            rest = tuple(i for i in ALL if i not in group)
            key = tuple(sorted((group, rest)))
            if key in seen:
                continue
            seen.add(key)
            r = run(tier, partition=[set(group), set(rest)])
            shape = f"{max(len(group), len(rest))}/" \
                    f"{min(len(group), len(rest))}"
            row = rows.setdefault(shape, {"finalized": 0, "cases": 0,
                                          "wrong_side": 0})
            row["cases"] += 1
            row["finalized"] += ok(r)
            big = set(group) if len(group) >= len(rest) else set(rest)
            if not set(r["finalized_by"]) <= big:
                row["wrong_side"] += 1
    return {"tier": tier, "shapes": dict(sorted(rows.items())),
            "cases": len(seen)}


def single_drops():
    done = sum(ok(run(drop_links=[link])) for link in LINKS)
    return {"finalized": done, "cases": len(LINKS)}


def _drops_except(keep):
    return [l for l in LINKS if l not in keep]


def topologies():
    ring = {(i, i % 7 + 1) for i in ALL}
    out = {}
    for rounds in (4, 5, 6):
        r = run(drop_links=_drops_except(ring), report_rounds=rounds)
        out[f"ring_{rounds}_report_rounds"] = {
            "finalized_by": r["finalized_by"],
            "distinct_votes": len(set(r["votes"].values())),
            "first_finalized_at": r["first_finalized_at"]}
    r = run(drop_links=_drops_except(ring - {(7, 1)}))
    out["ring_minus_one_link"] = {
        "finalized_by": r["finalized_by"],
        "votes": len(r["votes"]),
        "distinct_votes": len(set(r["votes"].values()))}
    # Five honest operators strongly connected, two cut off from
    # everything: the bound's exact shape, not a partition.
    core = {1, 2, 3, 4, 5}
    r = run(drop_links=[l for l in LINKS
                        if not (l[0] in core and l[1] in core)])
    out["core5_isolated2"] = {"finalized_by": r["finalized_by"],
                              "first_finalized_at":
                                  r["first_finalized_at"]}
    return out


def _scc_sizes(keep):
    reach = {i: {i} for i in ALL}
    for _ in ALL:
        for a, b in keep:
            reach[a] |= reach[b]
    comps = []
    for i in ALL:
        comp = {j for j in ALL
                if j in reach[i] and i in reach[j]}
        if comp not in comps:
            comps.append(comp)
    return sorted((len(c) for c in comps), reverse=True)


def random_drops(cases=48, seed=14):
    """Seeded drop graphs; the sufficient condition must hold
    every time it applies, and no case may finalize two prices
    (run_round raises). Reports how often the bound applied, so a
    vacuous sweep cannot look like evidence."""
    rng = random.Random(seed)
    rows = {"cases": 0, "bound_applied": 0, "bound_finalized": 0,
            "outside": 0, "outside_finalized": 0}
    for case in range(cases):
        p = (0.2, 0.4, 0.6, 0.8)[case % 4]
        drops = [l for l in LINKS if rng.random() < p]
        keep = [l for l in LINKS if l not in drops]
        r = run(drop_links=drops)
        rows["cases"] += 1
        if _scc_sizes(keep)[0] >= 5:
            rows["bound_applied"] += 1
            rows["bound_finalized"] += ok(r)
        else:
            rows["outside"] += 1
            rows["outside_finalized"] += ok(r)
    return rows


def delays():
    out = {}
    for d in (0, 10, 30, 60, 61):
        r = run(default_delay=d)
        out[f"uniform_{d}"] = {
            "finalized": ok(r),
            "first_finalized_at": r["first_finalized_at"]}
    ring = {(i, i % 7 + 1) for i in ALL}
    for d in (10, 11):
        r = run(drop_links=_drops_except(ring), default_delay=d)
        out[f"ring_hop_{d}"] = {
            "finalized": ok(r),
            "first_finalized_at": r["first_finalized_at"]}
    r = run(delays=lambda s, t, env: (s * 7 + t * 3) % 10,
            duplicate_links=[(2, 5), (6, 1), (3, 4)])
    out["reorder_and_duplicates"] = {
        "finalized_by": r["finalized_by"],
        "first_finalized_at": r["first_finalized_at"]}
    return out


def timed_partition():
    out = {}
    for until in (30, 60, 61):
        r = run(partition=[{1, 2, 3, 4}, {5, 6, 7}],
                partition_until=until)
        out[f"heals_at_{until}"] = {
            "finalized_by": r["finalized_by"],
            "first_finalized_at": r["first_finalized_at"]}
    return out


def _equivocation(tier, bad):
    """`bad` operators sign two prices, show one to each end of
    the honest set, then go silent; the honest rest must exclude
    them from signed evidence, not obey either price."""
    honest = [i for i in ALL if i not in bad]
    seeded = {}
    for i in bad:
        a = cq.sign_report(ROSTER, SECRETS[i], FEED, SEQ, tier, i,
                           PRICES[i] + 500000)
        b = cq.sign_report(ROSTER, SECRETS[i], FEED, SEQ, tier, i,
                           PRICES[i] - 500000)
        seeded.setdefault(honest[0], []).append(a)
        seeded.setdefault(honest[-1], []).append(b)
    return run(tier, live=honest,
               prices={i: PRICES[i] for i in honest},
               seeded_reports=seeded)


def equivocation():
    out = {}
    for tier, counts in (("normal", (1, 2, 3)), ("stress", (1, 2))):
        for n in counts:
            r = _equivocation(tier, list(range(8 - n, 8)))
            out[f"{tier}_{n}"] = {
                "finalized_by": r["finalized_by"],
                "price_cents": r["price_cents"],
                "excluded": r["equivocators_excluded"][1]}
    # The defect this fixes, measured on the raw rule: one
    # equivocator in a full honest view refuses the candidate.
    reports = list(signed("normal").values()) + [
        cq.sign_report(ROSTER, SECRETS[7], FEED, SEQ, "normal", 7,
                       PRICES[7] + 500000)]
    try:
        cq.canonical_candidate(ROSTER, reports, FEED, SEQ, "normal")
        out["raw_rule_one_equivocator"] = "candidate built"
    except cq.ConsensusError as exc:
        out["raw_rule_one_equivocator"] = f"refused: {exc}"
    # Late injection, after dissemination, to one operator of an
    # exactly-at-threshold set: that round is lost, fail-closed.
    late = cq.sign_report(ROSTER, SECRETS[1], FEED, SEQ, "normal",
                          1, PRICES[1] + 500000)
    r = run(live=[1, 2, 3, 4, 5],
            prices={i: PRICES[i] for i in range(1, 6)},
            pre_vote_reports={2: [late]})
    out["late_injection_at_threshold"] = {
        "finalized_by": r["finalized_by"], "votes": len(r["votes"]),
        "abstention_2": r["abstentions"].get(2)}
    r = run(live=[1, 2, 3, 4, 5, 6],
            prices={i: PRICES[i] for i in range(1, 7)},
            pre_vote_reports={2: [late]})
    out["late_injection_one_spare"] = {
        "finalized_by": r["finalized_by"],
        "distinct_votes": len(set(r["votes"].values()))}
    forged = dict(signed("normal")[7], price_cents=1)
    r = run(seeded_reports={1: [forged]})
    out["forged_report"] = {"finalized_by": r["finalized_by"],
                            "rejected_by_1": r["rejected"][1],
                            "price_cents": r["price_cents"]}
    return out


def split_vote():
    """Voting after one dissemination phase instead of six, on a
    graph where the two ends see different five-report views:
    split votes, nothing finalized, the same sequence still stuck
    after the network heals (vote-once), the next sequence fine.
    The same graph with the full schedule finalizes."""
    drops = ([(a, b) for a in (6, 7) for b in (1, 2, 3)]
             + [(a, b) for a in (1, 2) for b in (4, 5, 6, 7)])
    early = run(drop_links=drops, report_rounds=1)
    ledgers = early["ledgers"]
    retry = run(ledgers=ledgers)
    nxt = run(seq=SEQ + 1, ledgers=ledgers)
    full = run(drop_links=drops)
    return {
        "one_phase": {"finalized_by": early["finalized_by"],
                      "votes": len(early["votes"]),
                      "distinct_votes":
                          len(set(early["votes"].values())),
                      "views": {i: early["views"][i]
                                for i in (1, 7)}},
        "same_sequence_after_heal": {
            "finalized_by": retry["finalized_by"],
            "votes": len(retry["votes"]),
            "vote_once_abstentions": sorted(
                i for i, why in retry["abstentions"].items()
                if why.startswith("vote-once"))},
        "next_sequence": {"finalized_by": nxt["finalized_by"],
                          "first_finalized_at":
                              nxt["first_finalized_at"]},
        "full_schedule_same_graph": {
            "finalized_by": full["finalized_by"],
            "first_finalized_at": full["first_finalized_at"]}}


def slow_and_forged():
    """One slow operator at exactly threshold (every link to or
    from 5 delayed d virtual seconds; vote at 60, schedule ends
    120), and a forged ballot injected before the vote flood."""
    out = {}
    for d in (10, 50, 61):
        r = run(live=[1, 2, 3, 4, 5],
                prices={i: PRICES[i] for i in range(1, 6)},
                delays=lambda a, b, env, d=d:
                    d if 5 in (a, b) else 0)
        out[f"slow5_delay_{d}"] = {
            "finalized_by": r["finalized_by"],
            "votes": len(r["votes"]),
            "first_finalized_at": r["first_finalized_at"]}
    qc = cq.build_qc(ROSTER, [signed("normal")[i]
                              for i in range(1, 6)],
                     FEED, SEQ, "normal")
    forged = {"qc": qc, "vote": {"operator_id": 6,
              "digest": qc["digest"], "sig": "00" * 64}}
    r = run(seeded_ballots={1: [forged]})
    out["forged_ballot"] = {"finalized_by": r["finalized_by"],
                            "rejected_by_1": r["rejected"][1],
                            "price_cents": r["price_cents"]}
    return out


def measure(quick=False):
    out = {"healthy": {}, "crashes": [], "bipartitions": []}
    for tier in ("normal", "stress"):
        r = run(tier)
        out["healthy"][tier] = {
            "finalized_by": r["finalized_by"],
            "price_cents": r["price_cents"],
            "first_finalized_at": r["first_finalized_at"],
            "virtual_seconds": r["virtual_seconds"],
            "phases": len(r["phases"])}
    out["crashes"] = [crashes("normal", 2), crashes("normal", 3),
                      crashes("stress", 1), crashes("stress", 2)]
    out["bipartitions"] = [bipartitions("normal")]
    if not quick:
        out["bipartitions"].append(bipartitions("stress"))
        out["single_dropped_links"] = single_drops()
        out["random_drop_graphs"] = random_drops()
    out["topologies"] = topologies()
    out["delays"] = delays()
    out["timed_partition_4_3"] = timed_partition()
    out["equivocation"] = equivocation()
    out["split_vote"] = split_vote()
    out["slow_and_forged"] = slow_and_forged()
    return out


if __name__ == "__main__":
    print(json.dumps(measure(quick="--quick" in sys.argv),
                     indent=1, sort_keys=True))
