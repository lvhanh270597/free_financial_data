import copy
import unittest
from datetime import date,datetime,timedelta,timezone

from asset_stats.vietnam import stock_document,observed_returns,approved,correlation

NOW=datetime(2026,12,3,16,tzinfo=timezone.utc)
CONTEXT=dict(schema_version=1,generated_at_utc=NOW.isoformat())
DEFAULTS=dict(calendar_windows=[30,60,365],sma_periods=[20],ema_periods=[20],min_tail_returns=20)


class VietnamPrices(unittest.TestCase):
    def setUp(self):
        self.meta=dict(symbol='HPG',name='Hoa Phat',exchange='HOSE',kind='stock',unit='VND_per_share',unit_verified=True,
            status='ok',last_attempt_status='success',last_attempt_at=NOW.isoformat(),last_successful_fetch_at=NOW.isoformat(),source_url='https://example.com')
        self.rows=[[d,price,price,price,price,1000,price,[]] for d,price in [('2026-11-30',19500),('2026-12-01',19800),('2026-12-02',20050),('2026-12-03',20100)]]
        self.manifest=dict(max_fetch_age_days=3,max_observation_age_days=7)

    def doc(self):return stock_document(self.meta,self.rows,self.manifest,date(2026,12,3),DEFAULTS,self.rows[:-1],CONTEXT,{})

    def test_quote_uses_exact_completed_native_period_and_keeps_provisional_source_separate(self):
        doc=self.doc();self.assertEqual(doc['quote']['period'],'2026-12-02');self.assertEqual(doc['quote']['value'],20050)
        self.assertTrue(doc['quote']['ready']);self.assertTrue(doc['latest_source_observation']['is_preliminary'])
        self.assertEqual(doc['calendar_windows']['30']['price']['count'],3)

    def test_null_latest_completed_period_is_not_replaced_with_an_old_price(self):
        self.rows[-2][4]=None;self.rows[-2][7]=['missing_or_nonpositive_close']
        q=self.doc()['quote'];self.assertEqual(q['period'],'2026-12-02');self.assertFalse(q['ready']);self.assertIsNone(q['value'])

    def test_no_matched_trades_and_unit_mismatch_cannot_be_approved(self):
        for flag in ('no_matched_trades','trade_value_unit_mismatch'):
            self.rows[-2][7]=[flag]
            self.assertFalse(self.doc()['quote']['ready']);self.assertIsNone(self.doc()['quote']['value'])

    def test_source_failure_and_stale_consumer_clock_refuse_current_price(self):
        good=self.doc();self.assertFalse(approved(good,NOW+timedelta(days=5))['ready'])
        self.meta['last_attempt_status']='error';self.assertFalse(self.doc()['quote']['ready'])

    def test_native_unit_verification_is_required(self):
        self.meta['unit_verified']=False;self.assertFalse(self.doc()['quote']['ready'])

    def test_returns_do_not_bridge_missing_sessions_or_adjustment_breaks(self):
        rows=copy.deepcopy(self.rows[:-1]);pairs={(rows[0][0],rows[1][0]),(rows[1][0],rows[2][0])}
        ret,bad=observed_returns(rows,pairs);self.assertEqual(len(ret),2)
        rows[-1][6]/=2;ret,bad=observed_returns(rows,pairs)
        self.assertEqual(len(ret),1);self.assertEqual(bad['provider_adjustment_factor_changed'],1)
        ret,bad=observed_returns(self.rows[:-1],set());self.assertFalse(ret);self.assertEqual(bad['missing_reference_session'],2)

    def test_correlation_needs_identical_full_return_intervals_and_enough_samples(self):
        a={(str(i),str(i+1)):float(i) for i in range(35)}
        self.assertEqual(correlation(a,a,'')['pearson_correlation'],1)
        b={('other',str(i+1)):float(i) for i in range(35)}
        self.assertEqual(correlation(a,b,'')['pairs'],0)

    def test_annualization_is_not_invented_from_observed_index_dates(self):
        w=self.doc()['calendar_windows']['365']
        self.assertIsNone(w['returns']['annualized_log_volatility_pct'])
        self.assertEqual(w['returns']['annualization_status'],'exchange_calendar_unverified')

    def test_provisional_row_does_not_auto_finalize_when_calendar_date_passes(self):
        self.rows[-2][7]=['preliminary_source_bar']
        doc=self.doc();self.assertFalse(doc['quote']['ready']);self.assertIsNone(doc['quote']['value'])


if __name__=='__main__':unittest.main()
