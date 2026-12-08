import asyncio
from urllib.parse import unquote

import httpx
import pytest

import tdx_mcp.client as client_mod
import tdx_mcp.server as srv


def run(coro):
    return asyncio.run(coro)


def test_retries_on_429(tdx, monkeypatch):
    async def no_sleep(_s):
        return None

    monkeypatch.setattr(client_mod.asyncio, "sleep", no_sleep)
    responses = iter([httpx.Response(429), httpx.Response(200, json=[{"ok": 1}])])
    tdx.on("/Bus/Route/", handler=lambda r: next(responses))
    assert run(srv.tdx._request("GET", f"{client_mod.BASE_URL}/basic/v2/Bus/Route/City/Taipei")) == [{"ok": 1}]
    assert len(tdx.calls) == 2


def test_gives_up_after_three_429(tdx, monkeypatch):
    async def no_sleep(_s):
        return None

    monkeypatch.setattr(client_mod.asyncio, "sleep", no_sleep)
    tdx.on("/Bus/Route/", status=429, json={})
    with pytest.raises(RuntimeError, match="重試上限"):
        run(srv.tdx._request("GET", f"{client_mod.BASE_URL}/basic/v2/Bus/Route/City/Taipei"))


# ---------- geocoding ----------

LANDMARKS = [
    {"Name": "中華電信台北101服務中心", "Address": "A", "Geometry": "POINT (121.56 25.03)"},
    {"Name": "台北101", "Address": "臺北市信義區信義路五段7號", "Geometry": "POINT (121.5645 25.0339)"},
    {"Name": "無關地點", "Address": "B", "Geometry": "POINT (120 23)"},
]


def test_geocode_landmark_ranks_shortest_matching_name_first(tdx):
    tdx.on("/Markname/", json=LANDMARKS)
    hits = run(srv.tdx.geocode("台北101"))
    assert [h["name"] for h in hits] == ["台北101", "中華電信台北101服務中心"]
    assert (hits[0]["lat"], hits[0]["lon"]) == (25.0339, 121.5645)
    assert hits[0]["source"] == "landmark"


def test_geocode_address_query_tries_address_first(tdx):
    tdx.on("/Address/", json=[{"Address": "臺北市信義區市府路1號", "Geometry": "POINT (121.5654 25.0375)"}])
    hits = run(srv.tdx.geocode("台北市信義區市府路1號"))
    assert hits[0]["source"] == "address"
    assert "/Address/" in tdx.paths()[0]
    assert not any("/Markname/" in p for p in tdx.paths())


def test_geocode_falls_back_to_address(tdx):
    tdx.on("/Markname/", json=[]).on("/Address/", json=[{"Address": "x", "Geometry": "POINT (121 25)"}])
    hits = run(srv.tdx.geocode("某個地方"))
    assert hits[0]["source"] == "address"


def test_geocode_retries_landmark_with_formal_tai(tdx):
    def handler(request):
        if unquote(request.url.path).endswith("/臺北101"):
            return httpx.Response(200, json=[{**LANDMARKS[1], "Name": "臺北101"}])
        return httpx.Response(200, json=[])

    tdx.on("/Markname/", handler=handler)
    hits = run(srv.tdx.geocode("台北101"))
    assert hits and hits[0]["name"] == "臺北101"
    assert any(p.endswith("/Markname/臺北101") for p in tdx.paths())


def test_geocode_results_are_cached(tdx):
    tdx.on("/Markname/", json=LANDMARKS)
    run(srv.tdx.geocode("台北101"))
    run(srv.tdx.geocode("臺北101"))
    assert len(tdx.calls) == 1


def test_geocode_not_found(tdx):
    tdx.on("/GeoCode/", json=[])
    assert run(srv.tdx.geocode("不存在的地方")) == []
    assert run(srv.tdx.geocode("   ")) == []


def test_geocode_tolerates_api_errors(tdx):
    tdx.on("/GeoCode/", status=500, json={})
    assert run(srv.tdx.geocode("台北101")) == []
