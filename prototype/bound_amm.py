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
# frozen -- no new currencies). Reserves stay caller-supplied
# genesis terms; the stableswap amplification A and the CL
# range default to the council-decided genesis values
# (A = 25, 50 bps for a major pair; DECISIONS.md
# section 8), exactly as in
# amm.py, and stay overridable per pool.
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
#   the pool constructor refuses, a re-centring the pool is
#   too small to apply, or a re-centring partial cadence
#   enforcement refuses (section 15, below) raise
#   BoundAmmError and book nothing. Everything the booking
#   rule itself judges is left to the booking, so those
#   refusals ARE recorded -- with one ordering limit: the
#   cadence pre-judge reads the presented round's rate, so a
#   forged-rate round inside the interval raises the cadence
#   error before its booking rejection would be recorded.
# - Swaps delegate to the pool unchanged (atomic refusal is
#   still the mint/redeem backstop handoff). The backstop is
#   wired in router.py, not in this layer.
# - LP deposit/withdraw are pool management, so they live in
#   this layer -- the layer that owns the pool and already
#   journals every pool transition (genesis, recentre, swap)
#   -- exactly as pool opening and re-centring do. open()
#   takes an optional genesis_lp_holder (default None: the
#   genesis shares stay locked/unowned, amm.py semantics, so
#   existing callers change nothing); deposit() and
#   withdraw() delegate to the pool unchanged, mirror the
#   pool entry into this journal, and raise BoundAmmError on
#   refusal, mutating nothing (the swap pattern; there is no
#   booking verdict to return because no round is presented).
#   Deposit share pricing uses the last booked centre, the
#   only rate this layer has; withdraw pays the proportional
#   reserve slice and never fees. The LP fee claim is
#   separate: the decided split (DECISIONS.md section 8)
#   allocates fee balances to LP/insurance/protocol claims,
#   the LP slice's payout is designed at pool level
#   (amm.py claim_lp_fees: pro-rata fee-per-share accrual,
#   settlement on deposit/withdraw, claimable after a full
#   exit), and claim_lp_fees(holder) here exposes it exactly
#   as deposit/withdraw are exposed -- delegating to the
#   pool unchanged, mirroring the pool entry into this
#   journal, BoundAmmError on refusal mutating and
#   journaling nothing, lp_claimable / fee_claim_balances
#   as the read views, with lp_claimable_total /
#   lp_unattributed reporting how much of LP outstanding
#   is claimable by known holders versus stranded or
#   not yet attributed (amm.py; reporting only). The
#   insurance slice's payout is designed at pool level
#   too (amm.py claim_insurance_fees: outstanding
#   cumulative split
#   insurance paid in kind, caller receives nothing so
#   no caller authorization is invented or needed), and
#   claim_insurance_fees() here exposes it the same way,
#   with insurance_claimable as its read view; the
#   payout leaves the pool in kind and composed.py
#   credits it to the insurance.py in-kind cents ledger
#   (conversion into sats is not designed; amm.py header).
#   The protocol slice is 0% decided, so it has no claim
#   mechanism; a nonzero budget's payout is a later
#   slice.
#   The router does not expose deposit/withdraw, and does
#   not expose the claims either, for the same reason: it
#   routes swaps between the pool and the mint/redeem
#   backstop, and an LP transition or fee claim has no
#   route to choose, no vault legs and no rounds to book
#   -- duplicating it into the router journal would be a
#   second evidence record of the same transition. A
#   deposit/withdraw/claim on the bound pool between
#   routed swaps is already accounted for by the router's
#   replay, which rebuilds the bound pool from its journal
#   prefix at each swap's quote time (router.py); pool
#   closure / last-LP full exit stays undesigned in amm.py
#   and here.
#
# The journal is self-contained evidence like engine.py's:
# genesis and each recentre store the booking seq and round
# hash they consumed plus every pool amount (genesis also
# records the LP holder, null when locked, the genesis
# share count and the keeper carve/cap terms -- a legacy
# genesis records no carve terms; each recentre also
# records the keeper_id, due reason, bounty, post bucket
# and judging inputs -- a legacy recentre records none
# of them and pays 0), swaps, LP deposit/withdraw and
# the LP, insurance and keeper fee claims store every
# amount, and from_dict
# re-judges the booking ledger (its own loader re-runs
# every booking evaluation), replays this journal
# recomputing the rate from each consumed round and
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
# Swaps during a breaker pause until a stress-tier
# re-centring (DECISIONS.md section 10, council decision
# 2026-12-16 under the owner's delegation; decision 4 of
# DECISIONS_PENDING.md). The whitepaper pauses minting and
# raises the settlement tier and says nothing about AMM
# swaps; trading on at the last booked centre would let a
# fast seller drain LPs at a stale centre with half the
# mint/redeem arbitrage that bounds pool deviation paused.
# The rule is a function of recorded facts only, no new
# signal: quote/swap/deposit take the same breaker_active
# keeper context every booking takes (plus now), and while
# a breaker is active they refuse unless the current
# centre was itself booked during a breaker -- which the
# booking rule only allows at the stress 6-of-7 tier --
# within the breaker's own hour
# (BREAKER_CENTRE_MAX_AGE_SECONDS, the whitepaper's
# one-hour mint pause): a stress re-centring resumes
# trading, a centre booked in an earlier breaker does not
# carry into a later one, and once the breaker clears
# trading resumes with the mint backstop. Deposit pauses
# under the same gate (shares priced at a stale centre
# are a synthetic swap at that price, diluting existing
# LPs); withdraw and the fee claims never pause, as
# they price nothing -- a proportional reserve slice and
# fees already accrued -- and refusing them would trap
# exit and earned fees behind the breaker. The context is
# journaled on every swap/deposit entry and re-judged on
# replay against the centre booking the journal consumed;
# pre-decision entries without the context fields load as
# the historical record they are. The keeper-context
# limit is the booking ledger's own: a keeper that lies
# about the breaker gets a self-consistent journal of the
# lie, recorded rather than hidden (booking.py header).
# The fee split (80/20/0 LP/insurance/protocol until the
# fund target) and the genesis defaults (A = 25, 50 bp
# range for a major pair) were decided by the council on
# 2026-12-16, revised the same day (DECISIONS.md
# section 8), and live in amm.py; this layer
# mirrors them and decides nothing itself. The recentre
# fees-vs-cost guard is decided (section 11) and judged
# by recentre_due() below; who pays the keeper is
# decided too (section 14): the LP, through a
# pre-funded bucket carved from the LP slice of swap
# fees at accrual (genesis terms on open(), default 5%
# of the LP slice with a 200 quote-cent bounty cap;
# a legacy genesis without the terms carves 0
# forever), paid only on a due re-centring to the
# keeper recorded at that recentre -- eligibility
# judged here from journaled inputs (old centre,
# booked round rate, centre age from the two bookings,
# breaker context, half-width, and the fees guard pair
# derived from journaled swap fees since the centre
# booking valued at the new rate against the cap as
# keeper cost; no caller-supplied price is invented),
# journaled with the keeper_id, due reason and judging
# inputs, and re-judged on replay so a forged reason,
# judging input or payout fails load even rechained.
# The due gate is for payout, and -- partially, section
# 15 below -- for the re-centring itself. Fee balances are
# allocated as claims across deposit/withdraw; the LP
# slice is paid out on claim_lp_fees and the insurance
# slice on claim_insurance_fees (in kind; composed.py
# credits it to the insurance.py in-kind cents ledger,
# conversion into sats is not designed),
# while the protocol slice is 0% decided and has no
# claim mechanism. Who triggers the insurance claim in
# production is decided (section 16): anyone,
# permissionlessly and unpaid, the production duty
# piggybacking on the re-centring keeper process;
# insurance_claim_due() below is the advisory cadence
# judge (insurance_claim_policy.py: 10,000 quote cents
# of claimable value at the booked centre rate, or a
# 30-day-old unclaimed accrual), gating nothing -- a
# claim below the threshold, at any age, during a
# breaker, still applies. The recentre cadence (section
# 11) and who pays that keeper (section 14) are both
# decided, and claim_recentre_keeper_fees here pays the
# named keeper's whole claimable bounty bucket in kind,
# mirroring claim_lp_fees and never breaker-gated. Who
# triggers that claim, what proves the payee and at what
# cadence are decided too (section 17): permissionless
# and unpaid, authentication binding the keeper identity
# to its payout destination on the rollup rather than
# the trigger, due advisedly at 5,000 quote cents of
# claimable value at the booked centre or a 30-day-old
# unclaimed accrual -- recentre_keeper_claim_due() below
# judges that cadence (attributed_claim_policy.py),
# gating nothing. The
# composed keeper
# (composed.py) exposes LP transitions and the fee
# claims through deposit_pool/withdraw_pool/
# claim_pool_lp_fees/claim_pool_insurance_fees/
# claim_pool_recentre_keeper_fees (and
# genesis_lp_holder plus the keeper terms on open_pool,
# keeper_id on recentre_pool), journaling them by
# slice like every other subsystem transition; a bound
# deposit/withdraw/claim made by bypassing it still
# surfaces in the next composed entry's bound slice and
# fails its replay.
# The centre's window. An amm_rate round attests the
# 5-minute (300s) TWAP whitepaper section 5 specifies for
# AMM re-centring -- attestation_v2 requires exactly that
# window for this purpose, calm or stress-fired, while
# settlement/roll/mint keep the 1-hour window (15 minutes
# in a stress hour). The booking freshness bound still
# applies, so at booking the window's midpoint is at most
# 600s (twap_end age) + 150s (half the window) = 750s old.
# How often recentre() is called (cadence) is decided
# (DECISIONS.md section 11, council 2026-12-16: soft
# trigger clamp(50% of the CL half-width, 15, 50) bps,
# 24 h maximum centre age, 30 min minimum interval,
# fees-vs-cost guard on the soft trigger only, hard
# override at min(50, 75% of half-width) bps, stress-tier
# booking only during breakers) and implemented as the
# pure judge in recentre_policy.py, wired into this
# module three ways. Advisory: recentre_due() derives
# the centre rate, the CL half-width, the centre age and
# the booked-during-breaker flag from the pool itself, so
# a keeper can ask the pool whether a re-centring is due
# without re-asserting facts the pool already records;
# it journals nothing. The current oracle rate, now, the
# breaker flag and the optional fees/cost pair in
# recentre_due() remain caller assertions. Payout:
# recentre() itself judges due from journaled inputs
# (above) to decide the section 14 bounty. Partial
# cadence enforcement (section 15, council 2026-12-16,
# option B over full enforcement and none): recentre()
# refuses whole, pre-booking -- BoundAmmError, round
# unburned, nothing journaled -- iff a breaker is
# claimed and the reason is breaker_hold (centre already
# booked during this breaker, under an hour old, below
# the soft trigger: a refresh would only extend the
# section 10 unpause window), or no breaker is claimed,
# the centre age is inside the 30-minute minimum
# interval and the deviation is below the hard
# threshold min(50 bps, 75% of half-width). Everything
# else books as before: due reasons pay per section 14,
# hard deviation inside the interval and breaker_stress
# apply, and not_due / deferred_fees at or past the
# interval apply paying 0 -- LP self-service, the
# small-pool fallback section 14 names, is preserved.
# Genesis open() is untouched; the first re-centring is
# judged against the genesis booking context with no
# special case. Replay re-judges both conditions for
# current-shape entries, so a forged or rechained
# non-compliant entry fails load; legacy pre-section-14
# entries are exempt and load keeper None as before. No
# new journal fields: centre_age_seconds, the breaker
# flags, the fees/cost pair, the old/new rates and the
# genesis half-width already recompute both conditions.
# Honest limits of the partial rule: a refused attempt
# leaves no audit evidence (raise, journal nothing --
# the malformed keeper_id / negative-age precedent; a
# composed replay still requires pool_recentre to
# consume a booking); pre-judging on the readable rate
# means a forged-rate round can raise the cadence error
# before its booking rejection is recorded; now is a
# caller assertion fuzzed by the signed TWAP freshness
# bound (~600s), so the interval boundary is fuzzy;
# lying about breaker_active no longer bypasses
# anything (2026-12-17 audit P0-4, closed below): the
# breaker is DERIVED from signed rounds recorded in this
# pool's booking ledger -- a BTC/USD TWAP move strictly
# over 20% within one hour activates it for 3600 s
# (booking.derived_breaker_active; signed rejections
# count as evidence, forged rounds never do) -- and a
# caller assertion that contradicts the derived state
# refuses whole before booking or journaling. Omitting
# breaker_active (None) simply uses the derived state.
# A crash no signed round has yet recorded in this
# ledger is invisible to this layer, and the engine's
# own ledger still takes the keeper's context: those
# are the honest limits of the derivation;
# a 25-37.5 bp deviation at genesis terms can be
# refused for up to 30 minutes, bounded by the hard
# override; and griefing at about a 31-minute cadence
# remains, self-funded, with the centre staying fresh.
# Between re-centrings swaps still trade at the last
# booked centre however old it gets. Keeper
# identity is a caller assertion here, not
# authenticated -- section 17 binds it to a payout
# destination on the rollup, which this prototype cannot
# enforce, so the claim is a ledger move, not payment;
# at launch or near-zero fees the bucket is empty, a due
# re-centring pays 0 and LP self-service is the fallback.
# Signet/test design only: no mainnet, no
# token, no real funds.

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import amm  # noqa: E402
import attributed_claim_policy  # noqa: E402
import booking  # noqa: E402
import insurance_claim_policy  # noqa: E402
import recentre_policy  # noqa: E402

BOUND_AMM_VERSION = 1
BOUND_AMM_KIND = "sfd_bound_amm"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-bound-amm-v1\n"

# The only pairs a v2 round prices (see header). Width frozen:
# no other currency pair is invented here.
SUPPORTED_PAIRS = (("EUR", "USD"), ("USD", "EUR"))

# A centre booked during a breaker (stress tier by the
# booking rule) resumes swaps/deposits for at most the
# breaker's own hour (DECISIONS.md section 10).
BREAKER_CENTRE_MAX_AGE_SECONDS = 3600

_GENESIS_FIELDS = {"seq", "prev_hash", "kind", "pool_id",
                   "base_currency", "quote_currency",
                   "booking_pin_seq", "booking_seq", "round_hash",
                   "oracle_rate_num", "oracle_rate_den",
                   "cl_base_cents", "cl_quote_cents",
                   "cl_range_bps", "ss_base_cents",
                   "ss_quote_cents", "ss_amplification",
                   "genesis_lp_holder", "genesis_shares",
                   "recentre_keeper_carve_percent",
                   "recentre_keeper_bounty_cap_quote_cents",
                   "pool_journal_seq", "entry_hash"}
# Pre-section-14 genesis entries carry no keeper carve
# terms (amm.py legacy genesis, carve 0 forever); only
# that exact legacy shape loads without them.
_LEGACY_GENESIS_FIELDS = _GENESIS_FIELDS - {
    "recentre_keeper_carve_percent",
    "recentre_keeper_bounty_cap_quote_cents"}
_RECENTRE_FIELDS = {"seq", "prev_hash", "kind", "booking_seq",
                    "round_hash", "old_rate_num", "old_rate_den",
                    "new_rate_num", "new_rate_den",
                    "old_cl_base_cents", "old_cl_quote_cents",
                    "new_cl_base_cents", "new_cl_quote_cents",
                    "dust_fee_quote_cents", "fee_base_cents",
                    "fee_quote_cents", "keeper_id",
                    "keeper_due_reason",
                    "keeper_bounty_base_cents",
                    "keeper_bounty_quote_cents",
                    "keeper_bucket_base_cents",
                    "keeper_bucket_quote_cents",
                    "centre_age_seconds",
                    "centre_booked_during_breaker",
                    "breaker_active",
                    "fees_accrued_quote_cents",
                    "keeper_cost_quote_cents",
                    "pool_journal_seq",
                    "entry_hash"}
# Pre-section-14 recentre entries record no keeper, no
# due judgement and pay no bounty; only that exact
# legacy shape loads without those fields.
_LEGACY_RECENTRE_FIELDS = {
    "seq", "prev_hash", "kind", "booking_seq",
    "round_hash", "old_rate_num", "old_rate_den",
    "new_rate_num", "new_rate_den",
    "old_cl_base_cents", "old_cl_quote_cents",
    "new_cl_base_cents", "new_cl_quote_cents",
    "dust_fee_quote_cents", "fee_base_cents",
    "fee_quote_cents", "pool_journal_seq", "entry_hash"}
_SWAP_FIELDS = {"seq", "prev_hash", "kind", "direction",
                "amount_in_cents", "min_amount_out_cents",
                "breaker_active", "now",
                "cl_in_cents", "cl_out_cents", "ss_in_cents",
                "ss_out_cents", "gross_out_cents", "fee_cents",
                "net_out_cents", "cl_base_cents", "cl_quote_cents",
                "ss_base_cents", "ss_quote_cents", "fee_base_cents",
                "fee_quote_cents", "pool_journal_seq", "entry_hash"}
# Deposit/withdraw and the LP and insurance fee claims
# mirror the pool's entry fields (amm.py) plus
# pool_journal_seq, exactly as swaps do.
_DEPOSIT_FIELDS = {"seq", "prev_hash", "kind", "holder",
                   "base_cents", "quote_cents",
                   "breaker_active", "now",
                   "cl_base_deposit_cents",
                   "cl_quote_deposit_cents",
                   "ss_base_deposit_cents",
                   "ss_quote_deposit_cents", "shares_minted",
                   "holder_shares", "total_shares",
                   "cl_base_cents", "cl_quote_cents",
                   "ss_base_cents", "ss_quote_cents",
                   "fee_base_cents", "fee_quote_cents",
                   "pool_journal_seq", "entry_hash"}
_WITHDRAW_FIELDS = {"seq", "prev_hash", "kind", "holder",
                    "shares", "cl_base_payout_cents",
                    "cl_quote_payout_cents",
                    "ss_base_payout_cents",
                    "ss_quote_payout_cents", "base_payout_cents",
                    "quote_payout_cents", "holder_shares",
                    "total_shares", "cl_base_cents",
                    "cl_quote_cents", "ss_base_cents",
                    "ss_quote_cents", "fee_base_cents",
                    "fee_quote_cents", "pool_journal_seq",
                    "entry_hash"}
_CLAIM_LP_FEES_FIELDS = {"seq", "prev_hash", "kind", "holder",
                         "base_payout_cents",
                         "quote_payout_cents", "holder_shares",
                         "total_shares", "fee_base_cents",
                         "fee_quote_cents", "pool_journal_seq",
                         "entry_hash"}
_CLAIM_INSURANCE_FEES_FIELDS = {
    "seq", "prev_hash", "kind", "base_payout_cents",
    "quote_payout_cents", "base_insurance_allocation_cents",
    "quote_insurance_allocation_cents", "fee_base_cents",
    "fee_quote_cents", "pool_journal_seq", "entry_hash"}
_CLAIM_RECENTRE_KEEPER_FEES_FIELDS = {
    "seq", "prev_hash", "kind", "keeper_id",
    "base_payout_cents", "quote_payout_cents",
    "fee_base_cents", "fee_quote_cents", "pool_journal_seq",
    "entry_hash"}
# Pre-decision swap/deposit entries carry no breaker
# context (DECISIONS.md section 10); only that exact legacy
# shape loads without it.
_BREAKER_CONTEXT_FIELDS = {"breaker_active", "now"}
_FIELDS = {"genesis": (_GENESIS_FIELDS,
                       _LEGACY_GENESIS_FIELDS),
           "recentre": (_RECENTRE_FIELDS,
                        _LEGACY_RECENTRE_FIELDS),
           "swap": (_SWAP_FIELDS,
                    _SWAP_FIELDS - _BREAKER_CONTEXT_FIELDS),
           "deposit": (_DEPOSIT_FIELDS,
                       _DEPOSIT_FIELDS - _BREAKER_CONTEXT_FIELDS),
           "withdraw": (_WITHDRAW_FIELDS,),
           "claim_lp_fees": (_CLAIM_LP_FEES_FIELDS,),
           "claim_insurance_fees":
               (_CLAIM_INSURANCE_FEES_FIELDS,),
           "claim_recentre_keeper_fees":
               (_CLAIM_RECENTRE_KEEPER_FEES_FIELDS,)}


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


@dataclass(frozen=True)
class DepositResult:
    """One applied LP deposit: shares minted and this
    layer's journal entry (refusals raise BoundAmmError and
    mutate nothing, the swap pattern)."""

    holder: str
    base_cents: int
    quote_cents: int
    shares_minted: int
    holder_shares: int
    total_shares: int
    journal_seq: int
    entry: dict


@dataclass(frozen=True)
class WithdrawResult:
    """One applied LP withdrawal: shares burned, the
    proportional reserve payout (fees never included; the
    accrued LP fee claim stays claimable separately) and
    this layer's journal entry."""

    holder: str
    shares: int
    base_payout_cents: int
    quote_payout_cents: int
    holder_shares: int
    total_shares: int
    journal_seq: int
    entry: dict


@dataclass(frozen=True)
class ClaimLpFeesResult:
    """One applied LP fee claim: the in-kind payout per
    currency, the holder/total share counts at claim time
    (a full exit keeps its claim, so holder_shares may be
    zero) and this layer's journal entry."""

    holder: str
    base_payout_cents: int
    quote_payout_cents: int
    holder_shares: int
    total_shares: int
    journal_seq: int
    entry: dict


@dataclass(frozen=True)
class ClaimInsuranceFeesResult:
    """One applied insurance fee claim: the in-kind payout
    per currency to insurance-fund custody, the cumulative
    insurance allocation it was computed from, and this
    layer's journal entry. The caller receives nothing."""

    base_payout_cents: int
    quote_payout_cents: int
    base_insurance_allocation_cents: int
    quote_insurance_allocation_cents: int
    journal_seq: int
    entry: dict


@dataclass(frozen=True)
class ClaimRecentreKeeperFeesResult:
    """One applied re-centring keeper bounty claim: the
    named keeper, the in-kind payout per currency and
    this layer's journal entry. The caller receives
    nothing beyond the named bucket."""

    keeper_id: str
    base_payout_cents: int
    quote_payout_cents: int
    journal_seq: int
    entry: dict


def _strict_equal(a, b):
    """Equality with exact types: 1.0 is not 1 and True is
    not 1, so a stored label no writer produced (a float
    where the pool writes an int) never equals the replayed
    state by numeric coincidence."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return set(a) == set(b) and all(
            _strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(
            _strict_equal(x, y) for x, y in zip(a, b, strict=True))
    return a == b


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
        # (breaker_active, booked_at) of the booking the
        # current centre consumed; None before genesis.
        self._centre_context = None
        # Cumulative swap fees [base, quote] at the
        # current centre booking, for the section 14
        # fees guard: fees accrued since the booking are
        # the pool's cumulative swap fees minus this
        # snapshot, derived exactly from journaled swaps
        # and recomputed on replay. None before genesis.
        self._centre_swap_fees = None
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

    @staticmethod
    def _check_keeper_id(keeper_id, required=False):
        # insurance.py keeper_id precedent, as in amm.py:
        # None is unattributed (no bounty), anything else
        # a non-empty string; malformed refuses whole
        # before booking, mutation or journaling, so a
        # round is never burned by a bad keeper_id. A
        # claim requires a named keeper.
        if keeper_id is None and not required:
            return
        if not isinstance(keeper_id, str) \
                or not keeper_id.strip():
            raise BoundAmmError(
                f"keeper_id {keeper_id!r} is not "
                + ("a non-empty string"
                   if required else
                   "None (no bounty) or a non-empty "
                   "string")
                + "; refusing whole before booking or "
                "journaling anything")

    @staticmethod
    def _check_keeper_terms(carve_percent, cap_quote_cents):
        # Live genesis terms (section 14), validated
        # before booking so a malformed term never burns
        # the round; the legacy no-terms genesis is a
        # replay shape only, never a live open.
        if type(carve_percent) is not int \
                or not 0 <= carve_percent <= 100:
            raise BoundAmmError(
                "recentre_keeper_carve_percent is not an "
                "integer in [0, 100]; refusing before "
                "booking or journaling anything")
        if type(cap_quote_cents) is not int \
                or cap_quote_cents < 0:
            raise BoundAmmError(
                "recentre_keeper_bounty_cap_quote_cents is "
                "not a non-negative integer; refusing "
                "before booking or journaling anything")

    def derived_breaker_active(self, now, *,
                               candidate_round=None,
                               before_seq=None):
        """Breaker state at now derived from signed rounds
        in this pool's booking ledger (header, audit
        P0-4). Reporting only."""
        if type(now) is not int or now < 0:
            raise BoundAmmError(
                "now must be a non-negative integer")
        return self._booking.derived_breaker_active(
            now, vault_id=self._pool_id,
            candidate_round=candidate_round,
            before_seq=before_seq)

    def _effective_breaker(self, breaker_active, now, *,
                           candidate_round=None,
                           before_seq=None):
        """The derived breaker state, refusing a caller
        assertion that contradicts it (audit P0-4).
        breaker_active=None omits the assertion. now=None
        is allowed only when no derived trigger could
        still be active at or after the centre booking;
        otherwise now is required to judge it."""
        if breaker_active is not None \
                and not isinstance(breaker_active, bool):
            raise BoundAmmError(
                "breaker_active must be a boolean or None "
                "(derive it from the ledger)")
        if now is None:
            centre_at = self._centre_context[1] \
                if self._centre_context else 0
            triggers = booking.breaker_trigger_times(
                self._booking.signed_observations(
                    self._pool_id, before_seq=before_seq))
            if any(t + booking.BREAKER_DURATION_SECONDS
                   > centre_at for t in triggers):
                raise BoundAmmError(
                    "now is required: a derived circuit "
                    "breaker trigger is recorded in the "
                    "ledger and may still be active")
            derived = False
        else:
            if type(now) is not int or now < 0:
                raise BoundAmmError(
                    "now must be a non-negative integer or None")
            derived = self.derived_breaker_active(
                now, candidate_round=candidate_round,
                before_seq=before_seq)
        if breaker_active is not None \
                and breaker_active != derived:
            raise BoundAmmError(
                f"breaker_active={breaker_active} contradicts "
                f"the breaker state derived from signed "
                f"rounds in the booking ledger ({derived}); "
                "the breaker is derived, not asserted "
                "(audit P0-4) -- refusing whole before "
                "booking or journaling anything")
        return derived

    def _require_centre_trusted(self, action, breaker_active,
                                now):
        """The section 10 breaker gate for quote/swap/
        deposit (header), on the DERIVED breaker state.
        Returns the effective flag to journal."""
        breaker_active = self._effective_breaker(
            breaker_active, now)
        if not breaker_active:
            return breaker_active
        if now is None:
            raise BoundAmmError(
                f"{action} during a breaker requires now, so "
                "the centre booking's age can be judged")
        centre_breaker, booked_at = self._centre_context
        if centre_breaker and 0 <= now - booked_at \
                <= BREAKER_CENTRE_MAX_AGE_SECONDS:
            return breaker_active
        raise BoundAmmError(
            f"{action} paused during the circuit breaker: "
            "the current centre was not booked at the stress "
            "6-of-7 tier during a breaker within the last "
            "hour (DECISIONS.md section 10); a stress-tier "
            "amm_rate re-centring resumes it")

    def centre_trusted(self, *, breaker_active=None, now=None):
        """Whether quote/swap/deposit would pass the
        breaker gate under this context (header). Reporting
        only; malformed context raises like the gate."""
        self._require_pool("reading the breaker gate")
        try:
            self._require_centre_trusted(
                "trading", breaker_active, now)
        except BoundAmmError as exc:
            if "paused during" in str(exc):
                return False
            raise
        return True

    def recentre_due(self, oracle_rate_num, oracle_rate_den, *,
                     now, breaker_active=None,
                     fees_accrued_cents=None,
                     keeper_cost_cents=None):
        """Whether a re-centring is due under the decided
        cadence (DECISIONS.md section 11), judged by
        recentre_policy.judge. Advisory only: this is the
        keeper-facing judgement so a keeper can ask the
        pool, and it journals nothing, so asking mutates
        nothing. Partial cadence enforcement (section
        15) is judged inside recentre() itself, from the
        presented round's rate, not through this
        accessor. The pool derives its own inputs:
        the centre rate from the last booked round, the
        half-width from the pool's CL range, the centre
        age as now minus the centre booking's booked_at,
        and whether that centre was booked during a
        breaker; that derivation is the wiring's value,
        since the keeper cannot re-assert those facts
        differently. The caller supplies only what the
        pool cannot know: the current oracle rate as an
        exact rational, now (required always, because the
        age needs it), the breaker flag, and optionally
        the fees-accrued / keeper-cost pair for the
        guard, passed through as a pair or not at all.
        Those are caller assertions, unauthenticated here.
        Who pays the keeper is decided (section 14, the
        LP through the pre-funded bucket); recentre()
        judges payout eligibility itself from journaled
        inputs, deriving the fees guard pair rather than
        taking it from the caller (header).
        Malformed caller input -- a non-positive or
        non-int oracle rate, a non-int now, now earlier
        than the centre booking (a negative age, refused
        rather than clamped), a non-bool breaker flag, or
        half a fees pair -- raises BoundAmmError and
        mutates and journals nothing, as does an unopened
        pool. Returns the policy's RecentreJudgement."""
        pool = self._require_pool("judging the cadence")
        if type(now) is not int:
            raise BoundAmmError(
                f"now must be a strict int, got {now!r}")
        centre_booked_during_breaker, booked_at = \
            self._centre_context
        centre_age_seconds = now - booked_at
        if centre_age_seconds < 0:
            raise BoundAmmError(
                f"now {now} is earlier than the centre "
                f"booking at {booked_at}: a negative centre "
                "age is refused, not clamped")
        centre_num, centre_den = pool.oracle_rate
        breaker_active = self._effective_breaker(
            breaker_active, now)
        try:
            return recentre_policy.judge(
                centre_num, centre_den,
                oracle_rate_num, oracle_rate_den,
                pool.cl_range_bps, centre_age_seconds,
                breaker_active=breaker_active,
                centre_booked_during_breaker=
                    centre_booked_during_breaker,
                fees_accrued_cents=fees_accrued_cents,
                keeper_cost_cents=keeper_cost_cents)
        except recentre_policy.RecentringPolicyError as exc:
            raise BoundAmmError(str(exc)) from exc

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

    @property
    def fee_split_balances(self):
        """Decided-split allocation of cumulative swap fees
        (amm.py, DECISIONS.md section 7)."""
        return self._require_pool(
            "reading fees").fee_split_balances

    @property
    def genesis_lp_holder(self):
        """Named genesis LP holder, or None when the genesis
        shares are locked/unowned."""
        return self._require_pool(
            "reading LP shares").genesis_lp_holder

    @property
    def total_shares(self):
        """All LP shares, locked genesis shares included."""
        return self._require_pool("reading LP shares").total_shares

    @property
    def locked_shares(self):
        """Genesis shares no one owns or can withdraw (zero
        when a genesis holder was named)."""
        return self._require_pool("reading LP shares").locked_shares

    @property
    def lp_holders(self):
        """{holder: shares} for holders with a positive
        balance; locked shares appear under no holder."""
        return self._require_pool("reading LP shares").lp_holders

    def lp_shares(self, holder):
        """Shares held by holder (0 when unknown). A
        malformed holder raises BoundAmmError, like every
        other refusal in this layer (never the pool's
        AmmError)."""
        pool = self._require_pool("reading LP shares")
        try:
            return pool.lp_shares(holder)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc

    @property
    def fee_claim_balances(self):
        """Paid/outstanding view of the decided fee split
        (amm.py): lp_paid / lp_outstanding, insurance_paid
        / insurance_outstanding, and the protocol
        outstanding balance (0% decided, no claim
        mechanism)."""
        return self._require_pool(
            "reading fees").fee_claim_balances

    def lp_claimable(self, holder):
        """{currency: cents} the holder could claim now
        (amm.py). An unknown holder raises BoundAmmError,
        mutating nothing."""
        pool = self._require_pool("reading LP fee claims")
        try:
            return pool.lp_claimable(holder)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc

    @property
    def lp_claimable_total(self):
        """{currency: cents} sum of every known holder's
        LP claim, exited holders included (amm.py).
        Reporting only."""
        return self._require_pool(
            "reading LP fee claims").lp_claimable_total

    @property
    def lp_unattributed(self):
        """{currency: cents} LP outstanding not currently
        claimable by any known holder -- the
        locked-genesis portion plus accumulator rounding
        (amm.py). Reporting only; nothing redistributes
        or sweeps it."""
        return self._require_pool(
            "reading LP fee claims").lp_unattributed

    @property
    def insurance_claimable(self):
        """{currency: cents} claim_insurance_fees would pay
        now (amm.py)."""
        return self._require_pool(
            "reading insurance fee claims").insurance_claimable

    def insurance_claim_due(self, *,
                            unclaimed_age_seconds=None):
        """Whether an insurance claim is due under the
        decided cadence (DECISIONS.md section 16), judged
        by insurance_claim_policy.judge. Advisory only:
        the production duty piggybacks on the re-centring
        keeper process, unpaid, and this accessor journals
        nothing and gates nothing -- claim_insurance_fees
        below the threshold, at any age, during a breaker,
        still applies exactly as before section 16, and
        anyone may trigger it. The pool derives its own
        inputs: the claimable amounts and the booked
        centre rate. The caller supplies only what the
        pool cannot know: optionally the age of the oldest
        unclaimed accrual in seconds (the keeper's wall
        clock; the journals record no claim timestamps),
        a caller assertion, unauthenticated here. A
        malformed age (non-int, bool, negative) raises
        BoundAmmError and mutates and journals nothing, as
        does an unopened pool. Returns the policy's
        InsuranceClaimJudgement."""
        pool = self._require_pool(
            "judging the insurance claim cadence")
        claimable = pool.insurance_claimable
        centre_num, centre_den = pool.oracle_rate
        try:
            return insurance_claim_policy.judge(
                claimable[self._base_currency],
                claimable[self._quote_currency],
                centre_num, centre_den,
                unclaimed_age_seconds=unclaimed_age_seconds)
        except insurance_claim_policy \
                .InsuranceClaimPolicyError as exc:
            raise BoundAmmError(str(exc)) from exc

    @property
    def recentre_keeper_carve_percent(self):
        """Genesis keeper carve term (amm.py, section
        14; 0 for a legacy genesis)."""
        return self._require_pool(
            "reading keeper terms"
        ).recentre_keeper_carve_percent

    @property
    def recentre_keeper_bounty_cap_quote_cents(self):
        """Genesis keeper bounty cap term, quote cents
        (amm.py, section 14)."""
        return self._require_pool(
            "reading keeper terms"
        ).recentre_keeper_bounty_cap_quote_cents

    @property
    def recentre_keeper_bucket(self):
        """{currency: cents} pre-funded keeper bucket
        not yet paid as a bounty (amm.py)."""
        return self._require_pool(
            "reading keeper bucket").recentre_keeper_bucket

    @property
    def recentre_keeper_allocation(self):
        """{currency: cents} cumulative keeper carve
        allocation (amm.py)."""
        return self._require_pool(
            "reading keeper bucket"
        ).recentre_keeper_allocation

    @property
    def recentre_keeper_claimable_total(self):
        """{currency: cents} bounty credited to keepers
        and not yet claimed, summed over keepers."""
        return self._require_pool(
            "reading keeper claims"
        ).recentre_keeper_claimable_total

    @property
    def recentre_keeper_paid(self):
        """{currency: cents} cumulative bounty claimed
        out by keepers."""
        return self._require_pool(
            "reading keeper claims").recentre_keeper_paid

    @property
    def recentre_keeper_ids(self):
        """Sorted keeper ids with a claimable bucket."""
        return self._require_pool(
            "reading keeper claims").recentre_keeper_ids

    def recentre_keeper_claimable(self, keeper_id):
        """{currency: cents} the keeper could claim now
        (amm.py). A malformed or unknown keeper raises
        BoundAmmError, mutating nothing."""
        pool = self._require_pool("reading keeper claims")
        try:
            return pool.recentre_keeper_claimable(keeper_id)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc

    def recentre_keeper_claim_due(self, keeper_id, *,
                                  unclaimed_age_seconds=None):
        """Whether the named keeper's bounty claim is due
        under the decided cadence (DECISIONS.md section
        17), judged by attributed_claim_policy. Advisory
        only: the trigger is permissionless and unpaid,
        authentication binds the keeper identity to its
        payout destination on the rollup (not the trigger),
        and this accessor journals nothing and gates
        nothing -- claim_recentre_keeper_fees below the
        threshold, at any age, still applies exactly as
        before section 17. The pool derives its own
        inputs: that keeper's claimable cents and the
        booked centre rate. The caller supplies only what
        the pool cannot know: optionally the age of the
        oldest unclaimed accrual in seconds (the keeper's
        wall clock; the journals record no claim
        timestamps), a caller assertion, unauthenticated
        here. A malformed or unknown keeper (None
        included: the unattributed bucket has no payee), a
        malformed age (non-int, bool, negative), or an
        unopened pool raises BoundAmmError and mutates and
        journals nothing. Returns the policy's
        AttributedClaimJudgement."""
        pool = self._require_pool(
            "judging the re-centring keeper claim cadence")
        try:
            claimable = pool.recentre_keeper_claimable(
                keeper_id)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc
        centre_num, centre_den = pool.oracle_rate
        try:
            return attributed_claim_policy \
                .judge_recentre_keeper_claim(
                    claimable[self._base_currency],
                    claimable[self._quote_currency],
                    centre_num, centre_den,
                    unclaimed_age_seconds=
                    unclaimed_age_seconds)
        except attributed_claim_policy \
                .AttributedClaimPolicyError as exc:
            raise BoundAmmError(str(exc)) from exc

    # -- genesis / re-centring -----------------------------------------

    def open(self, rnd, *, stress_fired, now, breaker_active=None,
             cl_base_cents, cl_quote_cents,
             cl_range_bps=amm.GENESIS_CL_RANGE_BPS,
             ss_base_cents, ss_quote_cents,
             ss_amplification=amm.GENESIS_SS_AMPLIFICATION,
             genesis_lp_holder=None,
             recentre_keeper_carve_percent=
             amm.GENESIS_RECENTRE_KEEPER_CARVE_PERCENT,
             recentre_keeper_bounty_cap_quote_cents=
             amm.GENESIS_RECENTRE_KEEPER_BOUNTY_CAP_QUOTE_CENTS):
        """Book the genesis amm_rate round; create the pool at
        the round's rate iff it books. Reserves are required;
        A and the CL range default to the council-decided
        genesis values (DECISIONS.md section 7, header) and
        stay overridable; the
        genesis LP holder is optional, and naming none leaves
        the genesis shares locked/unowned (amm.py semantics).
        The keeper carve/cap genesis terms (section 14)
        default to 5% of the LP slice and a 200 quote-cent
        bounty cap and stay overridable per pool, journaled
        like every genesis term; a legacy genesis without
        them exists only as a replayed historical journal,
        never as a live open. A rejected booking leaves the
        pool unopened and is recorded."""
        if self._pool is not None:
            raise BoundAmmError(
                f"pool {self._pool_id!r} is already open; refusing "
                "before booking so the round is not burned")
        self._check_keeper_terms(
            recentre_keeper_carve_percent,
            recentre_keeper_bounty_cap_quote_cents)
        terms = {"cl_base_cents": cl_base_cents,
                 "cl_quote_cents": cl_quote_cents,
                 "cl_range_bps": cl_range_bps,
                 "ss_base_cents": ss_base_cents,
                 "ss_quote_cents": ss_quote_cents,
                 "ss_amplification": ss_amplification,
                 "genesis_lp_holder": genesis_lp_holder,
                 "recentre_keeper_carve_percent":
                     recentre_keeper_carve_percent,
                 "recentre_keeper_bounty_cap_quote_cents":
                     recentre_keeper_bounty_cap_quote_cents}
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
        breaker_active = self._effective_breaker(
            breaker_active, now, candidate_round=rnd)
        result = self._book(rnd, stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return BoundAmmResult(False, result.failures,
                                  result.seq, None, None)
        entry = self._apply_genesis(
            result.seq, result.round_hash, rnd, terms,
            self._booking_context(result.seq))
        return BoundAmmResult(True, (), result.seq, entry["seq"],
                              copy.deepcopy(entry))

    def recentre(self, rnd, *, stress_fired, now,
                 breaker_active=None, keeper_id=None):
        """Book an amm_rate round; re-centre the pool on the
        round's rate iff it books. A rejected booking leaves
        the pool completely unchanged and is recorded.

        Keeper bounty (DECISIONS.md section 14):
        keeper_id optionally names the keeper who
        performed this re-centring (None: no bounty,
        legacy behaviour). Eligibility is judged here,
        at re-centring time, by recentre_policy.judge
        from journaled inputs only -- the old centre,
        the booked round's rate, the centre age (now
        minus the centre booking's booked_at), the
        breaker flag and whether the centre was booked
        during a breaker, the CL half-width, and the
        fees guard pair derived below -- and the
        keeper_id, due reason and judging inputs are
        journaled on the entry, so replay re-judges and
        recomputes the payout: a forged reason, judging
        input or payout fails load even rechained. The
        due gate is for payout; partial cadence
        enforcement (DECISIONS.md section 15) is the one
        place it also gates the re-centring itself: a
        breaker_hold re-centring, or an ordinary one
        inside the 30-minute minimum interval below the
        hard deviation threshold, refuses whole before
        booking -- BoundAmmError, the round unburned,
        nothing journaled -- while everything else
        books as before, a non-due re-centring at or
        past the interval applying and paying 0 (LP
        self-service). A
        malformed keeper_id, or now earlier than the
        centre booking (a negative centre age, refused
        rather than clamped, as in recentre_due),
        refuses whole before booking, so the round is
        not burned. Identity is a caller assertion, not
        authenticated (section 14 limits)."""
        pool = self._require_pool("re-centring it")
        self._check_keeper_id(keeper_id)
        if type(now) is int \
                and now < self._centre_context[1]:
            raise BoundAmmError(
                f"now {now} is earlier than the centre "
                f"booking at {self._centre_context[1]}: a "
                "negative centre age is refused, not "
                "clamped; refusing before booking so the "
                "round is not burned")
        rate = _readable_rate(self._base_currency,
                              self._quote_currency, rnd)
        if rate is not None:
            # Pre-check applicability on a copy, engine-style: a
            # re-centring the pool cannot apply (too small to
            # re-centre without rounding a side to zero) must not
            # burn the round.
            try:
                amm.HybridAmm.from_dict(pool.to_dict()).recentre(
                    *rate, keeper_id=keeper_id)
            except amm.AmmError as exc:
                raise BoundAmmError(
                    f"re-centring refused before booking: {exc}"
                ) from exc
            breaker_active = self._effective_breaker(
                breaker_active, now, candidate_round=rnd)
            if type(now) is int \
                    and type(breaker_active) is bool:
                # Partial cadence enforcement (section
                # 15), pre-judged from the readable rate
                # so a refused attempt burns no round
                # and journals nothing. Malformed now /
                # breaker_active skip the pre-judge and
                # fall through to the booking path,
                # preserving today's error precedence
                # (the booking judge records or raises
                # exactly as before). The pre-judge and
                # the apply-judge in _apply_recentre are
                # the same _judge_recentre over the same
                # pool state -- booking mutates only the
                # ledger, and booked_at is now -- so the
                # two judgements cannot differ.
                judgement, _judging = self._judge_recentre(
                    rate, breaker_active, now)
                self._refuse_cadence_violation(
                    judgement, breaker_active,
                    now - self._centre_context[1])
        if not isinstance(breaker_active, bool):
            breaker_active = self._effective_breaker(
                breaker_active, now, candidate_round=rnd)
        result = self._book(rnd, stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        if not result.booked:
            return BoundAmmResult(False, result.failures,
                                  result.seq, None, None)
        entry = self._apply_recentre(
            result.seq, result.round_hash, rnd,
            self._booking_context(result.seq),
            keeper_id=keeper_id)
        return BoundAmmResult(True, (), result.seq, entry["seq"],
                              copy.deepcopy(entry))

    # -- swaps -----------------------------------------------------------

    def quote(self, direction, amount_in_cents, *,
              min_amount_out_cents=0, breaker_active=None,
              now=None):
        """Price a swap at the last booked centre, mutating
        nothing. During a breaker the section 10 gate
        applies exactly as for swap(), so a quote never
        prices a swap execution would pause."""
        pool = self._require_pool("quoting")
        breaker_active = self._require_centre_trusted(
            "quoting", breaker_active, now)
        try:
            return pool.quote(
                direction, amount_in_cents,
                min_amount_out_cents=min_amount_out_cents)
        except amm.AmmError as exc:
            # Every refusal in this layer is BoundAmmError
            # (the swap/deposit pattern); the pool's
            # AmmError never leaks to bound-layer callers.
            raise BoundAmmError(str(exc)) from exc

    def swap(self, direction, amount_in_cents, *,
             min_amount_out_cents=0, breaker_active=None,
             now=None):
        """Apply a swap atomically or refuse it whole, delegating
        to the pool unchanged. During a breaker the section
        10 gate refuses unless the centre was booked at the
        stress tier during a breaker within the hour; the
        context is journaled. Returns the pool's SwapQuote
        with journal_seq/entry naming this layer's journal
        entry. Refusal is the mint/redeem backstop handoff;
        the backstop is not wired here (header)."""
        pool = self._require_pool("swapping")
        breaker_active = self._require_centre_trusted(
            "swapping", breaker_active, now)
        try:
            priced = pool.swap(
                direction, amount_in_cents,
                min_amount_out_cents=min_amount_out_cents)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc
        entry = self._append_mirrored(
            priced.entry,
            {"breaker_active": breaker_active, "now": now})
        return amm.SwapQuote(
            **{**priced.__dict__, "journal_seq": entry["seq"],
               "entry": copy.deepcopy(entry)})

    # -- LP shares and fee claims ----------------------------------------

    def deposit(self, holder, base_cents, quote_cents, *,
                breaker_active=None, now=None):
        """Deposit base/quote cents into the pool, minting LP
        shares priced at the last booked centre (amm.py
        allocation and pricing rules, delegated unchanged).
        During a breaker the section 10 gate pauses the
        deposit with swaps (shares priced at a stale centre
        are a synthetic swap at that price); the context is
        journaled. Returns a DepositResult naming this
        layer's journal entry. Any refusal raises
        BoundAmmError and mutates nothing -- no round is
        presented, so nothing books."""
        pool = self._require_pool("depositing into it")
        breaker_active = self._require_centre_trusted(
            "depositing", breaker_active, now)
        try:
            minted = pool.deposit(holder, base_cents, quote_cents)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc
        entry = self._append_mirrored(
            pool.journal[-1],
            {"breaker_active": breaker_active, "now": now})
        return DepositResult(
            holder=holder, base_cents=base_cents,
            quote_cents=quote_cents, shares_minted=minted,
            holder_shares=entry["holder_shares"],
            total_shares=entry["total_shares"],
            journal_seq=entry["seq"],
            entry=copy.deepcopy(entry))

    def withdraw(self, holder, shares):
        """Burn LP shares for the proportional slice of each
        sub-pool's reserves, floored; fee balances are never
        paid on withdraw (the accrued LP fee claim is
        separate and stays claimable, header). Returns a
        WithdrawResult naming this layer's journal entry.
        Any refusal raises BoundAmmError and mutates nothing;
        pool closure / last-LP full exit is not designed and
        refuses in the pool. Withdraw never pauses during
        a breaker: it prices nothing (header)."""
        pool = self._require_pool("withdrawing from it")
        try:
            payout = pool.withdraw(holder, shares)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc
        entry = self._append_mirrored(pool.journal[-1])
        return WithdrawResult(
            holder=holder, shares=shares,
            base_payout_cents=payout[0],
            quote_payout_cents=payout[1],
            holder_shares=entry["holder_shares"],
            total_shares=entry["total_shares"],
            journal_seq=entry["seq"],
            entry=copy.deepcopy(entry))

    def claim_lp_fees(self, holder):
        """Pay the holder's accrued LP fee claim in kind per
        currency (amm.py accrual and payout rules, delegated
        unchanged): the fee balances drop by exactly the
        payout, the insurance/protocol slices and recentre
        dust are untouched, and the claim zeroes. Works
        after a full exit. Returns a ClaimLpFeesResult
        naming this layer's journal entry. An unknown
        holder, or a known holder with zero total claimable
        (including a second claim after payout), raises
        BoundAmmError and mutates and journals nothing --
        no round is presented, so nothing books. Claims
        never pause during a breaker: they price nothing
        (header)."""
        pool = self._require_pool("claiming LP fees from it")
        try:
            payout = pool.claim_lp_fees(holder)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc
        entry = self._append_mirrored(pool.journal[-1])
        return ClaimLpFeesResult(
            holder=holder,
            base_payout_cents=payout[0],
            quote_payout_cents=payout[1],
            holder_shares=entry["holder_shares"],
            total_shares=entry["total_shares"],
            journal_seq=entry["seq"],
            entry=copy.deepcopy(entry))

    def claim_insurance_fees(self):
        """Pay the outstanding insurance allocation in kind
        per currency (amm.py payout rules, delegated
        unchanged): the fee balances drop by exactly the
        payout and the LP slice, protocol slice and
        recentre dust are untouched. The caller receives
        nothing -- the payout is to the insurance fund, so
        no caller authorization is invented or needed, and
        no bounty is paid (section 16: the production duty
        piggybacks unpaid on the re-centring keeper
        process; insurance_claim_due judges the cadence
        advisedly and gates nothing, so a claim below the
        threshold still applies).
        Composed.py credits the payout to the insurance.py
        in-kind cents ledger (conversion into sats is not
        designed; header). Returns a
        ClaimInsuranceFeesResult naming this layer's
        journal entry. Zero outstanding (including a
        second claim after payout, until new swap fees
        accrue) or an unopened pool raises BoundAmmError
        and mutates and journals nothing -- no round is
        presented, so nothing books. Claims never pause
        during a breaker: they price nothing (header)."""
        pool = self._require_pool(
            "claiming insurance fees from it")
        try:
            payout = pool.claim_insurance_fees()
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc
        entry = self._append_mirrored(pool.journal[-1])
        return ClaimInsuranceFeesResult(
            base_payout_cents=payout[0],
            quote_payout_cents=payout[1],
            base_insurance_allocation_cents=
                entry["base_insurance_allocation_cents"],
            quote_insurance_allocation_cents=
                entry["quote_insurance_allocation_cents"],
            journal_seq=entry["seq"],
            entry=copy.deepcopy(entry))

    def claim_recentre_keeper_fees(self, keeper_id):
        """Pay the named keeper's whole claimable bounty
        bucket in kind per currency (amm.py payout
        rules, delegated unchanged; section 14): the fee
        balances drop by exactly the payout and the
        bucket zeroes. Returns a
        ClaimRecentreKeeperFeesResult naming this
        layer's journal entry. A malformed keeper_id, an
        unknown keeper, or zero total claimable
        (including a second claim after payout) raises
        BoundAmmError and mutates and journals nothing
        -- no round is presented, so nothing books. The
        caller receives nothing beyond the named bucket;
        identity is a caller assertion here (section 17:
        the trigger is permissionless and unpaid,
        authentication binds identity to payout
        destination on the rollup, and
        recentre_keeper_claim_due judges the advisory
        cadence gating nothing, so a below-threshold claim
        still applies). Claims never pause during a
        breaker: they price nothing (header)."""
        pool = self._require_pool(
            "claiming re-centring keeper fees from it")
        self._check_keeper_id(keeper_id, required=True)
        try:
            payout = pool.claim_recentre_keeper_fees(keeper_id)
        except amm.AmmError as exc:
            raise BoundAmmError(str(exc)) from exc
        entry = self._append_mirrored(pool.journal[-1])
        return ClaimRecentreKeeperFeesResult(
            keeper_id=keeper_id,
            base_payout_cents=payout[0],
            quote_payout_cents=payout[1],
            journal_seq=entry["seq"],
            entry=copy.deepcopy(entry))

    # -- application (shared by live path and replay) -------------------

    def _booking_context(self, booking_seq):
        entry = self._booking.entries[booking_seq]
        return (entry["breaker_active"], entry["booked_at"])

    def _apply_genesis(self, booking_seq, round_hash, rnd, terms,
                       centre_context):
        rate = _rate_from_round(self._base_currency,
                                self._quote_currency, rnd)
        pool_terms = dict(terms)
        if "recentre_keeper_carve_percent" not in pool_terms:
            # Legacy genesis (section 14): no carve terms
            # journaled here or in the pool, carve 0
            # forever for that pool.
            pool_terms["recentre_keeper_carve_percent"] = None
            pool_terms[
                "recentre_keeper_bounty_cap_quote_cents"] = None
        self._pool = amm.HybridAmm(
            self._base_currency, self._quote_currency,
            oracle_rate_num=rate[0], oracle_rate_den=rate[1],
            **pool_terms)
        self._centre_context = centre_context
        self._centre_swap_fees = self._swap_fees_snapshot()
        pool_entry = self._pool.journal[-1]
        return self._append({
            "kind": "genesis", "pool_id": self._pool_id,
            "base_currency": self._base_currency,
            "quote_currency": self._quote_currency,
            "booking_pin_seq": self._pin_seq,
            "booking_seq": booking_seq, "round_hash": round_hash,
            "oracle_rate_num": rate[0], "oracle_rate_den": rate[1],
            **terms, "genesis_shares": pool_entry["genesis_shares"],
            "pool_journal_seq": pool_entry["seq"]})

    def _swap_fees_snapshot(self):
        fees = self._pool.swap_fee_balances
        return [fees[self._base_currency],
                fees[self._quote_currency]]

    def _judge_recentre(self, rate, breaker_active, now):
        """Section 11 due judgement, from journaled
        inputs only. Returns (judgement, judging fields
        to journal). One path serves the live pre-judge
        in recentre() (rate readable from the presented
        round, breaker_active and now the caller's
        claimed context), the apply-judge in
        _apply_recentre (rate from the booked round,
        context from the booking entry, whose booked_at
        is the live now) and the replay re-judge in
        _load_recentre, so the three cannot drift.
        Every judge input is derived here, none is a
        caller-supplied price: the old centre and
        half-width from the pool, the new rate from the
        round, the centre age as now minus the centre
        booking's booked_at, the booked-during-breaker
        flag from the centre booking's recorded
        context, and the fees guard pair -- fees
        accrued since the centre booking are the pool's
        cumulative swap fees minus the snapshot taken
        at that booking (journaled swaps only; recentre
        dust is not a swap fee and never counts),
        valued in quote cents at the new rate with the
        base leg floored, against the keeper cost taken
        as the genesis bounty cap in quote cents (the
        most this re-centring can pay; a soft trigger
        whose fees since booking do not cover the cap
        is deferred_fees and pays 0, while hard,
        max-age and breaker reasons ignore the guard
        exactly as the judge defines). The judgement
        gates the section 14 payout and, partially,
        the re-centring itself (section 15,
        _refuse_cadence_violation). Keeper identity is
        not judged: a caller assertion."""
        centre_booked_during_breaker, centre_booked_at = \
            self._centre_context
        centre_age_seconds = now - centre_booked_at
        if centre_age_seconds < 0:
            raise BoundAmmError(
                f"booking at {now} is earlier than "
                f"the centre booking at {centre_booked_at}: "
                "a negative centre age is refused, not "
                "clamped")
        fees_now = self._swap_fees_snapshot()
        fees_base = fees_now[0] - self._centre_swap_fees[0]
        fees_quote = fees_now[1] - self._centre_swap_fees[1]
        fees_accrued_quote_cents = fees_quote \
            + fees_base * rate[0] // rate[1]
        keeper_cost_quote_cents = \
            self._pool.recentre_keeper_bounty_cap_quote_cents
        centre_num, centre_den = self._pool.oracle_rate
        try:
            judgement = recentre_policy.judge(
                centre_num, centre_den, rate[0], rate[1],
                self._pool.cl_range_bps, centre_age_seconds,
                breaker_active=breaker_active,
                centre_booked_during_breaker=
                    centre_booked_during_breaker,
                fees_accrued_cents=fees_accrued_quote_cents,
                keeper_cost_cents=keeper_cost_quote_cents)
        except recentre_policy.RecentringPolicyError as exc:
            raise BoundAmmError(str(exc)) from exc
        return judgement, {
            "centre_age_seconds": centre_age_seconds,
            "centre_booked_during_breaker":
                centre_booked_during_breaker,
            "breaker_active": breaker_active,
            "fees_accrued_quote_cents":
                fees_accrued_quote_cents,
            "keeper_cost_quote_cents":
                keeper_cost_quote_cents}

    @staticmethod
    def _refuse_cadence_violation(judgement, breaker_active,
                                  centre_age_seconds):
        """Partial cadence enforcement (DECISIONS.md
        section 15, council option B): raise
        BoundAmmError iff (1) a breaker is claimed and
        the judge reason is breaker_hold -- the centre
        was already booked during this breaker, is
        under an hour old and has not drifted to the
        soft trigger, so a refresh would only extend
        the section 10 one-hour unpause window; or
        (2) no breaker is claimed, the centre age is
        inside the 30-minute minimum interval between
        ordinary re-centrings (section 11) and the
        deviation is below the hard threshold
        min(50 bps, 75% of the half-width) -- covering
        min_interval and not_due inside the interval
        (deferred_fees cannot arise there: the judge
        answers min_interval first). Everything else
        is allowed: due reasons, hard deviation inside
        the interval, breaker_stress, and not_due /
        deferred_fees at or past the interval (LP
        self-service, paying 0). The caller decides
        where the refusal lands: live recentre()
        pre-judges before booking, so the round is
        unburned and nothing is journaled; replay
        refuses the load. No new journal fields: the
        journaled centre_age_seconds, breaker flags,
        fees/cost pair and old/new rates plus the
        genesis half-width recompute both conditions."""
        if breaker_active \
                and judgement.reason == "breaker_hold":
            raise BoundAmmError(
                "re-centring refused by partial cadence "
                "enforcement (DECISIONS.md section 15): "
                "breaker_hold -- the centre was already "
                "booked during this breaker, is "
                f"{centre_age_seconds}s old (under the "
                "one-hour section 10 window) and has not "
                "drifted to the soft trigger; refusing "
                "before booking or journaling anything, "
                "so the round is not burned")
        if not breaker_active \
                and centre_age_seconds \
                < recentre_policy.MIN_INTERVAL_SECONDS \
                and judgement.deviation_bps \
                < judgement.hard_bps:
            raise BoundAmmError(
                "re-centring refused by partial cadence "
                "enforcement (DECISIONS.md section 15): "
                f"centre age {centre_age_seconds}s is "
                "inside the 30-minute minimum interval "
                "between ordinary re-centrings and the "
                f"deviation {judgement.deviation_bps} "
                f"bps is below the hard threshold "
                f"{judgement.hard_bps} bps "
                f"(judge reason {judgement.reason}); "
                "refusing before booking or journaling "
                "anything, so the round is not burned")

    def _apply_recentre(self, booking_seq, round_hash, rnd,
                        centre_context, keeper_id=None,
                        legacy=False):
        rate = _rate_from_round(self._base_currency,
                                self._quote_currency, rnd)
        if legacy:
            # Pre-section-14 entry: no keeper, no due
            # judgement, payout 0, bucket preserved. The
            # pool's internal apply writes the legacy
            # shape the stored journal carries.
            pool_entry = self._pool._apply_recentre(
                *rate, legacy=True)
            judging = {}
        else:
            # Judged before the pool mutates, from the
            # old centre and its booking snapshot.
            # Enforcement is not re-checked here: live
            # recentre() pre-judged before booking and
            # _load_recentre checks before applying, so
            # this shared apply path stays the one place
            # a booked round becomes a centre.
            judgement, judging = self._judge_recentre(
                rate, centre_context[0], centre_context[1])
            pool_entry = self._pool.recentre(
                *rate, keeper_id=keeper_id,
                keeper_due_reason=judgement.reason)
        if legacy or judgement.due:
            self._centre_context = centre_context
            self._centre_swap_fees = self._swap_fees_snapshot()
        # else M12: non-due centre moves but age/fees clocks
        # stay, so max_age/bounty cannot be griefed away.
        body = {k: v for k, v in pool_entry.items()
                if k not in ("seq", "prev_hash", "entry_hash")}
        return self._append({
            **body, **judging, "booking_seq": booking_seq,
            "round_hash": round_hash,
            "pool_journal_seq": pool_entry["seq"]})

    def _append_mirrored(self, pool_entry, extra=None):
        """Mirror one pool transition (swap, deposit,
        withdraw or LP/insurance fee claim) into this
        journal: the pool entry's amounts verbatim plus
        the pool journal seq it consumed, so the two
        journals stay 1:1 and
        replay recomputes every amount from the pool."""
        body = {k: v for k, v in pool_entry.items()
                if k not in ("seq", "prev_hash", "entry_hash")}
        return self._append({**body, **(extra or {}),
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
        if type(data["version"]) is not int \
                or data["version"] != BOUND_AMM_VERSION \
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
        bound._centre_context = None
        bound._centre_swap_fees = None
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
        if not _strict_equal(data["amm"], replayed):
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
        if fields is None or set(raw) not in fields:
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
            elif entry["kind"] == "swap":
                self._load_swap(entry)
            elif entry["kind"] == "deposit":
                self._load_deposit(entry)
            elif entry["kind"] == "withdraw":
                self._load_withdraw(entry)
            elif entry["kind"] == "claim_lp_fees":
                self._load_claim_lp_fees(entry)
            elif entry["kind"] == \
                    "claim_recentre_keeper_fees":
                self._load_claim_recentre_keeper_fees(entry)
            else:
                self._load_claim_insurance_fees(entry)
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
        return booking_entry

    def _check_derived_breaker(self, booking_entry):
        # Replay: the stored booking context must equal the
        # breaker derived from signed rounds before it plus
        # its own round (audit P0-4); a journal built on a
        # lied-about breaker does not load. Legacy journals
        # whose breaker was honestly recorded from a real
        # crash round in the ledger still recompute.
        derived = self._booking.derived_breaker_active(
            booking_entry["booked_at"],
            vault_id=self._pool_id,
            candidate_round=booking_entry["round"],
            before_seq=booking_entry["seq"])
        if booking_entry["breaker_active"] != derived:
            raise BoundAmmError(
                "stored booking breaker_active does not "
                "recompute from signed rounds in the ledger: "
                "the breaker context was asserted, not derived")

    def _load_genesis(self, entry, booked, consumed):
        if self._pool is not None or self._journal:
            raise BoundAmmError(
                "stored journal has a genesis that is not first")
        booking_entry = self._consume(entry, booked, consumed)
        self._check_derived_breaker(booking_entry)
        terms = {name: entry[name] for name in (
            "cl_base_cents", "cl_quote_cents", "cl_range_bps",
            "ss_base_cents", "ss_quote_cents", "ss_amplification",
            "genesis_lp_holder")}
        if "recentre_keeper_carve_percent" in entry:
            # Current genesis: carve terms replay as
            # themselves. A legacy genesis omits them
            # and carves 0 forever (section 14).
            terms["recentre_keeper_carve_percent"] = \
                entry["recentre_keeper_carve_percent"]
            terms["recentre_keeper_bounty_cap_quote_cents"] = \
                entry[
                    "recentre_keeper_bounty_cap_quote_cents"]
        self._apply_genesis(
            entry["booking_seq"], entry["round_hash"],
            booking_entry["round"], terms,
            (booking_entry["breaker_active"],
             booking_entry["booked_at"]))

    def _load_recentre(self, entry, booked, consumed):
        if self._pool is None:
            raise BoundAmmError(
                "stored recentre before any genesis")
        booking_entry = self._consume(entry, booked, consumed)
        self._check_derived_breaker(booking_entry)
        if "keeper_id" in entry:
            # Replay re-judges eligibility from the
            # journaled inputs and recomputes the bounty;
            # a forged reason, judging input or payout
            # fails the entry comparison even rechained.
            # Partial cadence enforcement (section 15)
            # is re-judged on the same inputs: a forged
            # or rechained current-shape entry a live
            # recentre() would have refused fails load.
            # Legacy pre-section-14 entries below are
            # exempt -- they predate the judgement
            # itself and load keeper None as before.
            self._check_keeper_id(entry["keeper_id"])
            rate = _rate_from_round(
                self._base_currency, self._quote_currency,
                booking_entry["round"])
            judgement, _judging = self._judge_recentre(
                rate, booking_entry["breaker_active"],
                booking_entry["booked_at"])
            self._refuse_cadence_violation(
                judgement, booking_entry["breaker_active"],
                booking_entry["booked_at"]
                - self._centre_context[1])
            self._apply_recentre(
                entry["booking_seq"], entry["round_hash"],
                booking_entry["round"],
                (booking_entry["breaker_active"],
                 booking_entry["booked_at"]),
                keeper_id=entry["keeper_id"])
            return
        # Legacy entry: keeper None, payout 0.
        self._apply_recentre(
            entry["booking_seq"], entry["round_hash"],
            booking_entry["round"],
            (booking_entry["breaker_active"],
             booking_entry["booked_at"]), legacy=True)

    def _load_swap(self, entry):
        if self._pool is None:
            raise BoundAmmError("stored swap before any genesis")
        if "breaker_active" in entry and entry["now"] is None:
            # No recorded time: the live gate already judged
            # it (a derived trigger would have required now),
            # and later ledger rounds must not retroactively
            # pause it. A breaker swap without now is forged.
            if entry["breaker_active"] is not False:
                raise BoundAmmError(
                    "stored swap claims a breaker without now")
            priced = self._pool.swap(
                entry["direction"], entry["amount_in_cents"],
                min_amount_out_cents=
                entry["min_amount_out_cents"])
            self._append_mirrored(
                priced.entry,
                {"breaker_active": False, "now": None})
            return
        if "breaker_active" in entry:
            # Re-judge the section 10 gate from the recorded
            # context against the centre booking consumed so
            # far: a swap recorded during a breaker on a
            # centre no stress round booked does not load.
            self.swap(entry["direction"],
                      entry["amount_in_cents"],
                      min_amount_out_cents=
                      entry["min_amount_out_cents"],
                      breaker_active=entry["breaker_active"],
                      now=entry["now"])
            return
        priced = self._pool.swap(
            entry["direction"], entry["amount_in_cents"],
            min_amount_out_cents=entry["min_amount_out_cents"])
        self._append_mirrored(priced.entry)

    def _load_deposit(self, entry):
        if self._pool is None:
            raise BoundAmmError("stored deposit before any genesis")
        if "breaker_active" in entry and entry["now"] is None:
            if entry["breaker_active"] is not False:
                raise BoundAmmError(
                    "stored deposit claims a breaker without now")
            self._pool.deposit(entry["holder"],
                               entry["base_cents"],
                               entry["quote_cents"])
            self._append_mirrored(
                self._pool.journal[-1],
                {"breaker_active": False, "now": None})
            return
        if "breaker_active" in entry:
            self.deposit(entry["holder"], entry["base_cents"],
                         entry["quote_cents"],
                         breaker_active=entry["breaker_active"],
                         now=entry["now"])
            return
        self._pool.deposit(entry["holder"], entry["base_cents"],
                           entry["quote_cents"])
        self._append_mirrored(self._pool.journal[-1])

    def _load_withdraw(self, entry):
        if self._pool is None:
            raise BoundAmmError(
                "stored withdraw before any genesis")
        self._pool.withdraw(entry["holder"], entry["shares"])
        self._append_mirrored(self._pool.journal[-1])

    def _load_claim_lp_fees(self, entry):
        if self._pool is None:
            raise BoundAmmError(
                "stored claim_lp_fees before any genesis")
        self._pool.claim_lp_fees(entry["holder"])
        self._append_mirrored(self._pool.journal[-1])

    def _load_claim_insurance_fees(self, entry):
        if self._pool is None:
            raise BoundAmmError(
                "stored claim_insurance_fees before any "
                "genesis")
        self._pool.claim_insurance_fees()
        self._append_mirrored(self._pool.journal[-1])

    def _load_claim_recentre_keeper_fees(self, entry):
        if self._pool is None:
            raise BoundAmmError(
                "stored claim_recentre_keeper_fees before "
                "any genesis")
        self._pool.claim_recentre_keeper_fees(
            entry["keeper_id"])
        self._append_mirrored(self._pool.journal[-1])
