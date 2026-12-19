"""Testes unitários para prototype/cross_pair_audit.py (apenas stdlib unittest)."""
from __future__ import annotations

import unittest

from prototype.cross_pair_audit import (
    CrossPairAuditError,
    audit_collateral_conservation,
    compare_swap_routes,
)


class CrossPairAuditTests(unittest.TestCase):
    def test_conservacao_colateral_detecta_superavit_e_deficit(self) -> None:
        ok = audit_collateral_conservation(
            [
                {"symbol": "SATUSD", "supply": "100000", "btc_per_unit": "1/100000"},
                {"symbol": "SATBRL", "supply": "500000", "btc_per_unit": "1/500000"},
            ],
            total_reserve_btc="3",
        )
        self.assertTrue(ok["conserved"])
        self.assertEqual(ok["total_liability_btc"], "2")
        self.assertEqual(ok["surplus_btc"], "1")

        bad = audit_collateral_conservation(
            [{"symbol": "SATUSD", "supply": "100000", "btc_per_unit": "1/50000"}],
            total_reserve_btc="1",
        )
        self.assertFalse(bad["conserved"])
        self.assertEqual(bad["surplus_btc"], "-1")

    def test_compare_swap_routes_exato(self) -> None:
        res = compare_swap_routes(
            amount_in="10000",
            direct_fee_bps=30,
            direct_slippage_bps=120,
            hop1_fee_bps=5,
            hop1_slippage_bps=15,
            hop2_fee_bps=5,
            hop2_slippage_bps=15,
        )
        self.assertEqual(res["best_route"], "INDIRECT")

        with self.assertRaises(CrossPairAuditError):
            audit_collateral_conservation(
                [{"symbol": "SATUSD", "supply": 100.0, "btc_per_unit": "1/100"}],
                total_reserve_btc="2",
            )
        with self.assertRaises(CrossPairAuditError):
            compare_swap_routes("100", 10_000, 0, 0, 0, 0, 0)


if __name__ == "__main__":
    unittest.main()
