import datetime
import unittest

import pandas as pd

from screen_rules import (
    EM_DASH,
    MIN_BOARD_SIZE,
    annotate_board_metrics,
    board_session_status,
    earnings_context,
    extension_metrics,
    format_optional_number,
    realized_vol_pct,
    relative_strength_vs_benchmarks,
    sma_stack_alignment,
    thin_market_note,
    tradability_from_chain,
)


class MissingValueTests(unittest.TestCase):
    def test_missing_numbers_render_as_em_dash_not_zero(self):
        self.assertEqual(format_optional_number(None), EM_DASH)
        self.assertEqual(format_optional_number(float('nan')), EM_DASH)
        self.assertEqual(format_optional_number(0.0, digits=1), '0.0')
        self.assertEqual(format_optional_number(8.46, digits=1), '8.5')


class SmaStackTests(unittest.TestCase):
    def test_full_stack_requires_all_three_comparisons(self):
        aligned = sma_stack_alignment(110, 105, 100, 90)
        self.assertEqual(aligned['state'], 'aligned')
        self.assertTrue(aligned['sma9_gt_sma20'])
        self.assertTrue(aligned['sma20_gt_sma50'])
        self.assertTrue(aligned['sma50_gt_sma200'])
        self.assertEqual(aligned['passed'], 3)

    def test_flag_pullback_can_be_near_when_sma9_dips_through_sma20(self):
        near = sma_stack_alignment(99.4, 100.0, 95.0, 80.0)
        self.assertEqual(near['state'], 'near')
        self.assertFalse(near['sma9_gt_sma20'])
        self.assertTrue(near['sma20_gt_sma50'])
        self.assertTrue(near['sma50_gt_sma200'])
        self.assertEqual(near['passed'], 2)

    def test_missing_sma_is_unknown_not_failed_zero(self):
        missing = sma_stack_alignment(None, 100, 90, 80)
        self.assertEqual(missing['state'], 'unknown')
        self.assertIsNone(missing['sma9_gt_sma20'])
        self.assertEqual(missing['label'], EM_DASH)

    def test_annotate_uses_tradingview_sma_fields_without_daily_bars(self):
        frame = pd.DataFrame([{
            'ticker': 'NYSE:HIGH',
            'close': 50.0,
            'SMA9': 49.0,
            'SMA20': 47.0,
            'SMA50': 44.0,
            'SMA200': 40.0,
            'SMA10': 48.5,
            'ADR': 4.0,
            'Perf.1M': 12.0,
            'Perf.3M': 20.0,
            'earnings_release_next_date': None,
        }])
        out = annotate_board_metrics(frame, benchmarks={}, as_of=datetime.date(2026, 12, 21))
        self.assertEqual(out.iloc[0]['sma_stack_state'], 'aligned')
        self.assertEqual(int(out.iloc[0]['sma_stack_passed']), 3)


class RelativeStrengthAndExtensionTests(unittest.TestCase):
    def test_relative_strength_is_versus_spy_and_qqq_not_universe_percentile(self):
        benches = {
            'SPY': {'Perf.1M': 2.0, 'Perf.3M': -5.0, 'ATRP': 1.5},
            'QQQ': {'Perf.1M': 4.0, 'Perf.3M': -8.0, 'ATRP': 2.0},
        }
        rs = relative_strength_vs_benchmarks(12.0, 20.0, 3.0, benches)
        self.assertAlmostEqual(rs['rs_1m_spy'], 10.0)
        self.assertAlmostEqual(rs['rs_3m_spy'], 25.0)
        self.assertAlmostEqual(rs['rs_1m_qqq'], 8.0)
        self.assertAlmostEqual(rs['rs_3m_qqq'], 28.0)
        self.assertAlmostEqual(rs['rs_1m_spy_atr'], 10.0 / 3.0)

    def test_missing_benchmark_or_stock_return_stays_unknown(self):
        rs = relative_strength_vs_benchmarks(None, 20.0, 3.0, {'SPY': {'Perf.1M': 2.0}})
        self.assertIsNone(rs['rs_1m_spy'])
        self.assertIsNone(rs['rs_3m_qqq'])

    def test_extension_flags_forty_percent_above_sma50_and_reports_adr_units(self):
        stretched = extension_metrics(close=140.0, sma10=120.0, sma20=110.0, sma50=100.0, adr=5.0)
        self.assertTrue(stretched['extended'])
        self.assertAlmostEqual(stretched['pct_above_sma50'], 40.0)
        self.assertAlmostEqual(stretched['sma10_adr'], ((140.0 / 120.0) - 1.0) * 100.0 / 5.0)
        calm = extension_metrics(close=105.0, sma10=102.0, sma20=100.0, sma50=98.0, adr=4.0)
        self.assertFalse(calm['extended'])
        missing = extension_metrics(close=105.0, sma10=None, sma20=100.0, sma50=None, adr=None)
        self.assertIsNone(missing['sma10_adr'])
        self.assertFalse(missing['extended'])
        unknown = extension_metrics(close=105.0, sma10=None, sma20=None, sma50=None, adr=None)
        self.assertIsNone(unknown['extended'])


class EarningsAndTradabilityTests(unittest.TestCase):
    def test_missing_earnings_is_unknown_not_no_earnings(self):
        ctx = earnings_context(None, as_of=datetime.date(2026, 12, 21))
        self.assertEqual(ctx['status'], 'unknown')
        self.assertEqual(ctx['label'], 'earnings unknown')
        self.assertIsNone(ctx['days'])
        self.assertFalse(ctx['in_hold_window'])

    def test_earnings_inside_two_to_four_week_hold_is_flagged(self):
        as_of = datetime.date(2026, 12, 21)
        soon = earnings_context(datetime.date(2027, 1, 8), as_of=as_of)
        self.assertEqual(soon['days'], 18)
        self.assertTrue(soon['in_hold_window'])
        self.assertIn('18 days', soon['label'])
        later = earnings_context(1798675200, as_of=as_of)  # 2026-12-30 evening New York
        self.assertEqual(later['days'], 9)
        far = earnings_context(datetime.date(2027, 2, 4), as_of=as_of)
        self.assertEqual(far['days'], 45)
        self.assertFalse(far['in_hold_window'])

    def test_tradability_unknown_when_chain_missing(self):
        missing = tradability_from_chain(None)
        self.assertEqual(missing['status'], 'unknown')
        self.assertEqual(missing['label'], 'options unknown')
        thin = tradability_from_chain({
            'total_volume': 120,
            'total_oi': 800,
            'atm_spread_pct': 18.0,
        })
        self.assertEqual(thin['status'], 'thin')
        liquid = tradability_from_chain({
            'total_volume': 25_000,
            'total_oi': 80_000,
            'atm_spread_pct': 3.5,
        })
        self.assertEqual(liquid['status'], 'tradable')
        self.assertIn('3.5%', liquid['label'])

    def test_realized_vol_needs_enough_closes(self):
        self.assertIsNone(realized_vol_pct([100.0] * 5))
        closes = [100.0 + (i % 3) for i in range(25)]
        hv = realized_vol_pct(closes)
        self.assertIsNotNone(hv)
        self.assertGreater(hv, 0)


class SessionAndThinMarketTests(unittest.TestCase):
    def test_thin_market_note_only_when_board_is_under_ten(self):
        self.assertEqual(thin_market_note(4), 'thin market: 4 names')
        self.assertEqual(thin_market_note(0), 'thin market: 0 names')
        self.assertIsNone(thin_market_note(MIN_BOARD_SIZE))
        self.assertIsNone(thin_market_note(13))

    def test_stale_when_more_than_one_session_behind(self):
        friday = datetime.date(2026, 12, 18)
        monday = datetime.datetime(2026, 12, 21, 21, 0, tzinfo=datetime.timezone.utc)
        tuesday = datetime.datetime(2026, 12, 22, 21, 0, tzinfo=datetime.timezone.utc)
        fresh = board_session_status(friday, now=monday)
        self.assertFalse(fresh['stale'])
        self.assertEqual(fresh['sessions_behind'], 1)
        stale = board_session_status(friday, now=tuesday)
        self.assertTrue(stale['stale'])
        self.assertGreater(stale['sessions_behind'], 1)
        missing = board_session_status(None, now=tuesday)
        self.assertTrue(missing['stale'])


if __name__ == '__main__':
    unittest.main()
