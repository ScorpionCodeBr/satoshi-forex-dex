#!/usr/bin/env python3
"""Property verification of the SFD read-only Signet chain view.

Phase 3 preparation (ROADMAP.md: formal verification), done
locally ahead of that phase and mirroring the earlier
scripts/verify_*_properties.py rounds. This is property
verification over broad deterministic grids -- it is NOT a
formal proof and NOT an independent audit; both Phase 3
audits and any mainnet step remain future and owner-gated.

The subject is prototype/chainview.py, the Phase 1 read-only
chain view. Covered here, through its public surface with
injected offline fetchers only: Signet witness-address
validation and script derivation, script-to-address
re-derivation, strict endpoint JSON, address-stats balances
and the corroboration quorum, wallet-role and endpoint-list
gates, UTXO-set parsing and block identity, transaction and
outspend parsing, raw-transaction parsing bound to its txid,
and merkle inclusion proofs.

The oracle is the specification, not the implementation:
addresses are built with a BIP 173/350 encoder written here
from those BIPs (plus the published BIP 173 testnet vector)
and judged by the version/program/checksum rules and the
bech32 error-detection guarantee (every single-character
substitution of a valid address must refuse); base58check
addresses are judged by an independent decoder here;
balances, fees, shortfalls and the quorum verdict are judged
by arithmetic on fixtures valid by construction; raw
transactions are built with an independent serializer here
and judged by double-SHA256 of the stripped form and the
BIP 141 weight identity; inclusion is judged by merkle
trees folded here from the leaves. No chainview function is
its own oracle. Every refusal must be ChainViewError
specifically: a leaked TypeError/ValueError/KeyError/
RecursionError, or silent acceptance, is a failure.

Honest scope: the live transport (pinning, caps, retry),
the spend-shape script-execution simulation, and the fully
bound address_utxos/tx_status reads are exercised by the
existing offline test suite, not re-verified on a grid here;
no network is touched. Signet/test design only: no mainnet,
no token, no real funds.

Usage: python3 scripts/verify_chainview_properties.py
Exit 0 iff every property holds; nonzero with counterexamples
otherwise. Standard library only, deterministic.
"""

import copy
import hashlib
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))

import chainview  # noqa: E402
from chainview import ChainViewError  # noqa: E402

# Specification literals, by hand: 21M BTC supply, the WP1/WP5
# funding need (111,111 + 120,000 collateral + 10,000 fee
# budget), a two-source quorum, BIP 141 weight (3*stripped +
# total, so size <= weight <= 4*size), the 4,000,000 block
# weight cap, and the BIP 173/350 constants.
SPEC_MAX_MONEY = 21_000_000 * 100_000_000
SPEC_NEED = 111_111 + 120_000 + 10_000
SPEC_QUORUM = 2
SPEC_MAX_WEIGHT = 4_000_000
CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
ADDR = chainview.DEFAULT_ADDRESSES["sfd-user"]
ADDR2 = chainview.DEFAULT_ADDRESSES["sfd-hp"]
BAD_INTS = (True, False, 1.0, 0.0, "1", None, [1], {"a": 1})


class Results:
    def __init__(self):
        self.counts = {}
        self.failures = []
        self.failure_count = 0

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok:
            self.failure_count += 1
            if len(self.failures) < 40:
                self.failures.append((name, counterexample))
        return ok

    def refuses(self, name, fn, what=""):
        """fn must raise ChainViewError, nothing else, not pass."""
        try:
            value = fn()
        except ChainViewError:
            return self.check(name, True)
        except Exception as exc:  # a leaked wrong exception
            return self.check(
                name, False,
                f"{what}: leaked {type(exc).__name__}: {exc}")
        return self.check(name, False,
                          f"{what}: accepted, returned {value!r}")


R = Results()


# ----------------------------------------------------------------
# Independent oracles: BIP 173/350 encoding, base58check
# decoding, transaction serialization, merkle trees.
# ----------------------------------------------------------------

def _polymod(values):
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ value
        for i, gen in enumerate((0x3B6A57B2, 0x26508E6D,
                                 0x1EA119FA, 0x3D4233DD,
                                 0x2A1462B3)):
            if (top >> i) & 1:
                chk ^= gen
    return chk


def bip_address(hrp, version, program, const=None):
    """BIP 173/350 witness address, encoded from the BIPs."""
    if const is None:
        const = 1 if version == 0 else 0x2BC830A3
    acc = bits = 0
    data = [version]
    for byte in program:
        acc = (acc << 8) | byte
        bits += 8
        while bits >= 5:
            bits -= 5
            data.append((acc >> bits) & 31)
    if bits:
        data.append((acc << (5 - bits)) & 31)
    expand = [ord(c) >> 5 for c in hrp] + [0] \
        + [ord(c) & 31 for c in hrp]
    polymod = _polymod(expand + data + [0] * 6) ^ const
    data += [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(CHARSET[d] for d in data)


B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def base58check_decode(text):
    number = 0
    for char in text:
        number = number * 58 + B58.index(char)
    raw = b"\x00" * (len(text) - len(text.lstrip("1")))
    raw += number.to_bytes((number.bit_length() + 7) // 8, "big") \
        if number else b""
    payload, check = raw[:-4], raw[-4:]
    expect = hashlib.sha256(
        hashlib.sha256(payload).digest()).digest()[:4]
    return payload if check == expect else None


def dsha(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def varint(value):
    if value < 0xFD:
        return bytes([value])
    if value <= 0xFFFF:
        return b"\xfd" + value.to_bytes(2, "little")
    if value <= 0xFFFFFFFF:
        return b"\xfe" + value.to_bytes(4, "little")
    return b"\xff" + value.to_bytes(8, "little")


def serialize(inputs, outputs, version=2, locktime=0,
              witnesses=None):
    """Independent raw-transaction serializer.

    inputs: (prev_txid_hex or None for coinbase, vout,
    script_sig bytes, sequence); outputs: (value, script).
    Returns (raw, stripped) bytes.
    """
    body = varint(len(inputs))
    for prev, vout, script_sig, sequence in inputs:
        body += (b"\x00" * 32 if prev is None
                 else bytes.fromhex(prev)[::-1])
        body += vout.to_bytes(4, "little")
        body += varint(len(script_sig)) + script_sig
        body += sequence.to_bytes(4, "little")
    body += varint(len(outputs))
    for value, script in outputs:
        body += value.to_bytes(8, "little", signed=True)
        body += varint(len(script)) + script
    head = version.to_bytes(4, "little")
    tail = locktime.to_bytes(4, "little")
    stripped = head + body + tail
    if witnesses is None:
        return stripped, stripped
    witness = b""
    for items in witnesses:
        witness += varint(len(items))
        for item in items:
            witness += varint(len(item)) + item
    return head + b"\x00\x01" + body + witness + tail, stripped


def merkle(leaves):
    """(root, [branch per leaf]) with duplicate-last pairing."""
    branches = []
    for pos in range(len(leaves)):
        branch, level, index = [], list(leaves), pos
        while len(level) > 1:
            if len(level) % 2:
                level.append(level[-1])
            branch.append(level[index ^ 1][::-1].hex())
            level = [dsha(level[i] + level[i + 1])
                     for i in range(0, len(level), 2)]
            index //= 2
        branches.append(branch)
    level = list(leaves)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [dsha(level[i] + level[i + 1])
                 for i in range(0, len(level), 2)]
    return level[0], branches


# ----------------------------------------------------------------
# Addresses and scripts
# ----------------------------------------------------------------

def verify_addresses():
    name = "address"
    # Published BIP 173 testnet vector.
    vector = "tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx"
    program = bytes.fromhex(
        "751e76e8199196d454941c45d1b3a323f1433bd6")
    R.check(name, chainview.validate_signet_address(vector)
            == vector, "BIP 173 vector refused")
    R.check(name, chainview.script_pubkey_hex(vector)
            == (b"\x00\x14" + program).hex(),
            "BIP 173 vector script")
    R.check(name, bip_address("tb", 0, program) == vector,
            "oracle encoder disagrees with BIP 173 vector")
    programs = [bytes([i]) * n for i in (0, 1, 0xAB, 0xFF)
                for n in (2, 19, 20, 21, 31, 32, 33, 40)]
    programs += [hashlib.sha256(bytes([i])).digest()
                 for i in range(16)]
    for version in range(17):
        for prog in programs:
            address = bip_address("tb", version, prog)
            valid = (version == 0 and len(prog) in (20, 32)) or \
                (version == 1 and len(prog) == 32)
            if valid:
                R.check(name,
                        chainview.validate_signet_address(address)
                        == address,
                        f"v{version} {len(prog)}B refused")
                opcode = 0x00 if version == 0 else 0x50 + version
                expect = (bytes([opcode, len(prog)]) + prog).hex()
                R.check(name,
                        chainview.script_pubkey_hex(address)
                        == expect,
                        f"v{version} script derivation")
                R.check(name,
                        chainview.address_from_script(expect)
                        == address, f"v{version} round trip")
            else:
                R.refuses(name,
                          lambda a=address:
                          chainview.validate_signet_address(a),
                          f"v{version} {len(prog)}B")
    # Wrong checksum constant, wrong HRP, case, shape.
    prog = bytes(range(32))
    for what, address in (
            ("v0 bech32m", bip_address("tb", 0, prog[:20],
                                       const=0x2BC830A3)),
            ("v1 bech32", bip_address("tb", 1, prog, const=1)),
            ("mainnet", bip_address("bc", 0, prog[:20])),
            ("regtest", bip_address("bcrt", 0, prog[:20])),
            ("uppercase", vector.upper()),
            ("mixed case", vector[:5] + vector[5:].upper()),
            ("path", "tb1q/../../etc"),
            ("empty", ""), ("prefix only", "tb1"),
            ("too long", "tb1" + "q" * 100),
            ("bad char 1", vector[:10] + "1" + vector[11:]),
            ("bad char b", vector[:10] + "b" + vector[11:]),
            ("space", vector + " "), ("leading space", " " + vector)):
        R.refuses(name,
                  lambda a=address:
                  chainview.validate_signet_address(a), what)
    for bad in (None, 123, 1.0, True, b"tb1q", [vector],
                {"a": vector}):
        R.refuses(name,
                  lambda b=bad: chainview.validate_signet_address(b),
                  f"non-string {bad!r}")
        R.refuses(name, lambda b=bad: chainview.script_pubkey_hex(b),
                  f"script of {bad!r}")
    # Bech32 detects up to four errors: no single-character
    # substitution of a valid address may validate.
    for valid in (vector, ADDR, bip_address("tb", 1, prog),
                  bip_address("tb", 0, prog)):
        for pos in range(len(valid)):
            for char in sorted(set(CHARSET + "1b0OIL")):
                if char == valid[pos]:
                    continue
                mutant = valid[:pos] + char + valid[pos + 1:]
                R.refuses("address-single-mutation",
                          lambda m=mutant:
                          chainview.validate_signet_address(m),
                          f"{valid} pos {pos} -> {char}")
        for pos in range(len(valid)):
            R.refuses("address-truncation",
                      lambda m=valid[:pos]:
                      chainview.validate_signet_address(m),
                      f"prefix {pos}")
            R.refuses("address-truncation",
                      lambda m=valid[:pos] + valid[pos + 1:]:
                      chainview.validate_signet_address(m),
                      f"deletion {pos}")


def verify_script_addresses():
    name = "script-address"
    for i in range(24):
        h160 = hashlib.sha256(bytes([i])).digest()[:20]
        p2pkh = (bytes.fromhex("76a914") + h160
                 + bytes.fromhex("88ac")).hex()
        p2sh = (bytes.fromhex("a914") + h160 + b"\x87").hex()
        R.check(name, base58check_decode(
            chainview.address_from_script(p2pkh))
            == b"\x6f" + h160, "P2PKH testnet prefix/hash")
        R.check(name, base58check_decode(
            chainview.address_from_script(p2sh))
            == b"\xc4" + h160, "P2SH testnet prefix/hash")
    # Witness v0-v16 address forms, judged by the BIP encoder.
    for version in range(17):
        for size in (2, 20, 32, 40):
            prog = bytes([(version * 7 + size) % 256]) * size
            opcode = 0x00 if version == 0 else 0x50 + version
            script = (bytes([opcode, size]) + prog).hex()
            got = chainview.address_from_script(script)
            if version == 0 and size not in (20, 32):
                R.check(name, got is None,
                        f"v0 {size}B has no address form")
            else:
                R.check(name, got == bip_address("tb", version,
                                                 prog),
                        f"v{version} {size}B address")
    # No address form / non-canonical hex: None, never a payee.
    good = "0014" + "ab" * 20
    for what, script in (
            ("OP_RETURN", "6a04deadbeef"), ("OP_TRUE", "51"),
            ("empty", ""), ("odd hex", "001"),
            ("spaces", "0014 " + "ab" * 20),
            ("inner space", good[:10] + " " + good[10:]),
            ("uppercase", good.upper()),
            ("0x prefix", "0x" + good),
            ("push mismatch", "0015" + "ab" * 20),
            ("trailing byte", good + "51"),
            ("v17", "6102aabb"), ("1-byte program", "5101aa"),
            ("41-byte program", "5129" + "aa" * 41),
            ("P2PKH short", "76a914" + "ab" * 19 + "88ac"),
            ("P2PKH bad tail", "76a914" + "ab" * 20 + "88ad"),
            ("non-hex", "zz" * 22)):
        R.check(name, chainview.address_from_script(script) is None,
                f"{what} yielded an address")
    for bad in (None, 123, b"\x00\x14", ["0014"], 1.0, True):
        R.check(name, chainview.address_from_script(bad) is None,
                f"non-string {bad!r}")


# ----------------------------------------------------------------
# Strict JSON
# ----------------------------------------------------------------

def verify_json():
    name = "strict-json"
    R.check(name, chainview.strict_json_loads(
        '{"a": [1, 2.5, true, null, "x"]}')
        == {"a": [1, 2.5, True, None, "x"]}, "valid payload")
    for depth in (1, 5, 50):
        R.check(name, chainview.strict_json_loads(
            "[" * depth + "1" + "]" * depth) is not None,
            f"depth {depth}")
    for what, text in (
            ("duplicate", '{"a": 1, "a": 2}'),
            ("nested duplicate", '{"a": {"b": 1, "b": 2}}'),
            ("duplicate in list", '[{"a": 1, "a": 1}]'),
            ("NaN", '{"a": NaN}'), ("Infinity", "Infinity"),
            ("-Infinity", "[-Infinity]"),
            ("trailing", '{"a": 1} garbage'),
            ("single quotes", "{'a': 1}"),
            ("empty", ""), ("bare word", "ready"),
            ("huge int", "9" * 5000),
            # 20 KiB of nesting fits the 64 KiB body cap: the
            # parser's RecursionError must not leak.
            ("deep nesting", "[" * 10_000 + "]" * 10_000),
            ("deep objects", '{"a":' * 10_000 + "1"
             + "}" * 10_000)):
        R.refuses(name,
                  lambda t=text: chainview.strict_json_loads(t),
                  what)
    for bad in (None, 123, 1.0, True, ["{}"], {"a": 1}):
        R.refuses(name,
                  lambda b=bad: chainview.strict_json_loads(b),
                  f"non-text {bad!r}")


# ----------------------------------------------------------------
# Address stats and the quorum
# ----------------------------------------------------------------

def stats_payload(chain=(0, 0, 0, 0, 0), mempool=(0, 0, 0, 0, 0),
                  address=ADDR):
    keys = ("funded_txo_count", "funded_txo_sum",
            "spent_txo_count", "spent_txo_sum", "tx_count")
    return {"address": address,
            "chain_stats": dict(zip(keys, chain, strict=True)),
            "mempool_stats": dict(zip(keys, mempool, strict=True))}


def funded(sats, address=ADDR):
    return stats_payload(chain=(1, sats, 0, 0, 1) if sats
                         else (0, 0, 0, 0, 0), address=address)


def verify_stats():
    name = "address-stats"
    for sats in (0, 1, 1_000, SPEC_NEED - 1, SPEC_NEED,
                 SPEC_NEED + 1, 10 ** 12, SPEC_MAX_MONEY):
        for spent in (0, sats // 2, sats):
            chain = (2 if sats else 0, sats,
                     1 if spent else 0, spent,
                     3 if sats else 0)
            view = chainview.parse_address_stats(
                stats_payload(chain=chain), ADDR)
            balance = sats - spent
            R.check(name, view["confirmed_sats"] == balance
                    and view["shortfall_sats"]
                    == max(0, SPEC_NEED - balance)
                    and view["ready"] == (balance >= SPEC_NEED)
                    and view["funding_need_sats"] == SPEC_NEED
                    and view["confirmed_utxo_count"]
                    == chain[0] - chain[2],
                    f"funded {sats} spent {spent}: {view}")
    # Lifetime funded/spent sums may exceed the supply (coins
    # revisit an address); only balances are supply-bound.
    view = chainview.parse_address_stats(stats_payload(
        chain=(5, 3 * SPEC_MAX_MONEY, 5, 3 * SPEC_MAX_MONEY, 9)),
        ADDR)
    R.check(name, view["confirmed_sats"] == 0,
            "lifetime sums over supply refused")
    # Mempool spends of confirmed coins: negative net is real.
    view = chainview.parse_address_stats(stats_payload(
        chain=(1, 500_000, 0, 0, 1), mempool=(0, 0, 1, 500_000, 1)),
        ADDR)
    R.check(name, view["mempool_sats"] == -500_000
            and view["confirmed_sats"] == 500_000,
            "mempool spend of confirmed coin")
    impossible = (
        ("confirmed over supply",
         stats_payload(chain=(1, SPEC_MAX_MONEY + 1, 0, 0, 1))),
        ("mempool over supply",
         stats_payload(mempool=(1, SPEC_MAX_MONEY + 1, 0, 0, 1))),
        ("projected over supply",
         stats_payload(chain=(1, SPEC_MAX_MONEY, 0, 0, 1),
                       mempool=(1, 1, 0, 0, 1))),
        ("chain spent over funded",
         stats_payload(chain=(1, 100, 1, 101, 2))),
        ("chain spent count over",
         stats_payload(chain=(1, 100, 2, 100, 2))),
        ("total spent over funded",
         stats_payload(chain=(1, 100, 0, 0, 1),
                       mempool=(0, 0, 1, 101, 1))),
        ("sum without outputs",
         stats_payload(chain=(0, 100, 0, 0, 1))),
        ("outputs without transactions",
         stats_payload(chain=(1, 100, 0, 0, 0))),
        ("mempool sum without outputs",
         stats_payload(mempool=(0, 100, 0, 0, 1))),
        ("negative", stats_payload(chain=(1, -1, 0, 0, 1))),
        ("wrong address", funded(100, ADDR2)),
        ("not a dict", [1, 2]), ("none", None),
        ("missing chain", {"address": ADDR,
                           "mempool_stats": {}}))
    for what, payload in impossible:
        R.refuses(name,
                  lambda p=payload:
                  chainview.parse_address_stats(p, ADDR), what)
    # Equal-valued type flips in every numeric field refuse.
    base = stats_payload(chain=(1, 100_000, 0, 0, 1),
                         mempool=(1, 5, 0, 0, 1))
    for block in ("chain_stats", "mempool_stats"):
        for field in base[block]:
            for bad in BAD_INTS:
                payload = copy.deepcopy(base)
                payload[block][field] = bad
                R.refuses("address-stats-types",
                          lambda p=payload:
                          chainview.parse_address_stats(p, ADDR),
                          f"{block}.{field}={bad!r}")
            payload = copy.deepcopy(base)
            del payload[block][field]
            R.refuses("address-stats-types",
                      lambda p=payload:
                      chainview.parse_address_stats(p, ADDR),
                      f"missing {block}.{field}")


ENDPOINTS3 = (("a", "base-a"), ("b", "base-b"), ("c", "base-c"))


def verify_quorum():
    name = "quorum"
    balances = (0, SPEC_NEED - 1, SPEC_NEED, SPEC_NEED + 50_000)
    # Every answering/silent combination of three endpoints:
    # the verdict is the minimum balance, ready only with a
    # quorum answering and the minimum covering the need.
    options = balances + (None, "garbage")
    for combo in itertools.product(options, repeat=3):
        def fetch(url, combo=combo):
            for (label, base), value in zip(ENDPOINTS3, combo, strict=True):
                if url.startswith(base + "/"):
                    if value is None:
                        raise OSError("timed out")
                    if value == "garbage":
                        return {"address": ADDR}
                    return funded(value)
            raise AssertionError(url)
        answering = [v for v in combo if isinstance(v, int)]
        if not answering:
            R.refuses(name,
                      lambda f=fetch: chainview.address_status(
                          ADDR, fetch=f, endpoints=ENDPOINTS3),
                      f"none answering {combo}")
            continue
        view = chainview.address_status(
            ADDR, fetch=fetch, endpoints=ENDPOINTS3)
        R.check(name,
                view["confirmed_sats"] == min(answering)
                and view["corroborated"]
                == (len(answering) >= SPEC_QUORUM)
                and view["ready"] == (
                    len(answering) >= SPEC_QUORUM
                    and min(answering) >= SPEC_NEED)
                and sorted(view["sources"].values())
                == sorted(answering)
                and len(view["endpoint_errors"])
                == 3 - len(answering),
                f"combo {combo}: {view}")
    # Endpoint-list gates: duplicates (also slash-disguised),
    # malformed shapes and non-string parts refuse cleanly,
    # before any fetch.
    def never(url):
        raise AssertionError("fetch called past the gate")
    # A permissive fetcher: if the endpoint gate lets a bad
    # list through, the read succeeds and the check fails --
    # a raising fetcher would be swallowed per endpoint and
    # mask the missing gate as "no API answered".
    permissive = lambda url: funded(0)  # noqa: E731
    for what, endpoints in (
            ("duplicate label", (("a", "x"), ("a", "y"))),
            ("duplicate base", (("a", "x"), ("b", "x"))),
            ("slash duplicate", (("a", "x/api"), ("b", "x/api/"))),
            ("none", None), ("string", "ab"), ("empty", ()),
            ("one-tuple", (("a",),)), ("three-tuple", (("a", "x", 1),)),
            ("unhashable", ((["a"], "x"),)),
            ("int label", ((1, "x"),)), ("int base", (("a", 1),)),
            ("empty label", (("", "x"),)), ("empty base", (("a", ""),)),
            ("dict", {"a": "x"}), ("int", 3),
            ("string pair", ("ab",))):
        R.refuses("endpoint-gate",
                  lambda e=endpoints: chainview.address_status(
                      ADDR, fetch=permissive, endpoints=e), what)
    # A one-shot iterable of endpoints is read once, not
    # consumed by the gate and then read as nobody answering.
    view = chainview.address_status(
        ADDR, fetch=permissive,
        endpoints=(pair for pair in ENDPOINTS3[:2]))
    R.check("endpoint-gate", view["corroborated"],
            "generator endpoints")
    # Wallet roles: exactly the two, distinct, valid.
    for what, addresses in (
            ("empty", {}), ("one", {"sfd-user": ADDR}),
            ("same address",
             {"sfd-user": ADDR, "sfd-hp": ADDR}),
            ("extra role",
             {"sfd-user": ADDR, "sfd-hp": ADDR2, "x": ADDR}),
            ("mixed key types", {1: ADDR, "sfd-hp": ADDR2}),
            ("mainnet", {"sfd-user": bip_address(
                "bc", 0, bytes(20)), "sfd-hp": ADDR2}),
            ("not a dict", [ADDR, ADDR2]), ("string", ADDR)):
        R.refuses("wallet-roles",
                  lambda a=addresses: chainview.funding_status(
                      a, fetch=never, endpoints=ENDPOINTS3), what)
    # Both wallets funded on a quorum reads ready; one short
    # wallet blocks the gate however funded the other is.
    for user, hp in itertools.product(
            (SPEC_NEED - 1, SPEC_NEED), repeat=2):
        def fetch(url, user=user, hp=hp):
            return funded(user if url.endswith(ADDR) else hp,
                          ADDR if url.endswith(ADDR) else ADDR2)
        view = chainview.funding_status(
            fetch=fetch, endpoints=ENDPOINTS3[:2])
        R.check("wallet-roles",
                view["ready"] == (user >= SPEC_NEED
                                  and hp >= SPEC_NEED),
                f"user {user} hp {hp}")


# ----------------------------------------------------------------
# UTXO sets
# ----------------------------------------------------------------

def utxo(txid, vout=0, value=100_000, height=100,
         block_hash="aa" * 32, block_time=1_700_000_000,
         confirmed=True):
    status = ({"confirmed": True, "block_height": height,
               "block_hash": block_hash, "block_time": block_time}
              if confirmed else {"confirmed": False})
    return {"txid": txid, "vout": vout, "status": status,
            "value": value}


def verify_utxos():
    name = "utxo-set"
    entries = [utxo(f"{i:064x}", vout=i % 3, value=1_000 * (i + 1),
                    height=100 + i, block_hash=f"{i + 9:064x}")
               for i in range(12)]
    entries += [utxo(f"{i + 100:064x}", confirmed=False)
                for i in range(4)]
    view = chainview.parse_utxos(list(reversed(entries)), ADDR)
    R.check(name, [(u["txid"], u["vout"])
                   for u in view["confirmed"]]
            == sorted((e["txid"], e["vout"]) for e in entries[:12])
            and len(view["mempool"]) == 4
            and all("block_height" not in u
                    for u in view["mempool"]),
            "sorted canonical set")
    R.check(name, chainview.parse_utxos([], ADDR)
            == {"confirmed": [], "mempool": []}, "empty set")
    good = utxo("ab" * 32)
    bad_sets = (
        ("duplicate outpoint", [good, dict(good)]),
        ("one height two blocks",
         [good, utxo("cd" * 32, block_hash="bb" * 32)]),
        ("one height two times",
         [good, utxo("cd" * 32, block_time=1_700_000_001)]),
        ("one txid two heights",
         [good, utxo("ab" * 32, vout=1, height=101,
                     block_hash="bb" * 32)]),
        ("one txid confirmed and mempool",
         [good, utxo("ab" * 32, vout=1, confirmed=False)]),
        ("not a list", {"a": 1}), ("none", None),
        ("over cap", [utxo(f"{i:064x}", confirmed=False)
                      for i in range(5_001)]),
        ("confirmed sum over supply",
         [utxo("ab" * 32, value=SPEC_MAX_MONEY),
          utxo("cd" * 32, value=1, height=101,
               block_hash="bb" * 32)]),
        ("mempool sum over supply",
         [utxo("ab" * 32, value=SPEC_MAX_MONEY, confirmed=False),
          utxo("cd" * 32, value=1, confirmed=False)]),
        ("coinbase-marker vout", [utxo("ab" * 32, vout=0xFFFFFFFF)]),
        ("value over supply", [utxo("ab" * 32,
                                    value=SPEC_MAX_MONEY + 1)]),
        ("negative value", [utxo("ab" * 32, value=-1)]),
        ("uppercase txid", [utxo("AB" * 32)]),
        ("short txid", [utxo("ab" * 31)]),
        ("height over cap", [utxo("ab" * 32, height=10_000_001)]),
        ("zero block time", [utxo("ab" * 32, block_time=0)]),
        ("extra entry field", [dict(good, extra=1)]),
        ("extra status field",
         [dict(good, status=dict(good["status"], extra=1))]),
        ("unconfirmed with block fields",
         [dict(good, status={"confirmed": False,
                             "block_height": 1})]))
    for what, payload in bad_sets:
        R.refuses(name,
                  lambda p=payload: chainview.parse_utxos(p, ADDR),
                  what)
    for field in ("vout", "value"):
        for bad in BAD_INTS:
            entry = dict(good, **{field: bad})
            R.refuses("utxo-types",
                      lambda e=entry:
                      chainview.parse_utxos([e], ADDR),
                      f"{field}={bad!r}")
    for field in ("block_height", "block_time", "confirmed"):
        for bad in (1, 0, 1.0, "1", None) \
                if field == "confirmed" else BAD_INTS:
            entry = copy.deepcopy(good)
            entry["status"][field] = bad
            R.refuses("utxo-types",
                      lambda e=entry:
                      chainview.parse_utxos([e], ADDR),
                      f"status.{field}={bad!r}")


# ----------------------------------------------------------------
# Transaction and outspend payloads
# ----------------------------------------------------------------

SCRIPT = "0014" + "ab" * 20


def tx_payload(fee=1_000, size=200, weight=500, coinbase=False,
               value_in=223_222, outputs=(222_222,),
               status=None):
    if coinbase:
        vin = [{"is_coinbase": True, "sequence": 0xFFFFFFFF}]
        fee = 0
    else:
        vin = [{"txid": "bb" * 32, "vout": 0,
                "sequence": 0xFFFFFFFD, "is_coinbase": False,
                "prevout": {"scriptpubkey": SCRIPT,
                            "value": value_in}}]
    return {"txid": "aa" * 32, "version": 2, "locktime": 0,
            "size": size, "weight": weight, "fee": fee,
            "vin": vin,
            "vout": [{"scriptpubkey": SCRIPT, "value": v}
                     for v in outputs],
            "status": status or {"confirmed": False}}


def verify_tx():
    name = "tx-payload"
    for value_in, outputs in ((223_222, (222_222,)),
                              (500_000, (200_000, 299_000)),
                              (1, (0, 1)), (SPEC_MAX_MONEY,
                                            (SPEC_MAX_MONEY,))):
        fee = value_in - sum(outputs)
        view = chainview.parse_tx(
            tx_payload(fee=fee, value_in=value_in,
                       outputs=outputs), "aa" * 32)
        R.check(name, view["fee_sats"] == fee
                and view["total_in_sats"] == value_in
                and view["total_out_sats"] == sum(outputs),
                f"fee re-derivation {value_in} {outputs}")
        for wrong in (fee - 1, fee + 1, 0 if fee else 1):
            if 0 <= wrong <= SPEC_MAX_MONEY and wrong != fee:
                R.refuses(name, lambda w=wrong: chainview.parse_tx(
                    tx_payload(fee=w, value_in=value_in,
                               outputs=outputs), "aa" * 32),
                    f"fee {wrong} for {value_in} {outputs}")
    # BIP 141: weight = 3*stripped + size, 0 < stripped <= size,
    # so size <= weight <= 4*size and weight == size (mod 3)
    # is not required of the claim, but the bounds are.
    for size in (60, 200, 1_000, 1_000_000):
        for weight in (size, size + 3, 2 * size, 4 * size):
            if weight <= SPEC_MAX_WEIGHT:
                R.check(name, chainview.parse_tx(
                    tx_payload(size=size, weight=weight),
                    "aa" * 32)["weight"] == weight,
                    f"size {size} weight {weight}")
        for weight in (size - 1, 4 * size + 1, SPEC_MAX_WEIGHT + 1):
            R.refuses(name, lambda s=size, w=weight:
                      chainview.parse_tx(
                          tx_payload(size=s, weight=w), "aa" * 32),
                      f"impossible size {size} weight {weight}")
    view = chainview.parse_tx(tx_payload(coinbase=True), "aa" * 32)
    R.check(name, view["total_in_sats"] is None
            and view["inputs"][0]["coinbase"], "coinbase shape")

    def mutated(fn):
        payload = tx_payload()
        fn(payload)
        return payload
    bad = (
        ("wrong txid", mutated(lambda p: p.update(txid="cc" * 32))),
        ("version 0", mutated(lambda p: p.update(version=0))),
        ("version 4", mutated(lambda p: p.update(version=4))),
        ("locktime over u32",
         mutated(lambda p: p.update(locktime=2 ** 32))),
        ("no inputs", mutated(lambda p: p.update(vin=[]))),
        ("no outputs", mutated(lambda p: p.update(vout=[]))),
        ("self input", mutated(
            lambda p: p["vin"][0].update(txid="aa" * 32))),
        ("duplicate input", mutated(
            lambda p: p["vin"].append(copy.deepcopy(p["vin"][0])))),
        ("coinbase-marker prev vout", mutated(
            lambda p: p["vin"][0].update(vout=0xFFFFFFFF))),
        ("coinbase beside input", mutated(lambda p: p["vin"].append(
            {"is_coinbase": True, "sequence": 0}))),
        ("outputs over supply", mutated(lambda p: p.update(
            vout=[{"scriptpubkey": SCRIPT,
                   "value": SPEC_MAX_MONEY},
                  {"scriptpubkey": SCRIPT, "value": 1}]))),
        ("invented payee", mutated(lambda p: p["vout"][0].update(
            scriptpubkey_address=ADDR))),
        ("address on OP_RETURN", mutated(lambda p: p.update(vout=[
            {"scriptpubkey": "6a02aabb", "value": 0,
             "scriptpubkey_address": ADDR},
            {"scriptpubkey": SCRIPT, "value": 222_222}]))),
        ("uppercase script", mutated(lambda p: p["vout"][0].update(
            scriptpubkey=SCRIPT.upper()))),
        ("odd script", mutated(lambda p: p["vout"][0].update(
            scriptpubkey="001"))),
        ("confirmed missing hash", mutated(lambda p: p.update(
            status={"confirmed": True, "block_height": 1,
                    "block_time": 5}))),
        ("unconfirmed with height", mutated(lambda p: p.update(
            status={"confirmed": False, "block_height": 1}))))
    for what, payload in bad:
        R.refuses(name,
                  lambda p=payload:
                  chainview.parse_tx(p, "aa" * 32), what)
    coinbase_fee = tx_payload(coinbase=True)
    coinbase_fee["fee"] = 1
    R.refuses(name, lambda: chainview.parse_tx(coinbase_fee,
                                               "aa" * 32),
              "coinbase fee")
    for txid in ("AA" * 32, "aa" * 31, None, 123, ""):
        R.refuses(name,
                  lambda t=txid: chainview.parse_tx(tx_payload(), t),
                  f"txid {txid!r}")
    for field in ("version", "locktime", "size", "weight", "fee"):
        for bad_value in BAD_INTS:
            payload = tx_payload()
            payload[field] = bad_value
            R.refuses("tx-types",
                      lambda p=payload:
                      chainview.parse_tx(p, "aa" * 32),
                      f"{field}={bad_value!r}")
    for path in (("vin", 0, "sequence"), ("vin", 0, "vout"),
                 ("vout", 0, "value")):
        for bad_value in BAD_INTS:
            payload = tx_payload()
            payload[path[0]][path[1]][path[2]] = bad_value
            R.refuses("tx-types",
                      lambda p=payload:
                      chainview.parse_tx(p, "aa" * 32),
                      f"{path}={bad_value!r}")


def verify_outspends():
    name = "outspends"
    spent = {"spent": True, "txid": "cc" * 32, "vin": 0,
             "status": {"confirmed": False}}
    view = chainview.parse_outspends(
        [{"spent": False}, spent], "aa" * 32, 2)
    R.check(name, view[0] == {"spent": False}
            and view[1]["spender_txid"] == "cc" * 32, "shape")
    for what, payload, txid, count in (
            ("short", [{"spent": False}], "aa" * 32, 2),
            ("long", [{"spent": False}] * 3, "aa" * 32, 2),
            ("bool count", [{"spent": False}], "aa" * 32, True),
            ("float count", [{"spent": False}], "aa" * 32, 1.0),
            ("string count", [{"spent": False}], "aa" * 32, "1"),
            ("zero count", [], "aa" * 32, 0),
            ("bad txid", [{"spent": False}], "zz", 1),
            ("int txid", [{"spent": False}], 123, 1),
            ("self spender", [dict(spent, txid="aa" * 32)],
             "aa" * 32, 1),
            ("one input two outputs", [spent, dict(spent)],
             "aa" * 32, 2),
            ("vin past input cap", [dict(spent, vin=10_000)],
             "aa" * 32, 1),
            ("negative vin", [dict(spent, vin=-1)], "aa" * 32, 1),
            ("unspent with spender",
             [{"spent": False, "txid": "cc" * 32}], "aa" * 32, 1),
            ("spent int", [{"spent": 1}], "aa" * 32, 1),
            ("not a list", {"spent": False}, "aa" * 32, 1)):
        R.refuses(name,
                  lambda p=payload, t=txid, c=count:
                  chainview.parse_outspends(p, t, c), what)
    # Two spenders at one height under two hashes refuse.
    def confirmed_spender(txid, block_hash):
        return {"spent": True, "txid": txid, "vin": 0,
                "status": {"confirmed": True, "block_height": 7,
                           "block_hash": block_hash,
                           "block_time": 1_700_000_000}}
    R.refuses(name, lambda: chainview.parse_outspends(
        [confirmed_spender("cc" * 32, "dd" * 32),
         confirmed_spender("ee" * 32, "ff" * 32)], "aa" * 32, 2),
        "one height two blocks")


# ----------------------------------------------------------------
# Raw transactions
# ----------------------------------------------------------------

def verify_raw():
    name = "raw-tx"
    script = bytes.fromhex(SCRIPT)
    cases = []
    for locktime in (0, 499_999_999, 500_000_000, 2 ** 32 - 1):
        for witnesses in (None, [[b"\x11" * 64, b"\x02" + b"\x22" * 32]]):
            cases.append(serialize(
                [("bb" * 32, 3, b"" if witnesses else b"\x51",
                  0xFFFFFFFD)],
                [(222_222, script), (0, b"\x6a\x02\xaa\xbb")],
                locktime=locktime, witnesses=witnesses))
    cases.append(serialize([(None, 0xFFFFFFFF, b"\x03\x64\x00\x00",
                             0xFFFFFFFF)],
                           [(5_000_000_000, script)]))
    cases.append(serialize(
        [(f"{i + 1:064x}", i, b"", 0xFFFFFFFF) for i in range(5)],
        [(1_000 + i, script) for i in range(7)],
        witnesses=[[b"\xaa" * (10 + i)] for i in range(5)]))
    cases.append(serialize([("bb" * 32, 0, b"", 0)],
                           [(SPEC_MAX_MONEY, script)]))
    for raw, stripped in cases:
        txid = dsha(stripped)[::-1].hex()
        view = chainview.parse_raw_tx(raw.hex(), txid)
        R.check(name, view["size"] == len(raw)
                and view["weight"] == 3 * len(stripped) + len(raw)
                and view["locktime"]
                == int.from_bytes(raw[-4:], "little")
                and sum(o["value_sats"] for o in view["outputs"])
                <= SPEC_MAX_MONEY,
                f"round trip {txid[:12]}")
        # Any single-byte change either breaks the shape or
        # breaks the txid binding; none may parse as this txid.
        for pos in range(len(raw)):
            mutant = bytearray(raw)
            mutant[pos] ^= 0x01
            try:
                chainview.parse_raw_tx(bytes(mutant).hex(), txid)
            except ChainViewError:
                R.check("raw-tx-mutation", True)
            except Exception as exc:
                R.check("raw-tx-mutation", False,
                        f"pos {pos} leaked "
                        f"{type(exc).__name__}: {exc}")
            else:
                # A witness byte is outside the stripped form:
                # the txid genuinely still binds. Anything in
                # the stripped serialization must refuse.
                in_stripped = raw == stripped or pos < 4 \
                    or pos >= len(raw) - 4 or (
                        6 <= pos < 6 + len(stripped) - 8)
                R.check("raw-tx-mutation", not in_stripped,
                        f"stripped byte {pos} flipped and parsed")
        for cut in range(len(raw)):
            R.refuses("raw-tx-truncation",
                      lambda c=cut, r=raw, t=txid:
                      chainview.parse_raw_tx(r[:c].hex(), t),
                      f"prefix {cut}")
        R.refuses(name,
                  lambda r=raw, t=txid: chainview.parse_raw_tx(
                      (r + b"\x00").hex(), t), "trailing byte")
        R.refuses(name,
                  lambda r=raw: chainview.parse_raw_tx(
                      r.hex(), "00" * 32), "wrong txid")
    # Consensus shape refusals, each hashing to its own txid so
    # only the named rule can refuse it.
    def own_txid(pair):
        return pair[0].hex(), dsha(pair[1])[::-1].hex()
    bad = (
        ("duplicate inputs", serialize(
            [("bb" * 32, 0, b"", 0), ("bb" * 32, 0, b"", 0)],
            [(1, script)])),
        ("null prevout beside input", serialize(
            [(None, 0xFFFFFFFF, b"\x01\x64", 0),
             ("bb" * 32, 0, b"", 0)], [(1, script)])),
        ("coinbase scriptSig 1 byte", serialize(
            [(None, 0xFFFFFFFF, b"\x64", 0)], [(1, script)])),
        ("coinbase scriptSig 101 bytes", serialize(
            [(None, 0xFFFFFFFF, b"\x64" * 101, 0)], [(1, script)])),
        ("negative output", serialize(
            [("bb" * 32, 0, b"", 0)], [(-1, script)])),
        ("output over supply", serialize(
            [("bb" * 32, 0, b"", 0)],
            [(SPEC_MAX_MONEY + 1, script)])),
        ("total over supply", serialize(
            [("bb" * 32, 0, b"", 0)],
            [(SPEC_MAX_MONEY, script), (1, script)])),
        ("scriptSig over script cap", serialize(
            [("bb" * 32, 0, b"\x51" * 10_001, 0)], [(1, script)])),
        ("segwit marker no witness", serialize(
            [("bb" * 32, 0, b"", 0)], [(1, script)],
            witnesses=[[]])),
        ("coinbase witness not 32 bytes", serialize(
            [(None, 0xFFFFFFFF, b"\x01\x64", 0)], [(1, script)],
            witnesses=[[b"\x00" * 31]])),
        ("no outputs", serialize([("bb" * 32, 0, b"", 0)], [])),
        ("no inputs", serialize([], [(1, script)])))
    for what, pair in bad:
        raw_hex, txid = own_txid(pair)
        R.refuses("raw-tx-consensus",
                  lambda h=raw_hex, t=txid:
                  chainview.parse_raw_tx(h, t), what)
    # Non-canonical CompactSize: input count 1 in three bytes.
    raw, stripped = serialize([("bb" * 32, 0, b"", 0)],
                              [(1, script)])
    wide = raw[:4] + b"\xfd\x01\x00" + raw[5:]
    R.refuses("raw-tx-consensus",
              lambda: chainview.parse_raw_tx(
                  wide.hex(), dsha(wide)[::-1].hex()),
              "non-canonical CompactSize")
    for what, raw_hex in (("empty", ""), ("odd", "abc"),
                          ("uppercase", raw.hex().upper()),
                          ("spaces", raw.hex()[:8] + " "
                           + raw.hex()[8:]),
                          ("non-hex", "zz" * 40)):
        R.refuses(name,
                  lambda h=raw_hex: chainview.parse_raw_tx(
                      h, dsha(stripped)[::-1].hex()), what)
    for bad_value in (None, 123, b"\x02", ["aa"], True):
        R.refuses(name,
                  lambda b=bad_value: chainview.parse_raw_tx(
                      b, "aa" * 32), f"raw {bad_value!r}")


# ----------------------------------------------------------------
# Merkle inclusion
# ----------------------------------------------------------------

def verify_inclusion():
    name = "inclusion"
    block_time = 1_700_000_000
    for count in range(1, 21):
        txids = [hashlib.sha256(f"tx-{count}-{i}".encode())
                 .hexdigest() for i in range(count)]
        leaves = [bytes.fromhex(t)[::-1] for t in txids]
        root, branches = merkle(leaves)
        header = (2).to_bytes(4, "little") + b"\x00" * 32 \
            + root + block_time.to_bytes(4, "little") \
            + bytes.fromhex("ffff001d") + (0).to_bytes(4, "little")
        status = {"confirmed": True, "block_height": 100 + count,
                  "block_hash": dsha(header)[::-1].hex(),
                  "block_time": block_time}
        for pos, txid in enumerate(txids):
            proof = {"block_height": 100 + count,
                     "merkle": branches[pos], "pos": pos}
            view = chainview.verify_inclusion(
                txid, status, proof, header.hex())
            R.check(name, view["pos"] == pos
                    and view["merkle_root"] == root[::-1].hex()
                    and view["block_height"] == 100 + count,
                    f"{count} leaves pos {pos}")
            if branches[pos]:
                forged = copy.deepcopy(proof)
                forged["merkle"][0] = "00" * 32
                R.refuses(name,
                          lambda f=forged, t=txid, s=status,
                          h=header: chainview.verify_inclusion(
                              t, s, f, h.hex()),
                          f"forged sibling {count}/{pos}")
                other = dict(proof, pos=pos ^ 1)
                # A duplicated last leaf genuinely folds at
                # both positions; judge only distinct siblings.
                if branches[pos][0] != txid and \
                        (pos ^ 1) < (1 << len(branches[pos])):
                    R.refuses(name,
                              lambda f=other, t=txid, s=status,
                              h=header: chainview.verify_inclusion(
                                  t, s, f, h.hex()),
                              f"wrong pos {count}/{pos}")
    # Type flips and malformed callers refuse cleanly.
    txid = "11" * 32
    header = bytearray(80)
    header[36:68] = bytes.fromhex(txid)[::-1]
    header[68:72] = block_time.to_bytes(4, "little")
    status = {"confirmed": True, "block_height": 1,
              "block_hash": dsha(bytes(header))[::-1].hex(),
              "block_time": block_time}
    proof = {"block_height": 1, "merkle": [], "pos": 0}
    R.check(name, chainview.verify_inclusion(
        txid, status, proof, header.hex())["pos"] == 0,
        "single-tx block")
    for what, args in (
            ("height True", (txid, status,
                             dict(proof, block_height=True),
                             header.hex())),
            ("height 1.0", (txid, status,
                            dict(proof, block_height=1.0),
                            header.hex())),
            ("pos False", (txid, status, dict(proof, pos=False),
                           header.hex())),
            ("pos past tree", (txid, status, dict(proof, pos=1),
                               header.hex())),
            ("empty status", (txid, {}, proof, header.hex())),
            ("unconfirmed status", (txid, {"confirmed": False},
                                    proof, header.hex())),
            ("status not dict", (txid, "confirmed", proof,
                                 header.hex())),
            ("status height True",
             (txid, dict(status, block_height=True), proof,
              header.hex())),
            ("bad txid", ("zz" * 32, status, proof, header.hex())),
            ("uppercase txid", ("AA" * 32, status, proof,
                                header.hex())),
            ("int txid", (123, status, proof, header.hex())),
            ("short header", (txid, status, proof,
                              header.hex()[:158])),
            ("uppercase header", (txid, status, proof,
                                  header.hex().upper())),
            ("wrong block time",
             (txid, dict(status, block_time=block_time + 1),
              proof, header.hex())),
            ("extra proof field", (txid, status,
                                   dict(proof, extra=1),
                                   header.hex())),
            ("branch over cap",
             (txid, status,
              {"block_height": 1, "merkle": ["00" * 32] * 33,
               "pos": 0}, header.hex()))):
        R.refuses(name,
                  lambda a=args: chainview.verify_inclusion(*a),
                  what)


def main():
    verify_addresses()
    verify_script_addresses()
    verify_json()
    verify_stats()
    verify_quorum()
    verify_utxos()
    verify_tx()
    verify_outspends()
    verify_raw()
    verify_inclusion()
    total = sum(R.counts.values())
    print("SFD chain-view property verification (oracle: "
          "BIP 173/350/141 and the module header as spec -- "
          "an independent address encoder and base58check "
          "decoder, fixtures valid by construction judged by "
          "arithmetic, an independent transaction serializer "
          "and merkle trees folded from the leaves; no "
          "chainview function is its own oracle)")
    for name in sorted(R.counts):
        print(f"  {name}: {R.counts[name]} checks")
    print(f"  TOTAL: {total} checks, "
          f"{R.failure_count} failures")
    if R.failure_count:
        for name, counterexample in R.failures:
            print(f"FAIL {name}: {counterexample}",
                  file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limits: "
          "property verification over a grid is not a formal "
          "proof and not an independent audit (Phase 3); the "
          "live transport, spend-shape script simulation and "
          "fully bound UTXO/tx reads stay covered by the "
          "existing offline suite, and nothing here touched "
          "the network. Signet/test only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
