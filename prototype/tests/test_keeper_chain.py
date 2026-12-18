# Offline tests for v1.0 slice A13 (keeper_chain.py): the
# emulated auto-roll keeper's due decision executed through
# injected chain actions. The fake actions record every call and
# return the planned amounts, so these tests prove the policy
# table -- signed rolls, refusal/timeout settles the attested CET
# and never refunds, oracle silence refunds at the locktime --
# while regtest/rehearse_keeper.py proves the same table under
# real consensus. Rounds are built and signed through the real
# attestation path, as in test_autoroll.py; prices are synthetic.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import attestation_v2  # noqa: E402
import autoroll  # noqa: E402
import engine  # noqa: E402
import keeper_chain  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_700_000_000
MATURITY = NOW + lifecycle.MATURITY_SECONDS
REFUND_LOCKTIME = MATURITY + keeper_chain.REFUND_GRACE_SECONDS
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")
FUNDING_TXID = "cd" * 32


def _book(leg, values):
    # Venue names come from the protocol's own LEG_SOURCES, so
    # this fixture names no venue itself.
    names = sorted(oracle.LEG_SOURCES[leg])
    names = (["ecb"] if "ecb" in names else []) \
        + [n for n in names if n != "ecb"]
    return dict(zip(names, values))


def signed(price_cents=9_000_000, twap_end=NOW - 60, now=NOW):
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None, price_cents)
    rnd, halts = attestation_v2.build_round_v2(
        selection=selection, twap_end=twap_end,
        btc_usd_spot_prices=_book("btc_usd_spot",
                                  (90_010.0, 89_990.0, 90_000.0)),
        btc_eur_spot_prices=_book("btc_eur_spot",
                                  (83_340.0, 83_330.0, 83_333.33)),
        eur_usd_prices=_book("eur_usd", (1.0855, 1.0800, 1.0801)),
        ecb_date="2023-11-14", threshold_tier="normal",
        oracle_set_id=ORACLE_SET_ID, now=now)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS["normal"])


class FakeActions:
    """Recording chain: returns exactly the planned amounts,
    unless a test corrupts one to prove the keeper checks."""

    def __init__(self):
        self.calls = []
        self.corrupt_cet = False

    def settle_cet(self, registration, plan):
        self.calls.append(("cet", registration["vault_id"], plan))
        outputs = [plan["user_output_sats"]]
        if plan["hp_output_sats"]:
            outputs.append(plan["hp_output_sats"])
        if self.corrupt_cet:
            outputs[0] += 1
        return {"txid": "11" * 32, "outputs_sats": outputs}

    def roll(self, registration, plan, cet):
        self.calls.append(("roll", registration["vault_id"], plan))
        outputs = [plan["new_total_sats"]]
        if plan["withdrawal_sats"]:
            outputs.append(plan["withdrawal_sats"])
        return {"txid": "22" * 32, "outputs_sats": outputs}

    def refund(self, registration):
        self.calls.append(("refund", registration["vault_id"], None))
        each = registration["collateral_sats_per_side"] \
            - registration["refund_fee_each_sats"]
        return {"txid": "33" * 32, "outputs_sats": [each, each]}


def make(actions=None, register=True):
    eng = engine.Engine()
    eng.open_vault("vault-1", currency="USD", mint_cents=10_000,
                   user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
                   oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    minted = eng.mint("vault-1", signed(twap_end=NOW - 300),
                      stress_fired=False, breaker_active=False, now=NOW)
    assert minted.applied, minted.failures
    keeper = autoroll.AutoRollKeeper(eng)
    keeper.watch("vault-1")
    actions = actions or FakeActions()
    chain = keeper_chain.ChainKeeper(keeper, actions)
    if register:
        chain.register("vault-1", funding_txid=FUNDING_TXID,
                       funding_vout=0)
    return chain, actions


def flagged(chain, price=6_300_000):
    result = chain.check("vault-1", signed(price),
                         stress_fired=False, breaker_active=False,
                         now=NOW)
    assert result.action == autoroll.ACTION_DUE_FLAGGED, result
    return result


def began(chain, price=6_300_000):
    return chain.begin(
        "vault-1", signed(price, twap_end=NOW + 60, now=NOW + 120),
        stress_fired=False, breaker_active=False, now=NOW + 120)


class PlanTest(unittest.TestCase):
    STATE = {"p0_cents": 9_000_000, "mint_cents": 10_000,
             "total_sats": 222_222}

    def plan(self, price, cet_fee=200, roll_fee=200):
        return keeper_chain.plan_roll(
            self.STATE, price, cet_fee_sats=cet_fee,
            roll_fee_sats=roll_fee)

    def test_top_up_withdrawal_par_and_floor_exact(self):
        down = self.plan(6_300_000)
        self.assertEqual(
            (down["shape"], down["step"], down["user_sats"],
             down["hp_output_sats"], down["new_total_sats"],
             down["top_up_outlay_sats"]),
            ("top_up", 40, 158_730, 63_292, 317_460, 95_638))
        # Who pays: outlay = gross top-up 95,238 + both 200 fees.
        self.assertEqual(down["top_up_outlay_sats"], 95_238 + 400)
        up = self.plan(11_700_000)
        self.assertEqual(
            (up["shape"], up["step"], up["new_total_sats"],
             up["withdrawal_sats"]),
            ("withdrawal", 160, 170_940, 50_882))
        par = self.plan(9_000_000)
        self.assertEqual((par["shape"], par["top_up_outlay_sats"]),
                         ("top_up", 400))  # the two fees alone
        floor = self.plan(4_500_000)
        self.assertEqual(
            (floor["shape"], floor["user_output_sats"],
             floor["hp_output_sats"]),
            ("settlement_only", 222_022, 0))
        self.assertIn("single-output",
                      floor["settlement_only_reason"])

    def test_out_of_grid_tails_and_sub_dust(self):
        # Pre-tail both were None (blocked, refund cliff behind
        # them); now each plans its tail CET, settlement-only.
        below = self.plan(4_000_000)
        self.assertEqual(
            (below["step"], below["shape"],
             below["user_output_sats"], below["hp_output_sats"]),
            (301, "settlement_only", 222_022, 0))
        above = self.plan(19_000_000)
        self.assertEqual(
            (above["step"], above["shape"], above["user_sats"],
             above["hp_sats"], above["hp_output_sats"]),
            (302, "settlement_only", 55_556, 166_666, 166_466))
        self.assertIn("tail outcome", above["settlement_only_reason"])
        self.assertIsNone(self.plan(0))
        small = self.plan(9_000_000, cet_fee=100, roll_fee=100)
        self.assertEqual(small["shape"], "settlement_only")
        self.assertIn("dust", small["settlement_only_reason"])

    def test_deadline_is_the_earliest_clock(self):
        base = dict(now=NOW, twap_end=NOW - 60,
                    refund_locktime=REFUND_LOCKTIME)
        self.assertEqual(keeper_chain.cosign_deadline(**base),
                         NOW + 240)  # the timeout itself
        self.assertEqual(
            keeper_chain.cosign_deadline(
                **{**base, "timeout_seconds": 86_400}),
            NOW + 480)  # freshness 600 - 60 old - 60 margin
        self.assertEqual(
            keeper_chain.cosign_deadline(
                **{**base, "refund_locktime": NOW + 3_700}),
            NOW + 100)  # refund safety margin
        self.assertEqual(
            keeper_chain.cosign_deadline(
                **{**base, "refund_locktime": NOW + 10}),
            NOW)  # already passed: no waiting period


class ChainKeeperTest(unittest.TestCase):
    def test_signed_roll_books_the_engine_successor(self):
        chain, actions = make()
        flagged(chain)
        pending = began(chain)
        self.assertEqual(pending["action"], "cosign_requested")
        self.assertEqual(actions.calls, [])  # nothing broadcast yet
        result = chain.resolve("vault-1", "signed", now=NOW + 180)
        self.assertEqual(result["action"], "rolled")
        self.assertEqual(result["ledger_sync"], "exact")
        self.assertEqual(result["successor_vault_id"], "vault-1#r1")
        self.assertEqual([c[0] for c in actions.calls], ["cet", "roll"])
        successor = chain.keeper.engine.vault("vault-1#r1")
        self.assertEqual((successor["status"], successor["total_sats"]),
                         ("open", 317_460))
        self.assertEqual(chain.keeper.engine.supply_cents("USD"), 10_000)
        registration = chain.registration("vault-1#r1")
        self.assertEqual((registration["funding_txid"],
                          registration["p0_cents"],
                          registration["chain_only"]),
                         ("22" * 32, 6_300_000, False))
        self.assertEqual([e["kind"] for e in chain.journal],
                         ["registered", "cosign_requested", "rolled"])

    def test_refusal_settles_the_cet_and_never_refunds(self):
        chain, actions = make()
        flagged(chain)
        began(chain)
        result = chain.resolve("vault-1", "refused", now=NOW + 180)
        self.assertEqual((result["action"], result["cause"],
                          result["ledger_sync"]),
                         ("settled_without_roll", "refused", "exact"))
        self.assertEqual([c[0] for c in actions.calls], ["cet"])
        # The numbers behind the table: the CET pays the user
        # 158,730; the refund a naive keeper would have sent pays
        # 111,011. Refusing must not buy the HP that difference.
        self.assertEqual(result["cet"]["outputs_sats"][0], 158_730)
        self.assertEqual(111_111 - 100, 111_011)
        self.assertEqual(chain.keeper.engine.supply_cents("USD"), 0)
        self.assertEqual(chain.keeper.engine.vault("vault-1")["status"],
                         "settled")
        with self.assertRaises(keeper_chain.KeeperChainError):
            chain.expire("vault-1", now=REFUND_LOCKTIME)

    def test_silence_waits_then_times_out_late_signature_too(self):
        for response in (None, "signed"):
            with self.subTest(response=response):
                chain, actions = make()
                flagged(chain)
                pending = began(chain)
                waiting = chain.resolve("vault-1", None,
                                        now=pending["deadline"] - 1)
                self.assertEqual(waiting["action"], "waiting")
                self.assertEqual(actions.calls, [])
                result = chain.resolve(
                    "vault-1", response,
                    now=pending["deadline"] + 1)
                self.assertEqual((result["action"], result["cause"]),
                                 ("settled_without_roll", "timeout"))
                self.assertEqual([c[0] for c in actions.calls], ["cet"])

    def test_oracle_silence_refunds_only_at_the_locktime(self):
        chain, actions = make()
        waiting = chain.expire("vault-1", now=REFUND_LOCKTIME - 1)
        self.assertEqual(waiting["action"],
                         "waiting_for_refund_locktime")
        self.assertEqual(actions.calls, [])
        with self.assertRaises(keeper_chain.KeeperChainError):
            chain.expire("vault-1", now=REFUND_LOCKTIME,
                         attestation_available=True)
        result = chain.expire("vault-1", now=REFUND_LOCKTIME)
        self.assertEqual((result["action"], result["each_sats"]),
                         ("refunded", 111_011))
        self.assertEqual([c[0] for c in actions.calls], ["refund"])
        self.assertNotIn("vault-1", chain.keeper.watched())
        # Named ledger gap, not a silent reconciliation.
        self.assertIn("no refund transition",
                      chain.journal[-1]["ledger_sync"])

    def test_refund_locktime_inside_the_grace_day_refused(self):
        # C8 remainder 6, Python gate: a custom maturity + 1 s
        # (or +3,601, past the tier window) locktime registered
        # here and only failed in the Rust builder later; now
        # registration itself refuses inside the one-day grace.
        chain, _ = make(register=False)
        for short in (MATURITY + 1, MATURITY + 3_601,
                      REFUND_LOCKTIME - 1):
            with self.assertRaisesRegex(
                    keeper_chain.KeeperChainError, "grace"):
                chain.register("vault-1", funding_txid=FUNDING_TXID,
                               funding_vout=0,
                               refund_locktime=short)
        chain.register("vault-1", funding_txid=FUNDING_TXID,
                       funding_vout=0,
                       refund_locktime=REFUND_LOCKTIME)

    def test_pending_attested_vault_cannot_expire(self):
        chain, _ = make()
        flagged(chain)
        began(chain)
        with self.assertRaises(keeper_chain.KeeperChainError):
            chain.expire("vault-1", now=REFUND_LOCKTIME)

    def test_off_grid_roll_is_chain_authoritative(self):
        chain, actions = make()
        flagged(chain, price=6_250_000)
        pending = began(chain, price=6_250_000)
        self.assertFalse(pending["plan"]["exact_step"])
        result = chain.resolve("vault-1", "signed", now=NOW + 180)
        self.assertEqual(result["action"], "rolled")
        self.assertTrue(result["ledger_sync"].startswith(
            "diverged_off_grid"))
        registration = chain.registration(result["successor_vault_id"])
        self.assertTrue(registration["chain_only"])
        self.assertEqual(registration["p0_cents"], 6_255_000)
        self.assertNotIn("vault-1", chain.keeper.watched())

    def test_floor_signed_still_settles_only(self):
        chain, actions = make()
        flagged(chain, price=4_500_000)
        began(chain, price=4_500_000)
        result = chain.resolve("vault-1", "signed", now=NOW + 180)
        self.assertEqual((result["action"], result["cause"]),
                         ("settled_without_roll", "settlement_only"))
        self.assertEqual(result["cet"]["outputs_sats"], [222_022])
        self.assertEqual([c[0] for c in actions.calls], ["cet"])

    def test_out_of_range_tail_settles_never_rolls_or_refunds(self):
        # Below the floor: tail 301 settles alone even when
        # co-signed, and the ledger books the gap settlement.
        chain, actions = make()
        flagged(chain, price=6_300_000)
        pending = began(chain, price=4_000_000)
        self.assertEqual(pending["plan"]["step"], 301)
        result = chain.resolve("vault-1", "signed", now=NOW + 180)
        self.assertEqual((result["action"], result["cause"],
                          result["ledger_sync"]),
                         ("settled_without_roll", "settlement_only",
                          "exact"))
        self.assertEqual(result["cet"]["outputs_sats"], [222_022])
        self.assertEqual([c[0] for c in actions.calls], ["cet"])
        self.assertEqual(chain.keeper.engine.vault("vault-1")["status"],
                         "gap_settled")
        # Above the cap: tail 302, exactly the cap split, booked
        # as a redeem.
        chain, actions = make()
        flagged(chain, price=6_300_000)
        pending = began(chain, price=19_000_000)
        self.assertEqual(pending["plan"]["step"], 302)
        result = chain.resolve("vault-1", "signed", now=NOW + 180)
        self.assertEqual(result["cet"]["outputs_sats"],
                         [55_556, 166_466])
        self.assertEqual(result["ledger_sync"], "exact")
        self.assertEqual([c[0] for c in actions.calls], ["cet"])
        self.assertEqual(chain.keeper.engine.vault("vault-1")["status"],
                         "settled")

    def test_chain_mismatch_is_never_recorded_as_success(self):
        actions = FakeActions()
        actions.corrupt_cet = True
        chain, _ = make(actions)
        flagged(chain)
        began(chain)
        with self.assertRaises(keeper_chain.KeeperChainError):
            chain.resolve("vault-1", "signed", now=NOW + 180)
        self.assertNotIn("rolled",
                         [e["kind"] for e in chain.journal])

    def test_guards(self):
        chain, _ = make()
        with self.assertRaises(keeper_chain.KeeperChainError):
            began(chain)  # not due
        with self.assertRaises(keeper_chain.KeeperChainError):
            chain.resolve("vault-1", "signed", now=NOW)  # not pending
        with self.assertRaises(keeper_chain.KeeperChainError):
            chain.register("vault-1", funding_txid=FUNDING_TXID,
                           funding_vout=1)  # already registered
        flagged(chain)
        with self.assertRaises(keeper_chain.KeeperChainError):
            chain.check("vault-1", signed(6_300_000),
                        stress_fired=False, breaker_active=False,
                        now=NOW)  # already due
        with self.assertRaises(keeper_chain.KeeperChainError):
            began(chain, price=9_000_000)  # lapsed before maturity
        began(chain)
        with self.assertRaises(keeper_chain.KeeperChainError):
            chain.resolve("vault-1", "maybe", now=NOW + 180)


if __name__ == "__main__":
    unittest.main()
