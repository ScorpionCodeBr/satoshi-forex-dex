# SFD Phase 2 live BTC/BRL spot feed for the SATBRL leg
# (WHITEPAPER.md section 3.5, ROADMAP.md Phase 2: "Add
# SATBRL next"; brl_leg.py carries the two-price leg this
# feed feeds, ptax_feed.py its PTAX settlement side).
#
# Venue contracts live-verified 2026-12-17 (each
# endpoint fetched once that day and answered in
# exactly the shape below, prices around
# R$ 259.5k-260.6k; the test suite itself never
# touches the network):
#
#   - mercado_bitcoin: GET https://api.mercadobitcoin.net
#     /api/v4/tickers?symbols=BTC-BRL -> a JSON list of
#     ticker rows; the BTC-BRL row (named by its "pair"
#     field, or "symbol" in some shapes) carries "last"
#     as a decimal string.
#   - binance: GET https://data-api.binance.vision
#     /api/v3/ticker/price?symbol=BTCBRL (the
#     market-data-only host) -> {"symbol": "BTCBRL",
#     "price": "511200.00"}.
#   - okx: GET https://www.okx.com/api/v5/market/ticker
#     ?instId=BTC-BRL -> {"code": "0", "data":
#     [{"instType": "SPOT", "instId": "BTC-BRL",
#     "last": "259800", ...}], "msg": ""}, "last" as a
#     plain decimal string.
#   - foxbit: GET https://api.foxbit.com.br/rest/v3
#     /markets/btcbrl/ticker/24hr (public, no
#     credentials) -> {"data": [{"market_symbol":
#     "btcbrl", "last_trade": {"price": "511200.00",
#     ...}, ...}]}, amounts/prices as strings.
#     (NovaDAX was considered and rejected as the
#     fourth venue: it is winding down its Brazil
#     exchange operations.)
#
# Bitso was the third venue until the 2026-12-17 live
# check: GET https://api.bitso.com/v3/ticker/
# ?book=btc_brl answered HTTP 400 {"error": {"code":
# 20, "message": "Unknown OrderBook btc_brl"}} -- the
# book no longer exists there, so the four-venue set
# effectively had only three live venues, exactly the
# leg minimum with no redundancy. OKX (above,
# live-verified the same day) replaces it and
# restores the spare venue.
#
# Four venues against the brl_leg minimum
# (MIN_BTC_BRL_SOURCES = 3): one venue failure now
# leaves three prices and still meets the minimum;
# two failures leave two and the BRL leg halts in
# build_brl_leg/build_round. Honest limits: the venue
# contracts were live-verified once, on 2026-12-17 --
# that is not a guarantee they stay as verified (the
# Bitso removal above is the proof) -- and counting
# venue names does not by itself verify operator
# independence.
#
# Strictness mirrors ptax_feed.py: payloads parse through
# oracle.strict_json_loads (duplicate keys and non-JSON
# constants refuse), the symbol/instrument must match
# exactly (a BTC/USDT print under a BTC/BRL label is a
# wrong price, not a source), and the price must be a
# plain
# decimal string parsed with Decimal -- a JSON number,
# a bool, a signed/exponent/whitespace-padded string,
# zero, a negative, or a price at or above the plausible
# bound all refuse by name. The bound is a sanity cap,
# not a market claim: BTC at a billion reais is a
# corrupted or hostile payload, never a print. Prices
# return as float BRL, the shape build_brl_leg's spot
# dict takes; the settlement path stays integer-exact
# in brl_leg, and the live median is centavo-rounded
# there, so float carries no settlement decision here.
#
# fetch_btc_brl_spot mirrors oracle.fetch_btc_usd_spot:
# (prices, errors) dicts keyed by venue, a failed venue
# is an error entry, never a price and never fatal
# alone. The opener is injectable; the default is the
# bounded no-redirect HTTPS GET ptax_feed uses.
# Signet/test design only. No mainnet, no token, no
# real funds.

import os
import urllib.request
from decimal import Decimal

import oracle

VENUE_URLS = {
    "mercado_bitcoin": ("https://api.mercadobitcoin.net"
                        "/api/v4/tickers?symbols=BTC-BRL"),
    "binance": ("https://data-api.binance.vision"
                "/api/v3/ticker/price?symbol=BTCBRL"),
    "okx": ("https://www.okx.com/api/v5/market/ticker"
            "?instId=BTC-BRL"),
    "foxbit": ("https://api.foxbit.com.br/rest/v3/markets"
               "/btcbrl/ticker/24hr"),
}
# Overridable per venue: SFD_BRL_FEED_URL_<VENUE> (upper-cased).
# Defaults stay the live-verified public endpoints; see the
# declared-residue note in oracle.py and
# docs/c7-sweeps-and-closings-2026-12-17.md.
VENUE_URLS = {k: os.environ.get("SFD_BRL_FEED_URL_" + k.upper(), v)
              for k, v in VENUE_URLS.items()}
# Sanity bound, not a market claim (see header).
MAX_PLAUSIBLE_PRICE_BRL = Decimal(1_000_000_000)
# Same response cap as oracle.py's / ptax_feed.py's feed
# boundary; a ticker payload is a few hundred bytes.
MAX_RESPONSE_BYTES = 1024 * 1024


def _payload_text(payload, venue):
    if isinstance(payload, (bytes, bytearray)):
        try:
            return bytes(payload).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"{venue} payload is not valid UTF-8: {exc}"
            ) from exc
    if not isinstance(payload, str):
        raise ValueError(
            f"{venue} payload {type(payload).__name__} is not "
            "response text or bytes")
    return payload


def _price_brl(value, venue, field):
    """One venue price field as float BRL, or a named
    refusal. Only a plain unsigned decimal string counts:
    the researched contracts publish decimals as strings,
    so a JSON number/bool is a different (unresearched)
    schema, and Decimal's wider grammar (signs, exponents,
    underscores, surrounding whitespace, NaN/Infinity)
    is refused before parsing rather than interpreted."""
    if not isinstance(value, str):
        raise ValueError(
            f"{venue} {field} {value!r} is not a decimal string")
    whole, dot, fraction = value.partition(".")
    if not (whole.isascii() and whole.isdigit()) \
            or (dot and not (fraction.isascii()
                             and fraction.isdigit())):
        raise ValueError(
            f"{venue} {field} {value!r} is not a plain "
            "decimal string")
    price = Decimal(value)
    if not price.is_finite() or price <= 0:
        raise ValueError(
            f"{venue} {field} {value!r} is not a positive price")
    if price >= MAX_PLAUSIBLE_PRICE_BRL:
        raise ValueError(
            f"{venue} {field} {value!r} is at or above the "
            f"plausible-price bound {MAX_PLAUSIBLE_PRICE_BRL} "
            "BRL; refusing a corrupted payload, not a print")
    return float(price)


def parse_mercado_bitcoin_ticker(payload):
    """BTC/BRL last price (float BRL) from a Mercado
    Bitcoin v4 tickers payload. Exactly one row may name
    BTC-BRL (by "pair" or "symbol"); zero is a missing
    market and two is an ambiguous one -- duplicates
    refuse even when identical, since two rows claiming
    one market is not the researched contract. Rows for
    other markets are ignored unread."""
    venue = "mercado_bitcoin"
    data = oracle.strict_json_loads(
        _payload_text(payload, venue), f"{venue} payload")
    if not isinstance(data, list):
        raise ValueError(f"{venue} payload is not a ticker list")
    matches = []
    for row in data:
        if not isinstance(row, dict):
            raise ValueError(
                f"{venue} ticker row {row!r} is not an object")
        pair, symbol = row.get("pair"), row.get("symbol")
        if pair is not None and symbol is not None \
                and pair != symbol:
            raise ValueError(
                f"{venue} ticker row names both pair {pair!r} "
                f"and symbol {symbol!r}; refusing an "
                "ambiguous market")
        if pair == "BTC-BRL" or symbol == "BTC-BRL":
            matches.append(row)
    if len(matches) != 1:
        raise ValueError(
            f"{venue} payload carries {len(matches)} BTC-BRL "
            "rows, need exactly 1")
    row = matches[0]
    if "last" not in row:
        raise ValueError(f"{venue} BTC-BRL row is missing last")
    return _price_brl(row["last"], venue, "last")


def parse_binance_ticker(payload):
    """BTC/BRL price (float BRL) from a Binance
    ticker/price payload; the symbol must be BTCBRL
    exactly, so a USDT print can never settle as BRL."""
    venue = "binance"
    data = oracle.strict_json_loads(
        _payload_text(payload, venue), f"{venue} payload")
    if not isinstance(data, dict):
        raise ValueError(f"{venue} payload is not an object")
    if data.get("symbol") != "BTCBRL":
        raise ValueError(
            f"{venue} symbol {data.get('symbol')!r} is not "
            "BTCBRL; refusing a wrong-market print")
    if "price" not in data:
        raise ValueError(f"{venue} payload is missing price")
    return _price_brl(data["price"], venue, "price")


def parse_okx_ticker(payload):
    """BTC/BRL last price (float BRL) from an OKX v5
    market ticker payload. "code" must be exactly the
    string "0" (an error envelope carrying data is not
    a print, and a numeric 0 is a different schema),
    "data" must carry exactly one row, and the row must
    name instId BTC-BRL with instType SPOT exactly --
    a swap/futures print under a BTC-BRL label is a
    wrong price, not a source."""
    venue = "okx"
    data = oracle.strict_json_loads(
        _payload_text(payload, venue), f"{venue} payload")
    if not isinstance(data, dict):
        raise ValueError(f"{venue} payload is not an object")
    if data.get("code") != "0":
        raise ValueError(
            f"{venue} code {data.get('code')!r} is not the "
            'string "0"; refusing an error envelope as a '
            "print")
    if "data" not in data:
        raise ValueError(f"{venue} payload is missing data")
    rows = data["data"]
    if not isinstance(rows, list):
        raise ValueError(f"{venue} data field is not a list")
    if len(rows) != 1:
        raise ValueError(
            f"{venue} data carries {len(rows)} ticker rows, "
            "need exactly 1")
    row = rows[0]
    if not isinstance(row, dict):
        raise ValueError(
            f"{venue} ticker row {row!r} is not an object")
    if row.get("instId") != "BTC-BRL":
        raise ValueError(
            f"{venue} instId {row.get('instId')!r} is not "
            "BTC-BRL; refusing a wrong-market print")
    if row.get("instType") != "SPOT":
        raise ValueError(
            f"{venue} instType {row.get('instType')!r} is "
            "not SPOT; refusing a non-spot print")
    if "last" not in row:
        raise ValueError(f"{venue} ticker row is missing last")
    return _price_brl(row["last"], venue, "last")


def parse_foxbit_ticker(payload):
    """BTC/BRL last-trade price (float BRL) from a Foxbit
    REST v3 ticker/24hr payload. The "data" envelope must
    carry exactly one ticker row -- zero is a missing
    market and two is an ambiguous one, duplicates refuse
    even when identical -- the row's market_symbol must
    be btcbrl exactly, and the price is the nested
    last_trade.price decimal string."""
    venue = "foxbit"
    data = oracle.strict_json_loads(
        _payload_text(payload, venue), f"{venue} payload")
    if not isinstance(data, dict):
        raise ValueError(f"{venue} payload is not an object")
    if "data" not in data:
        raise ValueError(f"{venue} payload is missing data")
    rows = data["data"]
    if not isinstance(rows, list):
        raise ValueError(f"{venue} data field is not a list")
    if len(rows) != 1:
        raise ValueError(
            f"{venue} data carries {len(rows)} ticker rows, "
            "need exactly 1")
    row = rows[0]
    if not isinstance(row, dict):
        raise ValueError(
            f"{venue} ticker row {row!r} is not an object")
    if row.get("market_symbol") != "btcbrl":
        raise ValueError(
            f"{venue} market_symbol "
            f"{row.get('market_symbol')!r} is not btcbrl; "
            "refusing a wrong-market print")
    if "last_trade" not in row:
        raise ValueError(
            f"{venue} ticker row is missing last_trade")
    last_trade = row["last_trade"]
    if not isinstance(last_trade, dict):
        raise ValueError(
            f"{venue} last_trade field is not an object")
    if "price" not in last_trade:
        raise ValueError(
            f"{venue} last_trade is missing price")
    return _price_brl(last_trade["price"], venue,
                      "last_trade price")


_PARSERS = {
    "mercado_bitcoin": parse_mercado_bitcoin_ticker,
    "binance": parse_binance_ticker,
    "okx": parse_okx_ticker,
    "foxbit": parse_foxbit_ticker,
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers,
                         newurl):
        return None


def _default_opener(url, timeout):
    """Bounded HTTPS GET mirroring ptax_feed._default_opener:
    no redirects, final URL must be the URL asked, body
    capped. Returns response bytes."""
    req = urllib.request.Request(
        url, headers={"User-Agent": "sfd-oracle/0.2"})
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(req, timeout=timeout) as resp:
        if resp.geturl() != url:
            raise ValueError(
                f"BTC/BRL feed answered from {resp.geturl()!r}, "
                f"not {url!r}; refusing")
        body = resp.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError(
            f"BTC/BRL feed body over {MAX_RESPONSE_BYTES} "
            "bytes; refusing")
    return body


def fetch_btc_brl_spot(opener=None, timeout=15):
    """Live BTC/BRL spot from the four venues, as
    (prices, errors) dicts keyed by venue -- the
    oracle.fetch_btc_usd_spot shape, so the prices dict
    splats into build_brl_leg/build_round as
    btc_brl_spot_prices. A failed venue lands in errors
    with its named reason; one failure still leaves
    three prices (the leg minimum), two leave the leg
    short and build_round halts -- recorded, never
    overridden.
    `opener(url, timeout)` is injectable and returns the
    response bytes or text; tests pass a fake and never
    touch the network."""
    if isinstance(timeout, bool) \
            or not isinstance(timeout, (int, float)) \
            or timeout <= 0:
        raise ValueError(
            f"timeout {timeout!r} is not a positive number")
    prices, errors = {}, {}
    for venue, url in VENUE_URLS.items():
        try:
            body = (opener or _default_opener)(url, timeout)
            prices[venue] = _PARSERS[venue](body)
        except Exception as exc:  # noqa: BLE001 - logged, not fatal
            errors[venue] = str(exc) or repr(exc)
    return prices, errors
