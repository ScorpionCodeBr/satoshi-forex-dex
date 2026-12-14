# Offline tests for the read-only Signet chain view (WP4/WP5).
# No network: fetchers are injected fixtures in the Esplora shape.
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chainview  # noqa: E402

ADDR = chainview.DEFAULT_ADDRESSES["sfd-user"]


def payload(address=ADDR, chain=(0, 0, 0), mempool=(0, 0, 0)):
    def stats(t):
        return {"funded_txo_count": 1 if t[0] else 0,
                "funded_txo_sum": t[0],
                "spent_txo_count": 1 if t[1] else 0,
                "spent_txo_sum": t[1],
                "tx_count": t[2]}
    return {"address": address, "chain_stats": stats(chain),
            "mempool_stats": stats(mempool)}


class Resp(io.BytesIO):
    """Fake HTTP response: bytes plus the final URL it came from."""

    def __init__(self, body, url):
        super().__init__(body)
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class stub_opener:
    """Replace chainview's opener with one serving handler(url)."""

    def __init__(self, handler):
        self.handler = handler

    def __enter__(self):
        self.real = chainview._OPENER
        handler = self.handler

        class Opener:
            def open(self, url, timeout=15):
                return handler(url)

        chainview._OPENER = Opener()
        return self

    def __exit__(self, *exc):
        chainview._OPENER = self.real
        return False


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
        # The lone answer still reports its balance, but one
        # endpoint alone never reads ready (see the lone-endpoint
        # gate test below).
        self.assertEqual(view["confirmed_sats"], 241_111)
        self.assertFalse(view["corroborated"])
        self.assertFalse(view["ready"])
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

    def test_gate_needs_both_roles_at_distinct_addresses(self):
        # One funded address in both roles counted its balance
        # twice and read ready with half the coins; an empty or
        # single-wallet mapping was vacuously ready under all().
        # All refused before any network call.
        calls = []

        def fetch(url):
            calls.append(url)
            return payload(chain=(241_111, 0, 1))

        hp = chainview.DEFAULT_ADDRESSES["sfd-hp"]
        for bad in ({"sfd-user": ADDR, "sfd-hp": ADDR},
                    {},
                    {"sfd-user": ADDR},
                    {"user": ADDR, "hp": hp},
                    {"sfd-user": ADDR, "sfd-hp": hp, "extra": hp}):
            with self.assertRaises(chainview.ChainViewError):
                chainview.funding_status(bad, fetch=fetch)
        self.assertEqual(calls, [])

    def test_only_checksum_valid_signet_addresses_reach_the_api(self):
        for addr in chainview.DEFAULT_ADDRESSES.values():
            self.assertEqual(chainview.validate_signet_address(addr),
                             addr)
        typo = ADDR[:-1] + ("q" if ADDR[-1] != "q" else "p")
        for bad in ("bc1" + ADDR[3:],          # mainnet hrp
                    typo,                      # broken checksum
                    "tb1qsomeoneelse",         # not a witness shape
                    "../../tx/deadbeef",       # path-shaped
                    ADDR.upper(),              # non-canonical case
                    None, 241_111):
            with self.assertRaises(chainview.ChainViewError):
                chainview.validate_signet_address(bad)
            with self.assertRaises(chainview.ChainViewError):
                chainview.address_status(
                    bad, fetch=lambda url: self.fail("fetch called"))

    def test_chain_spent_above_funded_is_a_broken_payload(self):
        with self.assertRaises(chainview.ChainViewError):
            chainview.parse_address_stats(
                payload(chain=(0, 999_999, 0)), ADDR)
        # Mempool spends may exceed mempool funding (they spend
        # confirmed coins); that shape stays readable.
        view = chainview.parse_address_stats(
            payload(chain=(241_111, 0, 1), mempool=(0, 100_000, 1)),
            ADDR)
        self.assertEqual(view["mempool_sats"], -100_000)
        self.assertTrue(view["ready"])

    def test_sums_without_outputs_or_transactions_are_impossible(self):
        # 241,111 funded sats in zero transactions / zero funded
        # outputs read ready, as did a payload with the txo counts
        # missing entirely: sums travel in outputs inside
        # transactions, and the counts are part of the Esplora
        # shape, not decoration.
        need = chainview.FUNDING_NEED_SATS
        zero = {"funded_txo_count": 0, "funded_txo_sum": 0,
                "spent_txo_count": 0, "spent_txo_sum": 0, "tx_count": 0}
        for chain in (dict(zero, funded_txo_sum=need),
                      dict(zero, funded_txo_count=1,
                           funded_txo_sum=need),
                      dict(zero, funded_txo_count=1,
                           funded_txo_sum=need, tx_count=0),
                      {"funded_txo_sum": need, "spent_txo_sum": 0,
                       "tx_count": 1},
                      dict(zero, funded_txo_count=1,
                           funded_txo_sum=need, tx_count=1,
                           spent_txo_count=2, spent_txo_sum=1),
                      dict(zero, funded_txo_count=1,
                           funded_txo_sum=chainview.MAX_MONEY_SATS + 1,
                           tx_count=1)):
            bad = {"address": ADDR, "chain_stats": chain,
                   "mempool_stats": dict(zero)}
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_address_stats(bad, ADDR)

    def test_mempool_cannot_spend_what_never_funded_the_address(self):
        # Mempool spends draw on confirmed coins plus mempool
        # funding; spending more outputs or sats than the two
        # together is a broken endpoint, not a balance. The
        # honest shape (spend part of the confirmed balance)
        # stays readable.
        need = chainview.FUNDING_NEED_SATS
        for mempool in ({"funded_txo_count": 0, "funded_txo_sum": 0,
                         "spent_txo_count": 5,
                         "spent_txo_sum": 999_999, "tx_count": 5},
                        {"funded_txo_count": 0, "funded_txo_sum": 0,
                         "spent_txo_count": 1,
                         "spent_txo_sum": need + 1, "tx_count": 1}):
            bad = payload(chain=(need, 0, 1))
            bad["mempool_stats"] = mempool
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_address_stats(bad, ADDR)
        view = chainview.parse_address_stats(
            payload(chain=(need, 0, 1), mempool=(0, need, 1)), ADDR)
        self.assertEqual(view["mempool_sats"], -need)

    def test_disagreeing_endpoints_cannot_green_light_wp5(self):
        # The first valid answer used to decide: one endpoint
        # claiming the full 241,111 read ready while the other --
        # never asked -- reported an empty wallet. Every endpoint
        # is asked now and the lowest confirmed figure decides,
        # whichever endpoint reports it.
        need = chainview.FUNDING_NEED_SATS
        for funded_host in ("blockstream", "mempool"):
            calls = []

            def fetch(url, funded_host=funded_host):
                calls.append(url)
                funded = funded_host in url
                return payload(chain=(need, 0, 1) if funded
                               else (0, 0, 0))

            view = chainview.address_status(ADDR, fetch=fetch)
            self.assertEqual(len(calls), 2)
            self.assertEqual(view["confirmed_sats"], 0)
            self.assertEqual(view["shortfall_sats"], need)
            self.assertFalse(view["ready"])
            self.assertEqual(
                sorted(view["sources"].values()), [0, need])
            self.assertEqual(view["sources"][view["source"]], 0)

    def test_agreeing_endpoints_still_read_ready(self):
        # Corroboration is not a new blocker when both endpoints
        # answer: both at the need read ready, both figures
        # recorded.
        need = chainview.FUNDING_NEED_SATS
        view = chainview.address_status(
            ADDR, fetch=lambda url: payload(chain=(need, 0, 1)))
        self.assertTrue(view["corroborated"])
        self.assertTrue(view["ready"])
        self.assertEqual(view["endpoint_errors"], [])
        self.assertEqual(view["sources"],
                         {"blockstream.info": need,
                          "mempool.space": need})

    def test_lone_endpoint_cannot_green_light_wp5(self):
        # Disagreement blocked, but silence did not: one endpoint
        # claiming the full 241,111 while the other errored read
        # ready for both wallets, against the plan's "never
        # depend on one" mitigation. The lone figure is still
        # reported (balance, zero shortfall); readiness waits for
        # every endpoint to answer.
        need = chainview.FUNDING_NEED_SATS
        for down_host in ("blockstream", "mempool"):
            def fetch(url, down_host=down_host):
                if down_host in url:
                    raise OSError("timed out")
                return payload(address=url.rsplit("/", 1)[-1],
                               chain=(need, 0, 1))

            status = chainview.funding_status(fetch=fetch)
            self.assertFalse(status["ready"])
            for wallet in status["wallets"].values():
                self.assertEqual(wallet["confirmed_sats"], need)
                self.assertEqual(wallet["shortfall_sats"], 0)
                self.assertFalse(wallet["corroborated"])
                self.assertFalse(wallet["ready"])
                self.assertEqual(len(wallet["sources"]), 1)
                self.assertEqual(len(wallet["endpoint_errors"]), 1)

    def test_duplicate_endpoints_are_not_corroboration(self):
        # The same endpoint listed twice (same label, or same
        # base under two labels) would fake two answering
        # endpoints from one claim; refused before any fetch.
        need = chainview.FUNDING_NEED_SATS
        base = "https://blockstream.info/signet/api"
        for endpoints in ((("blockstream.info", base),
                           ("blockstream.info", base)),
                          (("blockstream.info", base),
                           ("mirror", base))):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "duplicate endpoint"):
                chainview.address_status(
                    ADDR,
                    fetch=lambda url: payload(chain=(need, 0, 1)),
                    endpoints=endpoints)

    def test_ambiguous_endpoint_bytes_never_read_funded(self):
        # Duplicate names parse last-wins by default: an empty
        # chain_stats first and a funded one second read ready
        # at exactly the need (reproduced), while a first-wins
        # reader audits an empty wallet -- and both endpoints
        # serving the same bytes would corroborate it. The
        # strict fetch refuses; the endpoint counts as not
        # answering, and NaN/Infinity constants refuse too.
        need = chainview.FUNDING_NEED_SATS
        empty = payload()["chain_stats"]
        full = payload(chain=(need, 0, 1))["chain_stats"]
        ambiguous = (
            '{"address": "%s", "mempool_stats": %s, '
            '"chain_stats": %s, "chain_stats": %s}'
            % (ADDR, json.dumps(empty), json.dumps(empty),
               json.dumps(full)))
        for bad in (ambiguous,
                    '{"address": "%s", "chain_stats": '
                    '{"funded_txo_sum": NaN}}' % ADDR,
                    '{"a": {"b": 1, "b": 2}}',
                    "{not json"):
            with self.assertRaises(chainview.ChainViewError, msg=bad):
                chainview.strict_json_loads(bad)
        # Through the real fetch path (opener stubbed): the
        # ambiguous payload is an endpoint error, never a view.
        with stub_opener(lambda url: Resp(ambiguous.encode(), url)):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API answered"):
                chainview.address_status(ADDR)
        # A clean payload still parses through the strict load.
        view = chainview.parse_address_stats(
            chainview.strict_json_loads(json.dumps(payload())), ADDR)
        self.assertEqual(view["confirmed_sats"], 0)


    def test_fetch_is_bounded_and_pinned_to_the_endpoint_asked(self):
        # The fetch followed redirects and read unbounded: another
        # host could answer as the named endpoint, and a 5 MiB body
        # buffered whole before any content gate (reproduced
        # 2026-12-14; live payload 272 bytes). Oversized, slow-drip,
        # wrong-final-URL, and non-UTF-8 bodies are endpoint errors,
        # never a balance; a clean payload still reads.
        url = f"{chainview.ENDPOINTS[0][1]}/address/{ADDR}"
        good = json.dumps(payload()).encode()
        with stub_opener(lambda u: Resp(good, u)):
            self.assertEqual(chainview._fetch_json(url)["address"], ADDR)
        big = b'{"pad":"' + b"A" * (chainview.MAX_RESPONSE_BYTES + 1) \
            + b'"}'
        for body, final in ((big, url),
                            (good, "https://example.invalid/address"),
                            (b"\xff\xfe{}", url)):
            with stub_opener(lambda u, b=body, f=final: Resp(b, f)):
                with self.assertRaises(chainview.ChainViewError):
                    chainview._fetch_json(url)

        class Drip(Resp):
            def read1(self, _n=-1):
                import time
                time.sleep(0.02)
                return b" "

        with stub_opener(lambda u: Drip(b"", u)):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "slow-drip"):
                chainview._fetch_json(url, timeout=0.01)


if __name__ == "__main__":
    unittest.main()
