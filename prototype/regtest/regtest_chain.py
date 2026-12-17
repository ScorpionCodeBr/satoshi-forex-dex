#!/usr/bin/env python3
"""A regtest chain read with `chainview.tx_status`'s contract.

Slice A8 (V1_RULER.md) drives the WP6 roll through the WP5/WP6
driver itself (`prototype/wp5.py`) on a local regtest node. The
driver never trusts its own state: every confirmation goes
through a bound chain read whose expectations -- complete input
and output sets, prevout scripts and values, version, locktime,
sequences, an output still unspent -- are derived from the
recording, and a view that is not "ready" refuses and leaves
state unchanged. On Signet that read is `chainview.tx_status`,
a quorum of public endpoints corroborating each other. A
rehearsal that stubbed it with ``{"ready": True}`` would prove
nothing: the driver would confirm a transaction that paid
someone else, burned an unnamed input into the fee, or never
confirmed at all.

This module is the same contract bound to one local Bitcoin
Core regtest node instead of public endpoints. It reads the
transaction, its prevouts, its block and the UTXO set over RPC
and applies exactly the readiness rules `chainview.tx_status`
documents:

- confirmed (at least one confirmation, block height re-derived
  from the block header, not copied from a claim);
- `expected_output` (singular) matches that one output;
  `expected_outputs` (plural) is the COMPLETE output set -- an
  unnamed output is an output nobody agreed to;
- `expected_inputs` is the complete input set, each outpoint
  bound to the previous transaction's actual output script and
  value, so the fee cannot re-derive from invented coins;
- version and locktime exact, sequences the complete per-input
  set in vin order;
- `require_unspent_vout`, when named, still in the UTXO set.

The one deliberate difference is named in every view: there is
no quorum here. ``corroborated`` is False and ``sources`` names
the single regtest node, because a throwaway local node the
rehearsal itself started corroborates nothing -- what it does
provide is real consensus validation (the node rejected or
confirmed each transaction under Bitcoin's rules) and a UTXO
set no expectation can talk its way past. Signet acceptance
keeps the corroborated public read; this adapter exists so the
driver's gates run unweakened where coins are free.

Amounts cross the RPC boundary as BTC decimals; they are
converted with `decimal.Decimal` and refused (not ready, with
the reason recorded) when they are not an exact number of
satoshis, so no float ever enters a sat comparison.
"""

from decimal import Decimal, InvalidOperation

SATS_PER_BTC = 100_000_000


def _sats(value):
    """Exact satoshis of an RPC BTC amount, or None."""
    try:
        sats = Decimal(str(value)) * SATS_PER_BTC
    except (InvalidOperation, ValueError):
        return None
    if sats != sats.to_integral_value() or sats < 0:
        return None
    return int(sats)


class RegtestTxStatus:
    """`chainview.tx_status`-shaped callable over regtest RPC.

    `rpc(method, *args)` returns the parsed RPC result and
    raises an Exception on an RPC error (an unknown txid, for
    instance); such errors make the view not ready with the
    reason in `endpoint_errors`, never an exception the driver
    did not bargain for and never a silent pass.
    """

    def __init__(self, rpc):
        self._rpc = rpc

    def _not_ready(self, txid, reason, status=None, confirmations=0):
        return {
            "txid": txid,
            "ready": False,
            "corroborated": False,
            "confirmations": confirmations,
            "status": status or {"confirmed": False},
            "sources": {"regtest": confirmations},
            "endpoint_errors": [reason],
        }

    def __call__(self, txid, require_unspent_vout=None,
                 expected_output=None, expected_outputs=None,
                 expected_inputs=None, expected_version=None,
                 expected_locktime=None, expected_sequences=None):
        if expected_output is not None \
                and expected_outputs is not None:
            return self._not_ready(
                txid, "expected_output and expected_outputs may "
                      "not be combined")
        try:
            raw = self._rpc("getrawtransaction", txid, True)
        except Exception as exc:  # unknown txid, node down
            return self._not_ready(txid, f"regtest: {exc}")
        confirmations = raw.get("confirmations") or 0
        if not isinstance(confirmations, int) \
                or isinstance(confirmations, bool):
            return self._not_ready(
                txid, "regtest: confirmations is not an integer")
        if confirmations < 1 or not raw.get("blockhash"):
            return self._not_ready(
                txid, "regtest: transaction is not confirmed",
                confirmations=0)
        try:
            header = self._rpc("getblockheader", raw["blockhash"])
            tip = self._rpc("getblockcount")
        except Exception as exc:
            return self._not_ready(txid, f"regtest: {exc}")
        height = header.get("height")
        if not isinstance(height, int) or not isinstance(tip, int) \
                or tip - height + 1 != confirmations:
            return self._not_ready(
                txid,
                f"regtest: block height {height!r} and tip "
                f"{tip!r} do not re-derive {confirmations} "
                "confirmations")
        status = {"confirmed": True, "block_height": height,
                  "block_hash": raw["blockhash"]}

        outputs = []
        for entry in raw.get("vout") or []:
            value = _sats(entry.get("value"))
            script = (entry.get("scriptPubKey") or {}).get("hex")
            if value is None or not isinstance(script, str):
                return self._not_ready(
                    txid, "regtest: an output carries no exact "
                          "satoshi value or script",
                    status, confirmations)
            outputs.append({"vout": entry.get("n"),
                            "scriptpubkey": script,
                            "value_sats": value})
        if [o["vout"] for o in outputs] != list(range(len(outputs))):
            return self._not_ready(
                txid, "regtest: outputs are not in vout order",
                status, confirmations)

        inputs = []
        for vin, entry in enumerate(raw.get("vin") or []):
            item = {"vin": vin, "txid": entry.get("txid"),
                    "vout": entry.get("vout"),
                    "sequence": entry.get("sequence"),
                    "scriptpubkey": None, "value_sats": None}
            if item["txid"] is not None:
                # Bind the prevout to the previous transaction's
                # actual output, as chainview does: an input is
                # worth what the chain paid it, not what a view
                # claims.
                try:
                    prev = self._rpc("getrawtransaction",
                                     item["txid"], True)
                    prevout = prev["vout"][item["vout"]]
                except Exception as exc:
                    return self._not_ready(
                        txid, f"regtest: prevout of vin {vin} "
                              f"does not read back ({exc})",
                        status, confirmations)
                item["scriptpubkey"] = (
                    prevout.get("scriptPubKey") or {}).get("hex")
                item["value_sats"] = _sats(prevout.get("value"))
                if item["value_sats"] is None \
                        or not isinstance(item["scriptpubkey"], str):
                    return self._not_ready(
                        txid, f"regtest: prevout of vin {vin} "
                              "carries no exact value or script",
                        status, confirmations)
            inputs.append(item)

        errors = []
        expectations = []
        if expected_output is not None:
            expectations = [expected_output]
        elif expected_outputs is not None:
            expectations = list(expected_outputs)
        expected_list = []
        for exp_vout, exp_script, exp_value in expectations:
            matches = 0 <= exp_vout < len(outputs) \
                and outputs[exp_vout]["scriptpubkey"] == exp_script \
                and outputs[exp_vout]["value_sats"] == exp_value
            expected_list.append(
                {"vout": exp_vout, "scriptpubkey": exp_script,
                 "value_sats": exp_value, "matches": matches})
            if not matches:
                errors.append(
                    f"vout {exp_vout} is not {exp_value} sats to "
                    f"the expected script on chain")
        exact_set = expected_outputs is None or (
            len(expected_list) == len(outputs)
            and {e["vout"] for e in expected_list}
            == set(range(len(outputs))))
        if not exact_set:
            errors.append(
                f"expected {len(expected_list)} outputs, the "
                f"chain transaction has {len(outputs)}")

        input_list = []
        for (exp_vin, exp_txid, exp_vout, exp_script,
             exp_value) in (expected_inputs or []):
            actual = inputs[exp_vin] \
                if 0 <= exp_vin < len(inputs) else {}
            matches = actual.get("txid") == exp_txid \
                and actual.get("vout") == exp_vout \
                and actual.get("scriptpubkey") == exp_script \
                and actual.get("value_sats") == exp_value
            input_list.append(
                {"vin": exp_vin, "prev_txid": exp_txid,
                 "prev_vout": exp_vout, "scriptpubkey": exp_script,
                 "value_sats": exp_value, "matches": matches})
            if not matches:
                errors.append(
                    f"vin {exp_vin} is not {exp_txid}:{exp_vout} "
                    f"carrying {exp_value} sats to the expected "
                    "script on chain")
        exact_inputs = expected_inputs is None or (
            len(input_list) == len(inputs)
            and {e["vin"] for e in input_list}
            == set(range(len(inputs))))
        if not exact_inputs:
            errors.append(
                f"expected {len(input_list)} inputs, the chain "
                f"transaction has {len(inputs)}")

        version_match = expected_version is None \
            or raw.get("version") == expected_version
        if not version_match:
            errors.append(f"version is {raw.get('version')}, "
                          f"not {expected_version}")
        locktime_match = expected_locktime is None \
            or raw.get("locktime") == expected_locktime
        if not locktime_match:
            errors.append(f"locktime is {raw.get('locktime')}, "
                          f"not {expected_locktime}")
        sequence_list = []
        for vin, exp_sequence in enumerate(expected_sequences or []):
            matches = vin < len(inputs) \
                and inputs[vin]["sequence"] == exp_sequence
            sequence_list.append({"vin": vin,
                                  "sequence": exp_sequence,
                                  "matches": matches})
        exact_sequences = expected_sequences is None or (
            len(sequence_list) == len(inputs)
            and all(e["matches"] for e in sequence_list))
        if not exact_sequences:
            errors.append("input sequences are not the complete "
                          "expected set in vin order")

        unspent = True
        if require_unspent_vout is not None:
            if not 0 <= require_unspent_vout < len(outputs):
                unspent = False
                errors.append(
                    f"vout {require_unspent_vout} does not exist")
            else:
                try:
                    utxo = self._rpc("gettxout", txid,
                                     require_unspent_vout, False)
                except Exception as exc:
                    utxo = None
                    errors.append(f"regtest: gettxout failed ({exc})")
                unspent = utxo is not None
                if not unspent:
                    errors.append(
                        f"vout {require_unspent_vout} is spent")

        ready = exact_set and exact_inputs and version_match \
            and locktime_match and exact_sequences and unspent \
            and all(e["matches"] for e in expected_list) \
            and all(e["matches"] for e in input_list)
        fee = None
        if inputs and all(i["value_sats"] is not None
                          for i in inputs):
            fee = sum(i["value_sats"] for i in inputs) \
                - sum(o["value_sats"] for o in outputs)
        return {
            "txid": txid,
            "ready": ready,
            # One local node: consensus, never corroboration.
            "corroborated": False,
            "confirmations": confirmations,
            "status": status,
            "sources": {"regtest": confirmations},
            "tip_heights": {"regtest": tip},
            "version": raw.get("version"),
            "locktime": raw.get("locktime"),
            "vsize": raw.get("vsize"),
            "inputs": inputs,
            "outputs": outputs,
            "fee_sats": fee,
            "expected_outputs": expected_list,
            "expected_outputs_exact": exact_set,
            "expected_inputs": input_list,
            "expected_inputs_exact": exact_inputs,
            "expected_sequences": sequence_list,
            "expected_sequences_exact": exact_sequences,
            "endpoint_errors": errors,
        }
