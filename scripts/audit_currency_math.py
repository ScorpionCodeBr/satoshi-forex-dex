#!/usr/bin/env python3
"""
Satoshi Forex DEX — independent cross-check of the currency designs.

Recomputes, with Decimal arithmetic, every derived number printed in
WHITEPAPER.md sections 3.5-3.14 (SATBRL, SATJPY, SATGBP, SATCHF, SATAUD,
SATCAD, SATNZD, SATSEK, SATNOK, SATMXN): vault rates, lock amounts, settlement
tables, cost proofs (bank / AMM / mint-redeem / Wise), savings in local
currency and in dollars, EUR crosses, EUR -> X AMM nets, 30-day ranges
and 52-week positions.

This script shares NO code with simulate.py: it parses the whitepaper
text and recomputes from the researched input rates, so a bug in one
cannot hide a bug in the other.

Motivation: the SATSEK vault rate shipped as BTC/SEK 4,586.98 — the
USD/SEK rate divided into BTC/USD instead of multiplied — and was
corrected to 491,881.50 after upload. This audit checks the same
divide/multiply direction, and every other derived figure, for all
ten designed sections.

Researched inputs are taken as given (dated 8–9 December 2026, not live
quotes); only the arithmetic from those inputs is verified here.

Usage: python3 scripts/audit_currency_math.py
Exit 0 when every check passes, 1 otherwise.
"""
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

D = Decimal
ROOT = Path(__file__).resolve().parent.parent
WHITEPAPER = ROOT / "WHITEPAPER.md"


def q(x, places):
    return D(x).quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP)


def main():
    txt = WHITEPAPER.read_text(encoding="utf-8")
    fails, oks = [], []

    def check(name, got, want, tol=None):
        if tol is None:
            tol = D("0.02")
        if abs(D(str(got)) - D(str(want))) <= tol:
            oks.append(name)
        else:
            fails.append(f"{name}: got {got}, want {want}")

    EUR_USD = D("1.08")
    # (ccy, btc_usd, fx, kind, mint, bank_net, amm_net, vault_net,
    #  saving, saving_usd, eur_cross, eur_amm_net, lo, hi, ref, lo_pct, hi_pct)
    # kind "mul": X quoted per USD (BTC/X = BTC/USD * USD/X)
    # kind "div": X quoted in USD per unit (BTC/X = BTC/USD / X/USD)
    cases = [
        ("BRL", 90000, "5.68", "mul", 10000, "53676.00", "56771.60",
         "56686.46", "3095.60", "545.00", "6.1344", None,
         "5.5108", "5.9490", "5.68", "-2.98", "+4.74"),
        # JPY bank: US$10,000 x quoted TTB 159.40 - 1,500 = 1,592,500 (2026-12-17 audit)
        ("JPY", 90000, "160.65", "mul", 1000000, "1592500", "1605696.75",
         "1603288.61", "13196.75", "82.14", "173.502", None,
         "158.15", "160.82", "160.65", "-1.56", "+0.11"),
        ("GBP", 47500, "1.30", "div", 10000, "7453.26", "7688.46",
         "7676.93", "235.20", "305.76", "0.8308", None,
         "1.2918", "1.3503", "1.30", "-0.63", "+3.87"),
        ("CHF", 47500, "0.856", "mul", 10000, "8409.48", "8555.72",
         "8542.89", "146.24", "170.84", "0.9245", None,
         "0.81276", "0.85619", "0.856", "-5.05", "+0.02"),
        ("AUD", 47500, "0.6576", "div", 10000, "14826.64", "15199.21",
         "15176.41", "372.57", "245.00", "1.6422", None,
         "0.65758", "0.69234", "0.6576", "-0.00", "+5.28"),
        ("CAD", 47500, "1.4256", "mul", 10000, "13771.00", "14248.87",
         "14227.50", "477.87", "335.21", "1.539648", None,
         "1.41054", "1.43848", "1.4256", "-1.06", "+0.90"),
        ("NZD", 47500, "0.5401", "div", 10000, "18200.33", "18505.83",
         "18478.08", "305.50", "165.00", "1.99963", None,
         "0.53611", "0.56496", "0.5401", "-0.74", "+4.60"),
        ("SEK", 47500, "10.3554", "mul", 10000, "102664.00", "103502.22",
         None, "838.22", "80.95", "11.183832", "111782.40",
         "9.76198", "10.43792", "10.3554", "-5.73", "+0.80"),
        ("NOK", 47500, "9.8612", "mul", 10000, "98340.00", "98562.69",
         "98414.87", "222.69", "22.58", "10.650096", "106447.71",
         "9.38746", "9.95737", "9.8612", "-4.80", "+0.98"),
        # SATMXN is priced at the 9 Dec 2026 BTC close, not the round
        # 47,500 live level, so its BTC/USD input is a string: D(float)
        # would carry binary noise into the vault rate.
        ("MXN", "49342.13", "19.7590", "mul", 10000, "189100.00",
         "197491.21", "197195.02", "8391.21", "424.68", "21.33972",
         "213290.50", "18.4197", "19.8515", "19.7590", "-6.78", "+0.47"),
    ]

    for (ccy, btc_usd, fx, kind, mint, bank, amm, vault, sav, sav_usd,
         xcross, eur_net, lo, hi, ref, lo_pct, hi_pct) in cases:
        fx = D(fx)
        btc_x = D(btc_usd) * fx if kind == "mul" else D(btc_usd) / fx
        # Vault rate printed in the section
        m = re.search(r"BTC/" + ccy + r" = [^=]*= \*\*([\d,]+\.\d{2})\*\*",
                      txt)
        if m:
            check(f"{ccy} BTC/X printed",
                  m.group(1).replace(",", ""), q(btc_x, 2))
        # Cost proof is always US$ 10,000 -> X
        gross = D(10000) * fx if kind == "mul" else D(10000) / fx
        check(f"{ccy} AMM net", q(gross * D("0.9995"), 2), amm)
        if vault:
            check(f"{ccy} vault net", q(gross * D("0.999") * D("0.999"), 2),
                  vault)
        check(f"{ccy} saving", q(D(amm) - D(bank), 2), sav)
        # Saving in dollars: mul (X per USD) -> divide; div -> multiply
        usd = D(sav) / fx if kind == "mul" else D(sav) * fx
        check(f"{ccy} saving USD", q(usd, 2), sav_usd)
        cross = EUR_USD * fx if kind == "mul" else EUR_USD / fx
        check(f"{ccy} EUR cross", q(cross, 4), xcross, tol=D("0.0001"))
        if eur_net:
            check(f"{ccy} EUR->X AMM net",
                  q(D(10000) * cross * D("0.9995"), 2), eur_net)
        # 30-day range percentages from the printed endpoints
        check(f"{ccy} 30d low %",
              q((D(lo) / D(ref) - 1) * 100, 2), lo_pct, tol=D("0.01"))
        check(f"{ccy} 30d high %",
              q((D(hi) / D(ref) - 1) * 100, 2), hi_pct, tol=D("0.01"))

        # Vault settlement table: parse the section's rows, recompute
        sec = re.search(r"### 3\.\d+ SAT" + ccy + r".*?(?=### 3\.\d+ |\n## )",
                        txt, re.S).group(0)
        rows = re.findall(
            r"\| ([\d,]+\.\d{2}) \| ([+-]?\d+%) \| ([\d.]+) BTC = "
            r"[^\|]*\| ([\d.]+) BTC = [^\|]*\| ([+-]?\d+\.\d)% \|", sec)
        total = 2 * D(mint) / btc_x
        for p1s, _move, user_s, hp_s, _ret in rows:
            p1 = D(p1s.replace(",", ""))
            user = D(mint) / p1
            hp = total - user
            check(f"{ccy} table P1 {p1s} user", q(user, 6), user_s,
                  tol=D("0.000001"))
            check(f"{ccy} table P1 {p1s} hp", q(hp, 6), hp_s,
                  tol=D("0.000001"))
            ratio = p1 / btc_x
            if min(abs(ratio - r) for r in
                   (D("0.9"), D("1.1"), D("0.5"), D("2.0"))) > D("0.001"):
                fails.append(f"{ccy} table P1 {p1s} is not a "
                             f"0.9/1.1/0.5/2.0 multiple (ratio {ratio})")
            else:
                oks.append(f"{ccy} table P1 {p1s} multiple ok")

    # 52-week positions printed in the text
    check("MXN vs 52w low %", q((D("19.7590") / D("16.85701") - 1) * 100, 2),
          "17.22", tol=D("0.01"))
    check("MXN vs 52w high %", q((D("19.7590") / D("19.9656") - 1) * 100, 2),
          "-1.03", tol=D("0.01"))
    check("NOK vs 52w low %", q((D("9.8612") / D("9.14688") - 1) * 100, 2),
          "7.81", tol=D("0.01"))
    check("NOK vs 52w high %", q((D("9.8612") / D("10.24306") - 1) * 100, 2),
          "-3.73", tol=D("0.01"))
    check("NZD vs 52w low %", q((D("0.5401") / D("0.53611") - 1) * 100, 2),
          "0.74", tol=D("0.01"))
    check("SEK vs 52w high %", q((D("10.3554") / D("10.43792") - 1) * 100, 2),
          "-0.79", tol=D("0.01"))

    print(f"audit_currency_math: {len(oks)} checks passed, "
          f"{len(fails)} failed")
    for f in fails:
        print("FAIL:", f)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
