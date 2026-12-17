"""A12 fee-market survival: CPFP builder, roll-as-child, deadline.

Fee arithmetic here is computed by hand from first principles, not by
calling the module's helpers to check the module.  The congestion
cases are the module's LABELLED EMULATION (greedy by package
feerate, one mempool snapshot, no arrivals); real miner selection is
measured on regtest in prototype/regtest/rehearse_fee_market.py.
"""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fee_market as fm  # noqa: E402

P2TR = "5120" + "ab" * 32
P2TR2 = "5120" + "cd" * 32
P2WPKH = "0014" + "ef" * 20
TXID = "11" * 32


def cet_output(value=150_000, owner="user", script=P2TR, txid=TXID, vout=0):
    return fm.Utxo(txid, vout, value, script, owner)


def bump(**kw):
    args = dict(kind="cet", parent_output=cet_output(), parent_fee_sats=200,
                parent_vsize=154, parent_state="mempool",
                target_sat_per_vb=50, max_bump_fee_sats=50_000,
                destination_script_hex=P2TR2, parent_fee_payer="hp")
    args.update(kw)
    return fm.build_cpfp_bump(**args)


class TestArithmetic(unittest.TestCase):
    def test_child_fee_by_hand(self):
        # Child: 1 P2TR in, 1 P2TR out.  Weight 42 + (164+66) + 172
        # = 444 WU = 111 vB.  Package 154+111 = 265 vB; at 50 sat/vB
        # miners need 13,250; the CET already carries 200, so the
        # child carries exactly 13,050 and the user keeps the rest.
        r = bump()
        self.assertEqual(r["child_vsize"], 111)
        self.assertEqual(r["child_fee_sats"], 50 * 265 - 200)
        self.assertEqual(r["output_sats"], 150_000 - 13_050)
        self.assertEqual(r["package_sat_per_vb"], 50.0)
        self.assertEqual(r["inputs_sats"], r["output_sats"] + r["child_fee_sats"])

    def test_floor_cet_single_output(self):
        # 111 + 111 = 222 vB at 100 sat/vB = 22,200, minus 200 agreed.
        r = bump(parent_vsize=111, target_sat_per_vb=100,
                 parent_output=cet_output(222_022), parent_fee_payer="user")
        self.assertEqual(r["child_fee_sats"], 22_000)
        # The peg leak is the bumper's alone and it is named: 22,000
        # of a 222,222-sat vault is 9.9% -- fee spikes are not free,
        # which is why the cap is mandatory.
        self.assertAlmostEqual(r["peg_leak_sats"] / 222_222, 0.099, places=3)

    def test_extra_fee_utxo_weight(self):
        # 2 P2TR inputs: 42 + 460 + 172 = 674 WU -> 169 vB (ceil).
        r = bump(parent_output=cet_output(5_000, owner="hp", vout=1),
                 extra_fee_utxos=[fm.Utxo("22" * 32, 3, 100_000, P2TR, "hp")])
        self.assertEqual(r["child_vsize"], 169)
        self.assertEqual(r["child_fee_sats"], 50 * (154 + 169) - 200)
        self.assertEqual(r["bumper"], "hp")

    def test_p2wpkh_change_input(self):
        # Funding change in a P2WPKH wallet: 42 + (164+108) + 172
        # = 486 WU -> 122 vB, ECDSA sig at its 72-byte maximum.
        r = bump(kind="funding_change", parent_vsize=300, parent_fee_sats=600,
                 parent_output=cet_output(80_000, script=P2WPKH),
                 parent_fee_payer="both")
        self.assertEqual(r["child_vsize"], 122)
        self.assertEqual(r["child_fee_sats"], 50 * (300 + 122) - 600)

    def test_unconfirmed_ancestors_are_paid_for(self):
        # CET above an unconfirmed funding tx: CPFP must lift both.
        r = bump(unconfirmed_ancestors=[(600, 300)])
        self.assertEqual(r["child_fee_sats"], 50 * (300 + 154 + 111) - 800)

    def test_unsigned_tx_decodes_independently(self):
        r = bump()
        raw = bytes.fromhex(r["unsigned_tx_hex"])
        self.assertEqual(struct.unpack("<i", raw[:4])[0], 2)       # v2
        self.assertEqual(raw[4], 1)                                # 1 input
        self.assertEqual(raw[5:37], bytes.fromhex(TXID)[::-1])
        self.assertEqual(struct.unpack("<I", raw[37:41])[0], 0)   # vout
        self.assertEqual(raw[41], 0)                               # empty scriptSig
        self.assertEqual(struct.unpack("<I", raw[42:46])[0], 0xFFFF_FFFD)  # RBF
        self.assertEqual(raw[46], 1)                               # 1 output
        self.assertEqual(struct.unpack("<q", raw[47:55])[0], 136_950)
        self.assertEqual(raw[55], 34)
        self.assertEqual(raw[56:90].hex(), P2TR2)
        self.assertEqual(struct.unpack("<I", raw[90:94])[0], 0)   # locktime
        self.assertEqual(len(raw), 94)

    def test_ledger_who_pays(self):
        r = bump()
        lines = {(l["payer"], l["sats"]) for l in r["ledger"]}
        self.assertIn(("hp", 200), lines)          # agreed CET fee
        self.assertIn(("user", 13_050), lines)     # bumper pays the child
        self.assertIn(("counterparty", 0), lines)  # untouched


class TestRefusals(unittest.TestCase):
    def refuses(self, fragment, **kw):
        with self.assertRaises(fm.FeeMarketError) as cm:
            bump(**kw)
        self.assertIn(fragment, str(cm.exception))

    def test_confirmed_and_unknown(self):
        self.refuses("not 'mempool'", parent_state="confirmed")
        self.refuses("not 'mempool'", parent_state="unknown")

    def test_roll_conflict(self):
        # The protocol bug this guard exists for: bumping a CET output
        # spends what the roll spends.
        self.refuses("invalidate the roll", roll_planned=True)

    def test_cap_exceeded_not_shrunk(self):
        self.refuses("past the stated cap", max_bump_fee_sats=1_000)
        with self.assertRaises(fm.FeeMarketError) as cm:
            bump(max_bump_fee_sats=1_000)
        self.assertIn("reaches only 4 sat/vB", str(cm.exception))  # 1200//265

    def test_dust_and_insufficient(self):
        # Small HP output, big spike: 5,000 - 13,050 < dust.
        self.refuses("dust", parent_output=cet_output(5_000, owner="hp", vout=1))

    def test_no_bump_needed(self):
        self.refuses("already meets", target_sat_per_vb=1,
                     parent_fee_sats=10_000)

    def test_counterparty_coins_and_duplicates(self):
        self.refuses("counterparty's coins",
                     extra_fee_utxos=[fm.Utxo("22" * 32, 0, 9_999, P2TR, "hp")])
        self.refuses("listed twice",
                     extra_fee_utxos=[cet_output(9_999)])

    def test_garbage(self):
        self.refuses("only P2TR", destination_script_hex="0014" + "00" * 5)
        self.refuses("64 hex", parent_output=cet_output(txid="zz"))
        self.refuses("integer", target_sat_per_vb=50.5)
        self.refuses("kind", kind="funding")  # 2-of-2 output: not bumpable
        self.refuses("own", unconfirmed_ancestors=[(1, 100)] * 25)


class TestRollAsChild(unittest.TestCase):
    def test_roll_fee_and_payer(self):
        # Roll top-up shape: 3 P2TR in, 1 out = 42+690+172 = 904 WU
        # = 226 vB.  Package 154+226 = 380 at 50 = 19,000 - 200.
        self.assertEqual(fm.tx_vsize(["p2tr"] * 3, ["p2tr"]), 226)
        r = fm.roll_cpfp_fee_sats(cet_fee_sats=200, cet_vsize=154,
                                  roll_vsize=226, target_sat_per_vb=50,
                                  max_roll_fee_sats=50_000)
        self.assertEqual(r["roll_fee_sats"], 18_800)
        self.assertEqual((r["payer"], r["user_pays_sats"]), ("hp", 0))
        # Cheaper than CET + standalone child + a later roll: the
        # package buys 380 vB once instead of 265 now and 226 later.
        self.assertLess(380, 265 + 226)

    def test_roll_cap_refusal_names_fallback(self):
        with self.assertRaises(fm.FeeMarketError) as cm:
            fm.roll_cpfp_fee_sats(cet_fee_sats=200, cet_vsize=154,
                                  roll_vsize=226, target_sat_per_vb=200,
                                  max_roll_fee_sats=10_000)
        self.assertIn("settle and bump", str(cm.exception))


class TestDeadline(unittest.TestCase):
    def assess(self, **kw):
        args = dict(parent_fee_sats=200, parent_vsize=154, child_vsize=111,
                    market_sat_per_vb=80, max_bump_fee_sats=50_000,
                    blocks_until_deadline=144)  # grace day, ~10 min blocks
        args.update(kw)
        return fm.assess_deadline(**args)

    def test_verdicts(self):
        self.assertEqual(self.assess()["verdict"], "bump_now")
        self.assertEqual(self.assess()["needed_child_fee_sats"], 80 * 265 - 200)
        low = self.assess(max_bump_fee_sats=5_000)
        self.assertEqual(low["verdict"], "cap_insufficient")
        self.assertEqual(low["shortfall_sats"], 80 * 265 - 200 - 5_000)
        self.assertIn("refund window", low["risk"])
        self.assertEqual(self.assess(blocks_until_deadline=0)["verdict"],
                         "deadline_passed")
        self.assertEqual(self.assess(market_sat_per_vb=1,
                                     parent_fee_sats=10_000)["verdict"],
                         "confirmed_rate")


class TestCongestionEmulation(unittest.TestCase):
    """Snapshot emulation, stated inputs: 1,000,000 vB blocks."""

    def mempool(self, blocks_of, sat_per_vb, tx_vsize=250):
        n = blocks_of * 1_000_000 // tx_vsize
        return [(f"c{i}", sat_per_vb * tx_vsize, tx_vsize) for i in range(n)]

    def test_cet_spike_bump_lands_first_block(self):
        crowd = self.mempool(6, 60)  # six blocks bidding 60 sat/vB
        alone = fm.rehearse_congestion(
            crowd + [("cet", 200, 154)], 1_000_000, 10)
        self.assertEqual(alone["cet"], 6)  # behind the whole crowd
        bumped = bump(target_sat_per_vb=80)
        landed = fm.rehearse_congestion(
            crowd + [("cet+child", bumped["package_fee_sats"],
                      bumped["package_vsize"])], 1_000_000, 10)
        self.assertEqual(landed["cet+child"], 0)

    def test_capped_bump_honestly_waits(self):
        # Cap reaches ~19 sat/vB against a 60 sat/vB crowd: the
        # emulation must not pretend it lands early.
        crowd = self.mempool(6, 60)
        r = bump(target_sat_per_vb=19, max_bump_fee_sats=5_000)
        landed = fm.rehearse_congestion(
            crowd + [("pkg", r["package_fee_sats"], r["package_vsize"])],
            1_000_000, 10)
        self.assertEqual(landed["pkg"], 6)

    def test_roll_package_in_spike(self):
        crowd = self.mempool(3, 40)
        r = fm.roll_cpfp_fee_sats(cet_fee_sats=200, cet_vsize=154,
                                  roll_vsize=226, target_sat_per_vb=55,
                                  max_roll_fee_sats=50_000)
        landed = fm.rehearse_congestion(
            crowd + [("cet+roll", r["package_fee_sats"],
                      r["package_vsize"])], 1_000_000, 6)
        self.assertEqual(landed["cet+roll"], 0)

    def test_exact_feerate_ordering(self):
        # 100/3 vs 33/1: floats would do, fractions prove it.
        landed = fm.rehearse_congestion(
            [("a", 100, 3), ("b", 33, 1)], 3, 2)
        self.assertEqual(landed, {"a": 0, "b": 1})


if __name__ == "__main__":
    unittest.main()
