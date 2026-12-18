# Durable, encrypted operator state for the Phase 2 tier operator.
#
# tier_operator.py's one-shot discipline (an event_id used once,
# a signing attempt used once, an event nonce share burned on
# first attestation) is only as strong as its memory: an
# in-memory operator that restarts re-runs ceremonies and can
# reveal a second attestation share under one event nonce,
# which leaks its key share. This module is the persistence
# layer that makes those burns survive a restart:
#
# - The whole snapshot (key share, event nonce share, used
#   event ids / signing attempts, the burned attestation
#   binding and the exact envelope already revealed) is one
#   JSON document, encrypted at rest under a key derived from
#   the operator's identity secret, which is never stored.
#   ChaCha20 + encrypt-then-MAC HMAC-SHA256, the same
#   composition transport.py uses for confidential envelopes;
#   the plaintext header (roster id, operator, tier, key
#   epoch) is bound as associated data, so a state file cannot
#   be relabelled onto another operator/tier/epoch.
# - Every save is atomic and durable before it returns: an
#   exclusive 0600 temp file in the state directory, fsynced,
#   renamed over the state file, then the directory fsynced
#   (the dlc.py burn-registry pattern). Callers save BEFORE
#   revealing anything the snapshot burns, so a crash can lose
#   a reveal but can never un-burn it.
# - One live operator per state file: an exclusive non-blocking
#   flock on a `<path>.lock` sidecar (the state file itself is
#   atomically replaced, so locking it would lock a dead inode)
#   is held for the operator's
#   lifetime, so a second process restoring the same file
#   (which could reveal a different outcome under the same
#   nonce) is refused while the first is alive. A crash
#   releases the lock; that is the restart path.
# - Loading is fail-closed: symlink, non-regular file, mode
#   other than 0600, malformed JSON, unknown fields, MAC
#   mismatch (tampering or the wrong identity secret) all
#   refuse. Nothing is repaired or guessed.
#
# Honest limits: this is prototype-grade pure-Python crypto
# composition, not an audited key store; there is no
# passphrase -- whoever holds the identity secret and the
# file holds the shares, exactly as with the
# Phase 1 oracle key file. Snapshot rollback is NOT defended:
# restoring a backup copy of an older state file revives
# whatever that snapshot had not yet burned, because no local
# file can distinguish "the" state from a copy of its past;
# a monotonic counter is recorded for forensics, and real
# deployment needs an external anchor (or never backing the
# file up) -- recorded, not claimed. Received envelopes are
# not persisted either: after a restart, peers re-deliver
# broadcast envelopes into fresh inboxes, and sessions whose
# secret state was deliberately not persisted (an unfinished
# DKG, an open announcement-signing attempt) are dead and
# must be restarted under a fresh epoch/attempt, never resumed.
#
# Test only. No mainnet keys, no real funds, no real value.

import fcntl
import hashlib
import hmac
import json
import os
import secrets
import stat
import tempfile

from . import transport
from .bip340 import _tagged_hash

STATE_VERSION = 1
_HEADER_FIELDS = {"v", "roster_id", "operator_id", "tier",
                  "key_epoch", "nonce", "ciphertext", "mac"}


class OperatorStateError(Exception):
    pass


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def _aad(header) -> bytes:
    return _tagged_hash("SFD-OPERATOR-STATE-AAD", _canonical(
        {k: header[k] for k in
         ("v", "roster_id", "operator_id", "tier", "key_epoch")}))


def _derive_keys(identity_secret, aad):
    if not isinstance(identity_secret, (bytes, bytearray)) \
            or len(identity_secret) != 32:
        raise OperatorStateError("identity secret must be 32 bytes")
    material = bytes(identity_secret) + aad
    return (_tagged_hash("SFD-OPERATOR-STATE-ENC", material),
            _tagged_hash("SFD-OPERATOR-STATE-MAC", material))


def _check_header(header):
    if not isinstance(header, dict) or set(header) != _HEADER_FIELDS:
        raise OperatorStateError("state file header shape invalid")
    if header["v"] != STATE_VERSION \
            or isinstance(header["v"], bool):
        raise OperatorStateError(
            f"unsupported state version {header['v']!r}")
    for field in ("roster_id", "nonce", "ciphertext", "mac"):
        value = header[field]
        if not isinstance(value, str):
            raise OperatorStateError(f"state field {field} not hex")
        try:
            raw = bytes.fromhex(value)
        except ValueError:
            raise OperatorStateError(
                f"state field {field} not hex") from None
        if raw.hex() != value:
            raise OperatorStateError(
                f"state field {field} not canonical hex")
    if len(bytes.fromhex(header["roster_id"])) != 32 \
            or len(bytes.fromhex(header["nonce"])) != 12 \
            or len(bytes.fromhex(header["mac"])) != 32:
        raise OperatorStateError("state header field length invalid")
    if not isinstance(header["operator_id"], int) \
            or isinstance(header["operator_id"], bool) \
            or not isinstance(header["key_epoch"], int) \
            or isinstance(header["key_epoch"], bool) \
            or not isinstance(header["tier"], str):
        raise OperatorStateError("state header identity invalid")


class StateFile:
    """One operator's locked, encrypted, atomic state file."""

    def __init__(self, path, identity_secret, *, header):
        """Open (but do not read) the state file at `path`.

        `header` is {roster_id, operator_id, tier, key_epoch}
        for a fresh file; on restore the caller passes the
        header read by `read_header` and the snapshot itself
        must agree with it. Acquires the lifetime lock.
        """
        self.path = os.fspath(path)
        self._identity_secret = bytes(identity_secret)
        self.header = dict(header)
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, mode=0o700, exist_ok=True)
        self._dir_fd = os.open(parent, os.O_RDONLY)
        try:
            self._lock_fd = os.open(
                self.path + ".lock",
                os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(self._lock_fd,
                            fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OperatorStateError(
                    "another live operator holds this state "
                    "file's lock; refusing a second operator "
                    "over one state") from None
        except BaseException:
            if getattr(self, "_lock_fd", None) is not None:
                os.close(self._lock_fd)
                self._lock_fd = None
            os.close(self._dir_fd)
            self._dir_fd = None
            raise

    @property
    def exists(self):
        return os.path.lexists(self.path)

    def rebind(self, identity_secret, roster_id):
        """Point future saves at a successor roster/secret.

        Identity-key rotation (tier_operator.py) calls this
        and immediately saves: that save re-encrypts the
        snapshot under `identity_secret` with `roster_id`
        bound in the header AAD, atomically replacing the
        file, so after it returns the retired identity key
        no longer opens the state. Until that save, the file
        on disk still belongs to the old binding; a caller
        whose save fails rebinds back before doing anything
        else. This method itself writes nothing.
        """
        if not isinstance(identity_secret, (bytes, bytearray)) \
                or len(identity_secret) != 32:
            raise OperatorStateError(
                "identity secret must be 32 bytes")
        if not isinstance(roster_id, str) \
                or len(roster_id) != 64 or any(
                    c not in "0123456789abcdef" for c in roster_id):
            raise OperatorStateError("roster_id malformed")
        self._identity_secret = bytes(identity_secret)
        self.header["roster_id"] = roster_id

    def close(self):
        if getattr(self, "_lock_fd", None) is not None:
            os.close(self._lock_fd)  # releases the flock
            self._lock_fd = None
        if self._dir_fd is not None:
            os.close(self._dir_fd)
            self._dir_fd = None

    def save(self, snapshot):
        """Encrypt and durably replace the state file.

        Returns only after file + directory fsync, so a burn
        recorded here survives a crash that follows.
        """
        if self._dir_fd is None or self._lock_fd is None:
            raise OperatorStateError("state file is closed")
        header = {"v": STATE_VERSION, **self.header}
        aad = _aad(header)
        enc_key, mac_key = _derive_keys(self._identity_secret, aad)
        nonce = secrets.token_bytes(12)
        ciphertext = transport._chacha20(
            enc_key, nonce, _canonical(snapshot))
        header["nonce"] = nonce.hex()
        header["ciphertext"] = ciphertext.hex()
        header["mac"] = hmac.new(
            mac_key, aad + nonce + ciphertext,
            hashlib.sha256).hexdigest()
        parent = os.path.dirname(os.path.abspath(self.path))
        fd, tmp_path = tempfile.mkstemp(
            dir=parent, prefix=".operator-state-", suffix=".tmp")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(_canonical(header) + b"\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self.path)
            tmp_path = None
            os.fsync(self._dir_fd)
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass

    def load(self):
        """Decrypt and return the snapshot, fail-closed."""
        if self._dir_fd is None or self._lock_fd is None:
            raise OperatorStateError("state file is closed")
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            raise OperatorStateError(
                "no state file to restore from") from None
        except OSError as exc:
            raise OperatorStateError(
                f"state file unreadable: {exc}") from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise OperatorStateError(
                    "state file is not a regular file")
            if stat.S_IMODE(info.st_mode) != 0o600:
                raise OperatorStateError(
                    f"state file mode "
                    f"{oct(stat.S_IMODE(info.st_mode))} != 0o600; "
                    "refusing to load shares from it")
            with os.fdopen(fd, "rb") as fh:
                fd = None
                raw = fh.read()
        finally:
            if fd is not None:
                os.close(fd)
        try:
            header = json.loads(raw.decode())
        except (UnicodeDecodeError, json.JSONDecodeError,
            RecursionError):
            raise OperatorStateError(
                "state file is not valid JSON") from None
        _check_header(header)
        for field in ("roster_id", "operator_id", "tier",
                      "key_epoch"):
            if header[field] != self.header[field]:
                raise OperatorStateError(
                    f"state file {field} does not match this "
                    "operator; refusing a relabelled state")
        aad = _aad(header)
        enc_key, mac_key = _derive_keys(self._identity_secret, aad)
        nonce = bytes.fromhex(header["nonce"])
        ciphertext = bytes.fromhex(header["ciphertext"])
        expected = hmac.new(mac_key, aad + nonce + ciphertext,
                            hashlib.sha256).digest()
        if not hmac.compare_digest(
                expected, bytes.fromhex(header["mac"])):
            raise OperatorStateError(
                "state file MAC mismatch (tampered file or "
                "wrong identity secret); refusing to load")
        plaintext = transport._chacha20(enc_key, nonce, ciphertext)
        try:
            snapshot = json.loads(plaintext.decode())
        except (UnicodeDecodeError, json.JSONDecodeError,
            RecursionError):
            raise OperatorStateError(
                "state snapshot is not valid JSON") from None
        if not isinstance(snapshot, dict):
            raise OperatorStateError("state snapshot is not an object")
        return snapshot


def read_header(path):
    """Plaintext header of a state file, for restore routing.

    Only roster/operator/tier/epoch are read; the snapshot is
    still MAC-checked against this header by StateFile.load,
    so a forged header cannot smuggle a snapshot past it.
    """
    path = os.fspath(path)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        raise OperatorStateError(
            f"state file unreadable: {exc}") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise OperatorStateError(
                "state file is not a regular file")
        if stat.S_IMODE(info.st_mode) != 0o600:
            raise OperatorStateError(
                f"state file mode "
                f"{oct(stat.S_IMODE(info.st_mode))} != 0o600; "
                "refusing to load shares from it")
        with os.fdopen(fd, "rb") as fh:
            fd = None
            raw = fh.read()
    finally:
        if fd is not None:
            os.close(fd)
    try:
        header = json.loads(raw.decode())
    except (UnicodeDecodeError, json.JSONDecodeError,
            RecursionError):
        raise OperatorStateError(
            "state file is not valid JSON") from None
    _check_header(header)
    return {k: header[k] for k in
            ("roster_id", "operator_id", "tier", "key_epoch")}
