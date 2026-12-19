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
# Final-adversarial fixes (2026-12-18, H2-H5/M1-M3/M6; record
# docs/fund-final-fixes-2026-12-18.md). A member with no premium
# is not a member; cumulative contributions are current fund
# ownership shares and sum to the fund exactly, so an inflated
# history is zero-sum against the other members, never free;
# verify_epoch_package binds the real per-member premium (fee
# slices plus a risk surcharge by class and distance to the
# floor), the consolidation that proves who paid, the cap, the
# currency and maturity, and a pre-signed dissolution for every
# draw remainder. Dissolution locks a named grace past the
# normal-tier draw, never races it. Dust shares are reallocated
# to the members who can be paid, declared, so the deepest
# crash still has a draw. The base epoch is MATURITY-ONLY cover:
# an early exit forfeits it, printed in the insured terms.
# Early cover exists only as the opt-in parametric checkpoint
# tranche at the end of this module (its own UTXO, coarse digit-
# prefix bands, basis risk declared) -- never silently included.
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
# H3: the normal-tier draw is final at maturity + 3,600; a
# dissolution must wait that plus a real broadcast/confirmation
# window (fee-market congestion, a keeper down for a weekend),
# not one second. Seven days, named, so a council can move it
# in one place.
NORMAL_DRAW_DELAY_SECONDS = 3_600
DISSOLUTION_GRACE_SECONDS = 7 * 86_400
# M2: the premium band is the union of the legacy governance
# rate [100, 800] and the wired funding curve, whose capped
# kink reaches 1,200 bp at full utilisation (funding_curve.py).
# The insurance journal's legacy forgery bound is NOT widened;
# this is only what an epoch may price.
PREMIUM_RATE_MIN_BPS = 100
PREMIUM_RATE_MAX_BPS = 1_200
# M6 risk surcharge: 5%/yr of a stress proxy (mean gap shortfall
# at 60/50/40/30/20% of the epoch reference price), scaled by
# epoch length; +50% when the parametric early tranche is bought
# (path risk is strictly more risk). A declared parameter, not
# an actuarial claim: no loss history exists to calibrate it.
RISK_STRESS_PERCENTS = (60, 50, 40, 30, 20)
RISK_SURCHARGE_BPS_PER_YEAR = 500
EARLY_SURCHARGE_PERCENT = 50
# H5 early tranche bands: 16 cohort buckets (a 5-digit base-4
# prefix), about 8% of price. Finer bands multiply pre-signed
# draws per checkpoint; the record prices the counts.
EARLY_BAND_BUCKETS = 16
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
            PREMIUM_RATE_MIN_BPS <= stability_rate_bps \
            <= PREMIUM_RATE_MAX_BPS:
        raise FundL1Error(
            "stability rate outside the premium band "
            f"[{PREMIUM_RATE_MIN_BPS}, {PREMIUM_RATE_MAX_BPS}] "
            "(legacy governance floor to the funding curve cap)")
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


def risk_surcharge_sats(face_cents, p0_cents, leverage_class="2x", *,
                        reference_price_cents, epoch_seconds,
                        early_cover=False):
    """M6: the part of the premium that prices risk, not
    collateral. The fee slices alone charge a 1.5x vault its 2x
    twin's premium and a high-P0 vault LESS than a low-P0 one of
    the same face (smaller collateral, closer floor) -- a subsidy
    to exactly the vaults that gap together. The surcharge reads
    the member's own gap shortfall at stress prices under the
    epoch's reference price (the price at formation, without
    which "distance to floor" means nothing), so class and P0
    both enter through the shortfall itself, no table of fudge
    factors. Worked numbers in the fixes record: at a 9,000,000
    reference, one week, US$ 10,000 face, 2x at P0 9,000,000 pays
    more than its 1.5x twin and less than a 2x entered at
    12,000,000. 5%/yr of the stress proxy is a declared council
    parameter, not calibrated actuarial science; what is proved
    here is the ordering and the arithmetic, not the level."""
    _require_int("reference_price_cents", reference_price_cents, 1)
    _require_int("epoch_seconds", epoch_seconds, 1)
    total = cohort.class_terms(p0_cents, face_cents,
                               leverage_class)["total_sats"]
    proxy = sum(insurance.gap_obligation_sats(
                    face_cents,
                    max(1, reference_price_cents * pct // 100),
                    total)[2]
                for pct in RISK_STRESS_PERCENTS) // len(RISK_STRESS_PERCENTS)
    surcharge = (proxy * RISK_SURCHARGE_BPS_PER_YEAR * epoch_seconds
                 // (10_000 * insurance.SECONDS_PER_YEAR))
    if early_cover:
        surcharge += surcharge * EARLY_SURCHARGE_PERCENT // 100
    return {"stress_proxy_sats": proxy, "surcharge_sats": surcharge}


def member_contribution_sats(face_cents, p0_cents,
                             leverage_class="2x", *, epoch_seconds,
                             stability_rate_bps=300, new_vault=True,
                             roll_charged=True,
                             reference_price_cents,
                             early_cover=False):
    """What one member actually pays into one epoch: the fee-
    slice premium the v2 fee output carries (Rust-identical) plus
    the risk surcharge, which rides as its own consolidation
    input to the n-of-n script, so the funding transaction shape
    does not change. `total_sats` is the Member.premium_sats
    verify_epoch_package requires, satoshi for satoshi."""
    base = epoch_premium_sats(
        face_cents, p0_cents, leverage_class,
        epoch_seconds=epoch_seconds,
        stability_rate_bps=stability_rate_bps, new_vault=new_vault,
        roll_charged=roll_charged)
    risk = risk_surcharge_sats(
        face_cents, p0_cents, leverage_class,
        reference_price_cents=reference_price_cents,
        epoch_seconds=epoch_seconds, early_cover=early_cover)
    return {"base_premium_sats": base["total_sats"],
            "base": base, **risk,
            "total_sats": base["total_sats"] + risk["surcharge_sats"]}


def min_miner_fee_sats(n_members, n_outputs=None):
    """One sat/vB over the estimated vsize of an n-of-n spend
    (M1's related hole: a 1-satoshi fee on a 64-member leaf is a
    pre-signed draw that will never relay). An estimate, declared
    as one -- the fee market can still outbid it, CPFP is the
    mitigation -- but a fee below relay is refused at formation."""
    outputs = n_members + 1 if n_outputs is None else n_outputs
    witness = n_members * 65 + (34 * n_members + 10) + 40
    return 11 + 41 + 43 * outputs + (witness + 3) // 4


def insured_terms(face_cents, p0_cents, leverage_class, *,
                  member_xonly_keys=None, fund_script_pubkey=None,
                  premium_sats, epoch_id, early_cover=False):
    """Versioned insured-vault terms (v2) and the fee output the
    funding transaction must carry beside the collateral.

    v1 vaults have no fee output, settle exactly as before, and
    have no fund claim -- the version is in the terms so no
    builder can silently add or drop the output. The fee output
    pays the epoch's n-of-n fund script directly: there is no
    intermediate address a keeper controls, because an
    intermediate address is a custodian with better marketing.

    M3 (2026-12-18): the terms CARRY the member keys and the
    n-of-n leaf hash, and the script is derived here from those
    keys -- a caller-supplied script is accepted only if it is
    byte-identical to the derived one. A P2TR program over one
    known key has the fund's shape and a key path that spends
    the premium; shape was never custody. Anyone holding the
    terms can re-derive the leaf, its hash and the script.

    H5, printed where the premium is sold: the base epoch is
    maturity-only cover. `cover` says so in the terms record;
    early cover is the separate parametric tranche, bought
    explicitly (early_cover=True prices its surcharge), never
    implied."""
    _require_int("premium_sats", premium_sats, 1)
    if premium_sats < DUST_SATS:
        raise FundL1Error(
            f"premium {premium_sats} sats is dust; a vault this "
            "small cannot buy on-chain insurance this epoch and "
            "must be told so, not silently uninsured")
    if not isinstance(epoch_id, str) or not epoch_id:
        raise FundL1Error("epoch_id is not a non-empty string")
    if not member_xonly_keys:
        raise FundL1Error(
            "insured terms must carry the epoch member keys; a "
            "bare fund script cannot be distinguished from one "
            "known key with a spendable key path (M3)")
    keys = [bytes(k) for k in member_xonly_keys]
    script, leaf, _control = fund_output(keys)
    if fund_script_pubkey is not None \
            and bytes(fund_script_pubkey) != script:
        raise FundL1Error(
            "fund script is not the NUMS + n-of-n output derived "
            "from the member keys in the terms; refusing a "
            "script somebody may hold the key to")
    terms = cohort.class_terms(p0_cents, face_cents, leverage_class)
    return {"version": INSURED_TERMS_VERSION,
            "kind": "sfd_insured_vault_terms",
            "epoch_id": epoch_id,
            "face_cents": face_cents, "p0_cents": p0_cents,
            "leverage_class": leverage_class,
            "total_collateral_sats": terms["total_sats"],
            "member_xonly_keys": [k.hex() for k in keys],
            "fund_leaf_hash": tapleaf_hash(leaf).hex(),
            "cover": ("maturity_plus_parametric_early_tranche"
                      if early_cover else
                      "maturity_only_early_exit_forfeits_cover"),
            "fee_output": {"amount": premium_sats,
                           "script_pubkey": script}}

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


def _pay_above_dust(total, weights):
    """M1: pro-rata that can actually be broadcast. Shares under
    dust are not withheld into a remainder the short members
    never see: members whose share cannot exist as an output are
    skipped, declared, and their satoshis are reallocated
    pro-rata to the members who can be paid, iterated to a fixed
    point. If `total` is at least dust and anyone is owed, at
    least the largest claim is paid -- the deepest crash, where
    a thin fund splits under dust for everyone, keeps a draw
    instead of a hole. Returns (payouts, skipped_initial_shares);
    the skip is a declared unfairness of dust, not a silent one:
    a skipped member's claim was real and the chain cannot pay
    it at this fund size."""
    initial = _largest_remainder(total, weights)
    if total < DUST_SATS or not any(weights):
        return [0] * len(weights), initial
    eligible = [i for i, w in enumerate(weights) if w > 0]
    while eligible:
        shares = _largest_remainder(
            total, [weights[i] for i in eligible])
        keep = [i for i, share in zip(eligible, shares, strict=True)
                if share >= DUST_SATS]
        if len(keep) == len(eligible):
            payouts = [0] * len(weights)
            for i, share in zip(eligible, shares, strict=True):
                payouts[i] = share
            skipped = [initial[i] if payouts[i] == 0 else 0
                       for i in range(len(weights))]
            return payouts, skipped
        # Drop only the smallest claim and re-split: dropping
        # everyone under dust at once would hand a thin fund to
        # one member when three could have been paid.
        smallest = min(eligible, key=lambda i: (weights[i], -i))
        eligible = [i for i in eligible if i != smallest]
    return [0] * len(weights), initial


def _shortfalls(members, price_cents):
    return [insurance.gap_obligation_sats(
                m.face_cents, price_cents,
                m.total_collateral_sats)[2] for m in members]


def _draw_money(members, fund_sats, draw_fee_sats, refund_fee_sats,
                price_cents, shortfalls=None):
    """The exact money of one draw, shared by the maturity table
    and the early tranche: pro-rata haircut, dust reallocated and
    declared, remainder, conservation to the satoshi. A remainder
    too small to dissolve (under refund fee plus dust) is swept
    to the largest payout and declared, never left as an n-of-n
    UTXO no pre-signed transaction can spend (H4's edge) and
    never silently burned as miner fee."""
    shortfalls = _shortfalls(members, price_cents) \
        if shortfalls is None else shortfalls
    total_short = sum(shortfalls)
    available = fund_sats - draw_fee_sats
    covered = min(available, total_short)
    payouts, dust = _pay_above_dust(covered, shortfalls)
    remainder = fund_sats - draw_fee_sats - sum(payouts)
    swept = 0
    if 0 < remainder < refund_fee_sats + DUST_SATS and any(payouts):
        swept = remainder
        payouts[payouts.index(max(payouts))] += remainder
        remainder = 0
    return {"price_cents": price_cents,
            "shortfalls_sats": shortfalls,
            "total_shortfall_sats": total_short,
            "payouts_sats": payouts,
            "dust_withheld_sats": dust,
            "dust_skipped_sats": dust,
            "uncovered_sats": total_short - covered,
            "remainder_sats": remainder,
            "remainder_swept_sats": swept,
            "miner_fee_sats": draw_fee_sats}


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
        earliest = (self.maturity + NORMAL_DRAW_DELAY_SECONDS
                    + DISSOLUTION_GRACE_SECONDS)
        if self.refund_locktime < earliest:
            raise FundL1Error(
                "dissolution must lock at least the normal-tier "
                f"draw (maturity + {NORMAL_DRAW_DELAY_SECONDS}s) "
                f"plus the {DISSOLUTION_GRACE_SECONDS}s grace "
                "window; a refund that races the draw is a bank "
                "run with a script (H3)")
        if self.fund_sats <= max(self.draw_fee_sats,
                                self.refund_fee_sats):
            raise FundL1Error("fund does not cover its own miner fee")
        members = tuple(self.members)
        if not 2 <= len(members) <= MAX_MEMBERS:
            raise FundL1Error(
                "an epoch fund is a mutual: 2.."
                f"{MAX_MEMBERS} members, not {len(members)}")
        floor_fee = min_miner_fee_sats(len(members))
        if min(self.draw_fee_sats, self.refund_fee_sats) < floor_fee:
            raise FundL1Error(
                f"miner fee below relay for a {len(members)}-member "
                f"n-of-n spend (floor {floor_fee} sats at 1 sat/vB); "
                "a pre-signed draw that will never relay is not cover")
        if len({m.member_id for m in members}) != len(members):
            raise FundL1Error("duplicate member id")
        for m in members:
            _require_int("face_cents", m.face_cents, 1)
            _require_int("p0_cents", m.p0_cents, 1)
            _require_int("premium_sats", m.premium_sats, 1)
            _require_int("cumulative_contribution_sats",
                         m.cumulative_contribution_sats, 1)
            if m.cumulative_contribution_sats < m.premium_sats:
                raise FundL1Error(
                    f"member {m.member_id} cumulative share is "
                    "under this epoch's premium; a ghost with a "
                    "claim and no money in is refused (H2)")
            cohort.require_leverage_class(m.leverage_class)
            script = bytes(m.payout_script)
            if len(script) not in (22, 34) or script[0] not in (0, 0x51) \
                    or script[1] != len(script) - 2:
                raise FundL1Error(
                    f"member {m.member_id} payout script is not a "
                    "witness v0/v1 program")
            m.total_collateral_sats      # class terms must exist
        if sum(m.cumulative_contribution_sats for m in members) \
                != self.fund_sats:
            raise FundL1Error(
                "cumulative contributions are current fund "
                "ownership shares (carryover share plus this "
                "epoch's premium, departed money redistributed "
                "at rollover) and must sum to the fund exactly; "
                "an invented history is zero-sum against the "
                "other members, never free (H2)")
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
        # M1: dust shares reallocate (_pay_above_dust), so a
        # bucket leaves the table only when the covered amount
        # itself is under dust -- the shallow edge where the
        # whole shortfall cannot exist as an output. The old
        # comment here ("deeper buckets only owe more") was
        # false: owing more split a thin fund under dust for
        # everyone and 2,596 deep buckets had no draw at all.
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
        return _draw_money(self.members, self.fund_sats,
                           self.draw_fee_sats, self.refund_fee_sats,
                           price, shortfalls) | {"bucket": bucket}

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
                                        plan["payouts_sats"], strict=True)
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
        available = amount_sats - self.refund_fee_sats
        if available < DUST_SATS:
            raise FundL1Error(
                "dissolution amount under its fee plus dust")
        # M1: dust shares reallocate to members who can be paid;
        # the stated fee is the whole fee, never fee plus silent
        # dust to the miner.
        payouts, _skipped = _pay_above_dust(available, weights)
        tx = {"version": TX_VERSION, "locktime": self.refund_locktime,
              "inputs": [{"txid": outpoint[0], "vout": outpoint[1],
                          "sequence": SEQUENCE,
                          "amount": amount_sats,
                          "script_pubkey": self.script_pubkey}],
              "outputs": [{"amount": amount,
                           "script_pubkey": bytes(m.payout_script)}
                          for m, amount in zip(self.members, payouts, strict=True)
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


def _verify_signatures(fund, tx, signatures, what, failures,
                       input_index=0):
    if not isinstance(signatures, (list, tuple)) \
            or len(signatures) != len(fund.members):
        failures.append(f"{what} is not signed by every member")
        return
    sighash = tapscript_sighash(tx, input_index, fund.leaf_script)
    for member, sig in zip(fund.members, signatures, strict=True):
        if not bip340.schnorr_verify(member.holder_xonly,
                                     sighash, sig):
            failures.append(
                f"{what}: member {member.member_id} signature "
                "does not verify")


def _verify_epoch_terms(fund, fund_outpoint, package, terms,
                        failures):
    """H2: everything the draw arithmetic alone cannot prove.
    `terms` is the epoch record every member holds:

      epoch_seconds, stability_rate_bps, reference_price_cents,
      early_cover (bool),
      members: {id: {new_vault, roll_charged,
                     contribution_outpoints: [(txid, vout, sats)]}},
      carryover_outpoint ((txid, vout) or None), carryover_sats,
      consolidation_fee_sats,
      cap: {ladder, other_insured_supply_usd_cents,
            cohort_supply_usd_cents, fund_usd_cents}

    Checked, by name: each member's premium is the real derived
    contribution (fee slices plus risk surcharge) for their own
    face/P0/class/flags -- a premium of zero, a shaved premium
    and a premium priced for another vault all fail here, and
    the constructor already refuses a member with no money in;
    the contribution UTXOs sum to that premium; the carryover is
    exactly fund minus premiums plus the consolidation fee (the
    cumulative shares, which sum to the fund, are therefore
    proved by the money: carryover share plus premium, zero-sum
    across members); the consolidation recomputes to the fund
    outpoint the draws spend and is signed by every member on
    every input; and the cohort forms under the cap, the fund
    figure re-derived from the fund UTXO at the reference price
    for USD rather than asserted."""
    if not isinstance(terms, dict):
        failures.append(
            "epoch terms missing: premiums, consolidation and "
            "cap are not verified, and draws alone do not prove "
            "anyone paid (H2)")
        return
    try:
        inputs = []
        for m in fund.members:
            record = terms["members"][m.member_id]
            due = member_contribution_sats(
                m.face_cents, m.p0_cents, m.leverage_class,
                epoch_seconds=terms["epoch_seconds"],
                stability_rate_bps=terms["stability_rate_bps"],
                new_vault=record["new_vault"],
                roll_charged=record["roll_charged"],
                reference_price_cents=terms["reference_price_cents"],
                early_cover=bool(terms.get("early_cover")))
            if m.premium_sats != due["total_sats"]:
                failures.append(
                    f"member {m.member_id} premium "
                    f"{m.premium_sats} is not the derived "
                    f"contribution {due['total_sats']} (base "
                    f"{due['base_premium_sats']} + risk surcharge "
                    f"{due['surcharge_sats']})")
            outpoints = [tuple(o) for o in
                         record["contribution_outpoints"]]
            if sum(o[2] for o in outpoints) != m.premium_sats \
                    or any(o[2] < DUST_SATS for o in outpoints) \
                    or not outpoints:
                failures.append(
                    f"member {m.member_id} contribution UTXOs do "
                    "not sum to the premium in non-dust outputs")
            inputs.extend(outpoints)
        carryover = terms["carryover_sats"]
        expected = (fund.fund_sats
                    - sum(m.premium_sats for m in fund.members)
                    + terms["consolidation_fee_sats"])
        if carryover != expected or carryover < 0:
            failures.append(
                f"carryover {carryover} is not fund minus "
                f"premiums plus consolidation fee ({expected}); "
                "the fund contains money nobody accounted for")
        if carryover:
            if not terms.get("carryover_outpoint"):
                failures.append("carryover has no outpoint")
            else:
                txid, vout = terms["carryover_outpoint"]
                inputs.append((txid, vout, carryover))
        elif terms.get("carryover_outpoint"):
            failures.append("a carryover outpoint for zero carryover")
        if not failures:
            tx = fund.consolidation_tx(
                inputs, terms["consolidation_fee_sats"])
            if (txid_of(tx), 0) != tuple(fund_outpoint):
                failures.append(
                    "the consolidation does not recompute to the "
                    "fund outpoint the draws spend")
            signed = package.get("consolidation", [])
            if len(signed) != len(inputs):
                failures.append(
                    "consolidation signatures are not one set per "
                    "input")
            else:
                for i, signatures in enumerate(signed):
                    _verify_signatures(
                        fund, tx, signatures,
                        f"consolidation input {i}", failures,
                        input_index=i)
        cap = terms["cap"]
        if fund.currency == "USD":
            if cap["cohort_supply_usd_cents"] != fund.supply_cents:
                failures.append(
                    "cap cohort supply is not the members' face sum")
            if cap["fund_usd_cents"] != (fund.fund_sats
                    * terms["reference_price_cents"] // 100_000_000):
                failures.append(
                    "cap fund figure is not the fund UTXO at the "
                    "reference price")
        if not fund.check_cap(
                cap["ladder"],
                other_insured_supply_usd_cents=
                cap["other_insured_supply_usd_cents"],
                cohort_supply_usd_cents=
                cap["cohort_supply_usd_cents"],
                fund_usd_cents=cap["fund_usd_cents"]):
            failures.append("the cohort does not form under the cap")
    except (KeyError, TypeError, ValueError) as exc:
        failures.append(f"epoch terms do not verify: {exc}")


def verify_epoch_package(fund, fund_outpoint, tiers, package,
                         epoch_terms=None):
    """The secret-free recomputation every member runs before
    funding anything. `tiers` is [(name, announcement,
    locktime), ...]; `package` maps (tier, bucket) to the list
    of member pre-signatures, ("remainder", tier, bucket) to
    the plain signatures over that draw's remainder dissolution
    (H4: every remainder, no n-of-n UTXO without a pre-signed
    exit), "consolidation" to one signature set per input, plus
    "dissolution" to the plain signatures over the fund
    dissolution. `epoch_terms` is the H2 record in
    _verify_epoch_terms; absent, the package fails closed.

    Refuses, by name: an announcement of another currency or
    maturity, a tier locktime that is neither maturity nor the
    normal delay, a missing or extra bucket, a pre-signature
    that is not that member's over that exact transaction under
    that exact bucket point, a missing or extra remainder
    dissolution, a ghost or shaved premium, an unaccounted
    carryover, a consolidation that is not the fund, a cohort
    over the cap. What it cannot check is stated: that the fund
    UTXO will exist (the chain will say), that the reference
    price was honest (members see it at formation and sign
    anyway or walk), and that the oracle will attest honestly
    (the vaults carry the identical trust)."""
    failures = []
    _verify_epoch_terms(fund, fund_outpoint, package, epoch_terms,
                        failures)
    buckets = fund.draw_buckets()
    for name, announcement, locktime in tiers:
        if announcement.get("currency") != fund.currency \
                or announcement.get("maturity") != fund.maturity:
            failures.append(
                f"tier {name}: announcement is not this epoch's "
                f"currency/maturity ({announcement.get('currency')}"
                f"/{announcement.get('maturity')} vs "
                f"{fund.currency}/{fund.maturity})")
            continue
        if locktime not in (fund.maturity,
                            fund.maturity
                            + NORMAL_DRAW_DELAY_SECONDS):
            failures.append(
                f"tier {name}: locktime {locktime} is neither "
                "maturity nor the normal-tier delay")
            continue
        signed = {key[1] for key in package
                  if isinstance(key, tuple) and len(key) == 2
                  and key[0] == name and _is_int(key[1])}
        if signed != set(buckets):
            failures.append(
                f"tier {name}: signed buckets are not the draw "
                f"table (missing {sorted(set(buckets) - signed)[:5]}, "
                f"extra {sorted(signed - set(buckets))[:5]})")
            continue
        remainders = {}
        for bucket in buckets:
            tx, plan = fund.draw_tx(fund_outpoint, bucket, locktime)
            if plan["remainder_sats"]:
                remainders[bucket] = (tx, plan)
            sighash = tapscript_sighash(tx, 0, fund.leaf_script)
            point = bucket_adaptor(announcement, bucket)
            presigs = package[(name, bucket)]
            if len(presigs) != len(fund.members):
                failures.append(
                    f"tier {name} bucket {bucket}: "
                    f"{len(presigs)} pre-signatures for "
                    f"{len(fund.members)} members")
                continue
            for member, presig in zip(fund.members, presigs, strict=True):
                if not adaptor_verify(member.holder_xonly, sighash,
                                      point, presig):
                    failures.append(
                        f"tier {name} bucket {bucket}: member "
                        f"{member.member_id} pre-signature does "
                        "not verify")
        signed_r = {key[2] for key in package
                    if isinstance(key, tuple) and len(key) == 3
                    and key[:2] == ("remainder", name)}
        if signed_r != set(remainders):
            failures.append(
                f"tier {name}: remainder dissolutions are not "
                f"exactly the draws with a remainder (missing "
                f"{sorted(set(remainders) - signed_r)[:5]}, extra "
                f"{sorted(signed_r - set(remainders))[:5]}); an "
                "undissolved remainder is locked by one absent "
                "member forever (H4)")
        else:
            for bucket, (tx, plan) in remainders.items():
                dissolution, _ = fund.dissolution_tx(
                    (txid_of(tx), len(tx["outputs"]) - 1),
                    plan["remainder_sats"])
                _verify_signatures(
                    fund, dissolution,
                    package[("remainder", name, bucket)],
                    f"tier {name} bucket {bucket} remainder "
                    "dissolution", failures)
    dissolution, _payouts = fund.dissolution_tx(
        fund_outpoint, fund.fund_sats)
    _verify_signatures(fund, dissolution,
                       package.get("dissolution", []),
                       "dissolution", failures)
    return failures


# --- H5: the parametric early tranche (opt-in, separate UTXO) --
#
# Why not indemnity. A draw that pays only a member who really
# early-settled must name that settlement: the early CET's
# output as an input, per member, per checkpoint, per CET row,
# and a mutual pro-rata over whoever claimed is a subset of
# members -- 2^n claimant sets times checkpoints times rows,
# with the fund UTXO amount depending on every earlier claim.
# That explosion is real, not a missing afternoon (counted in
# the fixes record). A fixed-order waterfall of earmarked
# tranches avoids the subsets by giving up mutuality and adding
# a claim calendar; it is named there as the road not taken.
#
# What is built: parametric cover, the form insurance already
# uses when loss adjustment is the expensive part. A separate
# tranche UTXO (so an early claim can never strand the maturity
# fund's remainder), draws pre-signed per checkpoint per coarse
# digit-prefix band of the cohort bucket table, adaptor-locked
# to the checkpoint's own digit nonces (early_settlement.py),
# paying the pro-rata shortfall at the band's conservative
# (highest) price. It pays on the index, not on proof of exit:
# a holder who early-settles in the crash collects, a holder
# who rode it out also collects, and the surcharge prices that
# (+50%, declared). Basis risk, stated: bands are 16 buckets
# (about 8% of price), the shallow band whose top does not short
# anyone is not covered, only signed checkpoints count, the
# first broadcast claim spends the tranche (later, deeper
# checkpoints find it gone -- vigilance, exactly as the early
# CET itself), and an undrawn tranche dissolves pro-rata at the
# refund locktime. An epoch that does not buy it is maturity-
# only and its terms say so.

def _early_module():
    try:
        from prototype.oracle import early_settlement
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from prototype.oracle import early_settlement
    return early_settlement


@dataclass
class EarlyTranche:
    epoch: EpochFund
    tranche_sats: int
    draw_fee_sats: int = 1_000

    def __post_init__(self):
        _require_int("tranche_sats", self.tranche_sats, 1)
        if self.draw_fee_sats < min_miner_fee_sats(
                len(self.epoch.members)):
            raise FundL1Error("early draw fee below relay floor")
        if self.tranche_sats < self.draw_fee_sats + DUST_SATS:
            raise FundL1Error("early tranche under its fee plus dust")

    def bands(self):
        """[(lo, hi, price_cents)] aligned 16-bucket prefixes
        whose conservative price (the top bucket's
        representative) leaves someone short and can pay dust."""
        out = []
        top = cohort.MAX_BUCKET
        for lo in range(0, top + 1, EARLY_BAND_BUCKETS):
            hi = min(lo + EARLY_BAND_BUCKETS - 1, top)
            price = cohort.bucket_representative_cents(hi)
            plan = _draw_money(self.epoch.members, self.tranche_sats,
                               self.draw_fee_sats,
                               self.epoch.refund_fee_sats, price)
            if any(plan["payouts_sats"]):
                out.append((lo, hi, price))
        return out

    def draw_tx(self, outpoint, band, checkpoint):
        lo, hi, price = band
        if lo % EARLY_BAND_BUCKETS or checkpoint >= self.epoch.maturity:
            raise FundL1Error(
                "early band is not aligned, or the checkpoint is "
                "not before maturity (the maturity event owns it)")
        plan = _draw_money(self.epoch.members, self.tranche_sats,
                           self.draw_fee_sats,
                           self.epoch.refund_fee_sats, price)
        if not any(plan["payouts_sats"]):
            raise FundL1Error("early band pays nobody")
        outputs = [{"amount": amount,
                    "script_pubkey": bytes(m.payout_script)}
                   for m, amount in zip(self.epoch.members,
                                        plan["payouts_sats"], strict=True)
                   if amount]
        if plan["remainder_sats"]:
            outputs.append({"amount": plan["remainder_sats"],
                            "script_pubkey": self.epoch.script_pubkey})
        return {"version": TX_VERSION, "locktime": checkpoint,
                "inputs": [{"txid": outpoint[0], "vout": outpoint[1],
                            "sequence": SEQUENCE,
                            "amount": self.tranche_sats,
                            "script_pubkey": self.epoch.script_pubkey}],
                "outputs": outputs}, plan

    def band_adaptor(self, announcement, band):
        """The checkpoint digit-prefix point for one band: the sum
        of the five digit points the 16-bucket prefix fixes, by
        early_settlement's own messages, so a public checkpoint
        reveal inside the band completes exactly this draw."""
        es = _early_module()
        failures = es.verify_checkpoint_announcement(announcement)
        if failures or announcement["currency"] != self.epoch.currency:
            raise FundL1Error(
                f"unusable checkpoint announcement: {failures}")
        digits = es.bucket_digits(band[0])[:5]
        point = None
        for digit, value in enumerate(digits):
            point = bip340._point_add(point, es._adaptor_point(
                announcement["nonce_pubkeys"][digit],
                announcement["oracle_pubkey"],
                es.digit_message(announcement, digit, value)))
        prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
        return prefix + point[0].to_bytes(32, "big")

    def verify_package(self, outpoint, announcements, package):
        """Every signed checkpoint x every band, remainder
        dissolutions, and the tranche dissolution -- the early
        mirror of verify_epoch_package. Funding of the tranche
        UTXO itself is the caller's consolidation, checked the
        same way as the fund's before broadcast; this proves the
        spends, and says so."""
        failures, fund = [], self.epoch
        bands = self.bands()
        for ann in announcements:
            checkpoint = ann.get("checkpoint")
            if ann.get("currency") != fund.currency \
                    or not _is_int(checkpoint) \
                    or checkpoint >= fund.maturity:
                failures.append(
                    f"checkpoint {checkpoint}: not this epoch's "
                    "currency before maturity")
                continue
            signed = {key[1] for key in package
                      if isinstance(key, tuple) and len(key) == 2
                      and key[0] == checkpoint}
            if signed != {b[0] for b in bands}:
                failures.append(
                    f"checkpoint {checkpoint}: signed bands are "
                    "not the early table")
                continue
            for band in bands:
                tx, plan = self.draw_tx(outpoint, band, checkpoint)
                sighash = tapscript_sighash(tx, 0, fund.leaf_script)
                point = self.band_adaptor(ann, band)
                presigs = package[(checkpoint, band[0])]
                if len(presigs) != len(fund.members) or not all(
                        adaptor_verify(m.holder_xonly, sighash,
                                       point, pre)
                        for m, pre in zip(fund.members, presigs, strict=True)):
                    failures.append(
                        f"checkpoint {checkpoint} band {band[0]}: "
                        "pre-signatures do not verify")
                if plan["remainder_sats"]:
                    dissolution, _ = fund.dissolution_tx(
                        (txid_of(tx), len(tx["outputs"]) - 1),
                        plan["remainder_sats"])
                    _verify_signatures(
                        fund, dissolution,
                        package.get(("remainder", checkpoint,
                                     band[0]), []),
                        f"checkpoint {checkpoint} band {band[0]} "
                        "remainder dissolution", failures)
        dissolution, _ = fund.dissolution_tx(outpoint,
                                             self.tranche_sats)
        _verify_signatures(fund, dissolution,
                           package.get("dissolution", []),
                           "early tranche dissolution", failures)
        return failures
