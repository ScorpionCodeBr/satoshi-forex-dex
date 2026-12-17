# Offline tests for the B10 bonded HP capacity registry and the
# capped mining-fee pass-through. Emulation only: the chain view is
# a labelled fake, keys are test keys, no real funds anywhere.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                       / "scripts"))

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import hp_capacity as hc  # noqa: E402
import mining_fee_pass_through as pt  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

SECRET = (7).to_bytes(32, "big")
SECRET2 = (11).to_bytes(32, "big")
PUB = pubkey_from_secret(SECRET).hex()
PUB2 = pubkey_from_secret(SECRET2).hex()
PRICE = 100_000_00          # cents per BTC, scenario price
NOW = 1_000


def commitment(secret=SECRET, pub=PUB, **overrides):
    body = {
        "hp_pubkey": pub, "currency": "USD", "leverage_class": "2x",
        "capacity_cents": 100_000_00, "bond_txid": "ab" * 32,
        "bond_vout": 0, "valid_from": 0, "valid_until": 10_000,
        "sequence": 1, "mining_cap_sat_vb": 20,
    }
    body.update(overrides)
    return hc.sign_commitment(secret, body)


class FakeChain:
    """Labelled emulation of the chain view: a dict of UTXOs."""

    def __init__(self):
        self.utxos = {}

    def add(self, txid, vout, sats, owner=PUB, confirmations=10,
            spent=False):
        self.utxos[(txid, vout)] = {
            "sats": sats, "owner_pubkey": owner,
            "confirmations": confirmations, "spent": spent}

    def __call__(self, txid, vout):
        return self.utxos.get((txid, vout))


def funded_registry(capacity_cents=100_000_00, **overrides):
    chain = FakeChain()
    chain.add("ab" * 32, 0,
              hc.required_bond_sats(
                  capacity_cents,
                  overrides.get("leverage_class", "2x"), PRICE))
    registry = hc.BondedCapacityRegistry(chain)
    registry.register(
        commitment(capacity_cents=capacity_cents, **overrides),
        now=NOW, price_cents_per_btc=PRICE)
    return registry, chain


class TestRegistryAuthentication(unittest.TestCase):
    def test_no_chain_view_no_registry(self):
        with self.assertRaises(hc.CapacityError):
            hc.BondedCapacityRegistry(None)

    def test_tampered_capacity_fails_signature(self):
        chain = FakeChain()
        chain.add("ab" * 32, 0, 10 ** 9)
        registry = hc.BondedCapacityRegistry(chain)
        signed = commitment()
        signed["capacity_cents"] *= 10
        with self.assertRaises(hc.CapacityError):
            registry.register(signed, now=NOW, price_cents_per_btc=PRICE)

    def test_smuggled_unsigned_field_refused(self):
        chain = FakeChain()
        chain.add("ab" * 32, 0, 10 ** 9)
        registry = hc.BondedCapacityRegistry(chain)
        signed = commitment()
        signed["note"] = "trust me"
        with self.assertRaises(hc.CapacityError):
            registry.register(signed, now=NOW, price_cents_per_btc=PRICE)

    def test_unbacked_spent_foreign_or_shallow_bond_refused(self):
        needed = hc.required_bond_sats(100_000_00, "2x", PRICE)
        for kwargs in ({"sats": needed - 1},
                       {"sats": needed, "spent": True},
                       {"sats": needed, "owner": PUB2},
                       {"sats": needed, "confirmations": 2}):
            chain = FakeChain()
            chain.add("ab" * 32, 0, **kwargs)
            registry = hc.BondedCapacityRegistry(chain)
            with self.assertRaises(hc.CapacityError, msg=str(kwargs)):
                registry.register(commitment(), now=NOW,
                                  price_cents_per_btc=PRICE)

    def test_same_coins_cannot_back_two_commitments(self):
        registry, _chain = funded_registry()
        with self.assertRaises(hc.CapacityError):
            registry.register(
                commitment(currency="EUR", sequence=2),
                now=NOW, price_cents_per_btc=PRICE)

    def test_sequence_replay_refused(self):
        registry, chain = funded_registry()
        chain.add("cd" * 32, 0, 10 ** 9)
        with self.assertRaises(hc.CapacityError):
            registry.register(
                commitment(bond_txid="cd" * 32, sequence=1),
                now=NOW, price_cents_per_btc=PRICE)

    def test_1p5x_bond_is_double_the_2x_bond(self):
        self.assertEqual(
            hc.required_bond_sats(100_000_00, "1.5x", PRICE),
            2 * hc.required_bond_sats(100_000_00, "2x", PRICE))


class TestUtilisationAndReservations(unittest.TestCase):
    def test_no_capacity_is_paused_not_zero(self):
        registry = hc.BondedCapacityRegistry(FakeChain())
        self.assertIsNone(registry.utilisation_bps("USD", "2x", now=NOW))
        self.assertIsNone(registry.funding_quote_bps("USD", "2x", now=NOW))

    def test_rate_is_post_reservation_and_kinked(self):
        registry, _ = funded_registry()
        first = registry.reserve("v1", "USD", "2x", 80_000_00, now=NOW,
                                 price_cents_per_btc=PRICE)
        self.assertEqual(first["utilisation_bps_after"], 8_000)
        self.assertEqual(first["funding_rate_bps"], 300)
        second = registry.reserve("v2", "USD", "2x", 10_000_00, now=NOW,
                                  price_cents_per_btc=PRICE)
        # 90% utilisation: halfway up the decided kink, 750 bp, and
        # the marginal mint pays it, not the pre-mint 300.
        self.assertEqual(second["funding_rate_bps"], 750)
        self.assertEqual(second["funding_hp_bps"]
                         + second["funding_fund_bps"], 750)
        self.assertEqual(second["mining_cap_sat_vb"], 20)

    def test_beyond_capacity_mint_pauses_never_a_bigger_fee(self):
        registry, _ = funded_registry()
        registry.reserve("v1", "USD", "2x", 100_000_00, now=NOW,
                         price_cents_per_btc=PRICE)
        self.assertEqual(registry.funding_quote_bps("USD", "2x", now=NOW),
                         1_200)     # the 12% hard cap, never more
        with self.assertRaises(hc.CapacityError):
            registry.reserve("v2", "USD", "2x", 1, now=NOW,
                             price_cents_per_btc=PRICE)

    def test_classes_and_currencies_do_not_share_capacity(self):
        registry, _ = funded_registry()
        self.assertIsNone(registry.utilisation_bps("USD", "1.5x", now=NOW))
        self.assertIsNone(registry.utilisation_bps("BRL", "2x", now=NOW))

    def test_bond_moved_after_registration_blocks_reservation(self):
        # The stated limit, exercised: proof of funds is not a lock,
        # so the reservation re-check is what catches the move.
        registry, chain = funded_registry()
        chain.utxos[("ab" * 32, 0)]["spent"] = True
        with self.assertRaises(hc.CapacityError):
            registry.reserve("v1", "USD", "2x", 1_000_00, now=NOW,
                             price_cents_per_btc=PRICE)

    def test_revocation_grandfathers_vaults_and_pauses_new(self):
        registry, _ = funded_registry()
        registry.reserve("v1", "USD", "2x", 50_000_00, now=NOW,
                         price_cents_per_btc=PRICE)
        registry.revoke(hc.sign_revocation(SECRET, {
            "hp_pubkey": PUB, "sequence": 2, "revokes_sequence": 1}),
            now=NOW)
        self.assertIsNone(registry.funding_quote_bps("USD", "2x", now=NOW))
        with self.assertRaises(hc.CapacityError):
            registry.reserve("v2", "USD", "2x", 1, now=NOW,
                             price_cents_per_btc=PRICE)
        released = registry.release("v1", now=NOW)   # vault still real
        self.assertEqual(released["notional_cents"], 50_000_00)

    def test_release_unknown_vault_is_an_error(self):
        registry, _ = funded_registry()
        with self.assertRaises(hc.CapacityError):
            registry.release("ghost", now=NOW)


class TestPassThrough(unittest.TestCase):
    def test_vsize_table_pinned_to_the_b8_ledger(self):
        import who_pays_abm
        self.assertEqual(pt.TX_VSIZE_VB, who_pays_abm.TX_SHAPES)

    def test_below_cap_holder_reimburses_all(self):
        line = pt.mining_surcharge("roll_topup_3in_1out", 12, 20)
        self.assertEqual(line["miner_fee_sats"], 226 * 12)
        self.assertEqual(line["holder_reimburses_hp_sats"], 226 * 12)
        self.assertEqual(line["hp_bears_above_cap_sats"], 0)

    def test_above_cap_the_hp_bears_the_spike(self):
        line = pt.mining_surcharge("cet_1in_2out", 100, 20)
        self.assertEqual(line["holder_reimburses_hp_sats"], 154 * 20)
        self.assertEqual(line["hp_bears_above_cap_sats"], 154 * 80)
        self.assertEqual(line["holder_reimburses_hp_sats"]
                         + line["hp_bears_above_cap_sats"],
                         line["miner_fee_sats"])

    def test_funding_fee_is_never_passed_through(self):
        with self.assertRaises(pt.PassThroughError):
            pt.mining_surcharge("funding_2in_3out", 20, 20)

    def test_inception_quote_reproduces_the_b8_finding(self):
        # 10,000 vault, 20 sat/vB cap, scenario price: 398 bp/yr of
        # reimbursable mining, the B8 ledger's measured line.
        self.assertEqual(pt.projected_annual_surcharge_sats(20),
                         19_914 * 20)
        self.assertEqual(
            pt.surcharge_bps_of_notional(20, 10_000_00, PRICE), 398)
        self.assertEqual(
            pt.surcharge_bps_of_notional(20, 100_000_00, PRICE), 39)

    def test_council_flat_year_headline(self):
        import council_small_vault_fees as council
        row = council.flat_year(10_000, 20)
        self.assertAlmostEqual(row["hp_net_bps_today"], -160.9, places=1)
        self.assertAlmostEqual(row["hp_net_bps_pass_through"], 237.4,
                               places=1)
        self.assertAlmostEqual(row["holder_cost_bps_pass_through"], 772.8,
                               places=1)
        # A longer cycle alone still fails a fee spike.
        self.assertLess(council.flat_year(10_000, 100, 13, 28)
                        ["hp_net_bps_today"], 0)


if __name__ == "__main__":
    unittest.main()
