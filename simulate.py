#!/usr/bin/env python3
"""
Satoshi Forex DEX (SFD) — multi-currency DLC vault + Forex DEX simulation v0.1
Verifies the numbers in WHITEPAPER.md. No real funds, no network calls.

Model (generalizes Satoshi Dollar):
  Mint M SATX at P0 = BTC/X. User locks C=M/P0 BTC, HP locks C BTC, total T=2C.
  At P1: user gets M/P1 BTC, HP gets T - M/P1 BTC.
  HP return = 2*(P1/P0 - 1). Roll at +-30%, range [0.5x, 2.0x] P0.

Illustrative FX rates (NOT live quotes):
  BTC/USD 90,000 | EUR/USD 1.08 | USD/BRL 5.40
  => BTC/EUR 83,333.33 | BTC/BRL 486,000 | EUR/BRL 5.832

Swap conventions:
  AMM path: net = gross * (1 - 0.0005)
  Mint/redeem path: redeem fee 0.10% taken on the BTC leg, mint fee 0.10%
  taken on the SATY leg => net = gross * 0.999 * 0.999
"""
# Illustrative rates
BTC_USD = 90_000.0
EUR_USD = 1.08
USD_BRL = 5.40
BTC_EUR = BTC_USD / EUR_USD          # 83,333.33
BTC_BRL = BTC_USD * USD_BRL          # 486,000
EUR_BRL = BTC_BRL / BTC_EUR          # 5.832

MINT_EUR = 10_000.0
AMM_FEE = 0.0005
MINT_FEE = 0.001
REDEEM_FEE = 0.001


def settle(mint, p0, p1):
    c = mint / p0
    total = 2 * c
    user_btc = mint / p1
    hp_btc = total - user_btc
    return {
        "user_btc": user_btc, "user_ccy": user_btc * p1,
        "hp_btc": hp_btc, "hp_ccy": hp_btc * p1,
        "hp_return": hp_btc * p1 / mint - 1,
        "total_btc": total,
    }


def show(label, mint, p0, p1, ccy="EUR"):
    r = settle(mint, p0, p1)
    print(f"{label}: P {p0:,.2f} -> {p1:,.2f} ({(p1/p0-1)*100:+.0f}%) | "
          f"user {r['user_btc']:.6f} BTC ({r['user_ccy']:,.0f} {ccy}) | "
          f"HP {r['hp_btc']:.6f} BTC ({r['hp_ccy']:,.0f} {ccy}, {r['hp_return']*100:+.1f}%)")
    return r


def amm_swap(amount, rate):
    gross = amount * rate
    return gross, gross * (1 - AMM_FEE)


def vault_swap(amount, rate):
    gross = amount * rate
    return gross, gross * (1 - REDEEM_FEE) * (1 - MINT_FEE)


if __name__ == "__main__":
    print("== SFD rates (illustrative, not live quotes) ==")
    print(f"BTC/USD {BTC_USD:,.0f} | EUR/USD {EUR_USD} | USD/BRL {USD_BRL}")
    print(f"BTC/EUR {BTC_EUR:,.2f} | BTC/BRL {BTC_BRL:,.0f} | EUR/BRL {EUR_BRL:.3f}\n")

    print("== SATEUR vault: mint 10,000 EUR at BTC/EUR 83,333.33 ==")
    print(f"Each side locks {MINT_EUR/BTC_EUR:.6f} BTC, "
          f"total {2*MINT_EUR/BTC_EUR:.6f} BTC (20,000 EUR)\n")
    print("-- Single settlement (WHITEPAPER.md section 3.3) --")
    for p1 in [75_000.00, 91_666.67, 41_666.67, 166_666.67]:
        show("settle", MINT_EUR, BTC_EUR, p1)
    # Asserts: user always whole, HP is 2x the move
    for p1, hp_ret in [(75_000.00, -0.20), (91_666.67, 0.20),
                       (41_666.67, -1.00), (166_666.67, 2.00)]:
        r = settle(MINT_EUR, BTC_EUR, p1)
        assert abs(r["user_ccy"] - MINT_EUR) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n== Forex DEX swaps (WHITEPAPER.md section 4.2) ==")
    for label, amount, rate, unit in [
        ("10,000 SATEUR -> SATUSD", 10_000, EUR_USD, "USD"),
        ("10,000 SATUSD -> SATBRL", 10_000, USD_BRL, "BRL"),
        ("10,000 SATEUR -> SATBRL (direct)", 10_000, EUR_BRL, "BRL"),
    ]:
        gross, net = amm_swap(amount, rate)
        print(f"AMM  {label}: gross {gross:,.2f} {unit} | "
              f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} {unit}")
    gross, net = vault_swap(10_000, EUR_USD)
    print(f"Vault 10,000 SATEUR -> SATUSD: gross {gross:,.2f} USD | "
          f"fees {gross-net:,.2f} | net {net:,.2f} USD")
    print(f"  AMM beats vault path by "
          f"{amm_swap(10_000, EUR_USD)[1] - net:,.2f} USD on this swap")
    assert abs(amm_swap(10_000, EUR_USD)[1] - 10_794.60) < 0.01
    assert abs(amm_swap(10_000, USD_BRL)[1] - 53_973.00) < 0.01
    assert abs(amm_swap(10_000, EUR_BRL)[1] - 58_290.84) < 0.01
    assert abs(vault_swap(10_000, EUR_USD)[1] - 10_778.41) < 0.01

    print("\n== Cost comparison: US$ 10,000 USD -> BRL (WHITEPAPER.md section 6) ==")
    bank_net = 10_000 * (1 - 0.02 - 0.035) * USD_BRL
    amm_net = amm_swap(10_000, USD_BRL)[1]
    vault_net = vault_swap(10_000, USD_BRL)[1]
    print(f"  Bank (2% spread + 3.5% IOF): cost US$ 550.00 | net R$ {bank_net:,.2f}")
    print(f"  SFD AMM (0.05%):            cost US$ 5.00   | net R$ {amm_net:,.2f}")
    print(f"  SFD vault (0.20%):          cost US$ 20.00  | net R$ {vault_net:,.2f}")
    print(f"  Saving, AMM vs bank: US$ 545.00 | +R$ {amm_net-bank_net:,.2f}")
    assert abs(bank_net - 51_030.00) < 0.01
    assert abs(amm_net - bank_net - 2_943.00) < 0.01

    print("\n== Forward hedge (WHITEPAPER.md section 4.4) ==")
    print(f"  Exporter locks EUR 100,000 at EUR/BRL {EUR_BRL:.3f} for 90 days")
    print(f"  Guaranteed: R$ {100_000*EUR_BRL:,.2f}")
    print(f"  If spot at settlement is 6.20: unhedged R$ 620,000.00, "
          f"hedged R$ {100_000*EUR_BRL:,.2f} (cost of certainty)")
    print(f"  If spot at settlement is 5.40: unhedged R$ 540,000.00, "
          f"hedged R$ {100_000*EUR_BRL:,.2f} (hedge paid)")
    assert abs(100_000 * EUR_BRL - 583_200.00) < 0.01

    print("\n== Fees, 10,000 EUR / 30 days (WHITEPAPER.md section 7) ==")
    print(f"  Mint 0.10%: {MINT_EUR*0.001:.2f} EUR")
    print(f"  Stability 3% APY: {MINT_EUR*0.03*30/365:.2f} EUR")
    print(f"  Redeem 0.10%: {MINT_EUR*0.001:.2f} EUR")
    print(f"  Total: {MINT_EUR*0.001 + MINT_EUR*0.03*30/365 + MINT_EUR*0.001:.2f} EUR")
    assert abs(MINT_EUR*0.001 + MINT_EUR*0.03*30/365 + MINT_EUR*0.001 - 44.66) < 0.01

    print("\nAll rows match WHITEPAPER.md sections 3.3, 4.2, 4.4, 6 and 7.")
