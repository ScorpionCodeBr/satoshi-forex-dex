# Cycle-3 integration seams (2026-12-17): the parallel fronts
# judged where they touch. (1) The per-operator transport was
# built beside grid v2 early settlement, not on top of it: its
# outcome validation delegates to the announcement's own message
# builder, so a v2 announcement must admit step 73 (the one
# in-band representative, docs/early-v2-edge-council.md) and
# refuse 74, while the legacy v1 announcement refuses 73 -- no
# transport-side step table may drift from the signed grid.
# (2) Insured terms v2 and grid v2 share a version number and
# nothing else: insurance is a cohort epoch, grid v2 names the
# per-vault grid, and asking the driver for both without a cohort
# pin refuses by name before any chain read or file.
# Test keys only; no real funds.

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import lifecycle  # noqa: E402
import wp5  # noqa: E402
from prototype.oracle import early_settlement as es  # noqa: E402
from prototype.oracle import early_transport as et  # noqa: E402

CREATED = 1_700_000_000
P0 = 9_000_000


def make_event(grid_version):
    return es.EarlyThresholdEvent(
        event_id="seam-early", vault_id_hex="22" * 32,
        currency="USD", starts_at=CREATED + 3_600,
        maturity=CREATED + 604_800, leverage_class="2x",
        now=CREATED - 60, grid_version=grid_version)


class TransportGridV2SeamTest(unittest.TestCase):
    def test_transport_judges_the_signed_grid_not_a_table(self):
        row = lifecycle.cet_payout(P0, 10_000, 222_222, 73, "2x", 2)
        outcome = {"step": 73, "user_sats": row["user_sats"],
                   "hp_sats": row["hp_sats"]}
        v2 = make_event(2).announcement
        self.assertEqual(
            et.validate_outcome("threshold", v2, outcome), outcome)
        self.assertEqual(
            et.outcome_messages("threshold", v2, outcome),
            [es.early_message(v2, 73, row["user_sats"],
                              row["hp_sats"])])
        with self.assertRaises(es.EarlySettlementError):
            et.validate_outcome("threshold", v2,
                                dict(outcome, step=74))
        # The same step on the legacy announcement has no message:
        # v1's trigger zone ends at its own edge.
        v1 = make_event(1).announcement
        with self.assertRaises(es.EarlySettlementError):
            et.validate_outcome("threshold", v1, outcome)

    def test_insured_v2_and_grid_v2_are_not_one_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(wp5.Wp5Error) as caught:
                wp5.setup_vault(
                    tmp, currency="USD", p0_cents=P0,
                    user_utxo=None, hp_utxo=None,
                    user_change_script=None, hp_change_script=None,
                    grid_version=2,
                    insurance={"epoch_id": "e1"})
            self.assertIn("cohort pin", str(caught.exception))
            self.assertEqual(list(Path(tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
