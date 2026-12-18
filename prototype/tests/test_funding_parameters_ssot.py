# Funding parameters, one source of truth (reconciled
# 2026-12-17; record in
# docs/router-tail-quote-v2-and-funding-parameters-2026-12-17.md).
#
# Three places disagreed: spec/params.json and RISKS.md R4
# carried the old 1-8% stability band, DECISIONS.md 21-22/34
# decided and wired a 3%-to-12% kinked curve, and insurance.py
# caps a governance rate at 800 bp. The council named two
# quantities instead of deleting one: the CURVE is the fee in
# the wired motor; [100, 800] bp is the legacy governance
# accrual path and its replay forgery bound. These tests pin
# params.json, funding_curve.py, insurance.py and the normative
# documents to each other, so the next drift fails here.
# Dated records (councils, audits, PHASE1 slice history) are
# history and deliberately not scanned.

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "prototype"))
sys.path.insert(0, str(ROOT / "prototype" / "oracle"))

import funding_curve as fc  # noqa: E402
import insurance  # noqa: E402

PARAMS = json.loads((ROOT / "spec" / "params.json").read_text())


def val(key):
    return PARAMS["fees"][key]["value"]


class FundingSsotTest(unittest.TestCase):
    def test_params_curve_is_the_code_curve(self):
        self.assertEqual(
            fc.COUNCIL_CAPPED_KNOTS,
            ((0, val("funding_curve_base_bps_per_year")),
             (val("funding_curve_kink_utilisation_bps"),
              val("funding_curve_base_bps_per_year")),
             (val("funding_curve_full_utilisation_bps"),
              val("funding_curve_hard_cap_bps_per_year"))))
        self.assertEqual(fc.FUND_PERCENT,
                         PARAMS["insurance"]
                         ["stability_fee_to_fund_percent"]["value"])
        self.assertEqual(fc.FUND_PERCENT,
                         insurance.STABILITY_FUND_PERCENT)

    def test_params_governance_is_the_code_bound(self):
        self.assertEqual(
            (val("governance_accrual_min_bps_per_year"),
             val("governance_accrual_max_bps_per_year"),
             val("governance_accrual_default_bps_per_year")),
            (insurance.STABILITY_MIN_BPS,
             insurance.STABILITY_MAX_BPS,
             insurance.STABILITY_DEFAULT_BPS))
        # The old band lives only under superseded.
        self.assertNotIn("stability_min_bps_per_year",
                         PARAMS["fees"])
        self.assertEqual(
            PARAMS["superseded"]["stability_fee_band"]
            ["max_bps_per_year"], 800)

    def test_curve_and_bound_are_different_quantities(self):
        # No 1% floor under the curve, and 3% is a knot: every
        # utilisation prices at least 300 bp.
        self.assertEqual(
            min(fc.kinked_funding_rate_bps(u)
                for u in range(0, 20_001, 250)), 300)
        self.assertEqual(fc.kinked_funding_rate_bps(10_000), 1_200)
        self.assertEqual(fc.kinked_funding_rate_bps(99_999), 1_200)
        self.assertTrue(fc.mint_paused_at_funding_cap(10_001))
        # A rate the curve legitimately charges (985 bp at
        # 9,523 bp utilisation, DECISIONS.md 34) still refuses
        # on the governance path: the bound was never widened.
        self.assertEqual(fc.kinked_funding_rate_bps(9_523), 985)
        insurance.InsuranceKeeper._require_rate(800)
        for rate in (99, 801, 985, 1_200):
            with self.assertRaises(insurance.InsuranceError):
                insurance.InsuranceKeeper._require_rate(rate)

    def test_normative_documents_tell_the_same_story(self):
        surfaces = {rel: (ROOT / rel).read_text() for rel in (
            "WHITEPAPER.md", "WHITEPAPER.pt-BR.md", "RISKS.md",
            "RISKS.pt-BR.md", "scripts/check_docs_sync.py")}
        self.assertIn("3% APY to 80% utilisation, 12% hard cap "
                      "at 100%", surfaces["WHITEPAPER.md"])
        self.assertIn("3% ao ano até 80% de utilização, teto "
                      "duro de 12% a 100%",
                      surfaces["WHITEPAPER.pt-BR.md"])
        self.assertIn("12% APY hard cap", surfaces["RISKS.md"])
        self.assertIn("teto duro de 12%", surfaces["RISKS.pt-BR.md"])
        for rel, stale in (
                ("WHITEPAPER.md", "1–8% APY, default 3%"),
                ("WHITEPAPER.pt-BR.md", "1–8% ao ano, padrão 3%"),
                ("RISKS.md", "rises to 8% APY automatically"),
                ("RISKS.pt-BR.md",
                 "sobe a 8% ao ano automaticamente")):
            self.assertNotIn(stale, surfaces[rel], rel)
        # The checker builds its needle from params and lists
        # the old band only as a stale phrase to keep gone.
        checker = surfaces["scripts/check_docs_sync.py"]
        self.assertIn("funding_curve_hard_cap_bps_per_year", checker)
        self.assertIn("superseded funding band absent", checker)
        self.assertNotIn('("stability band"', checker)


if __name__ == "__main__":
    unittest.main()
