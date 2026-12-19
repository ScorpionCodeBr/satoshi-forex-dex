# SFD Phase 1 single-oracle attestation service (PHASE1_PLAN.md WP3).
#
# One oracle attests both legs of the prototype (WHITEPAPER.md
# section 5, PHASE1_PLAN.md claim 4):
#
#   - BTC/USD: median of Binance/Coinbase/Kraken/Bitstamp (1% outlier
#     discard), settlement price = 1-hour TWAP of per-minute medians.
#   - EUR/USD: median of the ECB daily euro reference rate and two
#     live commercial feeds (Kraken EUR/USD, Bitstamp EUR/USD), 0.5%
#     outlier discard (section 5 cross rule).
#   - BTC/EUR is derived: BTC/USD / EUR/USD. It is never attested
#     directly; instead the direct BTC/EUR spot median (Coinbase/
#     Kraken/Bitstamp) is an independent cross-check. The spot-implied
#     EUR/USD (BTC/USD spot / BTC/EUR spot) must agree with the
#     attested EUR/USD within 0.5%, or the round halts: no signature
#     is issued and the halt is recorded, not overridden (WP3/WP6).
#
# Honest limitation, recorded here and in RUNBOOK.md: the ECB leg is
# a daily reference rate (published ~16:00 CET on business days, "for
# information purposes only"), so the EUR/USD leg cannot be a 1-hour
# TWAP in Phase 1. It is a spot median at round time anchored by the
# ECB reference. The BTC/USD leg is the 1-hour TWAP. A Phase 2
# intraday FX TWAP needs a commercial intraday feed; that is a
# procurement decision, not taken here.
#
# Aggregators that republish central-bank reference rates (Frankfurter,
# open.er-api) were probed 2026-12-11 and deliberately excluded: they
# are not independent of the ECB leg, so counting them would fake
# source diversity.
#
# Phase 2 SATBRL leg (WHITEPAPER.md section 3.5, brl_leg.py): when
# the caller supplies PTAX and live BTC/BRL spot inputs, build_round
# carries the brl_leg.build_brl_leg result as the round's optional
# "brl_leg" field -- PTAX-derived settlement/roll cents kept apart
# from the live spot median mint/redeem executes at -- and a BRL
# halt (stale PTAX, fewer than 3 spot venues, derived-vs-live
# divergence over the 0.5% cross threshold) halts the round exactly
# as a EUR halt does: precondition halts return no round, a built
# leg failing the cross check returns the round unsigned with the
# halt recorded. Without BRL inputs the round and its canonical
# message are byte-identical to the Phase 1 shape. The leg is
# caller-fed: no live PTAX/spot feed is wired here; the leg binds
# to the exact midpoint of the PTAX buy and sell sides, both
# required and named separately (DECISIONS.md section 20), and
# the emulated engine consumes the field per transition
# purpose (prototype/engine.py), as does the lifecycle ledger.
#
# Signet only. No mainnet, no token, no real funds. The oracle never
# holds funds; it only attests prices. One operator key in Phase 1,
# replaced by 5-of-7 FROST in Phase 2; the attestation format is
# threshold-ready (only the signer changes).

import datetime
import hashlib
import json
import math
import os
import re
import statistics
import time
import urllib.request

from bip340 import pubkey_from_secret, schnorr_sign, schnorr_verify

BTC_SOURCES = ("binance", "coinbase", "kraken", "bitstamp")
BTC_EUR_SOURCES = ("coinbase", "kraken", "bitstamp")
EUR_SOURCES = ("ecb", "kraken", "bitstamp")
MIN_BTC_SOURCES = 3       # of 4 (Binance is region-blocked here)
MIN_EUR_SOURCES = 2       # of 3, and the ECB leg must be present
MIN_BTC_EUR_SOURCES = 2   # of 3, for the cross-check
BTC_DISCARD_TOL = 0.01    # 1% (whitepaper section 5, BTC leg)
EUR_DISCARD_TOL = 0.005   # 0.5% (whitepaper section 5, cross leg)
CROSS_TOL_BPS = 50        # 0.5% halt threshold (WP3/WP6)
TWAP_WINDOW_SECONDS = 3600
FRESHNESS_SECONDS = 600
ATTESTATION_VERSION = 1
# The ECB publishes reference rates around 16:00 CET on TARGET
# working days only (closed weekends, 1 Jan, Good Friday, Easter
# Monday, 1 May, 25-26 Dec), so the freshest reference can
# legitimately be several days old: the longest ordinary gap is
# Easter (Thursday's rate still in force Tuesday morning, 5
# calendar days). Seven days covers that with slack; anything
# older means the ECB leg is a stuck or replayed feed, not the
# reference anchor section 5 requires.
ECB_MAX_AGE_DAYS = 7
# Exact writer shape of a signed round (build_round + signature).
# A round carrying extra fields -- a "beneficiary", a second
# price under another name -- is not the artifact the verifier
# was written for, however valid its signature.
ROUND_FIELDS = {
    "version", "kind", "signed_at", "btc_usd_twap_cents",
    "twap_window_seconds", "twap_start", "twap_end",
    "eur_usd_micro", "btc_eur_derived_cents",
    "ecb_reference_date", "cross_divergence_bps", "sources",
    "discarded", "signature",
}
# The only other writer shape: the same round carrying the
# optional Phase 2 SATBRL leg (brl_leg.py). A round with any
# other field set is not a writer artifact, BRL or not.
ROUND_FIELDS_BRL = ROUND_FIELDS | {"brl_leg"}
# Exact writer shape of the nested leg, as build_brl_leg emits
# it; the verifier judges every subfield, not just the
# signature over them.
BRL_LEG_FIELDS = {
    "kind", "btc_usd_cents", "ptax_buy_usd_brl_micro",
    "ptax_sell_usd_brl_micro", "ptax_midpoint_twice_micro",
    "ptax_date", "settlement_btc_brl_cents",
    "mint_redeem_btc_brl_cents", "cross_divergence_bps",
    "sources", "discarded",
}
LEG_SOURCES = {
    "btc_usd_spot": BTC_SOURCES,
    "eur_usd": EUR_SOURCES,
    "btc_eur_spot": BTC_EUR_SOURCES,
}

_URLS = {
    "btc_usd_binance": "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT",
    "btc_usd_coinbase": "https://api.coinbase.com/v2/prices/BTC-USD/spot",
    "btc_usd_kraken": "https://api.kraken.com/0/public/Ticker?pair=XBTUSD",
    "btc_usd_bitstamp": "https://www.bitstamp.net/api/v2/ticker/btcusd",
    "btc_eur_coinbase": "https://api.coinbase.com/v2/prices/BTC-EUR/spot",
    "btc_eur_kraken": "https://api.kraken.com/0/public/Ticker?pair=XBTEUR",
    "btc_eur_bitstamp": "https://www.bitstamp.net/api/v2/ticker/btceur",
    "eur_usd_kraken": "https://api.kraken.com/0/public/Ticker?pair=EURUSD",
    "eur_usd_bitstamp": "https://www.bitstamp.net/api/v2/ticker/eurusd",
    "ecb_daily": "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml",
}
# Endpoint configuration (2026-12-17 company-name sweep): every
# feed URL below is overridable per key through the environment
# (SFD_ORACLE_URL_<KEY>, key upper-cased; candles use
# SFD_ORACLE_CANDLE_URL_<VENUE>), so an operator can point the
# same parsers at mirrors or replacement venues without editing
# code. The defaults stay the real public endpoints and the
# signed-round venue labels stay unchanged on purpose: the labels
# are part of the signed v1 round format (five recorded rounds
# verify against them; renaming would make that evidence fail
# verification or require falsifying signed records), and a
# placeholder default would break the documented live round and
# the Signet roll tooling. That residue is declared, with counts,
# in docs/c7-sweeps-and-closings-2026-12-17.md.
def _env_overrides(defaults, prefix):
    return {key: os.environ.get(prefix + key.upper(), url)
            for key, url in defaults.items()}


_CANDLE_URLS = {
    "kraken": "https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=1",
    "coinbase": "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=60",
    "bitstamp": "https://www.bitstamp.net/api/v2/ohlc/btcusd/?step=60&limit={limit}",
}


_URLS = _env_overrides(_URLS, "SFD_ORACLE_URL_")
_CANDLE_URLS = _env_overrides(_CANDLE_URLS, "SFD_ORACLE_CANDLE_URL_")

# The feed read is bounded and pinned to the venue asked: it used
# to follow redirects and read the body unbounded, so a 30x to
# another host serving a plausible print attested under the named
# venue, and a 5 MiB body was buffered whole before any parser ran
# (both reproduced 2026-12-14). Live bodies measured that day: the
# largest is the Kraken 1-minute OHLC at 57,176 bytes, tickers and
# the ECB daily XML are under 2 KiB, and none of the venues
# redirects. Redirects now refuse (the source counts as failed,
# never as a price), the final URL must be the URL asked, and the
# body is chunk-read under a 1 MiB cap and a total deadline (the
# socket timeout alone is per-recv, so a slow-drip could hold the
# round open indefinitely). Invalid UTF-8 refuses (strict decode).
MAX_RESPONSE_BYTES = 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _http_get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "sfd-oracle/0.2"})
    deadline = time.monotonic() + timeout
    with _OPENER.open(req, timeout=timeout) as resp:
        if resp.geturl() != url:
            raise ValueError(
                f"feed answered from {resp.geturl()!r}, not {url!r}; "
                "refusing")
        chunks, total = [], 0
        while True:
            if time.monotonic() > deadline:
                raise ValueError(
                    f"feed body exceeded {timeout}s total; refusing "
                    "a slow-drip answer")
            chunk = resp.read1(8192) if hasattr(resp, "read1") \
                else resp.read(8192)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_RESPONSE_BYTES:
                raise ValueError(
                    f"feed body over {MAX_RESPONSE_BYTES} bytes; "
                    "refusing")
            chunks.append(chunk)
    return b"".join(chunks).decode("utf-8")


def strict_json_loads(text, what="feed payload"):
    """Parse JSON refusing duplicate names and non-JSON constants.

    Python's default parser is last-wins on duplicate object
    names and accepts NaN/Infinity (RFC 8259 section 4 leaves
    duplicate behaviour unpredictable). At the feed boundary
    that is not cosmetic: a ticker carrying "last" twice read
    whichever price came second, and {"last": NaN} parsed to a
    NaN price that poisoned the median into a NaN fallback
    (both reproduced 2026-12-13). An ambiguous or non-JSON
    payload is a failed source, never a price. The same strict
    load guards the oracle key file and `attest verify`, so a
    file the lifecycle CLI refuses cannot verify OK here.
    """
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(
                    f"{what} carries duplicate key {key!r}; "
                    "refusing an ambiguous record")
            obj[key] = value
        return obj

    def no_constants(name):
        raise ValueError(
            f"{what} carries non-JSON constant {name}; refusing")

    try:
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants)
    except ValueError as exc:
        if "duplicate key" in str(exc) or "non-JSON" in str(exc):
            raise
        raise ValueError(f"{what} is not valid JSON: {exc}") from exc
    except RecursionError as exc:  # deep nesting is a bad payload
        raise ValueError(f"{what} is not valid JSON: {exc}") from exc


def _http_get_json(url, timeout=15):
    return strict_json_loads(_http_get(url, timeout))


# --- Pure parsers (fixture-tested offline) ---------------------------

def parse_ecb_daily(xml_text):
    """(date, eur_usd) from the ECB eurofxref-daily.xml text.

    The rate is USD per 1 EUR, exactly the EUR/USD convention used
    here. Raises ValueError if the USD cube or its date is absent --
    never guess a reference rate.
    """
    dates = re.findall(r"<Cube time='(\d{4}-\d{2}-\d{2})'>", xml_text)
    rates = re.findall(r"<Cube currency='USD' rate='([0-9.]+)'/>",
                       xml_text)
    if len(dates) != 1 or len(rates) != 1:
        # Zero cubes is a missing reference rate; two is an
        # ambiguous one (the regex used to keep the first USD
        # cube silently, the XML twin of a duplicate JSON key).
        # Either way: never guess a reference rate.
        raise ValueError(
            f"ECB daily XML carries {len(dates)} dated cubes and "
            f"{len(rates)} USD cubes; refusing an ambiguous "
            "reference rate")
    return dates[0], float(rates[0])


def parse_kraken_ticker(data, pair_key):
    return float(data["result"][pair_key]["c"][0])


def parse_coinbase_spot(data):
    return float(data["data"]["amount"])


def parse_bitstamp_ticker(data):
    return float(data["last"])


# --- Live fetchers (failures logged per source, never fatal alone) ---

def fetch_btc_usd_spot():
    prices, errors = {}, {}
    fetchers = {
        "binance": lambda: float(_http_get_json(_URLS["btc_usd_binance"])["price"]),
        "coinbase": lambda: parse_coinbase_spot(_http_get_json(_URLS["btc_usd_coinbase"])),
        "kraken": lambda: parse_kraken_ticker(_http_get_json(_URLS["btc_usd_kraken"]), "XXBTZUSD"),
        "bitstamp": lambda: parse_bitstamp_ticker(_http_get_json(_URLS["btc_usd_bitstamp"])),
    }
    for source, fn in fetchers.items():
        try:
            prices[source] = fn()
        except Exception as exc:  # noqa: BLE001 - logged, not fatal
            errors[source] = str(exc)
    return prices, errors


def fetch_btc_eur_spot():
    prices, errors = {}, {}
    fetchers = {
        "coinbase": lambda: parse_coinbase_spot(_http_get_json(_URLS["btc_eur_coinbase"])),
        "kraken": lambda: parse_kraken_ticker(_http_get_json(_URLS["btc_eur_kraken"]), "XXBTZEUR"),
        "bitstamp": lambda: parse_bitstamp_ticker(_http_get_json(_URLS["btc_eur_bitstamp"])),
    }
    for source, fn in fetchers.items():
        try:
            prices[source] = fn()
        except Exception as exc:  # noqa: BLE001
            errors[source] = str(exc)
    return prices, errors


def fetch_eur_usd():
    """Returns (prices, errors, ecb_date). ecb_date is None if the ECB
    leg failed; the round then halts (the reference anchor is required)."""
    prices, errors, ecb_date = {}, {}, None
    try:
        ecb_date, prices["ecb"] = parse_ecb_daily(_http_get(_URLS["ecb_daily"]))
    except Exception as exc:  # noqa: BLE001
        errors["ecb"] = str(exc)
    fetchers = {
        "kraken": lambda: parse_kraken_ticker(_http_get_json(_URLS["eur_usd_kraken"]), "ZEURZUSD"),
        "bitstamp": lambda: parse_bitstamp_ticker(_http_get_json(_URLS["eur_usd_bitstamp"])),
    }
    for source, fn in fetchers.items():
        try:
            prices[source] = fn()
        except Exception as exc:  # noqa: BLE001
            errors[source] = str(exc)
    return prices, errors, ecb_date


def fetch_candles(source, minutes=90):
    """1-minute BTC/USD candle closes, sorted (ts, close)."""
    if source == "kraken":
        rows = _http_get_json(_CANDLE_URLS[source])["result"]["XXBTZUSD"]
        return sorted((int(r[0]), float(r[4])) for r in rows)[-minutes:]
    if source == "coinbase":
        data = _http_get_json(_CANDLE_URLS[source])
        return sorted((int(r[0]), float(r[4])) for r in data)[-minutes:]
    if source == "bitstamp":
        rows = _http_get_json(_CANDLE_URLS[source].format(limit=minutes + 10))["data"]["ohlc"]
        return sorted((int(r["timestamp"]), float(r["close"])) for r in rows)[-minutes:]
    raise ValueError(f"no candle fetcher for source: {source}")


def fetch_minute_medians(minutes=90):
    """Per-minute median BTC/USD from candle closes (3 sources;
    Binance is region-blocked in this environment)."""
    by_source = {}
    for source in ("kraken", "coinbase", "bitstamp"):
        try:
            by_source[source] = dict(fetch_candles(source, minutes))
        except Exception:  # noqa: BLE001 - missing source = skipped minutes
            by_source[source] = {}
    stamps = sorted({ts for rows in by_source.values() for ts in rows})
    samples = []
    for ts in stamps:
        present = {s: rows[ts] for s, rows in by_source.items() if ts in rows}
        if len(present) < MIN_BTC_SOURCES:
            continue
        price, _, _, _ = median_discard(present, BTC_DISCARD_TOL)
        samples.append((ts, price))
    return samples


# --- Pure math --------------------------------------------------------

def median_discard(prices, tol):
    """Median + outlier discard (whitepaper section 5).

    Returns (price, kept, discarded, fallback). Discard is strict
    (> tol from the median of all present). If the discard empties
    the set, fall back to the unfiltered median and flag it -- the
    caller must log that, not treat it as a clean round.
    """
    if not prices:
        raise ValueError("at least one source price is required")
    median = statistics.median(prices.values())
    kept = {s: v for s, v in prices.items() if abs(v - median) / median <= tol}
    discarded = sorted(set(prices) - set(kept))
    if not kept:
        return median, [], discarded, True
    return statistics.median(kept.values()), sorted(kept), discarded, False


def twap(samples, start, end):
    """Trapezoid TWAP over [start, end]; samples must cover it."""
    if end <= start:
        raise ValueError("TWAP window must be non-empty")
    if not samples or samples[0][0] > start or samples[-1][0] < end:
        raise ValueError("sample series does not cover the TWAP window")

    def price_at(ts):
        if ts <= samples[0][0]:
            return samples[0][1]
        if ts >= samples[-1][0]:
            return samples[-1][1]
        for (t0, p0), (t1, p1) in zip(samples, samples[1:], strict=False):
            if t0 <= ts <= t1:
                return p1 if t1 == t0 else p0 + (p1 - p0) * (ts - t0) / (t1 - t0)
        return samples[-1][1]

    points = [(start, price_at(start))]
    points += [(ts, p) for ts, p in samples if start < ts < end]
    points.append((end, price_at(end)))
    area = sum((t1 - t0) * (p0 + p1) / 2
               for (t0, p0), (t1, p1) in zip(points, points[1:], strict=False))
    return area / (end - start)


def latest_full_window(samples, window_seconds=TWAP_WINDOW_SECONDS):
    """Latest fully covered per-minute window, or None."""
    if not samples:
        return None
    step = 60
    needed = window_seconds // step + 1
    by_ts = dict(samples)
    end = samples[-1][0] - (samples[-1][0] % step)
    while end - window_seconds >= samples[0][0]:
        start = end - window_seconds
        window = [(ts, by_ts[ts]) for ts in range(start, end + 1, step)
                  if ts in by_ts]
        if len(window) == needed:
            return start, end, window
        end -= step
    return None


def derived_btc_eur_cents(btc_usd_cents, eur_usd_micro):
    """BTC/EUR euro-cents = BTC/USD cents / EUR/USD, rounded."""
    return int(round(btc_usd_cents * 1_000_000 / eur_usd_micro))


def cross_divergence_bps(eur_usd, btc_usd_spot, btc_eur_spot):
    """|spot-implied EUR/USD - attested EUR/USD| in bps of attested."""
    implied = btc_usd_spot / btc_eur_spot
    return abs(implied - eur_usd) / eur_usd * 10_000


# --- Round building, signing, verification ----------------------------

def ecb_reference_failure(ecb_date, at_epoch):
    """Failure string if `ecb_date` is not a plausible fresh ECB
    reference date at `at_epoch`, else None. The date was carried
    in the round but never judged: a validly signed round anchored
    to a 2015 reference (or to null, or to "not-a-date") verified
    clean, so a stuck ECB feed would have kept signing rounds on
    an anchor nobody checked. One day of future slack covers the
    CET/UTC date line; ECB_MAX_AGE_DAYS covers TARGET closures."""
    if not isinstance(ecb_date, str):
        return f"ecb_reference_date {ecb_date!r} is not a date string"
    try:
        parsed = datetime.date.fromisoformat(ecb_date)
    except ValueError:
        return f"ecb_reference_date {ecb_date!r} is not a YYYY-MM-DD date"
    if parsed.isoformat() != ecb_date:
        return f"ecb_reference_date {ecb_date!r} is not canonical YYYY-MM-DD"
    at_date = datetime.datetime.fromtimestamp(
        at_epoch, datetime.timezone.utc).date()
    age_days = (at_date - parsed).days
    if age_days < -1:
        return (f"ecb_reference_date {ecb_date} is {-age_days} days "
                "in the future")
    if age_days > ECB_MAX_AGE_DAYS:
        return (f"ecb_reference_date {ecb_date} is {age_days} days old, "
                f"over the {ECB_MAX_AGE_DAYS}-day ECB freshness bound "
                "(TARGET closures explain at most the Easter gap)")
    return None


def _brl_leg_module():
    # Lazy: brl_leg imports this module's constants and
    # median_discard, so a top-level import here would be
    # circular. The leg is only needed when BRL inputs are
    # supplied or a presented round carries one.
    import brl_leg
    return brl_leg


def build_round(*, btc_usd_twap, twap_start, twap_end, btc_usd_spot_prices,
                btc_eur_spot_prices, eur_usd_prices, ecb_date, now=None,
                ptax_buy_usd_brl_micro=None,
                ptax_sell_usd_brl_micro=None, ptax_date=None,
                btc_brl_spot_prices=None):
    """Build one unsigned oracle round; returns (round, halt_reasons).

    A non-empty halt_reasons means: do not sign, do not settle on
    this round; record it. Prices are integers in the round:
    BTC/USD and BTC/EUR in cents, EUR/USD in micro-units (1.08 =
    1_080_000), divergence in bps rounded to 2 decimals.

    The SATBRL inputs are optional and all-or-nothing in effect:
    supplying any of ptax_buy_usd_brl_micro and
    ptax_sell_usd_brl_micro (the two PTAX USD/BRL sides in
    micro-units; the leg binds to their exact midpoint,
    DECISIONS.md section 20 -- both sides required, a missing
    or inverted pair halts by name), ptax_date and
    btc_brl_spot_prices (live BTC/BRL venue prices in BRL) asks
    for the BRL leg, built by brl_leg.build_brl_leg off this
    round's attested BTC/USD TWAP cents and carried as the
    round's "brl_leg" field. A BRL precondition halt (missing
    or stale PTAX leg, fewer than 3 spot venues, malformed
    inputs) returns no round, like a missing ECB leg; a built
    leg failing the discard or 0.5% cross-divergence check
    returns the round with the halt recorded, like the EUR
    cross halt. Supplying none of the three leaves the round
    byte-identical to the Phase 1 shape.
    """
    now = int(time.time()) if now is None else int(now)
    halts = []
    if int(twap_end) - int(twap_start) != TWAP_WINDOW_SECONDS:
        # Settlement/roll prices are the 1-hour TWAP (whitepaper
        # section 5). A shorter window is a spot price wearing a
        # TWAP label; a longer one is a stale average. Neither may
        # be signed as this round.
        halts.append(f"twap window spans {int(twap_end) - int(twap_start)}s, "
                     f"not the {TWAP_WINDOW_SECONDS}s settlement window")
    if len(btc_usd_spot_prices) < MIN_BTC_SOURCES:
        halts.append(f"btc_usd spot: {len(btc_usd_spot_prices)} sources, "
                     f"need {MIN_BTC_SOURCES}")
    if "ecb" not in eur_usd_prices:
        halts.append("eur_usd: ECB reference leg missing")
    else:
        ecb_failure = ecb_reference_failure(ecb_date, now)
        if ecb_failure:
            # A stale or undated reference is not the section 5
            # anchor, however fresh the live feeds beside it are.
            halts.append(f"eur_usd: {ecb_failure}")
    if len(eur_usd_prices) < MIN_EUR_SOURCES:
        halts.append(f"eur_usd: {len(eur_usd_prices)} sources, "
                     f"need {MIN_EUR_SOURCES}")
    if len(btc_eur_spot_prices) < MIN_BTC_EUR_SOURCES:
        halts.append(f"btc_eur spot: {len(btc_eur_spot_prices)} sources, "
                     f"need {MIN_BTC_EUR_SOURCES}")
    if halts:
        return None, halts

    btc_spot, btc_kept, btc_disc, btc_fb = median_discard(
        btc_usd_spot_prices, BTC_DISCARD_TOL)
    eur_usd, eur_kept, eur_disc, eur_fb = median_discard(
        eur_usd_prices, EUR_DISCARD_TOL)
    btc_eur_spot, be_kept, be_disc, be_fb = median_discard(
        btc_eur_spot_prices, BTC_DISCARD_TOL)
    if btc_fb or eur_fb or be_fb:
        halts.append("median discard emptied a source set (fallback)")

    divergence = cross_divergence_bps(eur_usd, btc_spot, btc_eur_spot)
    if divergence > CROSS_TOL_BPS:
        halts.append(f"cross divergence {divergence:.2f} bps exceeds "
                     f"{CROSS_TOL_BPS} bps halt threshold")

    btc_usd_cents = int(round(btc_usd_twap * 100))
    eur_usd_micro = int(round(eur_usd * 1_000_000))
    rnd = {
        "version": ATTESTATION_VERSION,
        "kind": "sfd_oracle_round",
        "signed_at": now,
        "btc_usd_twap_cents": btc_usd_cents,
        "twap_window_seconds": TWAP_WINDOW_SECONDS,
        "twap_start": int(twap_start),
        "twap_end": int(twap_end),
        "eur_usd_micro": eur_usd_micro,
        "btc_eur_derived_cents": derived_btc_eur_cents(btc_usd_cents, eur_usd_micro),
        "ecb_reference_date": ecb_date,
        "cross_divergence_bps": round(divergence, 2),
        "sources": {
            "btc_usd_spot": btc_kept,
            "btc_eur_spot": be_kept,
            "eur_usd": eur_kept,
        },
        "discarded": {
            "btc_usd_spot": btc_disc,
            "btc_eur_spot": be_disc,
            "eur_usd": eur_disc,
        },
    }
    if ptax_buy_usd_brl_micro is not None \
            or ptax_sell_usd_brl_micro is not None \
            or ptax_date is not None \
            or btc_brl_spot_prices is not None:
        leg, brl_halts = _brl_leg_module().build_brl_leg(
            btc_usd_cents=btc_usd_cents,
            ptax_buy_usd_brl_micro=ptax_buy_usd_brl_micro,
            ptax_sell_usd_brl_micro=ptax_sell_usd_brl_micro,
            ptax_date=ptax_date,
            btc_brl_spot_prices=btc_brl_spot_prices,
            now=now)
        halts.extend(f"brl: {halt}" for halt in brl_halts)
        if leg is None:
            # Precondition halt: no leg, no round -- the EUR
            # missing-anchor shape. The halt reasons, BRL and
            # any EUR cross halt alike, are the record.
            return None, halts
        rnd["brl_leg"] = leg
    return rnd, halts


def canonical_message(rnd):
    unsigned = {k: v for k, v in rnd.items() if k != "signature"}
    # Sorted keys, compact separators: the encoding is
    # deterministic and unambiguous for nested values too, so a
    # present "brl_leg" is signed field for field exactly as
    # written, and an absent one leaves the Phase 1 bytes
    # unchanged. allow_nan=False: a NaN divergence or price
    # must refuse to sign, not serialize as the non-JSON
    # constant the strict loaders refuse on the way back in.
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def sign_round(rnd, oracle_secret):
    signed = dict(rnd)
    msg_hash = hashlib.sha256(canonical_message(signed)).digest()
    signed["signature"] = schnorr_sign(oracle_secret, msg_hash).hex()
    return signed


def _is_positive_int(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value > 0


def _brl_leg_failures(rnd):
    """Judge a presented round's "brl_leg" field by field.

    The signature already covers the leg as written; this is
    the semantic half, mirroring what verify_round does for
    the EUR leg: exact writer shape, the leg priced off this
    round's attested BTC/USD cents (a leg derived from some
    other BTC price settles a different vault), the PTAX
    settlement cents recomputing exactly in integers, the
    PTAX date fresh at signing time, the live spot median
    within the exact 0.5% cross threshold of the fix (the
    rounded bps field alone would pass one centavo past it),
    and at least 3 distinct spot venues across kept and
    discarded with none in both. Malformed shapes fail as
    named strings, never as exceptions.
    """
    leg = rnd.get("brl_leg")
    if not isinstance(leg, dict):
        return [f"brl_leg is not an object ({type(leg).__name__})"]
    failures = []
    if set(leg) != BRL_LEG_FIELDS:
        failures.append(
            f"brl_leg fields {sorted(leg)} are not the writer's "
            f"{sorted(BRL_LEG_FIELDS)}")
    if leg.get("kind") != "sfd_brl_leg":
        failures.append(
            f"brl_leg kind {leg.get('kind')!r} is not sfd_brl_leg")
    brl = _brl_leg_module()
    leg_btc_cents = leg.get("btc_usd_cents")
    if not _is_positive_int(leg_btc_cents):
        failures.append(
            "brl_leg btc_usd_cents is not a positive integer")
    elif leg_btc_cents != rnd.get("btc_usd_twap_cents"):
        failures.append(
            "brl_leg btc_usd_cents does not match the round's "
            "btc_usd_twap_cents (leg priced off another BTC/USD)")
    if "ptax_usd_brl_micro" in leg:
        failures.append(
            "brl_leg carries the legacy single ambiguous "
            "ptax_usd_brl_micro (side unrecorded); the leg must "
            "name both PTAX sides (DECISIONS.md section 20)")
    ptax_buy = leg.get("ptax_buy_usd_brl_micro")
    ptax_sell = leg.get("ptax_sell_usd_brl_micro")
    pair_failure = brl._ptax_pair_failure(ptax_buy, ptax_sell)
    if pair_failure:
        failures.append(f"brl_leg {pair_failure}")
    elif leg.get("ptax_midpoint_twice_micro") != ptax_buy + ptax_sell:
        failures.append(
            "brl_leg ptax_midpoint_twice_micro does not equal "
            "buy + sell (midpoint not the pair's midpoint)")
    settlement_cents = leg.get("settlement_btc_brl_cents")
    if not _is_positive_int(settlement_cents):
        failures.append(
            "brl_leg settlement_btc_brl_cents is not a positive "
            "integer")
    live_cents = leg.get("mint_redeem_btc_brl_cents")
    if not _is_positive_int(live_cents):
        failures.append(
            "brl_leg mint_redeem_btc_brl_cents is not a positive "
            "integer")
    if _is_positive_int(leg_btc_cents) \
            and pair_failure is None \
            and _is_positive_int(settlement_cents) \
            and settlement_cents != brl.derived_btc_brl_cents(
                leg_btc_cents, ptax_buy, ptax_sell):
        failures.append(
            "brl_leg settlement_btc_brl_cents does not recompute "
            "from btc_usd_cents x PTAX midpoint")
    signed_at = rnd.get("signed_at")
    if isinstance(signed_at, int) and not isinstance(signed_at, bool):
        ptax_failure = brl.ptax_reference_failure(
            leg.get("ptax_date"), signed_at)
        if ptax_failure:
            failures.append(f"brl_leg {ptax_failure}")
    elif not isinstance(leg.get("ptax_date"), str):
        failures.append(
            f"brl_leg ptax_date {leg.get('ptax_date')!r} is not "
            "a date string")
    divergence = leg.get("cross_divergence_bps")
    if isinstance(divergence, bool) \
            or not isinstance(divergence, (int, float)) \
            or not math.isfinite(divergence) \
            or not 0 <= divergence <= CROSS_TOL_BPS:
        failures.append(
            f"brl_leg cross divergence {divergence!r} bps outside "
            f"[0, {CROSS_TOL_BPS}] halt threshold")
    elif _is_positive_int(settlement_cents) \
            and _is_positive_int(live_cents):
        expected = round(
            abs(live_cents - settlement_cents)
            / settlement_cents * 10_000, 2)
        if divergence != expected:
            failures.append(
                "brl_leg cross_divergence_bps does not recompute "
                "from the settlement and live spot cents")
        if brl.cross_divergence_exceeds(settlement_cents, live_cents):
            failures.append(
                "brl_leg live spot median diverges from the "
                f"PTAX-derived fix by over {CROSS_TOL_BPS} bps "
                "(exact integer comparison)")
    books = {}
    for label in ("sources", "discarded"):
        book = leg.get(label)
        names = book.get("btc_brl_spot") \
            if isinstance(book, dict) else None
        if not isinstance(book, dict) \
                or set(book) != {"btc_brl_spot"} \
                or not isinstance(names, list) \
                or not all(isinstance(n, str) and n for n in names):
            failures.append(
                f"brl_leg {label} is not exactly a btc_brl_spot "
                "list of venue names")
            names = None
        books[label] = names
    kept, dropped = books["sources"], books["discarded"]
    if kept is not None and dropped is not None:
        for label, names in (("sources", kept),
                             ("discarded", dropped)):
            if len(names) != len(set(names)):
                failures.append(
                    f"brl_leg btc_brl_spot {label} lists a venue "
                    "twice")
        overlap = set(kept) & set(dropped)
        if overlap:
            failures.append(
                "brl_leg btc_brl_spot venues both kept and "
                f"discarded: {sorted(overlap)}")
        if not kept:
            failures.append(
                "brl_leg btc_brl_spot sources empty (median "
                "discard fallback is a halt, not a price)")
        if len(set(kept) | set(dropped)) < brl.MIN_BTC_BRL_SOURCES:
            failures.append(
                "brl_leg btc_brl_spot below minimum "
                f"({len(set(kept) | set(dropped))} distinct "
                f"venues, need {brl.MIN_BTC_BRL_SOURCES})")
    return failures


def verify_round(rnd, oracle_pubkey32, now=None):
    """Independent verifier. Returns failure strings; empty = usable.

    Checks: signature, the settlement window is exactly the 1-hour
    TWAP of whitepaper section 5 (a 60-second "TWAP" is a spot price
    and a 24-hour one is a stale average; neither settles), freshness
    of the TWAP window, signing time sane (signed after the window
    closed, not in the future -- the ledger uses signed_at as the
    round identity and as a roll's creation time), source minimums
    counted as distinct known venues incl. the ECB leg (the same
    venue listed three times is one source, not three), divergence
    within [0, halt threshold], and that the derived BTC/EUR
    recomputes exactly from the two attested legs (the cross is
    arithmetic, section 3.4). The round must also carry exactly
    the writer's fields -- extra fields, invented discarded
    venues, a venue both kept and discarded, and a stale or
    undated ECB reference all verified clean before, signature
    notwithstanding, because nothing judged them. A round
    carrying the optional "brl_leg" (Phase 2 SATBRL) is judged
    the same way field by field (_brl_leg_failures); a round
    without one verifies exactly as the Phase 1 shape always
    has.
    """
    failures = []
    now = int(time.time()) if now is None else int(now)
    if not isinstance(rnd, dict):
        return [f"round is not an object ({type(rnd).__name__})"]
    if set(rnd) not in (ROUND_FIELDS, ROUND_FIELDS_BRL):
        failures.append(
            f"round fields {sorted(rnd)} are not the writer's "
            f"{sorted(ROUND_FIELDS)} (or that set plus 'brl_leg')")
    if rnd.get("version") != ATTESTATION_VERSION \
            or isinstance(rnd.get("version"), bool):
        failures.append(f"version {rnd.get('version')!r} is not 1")
    if rnd.get("kind") != "sfd_oracle_round":
        failures.append(f"kind {rnd.get('kind')!r} is not sfd_oracle_round")
    sig_hex = rnd.get("signature")
    try:
        sig = bytes.fromhex(sig_hex) if isinstance(sig_hex, str) else b""
    except ValueError:
        sig = b""
    if len(sig) != 64 or sig.hex() != sig_hex:
        failures.append("signature is not canonical lowercase 64-byte hex")
        sig = b""
    try:
        msg_hash = hashlib.sha256(canonical_message(rnd)).digest()
    except (TypeError, ValueError):
        failures.append("round does not canonicalize as strict JSON")
        msg_hash = None
    if msg_hash is None or not schnorr_verify(oracle_pubkey32, msg_hash, sig):
        failures.append("signature does not verify against the oracle public key")
    start, end = rnd.get("twap_start"), rnd.get("twap_end")
    window = rnd.get("twap_window_seconds")
    if not all(isinstance(v, int) and not isinstance(v, bool)
               for v in (start, end, window)):
        failures.append("twap window fields are not integers")
    else:
        if end - start != window:
            failures.append(f"twap window spans {end - start}s, not {window}s")
        if window != TWAP_WINDOW_SECONDS:
            failures.append(
                f"twap window is {window}s, not the "
                f"{TWAP_WINDOW_SECONDS}s settlement window")
        if end > now:
            failures.append("twap_end is in the future")
        if now - end > FRESHNESS_SECONDS:
            failures.append(f"twap_end is {now - end}s old, over the "
                            f"{FRESHNESS_SECONDS}s freshness bound")
    signed_at = rnd.get("signed_at")
    if not isinstance(signed_at, int) or isinstance(signed_at, bool):
        failures.append("signed_at is not an integer")
    else:
        if isinstance(end, int) and not isinstance(end, bool) \
                and signed_at < end:
            failures.append("signed_at is before twap_end "
                            "(signed before the window closed)")
        if signed_at > now:
            failures.append("signed_at is in the future")
        ecb_failure = ecb_reference_failure(
            rnd.get("ecb_reference_date"), signed_at)
        if ecb_failure:
            failures.append(ecb_failure)
    sources = rnd.get("sources")
    discarded = rnd.get("discarded")
    for label, book in (("sources", sources), ("discarded", discarded)):
        if not isinstance(book, dict) or set(book) != set(LEG_SOURCES):
            failures.append(
                f"{label} legs are not exactly {sorted(LEG_SOURCES)}")

    def venue_list(book, leg):
        names = book.get(leg) if isinstance(book, dict) else None
        if not isinstance(names, list) or \
                not all(isinstance(n, str) for n in names):
            return None
        return names

    for leg, known, minimum in (
            ("btc_usd_spot", BTC_SOURCES, MIN_BTC_SOURCES),
            ("eur_usd", EUR_SOURCES, MIN_EUR_SOURCES),
            ("btc_eur_spot", BTC_EUR_SOURCES, MIN_BTC_EUR_SOURCES)):
        kept = venue_list(sources, leg)
        dropped = venue_list(discarded, leg)
        if kept is None or dropped is None:
            failures.append(f"{leg} sources/discarded are not lists of names")
            continue
        for label, names in (("sources", kept), ("discarded", dropped)):
            if len(names) != len(set(names)):
                failures.append(f"{leg} {label} lists a venue twice")
            unknown = set(names) - set(known)
            if unknown:
                failures.append(f"{leg} {label} include unknown venues "
                                f"{sorted(unknown)}")
        overlap = set(kept) & set(dropped)
        if overlap:
            failures.append(f"{leg} venues both kept and discarded: "
                            f"{sorted(overlap)}")
        if len(set(kept) & set(known)) < minimum:
            failures.append(f"{leg} sources below minimum "
                            f"({len(set(kept) & set(known))} distinct "
                            "known venues)")
    eur_kept = venue_list(sources, "eur_usd") or []
    eur_dropped = venue_list(discarded, "eur_usd") or []
    if "ecb" not in eur_kept and "ecb" not in eur_dropped:
        # The ECB leg may be discarded as an outlier only if it was
        # present; presence is proven by kept+discarded. A round with
        # no ECB anywhere never had its reference anchor.
        failures.append("ECB leg absent from eur_usd sources")
    divergence = rnd.get("cross_divergence_bps")
    if isinstance(divergence, bool) or \
            not isinstance(divergence, (int, float)) or \
            not 0 <= divergence <= CROSS_TOL_BPS:
        failures.append(f"cross divergence {divergence!r} bps outside "
                        f"[0, {CROSS_TOL_BPS}] halt threshold")
    btc_cents, eur_micro = rnd.get("btc_usd_twap_cents"), rnd.get("eur_usd_micro")
    if not (isinstance(btc_cents, int)
            and not isinstance(btc_cents, bool) and btc_cents > 0):
        failures.append("btc_usd_twap_cents is not a positive integer")
    elif not (isinstance(eur_micro, int) and 500_000 <= eur_micro <= 2_000_000):
        failures.append("eur_usd_micro outside sanity range [0.5, 2.0]")
    elif rnd.get("btc_eur_derived_cents") != derived_btc_eur_cents(btc_cents, eur_micro):
        failures.append("btc_eur_derived_cents does not recompute from the legs")
    if "brl_leg" in rnd:
        failures.extend(_brl_leg_failures(rnd))
    return failures


def oracle_pubkey_hex(secret):
    return pubkey_from_secret(secret).hex()
