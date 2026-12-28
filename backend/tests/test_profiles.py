import asyncio
from unittest.mock import AsyncMock
import pytest
from app.providers.fmp import Profiles
from app.config import Settings
from app.diagnostics import build_diagnostics

@pytest.mark.asyncio
async def test_key_optional_and_hidden():
    http=AsyncMock()
    assert await Profiles(http,"").get("AAPL")=={}
    http.get_json.assert_not_called()
    cfg=Settings(fmp_api_key="private_dummy_key")
    assert cfg.fmp_api_key not in str(build_diagnostics(cfg))

@pytest.mark.asyncio
async def test_cache_and_merge_requests():
    http=AsyncMock()
    http.get_json.return_value=(200,[dict(symbol="AAPL",currency="USD",marketCap=987)])
    profiles=Profiles(http,"dummy")
    a,b=await asyncio.gather(profiles.get("AAPL"),profiles.get("AAPL"))
    assert a==b==await profiles.get("AAPL") and a["market_cap"]==987
    assert http.get_json.await_count==1

@pytest.mark.asyncio
async def test_limits_and_currency():
    http=AsyncMock()
    http.get_json.return_value=(200,[dict(symbol="ABC",currency="JPY",marketCap=999)])
    profiles=Profiles(http,"dummy")
    assert "market_cap" not in await profiles.get("ABC")
    http.get_json.return_value=(429,None)
    assert await profiles.get("DIS")==await profiles.get("NFLX")=={}
    assert http.get_json.await_count==2
