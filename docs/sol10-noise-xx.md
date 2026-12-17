# SOL-10 transport — Noise_XX specification (not implemented)

No Noise library is available in this offline environment
(`import noise` and `import cryptography` both fail), and
hand-rolling a handshake in pure Python would create unaudited
cryptography that looks like security. So this is the specification
and the limit, plainly: **operator transport today is authenticated
(BIP-340 envelopes, `prototype/oracle/transport.py`) but not
confidential or forward-secret on the wire.**

Required when a vetted library is available:

- Pattern `Noise_XX_25519_ChaChaPoly_SHA256`, static keys pinned to
  the roster (a Noise static key is X25519, *not* the BIP-340
  secp256k1 identity key — the roster must carry both, cross-signed
  by the identity key; the audit's "over the roster keys" glosses
  over this second keypair and its rotation).
- Prologue binds roster_id, protocol version and session purpose, so
  a handshake cannot be replayed across rosters or ceremonies.
- Roster rotation (`consensus_qc.apply_quorum_rotation`) must rotate
  the X25519 static key in the same certificate, or a rotated
  operator keeps the old transport identity.
- Noise gives channel confidentiality and peer authentication only.
  It does not provide broadcast agreement, QC safety, or liveness;
  those are `consensus_qc.py` and its stated limits. Envelope
  signatures stay: a relayed or stored message must verify without
  the channel that carried it.
- Acceptance: test vectors from the Noise specification, interop
  against a second implementation, and no plaintext fallback path.
