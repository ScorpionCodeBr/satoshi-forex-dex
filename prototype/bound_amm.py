# SFD Phase 2 bound AMM: pool rate from booked attestation rounds.
#
# Why this module exists. amm.HybridAmm is the emulated hybrid
# pool (whitepaper section 4.5), but its oracle rate -- the CL
# range centre and the stableswap peg scaling -- was
# caller-supplied at genesis and at every recentre(). A centre
# the caller can simply assert is not the section 4.5 design:
# the centre is the oracle rate, and in this system an oracle
# rate exists only as a signed attestation round judged by
# attestation_v2 and booked in booking.BookingLedger (the
# discipline engine.py already applies to mint/redeem/roll).
# This wrapper is that binding. It owns one BookingLedger plus
# one HybridAmm, and the pool's genesis rate and every
# re-centring rate come from a round booked for purpose
# "amm_rate" and from nothing else: no caller-supplied rate
# exists anywhere in this layer. HybridAmm stays the low-level
# pool; using it directly remains unbound, which its header
# states.
#
# The rate, exactly. A v2 round attests two settlement prices:
# btc_usd_twap_cents (the BTC/USD TWAP) and
# btc_eur_derived_cents (the derived BTC/EUR cross, recomputed
# from the legs by the validator). For pair base EUR / quote
# USD the rate is the exact rational
# btc_usd_twap_cents / btc_eur_derived_cents quote cents per
# base cent; the inverse pair swaps numerator and denominator.
# The cents ratio is used rather than the round's
# eur_usd_micro because the two cent prices are the prices
# vaults actually settle at (engine.py prices USD vaults on
# the first and EUR vaults on the second), so the AMM centre
# is consistent with CET settlement by construction, and the
# ratio is exact -- eur_usd_micro is a rounded median in
# millionths whose only role in the round is deriving the EUR
# leg, which the validator already re-derives. The one
# rounding left is the derived leg's own rounding to whole
# cents, already inside the signed round.
#
# Only EUR/USD and USD/EUR pools exist here. Those are the
# only currencies a v2 round prices; any other pair refuses at
# construction rather than inventing a feed (project width is
# frozen -- no new currencies). Reserves, the stableswap
# amplification A and the CL range in bps remain required
# parameters with no defaults, exactly as in amm.py: the
# shoot-out values are not adopted, and binding the rate does
# not adopt them either.
#
# Booking discipline, mirroring engine.py:
# - Construction pins the pool's oracle set in the ledger. The
#   pin is vault-shaped (vault_id + currency); the pool pins
#   under that shape -- pool id as vault_id, "SATEUR/SATUSD"
#   style pair label as currency -- rather than forking the
#   ledger's stored format (booking.py header records this).
# - open() books the genesis round; recentre() books each
#   re-centring round. The transition applies if and only if
#   the booking booked. A rejected attempt -- normal tier
#   during a breaker (amm_rate requires the stress 6-of-7 tier
#   there, like settlement/roll_check), a replayed round, a
#   stale round, a wrong oracle_set_id, a bad signature --
#   leaves the pool completely unchanged and stays recorded in
#   the booking ledger as evidence. amm_rate is not single-use
#   (a pool re-centres many times), but a round still books
#   once ledger-wide, so no round centres the pool twice.
# - Pre-checks run BEFORE booking so a round is never burned
#   by an attempt this layer cannot apply: opening an open
#   pool, re-centring/swapping an unopened one, genesis terms
#   the pool constructor refuses, or a re-centring the pool is
#   too small to apply raise BoundAmmError and book nothing.
#   Everything the booking rule itself judges is left to the
#   booking, so those refusals ARE recorded.
# - Swaps delegate to the pool unchanged (atomic refusal is
#   still the mint/redeem backstop handoff). The backstop is
#   wired in router.py, not in this layer.
#
# The journal is self-contained evidence like engine.py's:
# genesis and each recentre store the booking seq and round
# hash they consumed plus every pool amount, swaps store every
# amount, and from_dict re-judges the booking ledger (its own
# loader re-runs every booking evaluation), replays this
# journal recomputing the rate from each consumed round and
# every amount from the pool, requires every booked amm_rate
# entry to be consumed exactly once (genesis or recentre), and
# requires the stored pool state to equal the replayed pool --
# a forged rate or amount fails to load even with every hash
# chain recomputed, and a booking made by bypassing this layer
# does not load.
#
# Honest limits. Emulation in one process: balances are ledger
# numbers, there is no rollup, no token and no real funds.
# Booking is keeper policy, not an L1 lock (the attestation_v2
# / booking.py limit: five colluding oracles can still spend
# the normal CET grid during a breaker; nothing here makes a
# normal-tier round unspendable on L1, it only refuses to
# centre this pool on one). One keeper, no consensus or
# persistence discipline (to_dict/from_dict is the
# serialization boundary). The mint/redeem backstop is not
# wired in this layer: a swap the pools cannot fill refuses
# here, and router.py takes that handoff.
# Whether swaps pause during a breaker is undecided -- the
# whitepaper pauses minting and raises the settlement tier,
# and says nothing about AMM swaps -- so no pause is invented
# here; swaps continue at the last booked centre, which is
# recorded as an open question, not a decision. The fee
# recipient split, A/range values and the recentre
# fees-exceed-cost guard remain open exactly as amm.py
# states; none is decided here. LP shares exist in amm.py
# but this layer does not expose deposit/withdraw, so a
# bound pool's genesis shares stay locked. Signet/test design
# only: no mainnet, no token, no real funds.

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import amm  # noqa: E402
import booking  # noqa: E402

BOUND_AMM_VERSION = 1
BOUND_AMM_KIND = "sfd_bound_amm"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-bound-amm-v1\n"

# The only pairs a v2 round prices (see header). Width frozen:
# no other currency pair is invented here.
SUPPORTED_PAIRS = (("EUR", "USD"), ("USD", "EUR"))

_GENESIS_FIELDS = {"seq", "prev_hash", "kind", "pool_id",
                   "base_currency", "quote_currency",
                   "booking_pin_seq", "booking_seq", "round_hash",
                   "oracle_rate_num", "oracle_rate_den",
                   "cl_base_cents", "cl_quote_cents",
                   "cl_range_bps", "ss_base_cents",
                   "ss_quote_cents", "ss_amplification",
                   "pool_journal_seq", "entry_hash"}
_RECENTRE_FIELDS = {"seq", "prev_hash", "kind", "booking_seq",
                    "round_hash", "old_rate_num", "old_rate_den",
                    "new_rate_num", "new_rate_den",
                    "old_cl_base_cents", "old_cl_quote_cents",
                    "new_cl_base_cents", "new_cl_quote_cents",
                    "dust_fee_quote_cents", "fee_base_cents",
                    "fee_quote_cents", "pool_journal_seq",
                    "entry_hash"}
_SWAP_FIELDS = {"seq", "prev_hash", "kind", "direction",
                "amount_in_cents", "min_amount_out_cents",
                "cl_in_cents", "cl_out_cents", "ss_in_cents",
                "ss_out_cents", "gross_out_cents", "fee_cents",
                "net_out_cents", "cl_base_cents", "cl_quote_cents",
                "ss_base_cents", "ss_quote_cents", "fee_base_cents",
                "fee_quote_cents", "pool_journal_seq", "entry_hash"}
_FIELDS = {"genesis": _GENESIS_FIELDS, "recentre": _RECENTRE_FIELDS,
           "swap": _SWAP_FIELDS}


class BoundAmmError(Exception):
    """Caller error or unloadable bound-AMM state (never a
    booking verdict: a well-formed attempt the booking rule
    refuses is returned as a rejected BoundAmmResult, not
    raised)."""


@dataclass(frozen=True)
class BoundAmmResult:
    """Outcome of one attempted genesis/re-centring."""

    applied: bool
    failures: tuple
    booking_seq: int
    journal_seq: int | None   # None when nothing was applied
    entry: dict | None        # journal entry when applied


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _pair_label(base_currency, quote_currency):
    return f"SAT{base_currency}/SAT{quote_currency}"


def _rate_from_round(base_currency, quote_currency, rnd):
    """Exact rational rate from a round's settlement prices
    (header). Caller guarantees the fields are positive ints --
    a booked round always carries them; the pre-check path
    checks readability before calling this."""
    if (base_currency, quote_currency) == ("EUR", "USD"):
        return (rnd["btc_usd_twap_cents"],
                rnd["btc_eur_derived_cents"])
    return (rnd["btc_eur_derived_cents"],
            rnd["btc_usd_twap_cents"])


def _readable_rate(base_currency, quote_currency, rnd):
    """The rate if the presented round carries readable positive
    settlement prices, else None (a malformed round is left to
    the booking judge, which records the refusal)."""
    if not isinstance(rnd, dict):
        return None
    prices = (rnd.get("btc_usd_twap_cents"),
              rnd.get("btc_eur_derived_cents"))
    if not all(isinstance(p, int) and not isinstance(p, bool)
               and p > 0 for p in prices):
        return None
    return _rate_from_round(base_currency, quote_currency, rnd)


class BoundAmm:
    """Hybrid AMM pool whose rate only ever comes from booked
    amm_rate rounds (see header)."""

    def __init__(self, pool_id, base_currency, quote_currency, *,
                 oracle_set_id, tier_pubkeys):
        if (base_currency, quote_currency) not in SUPPORTED_PAIRS:
            raise BoundAmmError(
                f"pair {base_currency!r}/{quote_currency!r} has no "
                "attested feed: a v2 round prices EUR and USD "
                "only, and no other currency is invented here")
        if not isinstance(pool_id, str) or not pool_id.strip():
            raise BoundAmmError("pool_id is not a non-empty string")
        self._pool_id = pool_id
        self._base_currency = base_currency
        self._quote_currency = quote_currency
        self._booking = booking.BookingLedger()
        self._journal = []
        self._pool = None
        try:
            self._pin_seq = self._booking.pin_vault(
                pool_id, _pair_label(base_currency, quote_currency),
                oracle_set_id, tier_pubkeys)
        except booking.BookingError as exc:
            raise BoundAmmError(str(exc)) from exc

    # -- accessors ---------------------------------------------------

    @property
    def pool_id(self):
        return self._pool_id

    @property
    def base_currency(self):
        return self._base_currency

    @property
    def quote_currency(self):
        return self._quote_currency

    @property
    def booking_ledger(self):
        return self._booking

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    @property
    def opened(self):
        return self._pool is not None

    def _require_pool(self, action):
        if self._pool is None:
            raise BoundAmmError(
                f"pool {self._pool_id!r} is not open; book a "
                f"genesis amm_rate round before {action}")
        return self._pool

    @property
    def oracle_rate(self):
        """(numerator, denominator) from the last booked round."""
        return self._require_pool("reading its rate").oracle_rate

    @property
    def cl_range_bps(self):
        return self._require_pool("reading its terms").cl_range_bps

    @property
    def ss_amplification(self):
        return self._require_pool("reading its terms").ss_amplification

    @property
    def cl_reserves(self):
        return self._require_pool("reading reserves").cl_reserves

    @property
    def ss_reserves(self):
        return self._require_pool("reading reserves").ss_reserves

    @property
    def fee_balances(self):
        return self._require_pool("reading fees").fee_balances

    # -- genesis / re-centring -----------------------------------------

    def open(self, rnd, *, stress_fired, breaker_active, now,
             cl_base_cents, cl_quote_cents, cl_range_bps,
             ss_base_cents, ss_quote_cents, ss_amplification):
        """Book the genesis amm_rate round; create the pool at
        the round's rate iff it books. Reserves, A and the CL
        range are required with no defaults (header). A rejected
        booking leaves the pool unopened and is recorded."""
        if self._pool is not None:
            raise BoundAmmError(
                f"pool {self._pool_id!r} is already open; refusing "
                "before booking so the round is not burned")
        terms = {"cl_base_cents": cl_base_cents,
                 "cl_quote_cents": cl_quote_cents,
                 "cl_range_bps": cl_range_bps,
                 "ss_base_cents": ss_base_cents,
                 "ss_quote_cents": ss_quote_cents,
                 "ss_amplification": ss_amplification}
        rate = _readable_rate(self._base_currency,
                              self._quote_currency, rnd)
        if rate is not None:
            # Pre-check the genesis terms at the presented rate
            # on a throwaway pool: terms the constructor refuses
            # must not burn the round's single booking.
            try:
                amm.HybridAmm(
                    self._base_currency, self._quote_currency,
                    oracle_rate_num=rate[0], oracle_rate_den=rate[1],
                    **terms)
            except amm.AmmError as exc:
                raise BoundAmmError(
                    f"genesis terms refused before booking: {exc}"
                ) from exc
        result = self._book(rnd, stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return BoundAmmResult(False, result.failures,
                                  result.seq, None, None)
        entry = self._apply_genesis(result.seq, result.round_hash,
                                    rnd, terms)
        return BoundAmmResult(True, (), result.seq, entry["seq"],
                              copy.deepcopy(entry))

    def recentre(self, rnd, *, stress_fired, breaker_active, now):
        """Book an amm_rate round; re-centre the pool on the
        round's rate iff it books. A rejected booking leaves
        the pool completely unchanged and is recorded."""
        pool = self._require_pool("re-centring it")
        rate = _readable_rate(self._base_currency,
                              self._quote_currency, rnd)
        if rate is not None:
            # Pre-check applicability on a copy, engine-style: a
            # re-centring the pool cannot apply (too small to
            # re-centre without rounding a side to zero) must not
            # burn the round.
            try:
                amm.HybridAmm.from_dict(pool.to_dict()).recentre(*rate)
            except amm.AmmError as exc:
                raise BoundAmmError(
                    f"re-centring refused before booking: {exc}"
                ) from exc
        result = self._book(rnd, stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return BoundAmmResult(False, result.failures,
                                  result.seq, None, None)
        entry = self._apply_recentre(result.seq, result.round_hash,
                                     rnd)
        return BoundAmmResult(True, (), result.seq, entry["seq"],
                              copy.deepcopy(entry))

    # -- swaps -----------------------------------------------------------

    def quote(self, direction, amount_in_cents, *,
              min_amount_out_cents=0):
        """Price a swap at the last booked centre, mutating
        nothing. Delegates to the pool unchanged."""
        return self._require_pool("quoting").quote(
            direction, amount_in_cents,
            min_amount_out_cents=min_amount_out_cents)

    def swap(self, direction, amount_in_cents, *,
             min_amount_out_cents=0):
        """Apply a swap atomically or refuse it whole, delegating
        to the pool unchanged. Returns the pool's SwapQuote with
        journal_seq/entry naming this layer's journal entry.
        Refusal is the mint/redeem backstop handoff; the
        backstop is not wired here (header)."""
        pool = self._require_pool("swapping")
        try:
            priced = pool.swap(
                direction, amount_in_cents,
                min_amount_out_cents=min_amount_out_cents)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc
        entry = self._append_swap(priced)
        return amm.SwapQuote(
            **{**priced.__dict__, "journal_seq": entry["seq"],
               "entry": copy.deepcopy(entry)})

    # -- application (shared by live path and replay) -------------------

    def _apply_genesis(self, booking_seq, round_hash, rnd, terms):
        rate = _rate_from_round(self._base_currency,
                                self._quote_currency, rnd)
        self._pool = amm.HybridAmm(
            self._base_currency, self._quote_currency,
            oracle_rate_num=rate[0], oracle_rate_den=rate[1],
            **terms)
        pool_entry = self._pool.journal[-1]
        return self._append({
            "kind": "genesis", "pool_id": self._pool_id,
            "base_currency": self._base_currency,
            "quote_currency": self._quote_currency,
            "booking_pin_seq": self._pin_seq,
            "booking_seq": booking_seq, "round_hash": round_hash,
            "oracle_rate_num": rate[0], "oracle_rate_den": rate[1],
            **terms, "pool_journal_seq": pool_entry["seq"]})

    def _apply_recentre(self, booking_seq, round_hash, rnd):
        rate = _rate_from_round(self._base_currency,
                                self._quote_currency, rnd)
        pool_entry = self._pool.recentre(*rate)
        body = {k: v for k, v in pool_entry.items()
                if k not in ("seq", "prev_hash", "entry_hash")}
        return self._append({
            **body, "booking_seq": booking_seq,
            "round_hash": round_hash,
            "pool_journal_seq": pool_entry["seq"]})

    def _append_swap(self, priced):
        pool_entry = priced.entry
        body = {k: v for k, v in pool_entry.items()
                if k not in ("seq", "prev_hash", "entry_hash")}
        return self._append({**body,
                             "pool_journal_seq": pool_entry["seq"]})

    def _book(self, rnd, *, stress_fired, breaker_active, now):
        try:
            return self._booking.book(
                rnd, vault_id=self._pool_id, purpose="amm_rate",
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
        except booking.BookingError as exc:
            raise BoundAmmError(str(exc)) from exc

    def _append(self, body):
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else GENESIS_PREV_HASH,
                 **body}
        entry["entry_hash"] = _entry_hash(entry)
        self._journal.append(entry)
        return entry

    # -- serialization ---------------------------------------------------

    def to_dict(self):
        return {"version": BOUND_AMM_VERSION, "kind": BOUND_AMM_KIND,
                "pool_id": self._pool_id,
                "base_currency": self._base_currency,
                "quote_currency": self._quote_currency,
                "booking": self._booking.to_dict(),
                "journal": copy.deepcopy(self._journal),
                "amm": self._pool.to_dict()
                if self._pool is not None else None}

    @classmethod
    def from_dict(cls, data):
        """Strict load: booking ledger re-judged by its own
        loader, journal replayed with the rate recomputed from
        each consumed round and every amount recomputed from the
        pool, every booked amm_rate entry consumed exactly once,
        and the stored pool state equal to the replayed pool.
        Anything a live bound pool could not have produced
        raises BoundAmmError."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "pool_id", "base_currency",
                "quote_currency", "booking", "journal", "amm"}:
            raise BoundAmmError(
                "bound AMM state is not the exact writer shape")
        if data["version"] != BOUND_AMM_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != BOUND_AMM_KIND:
            raise BoundAmmError("bound AMM version/kind mismatch")
        if (data["base_currency"], data["quote_currency"]) \
                not in SUPPORTED_PAIRS:
            raise BoundAmmError("stored pair has no attested feed")
        if not isinstance(data["pool_id"], str) \
                or not data["pool_id"].strip():
            raise BoundAmmError("stored pool_id is malformed")
        if not isinstance(data["journal"], list):
            raise BoundAmmError("bound AMM journal is not a list")
        bound = cls.__new__(cls)
        bound._pool_id = data["pool_id"]
        bound._base_currency = data["base_currency"]
        bound._quote_currency = data["quote_currency"]
        bound._journal = []
        bound._pool = None
        try:
            bound._booking = booking.BookingLedger.from_dict(
                data["booking"])
        except booking.BookingError as exc:
            raise BoundAmmError(
                f"booking ledger does not load: {exc}") from exc
        bound._pin_seq = bound._check_ledger_shape()
        booked = {e["seq"]: e for e in bound._booking.entries
                  if e["kind"] == "booking"
                  and e["outcome"] == "booked"}
        consumed = set()
        for raw in data["journal"]:
            bound._load_entry(raw, booked, consumed)
        if consumed != set(booked):
            raise BoundAmmError(
                "booked amm_rate entries not consumed by the "
                f"journal (seqs {sorted(set(booked) - consumed)}): "
                "a booking made by bypassing the bound AMM does "
                "not load")
        replayed = bound._pool.to_dict() \
            if bound._pool is not None else None
        if data["amm"] != replayed:
            raise BoundAmmError(
                "stored pool state does not equal the pool "
                "replayed from the journal: the label was forged "
                "or tampered with")
        return bound

    def _check_ledger_shape(self):
        """The ledger a live BoundAmm owns holds exactly its own
        pin and only amm_rate bookings against it; anything else
        was booked by bypassing this layer. Returns pin seq."""
        pins = [e for e in self._booking.entries
                if e["kind"] == "pin"]
        if len(pins) != 1 \
                or pins[0]["vault_id"] != self._pool_id \
                or pins[0]["currency"] != _pair_label(
                    self._base_currency, self._quote_currency):
            raise BoundAmmError(
                "stored booking ledger does not hold exactly this "
                "pool's pin")
        for entry in self._booking.entries:
            if entry["kind"] == "booking" and (
                    entry["vault_id"] != self._pool_id
                    or entry["purpose"] != "amm_rate"):
                raise BoundAmmError(
                    "stored booking ledger holds a booking this "
                    "layer could not have made (wrong pool or "
                    "purpose)")
        return pins[0]["seq"]

    def _load_entry(self, raw, booked, consumed):
        if not isinstance(raw, dict):
            raise BoundAmmError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if fields is None or set(raw) != fields:
            raise BoundAmmError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise BoundAmmError(
                f"journal entry does not canonicalize: {exc}") \
                from exc
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise BoundAmmError("journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise BoundAmmError("journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise BoundAmmError(
                "journal entry_hash does not recompute")
        try:
            if entry["kind"] == "genesis":
                self._load_genesis(entry, booked, consumed)
            elif entry["kind"] == "recentre":
                self._load_recentre(entry, booked, consumed)
            else:
                self._load_swap(entry)
        except (amm.AmmError, KeyError, TypeError) as exc:
            raise BoundAmmError(
                f"stored {entry['kind']} does not replay: {exc}") \
                from exc
        if self._journal[-1] != entry:
            raise BoundAmmError(
                "journal entry does not recompute from the "
                "consumed round and pool terms: the label was "
                "forged or tampered with")

    def _consume(self, entry, booked, consumed):
        seq = entry["booking_seq"]
        booking_entry = booked.get(seq) \
            if isinstance(seq, int) and not isinstance(seq, bool) \
            else None
        if booking_entry is None or seq in consumed:
            raise BoundAmmError(
                "stored entry consumes no unconsumed booked "
                "amm_rate entry")
        if booking_entry["round_hash"] != entry["round_hash"]:
            raise BoundAmmError(
                "stored entry does not match the booking entry "
                "it claims to consume")
        consumed.add(seq)
        return booking_entry["round"]

    def _load_genesis(self, entry, booked, consumed):
        if self._pool is not None or self._journal:
            raise BoundAmmError(
                "stored journal has a genesis that is not first")
        rnd = self._consume(entry, booked, consumed)
        terms = {name: entry[name] for name in (
            "cl_base_cents", "cl_quote_cents", "cl_range_bps",
            "ss_base_cents", "ss_quote_cents", "ss_amplification")}
        self._apply_genesis(entry["booking_seq"],
                            entry["round_hash"], rnd, terms)

    def _load_recentre(self, entry, booked, consumed):
        if self._pool is None:
            raise BoundAmmError(
                "stored recentre before any genesis")
        rnd = self._consume(entry, booked, consumed)
        self._apply_recentre(entry["booking_seq"],
                             entry["round_hash"], rnd)

    def _load_swap(self, entry):
        if self._pool is None:
            raise BoundAmmError("stored swap before any genesis")
        priced = self._pool.swap(
            entry["direction"], entry["amount_in_cents"],
            min_amount_out_cents=entry["min_amount_out_cents"])
        self._append_swap(priced)
