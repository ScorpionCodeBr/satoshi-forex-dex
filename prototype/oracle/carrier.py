# Emulated carrier with phase timing and liveness for the Phase 2
# threshold oracle.
#
# transport.py is the envelope layer and deliberately leaves the
# carrier unspecified; tier_operator.py produces envelopes and
# hands them to the caller. Until now the only "carrier" was test
# harness code delivering instantly, in order, exactly once -- the
# one network behaviour production will never have. This module is
# the carrier as emulated code (the project's only-us-and-code
# rule: a real network of seven independent operators is a
# post-v1.0 deployment limit, never a v1.0 gate):
#
# - A deterministic virtual clock. Time only moves when the driver
#   advances it, and only forward, so a phase deadline means the
#   same thing on every run and every machine.
# - Phase windows: `begin_phase(name, duration)` opens a window
#   with a deadline; `end_phase()` advances the clock to the
#   deadline, delivering everything due by then, and reports who
#   submitted, who stayed silent, what was dropped, and what is
#   still in flight past the deadline. The protocol's own phase
#   closes (close_commitment_phase and friends) are the driver's
#   next call: a delivery that arrives after its window is logged
#   late and lands on an operator that has already closed the
#   phase, which is exactly the deadline semantics dkg_transport
#   assumes (absence at the deadline disqualifies in that view;
#   a late message does not resurrect anyone).
# - Fault injection, all deterministic: per-link delay (a dict or
#   a callable), dropped links, duplicated deliveries, and
#   partitions (held until a heal time, or until heal() is
#   called). Reordering falls out of unequal delays. The carrier
#   cannot forge, retarget or alter an envelope -- it routes the
#   signed bytes transport.py produced, deep-copied per recipient
#   so one operator mutating its copy cannot affect another's.
# - Liveness bookkeeping: per operator, submissions, deliveries,
#   refusals, and last-seen times, plus a per-phase silent list.
#   Silence is reported, never interpreted: a silent operator may
#   be down, partitioned, or Byzantine, and FROST is not robust
#   against non-cooperation -- the threshold either still signs
#   or the ceremony aborts identifiably, and this report is the
#   evidence either way.
# - A refused delivery (the recipient raised: replay, finalized
#   DKG, dead session) is logged with the error and delivery
#   continues; one operator's refusal never blocks the others.
#
# Honest limits: this is an emulation in one process, not a
# network -- no sockets, no TLS/Noise, no real clock skew between
# operators (one virtual clock is shared, where production
# operators would each enforce deadlines on their own clock and
# disagree at the margins), no bandwidth or message-size limits,
# and fault parameters are chosen by the test, not measured from
# a real deployment. A production carrier substitutes sockets and
# an audited secure channel under the same envelope binding and
# phase-deadline contract. The stress tier remains a booking
# rule, not an L1 lock; the carrier does not change that.
#
# Test only. No mainnet keys, no real funds, no real value.

import copy
import heapq
import math

from . import transport


class CarrierError(Exception):
    pass


def _is_number(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))


class EmulatedCarrier:
    """Route signed envelopes between operators on a virtual clock.

    operators: {operator_id: object with receive(env) -> dict}
    delays: {(sender, recipient): seconds} or
        callable(sender, recipient, env) -> seconds
    drop_links / duplicate_links: iterables of (sender, recipient)
    """

    def __init__(self, operators, *, delays=None, default_delay=0,
                 drop_links=(), duplicate_links=()):
        if not operators:
            raise CarrierError("carrier needs at least one operator")
        for oid, op in operators.items():
            if not isinstance(oid, int) or isinstance(oid, bool) \
                    or oid <= 0:
                raise CarrierError(f"bad operator id {oid!r}")
            if not callable(getattr(op, "receive", None)):
                raise CarrierError(
                    f"operator {oid} has no receive()")
        if not _is_number(default_delay) or default_delay < 0:
            raise CarrierError("default_delay must be >= 0")
        self._operators = dict(operators)
        self._delays = delays
        self._default_delay = default_delay
        self._drop = {tuple(link) for link in drop_links}
        self._duplicate = {tuple(link) for link in duplicate_links}
        for link in self._drop | self._duplicate:
            if len(link) != 2 or link[0] not in operators \
                    or link[1] not in operators \
                    or link[0] == link[1]:
                raise CarrierError(f"bad link {link!r}")
        self._now = 0
        self._queue = []          # heap of (at, counter, delivery)
        self._counter = 0
        self._held = []           # partition-held deliveries
        self._partition = None    # (groups, until or None)
        self._phase = None        # open phase record
        self.phases = []          # closed phase reports
        self.log = []             # every delivery outcome
        self._liveness = {
            oid: {"submitted": 0, "delivered": 0, "refused": 0,
                  "dropped_to": 0, "last_submitted_at": None,
                  "last_delivered_at": None}
            for oid in operators}

    @property
    def now(self):
        return self._now

    @property
    def pending(self):
        """Deliveries scheduled or held, not yet delivered."""
        return len(self._queue) + len(self._held)

    # -- faults ---------------------------------------------------

    def partition(self, groups, *, until=None):
        """Split operators into groups; cross-group deliveries are
        held until `until` (virtual time) or heal(). Every operator
        must be in exactly one group."""
        flat = [oid for group in groups for oid in group]
        if sorted(flat) != sorted(self._operators) \
                or len(groups) < 2 or any(not g for g in groups):
            raise CarrierError(
                "partition groups must cover every operator "
                "exactly once, in at least two non-empty groups")
        if until is not None and (not _is_number(until)
                                  or until < self._now):
            raise CarrierError("partition until must be >= now")
        if self._partition is not None:
            raise CarrierError("a partition is already active")
        self._partition = ([set(g) for g in groups], until)

    def heal(self):
        """End the partition now; held deliveries are rescheduled
        from the current time with their link delay."""
        if self._partition is None:
            raise CarrierError("no partition to heal")
        self._partition = None
        held, self._held = self._held, []
        for delivery in held:
            delivery["at"] = self._now + delivery["delay"]
            self._enqueue(delivery)

    def _partitioned(self, sender, recipient):
        if self._partition is None:
            return False
        groups, until = self._partition
        if until is not None and self._now >= until:
            return False
        return not any(sender in g and recipient in g
                       for g in groups)

    def _delay(self, sender, recipient, env):
        if callable(self._delays):
            delay = self._delays(sender, recipient, env)
        elif self._delays:
            delay = self._delays.get((sender, recipient),
                                     self._default_delay)
        else:
            delay = self._default_delay
        if not _is_number(delay) or delay < 0:
            raise CarrierError(
                f"bad delay {delay!r} for link "
                f"{sender}->{recipient}")
        return delay

    # -- submission and delivery ----------------------------------

    def submit(self, env):
        """Route one signed envelope. Broadcast goes to every
        operator except the sender; a directed envelope to its one
        recipient. Returns a receipt naming each delivery's fate:
        scheduled (and when), dropped, or held by a partition."""
        if not isinstance(env, dict):
            raise CarrierError("envelope is not a dict")
        sender, recipient = env.get("sender"), env.get("recipient")
        if sender not in self._operators:
            raise CarrierError(f"unknown sender {sender!r}")
        if recipient == transport.BROADCAST:
            recipients = [oid for oid in sorted(self._operators)
                          if oid != sender]
        elif recipient in self._operators and recipient != sender:
            recipients = [recipient]
        else:
            raise CarrierError(f"bad recipient {recipient!r}")
        live = self._liveness[sender]
        live["submitted"] += 1
        live["last_submitted_at"] = self._now
        if self._phase is not None:
            self._phase["submitted_by"].add(sender)
            self._phase["submissions"] += 1
        receipt = {"sender": sender, "kind": env.get("kind"),
                   "at": self._now, "deliveries": []}
        for target in recipients:
            delay = self._delay(sender, target, env)
            base = {"sender": sender, "recipient": target,
                    "kind": env.get("kind"), "delay": delay,
                    "phase": (self._phase["name"]
                              if self._phase else None),
                    "deadline": (self._phase["deadline"]
                                 if self._phase else None),
                    "env": copy.deepcopy(env)}
            if (sender, target) in self._drop:
                self._liveness[target]["dropped_to"] += 1
                if self._phase is not None:
                    self._phase["dropped"].append(
                        (sender, target, env.get("kind")))
                receipt["deliveries"].append(
                    {"recipient": target, "fate": "dropped"})
                continue
            copies = 2 if (sender, target) in self._duplicate else 1
            for _ in range(copies):
                delivery = dict(base)
                if self._partitioned(sender, target):
                    _, until = self._partition
                    if until is None:
                        self._held.append(delivery)
                        receipt["deliveries"].append(
                            {"recipient": target, "fate": "held"})
                        continue
                    delivery["at"] = max(self._now + delay, until)
                else:
                    delivery["at"] = self._now + delay
                self._enqueue(delivery)
                receipt["deliveries"].append(
                    {"recipient": target, "fate": "scheduled",
                     "at": delivery["at"]})
        return receipt

    def _enqueue(self, delivery):
        self._counter += 1
        heapq.heappush(self._queue,
                       (delivery["at"], self._counter, delivery))

    def advance(self, *, to=None, seconds=None):
        """Move the virtual clock forward, delivering everything
        due. Exactly one of `to` / `seconds`. Returns the delivery
        log entries made during this advance."""
        if (to is None) == (seconds is None):
            raise CarrierError("advance needs exactly one of "
                               "to=/seconds=")
        target = to if to is not None else self._now + seconds
        if not _is_number(target) or target < self._now:
            raise CarrierError(
                "the virtual clock only moves forward")
        made = []
        while self._queue and self._queue[0][0] <= target:
            at, _, delivery = heapq.heappop(self._queue)
            self._now = at
            made.append(self._deliver(delivery))
        self._now = target
        # A timed partition heals itself once the clock passes it.
        if self._partition is not None \
                and self._partition[1] is not None \
                and self._now >= self._partition[1]:
            self._partition = None
        return made

    def run_until_idle(self):
        """Deliver everything scheduled (held partition deliveries
        stay held). Returns the delivery log entries made."""
        if not self._queue:
            return []
        return self.advance(
            to=max(item[0] for item in self._queue))

    def _deliver(self, delivery):
        recipient = delivery["recipient"]
        entry = {"at": delivery["at"], "sender": delivery["sender"],
                 "recipient": recipient, "kind": delivery["kind"],
                 "phase": delivery["phase"],
                 "late": (delivery["deadline"] is not None
                          and delivery["at"] > delivery["deadline"])}
        try:
            result = self._operators[recipient].receive(
                copy.deepcopy(delivery["env"]))
            entry["status"] = (result.get("status")
                               if isinstance(result, dict)
                               else "accepted")
            self._liveness[recipient]["delivered"] += 1
            self._liveness[recipient]["last_delivered_at"] = \
                delivery["at"]
        except Exception as exc:  # recipient refused; keep going
            entry["status"] = "refused"
            entry["error"] = f"{type(exc).__name__}: {exc}"
            self._liveness[recipient]["refused"] += 1
        self.log.append(entry)
        return entry

    # -- phase windows and liveness --------------------------------

    def begin_phase(self, name, duration):
        """Open a phase window [now, now+duration]. Returns the
        deadline. One phase at a time."""
        if self._phase is not None:
            raise CarrierError(
                f"phase {self._phase['name']!r} is still open")
        if not isinstance(name, str) or not name:
            raise CarrierError("phase needs a name")
        if not _is_number(duration) or duration <= 0:
            raise CarrierError("phase duration must be > 0")
        self._phase = {"name": name, "started_at": self._now,
                       "deadline": self._now + duration,
                       "submitted_by": set(), "submissions": 0,
                       "dropped": []}
        return self._phase["deadline"]

    def end_phase(self):
        """Advance to the deadline and close the window. The
        report names silent operators (no submission in the
        window), dropped deliveries, and deliveries still in
        flight past the deadline (they will land late, on closed
        phases, if the clock advances further)."""
        if self._phase is None:
            raise CarrierError("no phase is open")
        phase, self._phase = self._phase, None
        made = self.advance(to=phase["deadline"])
        late_pending = [
            {"sender": d["sender"], "recipient": d["recipient"],
             "kind": d["kind"], "at": d["at"]}
            for _, _, d in sorted(self._queue)
            if d["phase"] == phase["name"]]
        late_pending += [
            {"sender": d["sender"], "recipient": d["recipient"],
             "kind": d["kind"], "at": None}
            for d in self._held if d["phase"] == phase["name"]]
        report = {
            "name": phase["name"],
            "started_at": phase["started_at"],
            "deadline": phase["deadline"],
            "submitted_by": sorted(phase["submitted_by"]),
            "silent": sorted(set(self._operators)
                             - phase["submitted_by"]),
            "submissions": phase["submissions"],
            "delivered": len(made),
            "refused": sum(1 for e in made
                           if e["status"] == "refused"),
            "dropped": list(phase["dropped"]),
            "late_pending": late_pending,
        }
        self.phases.append(report)
        return report

    def run_phase(self, name, duration, produce, close=None):
        """One full phase: every operator in `produce` is called
        (returning an envelope, a list of envelopes, or None),
        everything submitted is routed, the clock advances to the
        deadline, then each `close` callable runs -- the protocol
        phase close, after the deadline, as production operators
        would. Returns the phase report."""
        self.begin_phase(name, duration)
        try:
            for oid in sorted(produce):
                produced = produce[oid]()
                if produced is None:
                    continue
                envs = produced if isinstance(produced, list) \
                    else [produced]
                for env in envs:
                    if env is not None:
                        self.submit(env)
        except BaseException:
            self._phase = None
            raise
        report = self.end_phase()
        if close:
            for oid in sorted(close):
                close[oid]()
        return report

    def liveness(self):
        """Per-operator counters and last-seen virtual times.
        Silence is evidence, not a verdict: see the module header."""
        return {oid: dict(stats)
                for oid, stats in sorted(self._liveness.items())}
