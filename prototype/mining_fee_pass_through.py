# Capped L1 mining-fee pass-through (V1_RULER slice B10, council
# decision in DECISIONS.md, B10 small-vault section).
#
# EMULATION / DESIGN CODE. No real funds, no network, no mainnet.
# Nothing in engine.py / insurance.py imports this module yet: the
# journaled accrual wiring is a named remaining bit of B10. What is
# decided and priced here is the rule itself, in integer satoshis,
# with the payer of every line named and conservation asserted.
#
# The finding (DECISIONS.md section 30, scripts/who_pays_abm.py):
# the transaction builders charge the CET and roll mining fees to
# the Hedge Provider. In a flat-price weekly-roll year at 20 sat/vB
# and 3% funding, miners take 401 bp of a 10,000 vault's notional
# from the HP against the HP's 240 bp funding share, so the HP
# loses 161 bp before any BTC risk. The council priced the three
# candidate answers in scripts/council_small_vault_fees.py and
# adopted this one: the holder reimburses the HP's mining fees at
# each roll, capped at the fee rate agreed at vault inception.
#
# Why the cap is the mechanism, not a detail: the HP co-signs the
# roll and so influences the fee rate actually paid. Uncapped
# pass-through would let the party who chooses the fee bill it to
# the party who does not. With an inception-agreed cap the holder's
# worst case is known before minting, the HP bears every satoshi
# above the cap (so overpaying miners costs the HP, not the
# holder), and a fee spike above the cap is the HP's disclosed
# risk, priced into whether it offers capacity at all -- never a
# retroactive holder bill and never a silent peg leak.
#
# What pass-through does NOT do: it does not make small vaults
# cheap. The total system cost is unchanged; the fixed cost moves
# from the party who cannot rationally bear it per vault to the
# party who chose the vault size, at a price quoted before minting
# (projected_annual_surcharge_sats). A 10,000 vault at a 20 sat/vB
# cap costs its holder about 401 bp/yr of mining surcharge on top
# of funding. That is the honest price of a weekly-rolled bilateral
# L1 vault at that size, stated, not subsidised.

# Transaction vsizes as built in prototype/sfd-vault/src/tx.rs,
# derived and pinned against the Rust-measured signed CET in
# scripts/who_pays_abm.py (TX_SHAPES). Restated here so the rule
# does not import a simulation script; a regression test pins the
# two tables equal so they cannot drift apart silently.
TX_VSIZE_VB = {
    "funding_2in_3out": 255,
    "cet_1in_2out": 154,
    "cet_floor_1in_1out": 111,
    "roll_topup_3in_1out": 226,
    "roll_withdraw_2in_2out": 212,
}

# Shapes whose mining fee the builders charge to the HP and which
# the surcharge therefore reimburses. The funding transaction is
# excluded: its fee shares are explicit caller terms at inception
# (declared 50/50 in the B8 ledger), already visible to both sides
# before any collateral moves, so there is nothing to pass through.
REIMBURSABLE_SHAPES = (
    "cet_1in_2out",
    "cet_floor_1in_1out",
    "roll_topup_3in_1out",
    "roll_withdraw_2in_2out",
)


class PassThroughError(ValueError):
    pass


def _require_int(name, value, minimum=0):
    if not isinstance(value, int) or isinstance(value, bool):
        raise PassThroughError(f"{name} must be int")
    if value < minimum:
        raise PassThroughError(f"{name} must be >= {minimum}")
    return value


def mining_surcharge(shape, actual_fee_rate_sat_vb,
                     cap_fee_rate_sat_vb):
    """One transaction's surcharge ledger, integer satoshis.

    Returns a dict naming every payer:

    * ``miner_fee_sats`` -- what miners receive in total;
    * ``holder_reimburses_hp_sats`` -- holder -> HP, the fee at
      ``min(actual, cap)``;
    * ``hp_bears_above_cap_sats`` -- the HP's own cost above the
      inception cap (zero when the market is at or below the cap).

    Conservation: holder reimbursement + HP above-cap share ==
    miner fee, asserted. The HP still pays miners inside the
    transaction exactly as the builders do today; the surcharge is
    a settlement line at the roll, so no L1 transaction shape
    changes. A holder who will not pay the surcharge is the
    DECISIONS.md section 25 case: the vault settles at its CET and
    supply shrinks, it does not roll on the HP's subsidy.
    """
    if shape not in REIMBURSABLE_SHAPES:
        raise PassThroughError(
            f"{shape!r} is not a reimbursable shape; the funding "
            "fee is explicit inception terms, never passed through")
    actual = _require_int("actual_fee_rate_sat_vb",
                          actual_fee_rate_sat_vb)
    cap = _require_int("cap_fee_rate_sat_vb", cap_fee_rate_sat_vb,
                       minimum=1)
    vsize = TX_VSIZE_VB[shape]
    miner = vsize * actual
    holder = vsize * min(actual, cap)
    hp = miner - holder
    assert holder + hp == miner and holder >= 0 and hp >= 0
    return {
        "shape": shape,
        "vsize_vb": vsize,
        "actual_fee_rate_sat_vb": actual,
        "cap_fee_rate_sat_vb": cap,
        "miner_fee_sats": miner,
        "holder_reimburses_hp_sats": holder,
        "hp_bears_above_cap_sats": hp,
    }


def projected_annual_surcharge_sats(cap_fee_rate_sat_vb, rolls=52):
    """Worst-case holder surcharge for a year, quoted at inception.

    Conservative shapes, labelled: every roll is a top-up roll
    (226 vB, the larger shape) plus its CET (154 vB), and one final
    settlement CET. At 52 rolls this is 19,914 vB, against the
    20,041 vB the B8 flat-price ledger measures including the HP's
    half of the funding fee, which this rule deliberately does not
    reimburse. Early +-30% rolls can add settlements beyond the
    scheduled count; the cap bounds the rate, never the count, and
    the quote must say so.
    """
    cap = _require_int("cap_fee_rate_sat_vb", cap_fee_rate_sat_vb,
                       minimum=1)
    rolls = _require_int("rolls", rolls, minimum=1)
    vbytes = rolls * (TX_VSIZE_VB["cet_1in_2out"]
                      + TX_VSIZE_VB["roll_topup_3in_1out"]) \
        + TX_VSIZE_VB["cet_1in_2out"]
    return vbytes * cap


def surcharge_bps_of_notional(cap_fee_rate_sat_vb, notional_cents,
                              price_cents_per_btc, rolls=52):
    """Projected annual surcharge in bp of notional, floored.

    ``price_cents_per_btc`` must come from the authenticated oracle
    round in the wired motor; this pure function authenticates
    nothing and says so.
    """
    _require_int("notional_cents", notional_cents, minimum=1)
    _require_int("price_cents_per_btc", price_cents_per_btc, minimum=1)
    sats = projected_annual_surcharge_sats(cap_fee_rate_sat_vb, rolls)
    # bp = sats/1e8 * price / notional * 1e4, integer throughout.
    return sats * price_cents_per_btc * 10_000 \
        // (100_000_000 * notional_cents)
