"""Slice A8: the regtest chain read keeps chainview's gates.

The adapter (`prototype/regtest/regtest_chain.py`) is what lets
the WP5/WP6 driver confirm funding, CET, top-up and roll against
a local regtest node. If it answered "ready" loosely, the whole
A8 rehearsal would be circular -- the driver confirming its own
recordings. These tests bind it to a fake RPC chain and check
that every documented `chainview.tx_status` rule still refuses:
wrong amount, wrong script, an unnamed extra output or input, a
prevout worth less than claimed, wrong version/locktime/
sequence, a spent output, an unconfirmed or unknown
transaction. Amounts are hand literals: one 300,000-sat input,
outputs 222,222 + 77,578, fee exactly 200.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "regtest"))

import regtest_chain  # noqa: E402

PREV = "aa" * 32
TXID = "bb" * 32
BLOCK = "cc" * 32
IN_SCRIPT = "0014" + "11" * 20
VAULT_SCRIPT = "5120" + "22" * 32
CHANGE_SCRIPT = "0014" + "33" * 20


def _chain(**overrides):
    """A fake one-node chain; overrides mutate the transaction."""
    tx = {
        "txid": TXID, "version": 2, "locktime": 0, "vsize": 200,
        "confirmations": 3, "blockhash": BLOCK,
        "vin": [{"txid": PREV, "vout": 1, "sequence": 0xFFFFFFFF}],
        "vout": [
            {"n": 0, "value": "0.00222222",
             "scriptPubKey": {"hex": VAULT_SCRIPT}},
            {"n": 1, "value": "0.00077578",
             "scriptPubKey": {"hex": CHANGE_SCRIPT}},
        ],
    }
    spent = overrides.pop("spent", False)
    tx.update(overrides)
    prev = {"txid": PREV, "vout": [
        {"n": 0, "value": "0.00001000",
         "scriptPubKey": {"hex": CHANGE_SCRIPT}},
        {"n": 1, "value": "0.00300000",
         "scriptPubKey": {"hex": IN_SCRIPT}}]}
    def rpc(method, *args):
        if method == "getrawtransaction":
            if args[0] == TXID:
                return tx
            if args[0] == PREV:
                return prev
            raise RuntimeError("No such mempool or blockchain "
                               "transaction")
        if method == "getblockheader":
            return {"height": 110}
        if method == "getblockcount":
            return 112  # 112 - 110 + 1 = 3 confirmations
        if method == "gettxout":
            return None if spent else {"value": "0.00222222"}
        raise AssertionError(method)

    return regtest_chain.RegtestTxStatus(rpc)


EXPECT = dict(
    require_unspent_vout=0,
    expected_outputs=[(0, VAULT_SCRIPT, 222_222),
                      (1, CHANGE_SCRIPT, 77_578)],
    expected_inputs=[(0, PREV, 1, IN_SCRIPT, 300_000)],
    expected_version=2, expected_locktime=0,
    expected_sequences=[0xFFFFFFFF])


class RegtestChainTests(unittest.TestCase):
    def test_exact_transaction_is_ready_but_never_corroborated(self):
        view = _chain()(TXID, **EXPECT)
        self.assertTrue(view["ready"], view["endpoint_errors"])
        # One local node is consensus, not a quorum: the view
        # says so instead of borrowing chainview's word.
        self.assertFalse(view["corroborated"])
        self.assertEqual(view["sources"], {"regtest": 3})
        self.assertEqual(view["status"]["block_height"], 110)
        # Conservation from the bound prevout, not the claim:
        # 300,000 in, 222,222 + 77,578 out, fee 200.
        self.assertEqual(view["fee_sats"], 200)

    def test_one_satoshi_or_one_script_off_refuses(self):
        for change in (
                dict(expected_outputs=[(0, VAULT_SCRIPT, 222_223),
                                       (1, CHANGE_SCRIPT, 77_578)]),
                dict(expected_outputs=[(0, CHANGE_SCRIPT, 222_222),
                                       (1, CHANGE_SCRIPT, 77_578)]),
                # The 2026-12-15 operator error, as an input
                # claim: prevout asserted 100 sats richer than
                # the chain paid it.
                dict(expected_inputs=[(0, PREV, 1, IN_SCRIPT,
                                       300_100)]),
                dict(expected_inputs=[(0, PREV, 0, IN_SCRIPT,
                                       300_000)])):
            view = _chain()(TXID, **{**EXPECT, **change})
            self.assertFalse(view["ready"], change)
            self.assertTrue(view["endpoint_errors"])

    def test_unnamed_output_or_input_refuses(self):
        # Plural expectations are the complete set: naming only
        # the vault output leaves the change unagreed.
        view = _chain()(TXID, **{**EXPECT, "expected_outputs":
                                 [(0, VAULT_SCRIPT, 222_222)]})
        self.assertFalse(view["ready"])
        # Singular form judges that one output only, as
        # chainview does for a funding UTXO spec.
        view = _chain()(TXID, require_unspent_vout=0,
                        expected_output=(0, VAULT_SCRIPT, 222_222))
        self.assertTrue(view["ready"], view["endpoint_errors"])
        # A second chain input nobody named is coins burned
        # into the fee unjudged.
        tx_vin = [{"txid": PREV, "vout": 1, "sequence": 0xFFFFFFFF},
                  {"txid": PREV, "vout": 0, "sequence": 0xFFFFFFFF}]
        view = _chain(vin=tx_vin)(TXID, **EXPECT)
        self.assertFalse(view["ready"])

    def test_header_and_sequences_are_exact(self):
        for change in (dict(expected_version=1),
                       dict(expected_locktime=1),
                       dict(expected_sequences=[0xFFFFFFFE]),
                       dict(expected_sequences=[0xFFFFFFFF,
                                                0xFFFFFFFF])):
            view = _chain()(TXID, **{**EXPECT, **change})
            self.assertFalse(view["ready"], change)

    def test_spent_unconfirmed_and_unknown_refuse(self):
        self.assertFalse(_chain(spent=True)(TXID, **EXPECT)["ready"])
        view = _chain(confirmations=0, blockhash=None)(TXID, **EXPECT)
        self.assertFalse(view["ready"])
        self.assertEqual(view["confirmations"], 0)
        view = _chain()("dd" * 32, **EXPECT)
        self.assertFalse(view["ready"])
        self.assertIn("No such", view["endpoint_errors"][0])

    def test_height_must_re_derive_confirmations(self):
        # Confirmations claimed past what height and tip allow.
        view = _chain(confirmations=9)(TXID, **EXPECT)
        self.assertFalse(view["ready"])

    def test_sub_satoshi_amount_refuses(self):
        vout = [{"n": 0, "value": "0.002222225",
                 "scriptPubKey": {"hex": VAULT_SCRIPT}},
                {"n": 1, "value": "0.00077578",
                 "scriptPubKey": {"hex": CHANGE_SCRIPT}}]
        self.assertFalse(_chain(vout=vout)(TXID, **EXPECT)["ready"])


if __name__ == "__main__":
    unittest.main()
