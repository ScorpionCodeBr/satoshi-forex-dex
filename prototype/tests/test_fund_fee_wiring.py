# Insured terms v2 wired into the Rust builder and the drivers
# (DECISIONS.md section 43 remainder): the binary's premium and
# insured id re-checked against fund_l1.py live, slice for slice;
# the secret-free funding PSBT carrying the exact fee output to a
# real n-of-n fund script; the refusals (dust, a foreign epoch
# length, grid-v2 beside insured-v2, insurance without a cohort
# pin); and the WP5 driver end to end -- dust at its capped
# prototype scale told by name, then, with the cap raised in the
# test only, a real-notional insured cohort setup whose record,
# PSBT and status all carry the same premium, and a tampered
# recording that no longer re-derives.
#
# Emulation, labelled: fake funding UTXOs, the ready-read chain
# stand-in, one process holding the DKGs and both party secrets,
# nothing broadcast. What is real: every signature, the MuSig2
# cohort grids, the PSBT bytes and every gate. Consensus is
# prototype/regtest/rehearse_insured_funding.py. No mainnet, no
# real funds, no token.

import base64
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import bip340  # noqa: E402
import fund_l1  # noqa: E402
from prototype import wp5  # noqa: E402
from prototype.oracle import threshold_cohort as tc  # noqa: E402
from prototype.tests.test_cohort_wp5_setup import _bin_fresh  # noqa: E402

_FRESH, _REASON = _bin_fresh()
CREATED = 1_799_395_200
USER_PK = ("0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f"
           "2815b16f81798")
HP_PK = ("02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac"
         "09b95c709ee5")
KEYS = [bip340.pubkey_from_secret(i.to_bytes(32, "big"))
        for i in (3, 5, 7)]
FUND_SCRIPT = fund_l1.fund_output(KEYS)[0]
USER_SCRIPT = "0014" + "11" * 20
HP_SCRIPT = "0014" + "22" * 20


def _run(args, ok=True):
    proc = subprocess.run([str(wp5.RUST_BIN), *args],
                          capture_output=True, text=True)
    if ok and proc.returncode != 0:
        raise AssertionError(f"{args[0]} failed: {proc.stderr}")
    out = dict(line.split("=", 1) for line in proc.stdout.splitlines()
               if "=" in line)
    return proc, out


def _block(epoch="usd-1800000000", script=FUND_SCRIPT, seconds=604_800,
           bps=300, new=True, roll=True):
    return ["insured-v2", epoch, script.hex(), str(seconds), str(bps),
            "new" if new else "recurring",
            "roll-charged" if roll else "roll-waived"]


def _psbt_outputs(psbt_b64):
    """[(sats, script_hex), ...] of a PSBT's unsigned transaction,
    parsed here so the test believes bytes, not printed fields."""
    raw = base64.b64decode(psbt_b64)
    assert raw[:5] == b"psbt\xff"
    pos = 5

    def varint():
        nonlocal pos
        first = raw[pos]
        pos += 1
        if first < 0xFD:
            return first
        size = {0xFD: 2, 0xFE: 4, 0xFF: 8}[first]
        value = int.from_bytes(raw[pos:pos + size], "little")
        pos += size
        return value

    tx = None
    while True:
        key_len = varint()
        if key_len == 0:
            break
        key = raw[pos:pos + key_len]
        pos += key_len
        value_len = varint()
        value = raw[pos:pos + value_len]
        pos += value_len
        if key == b"\x00":
            tx = value
    assert tx is not None
    raw, pos = tx, 4                       # version
    for _ in range(varint()):              # inputs
        pos += 36
        script_size = varint()
        pos += script_size + 4
    outputs = []
    for _ in range(varint()):
        sats = int.from_bytes(raw[pos:pos + 8], "little")
        pos += 8
        size = varint()
        outputs.append((sats, raw[pos:pos + size].hex()))
        pos += size
    return outputs


@unittest.skipUnless(_FRESH, _REASON)
class BinaryParityTest(unittest.TestCase):
    def test_premium_and_id_match_fund_l1_live(self):
        cases = [
            (1_000_000, 9_000_000, 604_800, 300, True, True),
            (1_000_000, 9_000_000, 604_800, 300, False, True),
            (500_000, 7_200_000, 604_800, 300, True, True),
            (1_234_567, 8_333_333, 604_800, 517, True, False),
            (999_999, 51_120_000, 86_400, 800, True, True),
            (10_000_000, 9_000_000, 2_592_000, 100, False, False),
            (3_333_333, 4_444_444, 604_800, 456, False, True),
        ]
        for mint, p0, seconds, bps, new, roll in cases:
            _proc, out = _run([
                "insured-terms", "usd", str(p0), str(mint),
                str(CREATED), USER_PK, HP_PK,
                *_block(seconds=seconds, bps=bps, new=new, roll=roll)])
            want = fund_l1.epoch_premium_sats(
                mint, p0, "2x", epoch_seconds=seconds,
                stability_rate_bps=bps, new_vault=new,
                roll_charged=roll)
            self.assertEqual(
                [int(out[f]) for f in (
                    "premium_mint_fund_sats",
                    "premium_stability_fund_sats",
                    "premium_roll_fund_sats", "premium_sats",
                    "collateral_sats", "total_sats")],
                [want["mint_fund_sats"], want["stability_fund_sats"],
                 want["roll_fund_sats"], want["total_sats"],
                 want["user_collateral_sats"],
                 want["total_collateral_sats"]],
                f"mint {mint} p0 {p0}")
            self.assertEqual(
                out["insured_id"],
                fund_l1.insured_vault_id(
                    out["vault_id"], "usd-1800000000", FUND_SCRIPT,
                    epoch_seconds=seconds, stability_rate_bps=bps,
                    new_vault=new, roll_charged=roll,
                    premium_total_sats=want["total_sats"]))
            self.assertEqual(out["fund_fee_vout"], "1")

    def test_funding_psbt_carries_the_exact_fee_output(self):
        _proc, out = _run([
            "insured-funding-psbt", "usd", "9000000", "1000000",
            str(CREATED), USER_PK, HP_PK, "500",
            f"{'aa' * 32}:0:11200000:{USER_SCRIPT}",
            f"{'bb' * 32}:1:11200000:{HP_SCRIPT}",
            "0014" + "33" * 20, "0014" + "44" * 20, *_block()])
        outputs = _psbt_outputs(out["funding_psbt"])
        self.assertEqual(outputs[0],
                         (22_222_222, out["vault_script_hex"]))
        # The council's worked example, to the real n-of-n script.
        self.assertEqual(outputs[1], (8_500, FUND_SCRIPT.hex()))
        # User carried it; HP change unmoved; 1,000 miner fee.
        self.assertEqual([s for s, _ in outputs[2:]],
                         [11_200_000 - 11_111_111 - 8_500 - 500,
                          11_200_000 - 11_111_111 - 500])
        self.assertEqual(2 * 11_200_000 - sum(s for s, _ in outputs),
                         1_000)

    def test_refusals_by_name(self):
        base = ["insured-funding-psbt", "usd", "9000000", "1000000",
                str(CREATED), USER_PK, HP_PK, "500",
                f"{'aa' * 32}:0:11200000:{USER_SCRIPT}",
                f"{'bb' * 32}:1:11200000:{HP_SCRIPT}",
                "0014" + "33" * 20, "0014" + "44" * 20]
        # A year of accrual for a week of insurance.
        proc, _ = _run(base + _block(seconds=31_536_000), ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not the vault's own", proc.stderr)
        # Grid v2 beside insured v2.
        proc, _ = _run(["verify-funding", *base[1:], "00"]
                       + _block() + ["grid-v2"], ok=False)
        self.assertIn("refuse together", proc.stderr)
        # Insurance on the per-vault path.
        proc, _ = _run(["complete", *_block()], ok=False)
        self.assertIn("cohort funding path only", proc.stderr)
        # Dust: the US$ 100 vault, told.
        proc, _ = _run(["insured-terms", "usd", "9000000", "10000",
                        str(CREATED), USER_PK, HP_PK, *_block()],
                       ok=False)
        self.assertIn("84 sats is dust", proc.stderr)
        # A single-key fund address is a custodian.
        proc, _ = _run(["insured-terms", "usd", "9000000", "1000000",
                        str(CREATED), USER_PK, HP_PK,
                        *_block(script=bytes.fromhex(USER_SCRIPT))],
                       ok=False)
        self.assertIn("never a single-key", proc.stderr)


@unittest.skipUnless(_FRESH, _REASON)
class Wp5DriverTest(unittest.TestCase):
    NOW = 1_799_000_000
    DAY = 86_400

    @classmethod
    def setUpClass(cls):
        cls.maturity = tc.cohort_maturity_for_mint(cls.NOW)
        events = tc.make_cohort_set(
            currency="USD", maturity=cls.maturity,
            now=cls.maturity - 9 * cls.DAY)
        cls.signed = {
            "normal": tc.sign_announcement(events["normal"],
                                           [1, 2, 3, 4, 5]),
            "stress": tc.sign_announcement(events["stress"],
                                           [1, 2, 3, 4, 5, 6])}
        cls.tier_pubkeys = {t: e.announcement["oracle_pubkey"]
                            for t, e in events.items()}
        cls.insurance = {
            "epoch_id": f"usd-{cls.maturity}",
            "fund_script_hex": FUND_SCRIPT.hex(),
            "stability_rate_bps": 300, "new_vault": True,
            "roll_charged": True}

    def _run_dir(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        run_dir = Path(tmp.name) / "run"
        wp5.pin_cohort(run_dir, currency="USD",
                       candidates=[self.signed],
                       tier_pubkeys=self.tier_pubkeys, now=self.NOW)
        return run_dir

    def _setup(self, run_dir, sats=241_111, **kw):
        return wp5.setup_vault(
            run_dir, currency="USD", p0_cents=9_000_000,
            user_utxo=f"{'aa' * 32}:0:{sats}:{USER_SCRIPT}",
            hp_utxo=f"{'bb' * 32}:1:{sats}:{HP_SCRIPT}",
            user_change_script="0014" + "33" * 20,
            hp_change_script="0014" + "44" * 20,
            tx_status_fn=lambda *a, **k: {"ready": True}, **kw)

    def test_no_pin_and_capped_dust_refuse_by_name(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with self.assertRaises(wp5.Wp5Error) as ctx:
            self._setup(Path(tmp.name) / "run",
                        insurance=self.insurance)
        self.assertIn("no epoch to insure into", str(ctx.exception))
        run_dir = self._run_dir()
        with self.assertRaises(wp5.Wp5Error) as ctx:
            self._setup(run_dir, insurance=self.insurance)
        self.assertIn("84 sats is dust", str(ctx.exception))
        self.assertFalse((run_dir / "setup-usd.bin").exists())

    def test_insured_cohort_setup_at_real_notional(self):
        run_dir = self._run_dir()
        # The cap is raised in the test only, to the council's
        # US$ 10,000 example: the shipped caps stay the faucet's,
        # and the dust refusal above is the shipped behaviour.
        with mock.patch.dict(wp5.COLLATERAL_CAP_SATS,
                             {"USD": 11_111_111}):
            record = self._setup(run_dir, sats=11_200_000,
                                 insurance=self.insurance)
        self.assertEqual(record["mint_cents"], 1_000_000)
        plan = record["insurance"]
        self.assertEqual((plan["version"], plan["premium_sats"],
                          plan["fund_fee_vout"]), (2, 8_500, 1))
        self.assertEqual(
            plan["insured_id"],
            fund_l1.insured_vault_id(
                record["vault_id"], plan["epoch_id"], FUND_SCRIPT,
                epoch_seconds=604_800, stability_rate_bps=300,
                new_vault=True, roll_charged=True,
                premium_total_sats=8_500))
        outputs = _psbt_outputs(record["funding_psbt"])
        self.assertEqual(outputs[0][0], 22_222_222)
        self.assertEqual(outputs[1], (8_500, FUND_SCRIPT.hex()))
        # The cohort grids were pre-signed against this funding
        # txid, premium included: reopening still verifies.
        with mock.patch.dict(wp5.COLLATERAL_CAP_SATS,
                             {"USD": 11_111_111}):
            verified = wp5.verify_cohort_setup(
                run_dir, currency="USD",
                tier_pubkeys=self.tier_pubkeys)
        self.assertTrue(verified["verified"])
        status = wp5.status_summary(run_dir, currency="USD")
        entry = status["vaults"]["USD"]
        self.assertEqual((entry["insurance_premium_sats"],
                          entry["insurance_insured_id"]),
                         (8_500, plan["insured_id"]))
        # An edited premium in state no longer re-derives, and
        # record-funding refuses before Rust sees any hex.
        state_path = run_dir / "state.json"
        state = json.loads(state_path.read_text())
        state["vaults"]["USD"]["insurance"]["premium_sats"] = 8_499
        state_path.write_text(json.dumps(state))
        with self.assertRaises(wp5.Wp5Error) as ctx:
            wp5.record_funding(run_dir, currency="USD",
                               tx_hex="00" * 10)
        self.assertIn("does not re-derive", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
