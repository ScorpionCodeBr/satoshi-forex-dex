# Per-operator transport of the cohort event (slice A15
# sub-item 4; DECISIONS.md sections 31 and 33).
#
# No new transport is invented here. Section 31 decided the
# oracle transport -- leaderless signed-evidence flood, no
# leader, no board in the critical path, six phases because any
# reachable pair of seven operators has a simple path of at most
# six links, equivocation excluded with the signed pair as
# evidence and never obeyed, forged material rejected on
# arrival -- and liveness.py built it for price reports and
# ballots over carrier.EmulatedCarrier. This module runs the
# same mechanism over the cohort material: announcement phases
# in which every live operator broadcasts every valid signed
# tier announcement it knows, then reveal phases broadcasting
# every valid reveal it knows. The envelope is unsigned routing,
# exactly as in liveness.py: only FROST-signed announcements and
# secrets that complete a pinned adaptor point move, every item
# is verified on arrival before it is relayed, so anyone may
# relay and the sender field is not authority.
#
# Session binding and the adversarial rules, all fail-closed:
# - One session is one (currency, maturity) cohort under pinned
#   tier keys. An old cohort's announcement or reveal, another
#   currency, an announcement signed under unpinned keys, or
#   one carrying a vault id (exact writer fields) is rejected
#   on arrival and never relayed -- replay is a rejected count,
#   not a state change.
# - Announcement equivocation: two distinct valid signed
#   announcements for one tier of the one cohort exclude that
#   tier, with both kept as evidence. A reveal needs both tiers
#   un-equivocated, because cohort_set_id is a statement about
#   the pair; half a cohort settles nothing here.
# - Reveal equivocation: two distinct buckets whose secrets
#   both verify under one tier announcement exclude that tier's
#   reveal, both kept as evidence. Cryptographically that means
#   a threshold revealed twice under one nonce (the tier key is
#   recoverable from the pair); the transport's job is to make
#   the evidence reach everyone and obey neither. Honest bound:
#   a reveal is a bearer secret, so a CET already completed and
#   broadcast on chain cannot be un-spent by any transport
#   verdict -- this session decides what operators relay and
#   accept, not what the chain already accepted.
# - A false bucket (secret completing nothing, or another
#   bucket's secret relabelled) is rejected on arrival, so one
#   malicious operator cannot poison the flood; duplicates are
#   one item by canonical bytes; a down, silent, delayed or
#   partitioned operator blocks nobody the carrier can still
#   reach, and the carrier's per-phase silence/drop reports are
#   preserved, so absence stays evidence.
#
# Emulation, labelled: one process, one virtual clock,
# caller-chosen faults, as carrier.py and liveness.py state.
# Signature verification is a pure function of (pinned keys,
# bytes), so one cache serves the session, the liveness.py
# precedent; every distinct item is still verified by
# threshold_cohort itself the first time it is seen. Clock skew,
# real sockets, peer discovery and spam limits stay deployment
# limits. Privacy precisely: nothing on this wire names a vault,
# entry, notional or party; chain amounts and timing stay
# public. Non-singling-out by the oracle, not anonymity.
#
# Test only. No mainnet keys, no real funds, no live oracle.

import copy
import json

from . import carrier, threshold_cohort as tc, transport
from .liveness import PHASE_SECONDS, REPORT_FLOOD_ROUNDS

OPERATORS = 7
ANNOUNCEMENT_FLOOD_ROUNDS = REPORT_FLOOD_ROUNDS  # n-1 links
REVEAL_FLOOD_ROUNDS = REPORT_FLOOD_ROUNDS


class CohortTransportError(Exception):
    pass


def _key(obj):
    try:
        return json.dumps(obj, sort_keys=True,
                          separators=(",", ":")).encode()
    except (TypeError, ValueError):
        return repr(obj).encode()   # unserializable wire junk


class _Cache:
    """Pure-function memoisation of threshold_cohort verdicts."""

    def __init__(self):
        self.store = {}

    def announcement(self, signed, tier_pubkeys):
        k = ("ann", _key(tier_pubkeys),
             _key(signed) if isinstance(signed, dict) else repr(signed))
        if k not in self.store:
            failures = tc.verify_signed_announcement(signed)
            ann = signed.get("announcement") \
                if isinstance(signed, dict) else None
            if not failures and isinstance(ann, dict) \
                    and ann.get("oracle_pubkey") \
                    != tier_pubkeys.get(ann.get("tier")):
                failures = ["oracle_pubkey is not the pinned tier key"]
            self.store[k] = None if failures else copy.deepcopy(signed)
        return copy.deepcopy(self.store[k])

    def reveal_ok(self, reveal, announcements):
        k = ("reveal", tc.cohort_set_id(announcements),
             _key(reveal) if isinstance(reveal, dict) else repr(reveal))
        if k not in self.store:
            self.store[k] = not tc.verify_cohort_reveal(
                copy.deepcopy(reveal), copy.deepcopy(announcements))
        return self.store[k]


class _Node:
    """One operator's cohort view: verified signed material only,
    plus the equivocation evidence it has seen."""

    def __init__(self, oid, live, session):
        self.oid, self.live, self.s = oid, live, session
        self.announcements = {}   # tier -> {canon key: signed}
        self.reveals = {}         # tier -> {bucket: reveal}
        self.rejected = 0

    def add_announcement(self, signed):
        verified = self.s.cache.announcement(signed,
                                             self.s.tier_pubkeys)
        if verified is None:
            self.rejected += 1
            return False
        ann = verified["announcement"]
        if (ann["currency"], ann["maturity"]) \
                != (self.s.currency, self.s.maturity):
            self.rejected += 1   # replay of another cohort
            return False
        # One announcement, however many FROST signatures over it
        # arrive: the announcement bytes are the identity.
        self.announcements.setdefault(ann["tier"], {})[
            _key(ann)] = verified
        return True

    def usable_announcements(self):
        """{tier: announcement} iff both tiers present and
        neither equivocated, else None."""
        if any(len(self.announcements.get(t, {})) != 1
               for t in ("normal", "stress")):
            return None
        anns = {t: next(iter(self.announcements[t].values()))
                ["announcement"] for t in ("normal", "stress")}
        return None if tc.verify_cohort_set(anns) else anns

    def add_reveal(self, reveal):
        anns = self.usable_announcements()
        if anns is None or not isinstance(reveal, dict) \
                or not self.s.cache.reveal_ok(reveal, anns):
            self.rejected += 1
            return False
        self.reveals.setdefault(reveal["tier"], {})[
            reveal["bucket"]] = copy.deepcopy(reveal)
        return True

    def receive(self, env):
        if not self.live:
            raise CohortTransportError(f"operator {self.oid} is down")
        for signed in env.get("announcements", []):
            self.add_announcement(signed)
        for reveal in env.get("reveals", []):
            self.add_reveal(reveal)
        return {"status": "accepted", "kind": env.get("kind"),
                "sender": env.get("sender")}

    def envelope(self, kind):
        announcements = [copy.deepcopy(signed)
                         for tier in sorted(self.announcements)
                         for _, signed in sorted(
                             self.announcements[tier].items())]
        reveals = [copy.deepcopy(self.reveals[tier][bucket])
                   for tier in sorted(self.reveals)
                   for bucket in sorted(self.reveals[tier])]
        return {"sender": self.oid,
                "recipient": transport.BROADCAST, "kind": kind,
                "announcements": announcements, "reveals": reveals}

    def view(self):
        anns = self.usable_announcements()
        accepted, equivocated = {}, {}
        for tier in ("normal", "stress"):
            seen = self.announcements.get(tier, {})
            if len(seen) > 1:
                equivocated[tier] = {
                    "announcements": sorted(
                        s["announcement"]["nonce_pubkey"]
                        for s in seen.values())}
            buckets = self.reveals.get(tier, {})
            if len(buckets) > 1:
                equivocated.setdefault(tier, {})["buckets"] = \
                    sorted(buckets)
            elif buckets and anns is not None:
                accepted[tier] = copy.deepcopy(
                    next(iter(buckets.values())))
        return {"cohort_set_id": tc.cohort_set_id(anns)
                if anns else None,
                "announcements": anns,
                "accepted_reveals": accepted,
                "equivocation_evidence": equivocated,
                "rejected": self.rejected}


class _Session:
    def __init__(self, currency, maturity, tier_pubkeys):
        self.currency, self.maturity = currency, maturity
        self.tier_pubkeys = tier_pubkeys
        self.cache = _Cache()


def run_cohort_session(currency, maturity, tier_pubkeys, *,
                       seeded_announcements=None, seeded_reveals=None,
                       live=None, drop_links=(), delays=None,
                       default_delay=0, duplicate_links=(),
                       partition=None, partition_until=None,
                       phase_seconds=PHASE_SECONDS,
                       announcement_rounds=ANNOUNCEMENT_FLOOD_ROUNDS,
                       reveal_rounds=REVEAL_FLOOD_ROUNDS):
    """Flood one cohort's announcements, then its reveals.

    seeded_announcements / seeded_reveals: {operator_id: [items]}
    placed in a node's hands before the announcement phases /
    after them, before the reveal phases -- how a tier's signed
    material, a malicious injection, a replay and an equivocation
    are modelled, with real signatures and secrets the caller
    made. Every seeded item is judged on arrival like wire
    material; seeding grants no trust. Faults go to the emulated
    carrier unchanged.

    The result names, per operator, the cohort set it can prove,
    the reveal it accepts per tier (or none), the equivocation
    evidence it holds, and its rejected count; plus the carrier
    phase reports. Nothing declares a settlement the secrets do
    not show."""
    if not isinstance(tier_pubkeys, dict) \
            or set(tier_pubkeys) != {"normal", "stress"}:
        raise CohortTransportError(
            "pinned tier pubkeys must carry exactly normal and "
            "stress; an unpinned flood relays anyone's cohort")
    oids = list(range(1, OPERATORS + 1))
    live = set(oids if live is None else live)
    if not live <= set(oids) or not live:
        raise CohortTransportError(f"bad live set {sorted(live)}")
    session = _Session(currency, maturity, tier_pubkeys)
    nodes = {i: _Node(i, i in live, session) for i in oids}
    for node_id, items in (seeded_announcements or {}).items():
        for signed in items:
            nodes[node_id].add_announcement(signed)
    net = carrier.EmulatedCarrier(
        nodes, delays=delays, default_delay=default_delay,
        drop_links=drop_links, duplicate_links=duplicate_links)
    if partition is not None:
        net.partition(partition, until=partition_until)

    def flood(kind, rounds):
        for r in range(rounds):
            net.run_phase(
                f"{kind}-{r + 1}", phase_seconds,
                {i: (lambda n=nodes[i]: n.envelope(kind))
                 for i in sorted(live)})

    flood("cohort-announcements", announcement_rounds)
    for node_id, items in (seeded_reveals or {}).items():
        for reveal in items:
            nodes[node_id].add_reveal(reveal)
    flood("cohort-reveals", reveal_rounds)

    views = {i: (nodes[i].view() if i in live else None)
             for i in oids}
    set_ids = sorted({v["cohort_set_id"] for v in views.values()
                      if v and v["cohort_set_id"]})
    return {"currency": currency, "maturity": maturity,
            "event_id": tc.cohort_event_id(currency, maturity),
            "views": views,
            # Two live views proving two sets is a partition
            # keeping equivocation apart, reported as such --
            # never silently merged into one cohort.
            "cohort_set_ids_seen": set_ids,
            "virtual_seconds": net.now, "phases": net.phases,
            "carrier_log": net.log,
            "liveness_counters": net.liveness(),
            "pending": net.pending}
