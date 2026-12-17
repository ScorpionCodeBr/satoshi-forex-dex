# SOL-09 accounting emulation ONLY -- no BitVM2, no ZK, no bridge.
#
# What this models, so the design in docs/sol09-two-tier-omnibus.md
# has executable arithmetic instead of prose: SATX claims against
# fixed 10 BTC lots, burn-to-exit claims in sats, the fact that a
# retail (partial-lot) exit cannot be served by a fixed-denomination
# lot directly and must aggregate or use broker liquidity, a 7-day
# honour deadline, and bond accounting when a broker defaults.
# A "burn" here is a ledger entry the caller asserts; in a real
# system it would have to be a verified proof against anchored
# rollup state, which does not exist for SATX today (post-v1.0 limit,
# stated in the doc). Conservation is exact integer sats/cents.
# Test only. No mainnet, no real funds.

LOT_SATS = 10 * 100_000_000
EXIT_DEADLINE_SECONDS = 7 * 86400


class OmnibusError(Exception):
    pass


def _int(v, name, lo=0):
    if isinstance(v, bool) or not isinstance(v, int) or v < lo:
        raise OmnibusError(f"{name} must be an int >= {lo}")
    return v


class OmnibusLedger:
    def __init__(self, lots, broker_bond_sats):
        _int(lots, "lots", 1); _int(broker_bond_sats, "bond")
        self.lots = lots
        self.collateral_sats = lots * LOT_SATS
        self.bond_sats = broker_bond_sats
        self.claims_cents = {}       # holder -> SATX cents backed
        self.pending = {}            # id -> exit claim
        self.paid_sats = 0
        self.slashed_sats = 0
        self._next = 1

    def issue(self, holder, cents):
        _int(cents, "cents", 1)
        if not isinstance(holder, str) or not holder.strip() \
                or holder != holder.strip():
            raise OmnibusError("bad holder")
        self.claims_cents[holder] = self.claims_cents.get(holder, 0) + cents

    def request_exit(self, holder, cents, price_cents_per_btc, now):
        """Burn `cents` of SATX for a sats claim, floored (rounding
        never creates sats). Refuses claims the collateral cannot
        cover -- an omnibus is not a fractional reserve here."""
        _int(cents, "cents", 1); _int(price_cents_per_btc, "price", 1)
        _int(now, "now")
        if self.claims_cents.get(holder, 0) < cents:
            raise OmnibusError("burn exceeds holder balance")
        sats = cents * 100_000_000 // price_cents_per_btc
        if sats == 0:
            raise OmnibusError("exit rounds to zero sats; aggregate first")
        reserved = sum(c["sats"] for c in self.pending.values())
        if self.paid_sats + reserved + sats > self.collateral_sats:
            raise OmnibusError("exit exceeds lot collateral")
        self.claims_cents[holder] -= cents
        cid = self._next; self._next += 1
        self.pending[cid] = {"holder": holder, "cents": cents, "sats": sats,
                             "requested_at": now,
                             "deadline": now + EXIT_DEADLINE_SECONDS,
                             "lot_direct": sats % LOT_SATS == 0}
        return cid

    def honour(self, cid, broker_liquidity_sats):
        """A lot-direct exit can in principle redeem whole lots; a
        partial exit needs broker liquidity (the fixed denomination
        does not split). Either way sats are conserved."""
        c = self.pending.get(cid)
        if c is None:
            raise OmnibusError("unknown exit")
        _int(broker_liquidity_sats, "liquidity")
        if not c["lot_direct"] and broker_liquidity_sats < c["sats"]:
            raise OmnibusError(
                "partial-lot exit needs broker liquidity or aggregation")
        del self.pending[cid]
        self.paid_sats += c["sats"]
        return c["sats"]

    def default_after_deadline(self, cid, now):
        """Unhonoured past 7 days: slash min(bond, claim). Returns
        (slashed, uncovered) -- uncovered > 0 is the honest signal
        that a bond smaller than the lot does not make holders whole."""
        c = self.pending.get(cid)
        if c is None or _int(now, "now") <= c["deadline"]:
            raise OmnibusError("unknown exit or deadline not passed")
        slashed = min(self.bond_sats, c["sats"])
        self.bond_sats -= slashed; self.slashed_sats += slashed
        del self.pending[cid]
        return slashed, c["sats"] - slashed
