#!/usr/bin/env python3
"""Auditoria multi-moeda de conservação de colateral BTC e slippage cruzado (SFD).

Usa exclusivamente ``int`` / ``Fraction`` (zero floats perto de dinheiro) para:
1. Verificar se a soma de passivos em múltiplas moedas ``SATX`` convertidos a BTC
   permanece integralmente coberta pelas reservas em BTC do protocolo.
2. Comparar o custo efetivo (taxa + slippage linear/constante) entre uma rota
   direta ``A → B`` e uma rota indireta ``A → BTC/USD → B``.
"""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from typing import Any

BPS = 10_000


class CrossPairAuditError(ValueError):
    """Entrada inválida na auditoria multi-moeda."""


def _exact_non_negative(val: Any, label: str) -> Fraction:
    if isinstance(val, bool) or isinstance(val, float):
        raise CrossPairAuditError(f"{label} não aceita bool nem float: {val!r}")
    try:
        frac = Fraction(val)
    except (TypeError, ValueError, ZeroDivisionError) as exc:
        raise CrossPairAuditError(f"{label} inválido: {val!r}") from exc
    if frac < 0:
        raise CrossPairAuditError(f"{label} deve ser >= 0, obtido {val!r}")
    return frac


def _canonical_sha256(payload: dict[str, Any]) -> str:
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def audit_collateral_conservation(
    currencies: list[dict[str, Any]],
    total_reserve_btc: int | Fraction | str,
) -> dict[str, Any]:
    """Confere conservação exata de colateral BTC entre todas as moedas SATX."""
    reserve = _exact_non_negative(total_reserve_btc, "total_reserve_btc")
    if not isinstance(currencies, list) or not currencies:
        raise CrossPairAuditError("currencies deve ser uma lista não vazia")

    total_liability_btc = Fraction(0)
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []

    for item in currencies:
        symbol = str(item.get("symbol", "")).strip().upper()
        if not symbol or symbol in seen:
            raise CrossPairAuditError(f"símbolo inválido ou duplicado: {symbol!r}")
        seen.add(symbol)
        supply = _exact_non_negative(item.get("supply"), f"{symbol}.supply")
        btc_per_unit = _exact_non_negative(item.get("btc_per_unit"), f"{symbol}.btc_per_unit")
        if btc_per_unit == 0:
            raise CrossPairAuditError(f"{symbol}.btc_per_unit deve ser > 0")
        liability = supply * btc_per_unit
        total_liability_btc += liability
        rows.append({
            "symbol": symbol,
            "supply": str(supply),
            "btc_per_unit": str(btc_per_unit),
            "liability_btc": str(liability),
        })

    surplus = reserve - total_liability_btc
    conserved = surplus >= 0
    core: dict[str, Any] = {
        "schema_version": 1,
        "conserved": conserved,
        "total_reserve_btc": str(reserve),
        "total_liability_btc": str(total_liability_btc),
        "surplus_btc": str(surplus),
        "currencies": sorted(rows, key=lambda r: r["symbol"]),
    }
    return {**core, "sha256": _canonical_sha256(core)}


def compare_swap_routes(
    amount_in: int | Fraction | str,
    direct_fee_bps: int,
    direct_slippage_bps: int,
    hop1_fee_bps: int,
    hop1_slippage_bps: int,
    hop2_fee_bps: int,
    hop2_slippage_bps: int,
) -> dict[str, Any]:
    """Compara fração líquida recebida entre rota direta e rota em 2 saltos."""
    amt = _exact_non_negative(amount_in, "amount_in")
    if amt == 0:
        raise CrossPairAuditError("amount_in deve ser > 0")

    def _apply_bps(value: Fraction, fee_bps: int, slip_bps: int) -> Fraction:
        if any(isinstance(x, bool) or not isinstance(x, int) or x < 0 or x >= BPS for x in (fee_bps, slip_bps)):
            raise CrossPairAuditError("taxas e slippage devem ser inteiros em [0, 9999]")
        return value * Fraction(BPS - fee_bps, BPS) * Fraction(BPS - slip_bps, BPS)

    direct_out = _apply_bps(amt, direct_fee_bps, direct_slippage_bps)
    indirect_out = _apply_bps(
        _apply_bps(amt, hop1_fee_bps, hop1_slippage_bps),
        hop2_fee_bps,
        hop2_slippage_bps,
    )
    if direct_out > indirect_out:
        best = "DIRECT"
    elif indirect_out > direct_out:
        best = "INDIRECT"
    else:
        best = "TIE"

    return {
        "amount_in": str(amt),
        "direct_out_exact": str(direct_out),
        "indirect_out_exact": str(indirect_out),
        "difference_exact": str(direct_out - indirect_out),
        "best_route": best,
    }
