# SFD Phase 2 SATBRL oracle leg prototype (WHITEPAPER.md
# section 3.5, ROADMAP.md Phase 2: "Add SATBRL next").
#
# The section 3.5 rule is short: PTAX fixes the amount owed; a
# live quote moves the money. So this leg carries two prices and
# never mixes them:
#
#   - Settlement/roll price: derived BTC/BRL = attested BTC/USD
#     (the 1-hour TWAP cents of the oracle round) x the PTAX
#     USD/BRL midpoint (DECISIONS.md section 20).
#     PTAX is the Banco Central do Brasil daily reference rate
#     (Resolution BCB 45/2020: four 2-minute polls of accredited
#     dealers at random starts inside the 10:00-13:10 Brasilia
#     windows, two highest and two lowest quotes dropped on each
#     side, the day's PTAX the average of the four polls,
#     published about 13:05). Brazilian-real NDFs settle in cash
#     against PTAX; SATBRL vaults follow that precedent.
#   - Mint/redeem price between fixings: the live BTC/BRL spot
#     median of the exchange set (1% outlier discard, the BTC-leg
#     rule of whitepaper section 5, reused from oracle.py).
#
# The two prices cross-check each other: if the PTAX-derived
# BTC/BRL and the live spot median diverge by more than the
# section 5 cross threshold (0.5%, oracle.CROSS_TOL_BPS), the
# leg halts whole -- no price is selected from a halted leg,
# mirroring build_round's halt style in oracle.py. The halt
# comparison is exact integer arithmetic (cross-multiplied), so
# a divergence of exactly 50 bps does not halt and one cent
# beyond it does; no float decides the boundary.
#
# Oracle diversity review (the ROADMAP Phase 2 item this slice
# records; design review, not a live-feed measurement -- no
# feed is wired here and no network call is made):
#
#   - What counts as independent: the PTAX leg is a trimmed
#     dealer poll run by the central bank, a different
#     construction from exchange order books, so PTAX and the
#     live BTC/BRL venues are independent of each other. Live
#     venues count once per distinct operator; two brands or
#     two pairs under one operator are one source. An
#     aggregator that republishes PTAX is not a second PTAX
#     source, and an aggregator that republishes an exchange
#     print is not a second venue (the same exclusion oracle.py
#     applies to ECB aggregators). This module counts distinct
#     source names; it cannot verify corporate independence --
#     the caller naming the venues carries that duty, and
#     naming one operator three times fakes diversity the
#     module cannot see. That is an honest limit, recorded.
#   - Why PTAX alone is insufficient for mint/redeem: PTAX is
#     a daily average of morning polls, published about 13:05
#     Brasilia time. Nobody transacts at it. Executing
#     mint/redeem at it intraday -- or on a weekend, when the
#     freshest fix is Friday's -- hands the counterparty a
#     stale-price arbitrage against live BTC. It is the right
#     number to write into a contract (settlement/roll) and
#     the wrong number to execute at (section 3.5).
#   - Residual risks: (a) publication lag -- a settlement
#     priced before about 13:05 Brasilia time necessarily uses
#     the previous business day's fix; which fix a given
#     settlement date binds to is a wiring rule this prototype
#     does not set. (b) Weekend/holiday gap -- PTAX is
#     business-day only, so the settlement fix can be several
#     calendar days old while BTC trades through the gap; the
#     cross-divergence halt is the guard, and it will halt
#     more often exactly when BTC moves over a weekend (that
#     is the halt working, but it means weekend settlement
#     liveness is not promised). (c) Single-fix surface -- one
#     central-bank fix is one methodology and one publisher;
#     the dealer-poll trimming (Res. BCB 45/2020) resists a
#     single dealer's quote, but a methodology change or a
#     publication failure at the publisher has no second fix
#     to fall back to, unlike the EUR leg's live feeds beside
#     the ECB reference. The live-spot cross-check detects a
#     wrong fix; it does not replace it. (d) PTAX is published
#     as buy and sell rates (the dealers' average price for
#     buying dollars, and for selling them; Res. BCB
#     45/2020 arts. 1-4). DECIDED 2026-12-17 by the internal
#     council (DECISIONS.md section 20): the leg binds to
#     the exact midpoint of the two sides. Neither vault
#     party is a dealer buying or selling dollars at the
#     fix -- the user is owed a fixed BRL amount and the
#     hedge provider takes the residual -- so either side
#     alone would hand one party a systematic half-spread
#     rent at every settle/roll (about 0.6 bps at the
#     section 3.5 average 0.012% buy/sell gap). Both sides
#     are therefore required inputs, named separately; a
#     missing side, an inverted pair (buy above sell) or
#     the old single ambiguous micro value refuses by name,
#     never a silent fallback to one side.
#
# Inference vs measured: the rates in the tests and in
# simulate.py are the section 3.5 researched December 2026
# design rates (BTC/USD 90,000, USD/BRL 5.68), not live
# quotes. The 1% spot discard and 0.5% cross halt are borrowed
# from the BTC/EUR legs; that they transfer to BTC/BRL venue
# spreads is inference -- no BRL venue spread has been
# measured here. The PTAX freshness bound below is a design
# choice, labelled as such where it is defined.
#
# Pure module: nothing journals, nothing signs, no network.
# Wired into the attestation round (oracle.build_round and
# attestation_v2.build_round_v2 carry the leg as the round's
# optional "brl_leg" field when PTAX and live spot inputs are
# supplied, sign/verify cover and judge it field by field,
# and a BRL halt halts the round like a EUR halt; rounds
# without BRL inputs are byte-identical to their prior shape)
# and consumed by the emulated engine (prototype/engine.py
# selects mint/redeem at the live price and gap-settle/roll/
# roll-check at the PTAX-derived settlement price through
# select_price_cents, refusing a leg-less BRL round before
# booking), and by the lifecycle ledger (prototype/lifecycle.py
# carries BRL in CURRENCIES, tag 0x42 matching the Rust
# Currency::Brl, mint P0 at the live price and settle/roll at
# the PTAX fix, refusing a leg-less BRL round before
# journaling; 2026-12-17). Both sides now have feed
# adapters wired into the attest CLI (`attest
# --with-brl`, 2026-12-17): ptax_feed.py (BCB Olinda
# OData CotacaoDolarDia, Decimal-exact micro conversion,
# closing-bulletin refusals, bounded walk back over
# no-fix days) and btc_brl_feed.py (three live BTC/BRL
# venues -- exactly this leg's minimum, so one venue
# failure halts the leg; fixture-tested against the
# researched contracts, no live response fetched yet).
# A Signet SATBRL vault remains pending. Signet/test
# design only. No mainnet, no token, no real funds.

import datetime
import math

from oracle import BTC_DISCARD_TOL, CROSS_TOL_BPS, median_discard

# Live BTC/BRL spot venues: at least 3 distinct operators,
# mirroring MIN_BTC_SOURCES on the BTC/USD leg. The PTAX leg
# is required on top of the spot set, never counted inside it
# (it is the reference anchor, as the ECB leg is for EUR/USD).
MIN_BTC_BRL_SOURCES = 3
# PTAX is published on business days only, so the freshest fix
# can legitimately be several calendar days old (a Friday fix
# still in force on Monday is 3 days old; a holiday stretch
# makes it older). DESIGN CHOICE, not a calendar fact: this
# bound mirrors the ECB leg's 7 days (oracle.ECB_MAX_AGE_DAYS)
# and no Brazilian holiday calendar is encoded or invented
# here. Before launch the bound must be re-derived from the
# BCB publication calendar; until then anything older than
# this is treated as a stuck or replayed feed, not a fix.
PTAX_MAX_AGE_DAYS = 7

_SETTLEMENT_PURPOSES = ("settlement", "roll")
_LIVE_PURPOSES = ("mint", "redeem")


def _is_positive_int(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value > 0


def _ptax_pair_failure(buy_micro, sell_micro):
    """Named failure for a PTAX buy/sell pair, else None.

    Both sides are required (DECISIONS.md section 20): the
    midpoint is only defined by the pair, so a missing side
    is not a price, and an inverted pair (buy above sell)
    is not a dealer market -- it is a swapped or corrupted
    feed, refused rather than averaged into plausibility.
    """
    for label, value in (("ptax_buy_usd_brl_micro", buy_micro),
                         ("ptax_sell_usd_brl_micro", sell_micro)):
        if value is None:
            return f"{label} missing (both PTAX sides are required)"
        if not _is_positive_int(value):
            return f"{label} {value!r} is not a positive integer"
    if buy_micro > sell_micro:
        return (f"PTAX buy {buy_micro} is above sell {sell_micro} "
                "(inverted pair; refusing to average a swapped "
                "or corrupted feed)")
    return None


def derived_btc_brl_cents(btc_usd_cents, ptax_buy_usd_brl_micro,
                          ptax_sell_usd_brl_micro):
    """BTC/BRL centavos = BTC/USD cents x PTAX midpoint, exact.

    Each PTAX side is carried in micro-units (5.68 =
    5_680_000), the eur_usd_micro convention of oracle.py.
    The midpoint is never rounded to a micro first: the
    settlement price is btc_usd_cents x (buy + sell) /
    2_000_000 in integers only -- no float in the derived
    price path -- rounding half to even at the centavo, the
    rounding derived_btc_eur_cents gets from round(). An
    odd buy+sell sum is an exact half-micro midpoint and
    prices as one. At the section 3.5 design rates (buy
    5.679660, sell 5.680340, midpoint 5.68 exactly):
    9_000_000 x 11_360_000 / 2_000_000 = 51_120_000
    centavos = R$ 511,200 exactly.
    """
    if not _is_positive_int(btc_usd_cents):
        raise ValueError(
            f"btc_usd_cents {btc_usd_cents!r} is not a positive integer")
    failure = _ptax_pair_failure(ptax_buy_usd_brl_micro,
                                 ptax_sell_usd_brl_micro)
    if failure:
        raise ValueError(failure)
    quotient, remainder = divmod(
        btc_usd_cents
        * (ptax_buy_usd_brl_micro + ptax_sell_usd_brl_micro),
        2_000_000)
    if remainder > 1_000_000 or (remainder == 1_000_000
                                 and quotient % 2 == 1):
        quotient += 1
    return quotient


def ptax_reference_failure(ptax_date, at_epoch):
    """Failure string if `ptax_date` is not a plausible fresh
    PTAX fixing date at `at_epoch`, else None. The PTAX twin
    of oracle.ecb_reference_failure: a stale, undated or
    future fix is not the section 3.5 settlement anchor,
    however fresh the live spot beside it is. One day of
    future slack covers the Brasilia/UTC date line;
    PTAX_MAX_AGE_DAYS is the labelled design choice above."""
    if not isinstance(ptax_date, str):
        return f"ptax_date {ptax_date!r} is not a date string"
    try:
        parsed = datetime.date.fromisoformat(ptax_date)
    except ValueError:
        return f"ptax_date {ptax_date!r} is not a YYYY-MM-DD date"
    if parsed.isoformat() != ptax_date:
        return f"ptax_date {ptax_date!r} is not canonical YYYY-MM-DD"
    at_date = datetime.datetime.fromtimestamp(
        at_epoch, datetime.timezone.utc).date()
    age_days = (at_date - parsed).days
    if age_days < -1:
        return (f"ptax_date {ptax_date} is {-age_days} days "
                "in the future")
    if age_days > PTAX_MAX_AGE_DAYS:
        return (f"ptax_date {ptax_date} is {age_days} days old, "
                f"over the {PTAX_MAX_AGE_DAYS}-day PTAX freshness "
                "bound (business-day publication explains a "
                "weekend/holiday gap, not this)")
    return None


def cross_divergence_exceeds(derived_cents, live_cents):
    """True if |live - derived| exceeds CROSS_TOL_BPS of the
    derived settlement price. Exact integer comparison:
    |live - derived| x 10_000 > CROSS_TOL_BPS x derived.
    Exactly at the threshold does not exceed it, mirroring
    build_round's strict > halt."""
    return abs(live_cents - derived_cents) * 10_000 \
        > CROSS_TOL_BPS * derived_cents


def build_brl_leg(*, btc_usd_cents, ptax_buy_usd_brl_micro,
                  ptax_sell_usd_brl_micro, ptax_date,
                  btc_brl_spot_prices, now):
    """Build one SATBRL oracle leg; returns (leg, halt_reasons).

    A non-empty halt_reasons means: select no price from this
    leg; record it. Precondition failures (missing PTAX leg,
    stale fix, too few or malformed spot sources) return
    (None, halts); a built leg that then fails the discard or
    cross-divergence check returns (leg, halts), mirroring
    oracle.build_round. Prices in the leg are integer
    centavos: settlement_btc_brl_cents is the PTAX-midpoint-
    derived fix (both PTAX sides required, DECISIONS.md
    section 20), mint_redeem_btc_brl_cents the live median.
    Spot prices arrive as floats in BRL, the shape the EUR
    legs take; the derived price path is integer-only.
    """
    halts = []
    if not _is_positive_int(btc_usd_cents):
        halts.append(f"btc_usd_cents {btc_usd_cents!r} is not a "
                     "positive integer")
    pair_failure = _ptax_pair_failure(ptax_buy_usd_brl_micro,
                                      ptax_sell_usd_brl_micro)
    if pair_failure:
        halts.append(f"ptax: {pair_failure}")
    ptax_failure = ptax_reference_failure(ptax_date, now)
    if ptax_failure:
        halts.append(f"ptax: {ptax_failure}")
    if not isinstance(btc_brl_spot_prices, dict):
        halts.append("btc_brl spot: prices are not a source dict")
        spot = {}
    else:
        spot = btc_brl_spot_prices
        for name, price in spot.items():
            if not isinstance(name, str) or not name:
                halts.append(f"btc_brl spot: source name {name!r} "
                             "is not a venue name")
            elif isinstance(price, bool) \
                    or not isinstance(price, (int, float)) \
                    or not math.isfinite(price) or price <= 0:
                halts.append(f"btc_brl spot: {name} price "
                             f"{price!r} is not a positive number")
        if len(spot) < MIN_BTC_BRL_SOURCES:
            halts.append(f"btc_brl spot: {len(spot)} sources, "
                         f"need {MIN_BTC_BRL_SOURCES}")
    if halts:
        return None, halts

    live_spot, kept, discarded, fallback = median_discard(
        spot, BTC_DISCARD_TOL)
    if fallback:
        halts.append("median discard emptied the btc_brl spot "
                     "source set (fallback)")
    live_cents = int(round(live_spot * 100))
    derived_cents = derived_btc_brl_cents(
        btc_usd_cents, ptax_buy_usd_brl_micro,
        ptax_sell_usd_brl_micro)
    divergence_bps = abs(live_cents - derived_cents) \
        / derived_cents * 10_000
    if cross_divergence_exceeds(derived_cents, live_cents):
        halts.append(f"cross divergence {divergence_bps:.2f} bps "
                     f"exceeds {CROSS_TOL_BPS} bps halt threshold "
                     "(PTAX-derived vs live BTC/BRL spot)")
    leg = {
        "kind": "sfd_brl_leg",
        "btc_usd_cents": btc_usd_cents,
        "ptax_buy_usd_brl_micro": ptax_buy_usd_brl_micro,
        "ptax_sell_usd_brl_micro": ptax_sell_usd_brl_micro,
        # Twice the midpoint in micro-units (buy + sell), so
        # an odd sum carries the exact half-micro midpoint
        # with no rounding; settlement recomputes from the
        # two sides, and this field must equal their sum.
        "ptax_midpoint_twice_micro": (ptax_buy_usd_brl_micro
                                      + ptax_sell_usd_brl_micro),
        "ptax_date": ptax_date,
        "settlement_btc_brl_cents": derived_cents,
        "mint_redeem_btc_brl_cents": live_cents,
        "cross_divergence_bps": round(divergence_bps, 2),
        "sources": {"btc_brl_spot": kept},
        "discarded": {"btc_brl_spot": discarded},
    }
    return leg, halts


def select_price_cents(leg, purpose, halt_reasons=()):
    """The one price a purpose may use, in centavos.

    Settlement and roll bind to the PTAX-derived fix; mint
    and redeem between fixings execute at the live spot
    median (section 3.5). A halted leg selects nothing, and
    an unknown purpose refuses rather than defaulting to
    either price -- picking the wrong one is exactly the
    stale-price arbitrage the two-price rule exists to stop.
    """
    if halt_reasons:
        raise ValueError(
            f"brl leg is halted ({'; '.join(halt_reasons)}); "
            "no price may be selected")
    if not isinstance(leg, dict) or leg.get("kind") != "sfd_brl_leg":
        raise ValueError("not a brl leg built by build_brl_leg")
    if "ptax_usd_brl_micro" in leg:
        # Pre-section-20 shape: one micro value whose side
        # (buy/sell/midpoint) was never recorded. Reinterpreting
        # it as any side would settle on an ambiguity, so it
        # refuses by name; the round must be rebuilt with both
        # named sides.
        raise ValueError(
            "legacy brl leg carries a single ambiguous "
            "ptax_usd_brl_micro (side unrecorded); refusing -- "
            "rebuild with ptax_buy_usd_brl_micro and "
            "ptax_sell_usd_brl_micro (DECISIONS.md section 20)")
    pair_failure = _ptax_pair_failure(
        leg.get("ptax_buy_usd_brl_micro"),
        leg.get("ptax_sell_usd_brl_micro"))
    if pair_failure:
        raise ValueError(f"brl leg {pair_failure}")
    if leg.get("ptax_midpoint_twice_micro") != (
            leg["ptax_buy_usd_brl_micro"]
            + leg["ptax_sell_usd_brl_micro"]):
        raise ValueError(
            "brl leg ptax_midpoint_twice_micro does not equal "
            "buy + sell (midpoint not the pair's midpoint)")
    if not _is_positive_int(leg.get("btc_usd_cents")) \
            or not _is_positive_int(
                leg.get("settlement_btc_brl_cents")) \
            or leg["settlement_btc_brl_cents"] != \
            derived_btc_brl_cents(
                leg["btc_usd_cents"],
                leg["ptax_buy_usd_brl_micro"],
                leg["ptax_sell_usd_brl_micro"]):
        raise ValueError(
            "brl leg settlement_btc_brl_cents does not recompute "
            "from btc_usd_cents x PTAX midpoint")
    if not _is_positive_int(leg.get("mint_redeem_btc_brl_cents")):
        raise ValueError(
            "brl leg mint_redeem_btc_brl_cents is not a "
            "positive integer")
    if purpose in _SETTLEMENT_PURPOSES:
        return leg["settlement_btc_brl_cents"]
    if purpose in _LIVE_PURPOSES:
        return leg["mint_redeem_btc_brl_cents"]
    raise ValueError(
        f"purpose {purpose!r} is not one of "
        f"{_SETTLEMENT_PURPOSES + _LIVE_PURPOSES}")
