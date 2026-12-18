# L1 carrier of the insurance fund, the protocol fees and the
# mint cap (C8 remainder 3, council of 2026-12-17:
# docs/fund-l1-carrier-council-2026-12-17.md).
#
# What was missing. insurance.py is a ledger: per-currency fund
# balances, journaled gap obligations (DECISIONS.md section 19),
# pro-rata haircut reporting (section 18), fee routing
# (sections 5/7/8) and a fund-conditioned cap (section 24,
# cap_ladder.py). Between bilateral strangers none of it had a
# carrier: no CET output collects a protocol fee on chain
# (section 35), nobody holds the fund BTC, nobody pays a draw,
# nobody enforces the cap.
#
# What Bitcoin today can and cannot carry, in one paragraph
# each (the council document proves and prices all of this;
# scripts/council_fund_l1.py reproduces the numbers).
#
# CANNOT: an open mutual fund, trustless. A fund whose inflows
# (who pays, how much, when) and claims (who gap-settled, at
# what price, in what order) are not known when its spends are
# signed needs a spend condition that inspects the spending
# transaction and the state it settles -- a covenant. Bitcoin
# script has none: a script can check signatures, hashes and
# time, never output amounts, destinations, or another UTXO's
# existence. Pre-signed transactions are the only output-
# binding tool, and a pre-signed transaction names exact
# inputs and exact outputs, so it can only be written for a
# known UTXO and an enumerated outcome. Whoever can sign a
# not-yet-enumerated spend can sign a theft. The same wall
# stops a global cap and a compulsory fee: two strangers can
# always fund a plain bilateral DLC under a public cohort
# announcement, pay no protocol fee, and no consensus rule
# will ever know. A cap over supply nobody can enumerate is a
# press release, not a mechanism.
#
# CAN, and built here: a CLOSED insured cohort epoch fund.
# Insurance becomes a club good with an on-chain membership
# list, which is the only form enumeration can sign:
#
# - An epoch is one cohort maturity (the cohort attestation of
#   DECISIONS.md section 33 already standardizes maturity and
#   enumerates every price bucket, tails included, at a
#   representative price). Members are known before anything
#   is funded: same currency, same maturity, any entry price,
#   any class, any notional. Heterogeneity costs nothing,
#   because a draw is computed per absolute price bucket from
#   every member's own terms.
# - Custody is the members themselves, n-of-n: one Taproot
#   output whose key path is dead (a nothing-up-my-sleeve
#   internal key) and whose only leaf is
#   <P1> CHECKSIG <P2> CHECKSIGADD ... n NUMEQUAL over the
#   holders' x-only keys. No operator, keeper, hedge provider
#   or oracle can move one satoshi; theft needs every insured
#   holder's signature, at which point it is not theft. There
#   is therefore no bond and no slashing in the adopted form:
#   bonds price a custodian, and there is no custodian. The
#   bonded threshold-escrow alternative is priced in the
#   council document and rejected for v1.0 -- its slashing
#   spend is itself not covenant-enforceable, so the bond
#   would be guarded by a second committee, which is the
#   first committee wearing a hat.
# - Fees are collected on chain, upfront, as a versioned fee
#   output of the insured vault's funding transaction
#   (insured terms v2 below; legacy vaults carry no such
#   output and are untouched): the fund slice of the mint fee
#   when the vault is new, the fund slice of the epoch's
#   stability fee, and the fund half of the 1 bp roll fee,
#   each computed by the ledger's own functions, never
#   re-derived here. Upfront is not a preference: a fee that
#   arrives mid-epoch is a UTXO no pre-signed draw names, so
#   mid-epoch inflows would sit outside every enumerated
#   spend. The epoch's fee outputs (and any carryover UTXO)
#   are consolidated into the single fund UTXO by a
#   transaction every member pre-signs before any funding is
#   broadcast -- every txid in the chain is known before the
#   first broadcast, so draws and refunds are pre-signed
#   against the fund UTXO in the same session, and anyone can
#   broadcast the consolidation. Nobody can strand a fee.
# - Draws are enumerated like the vault tails: one pre-signed
#   transaction per cohort bucket in which any member's
#   section-19 gap obligation is positive, adaptor-locked to
#   the SAME bucket attestation that settles the vaults (the
#   cohort bucket message, no new oracle event, no new
#   nonce). The attested secret that pays the whole vault to
#   the holder is the secret that completes the draw. Each
#   draw pays every short member directly, pro-rata by
#   shortfall when the fund is insufficient -- the haircut is
#   in the signed outputs, not in a report -- largest
#   remainder, exact conservation, a fixed agreed miner fee,
#   and any undrawn remainder back to the same n-of-n script
#   with its own pre-signed timelocked dissolution, because
#   that remainder txid is also known at signing time. There
#   is no claim, no queue and no race: one systemic event,
#   one transaction, everyone at once, broadcastable by
#   anyone holding the public attestation.
# - The cap is enforced where it can be: at enrollment. An
#   epoch forms only if insured supply including this cohort
#   fits under cap_ladder's effective cap (section 24) with
#   the fund figure taken from the actual fund UTXO, and
#   every member verifies that before signing anything. It
#   binds insured supply exactly and uninsured bilateral
#   vaults not at all; the council document states that as a
#   proved boundary, not a footnote.
# - Rollover is interactive (members co-sign the next epoch,
#   joining and leaving at the boundary); refusal falls back
#   to the pre-signed timelocked dissolution, which returns
#   the fund pro-rata by cumulative contributions. That
#   fallback is also the design's sharpest economic limit,
#   stated plainly: because a gap is systemic and the draw is
#   pro-rata, a homogeneous cohort's fund pays a holder in
#   the crash almost exactly what the same satoshis locked as
#   a private reserve would have paid. The mutual form earns
#   its keep only from heterogeneity (different floors gap at
#   different prices), from departed members' and churn fees,
#   and from commitment inside the epoch. It is not magic and
#   this module does not sell it as magic; the numbers are in
#   the council document.
#
# Trust model, exact. Custody: nobody (n-of-n, dead key path).
# Draw correctness: arithmetic every member recomputes before
# signing (verify_epoch_package below is that recomputation,
# secret-free). Price: the cohort oracle tiers, exactly as
# much as the vaults already trust them, no more -- a lying
# attestation that steals the fund is a lying attestation
# that has already settled every vault wrong. Liveness:
# setup needs every member once (a refuser is excluded and
# the epoch re-forms without them, nothing locked yet);
# after funding, draws and dissolution need nobody. Privacy:
# the cohort membership, notionals implied by premiums and
# payout scripts are visible to each other and, on a draw, to
# the chain. That is a real regression against the cohort
# attestation's vault-agnostic privacy, declared, and the
# price of a fund with no custodian.
#
# Honest limits. This is design, motor and regtest evidence,
# not a product: the Rust vault transaction builder now emits
# the v2 fee output (sfd-vault/src/fund_fee.rs, the drivers
# wired, docs/fund-fee-output-v2-wiring-2026-12-17.md), but
# the roll transaction does not yet carry one, so a successor
# funded by a roll rather than a fresh funding transaction
# pays its next epoch only if the epoch re-forms around a
# funding transaction; no transport
# for the setup session exists here; the LP, keeper and
# hedge-provider fee slices are not carried (they are owed to
# named parties, not to a fund, and stay bilateral/ledger);
# the in-kind cents ledger (section 12) has no L1 form at all
# and counts zero, as decided; a fixed pre-signed miner fee
# can be outbid by the fee market, mitigated by CPFP through
# any holder's own draw output, not eliminated; cohort size
# is capped (script and witness weight, setup liveness), so
# scale is many cohorts, and many cohorts means the fund is
# fragmented by maturity -- a crash gaps the cohort that
# matures into it, not the ones that rolled last week.
# Signet/regtest only. No mainnet, no real funds, no token.

import functools
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import amm  # noqa: E402
import bip340  # noqa: E402
import cap_ladder  # noqa: E402
import cohort_attestation as cohort  # noqa: E402
import dlc  # noqa: E402
import insurance  # noqa: E402
import lifecycle  # noqa: E402

FUND_L1_VERSION = 1
INSURED_TERMS_VERSION = 2     # v1 = legacy bilateral vault, no fee output
# n-of-n tapscript: 34 bytes of script and a 64-byte signature
# per member. 64 members is a ~2.2 kB script and a ~6.5 kB
# witness -- far inside consensus and standardness, and already
# past the size at which one absent member per setup is the
# binding constraint rather than bytes.
MAX_MEMBERS = 64
# Taproot dust at the default 3 sat/vB dust relay rate. A draw
# payout below it is not an output anyone can broadcast; it
# stays in the remainder, declared per plan, never invented.
DUST_SATS = 330
SEQUENCE = 0xFFFFFFFE         # locktime binds, no RBF signal
TX_VERSION = 2
_NUMS_DOMAIN = b"sfd-fund-l1-nums-v1\x00"
_ADAPTOR_NONCE_DOMAIN = b"sfd-fund-l1-adaptor-nonce-v1\x00"


class FundL1Error(ValueError):
    pass


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _require_int(name, value, minimum=None):
    if not _is_int(value):
        raise FundL1Error(f"{name} {value!r} is not an integer")
    if minimum is not None and value < minimum:
        raise FundL1Error(f"{name} {value} is below {minimum}")
    return value


# --- Schnorr adaptor signatures (single signer, BIP340) -------
#
# The vaults adaptor-sign under a MuSig2 aggregate in Rust; a
# CHECKSIGADD leaf needs one adaptor signature per member, each
# under the member's own key, which is simpler and needs no
# interactive nonce protocol. Scheme: signer picks k, R0 = kG+T.
# If R0 has even y, R = R0 and the pre-signature s = k + e x is
# completed by ADDING the attestation secret t. If R0 has odd
# y, R = -R0 (BIP340 wants the even point with that x) and
# s = -k + e x is completed by SUBTRACTING t. The adaptor
# signature therefore carries the sign: 32 bytes R_x, 32 bytes
# s, one byte (1 = add t, 0 = subtract t). Verification
# recomputes sG against R -/+ T + eP and is exact; adaptation
# with the wrong secret yields a signature consensus refuses,
# which the regtest rehearsal demonstrates rather than asserts.

def _point_from_compressed(raw):
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != 33 \
            or raw[0] not in (2, 3):
        raise FundL1Error("adaptor point is not compressed secp256k1")
    x = int.from_bytes(raw[1:], "big")
    point = bip340._lift_x(x)
    if point is None:
        raise FundL1Error("adaptor point x is not on the curve")
    if (point[1] % 2 == 0) != (raw[0] == 2):
        point = (point[0], bip340._P - point[1])
    return point


def _neg(point):
    return None if point is None else (point[0], bip340._P - point[1])


@functools.lru_cache(maxsize=None)
def _signer(secret):
    """(even-y scalar, x-only key) for one secret. Cached because
    a setup session signs thousands of draws with one key; the
    process already holds the secret it is signing with."""
    d = bip340._secret_scalar(secret)
    point = bip340._point_mul(d)
    if not bip340._has_even_y(point):
        d = bip340._N - d
    return d, bip340._xonly_bytes(point)


def adaptor_sign(secret, message32, adaptor_point33):
    """One member's adaptor pre-signature over a 32-byte sighash.

    Deterministic nonce bound to the secret, the message and the
    adaptor point (BIP340-style, domain separated): signing the
    same draw twice reproduces the same pre-signature, signing
    any other message or bucket cannot reuse the nonce."""
    if not isinstance(message32, (bytes, bytearray)) \
            or len(message32) != 32:
        raise FundL1Error("message is not 32 bytes")
    d, pub = _signer(bytes(secret))
    t_point = _point_from_compressed(adaptor_point33)
    rand = hashlib.sha256(
        _ADAPTOR_NONCE_DOMAIN + d.to_bytes(32, "big") + pub
        + bytes(message32) + bytes(adaptor_point33)).digest()
    k = int.from_bytes(rand, "big") % bip340._N
    if k == 0:
        raise FundL1Error("adaptor nonce is zero")
    r0 = bip340._point_add(bip340._point_mul(k), t_point)
    if r0 is None:
        raise FundL1Error("adaptor nonce point is infinity")
    if bip340._has_even_y(r0):
        r_point, sign, k_eff = r0, 1, k
    else:
        r_point, sign, k_eff = _neg(r0), 0, bip340._N - k
    r_x = r_point[0].to_bytes(32, "big")
    e = int.from_bytes(bip340._tagged_hash(
        "BIP0340/challenge", r_x + pub + bytes(message32)),
        "big") % bip340._N
    s = (k_eff + e * d) % bip340._N
    return r_x + s.to_bytes(32, "big") + bytes([sign])


def adaptor_verify(xonly32, message32, adaptor_point33, presig):
    """True iff `presig` is this key's adaptor pre-signature over
    this message under this point -- the secret-free check every
    member runs on every other member before funding."""
    try:
        if len(presig) != 65 or presig[64] not in (0, 1) \
                or len(xonly32) != 32 or len(message32) != 32:
            return False
        r_x = int.from_bytes(presig[:32], "big")
        s = int.from_bytes(presig[32:64], "big")
        if r_x >= bip340._P or s >= bip340._N:
            return False
        r_point = bip340._lift_x(r_x)          # even y, BIP340
        pub_point = bip340._lift_x(int.from_bytes(xonly32, "big"))
        if r_point is None or pub_point is None:
            return False
        t_point = _point_from_compressed(adaptor_point33)
        e = int.from_bytes(bip340._tagged_hash(
            "BIP0340/challenge",
            bytes(presig[:32]) + bytes(xonly32) + bytes(message32)),
            "big") % bip340._N
        # add-t form: sG = R - T + eP ; subtract-t: sG = R + T + eP
        base = bip340._point_add(
            r_point, _neg(t_point) if presig[64] == 1 else t_point)
        return bip340._point_mul(s) == bip340._point_add(
            base, bip340._point_mul(e, pub_point))
    except (FundL1Error, ValueError, TypeError):
        return False


def adaptor_adapt(presig, secret_scalar):
    """Complete a pre-signature with the attested secret. Anyone
    holding the public attestation can do this; that is the
    point. A wrong secret produces an invalid signature, never
    a different valid one."""
    if len(presig) != 65 or presig[64] not in (0, 1):
        raise FundL1Error("pre-signature is not 65 bytes with a sign")
    _require_int("attestation secret", secret_scalar, 1)
    if secret_scalar >= bip340._N:
        raise FundL1Error("attestation secret out of range")
    s = int.from_bytes(presig[32:64], "big")
    s = (s + secret_scalar) % bip340._N if presig[64] == 1 \
        else (s - secret_scalar) % bip340._N
    return bytes(presig[:32]) + s.to_bytes(32, "big")


# --- Taproot n-of-n custody ------------------------------------

def nums_internal_xonly():
    """The dead key path: x = SHA256(domain || counter) for the
    first counter that lifts. Nobody knows a secret for it, and
    the derivation is public so nobody has to trust that."""
    counter = 0
    while True:
        x = hashlib.sha256(
            _NUMS_DOMAIN + counter.to_bytes(4, "big")).digest()
        if bip340._lift_x(int.from_bytes(x, "big")) is not None:
            return x
        counter += 1


def _push(data):
    if len(data) < 76:
        return bytes([len(data)]) + data
    if len(data) <= 255:
        return b"\x4c" + bytes([len(data)]) + data
    return b"\x4d" + len(data).to_bytes(2, "little") + data


def _push_int(n):
    if 1 <= n <= 16:
        return bytes([0x50 + n])
    raw = n.to_bytes((n.bit_length() + 8) // 8, "little")
    while len(raw) > 1 and raw[-1] == 0 and not raw[-2] & 0x80:
        raw = raw[:-1]
    return _push(raw)


def n_of_n_script(xonly_keys):
    """<P1> CHECKSIG <P2> CHECKSIGADD ... n NUMEQUAL. Key order
    is the member order of the epoch and is part of its terms;
    duplicate keys refuse (one holder signing twice is one
    holder, and n-of-n over a duplicated key is a lie)."""
    keys = [bytes(k) for k in xonly_keys]
    if not 1 <= len(keys) <= MAX_MEMBERS:
        raise FundL1Error(
            f"cohort of {len(keys)} outside 1..{MAX_MEMBERS}")
    if len(set(keys)) != len(keys) \
            or any(len(k) != 32 for k in keys) \
            or any(bip340._lift_x(int.from_bytes(k, "big")) is None
                   for k in keys):
        raise FundL1Error("member keys are not distinct x-only points")
    script = _push(keys[0]) + b"\xac"                    # CHECKSIG
    for key in keys[1:]:
        script += _push(key) + b"\xba"                   # CHECKSIGADD
    return script + _push_int(len(keys)) + b"\x9c"       # NUMEQUAL


def _varint(n):
    if n < 0xFD:
        return bytes([n])
    if n <= 0xFFFF:
        return b"\xfd" + n.to_bytes(2, "little")
    if n <= 0xFFFFFFFF:
        return b"\xfe" + n.to_bytes(4, "little")
    return b"\xff" + n.to_bytes(8, "little")


def tapleaf_hash(script):
    return bip340._tagged_hash(
        "TapLeaf", b"\xc0" + _varint(len(script)) + script)


def fund_output(xonly_keys):
    """(script_pubkey, leaf_script, control_block) for the fund
    UTXO: NUMS internal key, the n-of-n leaf, nothing else."""
    script = n_of_n_script(xonly_keys)
    internal = nums_internal_xonly()
    tweak = int.from_bytes(bip340._tagged_hash(
        "TapTweak", internal + tapleaf_hash(script)),
        "big") % bip340._N
    q = bip340._point_add(
        bip340._lift_x(int.from_bytes(internal, "big")),
        bip340._point_mul(tweak))
    if q is None:
        raise FundL1Error("tweaked fund key is infinity")
    parity = q[1] % 2
    control = bytes([0xC0 | parity]) + internal
    return b"\x51\x20" + q[0].to_bytes(32, "big"), script, control


# --- Transactions (the small exact subset this design needs) --
#
# A transaction is a dict: version, locktime, inputs (txid hex
# in display order, vout, sequence, and the prevout amount and
# script_pubkey the sighash binds), outputs (amount,
# script_pubkey). Serialization and the BIP341 script-path
# sighash are implemented from the BIPs and proved against real
# consensus in the regtest rehearsal, which is the only proof
# of a sighash worth having.

def _serialize(tx, witnesses=None):
    out = tx["version"].to_bytes(4, "little")
    if witnesses is not None:
        out += b"\x00\x01"
    out += _varint(len(tx["inputs"]))
    for txin in tx["inputs"]:
        out += bytes.fromhex(txin["txid"])[::-1]
        out += txin["vout"].to_bytes(4, "little")
        out += b"\x00"                                   # empty scriptSig
        out += txin["sequence"].to_bytes(4, "little")
    out += _varint(len(tx["outputs"]))
    for txout in tx["outputs"]:
        out += txout["amount"].to_bytes(8, "little")
        out += _varint(len(txout["script_pubkey"])) \
            + txout["script_pubkey"]
    if witnesses is not None:
        for stack in witnesses:
            out += _varint(len(stack))
            for item in stack:
                out += _varint(len(item)) + item
    return out + tx["locktime"].to_bytes(4, "little")


def txid_of(tx):
    """Display-order txid: the non-witness serialization, so it
    is known before anyone signs -- the property the whole
    pre-signed chain (fees, consolidation, draws, refunds)
    stands on."""
    return hashlib.sha256(
        hashlib.sha256(_serialize(tx)).digest()).digest()[::-1].hex()


def serialize_signed(tx, witnesses):
    if len(witnesses) != len(tx["inputs"]):
        raise FundL1Error("one witness stack per input, exactly")
    return _serialize(tx, witnesses).hex()


def tapscript_sighash(tx, input_index, leaf_script):
    """BIP341 SIGHASH_DEFAULT, script path, no annex, no
    OP_CODESEPARATOR. Binds every prevout, amount, script,
    sequence and output: a pre-signed draw cannot be edited
    into a different draw."""
    def sha(raw):
        return hashlib.sha256(raw).digest()
    msg = b"\x00"                                        # hash type
    msg += tx["version"].to_bytes(4, "little")
    msg += tx["locktime"].to_bytes(4, "little")
    msg += sha(b"".join(bytes.fromhex(i["txid"])[::-1]
                        + i["vout"].to_bytes(4, "little")
                        for i in tx["inputs"]))
    msg += sha(b"".join(i["amount"].to_bytes(8, "little")
                        for i in tx["inputs"]))
    msg += sha(b"".join(_varint(len(i["script_pubkey"]))
                        + i["script_pubkey"] for i in tx["inputs"]))
    msg += sha(b"".join(i["sequence"].to_bytes(4, "little")
                        for i in tx["inputs"]))
    msg += sha(b"".join(o["amount"].to_bytes(8, "little")
                        + _varint(len(o["script_pubkey"]))
                        + o["script_pubkey"] for o in tx["outputs"]))
    msg += b"\x02"                                       # ext_flag 1
    msg += input_index.to_bytes(4, "little")
    msg += tapleaf_hash(leaf_script)
    msg += b"\x00"                                       # key version
    msg += (0xFFFFFFFF).to_bytes(4, "little")            # codesep pos
    return bip340._tagged_hash("TapSighash", b"\x00" + msg)


def witness_stack(signatures, leaf_script, control_block):
    """Signatures in member order in, stack out. The first
    CHECKSIG consumes the top item, so member 1's signature is
    last before the script."""
    return list(reversed(signatures)) + [leaf_script, control_block]


# --- Fees: what the v2 fee output carries -----------------------

def epoch_premium_sats(face_cents, p0_cents, leverage_class="2x", *,
                       epoch_seconds, stability_rate_bps=300,
                       new_vault=True, roll_charged=True):
    """The fund slice of one epoch's decided fees for one vault,
    exact, by the ledger's own functions. Returns the breakdown
    and the total the fee output must carry.

    - Mint fee (new vaults only): 10 bp of the user collateral
      (lifecycle.fee_sats), floor-50% direct to the fund plus
      the insurance slice of the other half (amm.split_fee_amount,
      DECISIONS.md section 8) -- the 60% section 30 fixed.
    - Stability: the epoch's accrual on the user collateral at
      the decided rate (insurance.stability_fee_sats), floor
      20% to the fund. The hedge provider's 80% is owed to a
      named party and is not fund money; it stays bilateral.
    - Roll fee: 1 bp of the successor collateral (section 5),
      floor-50% to the fund; the keeper remainder stays with
      the keeper. `roll_charged` is the section-5 ceiling's
      answer for this lineage and epoch, supplied by the
      caller who holds the charge history.
    Redeem fees are deliberately absent: a redeem that has not
    happened cannot be pre-collected, and its fund slice joins
    the NEXT epoch's consolidation as a known UTXO or not at
    all. Declared, not smoothed over."""
    terms = cohort.class_terms(p0_cents, face_cents, leverage_class)
    coll = terms["user_collateral_sats"]
    _require_int("epoch_seconds", epoch_seconds, 1)
    if not _is_int(stability_rate_bps) or not \
            insurance.STABILITY_MIN_BPS <= stability_rate_bps \
            <= insurance.STABILITY_MAX_BPS:
        raise FundL1Error("stability rate outside the decided band")
    mint_fund = 0
    if new_vault:
        fee = lifecycle.fee_sats(coll, lifecycle.MINT_FEE_BPS)
        direct = fee * insurance.FEE_FUND_PERCENT // 100
        mint_fund = direct + amm.split_fee_amount(
            fee - direct)["insurance"]
    stability = insurance.stability_fee_sats(
        coll, stability_rate_bps, epoch_seconds)
    stability_fund = stability * insurance.STABILITY_FUND_PERCENT // 100
    roll_fund = 0
    if roll_charged:
        roll = coll * insurance.ROLL_FEE_BPS // 10_000
        roll_fund = roll * insurance.ROLL_FEE_FUND_PERCENT // 100
    return {"mint_fund_sats": mint_fund,
            "stability_fund_sats": stability_fund,
            "roll_fund_sats": roll_fund,
            "total_sats": mint_fund + stability_fund + roll_fund,
            "user_collateral_sats": coll,
            "total_collateral_sats": terms["total_sats"]}


def insured_terms(face_cents, p0_cents, leverage_class, *,
                  fund_script_pubkey, premium_sats, epoch_id):
    """Versioned insured-vault terms (v2) and the fee output the
    funding transaction must carry beside the collateral.

    v1 vaults have no fee output, settle exactly as before, and
    have no fund claim -- the version is in the terms so no
    builder can silently add or drop the output. The fee output
    pays the epoch's n-of-n fund script directly: there is no
    intermediate address a keeper controls, because an
    intermediate address is a custodian with better marketing."""
    _require_int("premium_sats", premium_sats, 1)
    if premium_sats < DUST_SATS:
        raise FundL1Error(
            f"premium {premium_sats} sats is dust; a vault this "
            "small cannot buy on-chain insurance this epoch and "
            "must be told so, not silently uninsured")
    if not isinstance(epoch_id, str) or not epoch_id:
        raise FundL1Error("epoch_id is not a non-empty string")
    script = bytes(fund_script_pubkey)
    if len(script) != 34 or script[0] != 0x51 or script[1] != 0x20:
        # Shape only, as in insured_vault_id: that the program
        # is the epoch's n-of-n (not one known key) is NOT
        # checked here and remains a named defect of the final
        # adversarial (2026-12-18) until the terms carry the
        # member keys.
        raise FundL1Error("fund script is not a P2TR program")
    terms = cohort.class_terms(p0_cents, face_cents, leverage_class)
    return {"version": INSURED_TERMS_VERSION,
            "kind": "sfd_insured_vault_terms",
            "epoch_id": epoch_id,
            "face_cents": face_cents, "p0_cents": p0_cents,
            "leverage_class": leverage_class,
            "total_collateral_sats": terms["total_sats"],
            "fee_output": {"amount": premium_sats,
                           "script_pubkey": bytes(fund_script_pubkey)}}


def insured_vault_id(vault_id, epoch_id, fund_script_pubkey, *,
                     epoch_seconds, stability_rate_bps, new_vault,
                     roll_charged, premium_total_sats):
    """The insured id, byte for byte the Rust builder's
    (sfd-vault/src/fund_fee.rs `insured_vault_id`): SHA-256
    under the v2 domain over the 32-byte vault id, the
    length-prefixed epoch id, the fund script, the epoch
    length, the stability rate, the new/recurring and roll
    flags and the derived premium total. The vault id itself
    is unchanged -- grids and pins name vaults by it -- so this
    is the identity that separates an insured vault from its
    uninsured twin and from every other epoch, script or rate,
    beside the funding txid no two shapes share. `vault_id` is
    32 bytes or their hex."""
    if isinstance(vault_id, str):
        try:
            vault_id = bytes.fromhex(vault_id)
        except ValueError:
            raise FundL1Error("vault_id is not hex") from None
    if not isinstance(vault_id, (bytes, bytearray)) \
            or len(vault_id) != 32:
        raise FundL1Error("vault_id is not 32 bytes")
    if not isinstance(epoch_id, str) or not epoch_id \
            or len(epoch_id.encode()) > 128 \
            or any(ord(c) < 32 or ord(c) == 127 for c in epoch_id):
        raise FundL1Error(
            "epoch_id is not 1..=128 bytes without control "
            "characters")
    script = bytes(fund_script_pubkey)
    if len(script) != 34 or script[0] != 0x51 or script[1] != 0x20:
        raise FundL1Error("fund script is not a P2TR program")
    _require_int("epoch_seconds", epoch_seconds, 1)
    _require_int("stability_rate_bps", stability_rate_bps, 0)
    _require_int("premium_total_sats", premium_total_sats, 0)
    if not isinstance(new_vault, bool) \
            or not isinstance(roll_charged, bool):
        raise FundL1Error("new_vault/roll_charged are not bools")
    epoch = epoch_id.encode()
    return hashlib.sha256(
        b"sfd-insured-vault-terms-v2\x00" + bytes(vault_id)
        + len(epoch).to_bytes(4, "big") + epoch + script
        + epoch_seconds.to_bytes(8, "big")
        + stability_rate_bps.to_bytes(4, "big")
        + bytes([new_vault, roll_charged])
        + premium_total_sats.to_bytes(8, "big")).hexdigest()


# --- The epoch fund ---------------------------------------------

@dataclass(frozen=True)
class Member:
    member_id: str
    holder_xonly: bytes
    payout_script: bytes
    face_cents: int
    p0_cents: int
    leverage_class: str = "2x"
    premium_sats: int = 0
    # Cumulative fund contributions including this epoch: the
    # dissolution basis. Departed members' money stays in the
    # fund (that is what churn funding means) and a dissolution
    # distributes it over the current members by this basis.
    cumulative_contribution_sats: int = 0

    @property
    def total_collateral_sats(self):
        return cohort.class_terms(
            self.p0_cents, self.face_cents,
            self.leverage_class)["total_sats"]


def _largest_remainder(total, weights):
    """Exact pro-rata: floors plus one sat to the largest exact
    remainders, ties by larger weight then earlier member, so
    the parts sum to `total` and nobody is a full satoshi from
    their exact share (the section-18 discipline, applied to
    money that actually moves)."""
    weight_sum = sum(weights)
    if total == 0 or weight_sum == 0:
        return [0] * len(weights)
    floors = [total * w // weight_sum for w in weights]
    residual = total - sum(floors)
    order = sorted(range(len(weights)),
                   key=lambda i: (-(total * weights[i] % weight_sum),
                                  -weights[i], i))
    for i in order[:residual]:
        floors[i] += 1
    return floors


@dataclass
class EpochFund:
    currency: str
    maturity: int
    members: tuple
    fund_sats: int
    draw_fee_sats: int
    refund_fee_sats: int
    refund_locktime: int
    epoch_id: str = "epoch"
    _output: tuple = field(default=None, repr=False)

    def __post_init__(self):
        if self.currency not in cohort.CURRENCIES:
            raise FundL1Error(f"unknown currency {self.currency!r}")
        _require_int("maturity", self.maturity, 1)
        _require_int("fund_sats", self.fund_sats, 1)
        _require_int("draw_fee_sats", self.draw_fee_sats, 1)
        _require_int("refund_fee_sats", self.refund_fee_sats, 1)
        _require_int("refund_locktime", self.refund_locktime, 1)
        if self.refund_locktime <= self.maturity:
            raise FundL1Error(
                "dissolution must lock past maturity; a refund "
                "that races the draw is a bank run with a script")
        if self.fund_sats <= max(self.draw_fee_sats,
                                self.refund_fee_sats):
            raise FundL1Error("fund does not cover its own miner fee")
        members = tuple(self.members)
        if not 1 <= len(members) <= MAX_MEMBERS:
            raise FundL1Error("cohort size outside the cap")
        if len({m.member_id for m in members}) != len(members):
            raise FundL1Error("duplicate member id")
        for m in members:
            _require_int("face_cents", m.face_cents, 1)
            _require_int("p0_cents", m.p0_cents, 1)
            _require_int("premium_sats", m.premium_sats, 0)
            _require_int("cumulative_contribution_sats",
                         m.cumulative_contribution_sats, 0)
            cohort.require_leverage_class(m.leverage_class)
            script = bytes(m.payout_script)
            if len(script) not in (22, 34) or script[0] not in (0, 0x51) \
                    or script[1] != len(script) - 2:
                raise FundL1Error(
                    f"member {m.member_id} payout script is not a "
                    "witness v0/v1 program")
            m.total_collateral_sats      # class terms must exist
        object.__setattr__(self, "members", members)
        self._output = fund_output([m.holder_xonly for m in members])

    @property
    def script_pubkey(self):
        return self._output[0]

    @property
    def leaf_script(self):
        return self._output[1]

    @property
    def control_block(self):
        return self._output[2]

    @property
    def supply_cents(self):
        return sum(m.face_cents for m in self.members)

    # -- cap, at the only place it can bind ----------------------

    def check_cap(self, ladder, *, other_insured_supply_usd_cents,
                  cohort_supply_usd_cents, fund_usd_cents):
        """True iff this cohort may form: insured supply including
        it fits cap_ladder's effective cap (DECISIONS.md section
        24), the fund figure derived by the caller from the
        actual fund UTXO at the attested price, never asserted
        from a ledger the chain cannot see. Uninsured bilateral
        supply is not an input because it is not knowable; the
        cap binds the club, and the club is what the fund
        insures."""
        return ladder.check_mint(
            self.currency, other_insured_supply_usd_cents,
            cohort_supply_usd_cents, fund_usd_cents=fund_usd_cents)

    # -- draws ----------------------------------------------------

    def shortfalls_at(self, price_cents):
        """Section-19 gap shortfall per member at one price, by
        the ledger's own function: owed, the 50 bp deductible,
        the whole collateral already the holder's."""
        return [insurance.gap_obligation_sats(
                    m.face_cents, price_cents,
                    m.total_collateral_sats)[2]
                for m in self.members]

    def draw_buckets(self):
        """Every cohort bucket whose representative leaves any
        member short. Shortfall is monotone in price, so this is
        a prefix of the table: from the deepest bucket to the
        last one below the highest member floor. Enumerated
        whole, like the vault tails -- a draw table with a hole
        is a crash in which the fund watches."""
        highest_floor = max(
            m.p0_cents // cohort.FLOOR_DIVISOR[m.leverage_class]
            for m in self.members)
        top = min(cohort.MAX_BUCKET,
                  cohort.bucket_for_price(max(1, highest_floor)) + 2)
        buckets = []
        for bucket in range(top, -1, -1):
            price = cohort.bucket_representative_cents(bucket)
            if any(self.shortfalls_at(price)) and any(
                    self.draw_plan(bucket)["payouts_sats"]):
                buckets.append(bucket)
        # A bucket whose every payout is dust is not in the
        # table: its money stays for the dissolution. That is a
        # declared dust boundary at the shallow edge, not a hole
        # in the crash -- deeper buckets only owe more.
        return sorted(buckets)

    def draw_plan(self, bucket):
        """The exact money of one bucket's draw, before any
        transaction exists: shortfalls, the pro-rata haircut
        when the fund is short, dust declared, remainder,
        conservation to the satoshi."""
        price = cohort.bucket_representative_cents(bucket)
        shortfalls = self.shortfalls_at(price)
        total_short = sum(shortfalls)
        if total_short == 0:
            raise FundL1Error(
                f"bucket {bucket} leaves nobody short; no draw "
                "is signed for a price that owes nothing")
        available = self.fund_sats - self.draw_fee_sats
        covered = min(available, total_short)
        payouts = _largest_remainder(covered, shortfalls)
        dust = [p if 0 < p < DUST_SATS else 0 for p in payouts]
        payouts = [0 if d else p for p, d in zip(payouts, dust)]
        remainder = self.fund_sats - self.draw_fee_sats - sum(payouts)
        miner_fee = self.draw_fee_sats
        if 0 < remainder < DUST_SATS:
            miner_fee += remainder
            remainder = 0
        return {"bucket": bucket, "price_cents": price,
                "shortfalls_sats": shortfalls,
                "total_shortfall_sats": total_short,
                "payouts_sats": payouts,
                "dust_withheld_sats": dust,
                "uncovered_sats": total_short - covered,
                "remainder_sats": remainder,
                "miner_fee_sats": miner_fee}

    def draw_tx(self, fund_outpoint, bucket, locktime):
        """One bucket's draw transaction spending the fund UTXO.
        Locktime mirrors the vault tier (maturity for stress,
        maturity + 3,600 for normal) so a draw can never settle
        a window the vaults themselves have not reached."""
        plan = self.draw_plan(bucket)
        if not any(plan["payouts_sats"]):
            raise FundL1Error(
                "every payout is dust; this bucket's money stays "
                "for the dissolution, declared, not burned as fee")
        outputs = [{"amount": amount,
                    "script_pubkey": bytes(m.payout_script)}
                   for m, amount in zip(self.members,
                                        plan["payouts_sats"])
                   if amount]
        if plan["remainder_sats"]:
            outputs.append({"amount": plan["remainder_sats"],
                            "script_pubkey": self.script_pubkey})
        tx = {"version": TX_VERSION, "locktime": locktime,
              "inputs": [{"txid": fund_outpoint[0],
                          "vout": fund_outpoint[1],
                          "sequence": SEQUENCE,
                          "amount": self.fund_sats,
                          "script_pubkey": self.script_pubkey}],
              "outputs": outputs}
        return tx, plan

    def dissolution_tx(self, outpoint, amount_sats):
        """The timelocked fallback for the fund UTXO or for a
        draw's remainder: pro-rata by cumulative contributions,
        exact, dust to the miner fee and declared in the plan
        the caller can recompute. Anyone may broadcast it after
        the locktime; before it, consensus refuses."""
        weights = [m.cumulative_contribution_sats
                   for m in self.members]
        if not any(weights):
            weights = [m.face_cents for m in self.members]
        available = amount_sats - self.refund_fee_sats
        if available <= 0:
            raise FundL1Error("dissolution amount under its fee")
        payouts = _largest_remainder(available, weights)
        payouts = [p if p >= DUST_SATS else 0 for p in payouts]
        if not any(payouts):
            raise FundL1Error("every dissolution payout is dust")
        tx = {"version": TX_VERSION, "locktime": self.refund_locktime,
              "inputs": [{"txid": outpoint[0], "vout": outpoint[1],
                          "sequence": SEQUENCE,
                          "amount": amount_sats,
                          "script_pubkey": self.script_pubkey}],
              "outputs": [{"amount": amount,
                           "script_pubkey": bytes(m.payout_script)}
                          for m, amount in zip(self.members, payouts)
                          if amount]}
        return tx, payouts

    def consolidation_tx(self, fee_outpoints, miner_fee_sats):
        """Fee outputs (and carryover) into the single fund UTXO.
        Every input is already under the n-of-n script -- the v2
        fee output pays it directly -- so every member signs
        every input in the setup session, before broadcast, and
        the fund txid is known while the draws are signed.
        `fee_outpoints` is [(txid, vout, amount), ...] and the
        amounts must sum to the fund plus the miner fee,
        exactly: a consolidation that quietly shaves the fund
        refuses here, not on chain."""
        _require_int("miner_fee_sats", miner_fee_sats, 0)
        if len({(t, v) for t, v, _a in fee_outpoints}) \
                != len(fee_outpoints) or not fee_outpoints:
            raise FundL1Error(
                "consolidation inputs are empty or repeat an "
                "outpoint; a fee counted twice is not a fund")
        if sum(amount for _t, _v, amount in fee_outpoints) \
                != self.fund_sats + miner_fee_sats:
            raise FundL1Error(
                "fee UTXOs do not sum to the fund plus its "
                "consolidation fee, exactly")
        return {"version": TX_VERSION, "locktime": 0,
                "inputs": [{"txid": txid, "vout": vout,
                            "sequence": SEQUENCE, "amount": amount,
                            "script_pubkey": self.script_pubkey}
                           for txid, vout, amount in fee_outpoints],
                "outputs": [{"amount": self.fund_sats,
                             "script_pubkey": self.script_pubkey}]}

    # -- signing session -------------------------------------------

    def sign_draw(self, secret, fund_outpoint, bucket, locktime,
                  adaptor_point33):
        tx, _plan = self.draw_tx(fund_outpoint, bucket, locktime)
        return adaptor_sign(secret,
                            tapscript_sighash(tx, 0, self.leaf_script),
                            adaptor_point33)

    def sign_plain(self, secret, tx, input_index=0):
        """A member's plain signature (consolidation, dissolution).
        Deterministic BIP340 (zero aux) so a re-run of the setup
        session reproduces the package byte for byte."""
        return bip340.schnorr_sign(
            bytes(secret),
            tapscript_sighash(tx, input_index, self.leaf_script),
            aux_rand=b"\x00" * 32)


_VERIFIED_ANNOUNCEMENTS = set()


def bucket_adaptor(announcement, bucket):
    """The cohort bucket's adaptor point, compressed bytes: the
    same point the vault CETs encrypt under. The announcement is
    verified in full once per fingerprint (a setup session asks
    for thousands of buckets of one announcement, and re-verifying
    its signature per bucket is most of the cost); the point
    arithmetic is cohort.bucket_adaptor_point's, and a test locks
    the two equal."""
    fingerprint = hashlib.sha256(json.dumps(
        announcement, sort_keys=True).encode()).digest()
    if fingerprint not in _VERIFIED_ANNOUNCEMENTS:
        failures = cohort.verify_announcement(announcement)
        if failures:
            raise FundL1Error(f"unusable announcement: {failures}")
        _VERIFIED_ANNOUNCEMENTS.add(fingerprint)
    message = cohort.bucket_message(
        announcement["event_id"], announcement["currency"],
        announcement["maturity"], bucket)
    e = dlc.outcome_challenge(announcement, message)
    point = bip340._point_add(
        dlc._parse_even_pubkey(announcement["nonce_pubkey"]),
        bip340._point_mul(
            e, dlc._parse_even_pubkey(announcement["oracle_pubkey"])))
    if point is None:
        raise FundL1Error("outcome point is infinity")
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    return prefix + point[0].to_bytes(32, "big")


def verify_epoch_package(fund, fund_outpoint, tiers, package):
    """The secret-free recomputation every member runs before
    funding anything. `tiers` is [(name, announcement,
    locktime), ...]; `package` maps (tier, bucket) to the list
    of member pre-signatures, plus "dissolution" to the plain
    signatures over the fund dissolution.

    Refuses, by name: a missing or extra bucket (a hole in the
    table, or a draw for a price that owes nothing), a
    pre-signature that is not that member's over that exact
    transaction under that exact bucket point, a dissolution
    signature that does not verify. What it cannot check is
    stated: that the fund UTXO will exist (the chain will say),
    and that the oracle will attest honestly (the vaults carry
    the identical trust)."""
    failures = []
    buckets = fund.draw_buckets()
    for name, announcement, locktime in tiers:
        signed = {key[1] for key in package
                  if isinstance(key, tuple) and len(key) == 2
                  and key[0] == name and _is_int(key[1])}
        if signed != set(buckets):
            failures.append(
                f"tier {name}: signed buckets are not the draw "
                f"table (missing {sorted(set(buckets) - signed)[:5]}, "
                f"extra {sorted(signed - set(buckets))[:5]})")
            continue
        for bucket in buckets:
            tx, _plan = fund.draw_tx(fund_outpoint, bucket, locktime)
            sighash = tapscript_sighash(tx, 0, fund.leaf_script)
            point = bucket_adaptor(announcement, bucket)
            presigs = package[(name, bucket)]
            if len(presigs) != len(fund.members):
                failures.append(
                    f"tier {name} bucket {bucket}: "
                    f"{len(presigs)} pre-signatures for "
                    f"{len(fund.members)} members")
                continue
            for member, presig in zip(fund.members, presigs):
                if not adaptor_verify(member.holder_xonly, sighash,
                                      point, presig):
                    failures.append(
                        f"tier {name} bucket {bucket}: member "
                        f"{member.member_id} pre-signature does "
                        "not verify")
    dissolution, _payouts = fund.dissolution_tx(
        fund_outpoint, fund.fund_sats)
    sighash = tapscript_sighash(dissolution, 0, fund.leaf_script)
    signatures = package.get("dissolution", [])
    if len(signatures) != len(fund.members):
        failures.append("dissolution is not signed by every member")
    else:
        for member, sig in zip(fund.members, signatures):
            if not bip340.schnorr_verify(member.holder_xonly,
                                         sighash, sig):
                failures.append(
                    f"dissolution: member {member.member_id} "
                    "signature does not verify")
    return failures
