"""Run from backend with PYTHONPATH=. python tests/browser_smoke.py after npm run build."""
import os
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright
from test_v6 import (Settings, FakeMacroNewsV6, FakeMarketDataProvider, FakeFredClient, TieredCacheStore, create_app, TestClient)

with TemporaryDirectory() as tmp, sync_playwright() as pw:
    cfg=Settings(db_path=tmp+'/test.db',env='production',sec_identity='',gemini_api_key='',finnhub_api_key='',app_access_pin_hash='')
    app=create_app(cfg,market_data=FakeMarketDataProvider(cfg),macro_news=FakeMacroNewsV6(cfg),fred_client=FakeFredClient(cfg,TieredCacheStore(cfg.db_path)))
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'),args=['--no-sandbox'])
    with TestClient(app) as client:
        def fulfill(route):
            rq=route.request
            if not rq.url.startswith('http://testserver/'):
                return route.abort()
            r=client.request(rq.method,rq.url,content=rq.post_data_buffer,headers={'content-type':'application/json'})
            route.fulfill(body=r.content,status=r.status_code,content_type=r.headers.get('content-type','text/plain'))
        page=browser.new_page()
        page.route('**/*',fulfill)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.set_default_timeout(4000)
        for tab,action,expected in [
            ('market',None,'Market Mood'),('research','Load company','SEC statements'),
            ('screen','Screen peers','submitted companies'),('scenario','Run stress test','Estimated one-day impact'),
            ('sources',None,'Finnhub'),('macro','Load history','VALUE'),('compare',None,'Reconciled')]:
            page.goto('http://testserver/?tab='+tab)
            if action: page.get_by_role('button',name=action,exact=True).click()
            try: page.get_by_text(expected).first.wait_for()
            except Exception: print(page.locator('body').inner_text()[:600]);raise
            print(tab,'OK')
        assert not errors,errors
    browser.close()
