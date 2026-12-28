from unittest.mock import AsyncMock
from datetime import date
from app.providers.public_data import parse_csv,parse_statements
from test_app import _build_test_client

def test_public_csv():
    meta=dict(fred_id='X',units='pc1')
    text='observation_date,X\n2024-01-01,100\n2024-02-01,.\n2025-01-01,110\n2025-02-01,150'
    r=parse_csv(text,meta)
    assert len(r)==1 and round(float(r[0]['value']),3)==10
    assert parse_csv('<html>',meta)==[]

def test_public_api(tmp_path):
    c,app,_=_build_test_client(tmp_path,fred_api_key='')
    d=date.today().isoformat()
    app.state.fred.http.get_text=AsyncMock(return_value=(200,'observation_date,FEDFUNDS\n'+d+',1.25'))
    data=c.get('/api/macro/series/FEDFUNDS').json()
    assert data['source']=='fred_public_csv' and data['latest']==1.25

def test_public_financials(tmp_path):
    c,app,md=_build_test_client(tmp_path,sec_identity='')
    def block(k,v,currency='USD'):
        return {'quarterly'+k:[dict(currencyCode=currency,asOfDate=d,reportedValue={'raw':v}) for d in ['2024-03-31','2024-06-30','2024-09-30','2024-12-31']]}
    data={'timeseries':{'result':[block('NetIncome',2),block('GrossProfit',4),block('CostOfRevenue',6),block('TotalRevenue',700,'EUR')]}}
    assert parse_statements(data)['ttm']['revenue']==40
    md.http.get_json=AsyncMock(return_value=(200,data))
    assert c.get('/api/research/ABC/financials?period=ttm').json()['rows'][0]['revenue']==40
    assert not c.get('/api/research/ABC/financials?period=ttm&filed_by=2024-12-31').json()['rows']
    row=c.get('/api/research/peers?symbols=ABC').json()['peers'][0]
    assert row['price'] and row['ttm_revenue']==40
