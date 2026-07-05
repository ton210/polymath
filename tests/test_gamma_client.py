import json
from pathlib import Path

import httpx
import respx

from polymath.clients.gamma import GammaClient

FIX = Path(__file__).parent / "fixtures"


@respx.mock
async def test_fetch_active_markets_paginates_and_parses():
    page1 = json.loads((FIX / "gamma_markets_page1.json").read_text())
    empty = json.loads((FIX / "gamma_markets_empty.json").read_text())
    route = respx.get("https://gamma-api.polymarket.com/markets")
    route.side_effect = [
        httpx.Response(200, json=page1),
        httpx.Response(200, json=empty),
    ]

    async with GammaClient("https://gamma-api.polymarket.com") as client:
        markets = await client.fetch_active_markets(min_liquidity=0, min_volume=0)

    assert {m.condition_id for m in markets} == {"c1", "c2"}
    m = markets[0]
    assert [t.token_id for t in m.tokens] == ["yes1", "no1"]
    assert [t.outcome for t in m.tokens] == ["Yes", "No"]
    assert m.neg_risk is True
    assert m.neg_risk_market_id == "E1"
    assert m.liquidity == 12000


@respx.mock
async def test_end_date_range_is_forwarded_and_sorted():
    # A resolution window must be passed server-side and sorted soonest-first, else
    # Gamma's default order buries near-term markets and the pool goes empty.
    route = respx.get("https://gamma-api.polymarket.com/markets")
    route.side_effect = [httpx.Response(200, json=[])]
    async with GammaClient("https://gamma-api.polymarket.com") as client:
        await client.fetch_active_markets(
            min_liquidity=0, min_volume=0,
            end_date_min="2026-07-05T00:00:00Z", end_date_max="2026-07-09T00:00:00Z")
    p = route.calls[0].request.url.params
    assert p["end_date_min"] == "2026-07-05T00:00:00Z"
    assert p["end_date_max"] == "2026-07-09T00:00:00Z"
    assert p["order"] == "endDate" and p["ascending"] == "true"


@respx.mock
async def test_pagination_advances_by_actual_batch_size_not_limit():
    # Gamma caps the page below the requested limit; offset must advance by the
    # number actually returned, or markets between pages get silently skipped.
    def _mkt(cid):
        return {"conditionId": cid, "question": "Q", "slug": cid,
                "clobTokenIds": "[\"y\",\"n\"]", "outcomes": "[\"Yes\",\"No\"]",
                "active": True, "closed": False, "acceptingOrders": True,
                "negRisk": False, "liquidityNum": 1000, "volumeNum": 1000}
    page1 = [_mkt(f"a{i}") for i in range(3)]   # 3 returned despite limit=500
    route = respx.get("https://gamma-api.polymarket.com/markets")
    route.side_effect = [
        httpx.Response(200, json=page1),
        httpx.Response(200, json=[]),
    ]
    async with GammaClient("https://gamma-api.polymarket.com") as client:
        await client.fetch_active_markets(min_liquidity=0, min_volume=0)
    # second request's offset must equal the first batch length (3), not 500
    assert route.calls[1].request.url.params["offset"] == "3"


@respx.mock
async def test_fetch_active_markets_stops_on_deep_offset_422():
    # Gamma returns 422 (not an empty page) once offset runs past the data.
    page1 = json.loads((FIX / "gamma_markets_page1.json").read_text())
    respx.get("https://gamma-api.polymarket.com/markets").side_effect = [
        httpx.Response(200, json=page1),
        httpx.Response(422, json={"error": "offset too large"}),
    ]
    async with GammaClient("https://gamma-api.polymarket.com") as client:
        markets = await client.fetch_active_markets(min_liquidity=0, min_volume=0)
    # Page 1 markets are kept; the 422 ends pagination instead of crashing.
    assert {m.condition_id for m in markets} == {"c1", "c2"}


@respx.mock
async def test_fetch_active_markets_filters_low_liquidity():
    page1 = json.loads((FIX / "gamma_markets_page1.json").read_text())
    empty = json.loads((FIX / "gamma_markets_empty.json").read_text())
    respx.get("https://gamma-api.polymarket.com/markets").side_effect = [
        httpx.Response(200, json=page1),
        httpx.Response(200, json=empty),
    ]
    async with GammaClient("https://gamma-api.polymarket.com") as client:
        markets = await client.fetch_active_markets(min_liquidity=10000, min_volume=0)
    assert {m.condition_id for m in markets} == {"c1"}   # c2 has 8000 < 10000
