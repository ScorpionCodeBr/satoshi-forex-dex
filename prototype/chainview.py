# SFD Phase 1 read-only Signet chain view (PHASE1_PLAN.md WP4/WP5).
#
# The local node cannot sync on this VM (P2P egress blocked, see
# WP1_ENVIRONMENT.md), so the chain view comes from a public Esplora
# API: blockstream.info first, mempool.space as fallback (both serve
# the same /address/<addr> shape). This module only reads: it builds,
# signs, and broadcasts nothing. Its job is to answer the WP1/WP5
# funding question -- have faucet coins arrived, and are they enough
# for the two prototype vaults? -- without trusting a single endpoint
# or a hand-copied balance.
#
# Funding need per wallet (PHASE1_PLAN.md WP1/WP5, verified in
# simulate.py): 231,111 sats collateral (111,111 SATUSD + 120,000
# SATEUR) + 10,000 sats fee budget = 241,111 sats. Readiness is judged
# on the confirmed balance only; mempool funds are reported but never
# counted, so an unconfirmed faucet drip cannot green-light WP5.
#
# The gate is about two distinct wallets, not any funded address:
# funding_status requires exactly the sfd-user and sfd-hp roles at
# two different, checksum-valid Signet (tb1) addresses. The same
# address in both roles would count one 241,111-sat balance twice
# and green-light WP5 with half the coins; an empty or single-wallet
# mapping was vacuously "ready" the same way (all() of nothing).
# Both reproduced before the guard. Address validation also keeps a
# mainnet (bc1) address or a path-shaped string out of the API URL.
#
# The figures must also be internally possible: an Esplora payload
# claiming 241,111 funded sats in zero transactions / zero funded
# outputs, one with the txo counts missing entirely, and one whose
# mempool spends more outputs and sats than ever funded the address
# all read "ready" before the consistency checks in
# parse_address_stats (reproduced 2026-12-13). Sums without the
# outputs and transactions that carry them are not a balance.
#
# And no single endpoint decides: address_status used to return the
# first valid answer, so one endpoint claiming 241,111 confirmed
# sats green-lit WP5 while the other endpoint -- never asked --
# reported an empty wallet (reproduced 2026-12-13). Every endpoint
# is now asked and the verdict is the lowest confirmed balance any
# of them reports: disagreement can only block, never fund. The
# per-endpoint figures travel in "sources" so the preflight can
# re-derive that minimum instead of trusting it. A lone answering
# endpoint still reports its balance and shortfall (useful while
# waiting for faucet coins), but it cannot read ready: with the
# other endpoint erroring instead of disagreeing, one claim of
# 241,111 still green-lit WP5 (reproduced 2026-12-13), against
# the plan's "never depend on one" mitigation. Readiness requires
# every configured endpoint to answer validly; duplicate labels or
# bases are refused, so one endpoint listed twice is not
# corroboration either.
#
# And the read itself is bounded and pinned to the endpoint asked:
# the fetch used to follow redirects and read the body unbounded, so
# a 30x to another host serving a plausible funded payload answered
# as the named endpoint, and a 5 MiB body was buffered whole before
# any content gate ran (both reproduced 2026-12-14; the live address
# payload is 272 bytes). Redirects now refuse, the final URL must be
# the URL asked, the body is chunk-read under a 64 KiB cap and a
# total deadline (the socket timeout alone is per-recv, so a
# slow-drip could hold the funding gate open indefinitely), and
# invalid UTF-8 refuses instead of replacement-decoding.
#
# The payload bytes must also determine one balance: the endpoint
# JSON was parsed last-wins on duplicate names, so a payload
# carrying an empty "chain_stats" first and a funded one second
# read ready at exactly 241,111 sats (reproduced 2026-12-13)
# while a first-wins reader audits an empty wallet -- and both
# endpoints serving the same ambiguous bytes would corroborate
# the funded reading. Duplicate names at any depth and the
# non-JSON constants NaN/Infinity now refuse at fetch time, the
# same strict load the ledger and the oracle registry already
# use; the endpoint counts as not answering, never as funded.

import json
import time
import urllib.request

ENDPOINTS = (
    ("blockstream.info", "https://blockstream.info/signet/api"),
    ("mempool.space", "https://mempool.space/signet/api"),
)

# Public Signet addresses from WP1_ENVIRONMENT.md (testnet only, no
# value, no private material). Overridable from the CLI.
DEFAULT_ADDRESSES = {
    "sfd-user": "tb1qg2zq3lc0jrzmsyq0wtrw59l775nvpx9kwl4sy2",
    "sfd-hp": "tb1q297wdy88t4d3k0a5cmgzlnl0hey7cftxkcrly6",
}

COLLATERAL_SATS_PER_WALLET = 111_111 + 120_000  # SATUSD + SATEUR
FEE_BUDGET_SATS = 10_000
FUNDING_NEED_SATS = COLLATERAL_SATS_PER_WALLET + FEE_BUDGET_SATS  # 241,111

# No address can hold more than the whole supply, on Signet either.
MAX_MONEY_SATS = 21_000_000 * 100_000_000


class ChainViewError(Exception):
    pass


# Bech32/bech32m (BIP 173/350) decoding, just enough to prove an
# address is a checksum-valid Signet witness address before it is
# put in an API URL or counted toward the funding gate.
_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_BECH32_CONST = 1
_BECH32M_CONST = 0x2BC830A3


def _bech32_polymod(values):
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ value
        for i, gen in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA,
                                 0x3D4233DD, 0x2A1462B3)):
            if (top >> i) & 1:
                chk ^= gen
    return chk


def _convertbits(data, frombits, tobits):
    acc = bits = 0
    out = []
    maxv = (1 << tobits) - 1
    for value in data:
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            out.append((acc >> bits) & maxv)
    if bits >= frombits or ((acc << (tobits - bits)) & maxv):
        return None
    return out


def validate_signet_address(address):
    """Return `address` if it is a canonical Signet witness address.

    Lowercase tb1 only (the WP1 wallets are P2WPKH; P2WSH and P2TR
    shapes are accepted, nothing else): witness v0 must carry the
    bech32 checksum and a 20- or 32-byte program, v1 the bech32m
    checksum and a 32-byte program. Raises ChainViewError otherwise
    -- a mainnet address, a typo'd checksum, or a string shaped
    like a URL path must never reach the API or the gate.
    """
    if not isinstance(address, str) or address != address.lower() \
            or not address.startswith("tb1") or len(address) > 90:
        raise ChainViewError(f"not a Signet tb1 address: {address!r}")
    data = []
    for char in address[3:]:
        value = _BECH32_CHARSET.find(char)
        if value < 0:
            raise ChainViewError(
                f"bad bech32 character in address: {address!r}")
        data.append(value)
    if len(data) < 6:
        raise ChainViewError(f"address too short: {address!r}")
    hrp_expand = [ord(c) >> 5 for c in "tb"] + [0] \
        + [ord(c) & 31 for c in "tb"]
    checksum = _bech32_polymod(hrp_expand + data)
    version = data[0]
    program = _convertbits(data[1:-6], 5, 8)
    if program is None:
        raise ChainViewError(f"bad witness program: {address!r}")
    if version == 0 and checksum == _BECH32_CONST \
            and len(program) in (20, 32):
        return address
    if version == 1 and checksum == _BECH32M_CONST \
            and len(program) == 32:
        return address
    raise ChainViewError(
        f"not a v0/v1 Signet witness address: {address!r}")


def strict_json_loads(text, what="endpoint payload"):
    """Parse endpoint JSON refusing duplicate names and constants.

    Python's default parser is last-wins on duplicate object
    names and accepts NaN/Infinity (RFC 8259 section 4 leaves
    duplicate behaviour unpredictable). A funding verdict must
    be a function of the bytes both endpoints served, not of
    which pair a parser kept, so ambiguity is a ChainViewError
    -- the endpoint did not answer validly.
    """
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ChainViewError(
                    f"{what} carries duplicate key {key!r}; "
                    "refusing an ambiguous payload")
            obj[key] = value
        return obj

    def no_constants(name):
        raise ChainViewError(
            f"{what} carries non-JSON constant {name}; refusing")

    try:
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants)
    except ChainViewError:
        raise
    except (ValueError, TypeError) as exc:
        raise ChainViewError(f"{what} is not valid JSON: {exc}") from exc


# Live address payload measured 2026-12-14: 272 bytes from both
# endpoints. The shape is fixed (two stat blocks), so 64 KiB is
# generous headroom, not a tight fit.
MAX_RESPONSE_BYTES = 64 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A redirect is a different answerer than the endpoint named in
    # "sources"; refusing surfaces as an HTTPError, i.e. that
    # endpoint did not answer.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _fetch_json(url, timeout=15):
    deadline = time.monotonic() + timeout
    with _OPENER.open(url, timeout=timeout) as resp:
        if resp.geturl() != url:
            raise ChainViewError(
                f"endpoint answered from {resp.geturl()!r}, "
                f"not {url!r}; refusing")
        chunks, total = [], 0
        while True:
            if time.monotonic() > deadline:
                raise ChainViewError(
                    f"endpoint body exceeded {timeout}s total; "
                    "refusing a slow-drip answer")
            chunk = resp.read1(8192) if hasattr(resp, "read1") \
                else resp.read(8192)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_RESPONSE_BYTES:
                raise ChainViewError(
                    f"endpoint body over {MAX_RESPONSE_BYTES} bytes; "
                    "refusing")
            chunks.append(chunk)
    try:
        text = b"".join(chunks).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ChainViewError(f"endpoint body is not UTF-8: {exc}") \
            from exc
    return strict_json_loads(text)


def _balance(stats):
    return stats["funded_txo_sum"] - stats["spent_txo_sum"]


def parse_address_stats(payload, address):
    """Validate an Esplora /address payload; return the balance view.

    Fail closed on any shape surprise: a malformed or mismatched
    payload must never read as a zero (or funded) balance.
    """
    validate_signet_address(address)
    if not isinstance(payload, dict) or payload.get("address") != address:
        raise ChainViewError(f"address payload mismatch for {address}")
    view = {}
    for key in ("chain_stats", "mempool_stats"):
        stats = payload.get(key)
        if not isinstance(stats, dict):
            raise ChainViewError(f"missing {key} for {address}")
        for field in ("funded_txo_count", "funded_txo_sum",
                      "spent_txo_count", "spent_txo_sum", "tx_count"):
            value = stats.get(field)
            if not isinstance(value, int) or isinstance(value, bool) \
                    or value < 0:
                raise ChainViewError(
                    f"bad {key}.{field}={value!r} for {address}")
        # Sums travel in outputs inside transactions: a positive
        # sum with zero outputs, or outputs with zero transactions,
        # is a shape no chain produces.
        for side in ("funded", "spent"):
            if stats[f"{side}_txo_sum"] > 0 \
                    and stats[f"{side}_txo_count"] == 0:
                raise ChainViewError(
                    f"{key}.{side}_txo_sum without outputs "
                    f"for {address}")
            if stats[f"{side}_txo_count"] > 0 \
                    and stats["tx_count"] == 0:
                raise ChainViewError(
                    f"{key}.{side}_txo_count without transactions "
                    f"for {address}")
        view[key] = stats
    chain, mempool_stats = view["chain_stats"], view["mempool_stats"]
    # Confirmed spends cannot exceed confirmed funding; a payload
    # claiming otherwise is not a balance, it is a broken endpoint.
    # (Mempool spends may exceed mempool funding -- they spend
    # confirmed coins -- so only the chain side is held to this.)
    if chain["spent_txo_sum"] > chain["funded_txo_sum"] \
            or chain["spent_txo_count"] > chain["funded_txo_count"]:
        raise ChainViewError(
            f"chain spent exceeds funded for {address}")
    # Across both views nothing can be spent that never funded the
    # address: mempool spends draw on confirmed coins plus mempool
    # funding, never on more than the two together.
    for field in ("txo_count", "txo_sum"):
        if chain[f"spent_{field}"] + mempool_stats[f"spent_{field}"] \
                > chain[f"funded_{field}"] \
                + mempool_stats[f"funded_{field}"]:
            raise ChainViewError(
                f"total spent {field} exceeds funded for {address}")
    confirmed = _balance(chain)
    if confirmed > MAX_MONEY_SATS:
        raise ChainViewError(
            f"confirmed balance above total supply for {address}")
    mempool = _balance(mempool_stats)
    return {
        "address": address,
        "confirmed_sats": confirmed,
        "mempool_sats": mempool,
        "tx_count": chain["tx_count"],
        "mempool_tx_count": mempool_stats["tx_count"],
        "funding_need_sats": FUNDING_NEED_SATS,
        "shortfall_sats": max(0, FUNDING_NEED_SATS - confirmed),
        "ready": confirmed >= FUNDING_NEED_SATS,
    }


def address_status(address, fetch=_fetch_json, endpoints=ENDPOINTS):
    """Conservative balance view across every endpoint that answers.

    All endpoints are asked; the returned view is the one with the
    lowest confirmed balance (ties keep endpoint order), so an
    endpoint claiming funds the others do not see cannot green-light
    WP5 on its own. "source" names that conservative endpoint and
    "sources" carries every answering endpoint's confirmed figure
    for re-derivation. "ready" additionally requires every
    configured endpoint to have answered validly ("corroborated"):
    a lone answer reports balance and shortfall but never reads
    ready, and "endpoint_errors" names who did not answer. Raises
    ChainViewError listing every failure when none answers validly
    (never fabricates a zero), and when the endpoint list itself
    repeats a label or a base (one endpoint twice is not two).
    """
    validate_signet_address(address)
    labels = [label for label, _ in endpoints]
    bases = [base for _, base in endpoints]
    if len(set(labels)) != len(labels) \
            or len(set(bases)) != len(bases):
        raise ChainViewError(
            f"duplicate endpoint label or base: {endpoints!r}")
    errors, views = [], []
    for label, base in endpoints:
        try:
            view = parse_address_stats(fetch(f"{base}/address/{address}"),
                                       address)
        except Exception as exc:  # network, HTTP, JSON, shape
            errors.append(f"{label}: {exc}")
            continue
        view["source"] = label
        views.append(view)
    if not views:
        raise ChainViewError(
            f"no Signet API answered for {address} "
            f"({'; '.join(errors)})")
    conservative = min(views, key=lambda v: v["confirmed_sats"])
    conservative["sources"] = {v["source"]: v["confirmed_sats"]
                               for v in views}
    conservative["corroborated"] = len(views) == len(endpoints)
    conservative["endpoint_errors"] = errors
    conservative["ready"] = conservative["corroborated"] \
        and conservative["confirmed_sats"] >= FUNDING_NEED_SATS
    return conservative


def funding_status(addresses=None, fetch=_fetch_json, endpoints=ENDPOINTS):
    """WP5 funding gate: both wallets ready on confirmed funds.

    Exactly the sfd-user and sfd-hp roles, at two distinct Signet
    addresses, checked before any network call: one address in
    both roles counts its balance twice, and an empty or
    single-wallet mapping is vacuously ready under all().
    """
    addresses = DEFAULT_ADDRESSES if addresses is None else addresses
    if not isinstance(addresses, dict) \
            or set(addresses) != set(DEFAULT_ADDRESSES):
        raise ChainViewError(
            "funding gate needs exactly the sfd-user and sfd-hp "
            f"wallets, got {sorted(addresses) if isinstance(addresses, dict) else addresses!r}")
    for addr in addresses.values():
        validate_signet_address(addr)
    if addresses["sfd-user"] == addresses["sfd-hp"]:
        raise ChainViewError(
            "sfd-user and sfd-hp are the same address; one balance "
            "cannot fund both sides of the vaults")
    wallets = {name: address_status(addr, fetch=fetch, endpoints=endpoints)
               for name, addr in addresses.items()}
    return {"wallets": wallets,
            "ready": all(w["ready"] for w in wallets.values())}
