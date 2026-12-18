# Board polling, mempool watching and CPFP firing for the early
# keeper (the wiring round's named remainder: early_keeper.py
# takes caller-supplied reveals and clock, and a watcher nobody
# feeds watches nothing).
#
# What this adds, and only this:
#
# - Polling the authenticated board (oracle/early_transport.py's
#   BoardFile over bulletin_board.py's signed, hash-chained,
#   write-once slots). Every poll re-verifies the whole chain
#   against the pinned roster, and the board offers only reveals
#   verified against announcements pinned on it -- watch() pins
#   what this poller watches, from the same material the keeper
#   registered -- so a fake, malformed or unpinned signed entry
#   is quarantined on the board, per entry, and neither squats
#   an event nor kills the read (final adversarial H1). The
#   keeper still verifies the reveal against its registered rows
#   before broadcasting: two verifications, neither trusting the
#   other. A reveal the keeper refuses is recorded once, by
#   name, and never offered again. A reveal seen before its locktime
#   waits until the locktime the keeper itself named, then is
#   offered again. A board that cannot be read alerts through
#   the caller's callback after a stated silence, because the
#   runbook's rule is that a sleeping watcher is the vigilance
#   the design assumes, absent.
# - Mempool watching of what was broadcast, through one injected
#   status call, and CPFP firing through fee_market.py's builder
#   when a settlement is still in the mempool past a stated age.
#
# The CPFP honesty, before the code: a third-party keeper cannot
# bump an early CET. CPFP spends an output of the parent, and the
# CET's outputs belong to the user and the provider; nobody else
# can sign a child. So CPFP here exists only for a watcher that
# IS a party, configured per vault with its own output, its cap
# and its target -- the builder refuses a bump past the cap, a
# package already at target, and a parent that is not in the
# mempool, and those refusals are recorded with their numbers,
# never silently shrunk or retried into a different fee. The
# child is unsigned by construction (fee_market.py); the injected
# broadcast call is the party's own wallet signing and sending.
# On the single-output floor tail the provider has no output and
# needs none; a configuration naming an output the settlement
# does not have refuses by name.
#
# Limits: one board file on one machine in this emulation (the
# socket snapshot carrier exists in oracle/board_socket.py; a
# live public board is post-v1.0), caller-supplied clock and
# chain status, no fee-market oracle -- the target feerate is the
# party's stated policy, not a prediction. Design, motor and
# simulations, not a product. Regtest/test only; no mainnet, no
# real funds.

import copy
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prototype import early_keeper as ek          # noqa: E402
from prototype import fee_market                  # noqa: E402

_CPFP_FIELDS = {"owner", "vout", "script_pubkey_hex",
                "destination_script_hex", "target_sat_per_vb",
                "max_bump_fee_sats", "parent_fee_sats",
                "parent_vsize", "parent_fee_payer", "stuck_seconds"}


class EarlyBoardKeeperError(Exception):
    pass


class BoardPoller:
    """Feed one EarlyKeeper from one board, watch what it
    broadcasts, and bump what this watcher owns and the mempool
    is sitting on.

    actions: the keeper's own broadcast_early_cet, plus, only if
    CPFP is configured anywhere, tx_status(txid) -> "mempool" |
    "confirmed" | "unknown" and broadcast_cpfp(bump) -> {"txid"}.
    alert: callable(reason) or None.
    """

    def __init__(self, board, keeper, actions, *, alert=None,
                 board_silence_seconds=21_600):
        self.board = board
        self.keeper = keeper
        self.actions = actions
        self._alert = alert
        self._silence = board_silence_seconds
        self._watch = {}        # event_id -> [(vault_id, path)]
        # A checkpoint reveal serves every vault that signed it;
        # done/waiting are per (event, vault), never per event.
        self._cpfp = {}         # vault_id -> config
        self._done = {}         # event_id -> record
        self._waiting = {}      # event_id -> retry_at
        self._settled = {}      # vault_id -> {entry, at, bump}
        self.records = []
        self._board_ok_at = None
        self._alerted = False

    def watch(self, vault_id, path, event_ids, *, cpfp=None,
              announcements=()):
        """announcements: the signed (or registered bare)
        announcements of the watched events, pinned on the board
        so it can verify reveals at all. An event watched without
        its announcement pinned -- here or at board construction
        -- simply never reads as a reveal; the board quarantines
        it by name instead of trusting its publisher."""
        if path not in ("checkpoint", "threshold"):
            raise EarlyBoardKeeperError(f"unknown path {path!r}")
        for announcement in announcements:
            self.board.pin(path, announcement)
        for event_id in event_ids:
            watchers = self._watch.setdefault(event_id, [])
            if any(v == vault_id for v, _ in watchers):
                raise EarlyBoardKeeperError(
                    f"vault {vault_id} already watches {event_id}")
            watchers.append((vault_id, path))
        if cpfp is not None:
            if not isinstance(cpfp, dict) or set(cpfp) != _CPFP_FIELDS:
                raise EarlyBoardKeeperError(
                    "cpfp config is not exactly "
                    f"{sorted(_CPFP_FIELDS)}; a bump with an unstated "
                    "cap or target is not a policy")
            self._cpfp[vault_id] = dict(cpfp)

    def _record(self, body):
        self.records.append(body)
        return body

    def poll_once(self, *, now):
        """One poll: board, then mempool. Returns the records this
        poll made. A board that cannot be read is a record and,
        past the stated silence, an alert -- never an exception
        that kills the watcher, and never a pretend-empty board."""
        made = []
        try:
            reveals = self.board.reveals()
        except Exception as exc:
            made.append(self._record(
                {"action": "board_unreadable", "at": now,
                 "error": f"{type(exc).__name__}: {exc}"}))
            if self._board_ok_at is None:
                self._board_ok_at = now
            if not self._alerted and self._alert is not None \
                    and now - self._board_ok_at >= self._silence:
                self._alerted = True
                self._alert(
                    f"early board unreadable for "
                    f"{now - self._board_ok_at}s; reveals may stand "
                    "unbroadcast")
            return made
        self._board_ok_at = now
        self._alerted = False
        for event_id in sorted(reveals):
            for vault_id, path in self._watch.get(event_id, []):
                key = (event_id, vault_id)
                if key in self._done or now < self._waiting.get(key, 0):
                    continue
                payload = reveals[event_id]
                if payload["path"] != path:
                    made.append(self._finish(key, {
                        "action": "reveal_refused", "at": now,
                        "event_id": event_id, "vault_id": vault_id,
                        "error": f"board path {payload['path']!r} is not "
                                 f"the watched {path!r}"}))
                    continue
                observe = (self.keeper.observe_checkpoint_reveal
                           if path == "checkpoint"
                           else self.keeper.observe_threshold_reveal)
                try:
                    entry = observe(vault_id, copy.deepcopy(
                        payload["reveal"]), now=now)
                except ek.EarlyKeeperError as exc:
                    # Forged, foreign, in-band where no row exists, or a
                    # vault already spent. Write-once slot: recorded
                    # once, never offered again.
                    made.append(self._finish(key, {
                        "action": "reveal_refused", "at": now,
                        "event_id": event_id, "vault_id": vault_id,
                        "error": str(exc)}))
                    continue
                if entry["action"] == "wait_locktime":
                    self._waiting[key] = entry["locktime"]
                    made.append(self._record(
                        {"action": "waiting_locktime", "at": now,
                         "event_id": event_id, "vault_id": vault_id,
                         "locktime": entry["locktime"]}))
                    continue
                self._waiting.pop(key, None)
                if entry["action"] == "early_settlement":
                    self._settled[vault_id] = {"entry": entry, "at": now,
                                               "bump": None}
                made.append(self._finish(key, {
                    "action": entry["action"], "at": now,
                    "event_id": event_id, "vault_id": vault_id,
                    "journal": entry}))
        made.extend(self._watch_mempool(now))
        return made

    def _finish(self, key, record):
        self._done[key] = record
        return self._record(record)

    def _watch_mempool(self, now):
        made = []
        for vault_id, settled in sorted(self._settled.items()):
            config = self._cpfp.get(vault_id)
            if config is None or settled["bump"] is not None:
                continue
            txid = settled["entry"]["txid"]
            status = self.actions.tx_status(txid)
            if status == "confirmed":
                settled["bump"] = {"status": "confirmed"}
                made.append(self._record(
                    {"action": "settlement_confirmed", "at": now,
                     "vault_id": vault_id, "txid": txid}))
                continue
            if status != "mempool":
                continue    # unknown is not a fee problem yet
            if now - settled["at"] < config["stuck_seconds"]:
                continue
            outputs = settled["entry"]["outputs_sats"]
            if not 0 <= config["vout"] < len(outputs):
                settled["bump"] = {"status": "no_such_output"}
                made.append(self._record(
                    {"action": "cpfp_refused", "at": now,
                     "vault_id": vault_id, "txid": txid,
                     "error": f"settlement has {len(outputs)} "
                              f"outputs; output {config['vout']} "
                              "does not exist to bump through"}))
                continue
            try:
                bump = fee_market.build_cpfp_bump(
                    kind="cet",
                    parent_output=fee_market.Utxo(
                        txid=txid, vout=config["vout"],
                        value_sats=outputs[config["vout"]],
                        script_pubkey_hex=config["script_pubkey_hex"],
                        owner=config["owner"]),
                    parent_fee_sats=config["parent_fee_sats"],
                    parent_vsize=config["parent_vsize"],
                    parent_state="mempool",
                    target_sat_per_vb=config["target_sat_per_vb"],
                    max_bump_fee_sats=config["max_bump_fee_sats"],
                    destination_script_hex=config[
                        "destination_script_hex"],
                    parent_fee_payer=config["parent_fee_payer"])
            except fee_market.FeeMarketError as exc:
                settled["bump"] = {"status": "refused",
                                   "error": str(exc)}
                made.append(self._record(
                    {"action": "cpfp_refused", "at": now,
                     "vault_id": vault_id, "txid": txid,
                     "error": str(exc)}))
                continue
            result = self.actions.broadcast_cpfp(bump)
            if not isinstance(result, dict) \
                    or not isinstance(result.get("txid"), str) \
                    or len(result["txid"]) != 64:
                raise EarlyBoardKeeperError(
                    f"CPFP broadcast reported {result!r}; a bump "
                    "without a txid is not journaled as fired")
            settled["bump"] = {"status": "fired",
                               "txid": result["txid"], "bump": bump}
            made.append(self._record(
                {"action": "cpfp_fired", "at": now,
                 "vault_id": vault_id, "txid": txid,
                 "child_txid": result["txid"],
                 "child_fee_sats": bump["child_fee_sats"],
                 "package_sat_per_vb": bump["package_sat_per_vb"],
                 "peg_leak_sats": bump["peg_leak_sats"]}))
        return made

    def run(self, *, seconds, interval=1.0, clock=time.time,
            sleep=time.sleep):
        """Poll for a bounded time. Unbounded watching is a
        deployment's supervisor, not a library loop."""
        deadline = clock() + seconds
        made = []
        while True:
            made.extend(self.poll_once(now=int(clock())))
            if clock() >= deadline:
                return made
            sleep(interval)
