# Identity-key rotation for the Phase 2 threshold oracle roster.
#
# DECISIONS.md section 6 recorded this as a separate limit of
# the authenticated transport: resharing refreshes FROST shares
# but never fixes a compromised or retired identity key, and a
# roster change needs its own authenticated update with the old
# and new key signing. This module is that update, as a
# standalone certificate verified against a pinned roster --
# deliberately not a transport envelope kind, because a
# rotation by definition changes `roster_id`, so no envelope
# under either the old or the new roster can carry it without
# one side rejecting it as foreign. The certificate is the
# bridge between the two rosters; how it travels (relay, file,
# broadcast to all operators) is the carrier's problem, and
# every operator verifies the same bytes against the same
# pinned predecessor before adopting the successor.
#
# A certificate names the predecessor roster_id, a strictly
# increasing epoch, the one operator being rotated, its old
# and new identity pubkeys, and the full successor roster with
# its roster_id. Both keys sign domain-separated canonical
# bytes binding every field (separate tags for the two roles,
# so neither signature can be replayed as the other): the old
# key authorizes the handover, the new key proves possession,
# so nobody can rotate an operator onto a key whose secret
# they do not hold, and nobody can be rotated by a third
# party. Verification is fail-closed against the pinned
# predecessor: the successor must differ in exactly that one
# operator's key, with the same operator set, the new key
# distinct from the old and from every other operator's key
# (no aliasing -- two operators sharing one identity key
# would make envelope attribution ambiguous, which the roster
# itself already refuses), the old pubkey matching the
# predecessor entry, and the successor roster_id recomputed,
# never trusted from storage.
#
# `verify_rotation_chain` applies a list of certificates to a
# pinned genesis roster: epochs must run +1 each step with no
# gaps, replays or reordering, and each certificate's
# predecessor link must match the roster the previous step
# produced. Replay protection is exactly that epoch-plus-link
# binding: a certificate replayed against a later roster fails
# on predecessor mismatch (and, for the same operator, on the
# old key no longer matching). Any failure raises and nothing
# is partially applied; the caller keeps the old roster.
#
# Honest limits: a compromised OLD key can rotate the operator
# onto an attacker key -- old-plus-new signing proves
# continuity of control, not legitimacy of the handover, so
# suspected compromise is still an emergency re-pin / re-DKG
# out of band (DECISIONS.md section 6), never a routine
# rotation signed by the suspect key. A lost old key cannot
# rotate at all: there is no revocation or recovery path here,
# and adding/removing operators is a membership change, not a
# rotation, and is refused rather than smuggled through.
# Peers must adopt the same chain head together: sessions bind
# roster_id, so operators on different rosters cross-reject
# each other's envelopes instead of silently interoperating --
# a partial adoption is a liveness failure, not a split view
# that signs. Rotation takes effect between sessions/events,
# never mid-event; wiring it into the tier operator (refusing
# rotation while an event or resharing is open, durable chain
# head) is the next slice, not this one. Delivering the
# certificate to all operators is addressed-to-all, not
# Byzantine agreement: two operators can be shown different
# chains from the same genesis, and this module cannot tell
# either which head the others adopted -- that agreement, like
# the roster pin itself, is out of band. In-process/emulated
# only: no sockets, no real operators or keys, no mainnet.
#
# Test only. No mainnet keys, no real funds, no real value.

from . import transport
from .bip340 import (
    _int_from_bytes,
    _lift_x,
    _tagged_hash,
    pubkey_from_secret,
    schnorr_sign,
    schnorr_verify,
)

_FIELDS = frozenset({
    "v", "prev_roster_id", "epoch", "operator_id", "old_pubkey",
    "new_pubkey", "roster", "roster_id", "sig_old", "sig_new",
})
_SIGNED_FIELDS = _FIELDS - {"sig_old", "sig_new"}


class RosterRotationError(transport.TransportError):
    pass


def _digest(fields, role):
    # Domain-separated canonical bytes binding every signed
    # field; the role tag keeps the authorization signature
    # and the proof-of-possession signature non-interchangeable
    # even though both cover the same certificate.
    return _tagged_hash(
        f"SFD-ROSTER-ROTATION-{role}",
        transport._canonical(
            {k: fields[k] for k in sorted(_SIGNED_FIELDS)}))


def _check_secret(secret, name):
    if not isinstance(secret, (bytes, bytearray)) \
            or len(secret) != 32:
        raise RosterRotationError(f"{name} secret must be 32 bytes")
    try:
        return pubkey_from_secret(bytes(secret))
    except ValueError:
        raise RosterRotationError(
            f"{name} secret out of range") from None


class RotationCertificate:
    """One operator's identity-key handover, old key to new key.

    Construct through `create_rotation` (signing) or
    `from_dict` (strict load: shape, successor roster_id and
    both signatures re-verified, stored values never trusted).
    A certificate alone proves only internal consistency;
    `verify_against` checks it against the pinned predecessor
    roster and returns the successor `transport.Roster`.
    """

    def __init__(self, fields):
        self._fields = self._validate(fields)

    # -- construction ------------------------------------------------

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise RosterRotationError(
                "rotation certificate must be a dict")
        return cls(data)

    def to_dict(self):
        fields = dict(self._fields)
        fields["roster"] = dict(self._fields["roster"])
        return fields

    # -- accessors -----------------------------------------------------

    @property
    def epoch(self):
        return self._fields["epoch"]

    @property
    def operator_id(self):
        return self._fields["operator_id"]

    @property
    def prev_roster_id(self):
        return self._fields["prev_roster_id"]

    @property
    def roster_id(self):
        return self._fields["roster_id"]

    # -- validation ------------------------------------------------------

    @staticmethod
    def _validate(fields):
        if not isinstance(fields, dict) or set(fields) != _FIELDS:
            raise RosterRotationError(
                "rotation certificate field set mismatch")
        if fields["v"] != 1 or isinstance(fields["v"], bool):
            raise RosterRotationError(
                "unsupported rotation certificate version")
        for name in ("prev_roster_id", "roster_id",
                     "old_pubkey", "new_pubkey"):
            if transport._hex_bytes(fields[name], 32) is None:
                raise RosterRotationError(f"{name} malformed")
        for name in ("sig_old", "sig_new"):
            if transport._hex_bytes(fields[name], 64) is None:
                raise RosterRotationError(f"{name} malformed")
        epoch = fields["epoch"]
        if not transport._is_int(epoch) \
                or not 1 <= epoch <= 0x7FFFFFFF:
            raise RosterRotationError(
                "epoch must be a positive int")
        operator_id = fields["operator_id"]
        if not transport._is_int(operator_id) \
                or not 1 <= operator_id <= 0xFFFF:
            raise RosterRotationError("operator id out of range")
        roster = fields["roster"]
        if not isinstance(roster, dict) or len(roster) < 2:
            raise RosterRotationError(
                "successor roster needs at least two operators")
        successor = {}
        for key, pub in roster.items():
            # Canonical decimal spelling only: "01" and "+1"
            # must not alias operator 1 in a second spelling.
            if not isinstance(key, str) or not key.isdigit() \
                    or str(int(key)) != key:
                raise RosterRotationError(
                    f"successor roster key {key!r} is not a "
                    "canonical operator id")
            oid = int(key)
            if not 1 <= oid <= 0xFFFF or oid in successor:
                raise RosterRotationError(
                    f"successor roster key {key!r} out of range "
                    "or duplicated")
            if transport._hex_bytes(pub, 32) is None:
                raise RosterRotationError(
                    f"successor key for operator {oid} malformed")
            successor[oid] = bytes.fromhex(pub)
        if operator_id not in successor:
            raise RosterRotationError(
                "rotated operator is not in the successor roster")
        old_pubkey = bytes.fromhex(fields["old_pubkey"])
        new_pubkey = bytes.fromhex(fields["new_pubkey"])
        if _lift_x(_int_from_bytes(old_pubkey)) is None:
            raise RosterRotationError(
                "old identity key is not on curve")
        if new_pubkey == old_pubkey:
            raise RosterRotationError(
                "new identity key equals the old one; that is "
                "not a rotation")
        if successor[operator_id] != new_pubkey:
            raise RosterRotationError(
                "successor roster does not carry the new key "
                f"for operator {operator_id}")
        # Roster construction re-checks curve points and key
        # uniqueness across operators (no aliasing) and
        # recomputes the id; the stored roster_id must match
        # the recomputation, never the other way round.
        try:
            successor_roster = transport.Roster(successor)
        except transport.TransportError as exc:
            raise RosterRotationError(str(exc)) from None
        if successor_roster.roster_id != fields["roster_id"]:
            raise RosterRotationError(
                "successor roster_id does not match the "
                "successor roster")
        if fields["prev_roster_id"] == fields["roster_id"]:
            raise RosterRotationError(
                "predecessor and successor roster are identical")
        for role, pubkey, sig in (
                ("OLD", old_pubkey, fields["sig_old"]),
                ("NEW", new_pubkey, fields["sig_new"])):
            if not schnorr_verify(pubkey, _digest(fields, role),
                                  bytes.fromhex(sig)):
                raise RosterRotationError(
                    f"{role.lower()}-key signature does not "
                    "verify over the certificate")
        clean = dict(fields)
        clean["roster"] = {str(oid): successor[oid].hex()
                           for oid in sorted(successor)}
        return clean

    def successor_roster(self):
        """The successor roster, internal consistency only.

        Callers adopting a rotation must use `verify_against`
        (or the chain verifier) against their pinned roster;
        this accessor exists for inspection and tests.
        """
        self._fields = self._validate(self._fields)
        return transport.Roster(
            {int(k): bytes.fromhex(v)
             for k, v in self._fields["roster"].items()})

    def verify_against(self, predecessor):
        """Verify against the pinned predecessor; return successor.

        Fail-closed: predecessor link, exactly-one-key
        difference, same operator set, old key matching the
        predecessor entry, new key aliasing nobody, and both
        signatures (re-verified here, so a certificate object
        mutated after load cannot slip through).
        """
        if not isinstance(predecessor, transport.Roster):
            raise RosterRotationError(
                "predecessor must be a pinned transport.Roster")
        fields = self._validate(self._fields)
        self._fields = fields
        if fields["prev_roster_id"] != predecessor.roster_id:
            raise RosterRotationError(
                "certificate is for another predecessor roster "
                "(replay against a later or foreign roster "
                "refused)")
        operator_id = fields["operator_id"]
        if operator_id not in predecessor:
            raise RosterRotationError(
                "rotated operator is not in the predecessor "
                "roster; adding an operator is a membership "
                "change, not a rotation")
        if predecessor.pubkeys[operator_id].hex() \
                != fields["old_pubkey"]:
            raise RosterRotationError(
                "old identity key does not match the "
                "predecessor roster entry")
        successor = self.successor_roster()
        if set(successor.pubkeys) != set(predecessor.pubkeys):
            raise RosterRotationError(
                "successor operator set differs from the "
                "predecessor; adding/removing operators is a "
                "membership change, not a rotation")
        changed = [oid for oid in predecessor.pubkeys
                   if successor.pubkeys[oid]
                   != predecessor.pubkeys[oid]]
        if changed != [operator_id]:
            raise RosterRotationError(
                "successor roster must differ from the "
                "predecessor in exactly the rotated operator's "
                f"key (changed: {changed})")
        if successor.pubkeys[operator_id] \
                in predecessor.pubkeys.values():
            raise RosterRotationError(
                "new identity key aliases a key already in "
                "the predecessor roster")
        return successor


def create_rotation(predecessor, epoch, operator_id,
                    old_secret, new_secret):
    """Sign a rotation certificate for one operator.

    The old secret must match the predecessor roster entry
    (authorization) and the new secret's pubkey must differ
    from the old key and from every other operator's key.
    Epoch is caller-supplied and must be the next in the
    chain; the chain verifier enforces the sequence, this
    function only refuses a non-positive epoch.
    """
    if not isinstance(predecessor, transport.Roster):
        raise RosterRotationError(
            "predecessor must be a pinned transport.Roster")
    if not transport._is_int(epoch) \
            or not 1 <= epoch <= 0x7FFFFFFF:
        raise RosterRotationError("epoch must be a positive int")
    if not transport._is_int(operator_id) \
            or operator_id not in predecessor:
        raise RosterRotationError(
            "rotated operator is not in the predecessor roster")
    old_pubkey = _check_secret(old_secret, "old")
    if old_pubkey != predecessor.pubkeys[operator_id]:
        raise RosterRotationError(
            "old identity secret does not match the roster key "
            f"for operator {operator_id}")
    new_pubkey = _check_secret(new_secret, "new")
    if new_pubkey == old_pubkey:
        raise RosterRotationError(
            "new identity key equals the old one; that is "
            "not a rotation")
    if new_pubkey in predecessor.pubkeys.values():
        raise RosterRotationError(
            "new identity key aliases a key already in the "
            "predecessor roster")
    successor = dict(predecessor.pubkeys)
    successor[operator_id] = new_pubkey
    successor_roster = transport.Roster(successor)
    fields = {
        "v": 1,
        "prev_roster_id": predecessor.roster_id,
        "epoch": epoch,
        "operator_id": operator_id,
        "old_pubkey": old_pubkey.hex(),
        "new_pubkey": new_pubkey.hex(),
        "roster": {str(oid): successor[oid].hex()
                   for oid in sorted(successor)},
        "roster_id": successor_roster.roster_id,
        "sig_old": None,
        "sig_new": None,
    }
    fields["sig_old"] = schnorr_sign(
        bytes(old_secret), _digest(fields, "OLD")).hex()
    fields["sig_new"] = schnorr_sign(
        bytes(new_secret), _digest(fields, "NEW")).hex()
    return RotationCertificate(fields)


def verify_rotation_chain(genesis, certificates):
    """Apply a certificate chain to a pinned genesis roster.

    Epochs must run exactly +1 per step starting at 1 (no
    gaps, replays or reordering) and each certificate must
    link to the roster the previous step produced. Returns
    the final roster; an empty chain returns the genesis
    roster itself. Any failure raises and nothing is
    partially applied -- the caller keeps its pinned roster.
    Certificates may be RotationCertificate objects or dicts
    (loaded strictly, signatures re-verified).
    """
    if not isinstance(genesis, transport.Roster):
        raise RosterRotationError(
            "genesis must be a pinned transport.Roster")
    if not isinstance(certificates, (list, tuple)):
        raise RosterRotationError(
            "certificates must be a list of rotation "
            "certificates")
    roster = genesis
    for index, cert in enumerate(certificates):
        if isinstance(cert, dict):
            cert = RotationCertificate.from_dict(cert)
        if not isinstance(cert, RotationCertificate):
            raise RosterRotationError(
                "chain entry is not a rotation certificate")
        expected_epoch = index + 1
        if cert.epoch != expected_epoch:
            raise RosterRotationError(
                f"rotation epoch {cert.epoch} out of sequence "
                f"(expected {expected_epoch}); gaps, replays "
                "and reordering are refused")
        roster = cert.verify_against(roster)
    return roster
