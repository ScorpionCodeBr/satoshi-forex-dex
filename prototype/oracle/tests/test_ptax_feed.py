# Offline tests for the SFD Phase 2 PTAX feed adapter
# (prototype/oracle/ptax_feed.py). No network: every payload
# is a literal in the researched Olinda shape and every
# expected micro value is computed by hand (rate x 1e6),
# never by running the module's conversion backwards.

import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import brl_leg  # noqa: E402
import ptax_feed  # noqa: E402

# 2026-12-08 16:00 UTC, the section 3.5 design-rate date
# (same literal as test_brl_leg.py).
NOW = 1_796_745_600


def payload(rows):
    return '{"value": [' + ", ".join(rows) + "]}"


DESIGN_ROW = ('{"cotacaoCompra": 5.679660, '
              '"cotacaoVenda": 5.680340, '
              '"dataHoraCotacao": "2026-12-08 13:04:25.123"}')


class ParseTest(unittest.TestCase):
    def test_design_pair_exact_micro(self):
        # Hand literals: 5.679660 x 1e6 = 5,679,660;
        # 5.680340 x 1e6 = 5,680,340 (midpoint 5.68).
        self.assertEqual(
            ptax_feed.parse_ptax_response(payload([DESIGN_ROW])),
            {"ptax_buy_usd_brl_micro": 5_679_660,
             "ptax_sell_usd_brl_micro": 5_680_340,
             "ptax_date": "2026-12-08"})

    def test_four_decimal_published_shape(self):
        # Researched example shape: 5.1856 / 5.1862 publish
        # to 4 decimals -> 5,185,600 / 5,186,200 micro.
        row = ('{"cotacaoCompra": 5.1856, '
               '"cotacaoVenda": 5.1862, '
               '"dataHoraCotacao": "2026-12-07 13:02:11"}')
        parsed = ptax_feed.parse_ptax_response(
            payload([row]), expected_date="2026-12-07")
        self.assertEqual(parsed["ptax_buy_usd_brl_micro"],
                         5_185_600)
        self.assertEqual(parsed["ptax_sell_usd_brl_micro"],
                         5_186_200)
        self.assertEqual(parsed["ptax_date"], "2026-12-07")

    def test_bytes_payload_and_equal_sides(self):
        row = ('{"cotacaoCompra": 5.68, '
               '"cotacaoVenda": 5.680000, '
               '"dataHoraCotacao": "2026-12-08T13:04:25"}')
        parsed = ptax_feed.parse_ptax_response(
            payload([row]).encode("utf-8"))
        self.assertEqual(parsed["ptax_buy_usd_brl_micro"],
                         5_680_000)
        self.assertEqual(parsed["ptax_sell_usd_brl_micro"],
                         5_680_000)

    def test_empty_value_is_named_no_fix(self):
        with self.assertRaisesRegex(ValueError, "no PTAX fix"):
            ptax_feed.parse_ptax_response('{"value": []}')

    def test_expected_date_mismatch_refuses(self):
        with self.assertRaisesRegex(ValueError, "wrong-day"):
            ptax_feed.parse_ptax_response(
                payload([DESIGN_ROW]),
                expected_date=datetime.date(2026, 12, 9))

    def test_sub_micro_precision_refuses_never_rounds(self):
        # 5.6796601 would need rounding to 5,679,660 micro;
        # the adapter must refuse instead.
        row = DESIGN_ROW.replace("5.679660", "5.6796601")
        with self.assertRaisesRegex(
                ValueError, "not exactly representable"):
            ptax_feed.parse_ptax_response(payload([row]))

    def test_missing_string_bool_and_nonpositive_sides(self):
        cases = [
            ('{"cotacaoVenda": 5.680340, '
             '"dataHoraCotacao": "2026-12-08 13:04:25"}',
             "missing cotacaoCompra"),
            (DESIGN_ROW.replace("5.679660", '"5.679660"'),
             "not a JSON number"),
            (DESIGN_ROW.replace("5.679660", "true"),
             "not a JSON number"),
            (DESIGN_ROW.replace("5.679660", "0"),
             "not a positive rate"),
            (DESIGN_ROW.replace("5.679660", "-5.679660"),
             "not a positive rate"),
            (DESIGN_ROW.replace("5.679660", "NaN"),
             "non-JSON constant"),
        ]
        for row, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    ptax_feed.parse_ptax_response(payload([row]))

    def test_inverted_pair_refuses(self):
        row = ('{"cotacaoCompra": 5.680340, '
               '"cotacaoVenda": 5.679660, '
               '"dataHoraCotacao": "2026-12-08 13:04:25"}')
        with self.assertRaisesRegex(ValueError, "inverted"):
            ptax_feed.parse_ptax_response(payload([row]))

    def test_malformed_payloads_refuse(self):
        cases = [
            ("not json", "not valid JSON"),
            ('{"rows": []}', "OData object"),
            ('{"value": {}}', "not a list"),
            ('{"value": [5]}', "not an object"),
            (payload([DESIGN_ROW.replace(
                '"cotacaoCompra": 5.679660',
                '"cotacaoCompra": 5.679660, '
                '"cotacaoCompra": 5.679661')]),
             "duplicate key"),
            (b'{"value": [{"cotacaoCompra": 5.68, '
             b'"cotacaoVenda": 5.68, '
             b'"dataHoraCotacao": "2026-12-08 \xff"}]}',
             "not valid UTF-8"),
        ]
        for body, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    ptax_feed.parse_ptax_response(body)

    def test_bad_timestamps_refuse(self):
        for stamp in ('"2026-12-08"', '"08/12/2026 13:04:25"',
                      '"2026-13-08 13:04:25"', '20261208',
                      '"2026-12-08 13:04:25-03:00"'):
            row = DESIGN_ROW.replace(
                '"2026-12-08 13:04:25.123"', stamp)
            with self.subTest(stamp=stamp):
                with self.assertRaisesRegex(
                        ValueError, "dataHoraCotacao"):
                    ptax_feed.parse_ptax_response(payload([row]))

    def test_implausible_rate_refuses_before_scaling(self):
        row = DESIGN_ROW.replace("5.679660", "1e30")
        with self.assertRaisesRegex(ValueError, "plausible"):
            ptax_feed.parse_ptax_response(payload([row]))


class BulletinTest(unittest.TestCase):
    def row(self, buy, sell, bulletin=None):
        extra = (f', "tipoBoletim": "{bulletin}"'
                 if bulletin else "")
        return ('{"cotacaoCompra": %s, "cotacaoVenda": %s, '
                '"dataHoraCotacao": "2026-12-08 13:04:25"%s}'
                % (buy, sell, extra))

    def test_only_closing_bulletin_counts(self):
        # Opening/intermediate bulletins legitimately
        # differ and are ignored unread -- even a malformed
        # non-closing row cannot poison the closing fix.
        body = payload([
            self.row("5.6000", "5.6010", "Abertura"),
            '{"tipoBoletim": "Intermediario"}',
            self.row("5.679660", "5.680340", "Fechamento"),
        ])
        parsed = ptax_feed.parse_ptax_response(body)
        self.assertEqual(parsed["ptax_buy_usd_brl_micro"],
                         5_679_660)
        self.assertEqual(parsed["ptax_sell_usd_brl_micro"],
                         5_680_340)

    def test_no_closing_bulletin_refuses(self):
        body = payload([self.row("5.6000", "5.6010",
                                 "Abertura")])
        with self.assertRaisesRegex(ValueError, "Fechamento"):
            ptax_feed.parse_ptax_response(body)

    def test_mixed_tagged_untagged_refuses(self):
        body = payload([
            self.row("5.679660", "5.680340", "Fechamento"),
            self.row("5.679660", "5.680340"),
        ])
        with self.assertRaisesRegex(ValueError, "mixes"):
            ptax_feed.parse_ptax_response(body)

    def test_identical_duplicates_collapse(self):
        body = payload([DESIGN_ROW, DESIGN_ROW])
        parsed = ptax_feed.parse_ptax_response(body)
        self.assertEqual(parsed["ptax_buy_usd_brl_micro"],
                         5_679_660)

    def test_disagreeing_rows_refuse_never_pick(self):
        other = self.row("5.679000", "5.680000")
        with self.assertRaisesRegex(ValueError, "disagreeing"):
            ptax_feed.parse_ptax_response(
                payload([DESIGN_ROW, other]))
        closing_a = self.row("5.679660", "5.680340",
                             "Fechamento")
        closing_b = self.row("5.679000", "5.680000",
                             "Fechamento")
        with self.assertRaisesRegex(ValueError, "disagreeing"):
            ptax_feed.parse_ptax_response(
                payload([closing_a, closing_b]))


class UrlAndFetchTest(unittest.TestCase):
    def test_url_shape(self):
        self.assertEqual(
            ptax_feed.cotacao_dolar_dia_url("2026-12-08"),
            "https://olinda.bcb.gov.br/olinda/servico/PTAX/"
            "versao/v1/odata/CotacaoDolarDia"
            "(dataCotacao=@dataCotacao)"
            "?@dataCotacao='12-08-2026'&$format=json"
            "&$select=cotacaoCompra,cotacaoVenda,"
            "dataHoraCotacao")
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            ptax_feed.cotacao_dolar_dia_url("12-08-2026")

    def test_fetch_with_fake_opener_no_network(self):
        calls = []

        def fake_opener(url, timeout):
            calls.append((url, timeout))
            return payload([DESIGN_ROW]).encode("utf-8")

        parsed = ptax_feed.fetch_ptax(
            "2026-12-08", opener=fake_opener, timeout=7)
        self.assertEqual(parsed["ptax_date"], "2026-12-08")
        self.assertEqual(parsed["ptax_sell_usd_brl_micro"],
                         5_680_340)
        self.assertEqual(len(calls), 1)
        self.assertIn("@dataCotacao='12-08-2026'", calls[0][0])
        self.assertEqual(calls[0][1], 7)

    def test_fetch_wrong_day_answer_refuses(self):
        def fake_opener(url, timeout):
            return payload([DESIGN_ROW])

        with self.assertRaisesRegex(ValueError, "wrong-day"):
            ptax_feed.fetch_ptax("2026-12-09",
                                 opener=fake_opener)


class IntegrationTest(unittest.TestCase):
    def test_parsed_fix_builds_leg_at_design_settlement(self):
        # Parser output splats straight into build_brl_leg:
        # BTC/USD 9,000,000 cents x midpoint 5.68 =
        # 51,120,000 centavos (hand literal, section 3.5),
        # live spot median R$ 511,200, no halts.
        parsed = ptax_feed.parse_ptax_response(
            payload([DESIGN_ROW]), expected_date="2026-12-08")
        leg, halts = brl_leg.build_brl_leg(
            btc_usd_cents=9_000_000,
            btc_brl_spot_prices={"venue_a": 511_000.0,
                                 "venue_b": 511_200.0,
                                 "venue_c": 511_400.0},
            now=NOW,
            **parsed)
        self.assertEqual(halts, [])
        self.assertEqual(leg["settlement_btc_brl_cents"],
                         51_120_000)
        self.assertEqual(
            brl_leg.select_price_cents(leg, "settlement"),
            51_120_000)


if __name__ == "__main__":
    unittest.main()
