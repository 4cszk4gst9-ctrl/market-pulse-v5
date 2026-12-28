"""Validate optional connections without printing secrets or response bodies."""
import asyncio
import logging
import os
import httpx
from app.providers.fmp import URL

async def check(client,name,url,query,field,validate):
    value=os.getenv(name,'').strip()
    if not value:
        print(name,'SKIPPED (missing)')
        return
    headers={}
    if field:
        query[field]=value
    else:
        headers['User-Agent']=value
    try:
        response=await client.get(url,params=query,headers=headers)
        if response.status_code!=200:
            print(name,'HTTP',response.status_code,'check plan, quota or credentials')
        else:
            print(name,'OK' if validate(response.json()) else 'NO USABLE DATA')
    except Exception:
        print(name,'NETWORK OR RESPONSE ERROR')

async def main():
    logging.disable(logging.CRITICAL)
    async with httpx.AsyncClient(timeout=12) as client:
        await check(client,'SEC_IDENTITY','https://data.sec.gov/submissions/CIK0000320193.json',{},None,lambda d:bool(d['filings']['recent']['form']))
        await check(client,'FRED_API_KEY','https://api.stlouisfed.org/fred/series/observations',dict(series_id='FEDFUNDS',file_type='json',limit=2,sort_order='desc'),'api_key',lambda d:bool(d['observations']))
        await check(client,'FMP_API_KEY',URL,dict(symbol='AAPL'),'apikey',lambda d:d[0]['symbol']=='AAPL')
        await check(client,'FINNHUB_API_KEY','https://finnhub.io/api/v1/search',dict(q='AAPL'),'token',lambda d:bool(d['result']))
        await check(client,'TWELVEDATA_API_KEY','https://api.twelvedata.com/time_series',dict(symbol='AAPL',interval='1day',outputsize=2),'apikey',lambda d:bool(d['values']))

if __name__=='__main__':
    asyncio.run(main())
