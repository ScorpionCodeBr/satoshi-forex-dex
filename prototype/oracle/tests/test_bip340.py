# Dedicated tests for the BIP340 Schnorr core (prototype/oracle/bip340.py).
#
# Until this file the module was only exercised indirectly and pinned
# to test vector 0 in test_oracle.py. The anchor here is external:
# the official BIP 340 test vectors, fetched 2026-12-17 from
# https://github.com/bitcoin/bips/blob/master/bip-0340/test-vectors.csv
# (rows 0-14; rows 15-18 use messages that are not 32 bytes, which
# this module refuses by its documented contract -- see
# scripts/verify_bip340_properties.py, where an independent
# reference implementation verifies all 19 rows and the module's
# refusal of 15-18 is recorded as a deliberate restriction).
#
# Test only. The secret keys below are the public BIP 340 vectors or
# small labelled test integers. No mainnet keys, no real funds.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bip340  # noqa: E402
from bip340 import (  # noqa: E402
    compressed_pubkey, pubkey_from_secret, schnorr_sign, schnorr_verify)

P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141

# Official BIP 340 test-vectors.csv rows 0-14, verbatim:
# (index, secret key or "", public key, aux_rand or "", message,
#  signature, verification result)
VECTORS = [
    (0, "0000000000000000000000000000000000000000000000000000000000000003",
     "F9308A019258C31049344F85F89D5229B531C845836F99B08601F113BCE036F9",
     "0000000000000000000000000000000000000000000000000000000000000000",
     "0000000000000000000000000000000000000000000000000000000000000000",
     "E907831F80848D1069A5371B402410364BDF1C5F8307B0084C55F1CE2DCA8215"
     "25F66A4A85EA8B71E482A74F382D2CE5EBEEE8FDB2172F477DF4900D310536C0",
     True),
    (1, "B7E151628AED2A6ABF7158809CF4F3C762E7160F38B4DA56A784D9045190CFEF",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "0000000000000000000000000000000000000000000000000000000000000001",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "6896BD60EEAE296DB48A229FF71DFE071BDE413E6D43F917DC8DCF8C78DE3341"
     "8906D11AC976ABCCB20B091292BFF4EA897EFCB639EA871CFA95F6DE339E4B0A",
     True),
    (2, "C90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B14E5C9",
     "DD308AFEC5777E13121FA72B9CC1B7CC0139715309B086C960E18FD969774EB8",
     "C87AA53824B4D7AE2EB035A2B5BBBCCC080E76CDC6D1692C4B0B62D798E6D906",
     "7E2D58D8B3BCDF1ABADEC7829054F90DDA9805AAB56C77333024B9D0A508B75C",
     "5831AAEED7B44BB74E5EAB94BA9D4294C49BCF2A60728D8B4C200F50DD313C1"
     "BAB745879A5AD954A72C45A91C3A51D3C7ADEA98D82F8481E0E1E03674A6F3FB7",
     True),
    (3, "0B432B2677937381AEF05BB02A66ECD012773062CF3FA2549E44F58ED2401710",
     "25D1DFF95105F5253C4022F628A996AD3A0D95FBF21D468A1B33F8C160D8F517",
     "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF",
     "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF",
     "7EB0509757E246F19449885651611CB965ECC1A187DD51B64FDA1EDC9637D5EC9"
     "7582B9CB13DB3933705B32BA982AF5AF25FD78881EBB32771FC5922EFC66EA3",
     True),
    (4, "",
     "D69C3509BB99E412E68B0FE8544E72837DFA30746D8BE2AA65975F29D22DC7B9",
     "",
     "4DF3C3F68FCC83B27E9D42C90431A72499F17875C81A599B566C9889B9696703",
     "00000000000000000000003B78CE563F89A0ED9414F5AA28AD0D96D6795F9C63"
     "76AFB1548AF603B3EB45C9F8207DEE1060CB71C04E80F593060B07D28308D7F4",
     True),
    (5, "",
     "EEFDEA4CDB677750A420FEE807EACF21EB9898AE79B9768766E4FAA04A2D4A34",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "6CFF5C3BA86C69EA4B7376F31A9BCB4F74C1976089B2D9963DA2E5543E177769"
     "69E89B4C5564D00349106B8497785DD7D1D713A8AE82B32FA79D5F7FC407D39B",
     False),  # public key not on the curve
    (6, "",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "FFF97BD5755EEEA420453A14355235D382F6472F8568A18B2F057A1460297556"
     "3CC27944640AC607CD107AE10923D9EF7A73C643E166BE5EBEAFA34B1AC553E2",
     False),  # has_even_y(R) is false
    (7, "",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "1FA62E331EDBC21C394792D2AB1100A7B432B013DF3F6FF4F99FCB33E0E1515"
     "F28890B3EDB6E7189B630448B515CE4F8622A954CFE545735AAEA5134FCCDB2BD",
     False),  # negated message
    (8, "",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "6CFF5C3BA86C69EA4B7376F31A9BCB4F74C1976089B2D9963DA2E5543E177769"
     "961764B3AA9B2FFCB6EF947B6887A226E8D7C93E00C5ED0C1834FF0D0C2E6DA6",
     False),  # negated s value
    (9, "",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "0000000000000000000000000000000000000000000000000000000000000000"
     "123DDA8328AF9C23A94C1FEECFD123BA4FB73476F0D594DCB65C6425BD186051",
     False),  # sG - eP is infinite, x(inf) as 0
    (10, "",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "0000000000000000000000000000000000000000000000000000000000000001"
     "7615FBAF5AE28864013C099742DEADB4DBA87F11AC6754F93780D5A1837CF197",
     False),  # sG - eP is infinite, x(inf) as 1
    (11, "",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "4A298DACAE57395A15D0795DDBFD1DCB564DA82B0F269BC70A74F8220429BA1"
     "D69E89B4C5564D00349106B8497785DD7D1D713A8AE82B32FA79D5F7FC407D39B",
     False),  # sig[0:32] is not an X coordinate on the curve
    (12, "",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F"
     "69E89B4C5564D00349106B8497785DD7D1D713A8AE82B32FA79D5F7FC407D39B",
     False),  # sig[0:32] is equal to field size
    (13, "",
     "DFF1D77F2A671C5F36183726DB2341BE58FEAE1DA2DECED843240F7B502BA659",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "6CFF5C3BA86C69EA4B7376F31A9BCB4F74C1976089B2D9963DA2E5543E177769"
     "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141",
     False),  # sig[32:64] is equal to curve order
    (14, "",
     "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC30",
     "",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "6CFF5C3BA86C69EA4B7376F31A9BCB4F74C1976089B2D9963DA2E5543E177769"
     "69E89B4C5564D00349106B8497785DD7D1D713A8AE82B32FA79D5F7FC407D39B",
     False),  # public key exceeds the field size
]

SECRET = (3).to_bytes(32, "big")          # labelled test key
MSG = bytes(32)
PUB = pubkey_from_secret(SECRET)
SIG = schnorr_sign(SECRET, MSG, bytes(32))


class OfficialVectorTest(unittest.TestCase):
    def test_all_rows_verify_as_published(self):
        for index, _sk, pk, _aux, msg, sig, expected in VECTORS:
            with self.subTest(index=index):
                self.assertIs(
                    schnorr_verify(bytes.fromhex(pk), bytes.fromhex(msg),
                                   bytes.fromhex(sig)),
                    expected)

    def test_signing_rows_reproduce_exactly(self):
        for index, sk, pk, aux, msg, sig, _expected in VECTORS:
            if not sk:
                continue
            with self.subTest(index=index):
                self.assertEqual(pubkey_from_secret(bytes.fromhex(sk)),
                                 bytes.fromhex(pk))
                self.assertEqual(
                    schnorr_sign(bytes.fromhex(sk), bytes.fromhex(msg),
                                 bytes.fromhex(aux)),
                    bytes.fromhex(sig))

    def test_non_32_byte_messages_refused_by_contract(self):
        # Rows 15-18 of the CSV (0/1/17/100-byte messages) are valid
        # BIP340, but this module signs 32-byte hashes only.
        for length in (0, 1, 17, 31, 33, 100):
            with self.assertRaises(ValueError):
                schnorr_sign(SECRET, bytes(length), bytes(32))
            self.assertIs(schnorr_verify(PUB, bytes(length), SIG), False)


class TamperTest(unittest.TestCase):
    def test_every_signature_byte_flip_fails(self):
        for i in range(64):
            bad = bytearray(SIG)
            bad[i] ^= 1
            self.assertIs(schnorr_verify(PUB, MSG, bytes(bad)), False, i)

    def test_message_and_key_flips_fail(self):
        for i in (0, 15, 31):
            bad = bytearray(MSG)
            bad[i] ^= 1
            self.assertIs(schnorr_verify(PUB, bytes(bad), SIG), False)
            bad = bytearray(PUB)
            bad[i] ^= 1
            self.assertIs(schnorr_verify(bytes(bad), MSG, SIG), False)

    def test_range_boundaries(self):
        self.assertIs(schnorr_verify(P.to_bytes(32, "big"), MSG, SIG), False)
        self.assertIs(schnorr_verify(PUB, MSG,
                                     P.to_bytes(32, "big") + SIG[32:]), False)
        self.assertIs(schnorr_verify(PUB, MSG,
                                     SIG[:32] + N.to_bytes(32, "big")), False)
        self.assertIs(schnorr_verify(PUB, MSG, bytes(64)), False)
        self.assertIs(schnorr_verify(bytes(32), MSG, SIG), False)

    def test_odd_y_secret_signs_for_its_xonly_key(self):
        # 6*G has odd y (pinned in test_dlc.py); the x-only key is the
        # same as for n-6, and both secrets must produce signatures
        # that verify against it.
        odd = (6).to_bytes(32, "big")
        even = (N - 6).to_bytes(32, "big")
        self.assertEqual(compressed_pubkey(odd)[0], 0x03)
        self.assertEqual(compressed_pubkey(even)[0], 0x02)
        self.assertEqual(pubkey_from_secret(odd), pubkey_from_secret(even))
        for sk in (odd, even):
            sig = schnorr_sign(sk, MSG, bytes(32))
            self.assertIs(
                schnorr_verify(pubkey_from_secret(odd), MSG, sig), True)

    def test_deterministic_aux_and_bytearray_accepted(self):
        self.assertEqual(schnorr_sign(SECRET, MSG, bytes(32)), SIG)
        self.assertIs(schnorr_verify(bytearray(PUB), bytearray(MSG),
                                     bytearray(SIG)), True)
        self.assertEqual(pubkey_from_secret(bytearray(SECRET)), PUB)


class InputRefusalTest(unittest.TestCase):
    """Regressions for the defects found 2026-12-17: verification
    raised TypeError on non-bytes input despite its documented
    "returns False instead of raising" contract; signing/key
    derivation leaked TypeError or silently accepted a list of ints;
    compressed_pubkey validated nothing (0 and n crashed on the
    point at infinity, n+1 wrapped to the generator, a 1-byte
    secret was accepted); _lift_x accepted negative x congruent to
    a curve point and returned the negative coordinate."""

    BAD = (None, 123, True, 1.5, "a" * 32, list(SECRET), {"k": 1})

    def test_verify_returns_false_never_raises(self):
        for bad in self.BAD + ("a" * 64, b"", bytes(31), bytes(33)):
            self.assertIs(schnorr_verify(bad, MSG, SIG), False, repr(bad))
            self.assertIs(schnorr_verify(PUB, bad, SIG), False, repr(bad))
            self.assertIs(schnorr_verify(PUB, MSG, bad), False, repr(bad))

    def test_sign_and_pubkey_raise_value_error_only(self):
        for bad in self.BAD + (b"", bytes(31), bytes(33)):
            with self.assertRaises(ValueError, msg=repr(bad)):
                pubkey_from_secret(bad)
            with self.assertRaises(ValueError, msg=repr(bad)):
                schnorr_sign(bad, MSG, bytes(32))
            with self.assertRaises(ValueError, msg=repr(bad)):
                schnorr_sign(SECRET, bad, bytes(32))
        for bad in self.BAD[1:] + (b"", bytes(31)):
            with self.assertRaises(ValueError, msg=repr(bad)):
                schnorr_sign(SECRET, MSG, bad)

    def test_secret_range_everywhere(self):
        for value in (0, N, N + 1, 2 ** 256 - 1):
            sk = value.to_bytes(32, "big")
            with self.assertRaises(ValueError):
                pubkey_from_secret(sk)
            with self.assertRaises(ValueError):
                schnorr_sign(sk, MSG, bytes(32))
            with self.assertRaises(ValueError):
                compressed_pubkey(sk)
        for value in (1, N - 1):
            sk = value.to_bytes(32, "big")
            self.assertEqual(len(pubkey_from_secret(sk)), 32)
            self.assertEqual(len(compressed_pubkey(sk)), 33)

    def test_compressed_pubkey_shape_and_types(self):
        for bad in self.BAD + (b"\x03", bytes(31), bytes(33)):
            with self.assertRaises(ValueError, msg=repr(bad)):
                compressed_pubkey(bad)
        # Generator, known constant: 1*G, even y.
        self.assertEqual(
            compressed_pubkey((1).to_bytes(32, "big")).hex(),
            "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815"
            "b16f81798")

    def test_lift_x_field_range(self):
        gx = int.from_bytes(pubkey_from_secret((1).to_bytes(32, "big")),
                            "big")
        self.assertIsNone(bip340._lift_x(gx - P))
        self.assertIsNone(bip340._lift_x(-1))
        self.assertIsNone(bip340._lift_x(P))
        self.assertEqual(bip340._lift_x(gx)[0], gx)


if __name__ == "__main__":
    unittest.main()
