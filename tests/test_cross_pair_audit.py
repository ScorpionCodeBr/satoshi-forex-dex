"""Testes unitários para prototype/cross_pair_audit.py."""
from __future__ import annotations

import pytest

from prototype.cross_pair_audit import (
    CrossPairAuditError,
    audit_collateral_conservation,
    compare_swap_routes,
)


def test_conservacao_colateral_detecta_superavit_e_deficit():
    ok = audit_collateral_conservation(
        [
            {"symbol": "SATUSD", "supply": "100000", "btc_per_unit": "1/100000"},
            {"symbol": "SATBRL", "supply": "500000", "btc_per_unit": "1/500000"},
        ],
        total_reserve_btc="3",
    )
    assert ok["conserved"] is True
    assert ok["total_liability_btc"] == "2"
    assert ok["surplus_btc"] == "1"

    bad = audit_collateral_conservation(
        [{"symbol": "SATUSD", "supply": "100000", "btc_per_unit": "1/50000"}],
        total_reserve_btc="1",
    )
    assert bad["conserved"] is False
    assert bad["surplus_btc"] == "-1"


def test_compare_swap_routes_exato():
    res = compare_swap_routes(
        amount_in="10000",
        direct_fee_bps=30,
        direct_slippage_bps=120,
        hop1_fee_bps=5,
        hop1_slippage_bps=15,
        hop2_fee_bps=5,
        hop2_slippage_bps=15,
    )
    assert res["best_route"] == "INDIRECT"

    with pytest.raises(CrossPairAuditError):
        audit_collateral_conservation(
            [{"symbol": "SATUSD", "supply": 100.0, "btc_per_unit": "1/100"}],
            total_reserve_btc="2",
        )
    with pytest.raises(CrossPairAuditError):
        compare_swap_routes("100", 10_000, 0, 0, 0, 0, 0)
