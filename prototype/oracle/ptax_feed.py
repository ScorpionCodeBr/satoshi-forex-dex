# SFD Phase 2 PTAX feed adapter for the SATBRL leg
# (WHITEPAPER.md section 3.5, ROADMAP.md Phase 2: "Add
# SATBRL next"; brl_leg.py carries the two-price leg this
# adapter feeds).
#
# Source: the Banco Central do Brasil Olinda OData service,
# no key required (researched and live-verified
# 2026-12-17):
#
#   https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata
#   CotacaoDolarDia(dataCotacao=@dataCotacao)
#     ?@dataCotacao='MM-DD-YYYY'&$format=json
#   -> {"value": [{"cotacaoCompra": 5.1856,
#                  "cotacaoVenda": 5.1862,
#                  "dataHoraCotacao": "2026-..."}]}
#
# cotacaoCompra/cotacaoVenda are the PTAX buy/sell sides of
# Res. BCB 45/2020 -- exactly the pair DECISIONS.md section
# 20 requires, named separately, whose exact midpoint the
# leg binds to. This adapter turns one Olinda response into
# the three caller inputs brl_leg.build_brl_leg (and so
# oracle.build_round / attestation_v2.build_round_v2) take:
# ptax_buy_usd_brl_micro, ptax_sell_usd_brl_micro, ptax_date.
#
# Exactness: the payload is parsed with Decimal
# (parse_float/parse_int), never float, and each side must
# be exactly representable in micro-units (x 1_000_000).
# A rate carrying more precision than a micro is refused
# by name, never rounded silently -- rounding a settlement
# fix is a money decision, not a parsing detail. (PTAX is
# published to 4 decimal places, so a well-formed fix is
# always micro-exact; a 7th decimal means the payload is
# not what it claims to be.)
#
# Bulletin rule: CotacaoDolarDia returns the day's fix
# directly, but the sibling CotacaoMoedaPeriodo endpoint
# returns several bulletins per day tagged tipoBoletim
# ("Abertura", intermediate polls, "Fechamento"). Only
# "Fechamento" (closing) is the official PTAX, so if any
# row carries tipoBoletim, only closing rows count and
# the rest are ignored unread; no closing row is a named
# refusal, and a mix of tagged and untagged rows is
# ambiguous and refused. Among the counting rows,
# identical duplicates collapse to one fix (a republished
# identical row is the same fix), but counting rows that
# disagree on either side or the date are refused by
# name -- picking one silently would settle vaults on an
# arbitrary choice between two claimed fixes.
#
# No fix is not a price: an empty "value" list (weekend,
# holiday, or a date whose fix is not published yet)
# refuses as NoFix, a named ValueError subclass, so a
# caller can tell "no fix that day" apart from every
# other refusal. fetch_latest_ptax is that caller: it
# walks back from a given date over no-fix days only,
# at most PTAX_MAX_AGE_DAYS, and returns the freshest
# fix with its own date attached -- the walk is the
# explicit previous-business-day decision, bounded and
# recorded in the returned ptax_date, never a silent
# carry-forward. Any other error (malformed payload, no
# closing bulletin, transport failure) propagates at
# once: walking back past a broken feed would settle on
# an older fix precisely when the feed cannot be
# trusted. The adapter never invents or substitutes a
# rate.
#
# Honest limits: wired into the attest CLI 2026-12-17
# (`attest --with-brl`, with the live BTC/BRL spot feed
# in btc_brl_feed.py) and offline-tested with fixture
# payloads; the Olinda contract was live-verified
# 2026-12-17 -- the 2026-12-16 fix answered
# cotacaoCompra 5.76850 / cotacaoVenda 5.76910 in
# exactly the researched shape (the test suite itself
# never touches the network, and one live check is
# not a guarantee the contract stays). The Signet
# SATBRL vault remains pending.
# Freshness (how old a fix may be) stays
# brl_leg.ptax_reference_failure's call; this module
# only proves the payload is one exact, unambiguous fix
# for the date it claims. Signet/test design only. No
# mainnet, no token, no real funds.

import datetime
import json
import re
import urllib.request
from decimal import Decimal

OLINDA_PTAX_BASE = ("https://olinda.bcb.gov.br/olinda/servico/"
                    "PTAX/versao/v1/odata")
CLOSING_BULLETIN = "Fechamento"
# Sanity bound, not a market claim: a USD/BRL rate above a
# million reais per dollar is a corrupted or hostile
# payload (and an unbounded Decimal exponent is a memory
# hazard when scaled), never a fix. Refused before scaling.
MAX_PLAUSIBLE_RATE = Decimal(1_000_000)
# Same response cap as oracle.py's feed boundary; a PTAX
# day payload is a few hundred bytes.
MAX_RESPONSE_BYTES = 1024 * 1024
# Walk-back bound for fetch_latest_ptax, mirroring
# brl_leg.PTAX_MAX_AGE_DAYS (the labelled design choice
# recorded there): a fix older than this is a stuck or
# replayed feed to the leg, so walking back further
# would only fetch a fix the leg then halts on.
PTAX_MAX_AGE_DAYS = 7


class NoFix(ValueError):
    """No PTAX fix for the asked date (empty "value":
    weekend, holiday, or not yet published). A subclass
    so fetch_latest_ptax can walk back over exactly this
    refusal and no other; every other ValueError from
    this module is a broken or ambiguous payload and
    must propagate, never be walked past."""

_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?$")


def _canonical_date(value, label):
    """datetime.date from a date or canonical YYYY-MM-DD
    string, else ValueError naming the label."""
    if isinstance(value, datetime.datetime):
        raise ValueError(
            f"{label} {value!r} is a datetime, not a date")
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, str):
        try:
            parsed = datetime.date.fromisoformat(value)
        except ValueError:
            parsed = None
        if parsed is not None and parsed.isoformat() == value:
            return parsed
    raise ValueError(f"{label} {value!r} is not a YYYY-MM-DD date")


def cotacao_dolar_dia_url(day):
    """Olinda CotacaoDolarDia URL for one calendar date.

    The OData function takes the date as an MM-DD-YYYY
    string literal (quoted, per the service contract);
    $select pins the three fields the parser consumes, so
    a schema addition upstream cannot smuggle new fields
    into the settlement path unnoticed.
    """
    day = _canonical_date(day, "ptax date")
    stamp = day.strftime("%m-%d-%Y")
    return (f"{OLINDA_PTAX_BASE}/CotacaoDolarDia"
            f"(dataCotacao=@dataCotacao)"
            f"?@dataCotacao='{stamp}'&$format=json"
            "&$select=cotacaoCompra,cotacaoVenda,"
            "dataHoraCotacao")


def _strict_decimal_loads(text):
    """JSON with Decimal numbers, refusing duplicate keys
    and non-JSON constants -- the oracle.strict_json_loads
    boundary, widened so no float ever materializes."""
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(
                    f"PTAX payload carries duplicate key {key!r}; "
                    "refusing an ambiguous record")
            obj[key] = value
        return obj

    def no_constants(name):
        raise ValueError(
            f"PTAX payload carries non-JSON constant {name}; "
            "refusing")

    try:
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants,
                          parse_float=Decimal, parse_int=Decimal)
    except ValueError as exc:
        if "duplicate key" in str(exc) \
                or "non-JSON constant" in str(exc):
            raise
        raise ValueError(
            f"PTAX payload is not valid JSON: {exc}") from exc
    except RecursionError as exc:  # deep nesting is a bad payload
        raise ValueError(
            f"PTAX payload is not valid JSON: {exc}") from exc


def _rate_to_micro(row, field):
    """One cotacao* side as exact micro-units, or a named
    refusal. Strings are refused even when numeric: the
    service publishes numbers, and a string rate is a
    different (unresearched) schema, not a price."""
    if field not in row:
        raise ValueError(
            f"PTAX row is missing {field} (both sides are "
            "required, DECISIONS.md section 20)")
    value = row[field]
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise ValueError(
            f"PTAX {field} {value!r} is not a JSON number")
    if not value.is_finite() or value <= 0:
        raise ValueError(
            f"PTAX {field} {value} is not a positive rate")
    if value > MAX_PLAUSIBLE_RATE:
        raise ValueError(
            f"PTAX {field} {value} exceeds the plausible-rate "
            f"bound {MAX_PLAUSIBLE_RATE}; refusing a corrupted "
            "payload, not a fix")
    micro = value * 1_000_000
    if micro != micro.to_integral_value():
        raise ValueError(
            f"PTAX {field} {value} is not exactly "
            "representable at micro precision; refusing to "
            "round a settlement fix silently")
    return int(micro)


def _row_fix(row):
    """(buy_micro, sell_micro, ptax_date) from one counting
    row, every failure named."""
    buy = _rate_to_micro(row, "cotacaoCompra")
    sell = _rate_to_micro(row, "cotacaoVenda")
    if buy > sell:
        raise ValueError(
            f"PTAX buy {buy} micro is above sell {sell} micro "
            "(inverted pair; refusing to average a swapped "
            "or corrupted feed)")
    stamp = row.get("dataHoraCotacao")
    if not isinstance(stamp, str) \
            or not _TIMESTAMP_RE.match(stamp):
        raise ValueError(
            f"PTAX dataHoraCotacao {stamp!r} is not a "
            "'YYYY-MM-DD HH:MM:SS' timestamp")
    try:
        parsed = datetime.datetime.fromisoformat(stamp)
    except ValueError:
        raise ValueError(
            f"PTAX dataHoraCotacao {stamp!r} is not a real "
            "date/time") from None
    return buy, sell, parsed.date().isoformat()


def parse_ptax_response(payload, expected_date=None):
    """One Olinda PTAX response -> brl_leg PTAX inputs.

    `payload` is the response text or bytes (bytes decode
    as strict UTF-8). Returns exactly
    {"ptax_buy_usd_brl_micro": int,
     "ptax_sell_usd_brl_micro": int,
     "ptax_date": "YYYY-MM-DD"},
    directly splittable into build_brl_leg/build_round
    keyword arguments. Every failure raises ValueError
    with a named reason; nothing is rounded, picked,
    carried forward, or defaulted. `expected_date`, when
    given, must equal the fix's own date -- a response
    for the wrong day is refused, not relabelled.
    """
    if isinstance(payload, (bytes, bytearray)):
        try:
            payload = bytes(payload).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                f"PTAX payload is not valid UTF-8: {exc}"
            ) from exc
    if not isinstance(payload, str):
        raise ValueError(
            f"PTAX payload {type(payload).__name__} is not "
            "response text or bytes")
    data = _strict_decimal_loads(payload)
    if not isinstance(data, dict) or "value" not in data:
        raise ValueError(
            "PTAX payload is not an OData object with a "
            "'value' list")
    rows = data["value"]
    if not isinstance(rows, list):
        raise ValueError("PTAX payload 'value' is not a list")
    if not rows:
        raise NoFix(
            "no PTAX fix in payload (empty 'value': weekend, "
            "holiday, or not yet published) -- a no-fix "
            "refusal, not a price")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(
                f"PTAX payload row {row!r} is not an object")

    tagged = ["tipoBoletim" in row for row in rows]
    if any(tagged) and not all(tagged):
        raise ValueError(
            "PTAX payload mixes rows with and without "
            "tipoBoletim; refusing an ambiguous bulletin set")
    if all(tagged):
        for row in rows:
            if not isinstance(row["tipoBoletim"], str):
                raise ValueError(
                    f"PTAX tipoBoletim {row['tipoBoletim']!r} "
                    "is not a bulletin name")
        counting = [row for row in rows
                    if row["tipoBoletim"] == CLOSING_BULLETIN]
        if not counting:
            raise ValueError(
                "PTAX payload carries no 'Fechamento' "
                "(closing) bulletin; only the closing "
                "bulletin is the official PTAX")
    else:
        counting = rows

    fixes = {_row_fix(row) for row in counting}
    if len(fixes) != 1:
        raise ValueError(
            f"PTAX payload carries {len(fixes)} disagreeing "
            "fixes; refusing to pick one silently")
    buy, sell, ptax_date = fixes.pop()

    if expected_date is not None:
        expected = _canonical_date(expected_date,
                                   "expected_date")
        if expected.isoformat() != ptax_date:
            raise ValueError(
                f"PTAX fix is dated {ptax_date}, not the "
                f"expected {expected.isoformat()}; refusing "
                "a wrong-day fix")
    return {
        "ptax_buy_usd_brl_micro": buy,
        "ptax_sell_usd_brl_micro": sell,
        "ptax_date": ptax_date,
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers,
                         newurl):
        return None


def _default_opener(url, timeout):
    """Bounded HTTPS GET mirroring oracle.py's feed
    boundary: no redirects, final URL must be the URL
    asked, body capped. Returns response bytes."""
    req = urllib.request.Request(
        url, headers={"User-Agent": "sfd-oracle/0.2"})
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(req, timeout=timeout) as resp:
        if resp.geturl() != url:
            raise ValueError(
                f"PTAX feed answered from {resp.geturl()!r}, "
                f"not {url!r}; refusing")
        body = resp.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError(
            f"PTAX feed body over {MAX_RESPONSE_BYTES} "
            "bytes; refusing")
    return body


def fetch_ptax(day, opener=None, timeout=15):
    """Fetch and parse the PTAX fix for one date.

    `opener(url, timeout)` is injectable and returns the
    response bytes or text; tests pass a fake and never
    touch the network. The parsed fix must be dated
    `day` itself (expected_date), so a stale or wrong-day
    answer refuses instead of settling. A no-fix day
    (weekend/holiday) raises NoFix; choosing the previous
    business day is fetch_latest_ptax's explicit,
    bounded walk, never this function's silent one.
    """
    if isinstance(timeout, bool) \
            or not isinstance(timeout, (int, float)) \
            or timeout <= 0:
        raise ValueError(
            f"timeout {timeout!r} is not a positive number")
    day = _canonical_date(day, "ptax date")
    url = cotacao_dolar_dia_url(day)
    body = (opener or _default_opener)(url, timeout)
    return parse_ptax_response(body, expected_date=day)


def fetch_latest_ptax(start_day, opener=None, timeout=15):
    """Freshest PTAX fix on or before `start_day`.

    Tries `start_day`, then walks back one calendar day
    at a time while the refusal is NoFix (weekend,
    holiday, not yet published), at most
    PTAX_MAX_AGE_DAYS back -- the oldest fix returned is
    exactly that many days before `start_day`, still
    inside brl_leg's freshness bound. The returned dict
    carries the fix's own ptax_date, so how far the walk
    went is recorded in the round, never hidden. Any
    other error propagates immediately with no further
    days tried: a malformed payload, a missing closing
    bulletin or a transport failure is a broken feed,
    and settling on an older fix because today's answer
    cannot be trusted is exactly backwards. If every day
    in range is a no-fix, raises NoFix naming the range
    tried. `opener` is fetch_ptax's injectable opener.
    """
    start_day = _canonical_date(start_day, "ptax date")
    for age in range(PTAX_MAX_AGE_DAYS + 1):
        day = start_day - datetime.timedelta(days=age)
        try:
            return fetch_ptax(day, opener=opener,
                              timeout=timeout)
        except NoFix:
            continue
    oldest = start_day - datetime.timedelta(
        days=PTAX_MAX_AGE_DAYS)
    raise NoFix(
        f"no PTAX fix in range {oldest.isoformat()}.."
        f"{start_day.isoformat()} ({PTAX_MAX_AGE_DAYS + 1} "
        "days tried, all no-fix); refusing to walk back "
        "past the freshness bound")
