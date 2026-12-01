import unittest
from datetime import date

from asset_stats.quality import bar_timing, benchmark, issue, row_usability


class FieldQualityTests(unittest.TestCase):
    def row(self, flags=(), eligible=True, ohlc=True):
        return dict(date=date(2026, 1, 1), flags=list(flags), eligible=eligible, ohlc_eligible=ohlc,
                    source_timezone='Asia/Ho_Chi_Minh', quote_at=None)

    def test_missing_quote_time_does_not_disqualify_daily_context(self):
        row = self.row(['community_daily_no_quote_time', 'sjc_time_unknown_start_of_day_cutoff'], ohlc=False)
        usage = row_usability(row)
        self.assertTrue(usage['daily_context'])
        self.assertTrue(usage['daily_price'])
        self.assertFalse(usage['intraday_quote'])
        self.assertFalse(usage['ohlc'])
        self.assertEqual(issue('community_daily_no_quote_time')['affected_fields'], ['quote_at'])

    def test_ohlc_error_leaves_independently_valid_close_available(self):
        row = self.row(['low_above_high'], ohlc=False)
        usage = row_usability(row)
        self.assertTrue(usage['daily_price'])
        self.assertFalse(usage['ohlc'])
        self.assertFalse(usage['atr'])
        self.assertNotIn('daily_price', issue('low_above_high')['affected_fields'])

    def test_bad_price_and_unknown_flag_are_not_silently_accepted(self):
        self.assertFalse(row_usability(self.row(['suspect_close_scale_or_jump_over_20pct'], eligible=False))['daily_price'])
        self.assertFalse(row_usability(self.row(['brand_new_unreviewed_flag']))['daily_price'])

    def test_carried_quote_is_context_not_a_fresh_daily_quote(self):
        usage = row_usability(self.row(['carried_quote']))
        self.assertTrue(usage['daily_context'])
        self.assertFalse(usage['daily_price'])

    def test_unknown_timestamps_stay_null_and_futures_contract_is_not_invented(self):
        row = self.row()
        times = bar_timing(row, '2026-01-02T00:00:00+00:00')
        for key in ('quote_at','bar_start_utc','bar_end_utc','is_closed','released_at','first_seen_at','vintage_at'):
            self.assertIsNone(times[key])
        definition = benchmark(dict(symbol='GC=F', instrument_type='gold_futures', currency='USD', unit='troy_ounce'))
        self.assertTrue(definition['futures']['continuous_alias'])
        self.assertIsNone(definition['futures']['contract_symbol'])
        self.assertEqual(definition['price_type'], 'close')
        self.assertIsNone(definition['venue'])


if __name__ == '__main__':
    unittest.main()
