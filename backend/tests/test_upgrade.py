import csv
import io
import pytest
from app.analytics import normalize_price_series
from test_app import _build_test_client

def test_no_adjustment_jump():
    series = normalize_price_series([dict(date='2025-01-02',close=100,adj_close=50),
                                     dict(date='2025-01-03',close=100)])
    assert series.series.tolist()==[100,100]

@pytest.mark.parametrize('mode',['drift','monthly','quarterly','annual'])
def test_carry_reconciles_and_csv(tmp_path,mode):
    client,_,_=_build_test_client(tmp_path)
    args=dict(left='BASKET:SPY:60,TLT:40',right='QQQ',window='3M',rebalance=mode,
              methodology='continuous_strategy',initial_capital=25000,tx_cost_bps=35)
    r=client.get('/api/compare',params=args).json()
    leg=r['left']
    assert abs(sum(x['net_contribution'] for x in leg['constituents'])+25000-leg['ending_value_10k'])<0.02
    out=client.get('/api/compare',params={**args,'format':'csv'})
    assert float(list(csv.DictReader(io.StringIO(out.text)))[-1]['left_growth'])==leg['ending_value_10k']

def test_reject_short_window_and_invalid_units(tmp_path):
    client,_,_=_build_test_client(tmp_path)
    assert client.get('/api/compare?left=SPY&right=QQQ&window=3Y').status_code==400
    for target,shock,status in [('SPY','credit_hy_bps',400),('7203.T','hyg_return_pct',422),('SPY','hyg_return_pct',200)]:
        assert client.post('/api/scenarios/analyze',json=dict(target=target,shocks={shock:3})).status_code==status

def test_missing_integrations(tmp_path):
    client,_,_=_build_test_client(tmp_path,sec_identity='')
    assert client.get('/api/research/CMCSA/financials').json()['status']=='unconfigured'
    assert client.get('/api/research/CMCSA/valuation').json()['multiples']['market_cap'] is None

def test_cutoff():
    from app.providers.edgar_client import normalize_xbrl_facts
    from test_edgar_fundamentals import _make_ytd_companyfacts
    data = _make_ytd_companyfacts()
    assert normalize_xbrl_facts(data)['quarterly']
    assert normalize_xbrl_facts(data,filed_by='2001-01-01')['quarterly']==[]
