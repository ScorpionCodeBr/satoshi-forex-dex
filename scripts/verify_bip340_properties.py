#!/usr/bin/env python3
"""Independent verification of the SFD BIP340 Schnorr core.

Phase 3 preparation (ROADMAP.md: audit), mirroring the other
scripts/verify_*_properties.py rounds. The subject is
prototype/oracle/bip340.py, the pure-Python Schnorr core used by the
oracle, DLC, FROST and attestation paths, which until now had no
dedicated test and was pinned to a single test vector.

Verification is never circular. Three independent anchors:

1. The official BIP 340 test vectors, fetched 2026-12-17 from
   https://github.com/bitcoin/bips/blob/master/bip-0340/test-vectors.csv
   (all 19 rows: 0-14 in prototype/oracle/tests/test_bip340.py,
   15-18 below). Rows 15-18 carry 0/1/17/100-byte messages; this
   module signs 32-byte hashes only, by documented contract, so
   those rows must verify under the reference implementation and
   be refused by the module -- a deliberate restriction recorded
   here, not a defect and not silently widened.
2. A reference implementation written in this file directly from
   the BIP 340 specification text (affine curve arithmetic with a
   modular inverse per step, no function, constant or helper
   reused from the module; even the curve constants are restated).
   Module and reference must agree byte for byte on public keys,
   compressed keys and deterministic signatures, and each must
   verify the other's signatures.
3. Algebraic properties judged without either implementation as
   oracle: the curve equation y^2 = x^3 + 7 (mod p) and the
   Legendre symbol for lift_x, group laws (order n, negation,
   distributivity over small scalars), one-bit tampering of every
   signature/message/key byte, and the BIP 340 range boundaries
   (x >= p, r >= p, s >= n, secrets 0/n/n+1/2^256-1).

Defects found by this verification and fixed in bip340.py with
regression tests in test_bip340.py: schnorr_verify raised TypeError
on non-bytes input despite its documented "returns False instead
of raising" contract; signing and key derivation leaked TypeError
and silently accepted a list of ints; compressed_pubkey validated
nothing (secrets 0 and n crashed on the point at infinity, n+1
wrapped to the generator, a 1-byte secret was accepted); _lift_x
accepted negative x congruent to a curve point and returned the
negative coordinate.

Honest limits: this is property verification, not a formal proof
and not an independent audit. Pure Python is not constant time:
scalar multiplication branches on secret bits and no side-channel
(timing, cache, fault) resistance is claimed or measured; signing
also omits BIP 340's optional self-verification step. Any
production use needs a vetted constant-time library. Test keys
only (public vectors and labelled deterministic derivations): no
mainnet, no token, no real funds, no network.

Usage: python3 scripts/verify_bip340_properties.py
Exit 0 iff every property holds. Standard library only.
"""

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "prototype" / "oracle"))
sys.path.insert(0, str(ROOT / "prototype" / "oracle" / "tests"))

import bip340  # noqa: E402
from test_bip340 import VECTORS  # noqa: E402  (official rows 0-14)

# Official BIP 340 test-vectors.csv rows 15-18, verbatim (messages
# of 0, 1, 17 and 100 bytes; same columns as VECTORS).
_SK = "0340034003400340034003400340034003400340034003400340034003400340"
_PK = "778CAA53B4393AC467774D09497A87224BF9FAB6F6E68B23086497324D6FD117"
VECTORS_LONG_MSG = [
    (15, _SK, _PK, "00" * 32, "",
     "71535DB165ECD9FBBC046E5FFAEA61186BB6AD436732FCCC25291A55895464CF6"
     "069CE26BF03466228F19A3A62DB8A649F2D560FAC652827D1AF0574E427AB63",
     True),
    (16, _SK, _PK, "00" * 32, "11",
     "08A20A0AFEF64124649232E0693C583AB1B9934AE63B4C3511F3AE1134C6A303E"
     "A3173BFEA6683BD101FA5AA5DBC1996FE7CACFC5A577D33EC14564CEC2BACBF",
     True),
    (17, _SK, _PK, "00" * 32, "0102030405060708090A0B0C0D0E0F1011",
     "5130F39A4059B43BC7CAC09A19ECE52B5D8699D1A71E3C52DA9AFDB6B50AC370"
     "C4A482B77BF960F8681540E25B6771ECE1E5A37FD80E5A51897C5566A97EA5A5",
     True),
    (18, _SK, _PK, "00" * 32, "99" * 100,
     "403B12B0D8555A344175EA7EC746566303321E5DBFA8BE6F091635163ECA79A8"
     "585ED3E3170807E7C03B720FC54C7B23897FCBA0E9D0B4A06894CFD249F22367",
     True),
]

# --- Reference implementation, from the BIP 340 text alone. -------
# secp256k1: y^2 = x^3 + 7 over F_p, generator G, order n.
P = 2 ** 256 - 2 ** 32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def ref_add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    if a[0] == b[0] and (a[1] + b[1]) % P == 0:
        return None
    if a == b:
        slope = 3 * a[0] ** 2 * pow(2 * a[1], -1, P) % P
    else:
        slope = (b[1] - a[1]) * pow(b[0] - a[0], -1, P) % P
    x = (slope ** 2 - a[0] - b[0]) % P
    return (x, (slope * (a[0] - x) - a[1]) % P)


def ref_mul(k, point=G):
    k %= N
    result, addend = None, point
    while k:
        if k & 1:
            result = ref_add(result, addend)
        addend = ref_add(addend, addend)
        k >>= 1
    return result


def ref_lift_x(x):
    if not 0 <= x < P:
        return None
    y_sq = (x ** 3 + 7) % P
    y = pow(y_sq, (P + 1) // 4, P)
    if y * y % P != y_sq:
        return None
    return (x, y if y % 2 == 0 else P - y)


def ref_tagged(tag, msg):
    h = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(h + h + msg).digest()


def ref_sign(secret, msg, aux):
    d = int.from_bytes(secret, "big")
    point = ref_mul(d)
    pub = point[0].to_bytes(32, "big")
    if point[1] % 2:
        d = N - d
    t = (d ^ int.from_bytes(ref_tagged("BIP0340/aux", aux), "big")
         ).to_bytes(32, "big")
    k = int.from_bytes(
        ref_tagged("BIP0340/nonce", t + pub + msg), "big") % N
    r_point = ref_mul(k)
    if r_point[1] % 2:
        k = N - k
    r = r_point[0].to_bytes(32, "big")
    e = int.from_bytes(
        ref_tagged("BIP0340/challenge", r + pub + msg), "big") % N
    return r + ((k + e * d) % N).to_bytes(32, "big")


def ref_verify(pub, msg, sig):
    point = ref_lift_x(int.from_bytes(pub, "big"))
    r = int.from_bytes(sig[:32], "big")
    s = int.from_bytes(sig[32:], "big")
    if point is None or r >= P or s >= N:
        return False
    e = int.from_bytes(
        ref_tagged("BIP0340/challenge", sig[:32] + pub + msg), "big") % N
    r_point = ref_add(ref_mul(s), ref_mul(N - e, point))
    return (r_point is not None and r_point[1] % 2 == 0
            and r_point[0] == r)


COUNTS, FAILURES = {}, []


def check(name, ok, detail=""):
    COUNTS[name] = COUNTS.get(name, 0) + 1
    if not ok:
        FAILURES.append(f"{name}: {detail}")


def refuses(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    except Exception:  # leaked internal error is a failure
        return False
    return False


def main():
    # Anchor 1: every official row, both implementations.
    for index, sk, pk, aux, msg, sig, expected in \
            VECTORS + VECTORS_LONG_MSG:
        pk_b, msg_b, sig_b = (bytes.fromhex(x) for x in (pk, msg, sig))
        check("official vectors (reference)",
              ref_verify(pk_b, msg_b, sig_b) is expected, index)
        if sk:
            check("official vectors (reference)",
                  ref_sign(bytes.fromhex(sk), msg_b,
                           bytes.fromhex(aux)) == sig_b, index)
            check("official vectors (module pubkey)",
                  bip340.pubkey_from_secret(bytes.fromhex(sk)) == pk_b,
                  index)
        if len(msg_b) == 32:
            check("official vectors (module)",
                  bip340.schnorr_verify(pk_b, msg_b, sig_b) is expected,
                  index)
            if sk:
                check("official vectors (module)",
                      bip340.schnorr_sign(bytes.fromhex(sk), msg_b,
                                          bytes.fromhex(aux)) == sig_b,
                      index)
        else:  # documented 32-byte-hash contract
            check("non-32-byte messages refused",
                  bip340.schnorr_verify(pk_b, msg_b, sig_b) is False
                  and refuses(bip340.schnorr_sign, bytes.fromhex(sk),
                              msg_b, bytes(32)), index)

    # Anchor 2: byte-for-byte agreement on labelled test keys
    # (deterministic SHA-256 derivations, never real keys), mixing
    # even-y and odd-y secrets, plus the scalar boundaries.
    scalars = [1, 2, 3, 6, N - 1, N - 6, N // 2]
    for i in range(120):
        digest = hashlib.sha256(
            f"sfd bip340 test key {i}".encode()).digest()
        scalars.append(int.from_bytes(digest, "big") % (N - 1) + 1)
    odd = even = 0
    signed = []
    for i, d in enumerate(scalars):
        sk = d.to_bytes(32, "big")
        point = ref_mul(d)
        odd += point[1] % 2
        even += 1 - point[1] % 2
        msg = hashlib.sha256(f"sfd bip340 test msg {i}".encode()).digest()
        aux = hashlib.sha256(f"sfd bip340 test aux {i}".encode()).digest()
        pub = bip340.pubkey_from_secret(sk)
        check("pubkey = reference x(dG)",
              pub == point[0].to_bytes(32, "big"), i)
        check("compressed = reference parity+x",
              bip340.compressed_pubkey(sk)
              == bytes([2 + point[1] % 2]) + pub, i)
        check("x-only key shared with n-d",
              bip340.pubkey_from_secret((N - d).to_bytes(32, "big"))
              == pub, i)
        sig = bip340.schnorr_sign(sk, msg, aux)
        check("deterministic signature = reference",
              sig == ref_sign(sk, msg, aux), i)
        check("reference verifies module signature",
              ref_verify(pub, msg, sig) is True, i)
        check("module verifies own signature",
              bip340.schnorr_verify(pub, msg, sig) is True, i)
        check("determinism under fixed aux",
              bip340.schnorr_sign(sk, msg, aux) == sig, i)
        check("s in [0,n), r in [0,p)",
              int.from_bytes(sig[32:], "big") < N
              and int.from_bytes(sig[:32], "big") < P, i)
        if i % 20 == 0:
            signed.append((pub, msg, sig))
            fresh = bip340.schnorr_sign(sk, msg)  # random aux
            check("random-aux signature verifies (reference)",
                  ref_verify(pub, msg, fresh) is True, i)
    check("both y parities exercised", odd > 20 and even > 20,
          f"odd={odd} even={even}")

    # Anchor 3a: one-bit tampering, every byte of sig/msg/key.
    for pub, msg, sig in signed:
        for label, blob, rebuild in (
                ("sig", sig, lambda b: (pub, msg, b)),
                ("msg", msg, lambda b: (pub, b, sig)),
                ("key", pub, lambda b: (b, msg, sig))):
            for i in range(len(blob)):
                bad = bytearray(blob)
                bad[i] ^= 1 << (i % 8)
                check(f"one-bit tamper {label}",
                      bip340.schnorr_verify(
                          *rebuild(bytes(bad))) is False, i)
        s = int.from_bytes(sig[32:], "big")
        check("negated s refused",
              bip340.schnorr_verify(
                  pub, msg,
                  sig[:32] + ((N - s) % N).to_bytes(32, "big")) is False)
        check("zero s / zero r refused",
              bip340.schnorr_verify(pub, msg, sig[:32] + bytes(32))
              is False
              and bip340.schnorr_verify(pub, msg, bytes(32) + sig[32:])
              is False)

    # Anchor 3b: curve equation + Legendre symbol judge lift_x;
    # group laws judge the point arithmetic the DLC/FROST paths
    # import (_point_mul/_point_add/_lift_x).
    for x in list(range(0, 400)) + [P - 1, P - 2, G[0]]:
        y_sq = (x ** 3 + 7) % P
        on_curve = pow(y_sq, (P - 1) // 2, P) in (0, 1)
        point = bip340._lift_x(x)
        check("lift_x vs Legendre symbol",
              (point is not None) == on_curve, x)
        if point is not None:
            check("lift_x on curve, even y, same x",
                  point[0] == x and point[1] % 2 == 0
                  and point[1] ** 2 % P == y_sq, x)
    for x in (-1, G[0] - P, P, P + 1, 2 ** 256 - 1):
        check("lift_x field range", bip340._lift_x(x) is None, x)
    check("order: nG = infinity", bip340._point_mul(N) is None)
    check("0G = infinity", bip340._point_mul(0) is None)
    check("(n-1)G = -G",
          bip340._point_mul(N - 1) == (G[0], P - G[1]))
    check("G + (-G) = infinity",
          bip340._point_add(G, (G[0], P - G[1])) is None)
    for a in range(1, 30):
        for b in (1, 2, 7, 29):
            check("(a+b)G = aG + bG",
                  bip340._point_mul(a + b)
                  == bip340._point_add(bip340._point_mul(a),
                                       bip340._point_mul(b)), (a, b))
            check("a(bG) = (ab)G = reference",
                  bip340._point_mul(a, bip340._point_mul(b))
                  == ref_mul(a * b), (a, b))
    for k in scalars[::7]:
        check("Jacobian mul = affine reference",
              bip340._point_mul(k) == ref_mul(k), k)
    for tag in ("BIP0340/aux", "BIP0340/nonce", "BIP0340/challenge"):
        check("tagged hash = spec formula",
              bip340._tagged_hash(tag, b"sfd") == ref_tagged(tag, b"sfd"),
              tag)

    # Boundaries and input types: domain refusal, never a leaked
    # exception, never silent acceptance. Verify returns False.
    pub, msg, sig = signed[0]
    sk = (3).to_bytes(32, "big")
    for value in (0, N, N + 1, 2 ** 256 - 1):
        bad = value.to_bytes(32, "big")
        check("secret range refused everywhere",
              refuses(bip340.pubkey_from_secret, bad)
              and refuses(bip340.compressed_pubkey, bad)
              and refuses(bip340.schnorr_sign, bad, msg, bytes(32)),
              value)
    for r in (P, P + 1, 2 ** 256 - 1):
        check("r >= p refused",
              bip340.schnorr_verify(
                  pub, msg, r.to_bytes(32, "big") + sig[32:]) is False)
    for s in (N, N + 1, 2 ** 256 - 1):
        check("s >= n refused",
              bip340.schnorr_verify(
                  pub, msg, sig[:32] + s.to_bytes(32, "big")) is False)
    for x in (P, P + 1, 2 ** 256 - 1, 0, 5):  # 0 and 5: not on curve
        check("bad public key refused",
              bip340.schnorr_verify(x.to_bytes(32, "big"), msg, sig)
              is False, x)
    bad_inputs = [None, 0, 123, True, False, 1.5, "a" * 32, "a" * 64,
                  list(sk), tuple(sk), {"k": 1}, b"", bytes(1),
                  bytes(31), bytes(33), bytes(63), bytes(65)]
    for bad in bad_inputs:
        check("verify never raises",
              bip340.schnorr_verify(bad, msg, sig) is False
              and bip340.schnorr_verify(pub, bad, sig) is False
              and bip340.schnorr_verify(pub, msg, bad) is False,
              repr(bad)[:40])
        check("sign/pubkey/compressed domain refusal",
              refuses(bip340.pubkey_from_secret, bad)
              and refuses(bip340.compressed_pubkey, bad)
              and refuses(bip340.schnorr_sign, bad, msg, bytes(32))
              and refuses(bip340.schnorr_sign, sk, bad, bytes(32)),
              repr(bad)[:40])
        if bad is not None:  # None aux means fresh randomness
            check("aux_rand domain refusal",
                  refuses(bip340.schnorr_sign, sk, msg, bad),
                  repr(bad)[:40])
    check("bytearray accepted as bytes",
          bip340.schnorr_verify(bytearray(pub), bytearray(msg),
                                bytearray(sig)) is True
          and bip340.pubkey_from_secret(bytearray(sk))
          == bip340.pubkey_from_secret(sk))

    total = sum(COUNTS.values())
    print("SFD BIP340 core verification (anchors: all 19 official "
          "BIP 340 test vectors, an affine reference implementation "
          "written from the specification in this file, and "
          "algebraic properties -- curve equation, Legendre symbol, "
          "group laws, one-bit tampering, range boundaries; the "
          "module is never its own oracle)")
    for name in sorted(COUNTS):
        print(f"  {name}: {COUNTS[name]} checks")
    print(f"  TOTAL: {total} checks, {len(FAILURES)} failures")
    for failure in FAILURES[:20]:
        print(f"FAIL {failure}", file=sys.stderr)
    if FAILURES:
        return 1
    print("All properties hold. Honest limits: property verification "
          "is not a formal proof and not an independent audit; pure "
          "Python is not constant time and no side-channel "
          "resistance is claimed; messages are 32-byte hashes only, "
          "so official rows 15-18 are refused by contract while "
          "verifying under the reference; test keys only, no "
          "mainnet, no real funds.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
