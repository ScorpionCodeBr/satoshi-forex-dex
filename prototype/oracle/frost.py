# FROST threshold Schnorr for the Phase 2 oracle tiers, pure Python.
#
# SFD Phase 2 (PHASE1_PLAN.md WP7 notes, DECISIONS.md section 3): the
# attestation v2 format pins one FROST group key per tier (normal
# 5-of-7, stress 6-of-7) and proves the tier by which key verifies.
# This module is the signing half of that wiring: a Feldman-VSS DKG
# (every participant deals, no trusted dealer, no participant ever
# holds the group secret) and two-round FROST signing with binding
# factors (RFC 9591 shape) whose aggregate is an ordinary BIP340
# signature under the tier's x-only group key, so v2 round
# verification needs no threshold-aware code. It does NOT complete
# a pre-signed CET: the binding factors make the aggregate nonce
# message-dependent, so it cannot be the pre-announced DLC event
# nonce. That half is threshold_dlc.py (threshold-shared event
# nonce, per-tier CET grids).
#
# DKG complaint round (Joint-Feldman): round 1, each dealer
# broadcasts Feldman commitments plus a Schnorr proof of knowledge
# of its constant term a0, which blocks rogue-key cancellation (a
# dealer cannot pick C0 to cancel the others without knowing its
# discrete log); an invalid proof, an identity C0, an off-curve
# commitment or a wrong commitment count disqualifies the dealer
# publicly, no complaint needed. Round 2, recipients Feldman-verify
# their private shares; an invalid or missing share draws a public
# complaint carrying the received share (or None for missing). A
# complaint whose share verifies is provably false and disqualifies
# the complainer as dealer (it keeps using that valid share and
# stays a participant); otherwise the dealer must broadcast the
# correct share for that recipient, and an invalid or absent
# broadcast disqualifies the dealer and excludes its whole
# contribution. The final qualified set QUAL must hold at least
# `threshold` dealers or the DKG aborts: under the
# fewer-than-threshold-corrupt assumption that guarantees at least
# one honest qualified dealer, while below it QUAL could be
# all-corrupt and know the group secret (the stress tier 6-of-7
# therefore tolerates at most one disqualification).
#
# Honest limits of the DKG: in-process only, no transport -- a
# missing-share claim cannot be proven without transport evidence,
# so the dealer-broadcast repair (and disqualification if it does
# not come) is the bound, not proof of who lied. This is
# Joint-Feldman, NOT full GJKR: a rushing dealer that sees the
# other commitments first can still selectively abort (bad proof,
# refused repair) depending on whether its inclusion gives a key it
# likes, so the group key is not claimed uniform; the proof of
# knowledge stops cancellation to a chosen key, not that bias.
# Revealed-share bound: complaint resolution broadcasts at most one
# share per complainer per dealer, so false/missing complaints
# against an honest dealer leak at most (corrupt count) <
# threshold shares of its polynomial, never enough to reconstruct
# it; a malicious dealer forcing many reveals leaks only its own
# polynomial.
#
# Prototype only: in-process participants, no network transport,
# no identifiable abort in signing beyond per-share verification.
# Nonces are single-use: a SigningSession burns its nonce pair
# after round two and refuses to sign twice -- nonce reuse across
# two challenges leaks the signer's share.
#
# Test only. No mainnet keys, no real funds, no real value.

import hashlib
import os

from .bip340 import (
    _G,
    _N,
    _P,
    _bytes_from_int,
    _has_even_y,
    _tagged_hash,
    _xonly_bytes,
    schnorr_verify,
)

# Jacobian coordinates (X, Y, Z) for speed: affine inversion per add
# made a 7-dealer DKG take minutes in pure Python.
def _to_jac(p):
    return None if p is None else (p[0], p[1], 1)

def _to_affine(p):
    if p is None:
        return None
    x, y, z = p
    if z == 0:
        return None
    zi = pow(z, _P - 2, _P)
    zi2 = zi * zi % _P
    return (x * zi2 % _P, y * zi2 % _P * zi % _P)

def _jac_double(p):
    if p is None or p[1] == 0:
        return None
    x, y, z = p
    yy = y * y % _P
    s = 4 * x * yy % _P
    m = 3 * x * x % _P
    x3 = (m * m - 2 * s) % _P
    y3 = (m * (s - x3) - 8 * yy * yy) % _P
    return (x3, y3, 2 * y * z % _P)

def _jac_add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    x1, y1, z1 = a
    x2, y2, z2 = b
    z1z1 = z1 * z1 % _P
    z2z2 = z2 * z2 % _P
    u1 = x1 * z2z2 % _P
    u2 = x2 * z1z1 % _P
    s1 = y1 * z2 % _P * z2z2 % _P
    s2 = y2 * z1 % _P * z1z1 % _P
    if u1 == u2:
        return _jac_double(a) if s1 == s2 else None
    h = (u2 - u1) % _P
    r = (s2 - s1) % _P
    hh = h * h % _P
    hhh = h * hh % _P
    x3 = (r * r - hhh - 2 * u1 * hh) % _P
    y3 = (r * (u1 * hh - x3) - s1 * hhh) % _P
    return (x3, y3, h * z1 % _P * z2 % _P)

def _point_add(a, b):
    return _to_affine(_jac_add(_to_jac(a), _to_jac(b)))

def _point_mul(k, point=_G):
    k %= _N
    if k == 0 or point is None:
        return None
    result, addend = None, _to_jac(point)
    while k:
        if k & 1:
            result = _jac_add(result, addend)
        addend = _jac_double(addend)
        k >>= 1
    return _to_affine(result)


class FrostError(Exception):
    pass


def _scalar_from_bytes(b: bytes) -> int:
    return int.from_bytes(b, "big") % _N


def _random_scalar() -> int:
    while True:
        k = _scalar_from_bytes(os.urandom(32))
        if k:
            return k


def _lagrange_at_zero(ids, i):
    num, den = 1, 1
    for j in ids:
        if j == i:
            continue
        num = num * (-j) % _N
        den = den * (i - j) % _N
    return num * pow(den, _N - 2, _N) % _N


def _eval_poly(coeffs, x):
    acc = 0
    for c in reversed(coeffs):
        acc = (acc * x + c) % _N
    return acc


class KeyShare:
    """One participant's long-term share of a tier group key."""

    def __init__(self, identifier, secret_share, group_pubkey_point,
                 verification_share_point):
        self.identifier = identifier
        self._secret_share = secret_share
        self.group_pubkey = _xonly_bytes(group_pubkey_point)
        self.verification_share = verification_share_point


def _on_curve(point):
    return (isinstance(point, tuple) and len(point) == 2
            and all(isinstance(v, int) and not isinstance(v, bool)
                    and 0 <= v < _P for v in point)
            and (point[1] * point[1] - pow(point[0], 3, _P) - 7) % _P == 0)


def _dkg_pok_challenge(dealer, threshold, participants, c0, r_point):
    # Bind the proof to this dealer, this DKG shape and both points
    # (x coordinate and y parity each), so a proof cannot be replayed
    # for another dealer, tier or commitment.
    msg = (dealer.to_bytes(2, "big")
           + threshold.to_bytes(2, "big")
           + participants.to_bytes(2, "big")
           + _xonly_bytes(c0) + bytes([c0[1] & 1])
           + _xonly_bytes(r_point) + bytes([r_point[1] & 1]))
    return _scalar_from_bytes(_tagged_hash("SFD-FROST-DKG-POK", msg))


def _validate_hook_ids(hook, name, ids, *, pairs=False):
    if not hook:
        return
    for key in hook:
        if pairs:
            ok = (isinstance(key, tuple) and len(key) == 2
                  and all(k in ids for k in key))
        else:
            ok = key in ids
        if not ok:
            raise FrostError(f"{name} hook references unknown id {key!r}")


def dkg_with_transcript(threshold, participants, *, dealer_coeffs=None,
                        sent_shares=None, dealer_responses=None,
                        pok_overrides=None, false_complaints=None,
                        commitment_overrides=None):
    """Run an in-process Joint-Feldman DKG with a complaint round.

    Returns ({identifier: KeyShare}, transcript). Identifiers are
    1..participants. The transcript is a plain dict: `qualified`
    (sorted dealer ids whose contributions form the group key),
    `disqualified` (dealer id -> reason) and `complaints` (list of
    {complainer, dealer, outcome} dicts). A disqualified dealer
    stays a participant and signer; only its dealt contribution is
    excluded. Raises FrostError if fewer than `threshold` dealers
    qualify (see the header for why that aborts instead of
    proceeding with a possibly all-corrupt qualified set).

    Test hooks (all keyword-only, default honest behaviour):
    `dealer_coeffs` maps dealer id -> coefficient list (by default
    each dealer samples its own); `sent_shares` maps
    (dealer, recipient) -> the share the recipient receives, or None
    for a missing share; `dealer_responses` maps
    (dealer, recipient) -> the share broadcast to answer a
    complaint, or None for no response (default: the correct
    share); `pok_overrides` maps dealer id -> a forged (R, s) proof
    of knowledge; `false_complaints` is a set of (complainer,
    dealer) pairs forced to complain despite a valid share;
    `commitment_overrides` maps dealer id -> the commitment list it
    broadcasts instead of its own. Self-dealing entries in the share
    and complaint hooks are ignored: a dealer's own share is its
    own polynomial evaluation and self-complaints are not generated.
    """
    if not (1 < threshold <= participants) or participants > 0xFFFF:
        raise FrostError("need 1 < threshold <= participants <= 65535")
    ids = list(range(1, participants + 1))
    sent_shares = sent_shares or {}
    dealer_responses = dealer_responses or {}
    pok_overrides = pok_overrides or {}
    commitment_overrides = commitment_overrides or {}
    false_complaints = set(false_complaints or ())
    _validate_hook_ids(dealer_coeffs, "dealer_coeffs", ids)
    _validate_hook_ids(pok_overrides, "pok_overrides", ids)
    _validate_hook_ids(commitment_overrides, "commitment_overrides", ids)
    _validate_hook_ids(sent_shares, "sent_shares", ids, pairs=True)
    _validate_hook_ids(dealer_responses, "dealer_responses", ids,
                       pairs=True)
    _validate_hook_ids(false_complaints, "false_complaints", ids,
                       pairs=True)
    for hook, name in ((sent_shares, "sent_shares"),
                       (dealer_responses, "dealer_responses")):
        for share in hook.values():
            if share is not None and (not isinstance(share, int)
                                      or isinstance(share, bool)):
                raise FrostError(f"{name} hook share is not an int/None")
    for pok in pok_overrides.values():
        if not (isinstance(pok, tuple) and len(pok) == 2
                and isinstance(pok[1], int)
                and not isinstance(pok[1], bool)):
            raise FrostError("pok_overrides hook value is not (R, s)")

    # Scalar multiples of G repeat across commitment, share-check and
    # complaint-verification steps; memoise them for this run.
    g_cache = {}

    def mul_g(k):
        k %= _N
        if k not in g_cache:
            g_cache[k] = _point_mul(k)
        return g_cache[k]

    coeffs_by_dealer = {}
    commitments = {}   # dealer -> broadcast [C_0 .. C_{t-1}]
    for dealer in ids:
        coeffs = (dealer_coeffs or {}).get(dealer)
        if coeffs is None:
            coeffs = [_random_scalar() for _ in range(threshold)]
        coeffs = list(coeffs)
        if any(not isinstance(c, int) or isinstance(c, bool)
               for c in coeffs):
            raise FrostError("dealer coefficient is not an int")
        coeffs_by_dealer[dealer] = [c % _N for c in coeffs]
        if dealer in commitment_overrides:
            commitments[dealer] = list(commitment_overrides[dealer])
        else:
            commitments[dealer] = [mul_g(c)
                                   for c in coeffs_by_dealer[dealer]]

    disqualified = {}

    def disqualify(dealer, reason):
        # First reason stands; later failures do not double-count.
        disqualified.setdefault(dealer, reason)

    # Round 1: broadcast commitments + proof of knowledge of a0.
    # Public failures disqualify here, before any share is dealt.
    for dealer in ids:
        comm = commitments[dealer]
        if len(comm) != threshold:
            disqualify(dealer, "wrong commitment count")
            continue
        if comm[0] is None:
            disqualify(dealer, "identity constant-term commitment")
            continue
        if any(p is not None and not _on_curve(p) for p in comm):
            disqualify(dealer, "invalid commitment point")
            continue
        if dealer in pok_overrides:
            r_point, s = pok_overrides[dealer]
        elif coeffs_by_dealer[dealer]:
            nonce = _random_scalar()
            r_point = mul_g(nonce)
            challenge = _dkg_pok_challenge(
                dealer, threshold, participants, comm[0], r_point)
            s = (nonce + challenge * coeffs_by_dealer[dealer][0]) % _N
        else:
            r_point, s = None, 0
        pok_ok = (_on_curve(r_point) and 0 <= s < _N
                  and mul_g(s) == _point_add(
                      r_point,
                      _point_mul(
                          _dkg_pok_challenge(dealer, threshold,
                                             participants, comm[0],
                                             r_point),
                          comm[0])))
        if not pok_ok:
            disqualify(dealer, "invalid proof of knowledge")

    eval_cache = {}

    def commitment_eval(dealer, i):
        # Feldman expectation for recipient i: sum_j i^j * C_j.
        if (dealer, i) not in eval_cache:
            expect = None
            for j, c_point in enumerate(commitments[dealer]):
                if c_point is not None:
                    expect = _point_add(
                        expect, _point_mul(pow(i, j, _N), c_point))
            eval_cache[(dealer, i)] = expect
        return eval_cache[(dealer, i)]

    def share_verifies(dealer, i, share):
        return (isinstance(share, int) and not isinstance(share, bool)
                and 0 <= share < _N
                and mul_g(share) == commitment_eval(dealer, i))

    # Round 2: private shares from dealers still standing. Each
    # recipient Feldman-verifies; an invalid/missing share (or a
    # forced false complaint) becomes one public complaint carrying
    # the received share. Complaints are keyed by (complainer,
    # dealer), so duplicates are handled exactly once.
    accepted = {}      # (dealer, recipient) -> share in use
    complaints = {}    # (complainer, dealer) -> record dict
    for dealer in ids:
        if dealer in disqualified:
            continue
        for recipient in ids:
            if recipient == dealer:
                accepted[(dealer, recipient)] = _eval_poly(
                    coeffs_by_dealer[dealer], recipient)
                continue
            received = sent_shares.get(
                (dealer, recipient),
                _eval_poly(coeffs_by_dealer[dealer], recipient))
            accepted[(dealer, recipient)] = received
            if (received is None
                    or not share_verifies(dealer, recipient, received)
                    or (recipient, dealer) in false_complaints):
                complaints[(recipient, dealer)] = {
                    "complainer": recipient, "dealer": dealer,
                    "outcome": None}
    for complainer, dealer in sorted(false_complaints):
        if complainer != dealer and (complainer, dealer) not in complaints:
            # Dealer already disqualified in round 1 dealt no shares,
            # so there is nothing to complain about or resurrect.
            complaints[(complainer, dealer)] = {
                "complainer": complainer, "dealer": dealer,
                "outcome": "ignored_dealer_already_disqualified"}

    # Complaint resolution, phase 1: a complaint whose carried share
    # verifies is provably false (the Feldman check is deterministic,
    # so an honest complainer can never trigger this) and
    # disqualifies the complainer as dealer, whatever later happens
    # to the dealer complained about. The complainer keeps using
    # that valid share.
    for record in complaints.values():
        if record["outcome"] is not None:
            continue
        dealer, complainer = record["dealer"], record["complainer"]
        received = accepted[(dealer, complainer)]
        if received is not None and share_verifies(
                dealer, complainer, received):
            record["outcome"] = "false_complaint_complainer_disqualified"
            disqualify(complainer,
                       f"false complaint against dealer {dealer}")

    # Phase 2: every remaining complaint is about a genuinely
    # invalid or missing share. The dealer must broadcast the
    # correct share for that recipient; success repairs the share
    # and the dealer stays qualified, an invalid or absent broadcast
    # disqualifies the dealer and excludes its whole contribution.
    # Complaints against a dealer disqualified by an earlier
    # complaint (or as a false complainer) are moot: its
    # contribution is already excluded, so no share is revealed
    # answering them.
    for record in sorted(complaints.values(),
                         key=lambda r: (r["dealer"], r["complainer"])):
        if record["outcome"] is not None:
            continue
        dealer, complainer = record["dealer"], record["complainer"]
        if dealer in disqualified:
            record["outcome"] = "dealer_already_disqualified"
            continue
        broadcast = dealer_responses.get(
            (dealer, complainer),
            _eval_poly(coeffs_by_dealer[dealer], complainer))
        if broadcast is None:
            record["outcome"] = "dealer_disqualified_no_response"
            disqualify(dealer, "no complaint response to participant "
                               f"{complainer}")
        elif not share_verifies(dealer, complainer, broadcast):
            record["outcome"] = "dealer_disqualified_invalid_response"
            disqualify(dealer, "invalid complaint response to "
                               f"participant {complainer}")
        else:
            accepted[(dealer, complainer)] = broadcast
            record["outcome"] = "repaired_by_dealer_broadcast"

    # Finalize over QUAL, the non-disqualified dealers only.
    qualified = [d for d in ids if d not in disqualified]
    if len(qualified) < threshold:
        raise FrostError(
            f"DKG aborted: only {len(qualified)} qualified dealers "
            f"(< threshold {threshold}); disqualified: "
            + ", ".join(f"{d} ({disqualified[d]})"
                        for d in ids if d in disqualified))
    group_point = None
    for dealer in qualified:
        group_point = _point_add(group_point, commitments[dealer][0])
    if group_point is None:
        raise FrostError("DKG aborted: qualified commitments cancel "
                         "to the identity")
    # BIP340 x-only keys lift to even Y; if the group point is odd,
    # negate every share so shares match the even-Y representative.
    flip = 1 if _has_even_y(group_point) else _N - 1
    if flip != 1:
        group_point = (group_point[0], (-group_point[1]) % _P)
    shares = {}
    for i in ids:
        secret = sum(accepted[(d, i)] for d in qualified) % _N
        secret = secret * flip % _N
        verification = mul_g(secret)
        # Internal consistency: the final share point must equal the
        # sum of the qualified dealers' commitment evaluations for
        # this participant (negated when the even-Y flip applied).
        expect = None
        for dealer in qualified:
            expect = _point_add(expect, commitment_eval(dealer, i))
        if flip != 1 and expect is not None:
            expect = (expect[0], (-expect[1]) % _P)
        if verification != expect:
            raise FrostError(
                f"DKG internal check failed for participant {i}")
        shares[i] = KeyShare(i, secret, group_point, verification)
    transcript = {
        "threshold": threshold,
        "participants": participants,
        "qualified": qualified,
        "disqualified": {d: disqualified[d] for d in ids
                         if d in disqualified},
        "complaints": sorted(complaints.values(),
                             key=lambda r: (r["complainer"],
                                            r["dealer"])),
    }
    return shares, transcript


def dkg(threshold, participants, **hooks):
    """Run the DKG and return {identifier: KeyShare}.

    Thin wrapper over dkg_with_transcript for callers that do not
    need the qualified/disqualified/complaint transcript; the same
    keyword-only test hooks are accepted and forwarded.
    """
    shares, _transcript = dkg_with_transcript(
        threshold, participants, **hooks)
    return shares


def _binding_factor(identifier, msg, commitment_list):
    h = hashlib.sha256()
    h.update(b"SFD-FROST-rho")
    h.update(identifier.to_bytes(2, "big"))
    h.update(len(msg).to_bytes(4, "big"))
    h.update(msg)
    for i in sorted(commitment_list):
        d_point, e_point = commitment_list[i]
        h.update(i.to_bytes(2, "big"))
        h.update(_xonly_bytes(d_point))
        h.update(bytes([2 | (d_point[1] & 1)]))
        h.update(_xonly_bytes(e_point))
        h.update(bytes([2 | (e_point[1] & 1)]))
    return _scalar_from_bytes(h.digest())


class SigningSession:
    """One signer's state for one signing attempt. Single-use."""

    def __init__(self, share: KeyShare, *, nonces=None):
        self.share = share
        if nonces is None:
            nonces = (_random_scalar(), _random_scalar())
        self._hiding, self._binding = nonces
        self.commitment = (_point_mul(self._hiding),
                           _point_mul(self._binding))
        self._burned = False

    def sign_share(self, msg, commitment_list):
        if self._burned:
            raise FrostError("nonce pair already used; refusing reuse")
        self._burned = True
        hiding, binding = self._hiding, self._binding
        self._hiding = self._binding = 0
        r_point, rhos = _group_commitment(msg, commitment_list)
        rho = rhos[self.share.identifier]
        if not _has_even_y(r_point):
            hiding, binding = (-hiding) % _N, (-binding) % _N
        challenge = _challenge(r_point, self.share.group_pubkey, msg)
        lam = _lagrange_at_zero(sorted(commitment_list),
                                self.share.identifier)
        z = (hiding + rho * binding
             + lam * self.share._secret_share * challenge) % _N
        return z


def _group_commitment(msg, commitment_list):
    rhos = {i: _binding_factor(i, msg, commitment_list)
            for i in commitment_list}
    r_point = None
    for i, (d_point, e_point) in commitment_list.items():
        r_point = _point_add(r_point, d_point)
        r_point = _point_add(r_point, _point_mul(rhos[i], e_point))
    return r_point, rhos


def _challenge(r_point, group_pubkey, msg):
    # BIP340 signs a 32-byte message; like the Phase 1 attestation,
    # the signed message is the SHA-256 of the canonical round bytes.
    digest = _tagged_hash(
        "BIP0340/challenge",
        _xonly_bytes(r_point) + group_pubkey
        + hashlib.sha256(msg).digest())
    return _scalar_from_bytes(digest)


def verify_signature_share(identifier, z, msg, commitment_list,
                           verification_share_point, group_pubkey):
    """Check one signer's share before aggregating (identifiable abort)."""
    r_point, rhos = _group_commitment(msg, commitment_list)
    d_point, e_point = commitment_list[identifier]
    nonce_point = _point_add(d_point, _point_mul(rhos[identifier], e_point))
    if not _has_even_y(r_point):
        nonce_point = (nonce_point[0], (-nonce_point[1]) % _P)
    challenge = _challenge(r_point, group_pubkey, msg)
    lam = _lagrange_at_zero(sorted(commitment_list), identifier)
    expect = _point_add(
        nonce_point,
        _point_mul(lam * challenge % _N, verification_share_point))
    return _point_mul(z) == expect


def aggregate(msg, commitment_list, signature_shares, group_pubkey):
    """Combine verified shares into a BIP340 signature (64 bytes)."""
    if set(signature_shares) != set(commitment_list):
        raise FrostError("share set does not match commitment set")
    r_point, _ = _group_commitment(msg, commitment_list)
    z = sum(signature_shares.values()) % _N
    sig = _xonly_bytes(r_point) + _bytes_from_int(z)
    if not schnorr_verify(group_pubkey,
                          hashlib.sha256(msg).digest(), sig):
        raise FrostError("aggregate does not verify under group key")
    return sig
