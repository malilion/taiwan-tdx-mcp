"""TDX HTTP client with auth, retry, and OData helpers."""

import asyncio
from typing import Any, Optional

import httpx

from .auth import AuthManager
from .mappings import normalize_city

BASE_URL = "https://tdx.transportdata.tw/api"


class TdxClient:
    def __init__(self, auth: AuthManager):
        self.auth = auth
        self.client = httpx.AsyncClient(timeout=15.0)

    async def close(self):
        await self.client.aclose()

    async def _request(self, method: str, url: str, **kwargs) -> dict:
        token = await self.auth.get_token(self.client)
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {token}"
        headers.setdefault("Accept", "application/json")

        for attempt in range(3):
            try:
                resp = await self.client.request(method, url, headers=headers, **kwargs)
                if resp.status_code == 429:
                    wait = 2 ** attempt
                    await asyncio.sleep(wait)
                    continue
                resp.raise_for_status()
                return resp.json()
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429 and attempt < 2:
                    continue
                raise
        raise RuntimeError("請求失敗，已達重試上限")

    async def get_bus_eta(
        self,
        city: str,
        route_name: str,
        stop_keyword: Optional[str] = None,
        direction: Optional[int] = None,
    ) -> list:
        city_code = normalize_city(city)
        url = f"{BASE_URL}/basic/v2/Bus/EstimatedTimeOfArrival/City/{city_code}/{route_name}"
        params = {"$format": "JSON", "$top": 100}
        if direction is not None:
            params["$filter"] = f"Direction eq {direction}"
        data = await self._request("GET", url, params=params)
        results = data if isinstance(data, list) else []

        if stop_keyword:
            kw = stop_keyword.replace("臺", "台")
            results = [
                r for r in results
                if kw in (r.get("StopName", {}).get("Zh_tw", "") or "").replace("臺", "台")
            ]
        return results

    async def get_nearby_youbike(self, lat: float, lon: float, radius: int = 500, limit: int = 5) -> list:
        # Concurrent station + availability
        station_url = f"{BASE_URL}/advanced/v2/Bike/Station/NearBy"
        avail_url = f"{BASE_URL}/advanced/v2/Bike/Availability/NearBy"
        params = {
            "$format": "JSON",
            "$spatialFilter": f"nearby({lat},{lon},{radius})",
            "$top": limit * 2,
        }
        stations_task = self._request("GET", station_url, params=params)
        avail_task = self._request("GET", avail_url, params=params)
        stations, avails = await asyncio.gather(stations_task, avail_task)

        avail_map = {a.get("StationUID"): a for a in (avails or [])}
        results = []
        for s in (stations or []):
            uid = s.get("StationUID")
            a = avail_map.get(uid, {})
            pos = s.get("StationPosition", {})
            results.append({
                "name": s.get("StationName", {}).get("Zh_tw", ""),
                "lat": pos.get("PositionLat"),
                "lon": pos.get("PositionLon"),
                "distance": None,  # TDX NearBy doesn't always return distance; approximate if needed
                "available_rent": a.get("AvailableRentBikes", 0),
                "available_rent_detail": a.get("AvailableRentBikesDetail", {}),
                "available_return": a.get("AvailableReturnBikes", 0),
                "service_status": a.get("ServiceStatus", 0),
                "service_type": s.get("ServiceType"),
            })
        # Sort by available bikes desc as proxy, or keep order
        results = results[:limit]
        return results

    async def get_stations(self, mode: str) -> list:
        """Fetch and cache station list. mode: THSR or TRA"""
        from .cache import load_cache, save_cache

        cache_key = f"{mode.lower()}_stations"
        cached = load_cache(cache_key)
        if cached:
            return cached

        if mode.upper() == "THSR":
            url = f"{BASE_URL}/basic/v2/Rail/THSR/Station"
        else:
            url = f"{BASE_URL}/basic/v3/Rail/TRA/Station"
        data = await self._request("GET", url, params={"$format": "JSON", "$top": 200})
        stations = data if isinstance(data, list) else []
        save_cache(cache_key, stations)
        return stations

    async def resolve_station_id(self, mode: str, name: str) -> Optional[str]:
        from .cache import normalize_name

        stations = await self.get_stations(mode)
        target = normalize_name(name)
        for s in stations:
            zh = normalize_name(s.get("StationName", {}).get("Zh_tw", ""))
            if target == zh or target in zh or zh in target:
                return s.get("StationID")
        return None

    async def get_train_schedule(
        self,
        mode: str,
        origin_id: str,
        dest_id: str,
        date: str,
        after_time: Optional[str] = None,
        limit: int = 10,
    ) -> list:
        if mode.upper() == "THSR":
            url = f"{BASE_URL}/basic/v2/Rail/THSR/DailyTimetable/OD/{origin_id}/to/{dest_id}/{date}"
        else:
            url = f"{BASE_URL}/basic/v3/Rail/TRA/DailyTimetable/OD/{origin_id}/to/{dest_id}/{date}"
        params = {"$format": "JSON", "$top": limit * 2}
        data = await self._request("GET", url, params=params)
        trains = data if isinstance(data, list) else []

        if after_time:
            trains = [t for t in trains if t.get("OriginStopTime", {}).get("DepartureTime", "99:99") >= after_time]
        return trains[:limit]
