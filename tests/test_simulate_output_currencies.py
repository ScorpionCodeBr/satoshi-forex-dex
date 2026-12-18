"""Independent validation of the ten currency-design sections printed by
simulate.py (BRL, JPY, GBP, CHF, AUD, CAD, NZD, SEK, NOK, MXN).

simulate.py is never imported.  It is run once as a subprocess and its real
stdout is parsed.  Every expected number below is re-derived here, in exact
Fraction arithmetic, from published input literals only (mint size, the
BTC/USD level of the section, the FX design rate, the cost inputs, the
30-day range and, where the narrative uses them, the 52-week extremes).
Nothing is copied from the simulator's own arithmetic:

  * BTC/<ccy>   = BTC/USD * (<ccy> per USD), inverting the quote first when
                  the section quotes USD per <ccy> (GBP, AUD, NZD);
  * EUR/<ccy>   = 1.08 * (<ccy> per USD)   (the paper's design EUR/USD,
                  used for every cross, live sections included);
  * collateral  = mint / BTC/<ccy> per side, twice that in total;
  * settlement  = holder gets mint / P1 BTC, the hedge provider gets the
                  rest of the locked total (2C - holder), so BTC is
                  conserved exactly; ccy values are BTC * P1 and the hedge
                  return is value/mint - 1.  Scenarios are the exact
                  -10% / +10% / -50% / +100% moves, not rounded prices;
  * AMM net     = gross * (1 - 0.05%);
  * vault net   = gross * (1 - 0.10%) * (1 - 0.10%)  (two legs; the printed
                  "0.20%" label is the effective 0.1999% rounded);
  * bank and third-party-provider nets from their printed/published inputs
                  (spread, board buy rate, haircut, flat fee, quote fee);
  * range edges = edge / design rate - 1, checked against the +-30% band.

A printed token passes when it is within half a unit of its last printed
digit of the exact value (so the test checks rounding, not formatting
luck).  Bound statements ("fits inside +-5%") are checked as inequalities.
EXPECTED_COUNTS pins how many printed numbers each section must yield, so
a parser that silently stops matching fails instead of passing empty.

Real defects found by this re-derivation were NOT smoothed over: each was
isolated in its own named expected-failure test, and on 2026-12-17 all
eleven in this file were fixed in simulate.py (and the document numbers
they moved) and converted to the passing regressions at the bottom, at
full assertion strength -- the corrected superlatives are asserted as
printed and re-derived, not merely the old phrases asserted absent.

Not validated here (external facts, not arithmetic; this test is offline
and does not re-fetch any source): the FX/BTC levels, ranges, board rates
and quote fees themselves; dates and section numbers; policy rates and
their history (AUD 4.85% / 18-year high / five hikes, NZD 2.75% -> 3.00%,
SEK 2.00%, MXN 6.25% and the 25bp moves); export shares (NZD dairy 34%,
NOK oil and gas 57%, oil near $98); the 2015 CHF floor move of ~30%; the
one-month drift figures quoted as raw market returns for GBP (3.38%) and
NZD (3.16%), and the CHF "drifted 5%" (no one-month return is published
for it, only the range); the "largest drift so far" claims for GBP and
CHF and "calmest of the four" for JPY, because no one-month drift or
range is published for every earlier currency (EUR in particular); and
whether the rows match the whitepaper, which is a different document.
Two published inputs are not printed in their section and are taken from
the design notes: the US$ 10,000 cost-comparison principal (all sections)
and the CAD provider quote rate of 1.4269 (only its US$ 35.28 fee is
printed; the rate differs from the 1.4256 design rate).
"""

import re
import subprocess
import sys
import unittest
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EUR_USD = F("1.08")          # design cross rate, every section
PRINCIPAL = F(10_000)        # US$ cost-comparison amount
AMM_FEE = F("0.0005")
LEG_FEE = F("0.001")         # mint leg and redeem leg, each
BAND = F(30)                 # +-30% roll band, in percent
SCENARIOS = [F("0.9"), F("1.1"), F("0.5"), F(2)]

# Published inputs, one row per section, in printed order.
#   quote: "per_usd" -> fx is <ccy> per USD; "usd_per" -> USD per <ccy>.
#   bank / provider: (kind, inputs...) -- see _bank() and _provider().
#   year: 52-week (low, high) where the narrative or a defect test needs it.
CURRENCIES = [
    dict(ccy="BRL", mint="10000", btc_usd="90000", quote="per_usd", fx="5.68",
         rng=("5.5108", "5.9490"),
         bank=("additive", "2", "3.5"), provider=None, saving_usd_first=True,
         header="== SATBRL design: mint R$ 10,000 at BTC/BRL 511,200 (Dec 2026) =="),
    dict(ccy="JPY", mint="1000000", btc_usd="90000", quote="per_usd", fx="160.65",
         rng=("158.15", "160.82"),
         bank=("board_fee", "159.40", "1500"), provider=None,
         header="== SATJPY design: mint 1,000,000 JPY at BTC/JPY 14,458,500 (Dec 2026) =="),
    dict(ccy="GBP", mint="10000", btc_usd="47500", quote="usd_per", fx="1.30",
         rng=("1.2918", "1.3503"),
         bank=("rate_margin_fee", "3.0", "15"),
         provider=("pct_fixed", "0.41", "1.70"),
         header="== SATGBP design: mint 10,000 GBP at BTC/GBP 36,538.46 (Dec 2026) =="),
    dict(ccy="CHF", mint="10000", btc_usd="47500", quote="per_usd", fx="0.856",
         rng=("0.81276", "0.85619"), year=("0.76038", "0.85619"),
         bank=("haircut_fee", "1.70", "5"),
         provider=("pct_fixed", "0.45", "1.70"),
         header="== SATCHF design: mint 10,000 CHF at BTC/CHF 40,660 (Dec 2026) =="),
    dict(ccy="AUD", mint="10000", btc_usd="47500", quote="usd_per", fx="0.6576",
         rng=("0.65758", "0.69234"), year=("0.65499", "0.72777"),
         bank=("haircut", "2.5"), provider=("pct_fixed", "0.28", "0.52"),
         header="== SATAUD design: mint 10,000 AUD at BTC/AUD 72,232.36 (Dec 2026) =="),
    dict(ccy="CAD", mint="10000", btc_usd="47500", quote="per_usd", fx="1.4256",
         rng=("1.41054", "1.43848"), year=("1.34818", "1.43848"),
         bank=("board_fee", "1.3816", "45"),
         provider=("fixed_quote", "35.28", "1.4269"),
         header="== SATCAD design: mint 10,000 CAD at BTC/CAD 67,716.00 (Dec 2026) =="),
    dict(ccy="NZD", mint="10000", btc_usd="47500", quote="usd_per", fx="0.5401",
         rng=("0.53611", "0.56496"), year=("0.53611", "0.60927"),
         bank=("haircut_fee", "1.7", "0"),
         provider=("pct_fixed", "0.31", "7.34"),
         header="== SATNZD design: mint 10,000 NZD at BTC/NZD 87,946.68 (Dec 2026) =="),
    dict(ccy="SEK", mint="10000", btc_usd="47500", quote="per_usd", fx="10.3554",
         rng=("9.76198", "10.43792"), year=("8.7385", "10.43792"),
         bank=("buy_margin", "10.2664"),
         provider=("pct_fixed", "0.30", "7.60"),
         header="== SATSEK design: mint 10,000 SEK at BTC/SEK 491,881.50 (Dec 2026) =="),
    dict(ccy="NOK", mint="10000", btc_usd="47500", quote="per_usd", fx="9.8612",
         rng=("9.38746", "9.95737"), year=("9.14688", "10.24306"),
         bank=("buy_margin", "9.8340"),
         provider=("quote_fee", "27.10", "7000"),
         header="== SATNOK design: mint 10,000 NOK at BTC/NOK 468,407.00 (Dec 2026) =="),
    dict(ccy="MXN", mint="10000", btc_usd="49342.13", quote="per_usd", fx="19.7590",
         rng=("18.4197", "19.8515"), year=("16.85701", "19.9656"),
         bank=("buy_margin", "18.9100"),
         provider=("quote_fee", "67.57", "10000"),
         header="== SATMXN design: mint 10,000 MXN at BTC/MXN 974,951.15 (Dec 2026) =="),
]

# Printed numbers checked per section: header 2 + rate line 4 + locks 3 +
# settlement 4 rows x 8 + cost heading 1 + cross 4 + range 5 + band 1
# = 52, plus the section's cost rows and derivable narrative numbers.
# MXN includes its -50% price and its margin over the provider,
# both fixed 2026-12-17 and pinned again as regressions below.
EXPECTED_COUNTS = {"BRL": 63, "JPY": 63, "GBP": 65, "CHF": 65, "AUD": 65,
                   "CAD": 66, "NZD": 66, "SEK": 68, "NOK": 69, "MXN": 69}

NUM = r"[+-]?\d[\d,]*(?:\.\d+)?"


def per_usd(cfg):
    """<ccy> per USD, inverting a USD-per-<ccy> quote."""
    fx = F(cfg["fx"])
    return fx if cfg["quote"] == "per_usd" else 1 / fx


def btc_ccy(cfg):
    return F(cfg["btc_usd"]) * per_usd(cfg)


def bank_net_and_tokens(cfg):
    kind, args = cfg["bank"][0], [F(a) for a in cfg["bank"][1:]]
    rate, gross = per_usd(cfg), PRINCIPAL * per_usd(cfg)
    if kind == "additive":        # spread % + tax %, both on the principal
        net = PRINCIPAL * (1 - sum(args) / 100) * rate
        return net, args + [net]
    if kind == "board_fee":       # board buy rate, flat fee in <ccy>
        net = PRINCIPAL * args[0] - args[1]
        return net, args + [net]
    if kind == "rate_margin_fee":  # margin added to a USD-per-<ccy> rate
        net = PRINCIPAL / (F(cfg["fx"]) * (1 + args[0] / 100)) - args[1]
        return net, args + [net]
    if kind == "haircut_fee":
        net = gross * (1 - args[0] / 100) - args[1]
        return net, args + [net]
    if kind == "haircut":
        net = gross * (1 - args[0] / 100)
        return net, args + [net]
    if kind == "buy_margin":      # buy rate; printed % below the design rate
        net = PRINCIPAL * args[0]
        return net, [args[0], (1 - args[0] / rate) * 100, net]
    raise AssertionError(kind)


def provider_net_and_tokens(cfg):
    kind, args = cfg["provider"][0], [F(a) for a in cfg["provider"][1:]]
    rate = per_usd(cfg)
    if kind == "pct_fixed":       # % of principal + flat US$ fee, then convert
        net = (PRINCIPAL - PRINCIPAL * args[0] / 100 - args[1]) * rate
        return net, args + [net]
    if kind == "fixed_quote":     # flat US$ fee at the provider's own rate
        net = (PRINCIPAL - args[0]) * args[1]
        return net, [args[0], net]
    if kind == "quote_fee":       # a quoted US$ fee on a stated amount
        share = args[0] / args[1]
        net = PRINCIPAL * (1 - share) * rate
        return net, [share * 100, net]
    raise AssertionError(kind)


def amm_net(cfg):
    return PRINCIPAL * per_usd(cfg) * (1 - AMM_FEE)


def bank_margin_pct(cfg):
    """Bank FX margin alone, in percent (the BRL tax is not a margin)."""
    kind, args = cfg["bank"][0], [F(a) for a in cfg["bank"][1:]]
    if kind in ("additive", "rate_margin_fee", "haircut_fee", "haircut"):
        return args[0]
    return (1 - args[0] / per_usd(cfg)) * 100   # board / buy rate vs design


def range_width_pct(cfg):
    lo, hi = (F(x) for x in cfg["rng"])
    return (hi - lo) / F(cfg["fx"]) * 100


class CurrencyOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run([sys.executable, "simulate.py"], cwd=ROOT,
                              capture_output=True, text=True, timeout=300)
        assert proc.returncode == 0, proc.stderr[-2000:]
        cls.stdout = proc.stdout
        cls.sections = {}
        starts = []
        for cfg in CURRENCIES:
            i = cls.stdout.find(cfg["header"])
            assert i >= 0, f"header not found: {cfg['header']}"
            starts.append((i, cfg))
        starts.sort()
        for (i, cfg), (j, _) in zip(starts, starts[1:] + [(len(cls.stdout), None)]):
            end = cls.stdout.find("rows match", i)
            cls.sections[cfg["ccy"]] = cls.stdout[i:cls.stdout.find("\n", end)]

    # -- checking helpers -------------------------------------------------
    def check(self, token, expected, what):
        """Printed token must be the exact value rounded to its last digit."""
        clean = token.replace(",", "").lstrip("+")
        decimals = len(clean.split(".")[1]) if "." in clean else 0
        tol = F(1, 2 * 10 ** decimals)
        self.assertLessEqual(
            abs(F(clean) - expected), tol,
            f"{what}: printed {token}, exact {float(expected)!r} "
            f"(tolerance {float(tol)})")
        self.count += 1

    def check_tokens(self, line, expected, what):
        tokens = re.findall(NUM, line)
        self.assertEqual(len(tokens), len(expected),
                         f"{what}: tokens {tokens} in {line!r}")
        for token, value in zip(tokens, expected):
            self.check(token, value, what)

    def search(self, pattern, text, what):
        m = re.search(pattern, text)
        self.assertIsNotNone(m, f"{what}: {pattern!r} not found")
        return m

    def bound(self, token, actual_pct, what):
        """A printed 'inside +-X%' bound must really contain the move."""
        self.assertLess(actual_pct, F(token), f"{what}: {float(actual_pct)}")
        self.count += 1

    # -- the ten sections -------------------------------------------------
    def validate(self, cfg):
        ccy, text = cfg["ccy"], self.sections[cfg["ccy"]]
        self.count = 0
        mint, fx, rate, price = F(cfg["mint"]), F(cfg["fx"]), per_usd(cfg), btc_ccy(cfg)
        lines = text.splitlines()

        # Header is locked verbatim in setUpClass; its two numbers re-derived.
        m = self.search(rf"mint (?:R\$ )?({NUM}).*?BTC/{ccy} ({NUM})", lines[0], ccy)
        self.check(m.group(1), mint, f"{ccy} header mint")
        self.check(m.group(2), price, f"{ccy} header BTC/{ccy}")

        # Rate line: BTC/USD, the FX quote as quoted, BTC/<ccy>, EUR cross.
        m = self.search(rf"BTC/USD ({NUM}) .*?\| (?:USD/{ccy}|{ccy}/USD) ({NUM}) "
                        rf".*?\| BTC/{ccy} ({NUM}) \| EUR/{ccy} ({NUM})", lines[1], ccy)
        for token, value, what in [
                (m.group(1), F(cfg["btc_usd"]), "BTC/USD"),
                (m.group(2), fx, "FX quote"),
                (m.group(3), price, f"BTC/{ccy} = BTC/USD x {ccy}/USD"),
                (m.group(4), EUR_USD * rate, f"EUR/{ccy} cross")]:
            self.check(token, value, f"{ccy} {what}")
        # The cross must also agree with the BTC prices, not just the FX leg.
        self.assertEqual(EUR_USD * rate, price / (F(cfg["btc_usd"]) / EUR_USD))

        m = self.search(rf"Each side locks ({NUM}) BTC, total ({NUM}) BTC "
                        rf"\((?:R\$ )?({NUM})", text, ccy)
        side = mint / price
        self.check(m.group(1), side, f"{ccy} collateral per side")
        self.check(m.group(2), 2 * side, f"{ccy} collateral total")
        self.check(m.group(3), 2 * mint, f"{ccy} collateral value")

        # Settlement rows, exact scenarios.
        rows = [ln for ln in lines if ln.startswith("settle:")]
        self.assertEqual(len(rows), 4, ccy)
        for row, move in zip(rows, SCENARIOS):
            p1 = price * move
            holder = mint / p1
            hedge = 2 * side - holder
            self.assertEqual(holder + hedge, 2 * side)   # BTC conservation
            self.assertEqual(holder * p1, mint)           # holder made whole
            expected = [price, p1, (move - 1) * 100, holder, mint,
                        hedge, hedge * p1, (hedge * p1 / mint - 1) * 100]
            tokens = re.findall(NUM, row)
            self.assertEqual(len(tokens), 8, row)
            for k, (token, value) in enumerate(zip(tokens, expected)):
                self.check(token, value, f"{ccy} settle {float(move)} col {k}")

        # Cost comparison.
        head = next(i for i, ln in enumerate(lines) if "Cost comparison" in ln)
        self.check(re.findall(NUM, lines[head])[-1], fx, f"{ccy} cost rate")
        cost = []
        for ln in lines[head + 1:]:
            if not ln.strip():
                break
            cost.append(ln)
        bank, bank_tokens = bank_net_and_tokens(cfg)
        amm = amm_net(cfg)
        vault = PRINCIPAL * rate * (1 - LEG_FEE) ** 2
        expected_rows = [bank_tokens,
                         [AMM_FEE * 100, amm],
                         [(1 - (1 - LEG_FEE) ** 2) * 100, vault]]
        provider = None
        if cfg["provider"]:
            provider, tokens = provider_net_and_tokens(cfg)
            expected_rows.append(tokens)
        if ccy == "BRL":
            # 2026-12-18: IOF is not a saving. The note line is
            # wording, not a cost row, and the difference is
            # against the 2% spread alone.
            note = cost.pop()
            self.assertIn("IOF is not a saving", note)
            bank = PRINCIPAL * rate * F("0.98")
        saving = amm - bank
        saving_usd = saving / rate
        expected_rows.append([saving_usd, saving] if cfg.get("saving_usd_first")
                             else [saving, saving_usd])
        self.assertEqual(len(cost), len(expected_rows), cost)
        for ln, expected in zip(cost, expected_rows):
            self.check_tokens(ln, expected, f"{ccy} cost row {ln.strip()[:24]}")
        self.assertGreater(amm, bank, f"{ccy}: AMM must beat the bank")

        # EUR cross swap of 10,000.
        ln = next(ln for ln in lines if "SATEUR ->" in ln)
        gross = PRINCIPAL * EUR_USD * rate
        self.check_tokens(ln, [PRINCIPAL, gross, gross * AMM_FEE,
                               gross * (1 - AMM_FEE)], f"{ccy} EUR cross")

        # 30-day range against the band.
        head = next(ln for ln in lines if "volatility vs" in ln)
        self.check(self.search(r"\+\-(\d+)%", head, ccy).group(1),
                   BAND, f"{ccy} band")
        m = self.search(rf"30-day \S+ range ({NUM})-({NUM}) = ({NUM})% to "
                        rf"({NUM})% around ({NUM})", text, ccy)
        lo, hi = (F(x) for x in cfg["rng"])
        for token, value, what in [
                (m.group(1), lo, "range low"), (m.group(2), hi, "range high"),
                (m.group(3), (lo / fx - 1) * 100, "low %"),
                (m.group(4), (hi / fx - 1) * 100, "high %"),
                (m.group(5), fx, "design rate")]:
            self.check(token, value, f"{ccy} {what}")
        worst = max(abs(lo / fx - 1), abs(hi / fx - 1)) * 100
        self.assertLess(worst, BAND, f"{ccy}: a month must fit the band")

        self.narrative(cfg, text, worst, amm, bank, provider)
        self.assertEqual(self.count, EXPECTED_COUNTS[ccy],
                         f"{ccy}: checked {self.count} printed numbers")
        return self.count

    def narrative(self, cfg, text, worst, amm, bank, provider):
        """Derivable numbers in the volatility paragraph (see module note
        for the external ones deliberately left out)."""
        ccy, fx = cfg["ccy"], F(cfg["fx"])
        para = text[text.index("volatility vs"):]
        # The "+-30% roll trigger" restated in the paragraph.
        self.bound(self.search(r"\+\-(\d+)% roll trigger", para, ccy).group(1),
                   worst, f"{ccy} trigger")
        if ccy in ("BRL", "JPY"):
            self.bound(self.search(r"fits inside \+\-(\d+)%", para, ccy).group(1),
                       worst, f"{ccy} stated bound")
        if ccy == "AUD":
            # Published one-month return -5.12% on a USD-per-AUD quote is a
            # 5.12% fall of the currency itself: printed as 5%.
            self.check(self.search(r"fell\s+(\d+)% in a month", para, ccy).group(1),
                       F("5.12"), "AUD monthly fall")
        if ccy == "CAD":
            self.bound(self.search(r"fits inside\s+\+\-([\d.]+)%", para, ccy).group(1),
                       worst, "CAD stated bound")
            self.check(self.search(r"([\d.]+)% below the 52-week high", para, ccy).group(1),
                       (1 - fx / F(cfg["year"][1])) * 100, "CAD below year high")
        if ccy == "NZD":
            self.check(self.search(r"([\d.]+)% above its\s+52-week low", para, ccy).group(1),
                       (fx / F(cfg["year"][0]) - 1) * 100, "NZD above year low")
        if ccy == "SEK":
            self.check(self.search(r"([\d.]+)% below its\s+52-week high", para, ccy).group(1),
                       (1 - fx / F(cfg["year"][1])) * 100, "SEK below year high")
            self.check(self.search(r"([\d.]+)% is the third-cheapest", para, ccy).group(1),
                       bank_margin_pct(cfg), "SEK margin restated")
            self.check(self.search(rf"beats it by kr ({NUM})", para, ccy).group(1),
                       amm - bank, "SEK saving restated")
        if ccy in ("NOK", "MXN"):
            lo, hi = (F(x) for x in cfg["year"])
            self.check(self.search(r"([\d.]+)% above the 52-week low", para, ccy).group(1),
                       (fx / lo - 1) * 100, f"{ccy} above year low")
            self.check(self.search(r"([\d.]+)% below\s+the high", para, ccy).group(1),
                       (1 - fx / hi) * 100, f"{ccy} below year high")
            self.check(self.search(r"([\d.]+)% is the (?:cheapest|widest)", para, ccy).group(1),
                       bank_margin_pct(cfg), f"{ccy} margin restated")
            m = self.search(rf"beats it by\s+(?:kr|Mex\$) ({NUM}) — and beats "
                            rf"(?:a consumer FX transfer service|\w+) by (?:kr|Mex\$) ({NUM})", para, ccy)
            self.check(m.group(1), amm - bank, f"{ccy} saving restated")
            self.check(m.group(2), amm - provider,
                       f"{ccy} margin over provider")

    def test_brl(self): self.validate(CURRENCIES[0])
    def test_jpy(self): self.validate(CURRENCIES[1])
    def test_gbp(self): self.validate(CURRENCIES[2])
    def test_chf(self): self.validate(CURRENCIES[3])
    def test_aud(self): self.validate(CURRENCIES[4])
    def test_cad(self): self.validate(CURRENCIES[5])
    def test_nzd(self): self.validate(CURRENCIES[6])
    def test_sek(self): self.validate(CURRENCIES[7])
    def test_nok(self): self.validate(CURRENCIES[8])
    def test_mxn(self): self.validate(CURRENCIES[9])

    def test_section_order_and_total_count(self):
        positions = [self.stdout.find(c["header"]) for c in CURRENCIES]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(sum(EXPECTED_COUNTS.values()), 659)

    def test_superlatives_that_hold(self):
        """Ranking claims that survive re-derivation (the ones that do not
        are the regression tests below).  Margins exclude the BRL tax."""
        margins = sorted((bank_margin_pct(c), c["ccy"]) for c in CURRENCIES)
        self.assertEqual([c for _, c in margins[:3]], ["NOK", "JPY", "SEK"],
                         "NOK thinnest, SEK third-thinnest")
        self.assertEqual(margins[-1][1], "MXN", "MXN widest bank margin")
        savings = sorted(((amm_net(c) - bank_net_and_tokens(c)[0]) / per_usd(c),
                           c["ccy"]) for c in CURRENCIES)
        self.assertEqual(savings[0][1], "NOK", "NOK smallest saving")
        self.assertEqual([c for _, c in savings[-2:]], ["MXN", "BRL"],
                         "MXN second-largest saving in dollars")
        # NOK is also where the bank beats the third-party provider.
        nok = CURRENCIES[8]
        self.assertGreater(bank_net_and_tokens(nok)[0],
                           provider_net_and_tokens(nok)[0])

    # -- fixed defects, regressions (2026-12-17) -------------------------
    # A one-month return of +x% in USD/<ccy> is NOT an x% fall of the
    # currency: the currency is worth 1/(1+x) of what it was, a fall of
    # x/(1+x).  SEK, NOK and MXN used to print the pair return.
    def _drift(self, ccy, pair_return_pct, pattern):
        x = F(pair_return_pct) / 100
        token = self.search(pattern, self.sections[ccy], ccy).group(1)
        self.count = 0
        self.check(token, x / (1 + x) * 100, f"{ccy} currency fall")

    def test_regression_sek_drift_is_pair_return(self):
        # Was 4.73%; USD/SEK +4.73% means the krona fell 4.52%.
        self._drift("SEK", "4.73", r"krona fell ([\d.]+)%")

    def test_regression_nok_drift_is_pair_return(self):
        # Was 3.61%; USD/NOK +3.61% means the krone fell 3.48%.
        self._drift("NOK", "3.61", r"krone fell ([\d.]+)%")

    def test_regression_mxn_drift_is_pair_return(self):
        # Was 6.4%; USD/MXN +6.4% means the peso fell 6.0%.
        self._drift("MXN", "6.4", r"peso fell ([\d.]+)%")

    # "Range" claims below are true only for the largest one-sided distance
    # from the design rate, which is not the width of a range.  Widths, in
    # percent of the design rate: BRL 7.71, MXN 7.25, SEK 6.53, NOK 5.78,
    # NZD 5.34, AUD 5.29, CHF 5.07, GBP 4.50, CAD 1.96, JPY 1.66.

    def test_regression_cad_tightest_range(self):
        # Was "the tightest 30-day range": JPY 1.66% wide is
        # tighter than CAD 1.96%.  The corrected claim, with
        # both widths re-derived from the published ranges.
        text = self.sections["CAD"]
        self.assertNotIn("The tightest 30-day range", text)
        m = self.search(r"second-tightest 30-day range width so far "
                        r"\(([\d.]+)%\s+of the design rate, behind only "
                        r"the yen at ([\d.]+)%\)", text, "CAD width")
        self.count = 0
        self.check(m.group(1), range_width_pct(CURRENCIES[5]), "CAD width")
        self.check(m.group(2), range_width_pct(CURRENCIES[1]), "JPY width")
        ranked = sorted(CURRENCIES[:6], key=range_width_pct)
        self.assertEqual([c["ccy"] for c in ranked[:2]], ["JPY", "CAD"])


    def test_regression_sek_widest_range_at_the_time(self):
        # Was "the widest": BRL 7.71% wide beats SEK 6.53%.
        text = self.sections["SEK"]
        m = self.search(r"second-widest 30-day range\s+width in the "
                        r"paper at the time \(([\d.]+)% of the design\s+"
                        r"rate, behind only the real at ([\d.]+)%\)",
                        text, "SEK width")
        self.count = 0
        self.check(m.group(1), range_width_pct(CURRENCIES[7]), "SEK width")
        self.check(m.group(2), range_width_pct(CURRENCIES[0]), "BRL width")
        ranked = sorted(CURRENCIES[:8], key=range_width_pct, reverse=True)
        self.assertEqual([c["ccy"] for c in ranked[:2]], ["BRL", "SEK"])


    def test_regression_mxn_widest_range(self):
        # Was "the widest": BRL 7.71% wide beats MXN 7.25%.
        text = self.sections["MXN"]
        m = self.search(r"second-widest 30-day\s+range width in the "
                        r"paper \(([\d.]+)% of the design rate,\s+behind "
                        r"only the real at ([\d.]+)%\)", text, "MXN width")
        self.count = 0
        self.check(m.group(1), range_width_pct(CURRENCIES[9]), "MXN width")
        self.check(m.group(2), range_width_pct(CURRENCIES[0]), "BRL width")
        ranked = sorted(CURRENCIES, key=range_width_pct, reverse=True)
        self.assertEqual([c["ccy"] for c in ranked[:2]], ["BRL", "MXN"])


    def test_regression_nzd_weakest_design_rate(self):
        # Was "the weakest design rate in the paper".  Distance
        # from the weak end of the own 52-week range: CHF sits
        # 0.02% below its year high in USD/CHF, AUD 0.40% above
        # its year low, NZD 0.74% above its own -- NZD is not
        # the closest, and the output now says so.
        text = self.sections["NZD"]
        self.assertNotIn("weakest design rate", text)
        self.assertIn("the franc and the Aussie sit nearer theirs", text)
        by = {c["ccy"]: c for c in CURRENCIES}
        distance = {
            "CHF": (1 - F(by["CHF"]["fx"]) / F(by["CHF"]["year"][1])) * 100,
            "AUD": (F(by["AUD"]["fx"]) / F(by["AUD"]["year"][0]) - 1) * 100,
            "NZD": (F(by["NZD"]["fx"]) / F(by["NZD"]["year"][0]) - 1) * 100,
        }
        self.assertEqual(sorted(distance, key=distance.get),
                         ["CHF", "AUD", "NZD"], distance)


    def test_regression_mxn_weakest_in_a_year(self):
        # Was "the weakest peso in a year", in the same paragraph
        # that says the rate is 1.03% below the 52-week high
        # (19.7590 vs 19.9656).  Near, not at, is the true claim.
        text = self.sections["MXN"]
        self.assertNotIn("the weakest peso in a year", text)
        self.assertIn("near the weakest peso print of the year", text)
        self.assertIn("not the weakest itself", text)
        cfg = CURRENCIES[9]
        self.assertLess(F(cfg["fx"]), F(cfg["year"][1]))

    def test_regression_mxn_half_price_cent(self):
        # Exact half of 974,951.14667 is 487,475.573335, which rounds to
        # 487,475.57; the row printed 487,475.58 (the half of the already
        # rounded price), 0.0067 out -- more than half a cent.  The hedge
        # balance is then a positive dust amount, not exactly zero either.
        row = [ln for ln in self.sections["MXN"].splitlines()
               if ln.startswith("settle:")][2]
        self.count = 0
        self.check(re.findall(NUM, row)[1], btc_ccy(CURRENCIES[9]) / 2,
                   "MXN -50% price")

    def test_regression_mxn_margin_over_provider_cent(self):
        # Was Mex$ 1,236.33, which is the difference of the two
        # already-rounded nets (197,491.21 - 196,254.88).  The exact
        # difference is 1,236.32063, which rounds to 1,236.32.
        cfg = CURRENCIES[9]
        token = self.search(rf"beats (?:a consumer FX transfer service|\w+) by Mex\$ ({NUM})",
                            self.sections["MXN"], "MXN").group(1)
        self.count = 0
        self.check(token, amm_net(cfg) - provider_net_and_tokens(cfg)[0],
                   "MXN margin over provider")

    def test_regression_negative_zero_hedge_balance(self):
        # GBP and AUD fed cent-rounded settlement prices back into the
        # vault, so at -50% the holder takes a hair more than the locked
        # total and the hedge provider was printed at -0.000000 BTC (-0).
        # A hedge balance cannot be negative; exact prices give 0.
        for cfg in CURRENCIES:
            ccy = cfg["ccy"]
            row = [ln for ln in self.sections[ccy].splitlines()
                   if ln.startswith("settle:")][2]
            self.assertNotIn("-0.000000", row, f"{ccy}: {row}")
            self.assertIn("HP 0.000000 BTC", row, f"{ccy}: {row}")


if __name__ == "__main__":
    unittest.main()
