"""Fee-market survival for the vault transaction set (V1_RULER A12).

Every vault transaction is pre-signed or co-signed with its miner fee
fixed inside the signatures, so none of them can be fee-bumped by
RBF without the counterparty: a CET or refund replacement needs new
adaptor/aggregate signatures the losing party has no reason to give.
The unilateral escape Bitcoin actually offers is plain CPFP (child
pays for parent), and this module builds it, prices it, and refuses
the shapes that would burn money or break the protocol.

What can be bumped, by whom (shapes from ``sfd-vault/src/tx.rs``):

* CET (154 vB two-output, 111 vB single-output floor): either party
  can spend *its own* payout output in a child.  But a roll spends
  both CET payouts, so a standalone bump and a roll are mutually
  exclusive spends of the same outputs.  When a roll is planned the
  roll itself is the CPFP child (``roll_cpfp_fee_sats`` prices the
  roll fee that lifts the CET+roll package to a target feerate);
  ``build_cpfp_bump`` refuses a standalone CET bump with
  ``roll_planned=True`` instead of silently invalidating the roll.
* Refund (154 vB): either party, own output, no conflict.
* Funding: the vault output is 2-of-2 aggregate-key, so nobody can
  bump it unilaterally.  Only a party's own *change* output can
  carry a CPFP child.  A funding transaction built with exact
  inputs and no change has no unilateral bump path at all -- a real
  limit, recorded here and in docs/fee-market-survival.md, not
  papered over.  (Mitigation, caller-side: keep a change output, or
  co-sign a replacement while both parties still cooperate, which
  they normally do before funding confirms.)
* Roll: the reopened vault output is again 2-of-2; only the HP
  withdrawal output (withdrawal shape) is unilateral.  The top-up
  shape has no unilateral output, same limit as funding.

The deadline that makes this survival rather than convenience: the
refund becomes broadcastable at its locktime (maturity plus a grace
day in the natural terms, ``terms.rs``).  A CET still unconfirmed
then races a refund the party who profits from unwinding at par can
fee-bump at will.  ``assess_deadline`` states, in numbers, whether
the caller's fee cap can even reach the market feerate before that
window closes, and says so plainly when it cannot -- fail-closed
information, never a quietly-too-small bump.

Mechanism honesty: this is plain v2 CPFP, relayable on production
Bitcoin today.  TRUC v3 / Pay-to-Anchor also exist in production
(measured on this machine's Core 32.1.0 regtest,
``regtest/probe_truc_p2a.py``) and were already rejected as the CET
default there: an unspent ephemeral anchor is dust, so a CET is
either package-only or self-relaying, never both.  Nothing here
depends on v3, package relay, or any unactivated proposal.  The
child signals RBF (sequence 0xFFFFFFFD): unlike its pre-signed
parent it is single-party, so the bumper can replace it with a
higher-fee child if the market moves again.

Who pays, per line, is in every returned ledger and conservation is
asserted in integer satoshis.  The bumper pays the whole child fee
out of its own output (plus any fee UTXOs it adds); the counterparty
pays nothing and its output is untouched; miners receive parent fee
plus child fee.  A CPFP bump is therefore a peg leak for the bumper
alone, bounded by the explicit cap the caller must state -- there is
no default cap, because a silent default is how fee bugs burn a
vault.

Offline builder only: returns an unsigned raw transaction for the
bumper's own wallet to sign.  No keys, no broadcast, no mainnet.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

P2TR_DUST_SATS = 330
P2WPKH_DUST_SATS = 294
MAX_MONEY_SATS = 21_000_000 * 100_000_000
# Own conservative policy, not consensus and not a claim about any
# node's current mempool limits (which change between releases): a
# vault package deeper than this is a caller bug, not a fee problem.
MAX_PACKAGE_ANCESTORS = 25

# Weight units, exact.  Overhead: version+locktime+2 counts = 10
# non-witness bytes (40 WU) + segwit marker/flag (2 WU).  An input is
# 41 non-witness bytes (164 WU) plus its witness: P2TR key-path
# 1+1+64 = 66; P2WPKH 1+(1+72)+(1+33) = 108, with the ECDSA signature
# taken at its 72-byte maximum so the estimate never understates.
_OVERHEAD_WU = 42
_INPUT_WU = {"p2tr": 164 + 66, "p2wpkh": 164 + 108}
_OUTPUT_WU = {"p2tr": 43 * 4, "p2wpkh": 31 * 4}
_DUST = {"p2tr": P2TR_DUST_SATS, "p2wpkh": P2WPKH_DUST_SATS}

# Signed vault shapes pinned in tx.rs tests (154 vB CET/refund); the
# single-output floor CET is 154 - 43 = 111.  Funding and roll vsizes
# vary with inputs, so callers pass the actual parent vsize -- these
# presets exist only where the shape is fixed.
CET_TWO_OUTPUT_VSIZE = 154
CET_FLOOR_VSIZE = 111
REFUND_VSIZE = 154

KINDS = ("cet", "refund", "funding_change", "roll_withdrawal")
PARTIES = ("user", "hp")


class FeeMarketError(ValueError):
    """A bump that must not be built, with the reason in numbers."""


def script_type(script_pubkey_hex: str) -> str:
    """'p2tr' / 'p2wpkh' from the script itself, never from a label."""
    try:
        script = bytes.fromhex(script_pubkey_hex)
    except (ValueError, TypeError) as exc:
        raise FeeMarketError(f"scriptPubKey is not hex: {script_pubkey_hex!r}") from exc
    if len(script) == 34 and script[:2] == b"\x51\x20":
        return "p2tr"
    if len(script) == 22 and script[:2] == b"\x00\x14":
        return "p2wpkh"
    raise FeeMarketError(
        "only P2TR and P2WPKH scripts are bumpable here (the vault pays "
        f"P2TR; wallet change may be P2WPKH); got {len(script)} bytes "
        f"starting {script[:2].hex()!r}"
    )


def tx_vsize(input_types, output_types) -> int:
    weight = _OVERHEAD_WU
    weight += sum(_INPUT_WU[t] for t in input_types)
    weight += sum(_OUTPUT_WU[t] for t in output_types)
    return -(-weight // 4)  # ceil


def _check_int(name, value, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int):
        raise FeeMarketError(f"{name} must be an integer, got {value!r}")
    if value < minimum or value > MAX_MONEY_SATS:
        raise FeeMarketError(f"{name}={value} outside [{minimum}, {MAX_MONEY_SATS}]")
    return value


@dataclass(frozen=True)
class Utxo:
    txid: str          # display-order hex, 64 chars
    vout: int
    value_sats: int
    script_pubkey_hex: str
    owner: str         # "user" | "hp"

    def validate(self):
        if (not isinstance(self.txid, str) or len(self.txid) != 64
                or any(c not in "0123456789abcdef" for c in self.txid.lower())):
            raise FeeMarketError(f"txid must be 64 hex chars, got {self.txid!r}")
        _check_int("vout", self.vout)
        if self.vout > 0xFFFF_FFFE:
            raise FeeMarketError("vout out of range")
        _check_int("value_sats", self.value_sats, 1)
        if self.owner not in PARTIES:
            raise FeeMarketError(f"owner must be one of {PARTIES}, got {self.owner!r}")
        script_type(self.script_pubkey_hex)
        return self


def _serialize_unsigned(inputs, output_sats, output_script_hex) -> str:
    """v2, RBF-signalling, one output.  No witness: the wallet signs."""
    def varint(n):
        return bytes([n]) if n < 253 else b"\xfd" + struct.pack("<H", n)
    raw = struct.pack("<i", 2) + varint(len(inputs))
    for u in inputs:
        raw += bytes.fromhex(u.txid)[::-1] + struct.pack("<I", u.vout)
        raw += b"\x00" + struct.pack("<I", 0xFFFF_FFFD)
    script = bytes.fromhex(output_script_hex)
    raw += varint(1) + struct.pack("<q", output_sats) + varint(len(script)) + script
    raw += struct.pack("<I", 0)
    return raw.hex()


def package_child_fee_sats(ancestors, child_vsize, target_sat_per_vb) -> int:
    """Fee the child must carry so the *whole package* (every
    unconfirmed ancestor plus the child) reaches the target feerate.

    ``ancestors`` is a sequence of (fee_sats, vsize) for the parent
    and anything unconfirmed above it -- CPFP pays for all of them or
    miners price the package below target.  Returns 0 or negative
    when the package already meets the target; callers refuse that
    instead of building a pointless child.
    """
    _check_int("child_vsize", child_vsize, 1)
    _check_int("target_sat_per_vb", target_sat_per_vb, 1)
    if not ancestors:
        raise FeeMarketError("a CPFP package needs at least the parent")
    if len(ancestors) > MAX_PACKAGE_ANCESTORS:
        raise FeeMarketError(
            f"{len(ancestors)} unconfirmed ancestors is past this "
            f"builder's own {MAX_PACKAGE_ANCESTORS} limit; that is a "
            "caller bug, not a fee problem")
    fee = vsize = 0
    for a_fee, a_vsize in ancestors:
        fee += _check_int("ancestor fee_sats", a_fee)
        vsize += _check_int("ancestor vsize", a_vsize, 1)
    return target_sat_per_vb * (vsize + child_vsize) - fee


def build_cpfp_bump(*, kind, parent_output: Utxo, parent_fee_sats,
                    parent_vsize, parent_state, target_sat_per_vb,
                    max_bump_fee_sats, destination_script_hex,
                    parent_fee_payer, extra_fee_utxos=(),
                    unconfirmed_ancestors=(), roll_planned=False):
    """Build the unsigned CPFP child, or refuse with numbers.

    ``parent_state`` is the caller's observed "mempool" / "confirmed"
    / "unknown": only a mempool parent is bumpable.  ``max_bump_fee_sats``
    is mandatory and has no default.  ``unconfirmed_ancestors`` are
    (fee, vsize) pairs above the parent, normally empty (funding is
    confirmed long before a CET is broadcast).
    """
    if kind not in KINDS:
        raise FeeMarketError(f"kind must be one of {KINDS}, got {kind!r}")
    if parent_state != "mempool":
        raise FeeMarketError(
            f"parent is {parent_state!r}, not 'mempool': a confirmed "
            "parent needs no bump and an unseen one cannot be priced; "
            "refusing to spend the output on a guess")
    if kind == "cet" and roll_planned:
        raise FeeMarketError(
            "a roll spends both CET payouts, so a standalone CPFP bump "
            "of a CET output would invalidate the roll; price the roll "
            "itself as the CPFP child with roll_cpfp_fee_sats, or "
            "settle and bump")
    if roll_planned and kind != "cet":
        raise FeeMarketError("roll_planned only applies to a CET")
    if parent_fee_payer not in PARTIES + ("both",):
        raise FeeMarketError(f"parent_fee_payer {parent_fee_payer!r} unknown")
    parent_output.validate()
    bumper = parent_output.owner
    inputs = [parent_output]
    seen = {(parent_output.txid.lower(), parent_output.vout)}
    for u in extra_fee_utxos:
        u.validate()
        if u.owner != bumper:
            raise FeeMarketError(
                f"fee UTXO {u.txid}:{u.vout} belongs to {u.owner}, not "
                f"the bumper {bumper}; nobody pays a bump out of the "
                "counterparty's coins")
        if (u.txid.lower(), u.vout) in seen:
            raise FeeMarketError(f"input {u.txid}:{u.vout} listed twice")
        seen.add((u.txid.lower(), u.vout))
        inputs.append(u)
    _check_int("max_bump_fee_sats", max_bump_fee_sats, 1)
    dest_type = script_type(destination_script_hex)
    child_vsize = tx_vsize([script_type(u.script_pubkey_hex) for u in inputs],
                           [dest_type])
    ancestors = list(unconfirmed_ancestors) + [(parent_fee_sats, parent_vsize)]
    child_fee = package_child_fee_sats(ancestors, child_vsize, target_sat_per_vb)
    if child_fee <= 0:
        raise FeeMarketError(
            f"the package already meets {target_sat_per_vb} sat/vB "
            f"(child fee would be {child_fee}); no bump needed, and a "
            "child built anyway would only leak the bumper's sats")
    if child_fee > max_bump_fee_sats:
        reachable = (sum(f for f, _ in ancestors) + max_bump_fee_sats) // (
            sum(v for _, v in ancestors) + child_vsize)
        raise FeeMarketError(
            f"reaching {target_sat_per_vb} sat/vB needs a {child_fee}-sat "
            f"child fee, past the stated cap {max_bump_fee_sats}; the cap "
            f"reaches only {reachable} sat/vB. Raise the cap explicitly "
            "or accept waiting -- the bump is not silently shrunk")
    total_in = sum(u.value_sats for u in inputs)
    output = total_in - child_fee
    if output < _DUST[dest_type]:
        short = _DUST[dest_type] - output
        raise FeeMarketError(
            f"inputs {total_in} sats minus child fee {child_fee} leaves "
            f"{output}, below the {_DUST[dest_type]}-sat {dest_type} dust "
            f"threshold; add a fee UTXO of at least {short} sats (plus "
            "its own input weight) or lower the target")
    package_fee = sum(f for f, _ in ancestors) + child_fee
    package_vsize = sum(v for _, v in ancestors) + child_vsize
    ledger = [
        {"payer": parent_fee_payer, "sats": parent_fee_sats,
         "what": f"{kind} parent miner fee, fixed in the pre-signed tx"},
        {"payer": bumper, "sats": child_fee,
         "what": "CPFP child miner fee, out of the bumper's own output"
                 + (" and fee UTXOs" if extra_fee_utxos else "")},
        {"payer": "counterparty", "sats": 0,
         "what": "untouched: its output and the vault rows do not move"},
        {"payer": bumper, "sats": -output,
         "what": "child output back to the bumper (negative = received)"},
    ]
    assert total_in == output + child_fee, "child conservation"
    assert package_fee >= target_sat_per_vb * package_vsize, "package feerate"
    return {
        "unsigned_tx_hex": _serialize_unsigned(inputs, output,
                                               destination_script_hex),
        "kind": kind, "bumper": bumper, "child_vsize": child_vsize,
        "child_fee_sats": child_fee, "output_sats": output,
        "inputs_sats": total_in, "package_fee_sats": package_fee,
        "package_vsize": package_vsize,
        "package_sat_per_vb": package_fee / package_vsize,
        "target_sat_per_vb": target_sat_per_vb,
        "rbf_signalling": True, "ledger": ledger,
        "peg_leak_sats": child_fee,
        "note": "unsigned; the bumper's wallet signs. The child signals "
                "RBF, so it can itself be replaced if the market moves.",
    }


def roll_cpfp_fee_sats(*, cet_fee_sats, cet_vsize, roll_vsize,
                       target_sat_per_vb, max_roll_fee_sats):
    """The roll fee that lifts CET+roll to target -- the roll *is*
    the CPFP child, no extra transaction and no extra ~111 vB.

    Who pays, from tx.rs arithmetic: the HP, in both shapes.  Top-up:
    the HP top-up UTXO must equal reopened total + roll fee - payouts,
    so every fee sat is an extra top-up sat.  Withdrawal: the HP
    withdrawal is payouts - reopened total - roll fee, so every fee
    sat is a withdrawal sat less.  The user's reopened row is exact
    either way.  Consequence stated plainly: in a fee spike the HP
    may rationally refuse to roll at market, and the fallback is
    settle + the user's own CPFP bump, not a forced roll.
    """
    _check_int("max_roll_fee_sats", max_roll_fee_sats, 1)
    needed = package_child_fee_sats([(cet_fee_sats, cet_vsize)], roll_vsize,
                                    target_sat_per_vb)
    if needed <= 0:
        raise FeeMarketError(
            f"CET alone already carries the package to "
            f"{target_sat_per_vb} sat/vB; state the ordinary roll fee")
    if needed > max_roll_fee_sats:
        raise FeeMarketError(
            f"lifting CET+roll to {target_sat_per_vb} sat/vB needs a "
            f"{needed}-sat roll fee, past the stated cap "
            f"{max_roll_fee_sats} (the HP pays it in both roll shapes); "
            "raise the cap, wait, or settle and bump unilaterally")
    return {"roll_fee_sats": needed, "payer": "hp",
            "package_fee_sats": cet_fee_sats + needed,
            "package_vsize": cet_vsize + roll_vsize,
            "package_sat_per_vb": (cet_fee_sats + needed) / (cet_vsize + roll_vsize),
            "user_pays_sats": 0}


def assess_deadline(*, parent_fee_sats, parent_vsize, child_vsize,
                    market_sat_per_vb, max_bump_fee_sats,
                    blocks_until_deadline):
    """Can the cap reach the market before the refund window opens?

    Pure arithmetic on caller-observed market and clock -- this module
    fetches no feerate and invents none.  Verdicts: 'confirmed_rate'
    (parent already at market), 'bump_now' (cap reaches market),
    'cap_insufficient' (named shortfall; the CET may still be
    unconfirmed when the refund becomes broadcastable, which is the
    real risk, stated not softened), 'deadline_passed'.
    """
    if isinstance(blocks_until_deadline, bool) or not isinstance(blocks_until_deadline, int):
        raise FeeMarketError("blocks_until_deadline must be an integer")
    _check_int("max_bump_fee_sats", max_bump_fee_sats, 1)
    needed = package_child_fee_sats([(parent_fee_sats, parent_vsize)],
                                    child_vsize, market_sat_per_vb)
    base = {"needed_child_fee_sats": max(needed, 0),
            "market_sat_per_vb": market_sat_per_vb,
            "blocks_until_deadline": blocks_until_deadline}
    if blocks_until_deadline <= 0:
        return {**base, "verdict": "deadline_passed",
                "risk": "the refund is already broadcastable; an "
                        "unconfirmed CET races it on feerate alone"}
    if needed <= 0:
        return {**base, "verdict": "confirmed_rate", "risk": "none from fees"}
    if needed <= max_bump_fee_sats:
        return {**base, "verdict": "bump_now",
                "risk": "waiting only shrinks the window; the child is "
                        "RBF-replaceable if the market moves again"}
    return {**base, "verdict": "cap_insufficient",
            "shortfall_sats": needed - max_bump_fee_sats,
            "risk": "at this cap the package stays below market and the "
                    "CET may meet the refund window unconfirmed; raise "
                    "the cap or accept the refund outcome explicitly"}


def rehearse_congestion(packages, block_vsize, blocks):
    """LABELLED EMULATION of miner selection, for scenario numbers.

    Greedy by package feerate into fixed-size blocks.  This is not
    any node's mempool algorithm (real selection is measured on
    regtest in regtest/rehearse_fee_market.py); it answers only
    'at these feerates and this capacity, which block does a package
    land in', with the inputs stated by the caller.
    ``packages``: (name, fee_sats, vsize).  Returns {name: block
    index or None}.
    """
    _check_int("block_vsize", block_vsize, 1)
    _check_int("blocks", blocks, 1)
    items = []
    for name, fee, vsize in packages:
        items.append((name, _check_int("fee", fee), _check_int("vsize", vsize, 1)))
    # Feerate compared exactly by cross-multiplication via sort key
    # as a fraction tuple is not orderable; use Fraction.
    from fractions import Fraction
    items.sort(key=lambda it: Fraction(it[1], it[2]), reverse=True)
    landed, remaining = {}, items
    for block in range(blocks):
        room, rest = block_vsize, []
        for name, fee, vsize in remaining:
            if vsize <= room:
                landed[name] = block
                room -= vsize
            else:
                rest.append((name, fee, vsize))
        remaining = rest
    for name, _, _ in remaining:
        landed[name] = None
    return landed
