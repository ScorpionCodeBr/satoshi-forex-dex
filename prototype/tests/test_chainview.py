# Offline tests for the read-only Signet chain view (WP4/WP5).
# No network: fetchers are injected fixtures in the Esplora shape.
import hashlib
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chainview  # noqa: E402

ADDR = chainview.DEFAULT_ADDRESSES["sfd-user"]

# The fixture spend key: its HASH160 is the P2WPKH program the
# fixture prevouts pay, so the witness public key hash-binds
# to the prevout exactly as BIP 141 demands (the funding
# wallets' own keys are not known to the tests).
KEY_ITEM = b"\x02" + b"\x22" * 32


def _hash160(data):
    return hashlib.new(
        "ripemd160", hashlib.sha256(data).digest()).digest()


KEY_PROGRAM = _hash160(KEY_ITEM)
KEY_SCRIPT_HEX = "0014" + KEY_PROGRAM.hex()
KEY_ADDR = chainview._bech32_encode_witness(0, KEY_PROGRAM)


def payload(address=ADDR, chain=(0, 0, 0), mempool=(0, 0, 0)):
    def stats(t):
        return {"funded_txo_count": 1 if t[0] else 0,
                "funded_txo_sum": t[0],
                "spent_txo_count": 1 if t[1] else 0,
                "spent_txo_sum": t[1],
                "tx_count": t[2]}
    return {"address": address, "chain_stats": stats(chain),
            "mempool_stats": stats(mempool)}


def _dsha256(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def make_utxo_txs(specs, height=335_000, block_time=1_766_000_000,
                  confirmed=True, coinbase=False, locktime=0,
                  sequence=0xFFFFFFFF, prev_value=None,
                  prev_vout=0):
    """Real transactions (and one real block) behind UTXO entries.

    specs is a list of transactions, each a list of (address,
    value) outputs. Returns (entries, serve): entries[i] is the
    Esplora UTXO list for transaction i, and serve(url) answers
    the /tx/<txid>/hex, /tx/<txid>/merkle-proof, and
    /block/<hash>/header reads the contents/inclusion binding
    makes, raising KeyError for anything else. The block is a
    genuine merkle tree over exactly these transactions, so a
    fixture UTXO is proven the same way a live one must be.
    """
    txs, prev_txs = [], []
    for index, outputs in enumerate(specs):
        # Ordinary faucet-shaped transactions by default, spending
        # a real previous transaction (served by `serve`) whose
        # output covers this transaction's outputs plus a fee --
        # value conservation binds the inputs, so an invented
        # prevout hash is no longer a fixture a block could
        # contain. coinbase=True builds the null-prevout shape
        # only a block's first transaction may carry.
        if coinbase:
            prevout = b"\x00" * 32 + b"\xff\xff\xff\xff"
        else:
            prev_script = bytes.fromhex(KEY_SCRIPT_HEX)
            value_in = (sum(v for _, v in outputs) + 1_000
                        if prev_value is None else prev_value)
            prev_raw = (2).to_bytes(4, "little") + b"\x01" \
                + b"\x00" * 32 + b"\xff\xff\xff\xff" \
                + b"\x03\x01\x64" + bytes([index]) \
                + (0xFFFFFFFF).to_bytes(4, "little") + b"\x01" \
                + value_in.to_bytes(8, "little") \
                + bytes([len(prev_script)]) + prev_script \
                + (0).to_bytes(4, "little")
            prev_txid = _dsha256(prev_raw)[::-1].hex()
            prev_txs.append((prev_txid, prev_raw.hex()))
            prevout = bytes.fromhex(prev_txid)[::-1] \
                + prev_vout.to_bytes(4, "little")
        # A coinbase scriptSig is 2..100 bytes by consensus and
        # carries the block height (BIP 34); an ordinary input's
        # is empty here. The fixture coinbase must be one a
        # block could actually contain.
        height_bytes = height.to_bytes(
            max(1, (height.bit_length() + 8) // 8), "little")
        # BIP 34 on Signet: heights 1..16 commit as OP_1..OP_16
        # alone (plus a pad byte for the 2-byte scriptSig floor).
        height_push = (bytes([0x50 + height, 0])
                       if 1 <= height <= 16
                       else bytes([len(height_bytes)])
                       + height_bytes)
        script_sig = height_push if coinbase else b""
        stripped = (2).to_bytes(4, "little") + b"\x01" + prevout \
            + bytes([len(script_sig)]) + script_sig \
            + sequence.to_bytes(4, "little") \
            + bytes([len(outputs)])
        for address, value in outputs:
            script = bytes.fromhex(
                chainview.script_pubkey_hex(address))
            stripped += value.to_bytes(8, "little") \
                + bytes([len(script)]) + script
        stripped += locktime.to_bytes(4, "little")
        if coinbase:
            raw = stripped
        else:
            # The prevout is P2WPKH: BIP 141 demands an empty
            # scriptSig and a two-item witness, so the fixture
            # spends it in segwit serialization (txid from the
            # stripped form).
            witness = b"\x02\x40" + b"\x11" * 64 \
                + b"\x21" + b"\x02" + b"\x22" * 32
            raw = stripped[:4] + b"\x00\x01" + stripped[4:-4] \
                + witness + stripped[-4:]
        txs.append((_dsha256(stripped)[::-1].hex(), raw.hex()))
    # Merkle tree (duplicate-last pairing), proof per transaction.
    leaves = [bytes.fromhex(txid)[::-1] for txid, _ in txs]
    proofs = []
    for pos in range(len(leaves)):
        branch, level, index = [], leaves, pos
        while len(level) > 1:
            if len(level) % 2:
                level = level + [level[-1]]
            branch.append(level[index ^ 1][::-1].hex())
            level = [_dsha256(level[i] + level[i + 1])
                     for i in range(0, len(level), 2)]
            index //= 2
        proofs.append(branch)
    root = leaves[0]
    level = leaves
    while len(level) > 1:
        if len(level) % 2:
            level = level + [level[-1]]
        level = [_dsha256(level[i] + level[i + 1])
                 for i in range(0, len(level), 2)]
        root = level[0]
    header = (2).to_bytes(4, "little") + b"\x00" * 32 + root \
        + block_time.to_bytes(4, "little") \
        + (0x1D00FFFF).to_bytes(4, "little") + (0).to_bytes(4, "little")
    block_hash = _dsha256(header)[::-1].hex()
    entries = []
    for (txid, _), outputs in zip(txs, specs):
        status = ({"confirmed": True, "block_height": height,
                   "block_hash": block_hash,
                   "block_time": block_time}
                  if confirmed else {"confirmed": False})
        entries.append([{"txid": txid, "vout": vout,
                         "status": dict(status), "value": value}
                        for vout, (_, value) in enumerate(outputs)])

    def serve(url):
        for prev_txid, prev_hex in prev_txs:
            if url.endswith(f"/tx/{prev_txid}/hex"):
                return prev_hex
        for pos, (txid, raw_hex) in enumerate(txs):
            if url.endswith(f"/tx/{txid}/hex"):
                return raw_hex
            if url.endswith(f"/tx/{txid}/outspends"):
                return [{"spent": False}] * len(specs[pos])
            if url.endswith(f"/tx/{txid}/merkle-proof"):
                return {"block_height": height,
                        "merkle": proofs[pos], "pos": pos}
        if url.endswith(f"/block/{block_hash}/header"):
            return header.hex()
        raise KeyError(url)

    return entries, serve


def merge_serve(*serves):
    def serve(url):
        for one in serves:
            try:
                return one(url)
            except KeyError:
                continue
        raise KeyError(url)
    return serve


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
        self.requests = []

    def __enter__(self):
        self.real = chainview._OPENER
        handler = self.handler
        requests = self.requests

        class Opener:
            def open(self, request, timeout=15):
                requests.append(request)
                url = getattr(request, "full_url", request)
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
        # One endpoint down no longer blocks: the two answering
        # endpoints form the corroboration quorum (a lone answer
        # still never reads ready -- see the lone-endpoint gate
        # test below).
        self.assertEqual(view["confirmed_sats"], 241_111)
        self.assertTrue(view["corroborated"])
        self.assertTrue(view["ready"])
        self.assertEqual(len(calls), 3)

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
            self.assertEqual(len(calls), 3)
            self.assertEqual(view["confirmed_sats"], 0)
            self.assertEqual(view["shortfall_sats"], need)
            self.assertFalse(view["ready"])
            self.assertEqual(
                sorted(view["sources"].values()), [0, 0, need])
            self.assertEqual(view["sources"][view["source"]], 0)

    def test_agreeing_endpoints_still_read_ready(self):
        # Corroboration is not a new blocker when every endpoint
        # answers: all at the need read ready, all figures
        # recorded.
        need = chainview.FUNDING_NEED_SATS
        view = chainview.address_status(
            ADDR, fetch=lambda url: payload(chain=(need, 0, 1)))
        self.assertTrue(view["corroborated"])
        self.assertTrue(view["ready"])
        self.assertEqual(view["endpoint_errors"], [])
        self.assertEqual(view["sources"],
                         {"blockstream.info": need,
                          "mempool.space": need,
                          "rbitcoin.space": need})

    def test_lone_endpoint_cannot_green_light_wp5(self):
        # Disagreement blocked, but silence did not: one endpoint
        # claiming the full 241,111 while the others errored read
        # ready for both wallets, against the plan's "never
        # depend on one" mitigation. The lone figure is still
        # reported (balance, zero shortfall); readiness waits for
        # a quorum of two agreeing endpoints, whichever pairing
        # survives.
        need = chainview.FUNDING_NEED_SATS
        for down_hosts in (("blockstream", "mempool"),
                           ("blockstream", "rbitcoin"),
                           ("mempool", "rbitcoin")):
            def fetch(url, down_hosts=down_hosts):
                if any(host in url for host in down_hosts):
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
                self.assertEqual(len(wallet["endpoint_errors"]), 2)

    def test_quorum_of_two_agreeing_endpoints_reads_ready(self):
        # 2026-12-15: both wallets funded at exactly the need,
        # mempool.space timing out repeatedly from this VM, and
        # the every-endpoint rule kept WP5 waiting on one flaky
        # host while two independent endpoints agreed exactly.
        # Any two agreeing endpoints now form the quorum --
        # whichever host is silent -- while the lone-endpoint
        # test above keeps one answer from ever reading ready.
        need = chainview.FUNDING_NEED_SATS
        for down_host in ("blockstream", "mempool", "rbitcoin"):
            def fetch(url, down_host=down_host):
                if down_host in url:
                    raise OSError("timed out")
                return payload(address=url.rsplit("/", 1)[-1],
                               chain=(need, 0, 1))

            status = chainview.funding_status(fetch=fetch)
            self.assertTrue(status["ready"], down_host)
            for wallet in status["wallets"].values():
                self.assertTrue(wallet["corroborated"])
                self.assertEqual(len(wallet["sources"]), 2)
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

    def test_fetch_retries_transient_failures_only(self):
        # mempool.space times out intermittently from this VM, and
        # one timed-out read failed the whole endpoint, so a funded
        # wallet could not corroborate (reproduced 2026-12-14).
        # Transient failures (timeout, reset, HTTP 429/5xx) retry a
        # bounded number of times; answers (redirect/4xx, oversized,
        # wrong final URL) never do, and a permanently down
        # endpoint still fails after exactly FETCH_ATTEMPTS tries.
        import urllib.error
        url = f"{chainview.ENDPOINTS[1][1]}/blocks/tip/height"
        real_backoff = chainview.FETCH_BACKOFF_SECONDS
        chainview.FETCH_BACKOFF_SECONDS = (0, 0)
        try:
            for failure in (
                    TimeoutError("The read operation timed out"),
                    ConnectionResetError("reset by peer"),
                    urllib.error.URLError("timed out"),
                    urllib.error.HTTPError(url, 503, "unavailable",
                                           None, None),
                    urllib.error.HTTPError(url, 429, "slow down",
                                           None, None)):
                calls = []

                def flaky(u, failure=failure, calls=calls):
                    calls.append(u)
                    if len(calls) < chainview.FETCH_ATTEMPTS:
                        raise failure
                    return Resp(b"335215", u)

                with stub_opener(flaky):
                    self.assertEqual(chainview._fetch_text(url),
                                     "335215")
                self.assertEqual(len(calls),
                                 chainview.FETCH_ATTEMPTS)
            # Permanently down: bounded, then the error surfaces.
            calls = []

            def down(u):
                calls.append(u)
                raise TimeoutError("The read operation timed out")

            with stub_opener(down):
                with self.assertRaises(TimeoutError):
                    chainview._fetch_text(url)
            self.assertEqual(len(calls), chainview.FETCH_ATTEMPTS)
            # Answers never retry: 404, a refused redirect (302),
            # oversized body, wrong final URL -- one call each.
            for failure in (
                    urllib.error.HTTPError(url, 404, "nope",
                                           None, None),
                    urllib.error.HTTPError(url, 302, "elsewhere",
                                           None, None)):
                calls = []

                def answering(u, failure=failure, calls=calls):
                    calls.append(u)
                    raise failure

                with stub_opener(answering):
                    with self.assertRaises(
                            urllib.error.HTTPError):
                        chainview._fetch_text(url)
                self.assertEqual(len(calls), 1)
            big = b"A" * (chainview.MAX_RESPONSE_BYTES + 1)
            for body, final in ((big, url),
                                (b"335215",
                                 "https://example.invalid/tip")):
                calls = []

                def bad_body(u, b=body, f=final, calls=calls):
                    calls.append(u)
                    return Resp(b, f)

                with stub_opener(bad_body):
                    with self.assertRaises(chainview.ChainViewError):
                        chainview._fetch_text(url)
                self.assertEqual(len(calls), 1)
        finally:
            chainview.FETCH_BACKOFF_SECONDS = real_backoff

    def test_fetch_names_itself_with_explicit_user_agent(self):
        # rbitcoin.space answers 403 to urllib's default
        # Python-urllib agent and 200 to an identified client
        # (reproduced live 2026-12-15), which silently dropped
        # the third endpoint from the quorum. Every read must
        # carry the explicit agent, on the URL asked.
        url = f"{chainview.ENDPOINTS[2][1]}/blocks/tip/height"
        with stub_opener(lambda u: Resp(b"335228", u)) as stub:
            self.assertEqual(chainview._fetch_text(url), "335228")
        self.assertEqual(len(stub.requests), 1)
        request = stub.requests[0]
        self.assertEqual(request.full_url, url)
        self.assertEqual(request.get_header("User-agent"),
                         chainview.FETCH_USER_AGENT)
        self.assertNotIn("Python-urllib", chainview.FETCH_USER_AGENT)

    def test_corroborated_utxos_are_the_funding_psbt_inputs(self):
        # funding_psbt's gate says inputs must come from the party's
        # own wallet or the corroborated chain view, but the view
        # only read balances: a ready funding view carried no
        # outpoint, value, or script to build from (reproduced
        # 2026-12-14). address_utxos/utxo_status are that source.
        need = chainview.FUNDING_NEED_SATS
        hp = chainview.DEFAULT_ADDRESSES["sfd-hp"]

        def utxo(txid_char, value, confirmed=True, vout=0):
            status = ({"confirmed": True, "block_height": 335_000,
                       "block_hash": "ab" * 32,
                       "block_time": 1_766_000_000}
                      if confirmed else {"confirmed": False})
            return {"txid": txid_char * 64, "vout": vout,
                    "status": status, "value": value}

        def stats(address, total, count):
            return {"address": address,
                    "chain_stats": {
                        "funded_txo_count": count,
                        "funded_txo_sum": total,
                        "spent_txo_count": 0, "spent_txo_sum": 0,
                        "tx_count": count},
                    "mempool_stats": {
                        "funded_txo_count": 0, "funded_txo_sum": 0,
                        "spent_txo_count": 0, "spent_txo_sum": 0,
                        "tx_count": 0}}

        (user_a, user_b, hp_d), serve_confirmed = make_utxo_txs(
            [[(ADDR, need - 10_000)], [(ADDR, 10_000)],
             [(hp, need)]])
        (user_c,), serve_mempool = make_utxo_txs(
            [[(ADDR, 5_000)]], confirmed=False)
        serve = merge_serve(serve_confirmed, serve_mempool)
        block_hash = user_a[0]["status"]["block_hash"]
        user_set = user_a + user_b + user_c
        hp_set = hp_d

        def make_fetch(user=user_set, hp_utxos=hp_set, down=None,
                       user_stats=None):
            def fetch(url):
                if down and any(host in url for host in
                                (down if isinstance(down, tuple)
                                 else (down,))):
                    raise OSError("timed out")
                if url.endswith("/blocks/tip/height"):
                    return 335_100
                if "/block-height/" in url:
                    return "cd" * 32 if url.endswith("335001") \
                        else block_hash
                if "/tx/" in url or "/block/" in url:
                    return serve(url)
                address = ADDR if ADDR in url else hp
                mine = user if address == ADDR else hp_utxos
                if url.endswith("/utxo"):
                    return mine
                if address == ADDR and user_stats is not None:
                    return user_stats
                confirmed = [u for u in mine
                             if u["status"]["confirmed"]]
                return stats(address,
                             sum(u["value"] for u in confirmed),
                             len(confirmed))
            return fetch

        # Agreeing endpoints: ready, exact inputs, script derived
        # from the address, mempool reported but not counted.
        status = chainview.utxo_status(fetch=make_fetch())
        self.assertTrue(status["ready"])
        user = status["wallets"]["sfd-user"]
        self.assertEqual(user["confirmed_sats"], need)
        self.assertEqual(
            sorted(u["value_sats"]
                   for u in user["confirmed_utxos"]),
            [10_000, need - 10_000])
        self.assertEqual(user["utxos_bound"], 3)
        self.assertEqual(user["utxo_inclusions_bound"], 2)
        self.assertEqual(user["utxos_unspent_bound"], 3)
        self.assertEqual(user["utxos_mature_bound"], 3)
        self.assertEqual(user["utxos_value_bound"], 3)
        self.assertEqual(len(user["mempool_utxos"]), 1)
        self.assertEqual(
            user["script_pubkey_hex"],
            "0014428408ff0f90c5b8100f72c6ea17fef526c098b6")

        # One endpoint inventing the set while the other reports
        # empty: disagreement blocks, conservative set reported.
        def disagree(url):
            if url.endswith("/blocks/tip/height"):
                return 335_100
            if "/block-height/" in url:
                return block_hash
            if "/tx/" in url or "/block/" in url:
                return serve(url)
            if "mempool" in url:
                address = ADDR if ADDR in url else hp
                return [] if url.endswith("/utxo") \
                    else stats(address, 0, 0)
            return make_fetch()(url)

        view = chainview.address_utxos(ADDR, fetch=disagree)
        self.assertFalse(view["corroborated"])
        self.assertFalse(view["ready"])
        self.assertEqual(view["confirmed_sats"], 0)

        # A lone answering endpoint reports but never reads ready.
        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(down=("mempool", "rbitcoin")))
        self.assertEqual(view["confirmed_sats"], need)
        self.assertFalse(view["ready"])

        # A set that does not sum/count to its own endpoint's
        # stats fails that endpoint (both lying the same way
        # leaves no answering endpoint).
        for bad_stats in (stats(ADDR, need + 1, 2),
                          stats(ADDR, need, 3)):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.address_utxos(
                    ADDR, fetch=make_fetch(user_stats=bad_stats))

        # Malformed shapes refuse: duplicate outpoint, uppercase
        # txid, extra field, unconfirmed carrying block fields,
        # bool value.
        for bad in ([utxo("a", 1), utxo("a", 2)],
                    [dict(utxo("a", 1), txid="A" * 64)],
                    [dict(utxo("a", 1), scriptpubkey="0014")],
                    [dict(utxo("a", 1, confirmed=False),
                          status={"confirmed": False,
                                  "block_height": 1})],
                    [dict(utxo("a", 1), value=True)],
                    {"not": "a list"}):
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_utxos(bad, ADDR)

        # The same confirmed outpoint claimed for both wallets
        # cannot fund both sides (the contents binding refuses
        # it first: the coin pays sfd-user's script, not sfd-hp's).
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.utxo_status(
                fetch=make_fetch(hp_utxos=[user_a[0]]))

    def test_agreement_plus_one_bound_view_corroborates(self):
        # 2026-12-15 live: both wallets funded at exactly the
        # need, mempool.space timing out on every read, and
        # rbitcoin.space answering address/utxo/tip/block-height
        # in under a second while every /tx/* route hung past
        # 60 s -- so no second endpoint could complete the
        # binding reads and the quorum never formed, although
        # blockstream.info bound the set fully and rbitcoin.space
        # agreed on stats, UTXO set, tip, and block ancestry.
        # A transport failure in the binding reads now downgrades
        # that endpoint to agreement-only; readiness still needs
        # a quorum agreeing AND at least one bound view of the
        # agreed set, and a binding validation failure (the
        # endpoint's tx data contradicting its list) still kills
        # the endpoint instead of downgrading it.
        need = chainview.FUNDING_NEED_SATS
        (entries,), serve = make_utxo_txs([[(ADDR, need)]])
        block_hash = entries[0]["status"]["block_hash"]

        def make_fetch(binding_down=(), binding_bad=()):
            def fetch(url):
                host = next(h for h in ("blockstream", "mempool",
                                        "rbitcoin") if h in url)
                if host == "mempool":
                    raise OSError("timed out")
                if "/tx/" in url or "/block/" in url:
                    if host in binding_down:
                        raise OSError("read timed out")
                    if host in binding_bad:
                        return "00" * 32
                    return serve(url)
                if url.endswith("/blocks/tip/height"):
                    return 335_100
                if "/block-height/" in url:
                    return block_hash
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return fetch

        # One bound + one agreement-only: corroborated and ready,
        # bound counts from the bound view, downgrade named.
        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(binding_down=("rbitcoin",)))
        self.assertTrue(view["ready"])
        self.assertTrue(view["corroborated"])
        self.assertEqual(view["bound_sources"], ["blockstream.info"])
        self.assertEqual(set(view["sources"]),
                         {"blockstream.info", "rbitcoin.space"})
        self.assertEqual(view["utxos_bound"], 1)
        self.assertTrue(any("agreement only" in e
                            for e in view["endpoint_errors"]))

        # Agreement with no bound view at all never reads ready.
        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(
                binding_down=("blockstream", "rbitcoin")))
        self.assertFalse(view["ready"])
        self.assertFalse(view["corroborated"])
        self.assertEqual(view["bound_sources"], [])
        self.assertEqual(view["confirmed_sats"], need)

        # Binding data that contradicts the list is not a
        # transport failure: that endpoint is out, leaving a lone
        # bound answer that never reads ready.
        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(binding_bad=("rbitcoin",)))
        self.assertFalse(view["ready"])
        self.assertEqual(set(view["sources"]), {"blockstream.info"})

    def test_utxo_confirmed_above_the_tip_never_reads_ready(self):
        # The UTXO read never asked for the tip, so a "confirmed"
        # faucet UTXO at height 999,999,999 summed and counted
        # exactly to both endpoints' stats and read ready --
        # WP5 green-lit on coins in a block no chain has reached
        # (reproduced 2026-12-14). Per endpoint a confirmed UTXO
        # must now sit at or below that endpoint's own tip, the
        # same chronology tx_status already required of spenders.
        need = chainview.FUNDING_NEED_SATS

        def make_fetch(height, tip, tip_by_host=None):
            (entries,), serve = make_utxo_txs(
                [[(ADDR, need)]], height=height)
            block_hash = entries[0]["status"]["block_hash"]

            def fetch(url):
                if "/block-height/" in url:
                    return block_hash
                if "/tx/" in url or "/block/" in url:
                    return serve(url)
                if url.endswith("/blocks/tip/height"):
                    if tip_by_host:
                        return tip_by_host[
                            "mempool" if ("mempool" in url
                                          or "rbitcoin" in url)
                            else "blockstream"]
                    return tip
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return fetch

        # At the tip exactly: one confirmation, ready, tips
        # reported for re-derivation.
        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(335_100, 335_100))
        self.assertTrue(view["ready"])
        self.assertEqual(view["tip_heights"],
                         {"blockstream.info": 335_100,
                          "mempool.space": 335_100,
                          "rbitcoin.space": 335_100})

        # Above both tips: no endpoint answers validly.
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.address_utxos(
                ADDR, fetch=make_fetch(999_999_999, 335_100))
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.address_utxos(
                ADDR, fetch=make_fetch(335_101, 335_100))

        # Above one endpoint's tip only: that endpoint fails, the
        # lone survivor reports but never reads ready.
        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(
                335_100, None,
                tip_by_host={"blockstream": 335_100,
                             "mempool": 335_099}))
        self.assertEqual(view["confirmed_sats"], need)
        self.assertFalse(view["corroborated"])
        self.assertFalse(view["ready"])
        self.assertEqual(view["tip_heights"],
                         {"blockstream.info": 335_100})

        # A non-integer tip fails the endpoint the same way, and
        # out-of-range heights/times refuse at parse time.
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.address_utxos(
                ADDR, fetch=make_fetch(335_100, "335100"))
        for status in ({"confirmed": True,
                        "block_height": 10_000_001,
                        "block_hash": "ab" * 32,
                        "block_time": 1_766_000_000},
                       {"confirmed": True, "block_height": 1,
                        "block_hash": "ab" * 32,
                        "block_time": 2**32}):
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_utxos(
                    [{"txid": "a" * 64, "vout": 0, "value": 1,
                      "status": status}], ADDR)


    def test_block_identity_one_height_one_block_one_txid_one_status(self):
        # Chronology did not say the blocks were the same blocks:
        # one faucet tx confirmed at two heights, and two UTXOs
        # at one height under two hashes, summed exactly to the
        # stats on both endpoints and read ready (reproduced
        # 2026-12-14). One height is one block; one txid sits in
        # at most one of them.
        need = chainview.FUNDING_NEED_SATS
        hp = chainview.DEFAULT_ADDRESSES["sfd-hp"]

        def utxo(txid_char, vout, value, height=335_000,
                 block_hash="ab" * 32, confirmed=True):
            status = ({"confirmed": True, "block_height": height,
                       "block_hash": block_hash,
                       "block_time": 1_766_000_000}
                      if confirmed else {"confirmed": False})
            return {"txid": txid_char * 64, "vout": vout,
                    "value": value, "status": status}

        def stats(address, total, count):
            return {"address": address,
                    "chain_stats": {
                        "funded_txo_count": count,
                        "funded_txo_sum": total,
                        "spent_txo_count": 0, "spent_txo_sum": 0,
                        "tx_count": count},
                    "mempool_stats": {
                        "funded_txo_count": 0, "funded_txo_sum": 0,
                        "spent_txo_count": 0, "spent_txo_sum": 0,
                        "tx_count": 0}}

        def make_fetch(user_set, hp_set=None, serve=None,
                       block_hash="ab" * 32):
            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return 335_100
                if "/block-height/" in url:
                    return "cd" * 32 if url.endswith("335001") \
                        else block_hash
                if serve and ("/tx/" in url or "/block/" in url):
                    return serve(url)
                address = ADDR if ADDR in url else hp
                mine = user_set if address == ADDR else hp_set
                if url.endswith("/utxo"):
                    return mine
                confirmed = [u for u in mine
                             if u["status"]["confirmed"]]
                return stats(address,
                             sum(u["value"] for u in confirmed),
                             len(confirmed))
            return fetch

        # Legitimate: one faucet tx paying two outputs in one
        # block, and two txs in that same block, read ready.
        (pair,), serve = make_utxo_txs(
            [[(ADDR, need - 1_000), (ADDR, 1_000)]])
        view = chainview.address_utxos(ADDR, fetch=make_fetch(
            pair, serve=serve,
            block_hash=pair[0]["status"]["block_hash"]))
        self.assertTrue(view["ready"])

        # The same txid confirmed in two blocks, or one height
        # under two hashes: no endpoint answers validly.
        for bad in ([utxo("a", 0, need - 1_000),
                     utxo("a", 1, 1_000, height=335_001,
                          block_hash="cd" * 32)],
                    [utxo("a", 0, need - 1_000),
                     utxo("b", 0, 1_000, block_hash="cd" * 32)]):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.address_utxos(ADDR, fetch=make_fetch(bad))

        # Confirmed here and mempool there is the same refusal.
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "two statuses"):
            chainview.parse_utxos(
                [utxo("a", 0, 1),
                 utxo("a", 1, 1, confirmed=False)], ADDR)

        # Across wallets: the tx that paid both sides sits in
        # one block, so sfd-hp's copy at another height refuses
        # (its inclusion proof names the real height).
        (both,), serve = make_utxo_txs([[(ADDR, need), (hp, need)]])
        hp_moved = [dict(both[1], status={
            "confirmed": True, "block_height": 335_001,
            "block_hash": "cd" * 32, "block_time": 1_766_000_000})]
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.utxo_status(fetch=make_fetch(
                [both[0]], hp_set=hp_moved, serve=serve,
                block_hash=both[0]["status"]["block_hash"]))

        # A spender confirmed at the transaction's height under
        # a different hash is a second block at that height.
        spender = {"spent": True, "txid": "e" * 64, "vin": 0,
                   "status": {"confirmed": True,
                              "block_height": 100,
                              "block_hash": "f" * 64,
                              "block_time": 1_700_000_000}}
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.tx_status(
                TXID, fetch=tx_fetch(
                    outspends=[spender, {"spent": False}]))

        # One spender input cannot spend two outputs.
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "two outputs"):
            chainview.parse_outspends([spender, dict(spender)],
                                      TXID, 2)


    def test_confirmed_block_must_be_in_the_best_chain(self):
        # Identity did not say the block is in the best chain: a
        # faucet UTXO "confirmed" in an invented/orphaned block
        # (plausible height, any hex64 hash) summed exactly to
        # both endpoints' stats and read ready, because nobody
        # asked which block the best chain has at that height
        # (reproduced 2026-12-14). Each endpoint must now answer
        # /block-height/<height> with exactly the claimed hash.
        need = chainview.FUNDING_NEED_SATS

        (entries,), serve = make_utxo_txs([[(ADDR, need)]])
        claimed = entries[0]["status"]["block_hash"]

        def make_fetch(best_by_host=None):
            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return 335_100
                if "/block-height/" in url:
                    if best_by_host:
                        return best_by_host[
                            "mempool" if ("mempool" in url
                                          or "rbitcoin" in url)
                            else "blockstream"]
                    return claimed
                if "/tx/" in url or "/block/" in url:
                    return serve(url)
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return fetch

        # Best chain has the claimed block: ready.
        self.assertTrue(chainview.address_utxos(
            ADDR, fetch=make_fetch())["ready"])
        # Both endpoints' best chains have another block there:
        # the confirmed block is an orphan/invention, no answer.
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "not in its best chain"):
            chainview.address_utxos(ADDR, fetch=make_fetch(
                {"blockstream": "cd" * 32,
                 "mempool": "cd" * 32}))
        # One endpoint orphaned: it fails, the lone survivor
        # reports but never reads ready. A malformed best-chain
        # answer fails the same way.
        for best in ("cd" * 32, "not-a-hash", 335_000):
            view = chainview.address_utxos(ADDR, fetch=make_fetch(
                {"blockstream": claimed, "mempool": best}))
            self.assertEqual(view["confirmed_sats"], need)
            self.assertFalse(view["corroborated"])
            self.assertFalse(view["ready"])

        # Same binding for a transaction and its spender: the
        # tx block or a spender block outside the best chain
        # leaves no answering endpoint.
        def orphan_tx(url):
            if "/block-height/" in url:
                return "e" * 64
            return tx_fetch()(url)

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "not in its best chain"):
            chainview.tx_status(TXID, fetch=orphan_tx)
        spender = [{"spent": True, "txid": "e" * 64, "vin": 0,
                    "status": {"confirmed": True,
                               "block_height": 101,
                               "block_hash": "f" * 64,
                               "block_time": 1_700_000_600}},
                   {"spent": False}]
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "not in its best chain"):
            chainview.tx_status(
                TXID, fetch=tx_fetch(outspends=spender))


    def test_utxo_contents_and_inclusion_must_be_proven(self):
        # Ancestry bound the block hash, but the UTXO itself was
        # pure claim: an invented faucet txid carrying exactly
        # the funding need, "confirmed" under a real best-chain
        # hash and summing exactly to both endpoints' stats,
        # read ready -- the funding PSBT would spend a coin no
        # transaction created (reproduced 2026-12-14). Every
        # UTXO must now be the named output of its transaction's
        # raw contents (this address's script, exact value), and
        # a confirmed one must prove inclusion in its block.
        need = chainview.FUNDING_NEED_SATS
        hp = chainview.DEFAULT_ADDRESSES["sfd-hp"]
        (entries,), serve = make_utxo_txs([[(ADDR, need)]])
        claimed = entries[0]["status"]["block_hash"]

        def make_fetch(utxos, serve_tx=serve, total=need):
            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return 335_100
                if "/block-height/" in url:
                    return claimed
                if "/tx/" in url or "/block/" in url:
                    try:
                        return serve_tx(url)
                    except KeyError as exc:
                        # A real 404 is an answer, not a transport
                        # failure: it must kill the endpoint, not
                        # downgrade it to agreement-only.
                        raise urllib.error.HTTPError(
                            url, 404, "not found", None,
                            None) from exc
                if url.endswith("/utxo"):
                    return utxos
                return payload(chain=(total, 0, 1))
            return fetch

        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(entries))
        self.assertTrue(view["ready"])
        self.assertEqual(view["utxos_bound"], 1)
        self.assertEqual(view["utxo_inclusions_bound"], 1)

        invented = [dict(entries[0], txid="a" * 64)]
        diverted_entries, diverted_serve = make_utxo_txs(
            [[(hp, need)]])
        diverted = [dict(diverted_entries[0][0],
                         status=entries[0]["status"])]
        for bad, bad_serve in (
                (invented, serve),
                # Value inflated over the real output.
                ([dict(entries[0], value=need + 100_000)], serve),
                # Real output, but it pays the other wallet.
                (diverted, diverted_serve),
                # Output index the transaction does not have.
                ([dict(entries[0], vout=5)], serve)):
            total = sum(u["value"] for u in bad)
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.address_utxos(
                    ADDR, fetch=make_fetch(bad, bad_serve, total))

        # Inclusion proof that does not fold to the block root.
        def bad_proof(url):
            if url.endswith("/merkle-proof"):
                return {"block_height": 335_000,
                        "merkle": ["e" * 64], "pos": 0}
            return serve(url)

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.address_utxos(
                ADDR, fetch=make_fetch(entries, bad_proof))

        # A mempool UTXO is bound to contents too: an invented
        # one fails the endpoint instead of being reported.
        mempool = [{"txid": "b" * 64, "vout": 0, "value": need,
                    "status": {"confirmed": False}}]
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.address_utxos(
                ADDR, fetch=make_fetch(mempool, serve, 0))

    def test_listed_utxo_spent_in_outspends_never_reads_ready(self):
        # Contents and inclusion bound the coin, but nothing
        # asked whether it is still there: a confirmed UTXO at
        # exactly the funding need read ready while the same
        # endpoints' own outspends said a mempool transaction
        # already spends it (reproduced 2026-12-14) -- a stale
        # UTXO index green-lighting a funding PSBT on a coin
        # already gone. A spent answer now fails that endpoint.
        need = chainview.FUNDING_NEED_SATS
        (entries,), serve = make_utxo_txs([[(ADDR, need)]])
        claimed = entries[0]["status"]["block_hash"]

        def make_fetch(outspends):
            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return 335_100
                if "/block-height/" in url:
                    return claimed
                if url.endswith("/outspends"):
                    return outspends
                if "/tx/" in url or "/block/" in url:
                    return serve(url)
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return fetch

        view = chainview.address_utxos(
            ADDR, fetch=make_fetch([{"spent": False}]))
        self.assertTrue(view["ready"])
        self.assertEqual(view["utxos_unspent_bound"], 1)

        for spent in (
                [{"spent": True, "txid": "e" * 64, "vin": 0,
                  "status": {"confirmed": False}}],
                [{"spent": True, "txid": "e" * 64, "vin": 0,
                  "status": {"confirmed": True,
                             "block_height": 335_001,
                             "block_hash": "cd" * 32,
                             "block_time": 1_766_000_600}}]):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.address_utxos(
                    ADDR, fetch=make_fetch(spent))

        # One endpoint reporting the spend: it does not answer,
        # the lone survivor never reads ready.
        def one_bad(url):
            if ("mempool" in url or "rbitcoin" in url) \
                    and url.endswith("/outspends"):
                return [{"spent": True, "txid": "e" * 64,
                         "vin": 0, "status": {"confirmed": False}}]
            return make_fetch([{"spent": False}])(url)

        view = chainview.address_utxos(ADDR, fetch=one_bad)
        self.assertFalse(view["corroborated"])
        self.assertFalse(view["ready"])



    def test_immature_coinbase_utxo_never_reads_ready(self):
        # Contents, inclusion, and unspent bound the coin, but
        # nothing asked whether it can move yet: a coinbase UTXO
        # at exactly the funding need, 51 confirmations deep,
        # read ready (reproduced 2026-12-14) while consensus
        # rejects spending a coinbase output until the spending
        # block sits 100 heights above its creation block
        # (bad-txns-premature-spend-of-coinbase). An immature
        # coinbase now fails that endpoint; at exactly 100
        # confirmations the next block may spend it and it reads
        # ready; a coinbase listed as mempool refuses outright;
        # an ordinary coin at 1 confirmation is unaffected.
        need = chainview.FUNDING_NEED_SATS

        def make_fetch(entries, serve, tip, confirmed_sats):
            claimed = (entries[0]["status"].get("block_hash")
                       if entries else None)

            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return tip
                if "/block-height/" in url:
                    return claimed
                if "/tx/" in url or "/block/" in url:
                    return serve(url)
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(confirmed_sats, 0,
                                      1 if confirmed_sats else 0))
            return fetch

        (entries,), serve = make_utxo_txs(
            [[(ADDR, need)]], height=335_000, coinbase=True)
        for tip in (335_000, 335_050, 335_098):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "immature coinbase"):
                chainview.address_utxos(
                    ADDR, fetch=make_fetch(entries, serve, tip,
                                           need))
        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(entries, serve, 335_099, need))
        self.assertTrue(view["ready"])
        self.assertEqual(view["utxos_mature_bound"], 1)

        (mempool_entries,), mempool_serve = make_utxo_txs(
            [[(ADDR, need)]], confirmed=False, coinbase=True)
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "coinbase.*mempool"):
            chainview.address_utxos(
                ADDR, fetch=make_fetch(mempool_entries,
                                       mempool_serve, 335_100, 0))

        (ordinary,), ordinary_serve = make_utxo_txs(
            [[(ADDR, need)]], height=335_100)
        view = chainview.address_utxos(
            ADDR, fetch=make_fetch(ordinary, ordinary_serve,
                                   335_100, need))
        self.assertTrue(view["ready"])


def _dsha(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def _varint(n):
    if n < 0xFD:
        return bytes([n])
    return b"\xfd" + n.to_bytes(2, "little")


def serialize_tx(payload):
    """Raw (segwit) serialization of a tx_payload-shaped dict.

    Witness shape follows the prevout (BIP 141/341): coinbase
    the single 32-byte reserved value, P2WPKH two items, other
    witness programs one 64-byte item, legacy prevouts an
    empty witness field (legacy serialization when no input
    carries witness). Empty scriptSigs throughout: the
    fixture transaction is a real transaction whose stripped
    form hashes to its txid, so the raw-binding gate judges the
    same shapes the payload tests describe.
    """
    vin = _varint(len(payload["vin"]))
    for entry in payload["vin"]:
        if entry["is_coinbase"]:
            vin += b"\x00" * 32 + b"\xff\xff\xff\xff"
            # Coinbase scriptSig: 2..100 bytes by consensus,
            # carrying the height (BIP 34 push of 100 here).
            script_sig = b"\x01\x64"
        else:
            vin += bytes.fromhex(entry["txid"])[::-1] \
                + entry["vout"].to_bytes(4, "little")
            script_sig = b""
        vin += _varint(len(script_sig)) + script_sig \
            + entry["sequence"].to_bytes(4, "little")
    vout = _varint(len(payload["vout"]))
    for entry in payload["vout"]:
        script = bytes.fromhex(entry["scriptpubkey"])
        vout += entry["value"].to_bytes(8, "little") \
            + _varint(len(script)) + script
    fields = []
    for entry in payload["vin"]:
        if entry["is_coinbase"]:
            fields.append(b"\x01\x20" + b"\x00" * 32)
            continue
        prev_script = bytes.fromhex(
            entry["prevout"]["scriptpubkey"])
        if len(prev_script) == 22 and prev_script[0] == 0x00:
            fields.append(b"\x02\x40" + b"\x11" * 64
                          + b"\x21\x02" + b"\x22" * 32)
        elif chainview._witness_program(prev_script):
            fields.append(b"\x01\x40" + b"\x11" * 64)
        else:
            fields.append(b"\x00")
    stripped = payload["version"].to_bytes(4, "little") + vin \
        + vout + payload["locktime"].to_bytes(4, "little")
    if all(field == b"\x00" for field in fields):
        return stripped, stripped
    raw = payload["version"].to_bytes(4, "little") + b"\x00\x01" \
        + vin + vout + b"".join(fields) \
        + payload["locktime"].to_bytes(4, "little")
    return raw, stripped


def txid_of(payload):
    return _dsha(serialize_tx(payload)[1])[::-1].hex()


def block_header(txid, block_time=1_700_000_000):
    """Single-transaction block header: merkle root is the txid."""
    header = (2).to_bytes(4, "little") + b"\x00" * 32 \
        + bytes.fromhex(txid)[::-1] \
        + block_time.to_bytes(4, "little") \
        + bytes.fromhex("ffff001d") + (0).to_bytes(4, "little")
    return header.hex(), _dsha(header)[::-1].hex()


def prev_payload(value, locktime):
    """A real previous transaction paying ADDR `value` sats.

    Prevouts are bound to the previous transaction's raw
    contents, so the fixture's prev txids must be hashes of
    actual serializations, not invented hex.
    """
    return {"txid": None, "version": 2, "locktime": locktime,
            "size": 0, "weight": 0, "fee": 0,
            "vin": [{"is_coinbase": True,
                     "sequence": 0xFFFFFFFF}],
            "vout": [{"scriptpubkey": KEY_SCRIPT_HEX,
                      "scriptpubkey_address": KEY_ADDR,
                      "value": value}],
            "status": {"confirmed": False}}


PREV = prev_payload(223_222, 0)
PREV_TXID = txid_of(PREV)
# Same output, different transaction: the unrelated UTXO.
PREV2 = prev_payload(223_222, 1)
PREV2_TXID = txid_of(PREV2)
# The extra 100,000-sat input.
PREV3 = prev_payload(100_000, 2)
PREV3_TXID = txid_of(PREV3)
PREV_RAW = {PREV_TXID: serialize_tx(PREV)[0].hex(),
            PREV2_TXID: serialize_tx(PREV2)[0].hex(),
            PREV3_TXID: serialize_tx(PREV3)[0].hex()}


def tx_payload(confirmed=True, fee=1_000, block_height=100):
    payload = {
        "txid": None, "version": 2, "locktime": 0, "size": 0,
        "weight": 0, "fee": fee,
        "vin": [{"txid": PREV_TXID, "vout": 0,
                 "sequence": 0xFFFFFFFD,
                 "is_coinbase": False,
                 "prevout": {"scriptpubkey": KEY_SCRIPT_HEX,
                             "scriptpubkey_address": KEY_ADDR,
                             "value": 223_222}}],
        "vout": [{"scriptpubkey": "5120" + "22" * 32,
                  "value": 222_222},
                 {"scriptpubkey": chainview.script_pubkey_hex(ADDR),
                  "scriptpubkey_address": ADDR, "value": 0}],
        "status": {"confirmed": False}}
    raw, stripped = serialize_tx(payload)
    payload["txid"] = _dsha(stripped)[::-1].hex()
    payload["size"] = len(raw)
    payload["weight"] = 3 * len(stripped) + len(raw)
    if confirmed:
        payload["status"] = {
            "confirmed": True, "block_height": block_height,
            "block_hash": block_header(payload["txid"])[1],
            "block_time": 1_700_000_000}
    return payload


TXID = tx_payload()["txid"]


def spender_payload(prev_txid, prev_vout, locktime=0):
    """A real transaction spending one named outpoint."""
    return {"txid": None, "version": 2, "locktime": locktime,
            "size": 0, "weight": 0, "fee": 0,
            "vin": [{"txid": prev_txid, "vout": prev_vout,
                     "sequence": 0xFFFFFFFF,
                     "is_coinbase": False,
                     "prevout": {
                         "scriptpubkey":
                             chainview.script_pubkey_hex(ADDR),
                         "scriptpubkey_address": ADDR,
                         "value": 222_222}}],
            "vout": [{"scriptpubkey":
                      chainview.script_pubkey_hex(ADDR),
                      "scriptpubkey_address": ADDR,
                      "value": 221_222}],
            "status": {"confirmed": False}}


# The genuine spender of the fixture funding output, and a real
# transaction spending a different outpoint (the wrong spender).
SPENDER = spender_payload(TXID, 0)
SPENDER_TXID = txid_of(SPENDER)
WRONG_SPENDER = spender_payload(PREV_TXID, 0, locktime=7)
WRONG_SPENDER_TXID = txid_of(WRONG_SPENDER)
SPENDER_RAW = {SPENDER_TXID: serialize_tx(SPENDER)[0].hex(),
               WRONG_SPENDER_TXID:
                   serialize_tx(WRONG_SPENDER)[0].hex()}


def tx_fetch(tx=None, outspends=None, tip=105, down=None,
             mempool_on=None):
    # Serve the payload re-derived from its own serialization:
    # a mutated payload is a different real transaction (its
    # txid, size, weight, and single-tx block follow), exactly
    # as an endpoint serving that transaction would answer.
    served = tx_payload() if tx is None else tx
    raw, stripped = serialize_tx(served)
    served = dict(served, txid=_dsha(stripped)[::-1].hex(),
                  size=len(raw),
                  weight=3 * len(stripped) + len(raw))
    if served["status"].get("confirmed"):
        served["status"] = dict(
            served["status"],
            block_hash=block_header(
                served["txid"],
                served["status"]["block_time"])[1])
    header_hex, block_hash = block_header(served["txid"])
    # Genuine single-transaction blocks: the served transaction
    # and any claimed spender whose block hash really is the
    # header over its own txid. An invented spender block is
    # not echoed as best-chain, so ancestry still refuses it.
    genuine = {}
    if served["status"].get("confirmed"):
        genuine[block_hash] = (served["txid"], header_hex,
                               served["status"]["block_height"])
    spender_status = {}
    for entry in outspends or []:
        if not entry.get("spent"):
            continue
        spender_status[entry["txid"]] = entry["status"]
        status = entry["status"]
        if status.get("confirmed"):
            s_header, s_hash = block_header(
                entry["txid"], status["block_time"])
            if s_hash == status["block_hash"]:
                genuine[s_hash] = (entry["txid"], s_header,
                                   status["block_height"])

    def fetch(url):
        if down and any(host in url for host in
                        (down if isinstance(down, tuple)
                         else (down,))):
            raise OSError("timed out")
        if url.endswith("/blocks/tip/height"):
            return tip
        if "/block-height/" in url:
            height = int(url.rsplit("/", 1)[1])
            for known_hash, (_, _, known_height) in \
                    genuine.items():
                if height == known_height:
                    return known_hash
            return "d" * 64
        if url.endswith("/outspends"):
            return ([{"spent": False}, {"spent": False}]
                    if outspends is None else outspends)
        if url.endswith("/hex"):
            asked = url.rsplit("/", 2)[1]
            if asked == served["txid"]:
                return raw.hex()
            if asked in PREV_RAW:
                return PREV_RAW[asked]
            if asked in SPENDER_RAW:
                return SPENDER_RAW[asked]
            raise OSError(f"unknown tx {asked}")
        if url.endswith("/merkle-proof"):
            asked = url.rsplit("/", 2)[1]
            status = spender_status.get(asked, served["status"])
            return {"block_height": status["block_height"],
                    "merkle": [], "pos": 0}
        if url.endswith("/header"):
            asked = url.rsplit("/", 2)[1]
            if asked in genuine:
                return genuine[asked][1]
            return header_hex
        if mempool_on and mempool_on in url:
            return tx_payload(confirmed=False)
        return served
    return fetch



class TxStatusTest(unittest.TestCase):
    def test_corroborated_confirmed_unspent_funding_output_ready(self):
        view = chainview.tx_status(TXID, fetch=tx_fetch(),
                                   require_unspent_vout=0)
        self.assertTrue(view["ready"])
        self.assertTrue(view["corroborated"])
        self.assertEqual(view["confirmations"], 6)  # 105-100+1
        self.assertEqual(view["fee_sats"], 1_000)
        self.assertEqual(view["sources"],
                         {"blockstream.info": 6, "mempool.space": 6,
                          "rbitcoin.space": 6})
        # A mempool spend against the funding output is spent.
        spent = [{"spent": True, "txid": SPENDER_TXID, "vin": 0,
                  "status": {"confirmed": False}},
                 {"spent": False}]
        view = chainview.tx_status(
            TXID, fetch=tx_fetch(outspends=spent),
            require_unspent_vout=0)
        self.assertTrue(view["corroborated"])
        self.assertFalse(view["ready"])
        self.assertEqual(view["spenders_bound"], 1)
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "does not exist"):
            chainview.tx_status(TXID, fetch=tx_fetch(),
                                require_unspent_vout=2)

    def test_expected_output_binds_the_agreed_funding(self):
        # Output 0 of the fixture pays 5120<22*32>, 222,222 sats.
        agreed = (0, "5120" + "22" * 32, 222_222)
        view = chainview.tx_status(TXID, fetch=tx_fetch(),
                                   require_unspent_vout=0,
                                   expected_output=agreed)
        self.assertTrue(view["ready"])
        self.assertTrue(view["expected_output"]["matches"])
        # A different vault program, or 2*C shaved by one sat, is
        # corroborated but is not the agreed funding: never ready.
        for wrong in ((0, "5120" + "11" * 32, 222_222),
                      (0, "5120" + "22" * 32, 222_221),
                      (1, "5120" + "22" * 32, 222_222)):
            view = chainview.tx_status(TXID, fetch=tx_fetch(),
                                       require_unspent_vout=0,
                                       expected_output=wrong)
            self.assertTrue(view["corroborated"])
            self.assertFalse(view["expected_output"]["matches"])
            self.assertFalse(view["ready"])
        # Malformed expectations refuse before any endpoint is
        # asked; a vout that does not exist refuses too.
        for bad in ((0, "5120" + "22" * 32), (0, "512", 1),
                    (0, "5120" + "22" * 32, -1),
                    (0, "5120" + "22" * 32, True),
                    (-1, "5120" + "22" * 32, 1)):
            with self.assertRaises(chainview.ChainViewError):
                chainview.tx_status(TXID, fetch=tx_fetch(),
                                    expected_output=bad)
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "does not exist"):
            chainview.tx_status(TXID, fetch=tx_fetch(),
                                expected_output=(2, "5120" + "22" * 32,
                                                 222_222))

    def test_expected_outputs_bind_the_complete_set(self):
        # One bound output is not the agreed transaction: with only
        # output 0 bound, a second payout to a different program
        # read ready (reproduced 2026-12-14). The fixture pays
        # 222,222 to 5120<22*32> and 0 back to ADDR; the plural form
        # must name both, exactly, with no extra output.
        agreed = [(0, "5120" + "22" * 32, 222_222),
                  (1, chainview.script_pubkey_hex(ADDR), 0)]
        view = chainview.tx_status(TXID, fetch=tx_fetch(),
                                   expected_outputs=agreed)
        self.assertTrue(view["ready"])
        self.assertTrue(view["expected_outputs_exact"])
        self.assertEqual([e["matches"]
                          for e in view["expected_outputs"]],
                         [True, True])
        # Diverted second payout: corroborated, never ready --
        # including when only the first output is bound by name
        # and the set is therefore incomplete.
        diverted = tx_payload()
        diverted["vout"][1] = {"scriptpubkey": "5120" + "99" * 32,
                               "value": 0}
        for expectations in (agreed, agreed[:1]):
            view = chainview.tx_status(
                txid_of(diverted), fetch=tx_fetch(tx=diverted),
                expected_outputs=expectations)
            self.assertTrue(view["corroborated"])
            self.assertFalse(view["ready"])
        self.assertFalse(view["expected_outputs_exact"])
        # An unnamed extra output (fee shaved to pay it) is not
        # the agreed set either.
        extra = tx_payload(fee=999)
        extra["vout"].append({"scriptpubkey": "5120" + "99" * 32,
                              "value": 1})
        view = chainview.tx_status(
            txid_of(extra), fetch=tx_fetch(
                tx=extra,
                outspends=[{"spent": False}] * 3),
            expected_outputs=agreed)
        self.assertFalse(view["expected_outputs_exact"])
        self.assertFalse(view["ready"])
        # Malformed sets refuse before any endpoint is asked:
        # empty, duplicate vout, bad entry, and combining the
        # single and complete-set forms.
        for bad in ([], [agreed[0], agreed[0]],
                    [(0, "512", 1)], "0:5120:1"):
            with self.assertRaises(chainview.ChainViewError):
                chainview.tx_status(TXID, fetch=tx_fetch(),
                                    expected_outputs=bad)
        with self.assertRaises(chainview.ChainViewError):
            chainview.tx_status(TXID, fetch=tx_fetch(),
                                expected_output=agreed[0],
                                expected_outputs=agreed)

    def test_expected_inputs_bind_the_complete_set(self):
        # Exact outputs do not say the agreed coins were spent:
        # the fixture spends PREV:0 (223,222 sats from ADDR) and
        # pays both outputs exactly, yet the same payouts funded
        # by an unrelated UTXO -- or by that UTXO plus an extra
        # 100,000-sat input burned into the fee -- read ready
        # (both reproduced 2026-12-14).
        agreed_out = [(0, "5120" + "22" * 32, 222_222),
                      (1, chainview.script_pubkey_hex(ADDR), 0)]
        agreed_in = [(0, PREV_TXID, 0, KEY_SCRIPT_HEX, 223_222)]
        view = chainview.tx_status(TXID, fetch=tx_fetch(),
                                   expected_outputs=agreed_out,
                                   expected_inputs=agreed_in)
        self.assertTrue(view["ready"])
        self.assertTrue(view["expected_inputs_exact"])
        self.assertEqual([e["matches"]
                          for e in view["expected_inputs"]], [True])
        wrong = tx_payload()
        wrong["vin"][0]["txid"] = PREV2_TXID
        wrong["vin"][0]["vout"] = 0
        view = chainview.tx_status(txid_of(wrong),
                                   fetch=tx_fetch(tx=wrong),
                                   expected_outputs=agreed_out,
                                   expected_inputs=agreed_in)
        self.assertTrue(view["corroborated"])
        self.assertFalse(view["expected_inputs"][0]["matches"])
        self.assertFalse(view["ready"])
        extra = tx_payload(fee=101_000)
        extra["vin"].append(
            {"txid": PREV3_TXID, "vout": 0, "sequence": 0xFFFFFFFD,
             "is_coinbase": False,
             "prevout": {"scriptpubkey": KEY_SCRIPT_HEX,
                         "scriptpubkey_address": KEY_ADDR,
                         "value": 100_000}})
        view = chainview.tx_status(txid_of(extra),
                                   fetch=tx_fetch(tx=extra),
                                   expected_outputs=agreed_out,
                                   expected_inputs=agreed_in)
        self.assertFalse(view["expected_inputs_exact"])
        self.assertFalse(view["ready"])
        # A shaved prevout value or a different prevout script is
        # not the agreed input either.
        for bad_in in ([(0, PREV_TXID, 0,
                         chainview.script_pubkey_hex(ADDR),
                         223_221)],
                       [(0, PREV_TXID, 0, "5120" + "22" * 32,
                         223_222)]):
            view = chainview.tx_status(
                TXID, fetch=tx_fetch(), expected_inputs=bad_in)
            self.assertFalse(view["ready"])
        # Malformed sets refuse before any endpoint is asked:
        # empty, duplicate vin, duplicate outpoint, the tx itself
        # as prevout, bad txid/script/value shapes.
        for bad in ([], [agreed_in[0], agreed_in[0]],
                    [agreed_in[0],
                     (1, "a" * 64, 0,
                      chainview.script_pubkey_hex(ADDR), 1)],
                    [(0, TXID, 0,
                      chainview.script_pubkey_hex(ADDR), 1)],
                    [(0, "A" * 64, 0,
                      chainview.script_pubkey_hex(ADDR), 1)],
                    [(0, "a" * 64, 0, "512", 1)],
                    [(0, "a" * 64, 0,
                      chainview.script_pubkey_hex(ADDR), True)],
                    "0:a:0:5120:1"):
            with self.assertRaises(chainview.ChainViewError):
                chainview.tx_status(TXID, fetch=tx_fetch(),
                                    expected_inputs=bad)
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "does not exist"):
            chainview.tx_status(
                TXID, fetch=tx_fetch(),
                expected_inputs=[(1, "a" * 64, 0,
                                  chainview.script_pubkey_hex(ADDR),
                                  223_222)])

    def test_expected_header_binds_version_locktime_sequences(self):
        # Exact inputs/outputs do not say the agreed timing held:
        # a refund-shaped tx spending the funding outpoint and
        # paying both sides exactly, but locktime 0 with a final
        # sequence (which disables nLockTime) instead of the
        # maturity locktime + 0xfffffffe, read ready -- an early
        # unwind at par (reproduced 2026-12-14). The fixture is
        # version 2, locktime 0, sequence 0xfffffffd (RBF).
        agreed_out = [(0, "5120" + "22" * 32, 222_222),
                      (1, chainview.script_pubkey_hex(ADDR), 0)]
        agreed_in = [(0, PREV_TXID, 0, KEY_SCRIPT_HEX, 223_222)]
        early = tx_payload()
        early["vin"][0]["sequence"] = 0xFFFFFFFF
        view = chainview.tx_status(
            txid_of(early), fetch=tx_fetch(tx=early),
            expected_outputs=agreed_out, expected_inputs=agreed_in,
            expected_version=2, expected_locktime=1_700_691_200,
            expected_sequences=[0xFFFFFFFE])
        self.assertTrue(view["corroborated"])
        self.assertTrue(view["expected_version"]["matches"])
        self.assertFalse(view["expected_locktime"]["matches"])
        self.assertFalse(view["expected_sequences"][0]["matches"])
        self.assertFalse(view["expected_sequences_exact"])
        self.assertFalse(view["ready"])
        # The agreed header on the fixture itself reads ready;
        # each field alone blocks when it differs, and a partial
        # sequence list (here: none named for a second input)
        # is not the complete set.
        view = chainview.tx_status(
            TXID, fetch=tx_fetch(), expected_version=2,
            expected_locktime=0, expected_sequences=[0xFFFFFFFD])
        self.assertTrue(view["ready"])
        self.assertTrue(view["expected_sequences_exact"])
        for kwargs in ({"expected_version": 1},
                       {"expected_locktime": 1},
                       {"expected_sequences": [0xFFFFFFFF]}):
            view = chainview.tx_status(TXID, fetch=tx_fetch(),
                                       **kwargs)
            self.assertFalse(view["ready"], kwargs)
        two_in = tx_payload(fee=101_000)
        two_in["vin"].append(
            {"txid": PREV3_TXID, "vout": 0, "sequence": 0xFFFFFFFF,
             "is_coinbase": False,
             "prevout": {"scriptpubkey": KEY_SCRIPT_HEX,
                         "scriptpubkey_address": KEY_ADDR,
                         "value": 100_000}})
        view = chainview.tx_status(
            txid_of(two_in), fetch=tx_fetch(tx=two_in),
            expected_sequences=[0xFFFFFFFD])
        self.assertFalse(view["expected_sequences_exact"])
        self.assertFalse(view["ready"])
        # Malformed expectations refuse before any endpoint is
        # asked; a sequence for a vin that does not exist too.
        calls = []

        def fetch(url):
            calls.append(url)
            return tx_fetch()(url)

        for kwargs in ({"expected_version": 0},
                       {"expected_version": True},
                       {"expected_locktime": -1},
                       {"expected_locktime": 2**32},
                       {"expected_sequences": []},
                       {"expected_sequences": [True]},
                       {"expected_sequences": "0xfffffffe"},
                       {"expected_sequences": [2**32]}):
            with self.assertRaises(chainview.ChainViewError):
                chainview.tx_status(TXID, fetch=fetch, **kwargs)
        self.assertEqual(calls, [])
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "does not exist"):
            chainview.tx_status(
                TXID, fetch=tx_fetch(),
                expected_sequences=[0xFFFFFFFD, 0xFFFFFFFF])

    def test_lone_or_disagreeing_endpoint_never_ready(self):
        view = chainview.tx_status(TXID,
                                   fetch=tx_fetch(down=("mempool", "rbitcoin")))
        self.assertEqual(view["confirmations"], 6)
        self.assertFalse(view["ready"])
        # One endpoint still sees it in mempool: conservative view
        # is the unconfirmed one, disagreement named.
        view = chainview.tx_status(
            TXID, fetch=tx_fetch(mempool_on="mempool"))
        self.assertEqual(view["confirmations"], 0)
        self.assertFalse(view["status"]["confirmed"])
        self.assertFalse(view["ready"])
        self.assertTrue(any("disagree" in e
                            for e in view["endpoint_errors"]))

    def test_malformed_tx_payloads_fail_closed(self):
        bad_fee = tx_payload(fee=999)
        dup_vin = tx_payload()
        dup_vin["vin"] = dup_vin["vin"] * 2
        wrong_id = dict(tx_payload(), txid="f" * 64)
        for bad in (bad_fee, dup_vin, wrong_id,
                    dict(tx_payload(), fee=True),
                    dict(tx_payload(),
                         status={"confirmed": False,
                                 "block_height": 1})):
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_tx(bad, TXID)
        for bad in ([{"spent": False}],
                    [{"spent": False, "txid": "e" * 64},
                     {"spent": False}],
                    [{"spent": True, "txid": TXID, "vin": 0,
                      "status": {"confirmed": False}},
                     {"spent": False}]):
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_outspends(bad, TXID, 2)
        # An address label that is not its script's address is an
        # invented payee: change "back to sfd-user" whose script
        # pays another program refuses, as does an address hung
        # on an OP_RETURN script, which has no address form.
        lying = tx_payload()
        lying["vout"][1] = {"scriptpubkey": "0014" + "33" * 20,
                            "scriptpubkey_address": ADDR, "value": 0}
        op_return = tx_payload()
        op_return["vout"][1] = {"scriptpubkey": "6a04deadbeef",
                                "scriptpubkey_address": ADDR,
                                "value": 0}
        for bad in (lying, op_return):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "invented payee"):
                chainview.parse_tx(bad, TXID)
        # Derivation itself: the wallet address round-trips, and
        # the classic testnet P2PKH vector re-derives exactly.
        self.assertEqual(
            chainview.address_from_script(
                chainview.script_pubkey_hex(ADDR)), ADDR)
        self.assertEqual(
            chainview.address_from_script(
                "76a914243f1394f44554f4ce3fd68649c19adc483ce92488ac"),
            "mipcBbFg9gMiCh81Kj8tqqdgoZub1ZJRfn")
        self.assertIsNone(
            chainview.address_from_script("6a04deadbeef"))
        # A spender confirmed above the tip, or before the
        # transaction itself confirmed, is a chronology no chain
        # produces: neither endpoint may corroborate it.
        for height in (99, 106):
            spent = [{"spent": True, "txid": "e" * 64, "vin": 0,
                      "status": {"confirmed": True,
                                 "block_height": height,
                                 "block_hash": "f" * 64,
                                 "block_time": 1_700_000_000}},
                     {"spent": False}]
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.tx_status(
                    TXID, fetch=tx_fetch(outspends=spent))
    def test_contents_and_inclusion_must_be_proven_not_claimed(self):
        # Ancestry bound the block hash, but the transaction
        # itself was pure claim: an invented txid with exact
        # agreed inputs/outputs/header "confirmed" under a real
        # best-chain hash read ready (reproduced 2026-12-14).
        # The raw transaction must hash to the txid and match
        # the payload, and the merkle proof must fold into the
        # claimed block header.
        view = chainview.tx_status(TXID, fetch=tx_fetch(),
                                   require_unspent_vout=0)
        self.assertTrue(view["ready"])
        self.assertEqual(view["inclusion"]["pos"], 0)
        self.assertEqual(view["inclusion"]["merkle_root"], TXID)

        def wrap(**overrides):
            def fetch(url):
                for suffix, value in overrides.items():
                    if url.endswith(suffix):
                        return value
                return tx_fetch()(url)
            return fetch

        # Raw bytes of a different transaction, a payload field
        # the raw transaction does not carry, and truncated or
        # trailing raw bytes: no endpoint answers validly.
        other = tx_payload()
        other["vout"][0] = {"scriptpubkey": "5120" + "99" * 32,
                            "value": 222_222}
        lying_size = dict(tx_payload(), size=999)
        for fetch in (
                wrap(**{"/hex": serialize_tx(other)[0].hex()}),
                wrap(**{"/hex": serialize_tx(tx_payload())[0]
                        .hex()[:-2]}),
                wrap(**{"/hex": serialize_tx(tx_payload())[0]
                        .hex() + "00"}),
                lambda url: (lying_size
                             if url.rsplit("/", 1)[1] == TXID
                             else tx_fetch()(url))):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.tx_status(TXID, fetch=fetch)
        # A proof that folds elsewhere, a proof at another
        # height, and a header that is not the claimed block
        # (or carries another timestamp) refuse the same way.
        for fetch in (
                wrap(**{"/merkle-proof": {
                    "block_height": 100,
                    "merkle": ["e" * 64], "pos": 0}}),
                wrap(**{"/merkle-proof": {
                    "block_height": 101, "merkle": [], "pos": 0}}),
                wrap(**{"/merkle-proof": {
                    "block_height": 100, "merkle": [], "pos": 1}}),
                wrap(**{"/header": block_header(
                    TXID, block_time=1_700_000_600)[0]}),
                wrap(**{"/header": block_header("e" * 64)[0]})):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.tx_status(TXID, fetch=fetch)
        # One endpoint's proof fails: it does not answer, the
        # lone survivor reports but never reads ready.
        def one_bad(url):
            if ("mempool" in url or "rbitcoin" in url) \
                    and url.endswith("/merkle-proof"):
                return {"block_height": 100,
                        "merkle": ["e" * 64], "pos": 0}
            return tx_fetch()(url)

        view = chainview.tx_status(TXID, fetch=one_bad)
        self.assertFalse(view["corroborated"])
        self.assertFalse(view["ready"])
        # A two-transaction block folds through a real branch:
        # pos 1 with the sibling as branch.
        sibling = "ab" * 32
        root = _dsha(bytes.fromhex(sibling)[::-1]
                     + bytes.fromhex(TXID)[::-1])[::-1].hex()
        header = (2).to_bytes(4, "little") + b"\x00" * 32 \
            + bytes.fromhex(root)[::-1] \
            + (1_700_000_000).to_bytes(4, "little") \
            + bytes.fromhex("ffff001d") \
            + (0).to_bytes(4, "little")
        status = {"confirmed": True, "block_height": 100,
                  "block_hash": _dsha(header)[::-1].hex(),
                  "block_time": 1_700_000_000}
        inclusion = chainview.verify_inclusion(
            TXID, status,
            {"block_height": 100, "merkle": [sibling], "pos": 1},
            header.hex())
        self.assertEqual(inclusion["merkle_root"], root)

        # Tip below the block, and an uppercase txid, refuse.
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.tx_status(TXID, fetch=tx_fetch(tip=99))
        with self.assertRaises(chainview.ChainViewError):
            chainview.tx_status(TXID.upper(), fetch=tx_fetch())

    def test_prevouts_must_be_the_previous_transactions_outputs(self):
        # Contents/inclusion bound the transaction, but its
        # prevouts were pure claim: inflating the prevout by
        # 100,000 sats and the fee by the same amount
        # re-derived exactly and read ready (reproduced
        # 2026-12-14). The prevout must now be the named output
        # of the previous transaction's raw contents.
        view = chainview.tx_status(TXID, fetch=tx_fetch(),
                                   require_unspent_vout=0)
        self.assertTrue(view["ready"])
        self.assertEqual(view["prevouts_bound"], 1)
        inflated = tx_payload(fee=101_000)
        inflated["vin"][0]["prevout"]["value"] = 323_222
        shaved = tx_payload(fee=0)
        shaved["vin"][0]["prevout"]["value"] = 222_222
        wrong_script = tx_payload()
        wrong_script["vin"][0]["prevout"] = {
            "scriptpubkey": "5120" + "22" * 32, "value": 223_222}
        for bad in (inflated, shaved, wrong_script):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.tx_status(TXID, fetch=tx_fetch(tx=bad))
        # A prevout index the previous transaction does not
        # have, and prev raw bytes of a different transaction,
        # refuse the same way.
        missing = tx_payload()
        missing["vin"][0]["vout"] = 1
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.tx_status(txid_of(missing),
                                fetch=tx_fetch(tx=missing))

        def wrong_prev(url):
            if url.endswith(f"/tx/{PREV_TXID}/hex"):
                return PREV_RAW[PREV2_TXID]
            return tx_fetch()(url)

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "no Signet API"):
            chainview.tx_status(TXID, fetch=wrong_prev)
        # One endpoint inventing the prevout: it does not
        # answer, the lone survivor never reads ready.
        def one_bad(url):
            if ("mempool" in url or "rbitcoin" in url) \
                    and url.endswith(
                    f"/tx/{PREV_TXID}/hex"):
                raise OSError("timed out")
            return tx_fetch()(url)

        view = chainview.tx_status(TXID, fetch=one_bad)
        self.assertFalse(view["corroborated"])
        self.assertFalse(view["ready"])

    def test_spenders_must_spend_the_outpoint_they_are_claimed_on(self):
        # Prevouts were bound, but the spender claim was pure
        # claim in the other direction: an invented spender
        # txid against the funding output read corroborated on
        # both endpoints (reproduced 2026-12-14), so "spent by
        # this txid" could name a transaction that spends
        # nothing. The spender must now spend exactly this
        # outpoint in its own raw contents, and a confirmed
        # spender must prove inclusion in its claimed block.
        def outspends(spender_txid, vin=0, status=None):
            return [{"spent": True, "txid": spender_txid,
                     "vin": vin,
                     "status": status or {"confirmed": False}},
                    {"spent": False}]

        # Invented spender, a real transaction spending a
        # different outpoint, and a vin the genuine spender
        # does not have: no endpoint answers validly.
        for bad in (outspends("e" * 64),
                    outspends(WRONG_SPENDER_TXID),
                    outspends(SPENDER_TXID, vin=1)):
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "no Signet API"):
                chainview.tx_status(
                    TXID, fetch=tx_fetch(outspends=bad),
                    require_unspent_vout=0)
        # The genuine mempool spender corroborates as spent.
        view = chainview.tx_status(
            TXID, fetch=tx_fetch(outspends=outspends(SPENDER_TXID)),
            require_unspent_vout=0)
        self.assertTrue(view["corroborated"])
        self.assertFalse(view["ready"])
        self.assertEqual(view["spenders_bound"], 1)
        # Confirmed in its own genuine block at height 101:
        # contents, ancestry, and inclusion all bind.
        status = {"confirmed": True, "block_height": 101,
                  "block_hash": block_header(
                      SPENDER_TXID, 1_700_000_600)[1],
                  "block_time": 1_700_000_600}
        view = chainview.tx_status(
            TXID, fetch=tx_fetch(
                outspends=outspends(SPENDER_TXID, status=status)),
            require_unspent_vout=0)
        self.assertTrue(view["corroborated"])
        self.assertFalse(view["ready"])
        self.assertEqual(view["spenders_bound"], 1)
        # One endpoint unable to serve the spender's contents:
        # it does not answer, the lone survivor never reads
        # ready.
        def one_bad(url):
            if ("mempool" in url or "rbitcoin" in url) \
                    and url.endswith(
                    f"/tx/{SPENDER_TXID}/hex"):
                raise OSError("timed out")
            return tx_fetch(
                outspends=outspends(SPENDER_TXID))(url)

        view = chainview.tx_status(TXID, fetch=one_bad,
                                   require_unspent_vout=0)
        self.assertFalse(view["corroborated"])
        self.assertFalse(view["ready"])

    def test_confirmed_before_its_locktime_never_reads_ready(self):
        # Header binding pinned the agreed locktime, but nobody
        # judged the claimed block against it: a refund-shaped
        # transaction (locktime 200, sequence 0xfffffffe, exact
        # header expectations) "confirmed" at height 100 read
        # ready (reproduced 2026-12-14), a confirmation
        # consensus never produces -- IsFinalTx mines no
        # non-final transaction, and a height locktime is the
        # last invalid height. The transaction itself, a claimed
        # spender, and a listed UTXO's transaction must all be
        # final in their claimed block.
        def refund(locktime, sequence=0xFFFFFFFE, confirmed=True):
            tx = tx_payload(confirmed=confirmed, block_height=100)
            tx["locktime"] = locktime
            tx["vin"][0]["sequence"] = sequence
            return tx

        for locktime in (100, 200):
            tx = refund(locktime)
            with self.assertRaisesRegex(chainview.ChainViewError,
                                        "locktime"):
                chainview.tx_status(
                    txid_of(tx), fetch=tx_fetch(tx=tx, tip=105),
                    expected_locktime=locktime,
                    expected_sequences=[0xFFFFFFFE])
        # Timestamp locktime at the claimed block time: the
        # median time past sits below the header timestamp, so
        # it was not final there either.
        tx = refund(1_700_000_000)
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "locktime"):
            chainview.tx_status(txid_of(tx),
                                fetch=tx_fetch(tx=tx, tip=105))
        # One height past the locktime it is final and ready;
        # SEQUENCE_FINAL disables the locktime entirely; a
        # mempool refund is not judged, only not ready.
        tx = refund(99)
        view = chainview.tx_status(
            txid_of(tx), fetch=tx_fetch(tx=tx, tip=105),
            expected_locktime=99,
            expected_sequences=[0xFFFFFFFE])
        self.assertTrue(view["ready"])
        tx = refund(200, sequence=0xFFFFFFFF)
        view = chainview.tx_status(
            txid_of(tx), fetch=tx_fetch(tx=tx, tip=105))
        self.assertTrue(view["ready"])
        tx = refund(200, confirmed=False)
        view = chainview.tx_status(
            txid_of(tx), fetch=tx_fetch(tx=tx, tip=105))
        self.assertTrue(view["corroborated"])
        self.assertFalse(view["ready"])

        # A claimed spender confirmed before its own locktime
        # fails every endpoint the same way.
        spender = spender_payload(TXID, 0, locktime=200)
        spender["vin"][0]["sequence"] = 0xFFFFFFFE
        spender_txid = txid_of(spender)
        status = {"confirmed": True, "block_height": 101,
                  "block_hash": block_header(
                      spender_txid, 1_700_000_600)[1],
                  "block_time": 1_700_000_600}
        outspends = [{"spent": True, "txid": spender_txid,
                      "vin": 0, "status": status},
                     {"spent": False}]
        base_fetch = tx_fetch(outspends=outspends)

        def fetch(url):
            if url.endswith(f"/tx/{spender_txid}/hex"):
                return serialize_tx(spender)[0].hex()
            return base_fetch(url)

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "locktime"):
            chainview.tx_status(TXID, fetch=fetch,
                                require_unspent_vout=0)

        # And a listed UTXO whose transaction confirmed before
        # its locktime fails that endpoint; final in its block,
        # it reads ready with the finality count bound.
        need = chainview.FUNDING_NEED_SATS

        def utxo_view(locktime, sequence=0xFFFFFFFE):
            (entries,), serve = make_utxo_txs(
                [[(ADDR, need)]], height=335_000,
                locktime=locktime, sequence=sequence)
            claimed = entries[0]["status"]["block_hash"]

            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return 335_000
                if "/block-height/" in url:
                    return claimed
                if "/tx/" in url or "/block/" in url:
                    return serve(url)
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return chainview.address_utxos(ADDR, fetch=fetch)

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "locktime"):
            utxo_view(335_000)
        view = utxo_view(334_999)
        self.assertTrue(view["ready"])
        self.assertEqual(view["utxos_final_bound"], 1)
        view = utxo_view(335_100, sequence=0xFFFFFFFF)
        self.assertTrue(view["ready"])

    def test_raw_tx_consensus_validity_never_reads_ready(self):
        # Finality judged the claimed block, but the raw-only
        # paths never judged the transaction itself: a listed
        # UTXO's transaction spending one prevout twice, a
        # coinbase input beside an ordinary one, a coinbase
        # with an empty scriptSig, and outputs totalling more
        # than the whole supply all read ready at exactly the
        # funding need (reproduced 2026-12-14). Consensus
        # (CheckTransaction) rejects every one of those shapes,
        # so none of them created a coin a funding PSBT may
        # spend. The same refusal must meet a claimed spender.
        need = chainview.FUNDING_NEED_SATS
        script = bytes.fromhex(chainview.script_pubkey_hex(ADDR))
        prev = _dsha(b"sfd-validity-prevout")
        coinbase_in = (b"\x00" * 32, 0xFFFFFFFF, b"\x03\xa0\x1b\x05")

        def build(inputs, outputs):
            raw = (2).to_bytes(4, "little") + bytes([len(inputs)])
            for prev_hash, prev_vout, script_sig in inputs:
                raw += prev_hash \
                    + prev_vout.to_bytes(4, "little") \
                    + bytes([len(script_sig)]) + script_sig \
                    + (0xFFFFFFFF).to_bytes(4, "little")
            raw += bytes([len(outputs)])
            for value, out_script in outputs:
                raw += value.to_bytes(8, "little") \
                    + bytes([len(out_script)]) + out_script
            return raw + (0).to_bytes(4, "little")

        def utxo_view(raw, tip=335_099, output_count=1,
                      prev_txs=()):
            txid = _dsha(raw)[::-1].hex()
            height, block_time = 335_000, 1_766_000_000
            header = (2).to_bytes(4, "little") + b"\x00" * 32 \
                + bytes.fromhex(txid)[::-1] \
                + block_time.to_bytes(4, "little") \
                + (0x1D00FFFF).to_bytes(4, "little") \
                + (0).to_bytes(4, "little")
            block_hash = _dsha(header)[::-1].hex()
            entries = [{"txid": txid, "vout": 0,
                        "status": {"confirmed": True,
                                   "block_height": height,
                                   "block_hash": block_hash,
                                   "block_time": block_time},
                        "value": need}]
            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return tip
                if "/block-height/" in url:
                    return block_hash
                if url.endswith(f"/tx/{txid}/hex"):
                    return raw.hex()
                for prev_txid, prev_hex in prev_txs:
                    if url.endswith(f"/tx/{prev_txid}/hex"):
                        return prev_hex
                if url.endswith(f"/tx/{txid}/outspends"):
                    return [{"spent": False}] * output_count
                if url.endswith(f"/tx/{txid}/merkle-proof"):
                    return {"block_height": height, "merkle": [],
                            "pos": 0}
                if url.endswith(f"/block/{block_hash}/header"):
                    return header.hex()
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return chainview.address_utxos(ADDR, fetch=fetch)

        def refuses(raw, pattern):
            txid = _dsha(raw)[::-1].hex()
            with self.assertRaisesRegex(
                    chainview.ChainViewError, pattern):
                chainview.parse_raw_tx(raw.hex(), txid)

        invalid = [
            (build([(prev, 0, b""), (prev, 0, b"")],
                   [(need, script)]), "duplicate inputs", 1),
            (build([coinbase_in, (prev, 0, b"")],
                   [(need, script)]), "null prevout", 1),
            (build([(b"\x00" * 32, 0xFFFFFFFF, b"")],
                   [(need, script)]), "scriptSig", 1),
            (build([(b"\x00" * 32, 0xFFFFFFFF, b"\x64" * 101)],
                   [(need, script)]), "scriptSig", 1),
            (build([(prev, 0, b"")],
                   [(need, script),
                    (chainview.MAX_MONEY_SATS, script)]),
             "above the whole supply", 2),
        ]
        for raw, pattern, output_count in invalid:
            refuses(raw, pattern)
            # And through the funding gate itself, not only the
            # parser: both endpoints serving it can only block.
            with self.assertRaisesRegex(
                    chainview.ChainViewError, pattern):
                utxo_view(raw, output_count=output_count)

        # Boundaries consensus accepts stay accepted: a mature
        # coinbase committing its height (BIP 34) with the
        # height push alone and padded to a 100-byte scriptSig,
        # two distinct inputs, and outputs totalling exactly
        # MAX_MONEY (parser level -- no wallet holds that). The
        # 2-byte scriptSig floor is a parser boundary: at this
        # height no 2-byte scriptSig commits the height.
        height_push = b"\x03\x98\x1c\x05"  # 335,000
        for script_sig in (height_push,
                           height_push + b"\x64" * 96):
            raw = build([(b"\x00" * 32, 0xFFFFFFFF, script_sig)],
                        [(need, script)])
            self.assertTrue(utxo_view(raw)["ready"])
        raw = build([(b"\x00" * 32, 0xFFFFFFFF, b"\x01\x64")],
                    [(need, script)])
        chainview.parse_raw_tx(raw.hex(), _dsha(raw)[::-1].hex())
        # Two distinct inputs of one real previous transaction,
        # together covering the output (value conservation).
        # The prevouts are P2PKH, so the legacy serialization
        # with signature/public-key pushes is a shape
        # consensus accepts (a P2WPKH prevout would demand a
        # two-item witness).
        p2pkh = bytes.fromhex("76a914" + "33" * 20 + "88ac")
        prev_raw = build(
            [(b"\x00" * 32, 0xFFFFFFFF, b"\x01\x64")],
            [(need, p2pkh), (need, p2pkh)])
        prev_txid = _dsha(prev_raw)[::-1].hex()
        prev_hash = bytes.fromhex(prev_txid)[::-1]
        raw = build([(prev_hash, 0, b"\x01\x01\x01\x01"),
                     (prev_hash, 1, b"\x01\x01\x01\x01")],
                    [(need, script)])
        self.assertTrue(utxo_view(
            raw, prev_txs=[(prev_txid, prev_raw.hex())])["ready"])
        raw = build([(prev, 0, b"")],
                    [(chainview.MAX_MONEY_SATS, script)])
        parsed = chainview.parse_raw_tx(
            raw.hex(), _dsha(raw)[::-1].hex())
        self.assertEqual(parsed["outputs"][0]["value_sats"],
                         chainview.MAX_MONEY_SATS)

        # A claimed spender with duplicate inputs is the same
        # impossible transaction in the other direction.
        spender_raw = build(
            [(bytes.fromhex(TXID)[::-1], 0, b""),
             (bytes.fromhex(TXID)[::-1], 0, b"")],
            [(221_222, script)])
        spender_txid = _dsha(spender_raw)[::-1].hex()
        outspends = [{"spent": True, "txid": spender_txid,
                      "vin": 0, "status": {"confirmed": False}},
                     {"spent": False}]
        base_fetch = tx_fetch(outspends=outspends)

        def fetch(url):
            if url.endswith(f"/tx/{spender_txid}/hex"):
                return spender_raw.hex()
            return base_fetch(url)

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "duplicate inputs"):
            chainview.tx_status(TXID, fetch=fetch,
                                require_unspent_vout=0)

    def test_noncanonical_and_oversize_raw_tx_never_reads_ready(self):
        # Validity judged the transaction's contents, but not
        # its serialization or its size: counts written in a
        # wider CompactSize form than they need, a stripped
        # transaction over a quarter of the block weight, and
        # a segwit transaction heavier than a whole block all
        # parsed (reproduced 2026-12-14). ReadCompactSize
        # rejects the first at deserialization,
        # CheckTransaction the second (bad-txns-oversize), and
        # no block contains the third -- none created a coin
        # a funding PSBT may spend.
        need = chainview.FUNDING_NEED_SATS
        script = bytes.fromhex(chainview.script_pubkey_hex(ADDR))
        prev = _dsha(b"sfd-serialization-prevout")
        vin = prev + (0).to_bytes(4, "little") + b"\x00" \
            + (0xFFFFFFFF).to_bytes(4, "little")
        vout = need.to_bytes(8, "little") \
            + bytes([len(script)]) + script
        version = (2).to_bytes(4, "little")
        locktime = (0).to_bytes(4, "little")

        def refuses(raw, pattern, txid=None):
            txid = txid or _dsha(raw)[::-1].hex()
            with self.assertRaisesRegex(
                    chainview.ChainViewError, pattern):
                chainview.parse_raw_tx(raw.hex(), txid)

        # Non-canonical CompactSize at every width and place:
        # input count, output count, script length, witness
        # stack count and item length.
        refuses(version + b"\xfd\x01\x00" + vin + b"\x01"
                + vout + locktime, "non-canonical CompactSize")
        refuses(version + b"\x01" + vin + b"\xfe\x01\x00\x00\x00"
                + vout + locktime, "non-canonical CompactSize")
        refuses(version + b"\x01" + vin + b"\x01"
                + need.to_bytes(8, "little")
                + b"\xff" + len(script).to_bytes(8, "little")
                + script + locktime, "non-canonical CompactSize")
        stripped = version + b"\x01" + vin + b"\x01" + vout \
            + locktime
        for witness in (b"\xfd\x01\x00\x01\x00",
                        b"\x01\xfe\x01\x00\x00\x00\x00"):
            raw = stripped[:4] + b"\x00\x01" + stripped[4:-4] \
                + witness + locktime
            refuses(raw, "non-canonical CompactSize",
                    txid=_dsha(stripped)[::-1].hex())

        # Oversize stripped transaction: sixty 20,000-byte
        # output scripts put it over 1,000,000 stripped bytes.
        big_script = b"\x51" * 20_000
        outputs = b"".join(
            (1000).to_bytes(8, "little") + b"\xfd"
            + len(big_script).to_bytes(2, "little") + big_script
            for _ in range(60))
        refuses(version + b"\x01" + vin + bytes([60]) + outputs
                + locktime, "bad-txns-oversize")

        # Heavier than a whole block through the witness: a
        # stripped transaction under the cap carrying a
        # 3,999,900-byte witness item weighs over
        # MAX_BLOCK_WEIGHT.
        fat_raw = stripped[:4] + b"\x00\x01" + stripped[4:-4] \
            + b"\x01\xfe" + (3_999_900).to_bytes(4, "little") \
            + b"\x00" * 3_999_900 + locktime
        refuses(fat_raw, "bad-txns-oversize",
                txid=_dsha(stripped)[::-1].hex())

        # Boundaries consensus accepts stay accepted (parser
        # level): canonical fd/fe forms at their floors, and
        # a stripped transaction of exactly 1,000,000 bytes
        # weighing exactly MAX_BLOCK_WEIGHT.
        raw = version + b"\x01" + vin + b"\x01" \
            + need.to_bytes(8, "little") + b"\xfd" \
            + (253).to_bytes(2, "little") + b"\x51" * 253 \
            + locktime
        parsed = chainview.parse_raw_tx(
            raw.hex(), _dsha(raw)[::-1].hex())
        self.assertEqual(len(parsed["outputs"][0]["scriptpubkey"]),
                         2 * 253)
        # Pad the outputs so the stripped size is exactly
        # 1,000,000 (a scriptSig that long would now refuse
        # on the script-size cap, and an output script over
        # 20,000 bytes on the parser cap): fifty-one outputs
        # whose script lengths are solved to land exact.
        def output(script_len):
            return (1000).to_bytes(8, "little") + b"\xfd" \
                + script_len.to_bytes(2, "little") \
                + b"\x51" * script_len
        fixed = version + b"\x01" + vin + bytes([51]) + locktime
        each = (1_000_000 - len(fixed)) // 51
        last = 1_000_000 - len(fixed) - 50 * each - 11
        self.assertTrue(0 < last <= 20_000)
        raw = version + b"\x01" + vin + bytes([51]) \
            + b"".join(output(each - 11) for _ in range(50)) \
            + output(last) + locktime
        self.assertEqual(len(raw), 1_000_000)
        parsed = chainview.parse_raw_tx(
            raw.hex(), _dsha(raw)[::-1].hex())
        self.assertEqual(parsed["size"], 1_000_000)
        self.assertEqual(parsed["weight"],
                         chainview.MAX_BLOCK_WEIGHT)

    def test_coinbase_must_commit_its_claimed_height(self):
        # Validity judged the transaction, but not which block
        # a coinbase belongs to: since BIP 34 (enforced on
        # Signet from the block after genesis) the coinbase
        # scriptSig opens with the minimally encoded push of
        # its own height, yet a coinbase committing 335,000
        # claimed confirmed at 335,200 -- mature, contents and
        # inclusion bound -- read ready at exactly the funding
        # need (reproduced 2026-12-14), although no block at
        # 335,200 contains it (bad-cb-height). The same refusal
        # meets the transaction itself; heights 1..16 commit
        # as OP_1..OP_16, a length-prefixed push there refuses,
        # and the genesis block is exempt.
        need = chainview.FUNDING_NEED_SATS

        def utxo_fetch(entries, serve, tip, claimed_height=None):
            claimed = entries[0]["status"]["block_hash"]

            def wrapped(url):
                if url.endswith("/merkle-proof") \
                        and claimed_height is not None:
                    proof = dict(serve(url))
                    proof["block_height"] = claimed_height
                    return proof
                return serve(url)

            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return tip
                if "/block-height/" in url:
                    return claimed
                if "/tx/" in url or "/block/" in url:
                    return wrapped(url)
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return fetch

        (entries,), serve = make_utxo_txs(
            [[(ADDR, need)]], height=335_000, coinbase=True)
        view = chainview.address_utxos(
            ADDR, fetch=utxo_fetch(entries, serve, 335_099))
        self.assertTrue(view["ready"])
        moved = [dict(entries[0], status=dict(
            entries[0]["status"], block_height=335_200))]
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "bad-cb-height"):
            chainview.address_utxos(
                ADDR, fetch=utxo_fetch(moved, serve, 335_299,
                                       claimed_height=335_200))

        # Heights 1..16: OP_5 commits height 5 and reads ready
        # once mature; claimed at 6 it refuses.
        (low,), low_serve = make_utxo_txs(
            [[(ADDR, need)]], height=5, coinbase=True)
        view = chainview.address_utxos(
            ADDR, fetch=utxo_fetch(low, low_serve, 104))
        self.assertTrue(view["ready"])
        moved = [dict(low[0], status=dict(
            low[0]["status"], block_height=6))]
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "bad-cb-height"):
            chainview.address_utxos(
                ADDR, fetch=utxo_fetch(moved, low_serve, 105,
                                       claimed_height=6))

        # Genesis is exempt: BIP 34 never applies to height 0.
        (genesis,), genesis_serve = make_utxo_txs(
            [[(ADDR, need)]], height=0, coinbase=True)
        view = chainview.address_utxos(
            ADDR, fetch=utxo_fetch(genesis, genesis_serve, 99))
        self.assertTrue(view["ready"])

        # The transaction itself: the fixture coinbase commits
        # height 100, so confirmed at 100 it reads ready and
        # claimed at 101 it refuses on both endpoints.
        def coinbase_payload(height):
            return {"txid": None, "version": 2, "locktime": 0,
                    "size": 0, "weight": 0, "fee": 0,
                    "vin": [{"is_coinbase": True,
                             "sequence": 0xFFFFFFFF}],
                    "vout": [{"scriptpubkey":
                              chainview.script_pubkey_hex(ADDR),
                              "scriptpubkey_address": ADDR,
                              "value": need}],
                    "status": {"confirmed": True,
                               "block_height": height,
                               "block_hash": "0" * 64,
                               "block_time": 1_700_000_000}}

        served = coinbase_payload(100)
        raw, stripped = serialize_tx(served)
        txid = _dsha(stripped)[::-1].hex()
        view = chainview.tx_status(
            txid, fetch=tx_fetch(tx=served, outspends=[
                {"spent": False}]))
        self.assertTrue(view["ready"])
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "bad-cb-height"):
            chainview.tx_status(
                txid, fetch=tx_fetch(tx=coinbase_payload(101),
                                     outspends=[{"spent": False}]))

    def test_value_conservation_never_reads_ready(self):
        # Contents, inclusion, unspent, maturity, finality, and
        # coinbase height bound the coin, but the raw-only paths
        # never asked what the transaction spent: a listed
        # UTXO's transaction paying exactly the funding need
        # from an invented prevout -- value never fetched --
        # read ready (reproduced 2026-12-14), and a claimed
        # spender paying out more than the funding output is
        # worth read corroborated. Consensus creates no money
        # inside a transaction (bad-txns-in-belowout, and
        # bad-txns-inputvalues-outofrange above MAX_MONEY), and
        # every input names an output that exists.
        need = chainview.FUNDING_NEED_SATS

        def utxo_view(**kwargs):
            (entries,), serve = make_utxo_txs(
                [[(ADDR, need)]], **kwargs)
            claimed = entries[0]["status"]["block_hash"]

            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return 335_100
                if "/block-height/" in url:
                    return claimed
                if "/tx/" in url or "/block/" in url:
                    return serve(url)
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return chainview.address_utxos(ADDR, fetch=fetch)

        # One sat short of covering its own output, and an
        # input naming an output the previous transaction
        # does not have, both fail every endpoint.
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "bad-txns-in-belowout"):
            utxo_view(prev_value=need - 1)
        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "does not exist"):
            utxo_view(prev_vout=1)
        # Exactly covering (zero fee) reads ready, counted.
        view = utxo_view(prev_value=need)
        self.assertTrue(view["ready"])
        self.assertEqual(view["utxos_value_bound"], 1)

        # Input total above the whole supply: two previous
        # transactions each paying MAX_MONEY, spent together.
        script = bytes.fromhex(chainview.script_pubkey_hex(ADDR))

        def build(inputs, outputs):
            raw = (2).to_bytes(4, "little") + bytes([len(inputs)])
            for prev_hash, prev_vout, script_sig in inputs:
                raw += prev_hash \
                    + prev_vout.to_bytes(4, "little") \
                    + bytes([len(script_sig)]) + script_sig \
                    + (0xFFFFFFFF).to_bytes(4, "little")
            raw += bytes([len(outputs)])
            for value, out_script in outputs:
                raw += value.to_bytes(8, "little") \
                    + bytes([len(out_script)]) + out_script
            return raw + (0).to_bytes(4, "little")

        # P2PKH prevouts: the legacy spend below is a shape
        # consensus accepts, so value is what refuses it.
        p2pkh = bytes.fromhex("76a914" + "33" * 20 + "88ac")
        prevs = []
        for pad in (b"\x01\x64", b"\x02\x64\x00"):
            prev_raw = build(
                [(b"\x00" * 32, 0xFFFFFFFF, pad)],
                [(chainview.MAX_MONEY_SATS, p2pkh)])
            prevs.append((_dsha(prev_raw)[::-1].hex(), prev_raw))
        raw = build(
            [(bytes.fromhex(t)[::-1], 0, b"\x01\x01\x01\x01")
             for t, _ in prevs],
            [(need, script)])
        txid = _dsha(raw)[::-1].hex()
        height, block_time = 335_000, 1_766_000_000
        header = (2).to_bytes(4, "little") + b"\x00" * 32 \
            + bytes.fromhex(txid)[::-1] \
            + block_time.to_bytes(4, "little") \
            + (0x1D00FFFF).to_bytes(4, "little") \
            + (0).to_bytes(4, "little")
        block_hash = _dsha(header)[::-1].hex()
        entries = [{"txid": txid, "vout": 0,
                    "status": {"confirmed": True,
                               "block_height": height,
                               "block_hash": block_hash,
                               "block_time": block_time},
                    "value": need}]

        def fetch(url):
            if url.endswith("/blocks/tip/height"):
                return 335_100
            if "/block-height/" in url:
                return block_hash
            if url.endswith(f"/tx/{txid}/hex"):
                return raw.hex()
            for prev_txid, prev_raw in prevs:
                if url.endswith(f"/tx/{prev_txid}/hex"):
                    return prev_raw.hex()
            if url.endswith(f"/tx/{txid}/outspends"):
                return [{"spent": False}]
            if url.endswith(f"/tx/{txid}/merkle-proof"):
                return {"block_height": height, "merkle": [],
                        "pos": 0}
            if url.endswith(f"/block/{block_hash}/header"):
                return header.hex()
            if url.endswith("/utxo"):
                return entries
            return payload(chain=(need, 0, 1))

        with self.assertRaisesRegex(
                chainview.ChainViewError,
                "bad-txns-inputvalues-outofrange"):
            chainview.address_utxos(ADDR, fetch=fetch)

        # The spender direction: paying 300,000 sats out of
        # the 222,222-sat funding output refuses; paying
        # exactly its value (zero fee) corroborates.
        for value, ready in ((300_000, None), (222_222, True)):
            spender = spender_payload(TXID, 0)
            spender["vout"][0]["value"] = value
            spender_txid = txid_of(spender)
            outspends = [{"spent": True, "txid": spender_txid,
                          "vin": 0, "status": {"confirmed": False}},
                         {"spent": False}]
            base_fetch = tx_fetch(outspends=outspends)

            def spender_fetch(url, spender=spender,
                              spender_txid=spender_txid,
                              base_fetch=base_fetch):
                if url.endswith(f"/tx/{spender_txid}/hex"):
                    return serialize_tx(spender)[0].hex()
                return base_fetch(url)

            if ready is None:
                with self.assertRaisesRegex(
                        chainview.ChainViewError,
                        "bad-txns-in-belowout"):
                    chainview.tx_status(
                        TXID, fetch=spender_fetch,
                        require_unspent_vout=0)
            else:
                view = chainview.tx_status(
                    TXID, fetch=spender_fetch,
                    require_unspent_vout=0)
                self.assertTrue(view["corroborated"])
                self.assertEqual(view["spenders_bound"], 1)
                self.assertFalse(view["ready"])  # output spent

    def test_spend_shape_must_match_the_prevout_script(self):
        # Value conservation bound what a transaction spends,
        # but not how: a listed UTXO's transaction spending a
        # P2WPKH prevout in legacy serialization with no
        # witness, and the transaction itself spending one
        # under a one-item witness, both read ready
        # (reproduced 2026-12-14). BIP 141/341 bind the shape:
        # native witness program = empty scriptSig + its
        # version's witness, P2SH-wrapped witness program =
        # single-push scriptSig + the same witness, every
        # other prevout = empty witness field, coinbase
        # witness = the single 32-byte reserved value. Shape
        # alone still did not bind the contents: a public key
        # whose HASH160 is not the P2WPKH program, a
        # witnessScript whose SHA256 is not the P2WSH program,
        # and a redeemScript whose HASH160 is not the P2SH
        # script hash (or a non-push-only P2SH scriptSig) all
        # read ready too (reproduced 2026-12-14); BIP 16/141
        # bind those contents by exactly those hashes. Hash
        # binding still did not judge the consensus size
        # caps: a 600-byte redeemScript hashing exactly to
        # the script hash, a scriptSig pushing 600 bytes, and
        # a Taproot initial stack item of 600 bytes all read
        # ready too (reproduced 2026-12-14), although no
        # stack element exceeds 520 bytes
        # (SCRIPT_ERR_PUSH_SIZE) and no script exceeds
        # 10,000 (SCRIPT_ERR_SCRIPT_SIZE). Size binding
        # still judged only the containers, not the scripts
        # consensus executes: a prevout scriptPubKey pushing
        # 600 bytes (or carrying a truncated push, or 202
        # non-push operations), a scriptSig of 202 OP_NOPs,
        # a witnessScript pushing 600 bytes, and a tapscript
        # pushing 600 bytes all read ready too (reproduced
        # 2026-12-14), although EvalScript refuses a push
        # over 520 and a truncated push in every script it
        # runs, executed branch or not, and caps a
        # legacy/SegWit-v0 script at 201 non-push operations
        # (SCRIPT_ERR_OP_COUNT; tapscript exempt, OP_SUCCESSx
        # succeeding before all of it). Executed-script
        # binding still did not count the stack: a scriptSig
        # of 1,001 OP_0 pushes, a P2SH scriptSig of 1,001
        # pushes, a tapscript initial stack of 1,001 items,
        # and a P2WSH spend whose 1,000 initial items sit
        # under a push-only witnessScript all read ready too
        # (reproduced 2026-12-14), although the stack caps
        # at 1,000 elements (SCRIPT_ERR_STACK_SIZE; BIP 342
        # extending the cap to the tapscript initial stack).
        # Stack-size binding still did not judge the final
        # stack: an OP_0 scriptPubKey, an empty witnessScript
        # over two items, a tapscript OP_1 over one item, and
        # an all-zero witness program all read ready too
        # (reproduced 2026-12-14), although every spend ends
        # on a true top item (SCRIPT_ERR_EVAL_FALSE),
        # SegWit-v0/tapscript execution leaves exactly one
        # true item (SCRIPT_ERR_CLEANSTACK), and BIP 141
        # fails a witness program whose CastToBool value is
        # zero.
        need = chainview.FUNDING_NEED_SATS
        wallet = bytes.fromhex(chainview.script_pubkey_hex(ADDR))
        p2wpkh = bytes.fromhex(KEY_SCRIPT_HEX)
        p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(b"\x51").hexdigest())
        p2sh_wrong = bytes.fromhex("a914" + "55" * 20 + "87")
        p2pkh = bytes.fromhex("76a914" + "33" * 20 + "88ac")
        v0_short = bytes.fromhex("0010" + "66" * 16)
        sig_item = b"\x11" * 64
        key_item = b"\x02" + b"\x22" * 32

        def build(prev_script, script_sig=b"", witness=None,
                  value_in=None):
            value_in = need + 1_000 if value_in is None \
                else value_in
            prev_raw = (2).to_bytes(4, "little") + b"\x01" \
                + b"\x00" * 32 + b"\xff\xff\xff\xff" \
                + b"\x03\x01\x64\x00" \
                + (0xFFFFFFFF).to_bytes(4, "little") + b"\x01" \
                + value_in.to_bytes(8, "little") \
                + _varint(len(prev_script)) + prev_script \
                + (0).to_bytes(4, "little")
            prev_txid = _dsha(prev_raw)[::-1].hex()
            stripped = (2).to_bytes(4, "little") + b"\x01" \
                + bytes.fromhex(prev_txid)[::-1] \
                + (0).to_bytes(4, "little") \
                + _varint(len(script_sig)) + script_sig \
                + (0xFFFFFFFF).to_bytes(4, "little") + b"\x01" \
                + need.to_bytes(8, "little") \
                + bytes([len(wallet)]) + wallet \
                + (0).to_bytes(4, "little")
            if witness is None:
                raw = stripped
            else:
                field = _varint(len(witness)) + b"".join(
                    _varint(len(item)) + item for item in witness)
                raw = stripped[:4] + b"\x00\x01" + stripped[4:-4] \
                    + field + stripped[-4:]
            return raw, _dsha(stripped)[::-1].hex(), \
                prev_txid, prev_raw

        def utxo_view(raw, txid, prev_txid, prev_raw):
            height, block_time = 335_000, 1_766_000_000
            header = (2).to_bytes(4, "little") + b"\x00" * 32 \
                + bytes.fromhex(txid)[::-1] \
                + block_time.to_bytes(4, "little") \
                + (0x1D00FFFF).to_bytes(4, "little") \
                + (0).to_bytes(4, "little")
            block_hash = _dsha(header)[::-1].hex()
            entries = [{"txid": txid, "vout": 0,
                        "status": {"confirmed": True,
                                   "block_height": height,
                                   "block_hash": block_hash,
                                   "block_time": block_time},
                        "value": need}]

            def fetch(url):
                if url.endswith("/blocks/tip/height"):
                    return 335_100
                if "/block-height/" in url:
                    return block_hash
                if url.endswith(f"/tx/{txid}/hex"):
                    return raw.hex()
                if url.endswith(f"/tx/{prev_txid}/hex"):
                    return prev_raw.hex()
                if url.endswith(f"/tx/{txid}/outspends"):
                    return [{"spent": False}]
                if url.endswith(f"/tx/{txid}/merkle-proof"):
                    return {"block_height": height, "merkle": [],
                            "pos": 0}
                if url.endswith(f"/block/{block_hash}/header"):
                    return header.hex()
                if url.endswith("/utxo"):
                    return entries
                return payload(chain=(need, 0, 1))
            return chainview.address_utxos(ADDR, fetch=fetch)

        def refuses(prev_script, pattern, **kwargs):
            with self.assertRaisesRegex(
                    chainview.ChainViewError, pattern):
                utxo_view(*build(prev_script, **kwargs))

        # P2WPKH: no witness, one item, oversize item, and a
        # non-empty scriptSig all refuse; exactly two items
        # read ready, counted.
        refuses(p2wpkh, "exactly two items")
        refuses(p2wpkh, "exactly two items", witness=[sig_item])
        refuses(p2wpkh, "exactly two items",
                witness=[b"\x11" * 521, key_item])
        refuses(p2wpkh, "exactly empty", script_sig=b"\x01\x00",
                witness=[sig_item, key_item])
        refuses(p2wpkh, "HASH160 is not the witness program",
                witness=[sig_item, b"\x03" + b"\x22" * 32])
        view = utxo_view(*build(p2wpkh,
                                witness=[sig_item, key_item]))
        self.assertTrue(view["ready"])
        self.assertEqual(view["utxos_spend_shape_bound"], 1)

        # P2WSH: witnessScript last, stack items bounded.
        refuses(p2wsh, "no witness", witness=[])
        refuses(p2wsh, "P2WSH",
                witness=[b"\x11" * 521, b"\x51"])
        refuses(p2wsh, "SHA256 is not the witness program",
                witness=[sig_item, b"\x52"])
        view = utxo_view(*build(p2wsh, witness=[b"\x51"]))
        self.assertTrue(view["ready"])

        # Version-0 program of another length fails outright.
        refuses(v0_short, "version-0",
                witness=[sig_item, key_item])

        # Legacy prevout: any witness refuses, none reads ready.
        refuses(p2pkh, "empty witness field", witness=[sig_item])
        view = utxo_view(*build(p2pkh, script_sig=b"\x01\x00"))
        self.assertTrue(view["ready"])

        # Nested P2SH-P2WPKH: single push of the redeem
        # witness program plus the two-item witness, the
        # redeemScript HASH160-bound to the script hash and
        # the key HASH160-bound to the redeem program.
        redeem = bytes.fromhex(KEY_SCRIPT_HEX)
        push = bytes([len(redeem)]) + redeem
        p2sh = bytes.fromhex(
            "a914" + _hash160(redeem).hex() + "87")
        refuses(p2sh, "exactly two items", script_sig=push,
                witness=[sig_item])
        refuses(p2sh_wrong, "HASH160 is not the script hash",
                script_sig=push, witness=[sig_item, key_item])
        refuses(p2sh, "exactly one push",
                script_sig=b"\x01\x00" + push,
                witness=[sig_item, key_item])
        refuses(p2sh, "HASH160 is not the witness program",
                script_sig=push,
                witness=[sig_item, b"\x03" + b"\x22" * 32])
        view = utxo_view(*build(p2sh, script_sig=push,
                                witness=[sig_item, key_item]))
        self.assertTrue(view["ready"])

        # Ordinary P2SH: push-only scriptSig ending in the
        # redeemScript the script hash commits to, empty
        # witness; a non-push-only or empty scriptSig and a
        # redeemScript hashing elsewhere all refuse.
        ordinary_redeem = b"\x51\x52\x53"
        ordinary_p2sh = bytes.fromhex(
            "a914" + _hash160(ordinary_redeem).hex() + "87")
        ordinary_sig = b"\x01\x00" + bytes(
            [len(ordinary_redeem)]) + ordinary_redeem
        view = utxo_view(*build(ordinary_p2sh,
                                script_sig=ordinary_sig))
        self.assertTrue(view["ready"])
        refuses(ordinary_p2sh, "not push-only",
                script_sig=b"\x51\x52")
        refuses(ordinary_p2sh, "not push-only")
        refuses(p2sh_wrong, "HASH160 is not the script hash",
                script_sig=ordinary_sig)
        refuses(ordinary_p2sh, "empty witness field",
                script_sig=ordinary_sig, witness=[sig_item])

        # Size caps: a redeemScript is pushed as one stack
        # element, so 600 bytes refuse however exact the
        # hash, 520 read ready; another oversize P2SH push
        # refuses the same way.
        def pushdata(data):
            return b"\x4d" + len(data).to_bytes(2, "little") \
                + data
        big_redeem = b"\x51" * 600
        big_p2sh = bytes.fromhex(
            "a914" + _hash160(big_redeem).hex() + "87")
        refuses(big_p2sh, "redeemScript itself",
                script_sig=pushdata(big_redeem))
        max_redeem = b"\x51" * 520
        max_p2sh = bytes.fromhex(
            "a914" + _hash160(max_redeem).hex() + "87")
        view = utxo_view(*build(
            max_p2sh, script_sig=pushdata(max_redeem)))
        self.assertTrue(view["ready"])
        refuses(ordinary_p2sh, "pushing 600 bytes",
                script_sig=pushdata(b"\x11" * 600)
                + ordinary_sig)

        # Legacy scriptSig pushes cap at 520 too, a truncated
        # push refuses, and the scriptSig itself caps at
        # 10,000 bytes (exactly 10,000 reads ready -- in 22
        # pushes, since 10,000 OP_0 pushes would cross the
        # 1,000-element stack cap judged below).
        refuses(p2pkh, "pushing 600 bytes",
                script_sig=pushdata(b"\x11" * 600))
        view = utxo_view(*build(
            p2pkh, script_sig=pushdata(b"\x11" * 520)))
        self.assertTrue(view["ready"])
        refuses(p2pkh, "truncated push",
                script_sig=b"\x4d\x58")
        refuses(p2pkh, "SCRIPT_ERR_SCRIPT_SIZE",
                script_sig=b"\x00" * 10_001)
        ten_k = pushdata(b"\x11" * 520) * 19 \
            + bytes([60]) + b"\x11" * 60 + b"\x51\x51"
        self.assertEqual(len(ten_k), 10_000)
        view = utxo_view(*build(p2pkh, script_sig=ten_k))
        self.assertTrue(view["ready"])

        # A prevout scriptPubKey over 10,000 bytes can never
        # be spent; exactly 10,000 reads ready.
        refuses(b"\x51" * 10_001, "caps a script at 10000",
                script_sig=b"\x01\x00")
        view = utxo_view(*build(ten_k, script_sig=b"\x01\x00"))
        self.assertTrue(view["ready"])

        # Taproot: any non-empty witness used to pass. BIP
        # 341 defines the stack: annex (last of at least two
        # items opening 0x50) set aside, one remaining item
        # a 64-byte signature (65 with a defined non-default
        # sighash byte), two or more a script path whose
        # control block is 33 + 32m bytes, m at most 128.
        taproot = bytes.fromhex("5120" + "33" * 32)
        refuses(taproot, "64-byte signature",
                witness=[b"\x11"])
        refuses(taproot, "64-byte signature",
                witness=[b"\x11" * 63])
        refuses(taproot, "64-byte signature",
                witness=[sig_item + b"\x00"])
        refuses(taproot, "64-byte signature",
                witness=[sig_item + b"\x04"])
        refuses(taproot, "64-byte signature",
                witness=[b"\x50"])
        view = utxo_view(*build(taproot, witness=[sig_item]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot, witness=[sig_item + b"\x83"]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot, witness=[sig_item, b"\x50\x01"]))
        self.assertTrue(view["ready"])
        refuses(taproot, "control block",
                witness=[b"\x51", b"\x11" * 10])
        refuses(taproot, "control block",
                witness=[b"\x51",
                         b"\xc0" + b"\x22" * (32 + 32 * 129)])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x51", b"\xc0" + b"\x22" * 32]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x51", b"\xc0" + b"\x22" * 64,
                     b"\x50"]))
        self.assertTrue(view["ready"])

        # Tapscript initial stack items cap at 520 bytes
        # (BIP 342), annex set aside first; an OP_SUCCESSx
        # opcode in the tapscript succeeds before the check,
        # a 0x50 byte inside push data is not that opcode,
        # and a non-tapscript leaf version is unencumbered.
        control = b"\xc0" + b"\x22" * 32
        refuses(taproot, "initial stack carries a 600-byte",
                witness=[b"\x11" * 600, b"\x51", control])
        refuses(taproot, "initial stack carries a 600-byte",
                witness=[b"\x11" * 600, b"\x51", control,
                         b"\x50\x01"])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x11" * 520, b"\x75\x51", control]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x11" * 600, b"\x50", control]))
        self.assertTrue(view["ready"])
        refuses(taproot, "initial stack carries a 600-byte",
                witness=[b"\x11" * 600, b"\x01\x50", control])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x11" * 600, b"\x51",
                     b"\xc2" + b"\x22" * 32]))
        self.assertTrue(view["ready"])

        # Executed scripts: every script consensus runs for
        # the input -- scriptSig, prevout scriptPubKey,
        # redeemScript, witnessScript, tapscript -- refuses
        # a truncated push and a push over 520 bytes, and
        # every legacy/SegWit-v0 one refuses over 201
        # non-push operations; the boundaries read ready,
        # tapscript carries no op cap, and an OP_SUCCESSx
        # opcode in it succeeds before the push check (a
        # truncated push before that opcode still refuses).
        refuses(pushdata(b"\x11" * 600) + b"\x51",
                "scriptPubKey pushing 600 bytes",
                script_sig=b"\x01\x00")
        view = utxo_view(*build(
            pushdata(b"\x11" * 520) + b"\x51",
            script_sig=b"\x01\x00"))
        self.assertTrue(view["ready"])
        refuses(b"\x4d\x58", "scriptPubKey carrying a "
                "truncated push", script_sig=b"\x01\x00")
        refuses(b"\x61" * 202, "scriptPubKey carrying more "
                "than 201", script_sig=b"\x01\x00")
        view = utxo_view(*build(b"\x61" * 201,
                                script_sig=b"\x51"))
        self.assertTrue(view["ready"])
        refuses(p2pkh, "scriptSig carrying more than 201",
                script_sig=b"\x61" * 202)
        view = utxo_view(*build(
            p2pkh, script_sig=b"\x61" * 201 + b"\x51"))
        self.assertTrue(view["ready"])
        trunc_redeem = b"\x4d\x58\x51"
        trunc_p2sh = bytes.fromhex(
            "a914" + _hash160(trunc_redeem).hex() + "87")
        refuses(trunc_p2sh, "redeemScript carrying a "
                "truncated push",
                script_sig=bytes([len(trunc_redeem)])
                + trunc_redeem)
        ops_redeem = b"\x61" * 202
        ops_p2sh = bytes.fromhex(
            "a914" + _hash160(ops_redeem).hex() + "87")
        refuses(ops_p2sh, "redeemScript carrying more "
                "than 201", script_sig=pushdata(ops_redeem))
        big_ws = pushdata(b"\x11" * 600) + b"\x51"
        big_p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(big_ws).hexdigest())
        refuses(big_p2wsh, "witnessScript pushing 600 bytes",
                witness=[sig_item, big_ws])
        ops_ws = b"\x61" * 202
        ops_p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(ops_ws).hexdigest())
        refuses(ops_p2wsh, "witnessScript carrying more "
                "than 201", witness=[ops_ws])
        ok_ws = b"\x61" * 201
        ok_p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(ok_ws).hexdigest())
        view = utxo_view(*build(
            ok_p2wsh, witness=[b"\x01", ok_ws]))
        self.assertTrue(view["ready"])
        refuses(taproot, "tapscript pushing 600 bytes",
                witness=[pushdata(b"\x11" * 600) + b"\x51",
                         control])
        view = utxo_view(*build(
            taproot,
            witness=[pushdata(b"\x11" * 600) + b"\x50",
                     control]))
        self.assertTrue(view["ready"])
        refuses(taproot, "tapscript carrying a truncated "
                "push", witness=[b"\x4d\x58", control])
        view = utxo_view(*build(
            taproot, witness=[b"\x50\x4d\x58", control]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot, witness=[b"\x61" * 4_999 + b"\x51", control]))
        self.assertTrue(view["ready"])

        # Never-executable scripts: size binding still let
        # a scriptSig carrying OP_CAT, a scriptPubKey
        # carrying a lone OP_ENDIF or a top-level
        # OP_RETURN/OP_RESERVED, and a witnessScript
        # carrying OP_VERIF read ready (reproduced
        # 2026-12-14). Disabled opcodes and
        # OP_VERIF/OP_VERNOTIF refuse executed branch or
        # not, conditionals must balance, and a top-level
        # fail-if-executed opcode certainly executes; the
        # same opcode inside a conditional branch, a
        # balanced conditional, and an OP_SUCCESSx tapscript
        # still read ready.
        refuses(p2pkh, "OP_CAT.*disabled",
                script_sig=b"\x7e")
        refuses(p2pkh, "OP_MUL.*disabled",
                script_sig=b"\x00\x63\x95\x68")
        refuses(b"\x68", "OP_ENDIF with no open conditional",
                script_sig=b"\x51")
        refuses(b"\x67", "OP_ELSE with no open conditional",
                script_sig=b"\x51")
        refuses(p2pkh, "conditional\\(s\\) open at the end",
                script_sig=b"\x51\x63\x51")
        refuses(b"\x6a", "top-level OP_RETURN",
                script_sig=b"\x51")
        refuses(b"\x50", "top-level OP_RESERVED",
                script_sig=b"\x51")
        view = utxo_view(*build(
            b"\x00\x63\x6a\x68\x51", script_sig=b"\x51"))
        self.assertTrue(view["ready"])
        verif_ws = b"\x65\x51"
        verif_p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(verif_ws).hexdigest())
        refuses(verif_p2wsh, "OP_VERIF.*invalid",
                witness=[verif_ws])
        balanced_ws = b"\x51\x63\x51\x67\x52\x68"
        balanced_p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(balanced_ws).hexdigest())
        view = utxo_view(*build(balanced_p2wsh,
                                witness=[balanced_ws]))
        self.assertTrue(view["ready"])
        refuses(taproot, "OP_VERNOTIF.*invalid",
                witness=[b"\x66\x51", control])
        refuses(taproot, "conditional\\(s\\) open at the end",
                witness=[b"\x51\x63\x51", control])
        refuses(taproot, "top-level OP_CHECKMULTISIG",
                witness=[b"\xae\x51", control])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x00\x63\xae\x68\x51", control]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot, witness=[b"\x7e\x51", control]))
        self.assertTrue(view["ready"])

        # Stack size: never-executable binding still did not
        # count the stack, so a scriptSig of 1,001 OP_0
        # pushes, a P2SH scriptSig of 1,001 pushes, a
        # tapscript initial stack of 1,001 items, and a
        # P2WSH spend whose 1,000 initial items sit under a
        # push-only witnessScript all read ready (reproduced
        # 2026-12-14), although EvalScript caps stack plus
        # altstack at 1,000 elements after every opcode
        # (SCRIPT_ERR_STACK_SIZE) and BIP 342 extends the
        # cap to the tapscript initial stack. The boundaries
        # read ready; an OP_SUCCESSx tapscript and a
        # non-tapscript leaf are unencumbered, and a script
        # carrying a dropping opcode is not counted.
        refuses(p2pkh, "push-only scriptSig adding 1001",
                script_sig=b"\x00" * 1001)
        view = utxo_view(*build(b"\x75\x51",
                                script_sig=b"\x00" * 1000))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            p2pkh,
            script_sig=b"\x00\x75" * 201 + b"\x00" * 800))
        self.assertTrue(view["ready"])
        refuses(b"\x51" * 600, "push-only scriptPubKey",
                script_sig=b"\x00" * 401)
        view = utxo_view(*build(b"\x51" * 600,
                                script_sig=b"\x00" * 400))
        self.assertTrue(view["ready"])
        stack_redeem = b"\x51"
        stack_p2sh = bytes.fromhex(
            "a914" + _hash160(stack_redeem).hex() + "87")
        refuses(stack_p2sh, "push-only scriptSig adding 1001",
                script_sig=b"\x00" * 1000 + b"\x01\x51")
        growth_redeem = b"\x51\x51\x51"
        growth_p2sh = bytes.fromhex(
            "a914" + _hash160(growth_redeem).hex() + "87")
        refuses(growth_p2sh, "push-only redeemScript",
                script_sig=b"\x00" * 999
                + bytes([len(growth_redeem)]) + growth_redeem)
        view = utxo_view(*build(
            growth_p2sh,
            script_sig=b"\x00" * 997
            + bytes([len(growth_redeem)]) + growth_redeem))
        self.assertTrue(view["ready"])
        growth_ws = b"\x51\x51"
        growth_p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(growth_ws).hexdigest())
        refuses(growth_p2wsh, "push-only witnessScript",
                witness=[b"\x01"] * 1000 + [growth_ws])
        # Exactly 1,000 final items cross no stack cap, but
        # the final-stack binding below refuses them under
        # BIP 141 cleanstack.
        refuses(growth_p2wsh, "final stack of 1000",
                witness=[b"\x01"] * 998 + [growth_ws])
        refuses(taproot, "tapscript initial stack of 1001",
                witness=[b"\x01"] * 1001 + [b"\x51", control])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x01"] * 1000
            + [b"\x75" * 999, control]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x01"] * 1001 + [b"\x50", control]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x01"] * 1001
            + [b"\x51", b"\xc2" + b"\x22" * 32]))
        self.assertTrue(view["ready"])

        # Final stack: stack-size binding still did not
        # judge the stack a spend ends with, so a legacy
        # OP_0 scriptPubKey, an empty scriptPubKey under an
        # empty scriptSig, a P2WSH empty witnessScript over
        # two items, a tapscript OP_1 over one item, and an
        # all-zero witness program all read ready
        # (reproduced 2026-12-14). Every spend ends on a
        # true top item (SCRIPT_ERR_EVAL_FALSE; negative
        # zero, a trailing 0x80, reads false), SegWit-v0 and
        # tapscript execution leave exactly one true item
        # (SCRIPT_ERR_CLEANSTACK), and BIP 141 fails a
        # witness program whose CastToBool value is zero at
        # every version. Judged only where the final stack
        # is certain: push-opcodes-only scripts over their
        # known initial stack; a script carrying any other
        # opcode, an OP_SUCCESSx tapscript, and a
        # non-tapscript leaf are not judged, and a legacy
        # spend may leave extra items under a true top.
        refuses(b"\x00", "no true top item",
                script_sig=b"\x51")
        refuses(b"", "no true top item")
        refuses(b"\x01\x80", "no true top item",
                script_sig=b"\x51")
        view = utxo_view(*build(b"\x51"))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(b"", script_sig=b"\x51"))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(b"\x51\x51",
                                script_sig=b"\x00"))
        self.assertTrue(view["ready"])
        false_redeem = b"\x00"
        false_p2sh = bytes.fromhex(
            "a914" + _hash160(false_redeem).hex() + "87")
        refuses(false_p2sh, "no true top item",
                script_sig=b"\x01\x01\x01\x00")
        empty_p2sh = bytes.fromhex(
            "a914" + _hash160(b"").hex() + "87")
        refuses(empty_p2sh, "no true top item",
                script_sig=b"\x00")
        view = utxo_view(*build(empty_p2sh,
                                script_sig=b"\x01\x01\x00"))
        self.assertTrue(view["ready"])
        empty_ws_p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(b"").hexdigest())
        refuses(empty_ws_p2wsh, "final stack of 2",
                witness=[b"\x01", b"\x01", b""])
        refuses(empty_ws_p2wsh, "no true top item",
                witness=[b"\x80", b""])
        view = utxo_view(*build(empty_ws_p2wsh,
                                witness=[b"\x01", b""]))
        self.assertTrue(view["ready"])
        refuses(p2wsh, "final stack of 2",
                witness=[sig_item, b"\x51"])
        refuses(taproot, "final stack of 2",
                witness=[b"\x01", b"\x51", control])
        refuses(taproot, "no true top item",
                witness=[b"\x00", control])
        view = utxo_view(*build(
            taproot, witness=[b"\x01", b"\x50", control]))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(
            taproot,
            witness=[b"\x01", b"\x00",
                     b"\xc2" + b"\x22" * 32]))
        self.assertTrue(view["ready"])
        refuses(bytes.fromhex("5202" + "0000"),
                "CastToBool value is zero",
                witness=[b"\x01"])
        view = utxo_view(*build(
            bytes.fromhex("5202" + "0001"),
            witness=[b"\x01"]))
        self.assertTrue(view["ready"])
        zero_v1 = bytes.fromhex("5120" + "00" * 32)
        zero_v1_p2sh = bytes.fromhex(
            "a914" + _hash160(zero_v1).hex() + "87")
        refuses(zero_v1_p2sh, "CastToBool value is zero",
                script_sig=bytes([len(zero_v1)]) + zero_v1)

        # Deterministic execution: final-stack binding judged
        # only push-opcodes-only scripts, so a legacy OP_DROP
        # scriptPubKey over an empty stack, OP_0 OP_VERIFY
        # OP_1, OP_1 OP_2 OP_EQUALVERIFY OP_1, an OP_SWAP
        # over one item, and a P2WSH OP_DROP witnessScript
        # over no initial item all read ready (reproduced
        # 2026-12-14). Pushes, stack/altstack operations,
        # OP_DEPTH, OP_SIZE, OP_EQUAL, OP_VERIFY, and
        # OP_EQUALVERIFY are certain over a known initial
        # stack, so they are simulated outright: a stack too
        # short for the operation
        # (SCRIPT_ERR_INVALID_STACK_OPERATION, the
        # altstack's own error), OP_VERIFY on a false top
        # (SCRIPT_ERR_VERIFY), OP_EQUALVERIFY on unequal
        # items (SCRIPT_ERR_EQUALVERIFY), an OP_PICK index
        # outside the stack, and the certain final stack
        # refuse. Any other opcode -- a conditional, a
        # signature operation -- ends the judgement, and a
        # deterministic script that succeeds reads ready.
        refuses(b"\x75", "INVALID_STACK_OPERATION")
        refuses(b"\x00\x69\x51", "SCRIPT_ERR_VERIFY")
        refuses(b"\x51\x52\x88\x51", "EQUALVERIFY")
        refuses(b"\x7c", "INVALID_STACK_OPERATION",
                script_sig=b"\x51")
        refuses(b"\x52\x79\x51", "INVALID_STACK_OPERATION")
        refuses(b"\x6c\x51", "INVALID_ALTSTACK_OPERATION")
        drop_ws = b"\x75"
        drop_p2wsh = bytes.fromhex(
            "0020" + hashlib.sha256(drop_ws).hexdigest())
        refuses(drop_p2wsh, "INVALID_STACK_OPERATION",
                witness=[drop_ws])
        refuses(taproot, "INVALID_STACK_OPERATION",
                witness=[b"\x75", control])
        drop_redeem = b"\x75"
        drop_p2sh = bytes.fromhex(
            "a914" + _hash160(drop_redeem).hex() + "87")
        refuses(drop_p2sh, "INVALID_STACK_OPERATION",
                script_sig=b"\x01\x75")
        for ok_script in (b"\x51\x76\x88\x51",
                          b"\x51\x52\x00\x79\x88\x51",
                          b"\x51\x6b\x6c",
                          b"\x00\x63\x75\x68\x51",
                          b"\xac"):
            view = utxo_view(*build(ok_script))
            self.assertTrue(view["ready"])

        # A P2SH-wrapped v1 program is unencumbered under
        # BIP 341 (only the native form carries the rules):
        # an empty witness reads ready, where the shape
        # check used to over-refuse.
        redeem_v1 = bytes.fromhex("5120" + "33" * 32)
        push_v1 = bytes([len(redeem_v1)]) + redeem_v1
        p2sh_v1 = bytes.fromhex(
            "a914" + _hash160(redeem_v1).hex() + "87")
        view = utxo_view(*build(p2sh_v1, script_sig=push_v1))
        self.assertTrue(view["ready"])
        view = utxo_view(*build(p2sh_v1, script_sig=push_v1,
                                witness=[b"\x11"]))
        self.assertTrue(view["ready"])

        # The transaction itself: a one-item witness on its
        # P2WPKH prevout refuses through tx_status.
        served = tx_payload()
        raw, stripped = serialize_tx(served)
        variant = stripped[:4] + b"\x00\x01" + stripped[4:-4] \
            + b"\x01\x40" + sig_item + stripped[-4:]
        base_fetch = tx_fetch()

        def tx_variant_fetch(url):
            if url.endswith(f"/tx/{TXID}/hex"):
                return variant.hex()
            if url.endswith(f"/tx/{TXID}"):
                return dict(served, txid=TXID,
                            size=len(variant),
                            weight=3 * len(stripped)
                            + len(variant))
            return base_fetch(url)

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "exactly two items"):
            chainview.tx_status(TXID, fetch=tx_variant_fetch,
                                require_unspent_vout=0)

        # A claimed spender of the Taproot funding output with
        # no witness at all refuses; the one-item key-path
        # shape corroborates (value-conservation test).
        spender_stripped = (2).to_bytes(4, "little") + b"\x01" \
            + bytes.fromhex(TXID)[::-1] \
            + (0).to_bytes(4, "little") + b"\x00" \
            + (0xFFFFFFFF).to_bytes(4, "little") + b"\x01" \
            + (221_222).to_bytes(8, "little") \
            + bytes([len(wallet)]) + wallet \
            + (0).to_bytes(4, "little")
        spender_txid = _dsha(spender_stripped)[::-1].hex()
        outspends = [{"spent": True, "txid": spender_txid,
                      "vin": 0, "status": {"confirmed": False}},
                     {"spent": False}]
        spender_base = tx_fetch(outspends=outspends)

        def spender_fetch(url):
            if url.endswith(f"/tx/{spender_txid}/hex"):
                return spender_stripped.hex()
            return spender_base(url)

        with self.assertRaisesRegex(chainview.ChainViewError,
                                    "Taproot"):
            chainview.tx_status(TXID, fetch=spender_fetch,
                                require_unspent_vout=0)

        # Coinbase witness: exactly the 32-byte reserved value.
        coinbase_stripped = (2).to_bytes(4, "little") + b"\x01" \
            + b"\x00" * 32 + b"\xff\xff\xff\xff" \
            + b"\x03\xa0\x1b\x05" \
            + (0xFFFFFFFF).to_bytes(4, "little") + b"\x01" \
            + need.to_bytes(8, "little") \
            + bytes([len(wallet)]) + wallet \
            + (0).to_bytes(4, "little")
        coinbase_txid = _dsha(coinbase_stripped)[::-1].hex()
        for sizes, accepted in (([64], False), ([32], True),
                                ([32, 32], False)):
            field = _varint(len(sizes)) + b"".join(
                _varint(size) + b"\x00" * size for size in sizes)
            raw = coinbase_stripped[:4] + b"\x00\x01" \
                + coinbase_stripped[4:-4] + field \
                + coinbase_stripped[-4:]
            if accepted:
                chainview.parse_raw_tx(raw.hex(), coinbase_txid)
            else:
                with self.assertRaisesRegex(
                        chainview.ChainViewError,
                        "witness reserved"):
                    chainview.parse_raw_tx(raw.hex(),
                                           coinbase_txid)


class PropertyVerificationRegressionTest(unittest.TestCase):
    """Defects scripts/verify_chainview_properties.py found.

    Each case reproduced against the pre-fix module (accepted,
    or leaked a wrong exception) before the fix.
    """

    def test_deep_json_refuses_instead_of_leaking(self):
        # 20 KiB of nesting fits the 64 KiB body cap.
        with self.assertRaises(chainview.ChainViewError):
            chainview.strict_json_loads("[" * 10_000 + "]" * 10_000)

    def test_projected_balance_is_supply_bound(self):
        supply = chainview.MAX_MONEY_SATS
        for bad in (payload(mempool=(supply + 1, 0, 1)),
                    payload(chain=(supply, 0, 1),
                            mempool=(1, 0, 1))):
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_address_stats(bad, ADDR)
        # Lifetime sums over the supply stay legal.
        view = chainview.parse_address_stats(
            payload(chain=(3 * supply, 3 * supply, 9)), ADDR)
        self.assertEqual(view["confirmed_sats"], 0)

    def test_endpoint_gate_shape_and_slash_duplicate(self):
        fetch = lambda url: payload()  # noqa: E731
        for endpoints in (None, "ab", (), (("a",),),
                          (("a", "x", 1),), ((["a"], "x"),),
                          ((1, "x"),), (("a", 1),), (("", "x"),),
                          (("a", ""),), {"a": "x"}, 3, ("ab",),
                          (("a", "x/api"), ("b", "x/api/"))):
            with self.assertRaises(chainview.ChainViewError):
                chainview.address_status(ADDR, fetch=fetch,
                                         endpoints=endpoints)
        view = chainview.address_status(
            ADDR, fetch=fetch,
            endpoints=(pair for pair in
                       (("a", "base-a"), ("b", "base-b"))))
        self.assertTrue(view["corroborated"])

    def test_wallet_mapping_mixed_keys_refuse_cleanly(self):
        with self.assertRaises(chainview.ChainViewError):
            chainview.funding_status(
                {1: ADDR, "sfd-hp": ADDR},
                fetch=lambda url: payload())

    def test_utxo_set_supply_and_coinbase_marker(self):
        supply = chainview.MAX_MONEY_SATS

        def entry(txid, value, vout=0, confirmed=False):
            status = ({"confirmed": True, "block_height": 100,
                       "block_hash": "aa" * 32,
                       "block_time": 1_700_000_000}
                      if confirmed else {"confirmed": False})
            return {"txid": txid, "vout": vout,
                    "status": status, "value": value}
        for bad in ([entry("ab" * 32, supply),
                     entry("cd" * 32, 1)],
                    [entry("ab" * 32, supply, confirmed=True),
                     entry("cd" * 32, 1, confirmed=True)],
                    [entry("ab" * 32, 1, vout=0xFFFFFFFF)]):
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_utxos(bad, ADDR)

    def test_tx_weight_and_prev_vout_bounds(self):
        good = tx_payload(confirmed=False)
        for mutate in (
                lambda p: p.update(weight=4 * p["size"] + 1),
                lambda p: p["vin"][0].update(vout=0xFFFFFFFF)):
            bad = json.loads(json.dumps(good))
            mutate(bad)
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_tx(bad, good["txid"])

    def test_outspends_caller_shape(self):
        spent = {"spent": True, "txid": "cc" * 32, "vin": 10_000,
                 "status": {"confirmed": False}}
        for args in (([{"spent": False}], "aa" * 32, True),
                     ([{"spent": False}], "aa" * 32, 1.0),
                     ([], "aa" * 32, 0),
                     ([{"spent": False}], "zz", 1),
                     ([spent], "aa" * 32, 1)):
            with self.assertRaises(chainview.ChainViewError):
                chainview.parse_outspends(*args)

    def test_inclusion_type_flips_and_unvalidated_callers(self):
        txid = "11" * 32
        header_hex, block_hash = block_header(txid)
        status = {"confirmed": True, "block_height": 1,
                  "block_hash": block_hash,
                  "block_time": 1_700_000_000}
        proof = {"block_height": 1, "merkle": [], "pos": 0}
        self.assertEqual(chainview.verify_inclusion(
            txid, status, proof, header_hex)["pos"], 0)
        for args in ((txid, status,
                      dict(proof, block_height=True), header_hex),
                     (txid, status,
                      dict(proof, block_height=1.0), header_hex),
                     (txid, {}, proof, header_hex),
                     (txid, {"confirmed": False}, proof,
                      header_hex),
                     (txid, dict(status, block_height=True),
                      proof, header_hex),
                     ("zz" * 32, status, proof, header_hex),
                     (123, status, proof, header_hex)):
            with self.assertRaises(chainview.ChainViewError):
                chainview.verify_inclusion(*args)

    def test_script_address_canonical_hex_only(self):
        good = "0014" + "ab" * 20
        self.assertIsNotNone(chainview.address_from_script(good))
        for bad in ("0014 " + "ab" * 20, good.upper(),
                    good[:10] + " " + good[10:]):
            self.assertIsNone(chainview.address_from_script(bad))

if __name__ == "__main__":
    unittest.main()
