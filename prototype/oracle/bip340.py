# BIP340 Schnorr signatures, pure Python (stdlib only).
#
# SFD Phase 1 oracle service (PHASE1_PLAN.md WP3): the single-oracle
# attestation is a plain Schnorr
# signature over the SHA-256 of the canonical attestation message.
# No third-party secp256k1 library is available in this environment
# (no coincurve/ecdsa installed, crates.io unreachable), so the
# signing and verification are implemented here from BIP340 and
# cross-checked against the Rust `secp256k1` crate in the sibling
# SATD prototype, and pinned to BIP340 test vector 0 in
# tests/test_oracle.py. Same code as the SATD oracle's bip340.py.
#
# Test only. No mainnet keys, no real funds, no real value.
# The oracle never holds funds and cannot move them.

import hashlib
import os

# Field prime and group order of secp256k1 (BIP340).
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def _tagged_hash(tag: str, msg: bytes) -> bytes:
    tag_hash = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(tag_hash + tag_hash + msg).digest()


def _is_infinite(point):
    return point is None


def _point_add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    x1, y1 = a
    x2, y2 = b
    if x1 == x2 and y1 != y2:
        return None
    if x1 == x2:
        lam = (3 * x1 * x1) * pow(2 * y1, _P - 2, _P) % _P
    else:
        lam = (y2 - y1) * pow(x2 - x1, _P - 2, _P) % _P
    x3 = (lam * lam - x1 - x2) % _P
    y3 = (lam * (x1 - x3) - y1) % _P
    return (x3, y3)


# Jacobian coordinates (X, Y, Z) for scalar multiplication, as in
# frost.py: affine _point_add inverts mod _P on every step, which
# made one schnorr_verify take over a second and a DKG run over
# transport envelopes (a signature per envelope, a verification
# per delivery, ECDH per share) impractical to test. Results are
# identical; only the coordinate representation differs.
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


def _point_mul(k: int, point=_G):
    if k % _N == 0 or point is None:
        return None
    if k < 0:
        return _point_mul(-k, (point[0], (-point[1]) % _P))
    result, addend = None, _to_jac(point)
    while k:
        if k & 1:
            result = _jac_add(result, addend)
        addend = _jac_double(addend)
        k >>= 1
    return _to_affine(result)


def _lift_x(x: int):
    """Return the point with the given x-coordinate and even y, or None."""
    if not 0 <= x < _P:
        return None
    y_sq = (pow(x, 3, _P) + 7) % _P
    y = pow(y_sq, (_P + 1) // 4, _P)
    if pow(y, 2, _P) != y_sq:
        return None
    if y % 2 != 0:
        y = _P - y
    return (x, y)


def _bytes_from_int(x: int) -> bytes:
    return x.to_bytes(32, "big")


def _int_from_bytes(b: bytes) -> int:
    return int.from_bytes(b, "big")


def _has_even_y(point) -> bool:
    return point[1] % 2 == 0


def _xonly_bytes(point) -> bytes:
    return _bytes_from_int(point[0])


def _checked_bytes(value, length: int, name: str) -> bytes:
    # bytes/bytearray only, exact length. A str, list of ints, None
    # or number is a caller bug and must surface as the domain
    # ValueError, not a leaked TypeError or silent acceptance
    # (found by scripts/verify_bip340_properties.py, 2026-12-17).
    if not isinstance(value, (bytes, bytearray)) \
            or len(value) != length:
        raise ValueError(f"{name} must be {length} bytes")
    return bytes(value)


def _secret_scalar(secret: bytes) -> int:
    d = _int_from_bytes(_checked_bytes(secret, 32, "secret key"))
    if not 1 <= d <= _N - 1:
        raise ValueError("secret key out of range")
    return d


def pubkey_from_secret(secret: bytes) -> bytes:
    """32-byte x-only public key for a 32-byte secret key."""
    return _xonly_bytes(_point_mul(_secret_scalar(secret)))


def schnorr_sign(secret: bytes, msg: bytes, aux_rand: bytes | None = None) -> bytes:
    """BIP340 signing. `msg` is the 32-byte hash of the canonical message.

    `aux_rand` defaults to fresh randomness; pass b"\\x00" * 32 for
    deterministic test vectors.
    """
    d = _secret_scalar(secret)
    msg = _checked_bytes(msg, 32, "message")
    if aux_rand is None:
        aux_rand = os.urandom(32)
    aux_rand = _checked_bytes(aux_rand, 32, "aux_rand")
    point = _point_mul(d)
    pub = _xonly_bytes(point)
    if not _has_even_y(point):
        d = _N - d
    t = _int_from_bytes(_tagged_hash("BIP0340/aux", aux_rand)) ^ d
    rand = _tagged_hash("BIP0340/nonce", _bytes_from_int(t) + pub + msg)
    k = _int_from_bytes(rand) % _N
    if k == 0:
        raise RuntimeError("nonce is zero (retry with fresh aux_rand)")
    r_point = _point_mul(k)
    r = _xonly_bytes(r_point)
    if not _has_even_y(r_point):
        k = _N - k
    e = _int_from_bytes(_tagged_hash("BIP0340/challenge", r + pub + msg)) % _N
    sig = r + _bytes_from_int((k + e * d) % _N)
    return sig


def schnorr_verify(pubkey: bytes, msg: bytes, sig: bytes) -> bool:
    """BIP340 verification. Returns False instead of raising on bad input."""
    try:
        pubkey = _checked_bytes(pubkey, 32, "public key")
        msg = _checked_bytes(msg, 32, "message")
        sig = _checked_bytes(sig, 64, "signature")
    except ValueError:
        return False
    point = _lift_x(_int_from_bytes(pubkey))
    if point is None:
        return False
    r = _int_from_bytes(sig[0:32])
    s = _int_from_bytes(sig[32:64])
    if r >= _P or s >= _N:
        return False
    e = _int_from_bytes(_tagged_hash("BIP0340/challenge", sig[0:32] + pubkey + msg)) % _N
    r_point = _point_add(_point_mul(s), _point_mul(_N - e, point))
    if r_point is None:
        return False
    if not _has_even_y(r_point):
        return False
    return r_point[0] == r


def compressed_pubkey(secret: bytes) -> bytes:
    """33-byte compressed public key for a 32-byte secret (test fixtures)."""
    point = _point_mul(_secret_scalar(secret))
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    return prefix + _bytes_from_int(point[0])
