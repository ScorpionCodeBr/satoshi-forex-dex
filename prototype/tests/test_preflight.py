# Offline tests for the WP5 preflight (PHASE1_PLAN.md WP7).
# No network, no node: funding and key paths are injected fixtures.
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chainview  # noqa: E402
import lifecycle  # noqa: E402
import preflight  # noqa: E402

# Generator points 1G / 2G, compressed -- real curve points.
USER_PK = bytes.fromhex(
    "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798")
HP_PK = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")


def funding(ready, confirmed=0):
    # The bound UTXO view preflight now stands on: confirmed is
    # one bound, inclusion-proven UTXO per wallet (distinct
    # txids, one shared block) when funded, none when empty.
    need = chainview.FUNDING_NEED_SATS
    wallets = {}
    for i, (name, address) in enumerate(
            chainview.DEFAULT_ADDRESSES.items()):
        utxos = ([{"txid": f"{i + 1:064x}", "vout": 0,
                   "value_sats": confirmed, "block_height": 100,
                   "block_hash": "ab" * 32, "block_time": 1_700_000_000}]
                 if confirmed else [])
        wallets[name] = {"address": address,
                         "script_pubkey_hex":
                             chainview.script_pubkey_hex(address),
                         "confirmed_utxos": utxos,
                         "mempool_utxos": [],
                         "confirmed_sats": confirmed,
                         "shortfall_sats": max(0, need - confirmed),
                         "funding_need_sats": need,
                         "source": "blockstream.info",
                         "sources": {"blockstream.info": confirmed,
                                     "mempool.space": confirmed},
                         "tip_heights": {"blockstream.info": 101,
                                         "mempool.space": 101},
                         "utxos_bound": len(utxos),
                         "utxo_inclusions_bound": len(utxos),
                         "utxos_unspent_bound": len(utxos),
                         "utxos_mature_bound": len(utxos),
                         "utxos_final_bound": len(utxos),
                         "utxos_value_bound": len(utxos),
                         "utxos_spend_shape_bound": len(utxos),
                         "corroborated": True,
                         "bound_sources": ["blockstream.info",
                                           "mempool.space"],
                         "endpoint_errors": [],
                         "ready": ready}
    return {"wallets": wallets, "ready": ready}


class PreflightTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key = Path(self.tmp.name) / "oracle_key.json"
        self.key.write_text("{}")
        os.chmod(self.key, 0o600)
        self.ledger = str(Path(self.tmp.name) / "sfd.jsonl")

    def test_all_green_is_ready(self):
        result = preflight.run(
            ledger_path=self.ledger, oracle_key_path=self.key,
            utxo_status=lambda: funding(True, 241_111))
        # Tools are checked against this machine; only assert the
        # injected checks and that readiness requires all of them.
        by_name = {c["name"]: c for c in result["checks"]}
        self.assertTrue(by_name["funding"]["ok"])
        self.assertTrue(by_name["ledger"]["ok"])
        self.assertTrue(by_name["oracle-key"]["ok"])
        self.assertEqual(result["ready_for_wp5"],
                         all(c["ok"] for c in result["checks"]))

    def test_unfunded_wallets_block_wp5(self):
        result = preflight.run(
            ledger_path=self.ledger, oracle_key_path=self.key,
            utxo_status=lambda: funding(False, 0))
        self.assertFalse(result["ready_for_wp5"])
        funding_check = result["checks"][1]
        self.assertEqual(
            funding_check["detail"]["sfd-user"]["shortfall_sats"],
            241_111)

    def test_funding_api_failure_fails_closed(self):
        def boom():
            raise chainview.ChainViewError("no Signet API answered")
        check = preflight.check_funding(boom)
        self.assertFalse(check["ok"])
        self.assertIn("no Signet API answered", check["detail"])

    def test_claimed_ready_flag_is_rederived_not_trusted(self):
        # The gate judged funding on the claimed "ready" alone:
        # empty wallets, or ready=True over zero balances, passed
        # (and a malformed shape crashed instead of failing
        # closed). The verdict now re-derives from the figures.
        for bad in ({"wallets": {}, "ready": True},
                    funding(True, 0),
                    {"wallets": {"sfd-user": {
                        "confirmed_sats": 241_111,
                        "shortfall_sats": 0, "source": "fixture"}},
                     "ready": True},
                    {"ready": True},
                    None):
            check = preflight.check_funding(lambda bad=bad: bad)
            self.assertFalse(check["ok"], bad)
        # Honest figures still pass even if the flag disagrees.
        check = preflight.check_funding(
            lambda: funding(False, 241_111))
        self.assertTrue(check["ok"])

    def test_funding_identity_is_rederived_not_trusted(self):
        # Figures alone passed for the same address in both roles
        # (one balance counted twice), for a stranger's address,
        # and from an invented source. Each role must report its
        # own WP1 address, the exact need, and a known endpoint.
        def variant(mutate):
            result = funding(True, 241_111)
            mutate(result["wallets"])
            return result

        user = chainview.DEFAULT_ADDRESSES["sfd-user"]
        for bad in (
                variant(lambda w: w["sfd-hp"].update(address=user)),
                variant(lambda w: w["sfd-user"].update(
                    address=chainview.DEFAULT_ADDRESSES["sfd-hp"])),
                variant(lambda w: w["sfd-user"].update(
                    source="fixture")),
                variant(lambda w: w["sfd-hp"].update(
                    funding_need_sats=1)),
                variant(lambda w: w["sfd-user"].pop("address"))):
            check = preflight.check_funding(lambda bad=bad: bad)
            self.assertFalse(check["ok"], bad)
        check = preflight.check_funding(lambda: funding(True, 241_111))
        self.assertTrue(check["ok"])
        self.assertEqual(check["detail"]["sfd-user"]["address"], user)

    def test_cross_endpoint_minimum_is_rederived_not_trusted(self):
        # A claimed confirmed above the lowest per-endpoint
        # figure hid a disagreeing endpoint behind a ready
        # verdict. Confirmed must be the minimum of "sources",
        # from known endpoints only, with "source" naming an
        # endpoint that reported that minimum.
        def variant(mutate):
            result = funding(True, 241_111)
            mutate(result["wallets"]["sfd-user"])
            return result

        for bad in (
                variant(lambda w: w["sources"].update(
                    {"mempool.space": 0})),
                variant(lambda w: w.update(sources={})),
                variant(lambda w: w.pop("sources")),
                variant(lambda w: w["sources"].update(
                    {"fixture": 241_111})),
                variant(lambda w: w["sources"].update(
                    {"blockstream.info": True})),
                variant(lambda w: (
                    w["sources"].update({"blockstream.info": 300_000}),
                    w.update(source="blockstream.info",
                             confirmed_sats=241_111)))):
            check = preflight.check_funding(lambda bad=bad: bad)
            self.assertFalse(check["ok"], bad)
        check = preflight.check_funding(lambda: funding(True, 241_111))
        self.assertTrue(check["ok"])
        self.assertEqual(
            check["detail"]["sfd-user"]["sources"],
            {"blockstream.info": 241_111, "mempool.space": 241_111})

    def test_lone_source_figures_do_not_pass_funding(self):
        # Full-need figures standing on one endpoint while the
        # other errored passed the funding check. Corroboration
        # is re-derived: "sources" must cover every known
        # endpoint. The honest lone figures still report (not an
        # inconsistency error), they just do not pass.
        result = funding(True, 241_111)
        for wallet in result["wallets"].values():
            wallet["sources"] = {"blockstream.info": 241_111}
            wallet["tip_heights"] = {"blockstream.info": 101}
            wallet["bound_sources"] = ["blockstream.info"]
        check = preflight.check_funding(lambda: result)
        self.assertFalse(check["ok"])
        self.assertEqual(
            check["detail"]["sfd-user"]["confirmed_sats"], 241_111)
        self.assertEqual(check["detail"]["sfd-user"]["sources"],
                         {"blockstream.info": 241_111})

    def test_balance_without_bound_utxos_does_not_pass(self):
        # The preflight stood on the balance-only funding_status:
        # stats both endpoints invented at exactly the need over
        # an empty UTXO set read ready (reproduced 2026-12-14),
        # while the bound UTXO view refuses that view outright.
        # Confirmed must now be the sum of bound, inclusion-proven
        # UTXOs -- an empty set, an unbound count, a missing
        # inclusion, the same outpoint in both wallets, a UTXO
        # above an answering tip, and a stranger script all fail.
        def variant(mutate):
            result = funding(True, 241_111)
            mutate(result["wallets"])
            return result

        for bad in (
                variant(lambda w: w["sfd-user"].update(
                    confirmed_utxos=[])),
                variant(lambda w: w["sfd-user"].update(
                    utxos_bound=0)),
                variant(lambda w: w["sfd-user"].update(
                    utxo_inclusions_bound=0)),
                variant(lambda w: w["sfd-user"].update(
                    utxos_unspent_bound=0)),
                variant(lambda w: w["sfd-user"].update(
                    utxos_mature_bound=0)),
                variant(lambda w: w["sfd-user"].update(
                    utxos_final_bound=0)),
                variant(lambda w: w["sfd-user"].update(
                    utxos_value_bound=0)),
                variant(lambda w: w["sfd-user"].update(
                    utxos_spend_shape_bound=0)),
                variant(lambda w: w["sfd-hp"]["confirmed_utxos"][0]
                        .update(txid=w["sfd-user"]
                                ["confirmed_utxos"][0]["txid"])),
                variant(lambda w: w["sfd-user"]
                        ["confirmed_utxos"][0].update(
                            block_height=102)),
                variant(lambda w: w["sfd-user"].update(
                    script_pubkey_hex=chainview.script_pubkey_hex(
                        chainview.DEFAULT_ADDRESSES["sfd-hp"]))),
                variant(lambda w: w["sfd-user"]
                        ["confirmed_utxos"][0].update(
                            value_sats=241_110))):
            check = preflight.check_funding(lambda bad=bad: bad)
            self.assertFalse(check["ok"], bad)
        check = preflight.check_funding(lambda: funding(True, 241_111))
        self.assertTrue(check["ok"])
        self.assertEqual(
            check["detail"]["sfd-user"]["confirmed_utxo_count"], 1)
        self.assertEqual(
            check["detail"]["sfd-user"]["utxo_inclusions_bound"], 1)

    def test_bound_sources_and_endpoint_errors_rederived(self):
        # 2026-12-15 live: the funding detail dropped
        # endpoint_errors, so a not-ready verdict at exactly the
        # need showed one source and no reason the other two did
        # not answer. The errors now travel in the detail, and
        # corroboration re-derives bound_sources: agreement
        # between two endpoints neither of which bound the set
        # (all counts zero) reports but never passes, counts
        # claimed with no bound source are inconsistent, and one
        # bound source plus one agreement-only source passes.
        result = funding(True, 241_111)
        for wallet in result["wallets"].values():
            wallet["bound_sources"] = ["blockstream.info"]
            wallet["endpoint_errors"] = [
                "mempool.space: timed out",
                "rbitcoin.space: binding reads unavailable "
                "(timed out); agreement only"]
        check = preflight.check_funding(lambda: result)
        self.assertTrue(check["ok"])
        detail = check["detail"]["sfd-user"]
        self.assertEqual(detail["bound_sources"],
                         ["blockstream.info"])
        self.assertEqual(len(detail["endpoint_errors"]), 2)

        # No bound source, counts honestly zero: reported, not
        # ready, errors still visible.
        result = funding(True, 241_111)
        for wallet in result["wallets"].values():
            wallet["bound_sources"] = []
            wallet["endpoint_errors"] = ["binding reads down"]
            for key in ("utxos_bound", "utxo_inclusions_bound",
                        "utxos_unspent_bound", "utxos_mature_bound",
                        "utxos_final_bound", "utxos_value_bound",
                        "utxos_spend_shape_bound"):
                wallet[key] = 0
        check = preflight.check_funding(lambda: result)
        self.assertFalse(check["ok"])
        self.assertEqual(
            check["detail"]["sfd-user"]["endpoint_errors"],
            ["binding reads down"])

        # Counts claimed with no bound source, a bound source
        # outside sources, duplicates, and malformed errors are
        # inconsistent figures, never a pass.
        def variant(mutate):
            result = funding(True, 241_111)
            mutate(result["wallets"]["sfd-user"])
            return result

        for bad in (
                variant(lambda w: w.update(bound_sources=[])),
                variant(lambda w: w.update(
                    bound_sources=["rbitcoin.space"])),
                variant(lambda w: w.update(
                    bound_sources=["blockstream.info",
                                   "blockstream.info"])),
                variant(lambda w: w.update(
                    endpoint_errors="mempool.space: timed out")),
                variant(lambda w: w.update(
                    endpoint_errors=[42]))):
            check = preflight.check_funding(lambda bad=bad: bad)
            self.assertFalse(check["ok"], bad)

    def test_offline_is_never_ready(self):
        result = preflight.run(ledger_path=self.ledger, offline=True,
                               oracle_key_path=self.key)
        self.assertFalse(result["ready_for_wp5"])
        self.assertIn("not checked", result["checks"][1]["detail"])

    def test_absent_ledger_is_ok_but_reported_absent(self):
        check = preflight.check_ledger(self.ledger)
        self.assertTrue(check["ok"])
        self.assertIn("absent", check["detail"])

    def test_tampered_ledger_fails_closed(self):
        Path(self.ledger).write_text('{"seq": 0, "hash": "00"}\n')
        check = preflight.check_ledger(self.ledger)
        self.assertFalse(check["ok"])

    def _mint_fixture(self):
        ledger = lifecycle.Ledger(self.ledger)
        lifecycle.mint(ledger, currency="USD", p0_cents=4_500_000,
                       mint_cents=10_000, user_pubkey=USER_PK,
                       hp_pubkey=HP_PK, created_at=1_700_000_000)
        return ledger

    def test_sound_ledger_passes(self):
        self._mint_fixture()
        check = preflight.check_ledger(self.ledger)
        self.assertTrue(check["ok"])
        self.assertEqual(check["detail"]["vaults"], 1)

    def test_unsound_ledger_is_not_ready(self):
        # The hash chain alone does not make a record true: a
        # hand-appended live-mode record (chain recomputed by
        # append itself) replayed cleanly and preflight called
        # the ledger ok while every lifecycle transition refused
        # it. Any status() flag must block WP5 readiness.
        ledger = self._mint_fixture()
        ledger.append({"kind": "transfer", "mode": "live",
                       "vault_id": "x", "amount_sats": 222_222})
        check = preflight.check_ledger(self.ledger)
        self.assertFalse(check["ok"])
        self.assertEqual(check["detail"]["flags"]
                         ["unknown_record_entries"], [1])

    def test_symlinked_or_nonregular_paths_are_not_ready(self):
        # exists()+stat() follow links: a symlink to a 0600 key
        # file (and even a FIFO at 0600) passed the oracle-key
        # check while load_secret refuses the symlink with
        # O_NOFOLLOW, and a dangling symlink at the ledger path
        # read as "absent, fine before first mint" while the
        # first append refuses it (all reproduced 2026-12-14).
        # Preflight must mirror the gates it stands in for.
        key_link = Path(self.tmp.name) / "key_link.json"
        key_link.symlink_to(self.key)
        self.assertFalse(preflight.check_oracle_key(key_link)["ok"])
        key_fifo = Path(self.tmp.name) / "key_fifo.json"
        os.mkfifo(key_fifo, 0o600)
        self.assertFalse(preflight.check_oracle_key(key_fifo)["ok"])
        dangling = Path(self.tmp.name) / "dangling.jsonl"
        dangling.symlink_to(Path(self.tmp.name) / "nowhere.jsonl")
        check = preflight.check_ledger(str(dangling))
        self.assertFalse(check["ok"])
        self.assertIn("symlink", check["detail"])
        ledger_fifo = Path(self.tmp.name) / "ledger_fifo.jsonl"
        os.mkfifo(ledger_fifo, 0o600)
        self.assertFalse(
            preflight.check_ledger(str(ledger_fifo))["ok"])
        # The honest shapes still pass.
        self.assertTrue(preflight.check_oracle_key(self.key)["ok"])
        self.assertTrue(preflight.check_ledger(self.ledger)["ok"])

    def test_oracle_key_missing_or_loose_mode_fails(self):
        missing = preflight.check_oracle_key(
            Path(self.tmp.name) / "nope.json")
        self.assertFalse(missing["ok"])
        os.chmod(self.key, 0o644)
        loose = preflight.check_oracle_key(self.key)
        self.assertFalse(loose["ok"])
        self.assertIn("0o644", loose["detail"])

    def test_disagreeing_endpoints_do_not_pass_funding(self):
        # Corroboration was attendance, not agreement: the
        # minimum at exactly the need, another endpoint higher
        # and corroborated False (the bound view's own verdict
        # on a disagreed set) passed, because only the source
        # count and one bound source were re-derived (reproduced
        # 2026-12-17). Disagreement reports, never passes; the
        # same holds when figures agree but the set did not.
        result = funding(True, 241_111)
        w = result["wallets"]["sfd-user"]
        other = [k for k in w["sources"] if k != w["source"]][0]
        w["sources"][other] = 300_000
        w["corroborated"] = False
        check = preflight.check_funding(lambda: result)
        self.assertFalse(check["ok"])
        self.assertEqual(
            check["detail"]["sfd-user"]["confirmed_sats"], 241_111)
        result = funding(True, 241_111)
        result["wallets"]["sfd-hp"]["corroborated"] = False
        self.assertFalse(
            preflight.check_funding(lambda: result)["ok"])
        self.assertTrue(preflight.check_funding(
            lambda: funding(True, 241_111))["ok"])

    def test_verdict_shape_is_checked(self):
        # all([]) read ready, and so did any partial, duplicated,
        # reordered or forged check list (reproduced 2026-12-17).
        good = [{"name": n, "ok": True, "detail": "d"}
                for n in ("tools", "funding", "ledger",
                          "oracle-key")]
        self.assertTrue(preflight.evaluate(good)["ready_for_wp5"])
        forged = dict(good[1], ok="yes")
        for bad in ([], good[:3], good + good[:1], good[::-1],
                    [good[0]] * 4, [good[0], forged] + good[2:],
                    None, "checks"):
            self.assertFalse(
                preflight.evaluate(bad)["ready_for_wp5"], bad)

    def test_broken_tool_lookup_fails_closed(self):
        # A raising lookup crashed the preflight and an
        # empty-string path read as found (reproduced 2026-12-17).
        def raising(name):
            raise RuntimeError("lookup down")
        check = preflight.check_tools(which=raising, extra_dirs=())
        self.assertFalse(check["ok"])
        self.assertIn("lookup down", check["detail"])
        for which in (lambda n: "", lambda n: 42,
                      lambda n: "/nonexistent/" + n):
            self.assertFalse(preflight.check_tools(
                which=which, extra_dirs=())["ok"])

    def test_figures_are_strict_ints(self):
        # Bool/float counts, shortfall and funding need travelled
        # as figures (True inclusions, False shortfall, 241111.0
        # need all passed; reproduced 2026-12-17).
        result = funding(True, 241_111)
        w = result["wallets"]["sfd-user"]
        w.update(utxo_inclusions_bound=True, utxos_final_bound=1.0,
                 shortfall_sats=False, funding_need_sats=241_111.0)
        self.assertFalse(
            preflight.check_funding(lambda: result)["ok"])

    def test_cross_wallet_mempool_and_block_identity(self):
        # One mempool outpoint claimed by both wallets, a
        # transaction confirmed here and mempool there, and one
        # block hash at two heights all passed (2026-12-17).
        counts = ("utxos_bound", "utxos_unspent_bound",
                  "utxos_mature_bound", "utxos_value_bound",
                  "utxos_spend_shape_bound")
        result = funding(True, 241_111)
        for w in result["wallets"].values():
            w["mempool_utxos"] = [{"txid": "ff" * 32, "vout": 0,
                                   "value_sats": 5_000}]
            for k in counts:
                w[k] = 2
        self.assertFalse(
            preflight.check_funding(lambda: result)["ok"])
        result = funding(True, 241_111)
        w = result["wallets"]["sfd-user"]
        w["mempool_utxos"] = [{
            "txid": w["confirmed_utxos"][0]["txid"], "vout": 1,
            "value_sats": 5}]
        for k in counts:
            w[k] = 2
        self.assertFalse(
            preflight.check_funding(lambda: result)["ok"])
        result = funding(True, 241_111)
        result["wallets"]["sfd-hp"]["confirmed_utxos"][0][
            "block_height"] = 99
        self.assertFalse(
            preflight.check_funding(lambda: result)["ok"])

    def test_error_details_are_bounded_and_failure_proof(self):
        # A hostile exception __str__ crashed the verdict and a
        # huge malformed UTXO flooded it (reproduced 2026-12-17).
        class BadStr(Exception):
            def __str__(self):
                raise RuntimeError("hostile str")

        def boom():
            raise BadStr()
        check = preflight.check_funding(boom)
        self.assertFalse(check["ok"])
        result = funding(True, 241_111)
        result["wallets"]["sfd-user"]["confirmed_utxos"][0][
            "value_sats"] = "x" * 100_000
        check = preflight.check_funding(lambda: result)
        self.assertFalse(check["ok"])
        self.assertLessEqual(len(check["detail"]), 600)

    def test_malformed_paths_and_offline_flag_fail_closed(self):
        # Non-str/Path paths crashed; a non-bool offline flag was
        # truthiness (reproduced 2026-12-17).
        for bad in (None, 1, b"x", ["x"]):
            self.assertFalse(preflight.check_ledger(bad)["ok"])
            self.assertFalse(preflight.check_oracle_key(bad)["ok"])
        called = []
        result = preflight.run(
            ledger_path=self.ledger, offline="yes",
            utxo_status=lambda: called.append(1),
            oracle_key_path=self.key)
        self.assertFalse(result["ready_for_wp5"])
        self.assertEqual(called, [])

    def test_missing_tool_is_named(self):
        check = preflight.check_tools(which=lambda name: None,
                                      extra_dirs=())
        self.assertFalse(check["ok"])
        for tool in preflight.REQUIRED_TOOLS:
            self.assertIn(tool, check["detail"])


if __name__ == "__main__":
    unittest.main()
