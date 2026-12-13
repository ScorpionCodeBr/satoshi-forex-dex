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

import json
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


class ChainViewError(Exception):
    pass


def _fetch_json(url, timeout=15):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _balance(stats):
    return stats["funded_txo_sum"] - stats["spent_txo_sum"]


def parse_address_stats(payload, address):
    """Validate an Esplora /address payload; return the balance view.

    Fail closed on any shape surprise: a malformed or mismatched
    payload must never read as a zero (or funded) balance.
    """
    if not isinstance(payload, dict) or payload.get("address") != address:
        raise ChainViewError(f"address payload mismatch for {address}")
    view = {}
    for key in ("chain_stats", "mempool_stats"):
        stats = payload.get(key)
        if not isinstance(stats, dict):
            raise ChainViewError(f"missing {key} for {address}")
        for field in ("funded_txo_sum", "spent_txo_sum", "tx_count"):
            value = stats.get(field)
            if not isinstance(value, int) or isinstance(value, bool) \
                    or value < 0:
                raise ChainViewError(
                    f"bad {key}.{field}={value!r} for {address}")
        view[key] = stats
    confirmed = _balance(view["chain_stats"])
    mempool = _balance(view["mempool_stats"])
    return {
        "address": address,
        "confirmed_sats": confirmed,
        "mempool_sats": mempool,
        "tx_count": view["chain_stats"]["tx_count"],
        "mempool_tx_count": view["mempool_stats"]["tx_count"],
        "funding_need_sats": FUNDING_NEED_SATS,
        "shortfall_sats": max(0, FUNDING_NEED_SATS - confirmed),
        "ready": confirmed >= FUNDING_NEED_SATS,
    }


def address_status(address, fetch=_fetch_json, endpoints=ENDPOINTS):
    """Balance view from the first endpoint that answers validly.

    Records which endpoint verified the answer; raises ChainViewError
    listing every failure when none does (never fabricates a zero).
    """
    errors = []
    for label, base in endpoints:
        try:
            view = parse_address_stats(fetch(f"{base}/address/{address}"),
                                       address)
        except Exception as exc:  # network, HTTP, JSON, shape
            errors.append(f"{label}: {exc}")
            continue
        view["source"] = label
        return view
    raise ChainViewError(
        f"no Signet API answered for {address} ({'; '.join(errors)})")


def funding_status(addresses=None, fetch=_fetch_json, endpoints=ENDPOINTS):
    """WP5 funding gate: every wallet ready on confirmed funds."""
    addresses = DEFAULT_ADDRESSES if addresses is None else addresses
    wallets = {name: address_status(addr, fetch=fetch, endpoints=endpoints)
               for name, addr in addresses.items()}
    return {"wallets": wallets,
            "ready": all(w["ready"] for w in wallets.values())}
