# Offline tests for the DLC announcement/attestation half of WP3
# (dlc.py). The pinned vector below is shared with the Rust crate
# (sfd-vault/src/adaptor.rs, test
# `python_oracle_vector_matches_rust_outcome_point`): the Python
# oracle's outcome point and revealed secret must be byte-identical
# to the Rust `oracle_outcome_adaptor_point` /
# `oracle_attestation_secret` for the same vault, step and keys, or
# the reveal completes nothing on chain.

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bip340  # noqa: E402
import dlc  # noqa: E402
from bip340 import compressed_pubkey, pubkey_from_secret  # noqa: E402


def secret(i):
    return i.to_bytes(32, "big")


# Prototype SATUSD vault (secrets 1/2, US$ 100 at 90,000, created
# 1_700_000_000) -- the Rust terms::tests fixture.
VAULT_ID = dlc.vault_id(compressed_pubkey(secret(1)),
                        compressed_pubkey(secret(2)),
                        "USD", 9_000_000, 10_000, 1_700_000_000)


def announcement(oracle=3, nonce=4, **overrides):
    kwargs = dict(event_id="satusd-prototype-settle",
                  vault_id_hex=VAULT_ID.hex(), currency="USD",
                  maturity=1_700_604_800, now=1_700_000_000)
    kwargs.update(overrides)
    return dlc.make_announcement(secret(oracle), secret(nonce), **kwargs)


class AnnouncementTest(unittest.TestCase):
    def test_pinned_vector_matches_rust_crate(self):
        self.assertEqual(
            VAULT_ID.hex(),
            "7cf6424a526ddd91dde3df85f61046fcc2a19d59be3bbfd7c70c54444db327e1")
        ann = announcement()
        self.assertEqual(dlc.verify_announcement(ann), [])
        # Step 120 (+10%): user 101,010 / HP 121,212 sats.
        message = dlc.cet_message(VAULT_ID, 120, 11_000, 101_010, 121_212)
        self.assertEqual(
            message.hex(),
            "1af0833ff6076471d9db1e7436d541d2c5c32bfabe134cd3d5b3ff7f2276da18")
        self.assertEqual(
            dlc.outcome_adaptor_point(ann, message),
            "02b5e7040e5313128126ef5a5b51b59be74cf15e5d3fb4457e303c79e2cc94877b")
        with tempfile.TemporaryDirectory() as tmp:
            att = dlc.attest(ann, secret(3), secret(4), step=120,
                             price_bps=11_000, user_sats=101_010,
                             hp_sats=121_212,
                             registry_path=f"{tmp}/used.json")
        self.assertEqual(
            att["secret"],
            "0722ec5e5b8b7f5701c99b47dff1461555bb0fee4469fb520d1583243b3bdfa4")
        self.assertTrue(dlc.verify_attestation(ann, message, att["secret"]))

    def test_odd_y_secrets_are_parity_normalized(self):
        # Secrets 6 and 11 have odd-y points (0x03 compressed). The
        # announcement must carry the even-y forms the Rust
        # pre-signing accepts, and the reveal must still land on
        # the announced outcome point.
        self.assertEqual(compressed_pubkey(secret(6))[0], 0x03)
        self.assertEqual(compressed_pubkey(secret(11))[0], 0x03)
        ann = announcement(oracle=6, nonce=11)
        self.assertTrue(ann["oracle_pubkey"].startswith("02"))
        self.assertTrue(ann["nonce_pubkey"].startswith("02"))
        self.assertEqual(
            ann["oracle_pubkey"][2:], pubkey_from_secret(secret(6)).hex())
        self.assertEqual(dlc.verify_announcement(ann), [])
        with tempfile.TemporaryDirectory() as tmp:
            att = dlc.attest(ann, secret(6), secret(11), step=120,
                             price_bps=11_000, user_sats=101_010,
                             hp_sats=121_212,
                             registry_path=f"{tmp}/used.json")
        message = dlc.cet_message(VAULT_ID, 120, 11_000, 101_010, 121_212)
        self.assertTrue(dlc.verify_attestation(ann, message, att["secret"]))

    def test_tampered_announcement_is_refused(self):
        ann = announcement()
        for field, value in (("maturity", 1_700_604_801),
                             ("currency", "EUR"),
                             ("nonce_pubkey",
                              compressed_pubkey(secret(5)).hex())):
            forged = dict(ann, **{field: value})
            self.assertNotEqual(dlc.verify_announcement(forged), [],
                                f"tampered {field} must fail")
        # An odd-y key in the announcement is refused outright: the
        # Rust pre-signing would encrypt under a different point
        # than the reveal completes.
        odd = dict(ann, nonce_pubkey=compressed_pubkey(secret(6)).hex())
        failures = dlc.verify_announcement(odd)
        self.assertTrue(any("even-y" in f for f in failures))
        # Pinned-key check: a different oracle's announcement does
        # not pass as the pinned oracle.
        other = announcement(oracle=5, nonce=7)
        self.assertNotEqual(
            dlc.verify_announcement(
                other, oracle_xonly=pubkey_from_secret(secret(3))), [])


    def test_exact_shape_and_canonical_form_judged(self):
        # Extra fields, a missing/non-string event_id, an
        # announced_at at/after maturity, and uppercase hex all
        # verified clean when the oracle had signed that shape:
        # nothing judged them. Uppercase keys are worse than
        # cosmetic -- attest() compares against lowercase hex and
        # the used-nonce registry keys on the string.
        import hashlib

        from bip340 import schnorr_sign

        def resigned(mutated):
            mutated["signature"] = schnorr_sign(
                secret(3),
                hashlib.sha256(dlc._canonical(mutated)).digest()).hex()
            return mutated

        ann = announcement()
        for mutate in (
                lambda a: a.update(beneficiary="attacker"),
                lambda a: a.pop("event_id"),
                lambda a: a.update(event_id={"x": 1}),
                lambda a: a.update(event_id=""),
                lambda a: a.update(announced_at=a["maturity"]),
                lambda a: a.update(vault_id=a["vault_id"].upper()),
                lambda a: a.update(nonce_pubkey=a["nonce_pubkey"].upper())):
            forged = dict(ann)
            mutate(forged)
            self.assertNotEqual(
                dlc.verify_announcement(resigned(forged)), [], mutate)
        # A non-canonical signature string is refused even before
        # the signature check proper.
        forged = dict(ann, signature="AB" * 64)
        self.assertTrue(any("canonical" in f
                            for f in dlc.verify_announcement(forged)))
        self.assertNotEqual(dlc.verify_announcement([]), [])
        # The producer refuses the same shapes up front.
        with self.assertRaises(ValueError):
            announcement(event_id="")
        with self.assertRaises(ValueError):
            announcement(maturity=1_700_000_000)
        # attest() refuses non-integer outcomes instead of
        # truncating them into a different CET (nonce unburned).
        with tempfile.TemporaryDirectory() as tmp:
            registry = f"{tmp}/used.json"
            for kwargs in (dict(step=120.9), dict(step=True),
                           dict(user_sats=101_010.5),
                           dict(hp_sats=-1)):
                call = dict(step=120, price_bps=11_000,
                            user_sats=101_010, hp_sats=121_212,
                            registry_path=registry)
                call.update(kwargs)
                with self.assertRaises(ValueError, msg=kwargs):
                    dlc.attest(ann, secret(3), secret(4), **call)
            att = dlc.attest(ann, secret(3), secret(4), step=120,
                             price_bps=11_000, user_sats=101_010,
                             hp_sats=121_212, registry_path=registry)
            self.assertIn("secret", att)


class AttestationTest(unittest.TestCase):
    def test_secret_completes_only_the_attested_step(self):
        ann = announcement()
        with tempfile.TemporaryDirectory() as tmp:
            att = dlc.attest(ann, secret(3), secret(4), step=120,
                             price_bps=11_000, user_sats=101_010,
                             hp_sats=121_212,
                             registry_path=f"{tmp}/used.json")
        for step, bps, user, hp in ((0, 5_000, 222_222, 0),
                                    (119, 10_950, 101_471, 120_751),
                                    (121, 11_050, 100_553, 121_669),
                                    (300, 20_000, 55_556, 166_666)):
            message = dlc.cet_message(VAULT_ID, step, bps, user, hp)
            self.assertFalse(
                dlc.verify_attestation(ann, message, att["secret"]),
                f"step {step} must not complete with step 120's secret")

    def test_second_reveal_under_one_nonce_is_refused(self):
        ann = announcement()
        with tempfile.TemporaryDirectory() as tmp:
            registry = f"{tmp}/used.json"
            first = dlc.attest(ann, secret(3), secret(4), step=120,
                               price_bps=11_000, user_sats=101_010,
                               hp_sats=121_212, registry_path=registry)
            # A different outcome under the burned nonce is the
            # second reveal that recovers the oracle key: refused.
            # The registry survives across calls (it is a file, not
            # process state).
            with self.assertRaises(dlc.NonceReuseError):
                dlc.attest(ann, secret(3), secret(4), step=121,
                           price_bps=11_050, user_sats=100_553,
                           hp_sats=121_669, registry_path=registry)
            # The same outcome again returns the identical recorded
            # attestation -- re-issuing one secret is not a second
            # reveal, and it is the recovery path when the first
            # output was lost after the burn.
            again = dlc.attest(ann, secret(3), secret(4), step=120,
                               price_bps=11_000, user_sats=101_010,
                               hp_sats=121_212, registry_path=registry)
            self.assertEqual(again, first)

    def test_attestation_recoverable_after_burn_without_secrets(self):
        # The burn used to record only event/vault/message, and a
        # second attest() -- even for the same outcome -- refused
        # (reproduced 2026-12-14). A crash or lost output file
        # after the burn, with the nonce secret destroyed as the
        # runbook requires, stranded the vault on its refund
        # timelock although the oracle had attested. The burn now
        # records the outcome and the attestation secret, and
        # recover_attestation re-releases exactly that record --
        # no oracle/nonce secret needed, re-verified against the
        # announcement. A substituted recorded secret, a record
        # for another event, a legacy burn, and an unburned nonce
        # all refuse.
        import json

        ann = announcement()
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "used.json"
            with self.assertRaises(ValueError):  # nothing burned yet
                dlc.recover_attestation(ann, str(registry))
            first = dlc.attest(ann, secret(3), secret(4), step=120,
                               price_bps=11_000, user_sats=101_010,
                               hp_sats=121_212,
                               registry_path=str(registry))
            # Output lost, nonce secret destroyed: recovery needs
            # only the announcement and the registry.
            self.assertEqual(
                dlc.recover_attestation(ann, str(registry)), first)
            book = json.loads(registry.read_text())
            record = book["used_nonce_pubkeys"][ann["nonce_pubkey"]]
            # Substituted secret: well-formed, wrong outcome point.
            forged = json.loads(registry.read_text())
            forged["used_nonce_pubkeys"][ann["nonce_pubkey"]][
                "attestation_secret"] = secret(9).hex()
            registry.write_text(json.dumps(forged))
            with self.assertRaises(ValueError):
                dlc.recover_attestation(ann, str(registry))
            with self.assertRaises(ValueError):
                dlc.attest(ann, secret(3), secret(4), step=120,
                           price_bps=11_000, user_sats=101_010,
                           hp_sats=121_212, registry_path=str(registry))
            # Outcome fields edited so the message no longer
            # recomputes: refused on load, before any re-release.
            forged = json.loads(registry.read_text())
            forged["used_nonce_pubkeys"][ann["nonce_pubkey"]].update(
                attestation_secret=record["attestation_secret"],
                user_sats=222_222, hp_sats=0)
            registry.write_text(json.dumps(forged))
            with self.assertRaises(ValueError):
                dlc.recover_attestation(ann, str(registry))
            # Legacy burn (pre-2026-12-14 shape): burned, but the
            # outcome/secret were never stored, so there is
            # nothing to re-release without the secrets.
            legacy = {"used_nonce_pubkeys": {ann["nonce_pubkey"]: {
                "event_id": ann["event_id"],
                "vault_id": ann["vault_id"],
                "message": first["message"],
                "attested_at": 1_700_000_000}}}
            registry.write_text(json.dumps(legacy))
            with self.assertRaises(ValueError):
                dlc.recover_attestation(ann, str(registry))
            # With both secrets still in hand, the same outcome
            # recomputes byte-identically and is returned; a
            # different outcome still refuses.
            self.assertEqual(
                dlc.attest(ann, secret(3), secret(4), step=120,
                           price_bps=11_000, user_sats=101_010,
                           hp_sats=121_212,
                           registry_path=str(registry)), first)
            with self.assertRaises(dlc.NonceReuseError):
                dlc.attest(ann, secret(3), secret(4), step=121,
                           price_bps=11_050, user_sats=100_553,
                           hp_sats=121_669,
                           registry_path=str(registry))

    def test_registry_refuses_ambiguous_or_malformed_files(self):
        # The registry is the only record standing between a
        # burned nonce and a second reveal, but it was parsed
        # last-wins: a file carrying the burned book first and an
        # empty "used_nonce_pubkeys": {} second loaded as an
        # empty registry (reproduced), un-burning the nonce. A
        # non-object file crashed with AttributeError, and an
        # uppercase nonce key would never match the lowercase
        # announcement key attest looks up. All refuse as
        # ValueError before any reveal; the honest registry the
        # writer emits still loads and still refuses reuse.
        ann = announcement()
        nonce = ann["nonce_pubkey"]
        cases = [
            '{"used_nonce_pubkeys": {"%s": {"event_id": "e1"}}, '
            '"used_nonce_pubkeys": {}}' % nonce,
            '{"used_nonce_pubkeys": {"%s": {"event_id": "e1"}, '
            '"%s": {}}}' % (nonce, nonce),
            "[]",
            "null",
            '{"used_nonce_pubkeys": {}, "extra": {}}',
            '{"used_nonce_pubkeys": {"%s": {"event_id": "e1"}}}' % (
                nonce.upper()),
            '{"used_nonce_pubkeys": {"%s": "burned"}}' % nonce,
            '{"used_nonce_pubkeys": {"zz": {}}}',
            '{"used_nonce_pubkeys": {"%s": {"attested_at": NaN}}}'
            % nonce,
        ]
        for text in cases:
            with tempfile.TemporaryDirectory() as tmp:
                registry = Path(tmp) / "used.json"
                registry.write_text(text)
                with self.assertRaises(ValueError, msg=text):
                    dlc.attest(ann, secret(3), secret(4), step=120,
                               price_bps=11_000, user_sats=101_010,
                               hp_sats=121_212,
                               registry_path=str(registry))
                # Refused before the burn/reveal: file untouched.
                self.assertEqual(registry.read_text(), text)

    def test_burn_is_durable_exclusive_and_never_follows_symlinks(self):
        # The burn used to write through a predictable
        # "<registry>.tmp" with no lock and no fsync (reproduced
        # 2026-12-14): a planted symlink there was followed, its
        # target overwritten, and the registry left as a symlink
        # to the target; two concurrent attestations could both
        # read the empty book and both reveal under one nonce;
        # and a power loss after the rename could resurrect the
        # pre-burn book. Each ends in a second reveal, which
        # recovers the oracle key.
        import os
        import stat
        import threading
        from unittest import mock

        ann = announcement()
        with tempfile.TemporaryDirectory() as tmp:
            victim = Path(tmp) / "victim.txt"
            victim.write_text("important")
            registry = Path(tmp) / "used.json"
            os.symlink(victim, str(registry) + ".tmp")
            real_fsync = os.fsync
            with mock.patch.object(dlc.os, "fsync",
                                   wraps=real_fsync) as fsync:
                dlc.attest(ann, secret(3), secret(4), step=120,
                           price_bps=11_000, user_sats=101_010,
                           hp_sats=121_212,
                           registry_path=str(registry))
            # Temp file and directory both fsynced before the
            # reveal is computed, the planted symlink's target
            # untouched, and the registry a regular 0600 file.
            self.assertGreaterEqual(fsync.call_count, 2)
            self.assertEqual(victim.read_text(), "important")
            self.assertFalse(registry.is_symlink())
            self.assertEqual(
                stat.S_IMODE(registry.stat().st_mode), 0o600)
            with self.assertRaises(dlc.NonceReuseError):
                dlc.attest(ann, secret(3), secret(4), step=121,
                           price_bps=11_050, user_sats=100_553,
                           hp_sats=121_669,
                           registry_path=str(registry))
        # A registry that is itself a symlink refuses outright:
        # the book checked must be the book that persists.
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "elsewhere.json"
            target.write_text('{"used_nonce_pubkeys": {}}')
            registry = Path(tmp) / "used.json"
            os.symlink(target, registry)
            with self.assertRaises(ValueError):
                dlc.attest(ann, secret(3), secret(4), step=120,
                           price_bps=11_000, user_sats=101_010,
                           hp_sats=121_212,
                           registry_path=str(registry))
            self.assertEqual(target.read_text(),
                             '{"used_nonce_pubkeys": {}}')
        # Concurrent attestations under one nonce: exactly one
        # reveal, the other refused -- never both.
        with tempfile.TemporaryDirectory() as tmp:
            registry = f"{tmp}/used.json"
            barrier = threading.Barrier(2)
            outcomes = []

            def reveal(step, bps, user, hp):
                barrier.wait()
                try:
                    dlc.attest(ann, secret(3), secret(4), step=step,
                               price_bps=bps, user_sats=user,
                               hp_sats=hp, registry_path=registry)
                    outcomes.append("revealed")
                except dlc.NonceReuseError:
                    outcomes.append("refused")

            threads = [threading.Thread(
                           target=reveal,
                           args=(120, 11_000, 101_010, 121_212)),
                       threading.Thread(
                           target=reveal,
                           args=(121, 11_050, 100_553, 121_669))]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(sorted(outcomes), ["refused", "revealed"])

    def test_two_reveals_would_recover_the_oracle_key(self):
        # Why the registry exists, measured: bypassing it (two
        # registries, as two careless operators would) and solving
        # s_1 - s_2 = (e_1 - e_2)*x recovers the oracle secret.
        ann = announcement()
        reveals = []
        for step, bps, user, hp in ((120, 11_000, 101_010, 121_212),
                                    (121, 11_050, 100_553, 121_669)):
            with tempfile.TemporaryDirectory() as tmp:
                att = dlc.attest(ann, secret(3), secret(4), step=step,
                                 price_bps=bps, user_sats=user, hp_sats=hp,
                                 registry_path=f"{tmp}/used.json")
            message = dlc.cet_message(VAULT_ID, step, bps, user, hp)
            reveals.append((int(att["secret"], 16),
                            dlc.outcome_challenge(ann, message)))
        (s1, e1), (s2, e2) = reveals
        n = bip340._N
        recovered = (s1 - s2) * pow(e1 - e2, -1, n) % n
        self.assertEqual(recovered, 3)

    def test_wrong_secrets_and_off_grid_outcomes_refused(self):
        ann = announcement()
        with tempfile.TemporaryDirectory() as tmp:
            registry = f"{tmp}/used.json"
            with self.assertRaises(ValueError):  # wrong oracle secret
                dlc.attest(ann, secret(5), secret(4), step=120,
                           price_bps=11_000, user_sats=101_010,
                           hp_sats=121_212, registry_path=registry)
            with self.assertRaises(ValueError):  # wrong nonce secret
                dlc.attest(ann, secret(3), secret(5), step=120,
                           price_bps=11_000, user_sats=101_010,
                           hp_sats=121_212, registry_path=registry)
            with self.assertRaises(ValueError):  # bps off the grid step
                dlc.attest(ann, secret(3), secret(4), step=120,
                           price_bps=11_001, user_sats=101_010,
                           hp_sats=121_212, registry_path=registry)
            with self.assertRaises(ValueError):  # tail, wrong sentinel
                dlc.attest(ann, secret(3), secret(4), step=301,
                           price_bps=20_050, user_sats=55_000,
                           hp_sats=167_222, registry_path=registry)
            with self.assertRaises(ValueError):  # step outside outcomes
                dlc.attest(ann, secret(3), secret(4), step=303,
                           price_bps=0, user_sats=55_000,
                           hp_sats=167_222, registry_path=registry)
            # Refusals happen before the burn: the nonce is still
            # usable for the real attestation.
            att = dlc.attest(ann, secret(3), secret(4), step=120,
                             price_bps=11_000, user_sats=101_010,
                             hp_sats=121_212, registry_path=registry)
            self.assertIn("secret", att)


if __name__ == "__main__":
    unittest.main()
