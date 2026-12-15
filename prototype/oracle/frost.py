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
# Prototype only: in-process participants, no network transport, no
# complaint round (a bad deal is detected and aborts the DKG, it is
# not repaired), no identifiable abort in signing beyond per-share
# verification. Nonces are single-use: a SigningSession burns its
# nonce pair after round two and refuses to sign twice -- nonce
# reuse across two challenges leaks the signer's share.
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


def dkg(threshold, participants, *, dealer_coeffs=None):
    """Run an in-process Feldman-VSS DKG.

    Returns {identifier: KeyShare}. Identifiers are 1..participants.
    `dealer_coeffs` (test hook) maps dealer id -> coefficient list of
    length `threshold`; by default each dealer samples its own.
    A share that fails its Feldman check aborts the whole DKG.
    """
    if not (1 < threshold <= participants):
        raise FrostError("need 1 < threshold <= participants")
    ids = list(range(1, participants + 1))
    commitments = {}   # dealer -> [C_0 .. C_{t-1}]
    dealt = {i: 0 for i in ids}
    for dealer in ids:
        coeffs = (dealer_coeffs or {}).get(dealer)
        if coeffs is None:
            coeffs = [_random_scalar() for _ in range(threshold)]
        if len(coeffs) != threshold:
            raise FrostError("dealer polynomial degree != threshold - 1")
        commitments[dealer] = [_point_mul(c) for c in coeffs]
        for i in ids:
            share = _eval_poly(coeffs, i)
            # Feldman check: share*G == sum_j i^j * C_j
            expect = None
            for j, c_point in enumerate(commitments[dealer]):
                expect = _point_add(
                    expect, _point_mul(pow(i, j, _N), c_point))
            if _point_mul(share) != expect:
                raise FrostError(
                    f"dealer {dealer} sent a bad share to {i}")
            dealt[i] = (dealt[i] + share) % _N
    group_point = None
    for dealer in ids:
        group_point = _point_add(group_point, commitments[dealer][0])
    # BIP340 x-only keys lift to even Y; if the group point is odd,
    # negate every share so shares match the even-Y representative.
    flip = 1 if _has_even_y(group_point) else _N - 1
    if flip != 1:
        group_point = (group_point[0], (-group_point[1]) % _P)
    shares = {}
    for i in ids:
        secret = dealt[i] * flip % _N
        shares[i] = KeyShare(i, secret, group_point, _point_mul(secret))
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
