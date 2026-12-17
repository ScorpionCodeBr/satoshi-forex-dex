# Oracle price-round liveness under fault (slice A14): explicit
# report/vote dissemination over the emulated carrier, on top of
# the safety rules in consensus_qc.py.
#
# consensus_qc.py proves safety and determinism GIVEN a view and
# states its own missing piece plainly: no leader election, view
# change, timeout or network, so liveness under partition or
# divergent views was not proven, and one equivocating operator
# whose two signed reports both reached a view made
# canonical_candidate refuse the whole candidate -- a one-operator
# denial of the round even with six honest operators live. This
# module is the transport session that closes exactly that gap,
# as labelled emulation (one process, one virtual clock, fault
# parameters chosen by the caller, never measured deployment):
#
# - No leader and no board in the critical path. A round is a
#   fixed schedule of synchronous dissemination phases on
#   carrier.EmulatedCarrier: REPORT_FLOOD_ROUNDS phases in which
#   every live operator broadcasts every valid signed report it
#   knows (its own first, then relayed ones), one local vote, then
#   VOTE_FLOOD_ROUNDS phases broadcasting every ballot (QC plus
#   vote) it knows. The carrier still never retries silently
#   (socket_carrier.py's rule stands): relaying is an explicit,
#   signed-evidence-carrying protocol phase, and the carrier's
#   per-phase silence/drop/late reports are preserved in the
#   result, so absence stays evidence.
# - Why six and six: with seven operators any reachable pair has
#   a simple path of at most six links, so six flood phases with
#   per-link delay inside one phase window realise every
#   reachability the static link graph allows. Operators in one
#   strongly connected component therefore end the report phases
#   with the SAME view (anything reaching one of them reaches all
#   of them within the schedule), vote the same digest, and the
#   vote phases deliver every component ballot to every component
#   member. That is the whole liveness mechanism; there is no
#   election to stall and no coordinator to lose.
# - Equivocation is excluded, not obeyed. A view holding two
#   distinct valid signed prices from one operator drops that
#   operator from the candidate (the pair is signed evidence,
#   reported in the result) and builds the canonical candidate
#   from the rest. consensus_qc.canonical_candidate keeps its
#   stricter refusal for callers who hand it a raw view; this
#   session never hands it an equivocated operator.
# - Fail-closed outside the bound, by construction and measured:
#   fewer than the tier threshold of usable reports means the
#   operator abstains; fewer than the threshold of votes on one
#   digest means nothing finalizes; the vote-once ledger is
#   consensus_qc's, so honest operators cannot finalize two
#   prices for one (feed, sequence) under any fault pattern here
#   (5+5 and 6+6 both exceed seven one-vote operators).
# - Recovery is the NEXT sequence, never a retry of a stuck one.
#   If operators vote split digests because dissemination was cut
#   short, vote-once makes that sequence permanently unfinalizable
#   even after the network heals (measured in the harness); the
#   following sequence, run on the healed network, finalizes.
#   A deployment must therefore advance the sequence on schedule
#   and treat a missed round as a missed round, not as a round to
#   repair. This is also why the flood schedule must complete
#   before anyone votes: voting early is what manufactures stuck
#   sequences.
#
# The stated bound this implements (numbers from
# scripts/oracle_liveness_harness.py): a normal (5-of-7) round
# finalizes whenever at least five honest live RELAYING operators
# are mutually reachable through live honest operators over
# non-dropped links whose delay fits the phase window, with every
# signed report that is to count present at some live operator
# when dissemination starts. Instances, NOT freely combinable
# (five honest live operators must remain): any two
# crashed/silent operators, any partition keeping five honest
# together, any drop pattern keeping five honest strongly
# connected, equivocation disseminated from the start by up to
# two operators -- inside the fixed 12-phase schedule. Stress
# (6-of-7) is the same statement with six and one. Outside the
# bound the round may finalize nothing (fail-closed); it never
# finalizes two prices. What is NOT claimed: an ADAPTIVE
# Byzantine operator who injects a conflicting signed report to a
# subset late in, or after, dissemination can cost that round
# (views diverge before the vote; measured fail-closed in the
# harness, never a wrong price) -- this is crash/partition/drop/
# delay liveness plus start-of-round equivocation, not full
# Byzantine liveness, which would need signed-chain broadcast
# (Dolev-Strong style) or an equivalent view-change protocol.
# Clock skew (one virtual clock here), real sockets, bandwidth,
# peer discovery, spam/DoS rate limits and a confidential channel
# (docs/sol10-noise-xx.md) stay deployment limits. Threshold
# SIGNING after agreement is a separate session (tier_operator.py,
# slice A10's transport half) with its own link requirements; its
# liveness is NOT proven here and is not hidden inside this bound.
# The dissemination envelope itself is unsigned by design: only
# signed reports, QCs and votes move, every item is verified on
# arrival, so anyone may relay and the sender field is routing,
# not authority; a deployment still authenticates peers for rate
# limiting, not for safety of the price.
#
# Verification caching: signature verification is a pure function
# of (roster, bytes), so a caller may pass one cache across
# emulated sessions in this process; every distinct report, QC
# and ballot set is still verified by consensus_qc itself the
# first time it is seen. No secret is ever cached.
#
# Test only. No mainnet keys, no real funds, no real value.

import copy
import json

from . import carrier, consensus_qc as cq, transport

REPORT_FLOOD_ROUNDS = 6   # n-1 links: longest simple path, 7 ops
VOTE_FLOOD_ROUNDS = 6
PHASE_SECONDS = 10        # virtual; a deployment parameter, not
                          # a measured network constant


class LivenessError(Exception):
    pass


def _key(obj):
    return json.dumps(obj, sort_keys=True,
                      separators=(",", ":")).encode()


class _Cache:
    """Pure-function memoisation of consensus_qc verifications."""

    def __init__(self, store=None):
        self.store = {} if store is None else store

    def report(self, roster, r, feed, sequence, tier):
        k = ("report", roster.roster_id, feed, sequence, tier,
             _key(r) if isinstance(r, dict) else repr(r))
        if k not in self.store:
            try:
                self.store[k] = cq.verify_report(
                    roster, copy.deepcopy(r), feed, sequence, tier)
            except (cq.ConsensusError, TypeError, KeyError):
                self.store[k] = None
        return self.store[k]

    def qc_from_reports(self, roster, reports, feed, sequence,
                        tier):
        k = ("qc", roster.roster_id, feed, sequence, tier,
             tuple(_key(r) for r in reports))
        if k not in self.store:
            self.store[k] = cq.build_qc(
                roster, copy.deepcopy(reports), feed, sequence,
                tier)
        return copy.deepcopy(self.store[k])

    def verified_qc(self, roster, qc):
        k = ("vqc", roster.roster_id,
             _key(qc) if isinstance(qc, dict) else repr(qc))
        if k not in self.store:
            try:
                self.store[k] = cq.verify_qc(
                    roster, copy.deepcopy(qc))
            except (cq.ConsensusError, KeyError, TypeError):
                self.store[k] = None
        got = self.store[k]
        return copy.deepcopy(got) if got is not None else None

    def finalized(self, roster, qc, votes):
        k = ("fin", roster.roster_id, qc["digest"],
             tuple(sorted(_key(v) for v in votes)))
        if k not in self.store:
            try:
                self.store[k] = cq.finalize(
                    roster, copy.deepcopy(qc),
                    copy.deepcopy(votes))
            except cq.ConsensusError:
                self.store[k] = None
        got = self.store[k]
        return copy.deepcopy(got) if got is not None else None


class _Node:
    """One operator's local round state. Holds only its own secret
    and signed public material other operators broadcast."""

    def __init__(self, oid, live, session):
        self.oid = oid
        self.live = live
        self.s = session
        self.reports = {}    # canon key -> verified report
        self.ballots = {}    # (digest, voter) -> {qc, vote}
        self.rejected = 0    # invalid reports/QCs offered

    def add_report(self, r):
        verified = self.s.cache.report(
            self.s.roster, r, self.s.feed, self.s.sequence,
            self.s.tier)
        if verified is None:
            self.rejected += 1
            return False
        self.reports[_key(verified)] = verified
        return True

    def add_ballot(self, ballot):
        if not isinstance(ballot, dict) \
                or set(ballot) != {"qc", "vote"}:
            self.rejected += 1
            return False
        qc = self.s.cache.verified_qc(self.s.roster, ballot["qc"])
        vote = ballot["vote"]
        if qc is None or (qc["feed"], qc["sequence"], qc["tier"]) \
                != (self.s.feed, self.s.sequence, self.s.tier) \
                or not isinstance(vote, dict) \
                or vote.get("digest") != qc["digest"] \
                or vote.get("operator_id") not in self.s.roster.pubkeys:
            self.rejected += 1
            return False
        try:
            cq.verify_vote(self.s.roster, vote, qc["digest"])
        except cq.ConsensusError:
            # A forged ballot rejected on arrival: stored beside
            # honest votes it would poison cq.finalize's
            # all-or-nothing check -- a one-message denial of an
            # otherwise finalized round.
            self.rejected += 1
            return False
        self.ballots[(qc["digest"], vote["operator_id"])] = {
            "qc": qc, "vote": copy.deepcopy(vote)}
        return True

    def receive(self, env):
        if not self.live:
            raise LivenessError(f"operator {self.oid} is down")
        for r in env.get("reports", []):
            self.add_report(r)
        for b in env.get("ballots", []):
            self.add_ballot(b)
        return {"status": "accepted", "kind": env.get("kind"),
                "sender": env.get("sender")}

    def envelope(self, kind):
        return {"sender": self.oid,
                "recipient": transport.BROADCAST, "kind": kind,
                "reports": [copy.deepcopy(self.reports[k])
                            for k in sorted(self.reports)],
                "ballots": [copy.deepcopy(self.ballots[k])
                            for k in sorted(self.ballots)]}

    def view(self):
        """(usable report per operator, equivocated operator ids).
        Two distinct valid prices from one operator exclude that
        operator; duplicates of one price are one report."""
        by_oid = {}
        for r in self.reports.values():
            by_oid.setdefault(r["operator_id"], {})[
                r["price_cents"]] = r
        usable = {oid: next(iter(prices.values()))
                  for oid, prices in by_oid.items()
                  if len(prices) == 1}
        equivocated = sorted(oid for oid, prices in by_oid.items()
                             if len(prices) > 1)
        return usable, equivocated

    def candidate(self):
        usable, equivocated = self.view()
        q = cq.THRESHOLDS[self.s.tier]
        if len(usable) < q:
            return None, equivocated
        chosen = [usable[i] for i in sorted(usable)[:q]]
        return (self.s.cache.qc_from_reports(
            self.s.roster, chosen, self.s.feed, self.s.sequence,
            self.s.tier), equivocated)

    def finalized(self):
        by_digest = {}
        for (digest, _), b in self.ballots.items():
            by_digest.setdefault(digest, []).append(b)
        for digest in sorted(by_digest):
            ballots = by_digest[digest]
            record = self.s.cache.finalized(
                self.s.roster, ballots[0]["qc"],
                [b["vote"] for b in ballots])
            if record is not None:
                return record
        return None


class _Session:
    def __init__(self, roster, feed, sequence, tier, cache):
        self.roster, self.feed = roster, feed
        self.sequence, self.tier = sequence, tier
        self.cache = cache


def run_round(roster, secrets, feed, sequence, tier, prices, *,
              live=None, drop_links=(), delays=None,
              default_delay=0, duplicate_links=(), partition=None,
              partition_until=None, phase_seconds=PHASE_SECONDS,
              report_rounds=REPORT_FLOOD_ROUNDS,
              vote_rounds=VOTE_FLOOD_ROUNDS, seeded_reports=None,
              pre_vote_reports=None, silent_voters=(), ledgers=None,
              seeded_ballots=None,
              cache=None, signed_reports=None):
    """Run one price round under declared faults; return evidence.

    prices: {oid: price_cents} for operators who report honestly
    (an operator absent from prices reports nothing). live: ids
    that are up (default all roster ids); a down operator neither
    sends, relays, votes nor receives. seeded_reports /
    pre_vote_reports: {node_id: [signed reports]} placed in a
    node's view before dissemination / after it, just before the
    vote -- how equivocation and late injection are modelled,
    with real signatures the caller made. ledgers: {oid:
    VoteOnceLedger} kept by the caller across sequences, which is
    what makes a split-vote sequence stay stuck. Faults go to the
    emulated carrier unchanged: dropped directed links, per-link
    delay, duplicates, one partition (optionally timed).

    The result names, per operator, the view it voted from, who
    it excluded as equivocating, its vote or abstention reason,
    and the finalized record it can prove (or None); plus the
    carrier phase reports, virtual times, and the first virtual
    time any operator could finalize. Nothing here declares
    liveness the ballots do not show: `finalized` is
    consensus_qc.finalize's verdict on signed votes."""
    if tier not in cq.THRESHOLDS:
        raise LivenessError(f"bad tier {tier!r}")
    oids = sorted(roster.pubkeys)
    if len(oids) != cq.OPERATORS:
        raise LivenessError("liveness session needs the 7-operator roster")
    live = set(oids if live is None else live)
    if not live <= set(oids) or not live:
        raise LivenessError(f"bad live set {sorted(live)}")
    for name, rounds in (("report_rounds", report_rounds),
                         ("vote_rounds", vote_rounds)):
        if not isinstance(rounds, int) or isinstance(rounds, bool) \
                or rounds < 0:
            raise LivenessError(f"{name} must be an int >= 0")
    session = _Session(roster, feed, sequence, tier, _Cache(cache))
    nodes = {i: _Node(i, i in live, session) for i in oids}
    ledgers = ledgers if ledgers is not None else {}
    for i in oids:
        ledgers.setdefault(i, cq.VoteOnceLedger())
        if i in live and i in prices:
            # A report is signed once; a caller running many fault
            # patterns over one round may hand the signed reports
            # in instead of re-signing identical bytes.
            nodes[i].add_report((signed_reports or {}).get(i) or
                cq.sign_report(roster, secrets[i], feed, sequence,
                               tier, i, prices[i]))
    for node_id, reports in (seeded_reports or {}).items():
        for r in reports:
            nodes[node_id].add_report(r)

    net = carrier.EmulatedCarrier(
        nodes, delays=delays, default_delay=default_delay,
        drop_links=drop_links, duplicate_links=duplicate_links)
    if partition is not None:
        net.partition(partition, until=partition_until)

    def flood(kind, rounds, on_phase=None):
        for r in range(rounds):
            net.run_phase(
                f"{kind}-{r + 1}", phase_seconds,
                {i: (lambda n=nodes[i]: n.envelope(kind))
                 for i in sorted(live)})
            if on_phase is not None:
                on_phase(r + 1, net.now)

    flood("reports", report_rounds)
    for node_id, reports in (pre_vote_reports or {}).items():
        for r in reports:
            nodes[node_id].add_report(r)

    votes, abstentions, views, excluded = {}, {}, {}, {}
    for i in oids:
        usable, equivocated = nodes[i].view()
        views[i] = sorted(usable)
        excluded[i] = equivocated
        if i not in live:
            abstentions[i] = "down"
            continue
        if i in silent_voters:
            abstentions[i] = "silent"
            continue
        qc, _ = nodes[i].candidate()
        if qc is None:
            abstentions[i] = (
                f"only {len(usable)} usable reports, "
                f"need {cq.THRESHOLDS[tier]}")
            continue
        try:
            vote = ledgers[i].vote(roster, secrets[i], i, qc)
        except cq.ConsensusError as exc:
            abstentions[i] = f"vote-once: {exc}"
            continue
        votes[i] = vote["digest"]
        nodes[i].add_ballot({"qc": qc, "vote": vote})

    for node_id, ballots in (seeded_ballots or {}).items():
        for b in ballots:   # e.g. a forged ballot, judged on arrival
            nodes[node_id].add_ballot(b)

    first = {"at": None, "vote_round": None, "operators": []}

    def check(round_no, now):
        if first["at"] is not None:
            return
        done = [i for i in sorted(live)
                if nodes[i].finalized() is not None]
        if done:
            first.update(at=now, vote_round=round_no,
                         operators=done)

    check(0, net.now)
    flood("votes", vote_rounds, on_phase=check)

    finalized = {i: (nodes[i].finalized() if i in live else None)
                 for i in oids}
    digests = sorted({r["qc"]["digest"]
                      for r in finalized.values() if r})
    if len(digests) > 1:   # unreachable with honest vote-once;
        raise LivenessError(   # loud, never a silent wrong price
            f"two finalized digests for one round: {digests}")
    return {
        "feed": feed, "sequence": sequence, "tier": tier,
        "threshold": cq.THRESHOLDS[tier],
        "finalized": finalized,
        "finalized_by": sorted(i for i, r in finalized.items() if r),
        "digest": digests[0] if digests else None,
        "price_cents": (next(r["qc"]["price_cents"]
                             for r in finalized.values() if r)
                        if digests else None),
        "votes": votes, "abstentions": abstentions,
        "views": views, "equivocators_excluded": excluded,
        "rejected": {i: nodes[i].rejected for i in oids},
        "first_finalized_at": first["at"],
        "first_finalized_vote_round": first["vote_round"],
        "first_finalized_by": first["operators"],
        "virtual_seconds": net.now,
        "phases": net.phases, "carrier_log": net.log,
        "liveness_counters": net.liveness(),
        "pending": net.pending, "ledgers": ledgers,
    }
