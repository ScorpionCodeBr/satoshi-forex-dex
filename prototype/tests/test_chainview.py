# Offline tests for the read-only Signet chain view (WP4/WP5).
# No network: fetchers are injected fixtures in the Esplora shape.
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chainview  # noqa: E402

ADDR = chainview.DEFAULT_ADDRESSES["sfd-user"]


def payload(address=ADDR, chain=(0, 0, 0), mempool=(0, 0, 0)):
    def stats(t):
        return {"funded_txo_count": 0, "funded_txo_sum": t[0],
                "spent_txo_count": 0, "spent_txo_sum": t[1],
                "tx_count": t[2]}
    return {"address": address, "chain_stats": stats(chain),
            "mempool_stats": stats(mempool)}


class ChainViewTest(unittest.TestCase):
    def test_funding_need_matches_phase1_plan(self):
        # 111,111 (SATUSD) + 120,000 (SATEUR) collateral + 10,000 fees.
        self.assertEqual(chainview.FUNDING_NEED_SATS, 241_111)

    def test_empty_wallet_is_not_ready(self):
        view = chainview.parse_address_stats(payload(), ADDR)
        self.assertEqual(view["confirmed_sats"], 0)
        self.assertEqual(view["shortfall_sats"], 241_111)
        self.assertFalse(view["ready"])

    def test_exact_need_is_ready_one_sat_less_is_not(self):
        need = chainview.FUNDING_NEED_SATS
        self.assertTrue(chainview.parse_address_stats(
            payload(chain=(need, 0, 3)), ADDR)["ready"])
        view = chainview.parse_address_stats(
            payload(chain=(need - 1, 0, 3)), ADDR)
        self.assertFalse(view["ready"])
        self.assertEqual(view["shortfall_sats"], 1)

    def test_mempool_funds_never_count_toward_readiness(self):
        need = chainview.FUNDING_NEED_SATS
        view = chainview.parse_address_stats(
            payload(chain=(0, 0, 0), mempool=(need, 0, 1)), ADDR)
        self.assertEqual(view["mempool_sats"], need)
        self.assertFalse(view["ready"])

    def test_spent_reduces_confirmed_balance(self):
        view = chainview.parse_address_stats(
            payload(chain=(300_000, 60_000, 5)), ADDR)
        self.assertEqual(view["confirmed_sats"], 240_000)
        self.assertEqual(view["shortfall_sats"], 1_111)

    def test_malformed_payload_fails_closed(self):
        for bad in (payload(address="tb1qsomeoneelse"),
                    {"address": ADDR},
                    payload(chain=(-1, 0, 0)),
                    payload(chain=(1.5, 0, 0)),
                    payload(chain=(True, 0, 0)),
                    "not a dict"):
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_address_stats(bad, ADDR)

    def test_fallback_endpoint_and_source_recorded(self):
        calls = []

        def fetch(url):
            calls.append(url)
            if "blockstream" in url:
                raise OSError("timed out")
            return payload(chain=(241_111, 0, 2))

        view = chainview.address_status(ADDR, fetch=fetch)
        self.assertEqual(view["source"], "mempool.space")
        self.assertTrue(view["ready"])
        self.assertEqual(len(calls), 2)

    def test_all_endpoints_down_raises_never_fabricates_zero(self):
        def fetch(url):
            raise OSError("unreachable")

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.address_status(ADDR, fetch=fetch)

    def test_funding_status_requires_every_wallet(self):
        funded = {a: payload(address=a, chain=(241_111, 0, 1))
                  for a in chainview.DEFAULT_ADDRESSES.values()}
        empty = payload(address=chainview.DEFAULT_ADDRESSES["sfd-hp"])

        def fetch(url):
            addr = url.rsplit("/", 1)[-1]
            return empty if addr == empty["address"] else funded[addr]

        status = chainview.funding_status(fetch=fetch)
        self.assertTrue(status["wallets"]["sfd-user"]["ready"])
        self.assertFalse(status["wallets"]["sfd-hp"]["ready"])
        self.assertFalse(status["ready"])


if __name__ == "__main__":
    unittest.main()
