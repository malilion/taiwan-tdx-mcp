"""TDX HTTP client with auth, retry, and OData helpers."""

import asyncio
import re
from typing import Any, Optional
from urllib.parse import quote

import httpx

from .auth import AuthManager
from .mappings import bus_scope, normalize_city

BASE_URL = "https://tdx.transportdata.tw/api"

# Hints that a geocoding query is a street address rather than a landmark name.
_ADDRESS_HINTS = ("路", "街", "巷", "弄", "號", "段", "大道")


def _seg(value: str) -> str:
    """Percent-encode a value used as a single URL path segment."""
    return quote(str(value).strip(), safe="")


def _odata_str(value: str) -> str:
    """Escape a value for use inside an OData single-quoted string literal."""
    return str(value).replace("'", "''")


def _zh(value: Any) -> str:
    """Return the Zh_tw text of a TDX NameType, or the value itself if it is a plain string."""
    if isinstance(value, dict):
        return value.get("Zh_tw") or value.get("En") or ""
    return value or ""


def _parse_point(geometry: str) -> Optional[tuple[float, float]]:
    """Parse WKT 'POINT (lon lat)' into (lat, lon)."""
    m = re.match(r"\s*POINT\s*\(\s*([-\d.]+)\s+([-\d.]+)\s*\)", geometry or "", re.IGNORECASE)
    if not m:
        return None
    lon, lat = float(m.group(1)), float(m.group(2))
    return lat, lon


class TdxClient:
    def __init__(self, auth: AuthManager):
        self.auth = auth
        self.client = httpx.AsyncClient(timeout=15.0)
        self._geocode_cache: dict[str, list] = {}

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
        url = f"{BASE_URL}/basic/v2/Bus/EstimatedTimeOfArrival/{bus_scope(city)}/{_seg(route_name)}"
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

    async def get_nearby_parking(self, lat: float, lon: float, radius: int = 1000, limit: int = 5, city: Optional[str] = None) -> list:
        """Query nearby off-street parking lots with availability."""
        from .mappings import normalize_city
        # Prefer advanced NearBy if possible, fallback to city availability
        try:
            url = f"{BASE_URL}/advanced/v1/Parking/OffStreet/CarPark/NearBy"
            params = {
                "$format": "JSON",
                "$spatialFilter": f"nearby({lat},{lon},{radius})",
                "$top": limit * 2,
            }
            parks = await self._request("GET", url, params=params)
            parks = parks if isinstance(parks, list) else []
        except Exception:
            parks = []

        if not parks and city:
            city_code = normalize_city(city)
            avail_url = f"{BASE_URL}/basic/v1/Parking/OffStreet/ParkingAvailability/City/{city_code}"
            static_url = f"{BASE_URL}/basic/v1/Parking/OffStreet/CarPark/City/{city_code}"
            try:
                avails = await self._request("GET", avail_url, params={"$format": "JSON", "$top": 50})
                statics = await self._request("GET", static_url, params={"$format": "JSON", "$top": 100})
                static_map = {s.get("CarParkID"): s for s in (statics or [])}
                parks = []
                for a in (avails or [])[:limit]:
                    sid = a.get("CarParkID")
                    s = static_map.get(sid, {})
                    parks.append({**s, **a})
            except Exception:
                pass

        results = []
        for p in parks[:limit]:
            results.append({
                "name": p.get("CarParkName", {}).get("Zh_tw", p.get("CarParkName", "未知停車場")),
                "available": p.get("AvailableSpaces", p.get("AvailableSpacesDetail", {}).get("General", 0)),
                "total": p.get("TotalSpaces", 0),
                "lat": p.get("CarParkPosition", {}).get("PositionLat"),
                "lon": p.get("CarParkPosition", {}).get("PositionLon"),
                "address": p.get("Address", ""),
            })
        return results

    async def get_tra_live_delay(self, station: Optional[str] = None, train_no: Optional[str] = None) -> list:
        """Get TRA live board with delays."""
        if train_no:
            url = f"{BASE_URL}/basic/v3/Rail/TRA/TrainLiveBoard/TrainNo/{train_no}"
            data = await self._request("GET", url, params={"$format": "JSON"})
            return [data] if isinstance(data, dict) else data or []

        # Station live board
        url = f"{BASE_URL}/basic/v3/Rail/TRA/StationLiveBoard"
        params = {"$format": "JSON", "$top": 30}
        if station:
            # Resolve station if needed, but for simplicity use filter if ID known
            from .cache import normalize_name
            stations = await self.get_stations("TRA")
            target = normalize_name(station)
            station_id = None
            for s in stations:
                if normalize_name(s.get("StationName", {}).get("Zh_tw", "")) == target:
                    station_id = s.get("StationID")
                    break
            if station_id:
                params["$filter"] = f"StationID eq '{station_id}'"
        data = await self._request("GET", url, params=params)
        return data if isinstance(data, list) else []

    async def get_mrt_live_board(self, system: str, station: Optional[str] = None) -> list:
        """Get metro live board. system: TRTC, KRTC, TYMC, etc."""
        url = f"{BASE_URL}/basic/v2/Rail/Metro/LiveBoard/{system.upper()}"
        params = {"$format": "JSON", "$top": 50}
        if station:
            params["$filter"] = f"contains(StationName/Zh_tw,'{station}') or StationID eq '{station}'"
        data = await self._request("GET", url, params=params)
        return data if isinstance(data, list) else []

    async def get_freeway_traffic(
        self,
        keyword: Optional[str] = None,
        limit: int = 20,
        only_congested: bool = False,
    ) -> list:
        """Get live freeway (國道) section traffic from TDX.

        Endpoint: /basic/v2/Road/Traffic/Live/Freeway
        """
        url = f"{BASE_URL}/basic/v2/Road/Traffic/Live/Freeway"
        params = {"$format": "JSON", "$top": min(limit * 3, 100)}
        data = await self._request("GET", url, params=params)
        items = data if isinstance(data, list) else []

        if keyword:
            kw = keyword.replace("臺", "台").lower()
            items = [
                it for it in items
                if kw in (it.get("SectionName", {}).get("Zh_tw", "") or "").replace("臺", "台").lower()
                or kw in (it.get("SectionID", "") or "").lower()
            ]

        results = []
        for it in items:
            speed = it.get("TravelSpeed") or it.get("Speed") or it.get("AverageSpeed")
            level = it.get("CongestionLevel") or it.get("CongestionLevelID") or ""
            travel_time = it.get("TravelTime") or it.get("TravelTimeMinute")
            results.append({
                "section_id": it.get("SectionID", ""),
                "name": it.get("SectionName", {}).get("Zh_tw", it.get("SectionName", "")),
                "speed": speed,
                "congestion": level,
                "travel_time": travel_time,
                "update_time": it.get("UpdateTime") or it.get("DataCollectTime"),
                "direction": it.get("Direction") or it.get("LinkDirection"),
            })

        if only_congested:
            results = [
                r for r in results
                if (isinstance(r["speed"], (int, float)) and r["speed"] < 60)
                or (isinstance(r["congestion"], str) and any(x in str(r["congestion"]).lower() for x in ["壅", "塞", "heavy", "congest"]))
            ]

        results.sort(key=lambda r: r["speed"] if isinstance(r["speed"], (int, float)) else 999)
        return results[:limit]


    async def get_freeway_events(
        self,
        keyword: Optional[str] = None,
        limit: int = 20,
    ) -> list:
        """Get live freeway road events (accidents, construction, etc.).

        Endpoint: /basic/v1/Traffic/RoadEvent/LiveEvent/Freeway
        """
        url = f"{BASE_URL}/basic/v1/Traffic/RoadEvent/LiveEvent/Freeway"
        params = {"$format": "JSON", "$top": min(limit * 2, 100)}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            # Fallback path variations if needed
            return []
        items = data if isinstance(data, list) else (data.get("LiveEvents") or data.get("Items") or [] if isinstance(data, dict) else [])

        if keyword:
            kw = keyword.replace("臺", "台").lower()
            items = [
                it for it in items
                if kw in str(it).replace("臺", "台").lower()
            ]

        results = []
        for it in items[:limit * 2]:
            # Common fields in TDX LiveEvent
            title = (
                it.get("EventTitle")
                or it.get("Title")
                or it.get("Description")
                or it.get("EventType")
                or "道路事件"
            )
            if isinstance(title, dict):
                title = title.get("Zh_tw", str(title))
            location = (
                it.get("Location")
                or it.get("SectionName", {}).get("Zh_tw")
                or it.get("RoadName")
                or it.get("Mileage")
                or ""
            )
            if isinstance(location, dict):
                location = location.get("Zh_tw", str(location))
            start = it.get("StartTime") or it.get("PublishTime") or it.get("UpdateTime")
            end = it.get("EndTime") or it.get("ClearTime")
            impact = it.get("Impact") or it.get("Severity") or it.get("EventStatus") or ""
            results.append({
                "title": str(title)[:120],
                "location": str(location)[:80],
                "start": start,
                "end": end,
                "impact": impact,
                "type": it.get("EventType") or it.get("Type") or "",
            })
        return results[:limit]

    async def get_road_traffic(
        self,
        network: str = "freeway",
        keyword: Optional[str] = None,
        limit: int = 20,
        only_congested: bool = False,
    ) -> list:
        """Live traffic for freeway (國道) or highway (省道).

        network: 'freeway' or 'highway'
        """
        net = "Freeway" if network.lower() in ("freeway", "國道", "高速公路") else "Highway"
        url = f"{BASE_URL}/basic/v2/Road/Traffic/Live/{net}"
        params = {"$format": "JSON", "$top": min(limit * 3, 100)}
        data = await self._request("GET", url, params=params)
        items = data if isinstance(data, list) else []

        if keyword:
            kw = keyword.replace("臺", "台").lower()
            items = [
                it for it in items
                if kw in (it.get("SectionName", {}).get("Zh_tw", "") or "").replace("臺", "台").lower()
                or kw in (it.get("SectionID", "") or "").lower()
            ]

        results = []
        for it in items:
            speed = it.get("TravelSpeed") or it.get("Speed") or it.get("AverageSpeed")
            level = it.get("CongestionLevel") or it.get("CongestionLevelID") or ""
            travel_time = it.get("TravelTime") or it.get("TravelTimeMinute")
            results.append({
                "network": net,
                "section_id": it.get("SectionID", ""),
                "name": it.get("SectionName", {}).get("Zh_tw", it.get("SectionName", "")),
                "speed": speed,
                "congestion": level,
                "travel_time": travel_time,
                "update_time": it.get("UpdateTime") or it.get("DataCollectTime"),
            })

        if only_congested:
            results = [
                r for r in results
                if (isinstance(r["speed"], (int, float)) and r["speed"] < 60)
                or (isinstance(r["congestion"], str) and any(x in str(r["congestion"]).lower() for x in ["壅", "塞", "heavy", "congest"]))
            ]

        results.sort(key=lambda r: r["speed"] if isinstance(r["speed"], (int, float)) else 999)
        return results[:limit]

    async def get_road_events(
        self,
        network: str = "freeway",
        keyword: Optional[str] = None,
        limit: int = 20,
    ) -> list:
        """Live road events for freeway or highway."""
        net = "Freeway" if network.lower() in ("freeway", "國道", "高速公路") else "Highway"
        url = f"{BASE_URL}/basic/v1/Traffic/RoadEvent/LiveEvent/{net}"
        params = {"$format": "JSON", "$top": min(limit * 2, 100)}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else (data.get("LiveEvents") or data.get("Items") or [] if isinstance(data, dict) else [])

        if keyword:
            kw = keyword.replace("臺", "台").lower()
            items = [it for it in items if kw in str(it).replace("臺", "台").lower()]

        results = []
        for it in items[:limit * 2]:
            title = it.get("EventTitle") or it.get("Title") or it.get("Description") or it.get("EventType") or "道路事件"
            if isinstance(title, dict):
                title = title.get("Zh_tw", str(title))
            location = it.get("Location") or it.get("SectionName", {}).get("Zh_tw") or it.get("RoadName") or it.get("Mileage") or ""
            if isinstance(location, dict):
                location = location.get("Zh_tw", str(location))
            results.append({
                "network": net,
                "title": str(title)[:120],
                "location": str(location)[:80],
                "start": it.get("StartTime") or it.get("PublishTime") or it.get("UpdateTime"),
                "end": it.get("EndTime") or it.get("ClearTime"),
                "impact": it.get("Impact") or it.get("Severity") or it.get("EventStatus") or "",
            })
        return results[:limit]

    async def get_nearby_ev_chargers(
        self,
        lat: float,
        lon: float,
        radius: int = 1000,
        limit: int = 5,
    ) -> list:
        """Nearby EV charging stations (TDX green transport / EV).

        Tries common NearBy endpoints; returns empty list on failure.
        """
        candidates = [
            f"{BASE_URL}/advanced/v1/EV/Station/NearBy",
            f"{BASE_URL}/basic/v1/EV/Station/NearBy",
            f"{BASE_URL}/advanced/v1/Parking/EV/Station/NearBy",
        ]
        params = {
            "$format": "JSON",
            "$spatialFilter": f"nearby({lat},{lon},{radius})",
            "$top": limit * 2,
        }
        for url in candidates:
            try:
                data = await self._request("GET", url, params=params)
                items = data if isinstance(data, list) else (data.get("Stations") or data.get("Items") or [] if isinstance(data, dict) else [])
                if items:
                    results = []
                    for s in items[:limit]:
                        name = s.get("StationName") or s.get("Name") or s.get("ParkingName") or ""
                        if isinstance(name, dict):
                            name = name.get("Zh_tw", str(name))
                        pos = s.get("StationPosition") or s.get("Position") or s.get("Location") or {}
                        results.append({
                            "name": str(name),
                            "lat": pos.get("PositionLat") or pos.get("Lat"),
                            "lon": pos.get("PositionLon") or pos.get("Lon"),
                            "available": s.get("AvailableChargingPoints") or s.get("Available") or s.get("AvailableQuantity"),
                            "total": s.get("TotalChargingPoints") or s.get("Quantity") or s.get("Total"),
                            "address": s.get("Address") or s.get("StationAddress") or "",
                            "operator": s.get("OperatorName") or s.get("Operator") or "",
                        })
                    return results
            except Exception:
                continue
        return []

    async def get_flight_board(
        self,
        airport: str,
        direction: str = "departure",
        limit: int = 20,
    ) -> list:
        """Live airport departure or arrival board.

        airport: IATA code, e.g. TPE, TSA, KHH, RMQ, TNN
        direction: departure or arrival
        """
        iata = airport.upper().strip()
        # Common Chinese name mapping
        name_map = {
            "桃園": "TPE", "桃園機場": "TPE", "台灣桃園": "TPE",
            "松山": "TSA", "松山機場": "TSA",
            "高雄": "KHH", "高雄小港": "KHH",
            "台中": "RMQ", "臺中": "RMQ", "清泉崗": "RMQ",
            "台南": "TNN", "臺南": "TNN",
            "花蓮": "HUN", "金門": "KNH", "馬公": "MZG", "澎湖": "MZG",
        }
        iata = name_map.get(airport, iata)
        if len(iata) > 3:
            iata = iata[:3].upper()

        dir_path = "Departure" if direction.lower() in ("departure", "departures", "出境", "起飛") else "Arrival"
        url = f"{BASE_URL}/basic/v2/Air/FIDS/Airport/{dir_path}/{iata}"
        params = {"$format": "JSON", "$top": limit}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else (data.get("Flights") or data.get("Items") or [] if isinstance(data, dict) else [])

        results = []
        for f in items[:limit]:
            airline = f.get("AirlineID") or f.get("AirlineCode") or ""
            flight_no = f.get("FlightNumber") or f.get("FlightNo") or ""
            status = f.get("FlightStatus") or f.get("Status") or f.get("Remark") or ""
            scheduled = f.get("ScheduleTime") or f.get("ScheduledTime") or f.get("DepartureTime") or f.get("ArrivalTime") or ""
            actual = f.get("ActualTime") or f.get("ActualDepartureTime") or f.get("ActualArrivalTime") or ""
            terminal = f.get("Terminal") or ""
            gate = f.get("Gate") or f.get("DepartureGate") or f.get("ArrivalGate") or ""
            dest = f.get("DestinationAirportID") or f.get("ArrivalAirportID") or f.get("DepartureAirportID") or ""
            results.append({
                "flight": f"{airline}{flight_no}".strip(),
                "airline": airline,
                "status": status,
                "scheduled": scheduled,
                "actual": actual,
                "terminal": terminal,
                "gate": gate,
                "other_airport": dest,
            })
        return results

    async def get_city_traffic(
        self,
        city: str,
        keyword: Optional[str] = None,
        limit: int = 15,
        only_congested: bool = True,
    ) -> list:
        """Live city road section traffic."""
        from .mappings import normalize_city
        city_code = normalize_city(city)
        url = f"{BASE_URL}/basic/v2/Road/Traffic/Live/City/{city_code}"
        params = {"$format": "JSON", "$top": min(limit * 3, 80)}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []

        if keyword:
            kw = keyword.replace("臺", "台").lower()
            items = [
                it for it in items
                if kw in (it.get("SectionName", {}).get("Zh_tw", "") or "").replace("臺", "台").lower()
            ]

        results = []
        for it in items:
            speed = it.get("TravelSpeed") or it.get("Speed") or it.get("AverageSpeed")
            level = it.get("CongestionLevel") or it.get("CongestionLevelID") or ""
            results.append({
                "name": it.get("SectionName", {}).get("Zh_tw", it.get("SectionName", "")),
                "speed": speed,
                "congestion": level,
                "section_id": it.get("SectionID", ""),
            })

        if only_congested:
            results = [
                r for r in results
                if (isinstance(r["speed"], (int, float)) and r["speed"] < 40)
                or (isinstance(r["congestion"], str) and any(x in str(r["congestion"]).lower() for x in ["壅", "塞", "heavy"]))
            ]

        results.sort(key=lambda r: r["speed"] if isinstance(r["speed"], (int, float)) else 999)
        return results[:limit]

    async def get_ship_schedule(
        self,
        origin: Optional[str] = None,
        destination: Optional[str] = None,
        limit: int = 15,
    ) -> list:
        """Domestic ferry / ship schedules.

        Tries common TDX shipping endpoints.
        """
        candidates = [
            f"{BASE_URL}/basic/v3/Ship/Domestic/Schedule",
            f"{BASE_URL}/basic/v2/Ship/Domestic/Schedule",
            f"{BASE_URL}/basic/v3/Ship/Schedule",
        ]
        items = []
        for url in candidates:
            try:
                data = await self._request("GET", url, params={"$format": "JSON", "$top": limit * 2})
                items = data if isinstance(data, list) else (data.get("Schedules") or data.get("Items") or [] if isinstance(data, dict) else [])
                if items:
                    break
            except Exception:
                continue

        if not items:
            return []

        def _name(obj):
            if isinstance(obj, dict):
                return obj.get("Zh_tw") or obj.get("Name") or str(obj)
            return str(obj) if obj else ""

        results = []
        for s in items:
            o = _name(s.get("OriginPortName") or s.get("DeparturePort") or s.get("FromPort") or "")
            d = _name(s.get("DestinationPortName") or s.get("ArrivalPort") or s.get("ToPort") or "")
            if origin and origin.replace("臺", "台") not in o.replace("臺", "台"):
                continue
            if destination and destination.replace("臺", "台") not in d.replace("臺", "台"):
                continue
            results.append({
                "origin": o,
                "destination": d,
                "departure": s.get("DepartureTime") or s.get("StartTime") or s.get("ScheduleTime") or "",
                "arrival": s.get("ArrivalTime") or s.get("EndTime") or "",
                "ship": s.get("ShipName") or s.get("VesselName") or s.get("RouteName") or "",
                "operator": s.get("OperatorName") or s.get("Operator") or "",
            })
            if len(results) >= limit:
                break
        return results

    async def get_train_fare(
        self,
        mode: str,
        origin: str,
        destination: str,
    ) -> list:
        """Get OD fare for TRA or THSR using Chinese station names."""
        mode = mode.upper()
        origin_id = await self.resolve_station_id(mode, origin)
        dest_id = await self.resolve_station_id(mode, destination)
        if not origin_id or not dest_id:
            return []

        if mode == "THSR":
            url = f"{BASE_URL}/basic/v2/Rail/THSR/ODFare/{origin_id}/to/{dest_id}"
        else:
            url = f"{BASE_URL}/basic/v3/Rail/TRA/ODFare/{origin_id}/to/{dest_id}"

        try:
            data = await self._request("GET", url, params={"$format": "JSON", "$top": 30})
        except Exception:
            return []

        items = data if isinstance(data, list) else (data.get("ODFares") or data.get("Fares") or [] if isinstance(data, dict) else [])
        results = []
        for f in items[:20]:
            price = f.get("Price") or f.get("Fare") or f.get("AdultPrice") or f.get("FullPrice")
            train_type = f.get("TrainTypeName") or f.get("TrainType") or f.get("FareClass") or ""
            if isinstance(train_type, dict):
                train_type = train_type.get("Zh_tw", str(train_type))
            ticket = f.get("TicketType") or f.get("FareType") or "全票"
            results.append({
                "train_type": str(train_type),
                "ticket_type": str(ticket),
                "price": price,
                "distance": f.get("Distance") or f.get("TravelDistance"),
            })
        return results

    async def get_city_events(
        self,
        city: str,
        keyword: Optional[str] = None,
        limit: int = 15,
    ) -> list:
        """Live road events for a city."""
        from .mappings import normalize_city
        city_code = normalize_city(city)
        url = f"{BASE_URL}/basic/v1/Traffic/RoadEvent/LiveEvent/City/{city_code}"
        params = {"$format": "JSON", "$top": min(limit * 2, 80)}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else (data.get("LiveEvents") or data.get("Items") or [] if isinstance(data, dict) else [])

        if keyword:
            kw = keyword.replace("臺", "台").lower()
            items = [it for it in items if kw in str(it).replace("臺", "台").lower()]

        results = []
        for it in items[:limit]:
            title = it.get("EventTitle") or it.get("Title") or it.get("Description") or it.get("EventType") or "道路事件"
            if isinstance(title, dict):
                title = title.get("Zh_tw", str(title))
            location = it.get("Location") or it.get("RoadName") or it.get("SectionName", {}).get("Zh_tw") or ""
            if isinstance(location, dict):
                location = location.get("Zh_tw", str(location))
            results.append({
                "title": str(title)[:120],
                "location": str(location)[:80],
                "start": it.get("StartTime") or it.get("PublishTime") or "",
                "end": it.get("EndTime") or "",
                "impact": it.get("Impact") or it.get("Severity") or "",
            })
        return results


    # ========== Complete expansion methods ==========

    async def get_bus_routes(self, city: str, keyword: Optional[str] = None, limit: int = 20) -> list:
        url = f"{BASE_URL}/basic/v2/Bus/Route/{bus_scope(city)}"
        params = {"$format": "JSON", "$top": limit * 2}
        if keyword:
            params["$filter"] = f"contains(RouteName/Zh_tw,'{_odata_str(keyword)}')"
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        results = []
        for r in items[:limit]:
            name = r.get("RouteName", {}).get("Zh_tw", "")
            start = r.get("DepartureStopNameZh") or r.get("SubRoutes", [{}])[0].get("SubRouteName", {}).get("Zh_tw", "") if r.get("SubRoutes") else ""
            results.append({
                "route": name,
                "start": start or r.get("DepartureStopNameZh", ""),
                "end": r.get("DestinationStopNameZh", ""),
                "operator": r.get("Operators", [{}])[0].get("OperatorName", {}).get("Zh_tw", "") if r.get("Operators") else "",
            })
        return results

    async def get_bus_stops(self, city: str, route_name: str, direction: Optional[int] = None) -> list:
        url = f"{BASE_URL}/basic/v2/Bus/StopOfRoute/{bus_scope(city)}/{_seg(route_name)}"
        params = {"$format": "JSON"}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        results = []
        for item in items:
            dir_ = item.get("Direction")
            if direction is not None and dir_ != direction:
                continue
            stops = item.get("Stops", [])
            for s in stops:
                results.append({
                    "direction": dir_,
                    "stop": s.get("StopName", {}).get("Zh_tw", ""),
                    "seq": s.get("StopSequence"),
                    "lat": s.get("StopPosition", {}).get("PositionLat"),
                    "lon": s.get("StopPosition", {}).get("PositionLon"),
                })
        return results

    async def get_bus_schedule(self, city: str, route_name: str) -> list:
        url = f"{BASE_URL}/basic/v2/Bus/Schedule/{bus_scope(city)}/{_seg(route_name)}"
        params = {"$format": "JSON", "$top": 30}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        results = []
        for sch in items[:10]:
            direction = sch.get("Direction")
            trips = sch.get("Timetables", []) or sch.get("Frequencies", [])
            times = []
            for t in trips[:8]:
                times.append(t.get("StartTime") or t.get("DepartureTime") or str(t.get("Frequency", "")))
            results.append({"direction": direction, "times": times})
        return results

    async def get_bus_realtime(self, city: str, route_name: Optional[str] = None, limit: int = 15) -> list:
        scope = bus_scope(city)
        if route_name:
            url = f"{BASE_URL}/basic/v2/Bus/RealTimeNearStop/{scope}/{_seg(route_name)}"
        else:
            url = f"{BASE_URL}/basic/v2/Bus/RealTimeNearStop/{scope}"
        params = {"$format": "JSON", "$top": limit * 2}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        results = []
        for it in items[:limit]:
            results.append({
                "plate": it.get("PlateNumb", ""),
                "route": it.get("RouteName", {}).get("Zh_tw", ""),
                "direction": it.get("Direction"),
                "stop": it.get("StopName", {}).get("Zh_tw", ""),
                "status": it.get("DutyStatus") or it.get("BusStatus"),
            })
        return results

    async def get_bus_fare(self, city: str, route_name: str) -> list:
        """Route fare records (raw TDX BusRouteFare objects) for a city or intercity route."""
        url = f"{BASE_URL}/basic/v2/Bus/RouteFare/{bus_scope(city)}/{_seg(route_name)}"
        data = await self._request("GET", url, params={"$format": "JSON", "$top": 20})
        return data if isinstance(data, list) else []

    async def get_bus_first_last(self, city: str, route_name: str) -> list:
        """First / last trip times per sub-route and direction."""
        scope = bus_scope(city)
        params: dict = {"$format": "JSON", "$top": 30}
        if scope == "InterCity":
            # InterCity has no per-route path; filter by route name instead.
            url = f"{BASE_URL}/basic/v2/Bus/FirstLastTripInfo/InterCity"
            params["$filter"] = f"RouteName/Zh_tw eq '{_odata_str(route_name)}'"
        else:
            url = f"{BASE_URL}/basic/v2/Bus/FirstLastTripInfo/{scope}/{_seg(route_name)}"
        data = await self._request("GET", url, params=params)
        items = data if isinstance(data, list) else []
        results = []
        for it in items:
            for trip in it.get("FirstLastTrips") or []:
                results.append({
                    "sub_route": _zh(it.get("SubRouteName")) or _zh(it.get("RouteName")),
                    "direction": it.get("Direction"),
                    "service_tag": (trip.get("ServiceDay") or {}).get("ServiceTag", ""),
                    "first": trip.get("FirstTripDepTime", ""),
                    "last": trip.get("LastTripDepTime", ""),
                })
        return results

    async def get_bus_alerts(self, city: str, route_name: Optional[str] = None, limit: int = 10) -> list:
        """Service alerts (detours, suspensions) for city or intercity buses."""
        url = f"{BASE_URL}/basic/v2/Bus/Alert/{bus_scope(city)}"
        data = await self._request("GET", url, params={"$format": "JSON", "$top": 100})
        items = data if isinstance(data, list) else []
        if isinstance(data, dict):  # some versions wrap the list
            items = data.get("Alerts") or []
        results = []
        for it in items:
            routes = [_zh(r.get("RouteName")) for r in ((it.get("Scope") or {}).get("Routes") or [])]
            if route_name and route_name not in routes and route_name not in (it.get("Title") or ""):
                continue
            results.append({
                "title": it.get("Title", ""),
                "description": it.get("Description", ""),
                "status": it.get("Status"),
                "routes": [r for r in routes if r],
                "start": it.get("StartTime", ""),
                "end": it.get("EndTime", ""),
                "url": it.get("AlertURL", ""),
            })
        return results[:limit]

    # ========== Geocoding ==========

    async def _geocode_call(self, kind: str, query: str) -> list:
        url = f"{BASE_URL}/advanced/V3/Map/GeoCode/Coordinate/{kind}/{_seg(query)}"
        try:
            data = await self._request("GET", url, params={"$format": "JSON"})
        except Exception:
            return []
        items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
        results = []
        for it in items:
            point = _parse_point(it.get("Geometry", ""))
            if not point:
                continue
            results.append({
                "name": it.get("Name") or it.get("Markname") or "",
                "address": it.get("Address") or "",
                "lat": point[0],
                "lon": point[1],
                "source": "address" if kind == "Address" else "landmark",
            })
        return results

    async def geocode(self, query: str, limit: int = 3) -> list:
        """Resolve an address or landmark name to coordinates via TDX geocoding.

        Street-address-looking queries try the Address endpoint first, otherwise the
        landmark (Markname) endpoint first. Landmark results are kept only when their
        name contains the query (the first hit is not always the landmark itself) and
        the shortest matching name is ranked first.
        """
        query = (query or "").strip()
        if not query:
            return []
        cache_key = query.replace("台", "臺")
        if cache_key in self._geocode_cache:
            return self._geocode_cache[cache_key][:limit]

        async def by_address() -> list:
            return await self._geocode_call("Address", query)

        async def by_landmark() -> list:
            hits = await self._geocode_call("Markname", query)
            if not hits and cache_key != query:
                hits = await self._geocode_call("Markname", cache_key)  # retry with 臺
            q = cache_key
            hits = [h for h in hits if q in h["name"].replace("台", "臺")]
            return sorted(hits, key=lambda h: len(h["name"]))

        looks_like_address = any(h in query for h in _ADDRESS_HINTS)
        order = (by_address, by_landmark) if looks_like_address else (by_landmark, by_address)
        results: list = []
        for fn in order:
            results = await fn()
            if results:
                break
        if results:
            self._geocode_cache[cache_key] = results
        return results[:limit]

    async def get_afr_schedule(self, origin: Optional[str] = None, destination: Optional[str] = None, limit: int = 10) -> list:
        url = f"{BASE_URL}/basic/v3/Rail/AFR/DailyTimetable"
        params = {"$format": "JSON", "$top": limit * 2}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else (data.get("DailyTimetable") or [] if isinstance(data, dict) else [])
        results = []
        for it in items:
            stops = it.get("StopTimes") or it.get("Stops") or []
            if not stops:
                continue
            first = stops[0].get("StationName", {}).get("Zh_tw", "") if isinstance(stops[0].get("StationName"), dict) else str(stops[0].get("StationName", ""))
            last = stops[-1].get("StationName", {}).get("Zh_tw", "") if isinstance(stops[-1].get("StationName"), dict) else str(stops[-1].get("StationName", ""))
            if origin and origin.replace("臺", "台") not in first.replace("臺", "台"):
                continue
            if destination and destination.replace("臺", "台") not in last.replace("臺", "台"):
                continue
            results.append({
                "train_no": it.get("TrainNo") or it.get("TrainID", ""),
                "origin": first,
                "destination": last,
                "departure": stops[0].get("DepartureTime") or stops[0].get("ArrivalTime", ""),
                "arrival": stops[-1].get("ArrivalTime") or "",
            })
            if len(results) >= limit:
                break
        return results

    async def get_airport_weather(self, airport: str) -> dict:
        url = f"{BASE_URL}/basic/v2/Air/METAR/Airport/{airport.upper()}"
        params = {"$format": "JSON"}
        try:
            data = await self._request("GET", url, params=params)
            return data if isinstance(data, dict) else (data[0] if isinstance(data, list) and data else {})
        except Exception:
            return {}

    async def get_ship_ports(self, limit: int = 30) -> list:
        url = f"{BASE_URL}/basic/v3/Ship/Domestic/Port"
        params = {"$format": "JSON", "$top": limit}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        return [{"name": p.get("PortName", {}).get("Zh_tw", p.get("PortID", "")), "id": p.get("PortID", "")} for p in items[:limit]]

    async def get_ship_live(self, limit: int = 15) -> list:
        candidates = [
            f"{BASE_URL}/basic/v3/Ship/Domestic/LiveBoard",
            f"{BASE_URL}/basic/v3/Ship/LiveBoard",
        ]
        items = []
        for url in candidates:
            try:
                data = await self._request("GET", url, params={"$format": "JSON", "$top": limit})
                items = data if isinstance(data, list) else (data.get("LiveBoards") or [] if isinstance(data, dict) else [])
                if items:
                    break
            except Exception:
                continue
        results = []
        for it in items[:limit]:
            results.append({
                "port": it.get("PortName", {}).get("Zh_tw", "") if isinstance(it.get("PortName"), dict) else str(it.get("PortName", "")),
                "ship": it.get("ShipName") or it.get("VesselName", ""),
                "status": it.get("Status") or it.get("ArrivalStatus") or it.get("DepartureStatus", ""),
                "time": it.get("ScheduledTime") or it.get("ActualTime") or "",
            })
        return results

    async def get_tourist_spots(self, city: Optional[str] = None, keyword: Optional[str] = None, limit: int = 10) -> list:
        if city:
            city_code = normalize_city(city)
            url = f"{BASE_URL}/basic/v2/Tourism/ScenicSpot/{city_code}"
        else:
            url = f"{BASE_URL}/basic/v2/Tourism/ScenicSpot"
        params = {"$format": "JSON", "$top": limit * 2}
        if keyword:
            params["$filter"] = f"contains(ScenicSpotName,'{keyword}')"
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        results = []
        for s in items[:limit]:
            name = s.get("ScenicSpotName") or s.get("Name", "")
            addr = s.get("Address") or ""
            results.append({
                "name": name,
                "address": addr,
                "lat": s.get("Position", {}).get("PositionLat") if isinstance(s.get("Position"), dict) else None,
                "lon": s.get("Position", {}).get("PositionLon") if isinstance(s.get("Position"), dict) else None,
                "description": (s.get("Description") or "")[:150],
            })
        return results

    async def get_taiwan_trip(self, limit: int = 10) -> list:
        url = f"{BASE_URL}/basic/v2/Tourism/Bus/Route/TaiwanTrip"
        params = {"$format": "JSON", "$top": limit}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        return [{
            "route": r.get("RouteName", {}).get("Zh_tw", ""),
            "start": r.get("DepartureStopNameZh", ""),
            "end": r.get("DestinationStopNameZh", ""),
        } for r in items[:limit]]

    async def get_sound_signals(self, city: str, limit: int = 15) -> list:
        city_code = normalize_city(city)
        url = f"{BASE_URL}/basic/v1/Traffic/Road/APS/City/{city_code}"
        params = {"$format": "JSON", "$top": limit}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        results = []
        for it in items[:limit]:
            results.append({
                "location": it.get("Location") or it.get("Address") or it.get("RoadName", ""),
                "lat": it.get("PositionLat") or (it.get("Position", {}) or {}).get("PositionLat"),
                "lon": it.get("PositionLon") or (it.get("Position", {}) or {}).get("PositionLon"),
                "id": it.get("APSId") or it.get("Id", ""),
            })
        return results

    async def get_thsr_seats(self, origin: str, destination: str, train_date: Optional[str] = None) -> list:
        origin_id = await self.resolve_station_id("THSR", origin)
        dest_id = await self.resolve_station_id("THSR", destination)
        if not origin_id or not dest_id:
            return []
        if not train_date:
            from datetime import datetime
            train_date = datetime.now().strftime("%Y-%m-%d")
        url = f"{BASE_URL}/basic/v2/Rail/THSR/AvailableSeatStatus/OD/{origin_id}/to/{dest_id}/{train_date}"
        params = {"$format": "JSON", "$top": 20}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            return []
        items = data if isinstance(data, list) else []
        results = []
        for it in items[:15]:
            results.append({
                "train_no": it.get("TrainNo") or it.get("TrainID", ""),
                "available": it.get("AvailableSeats") or it.get("SeatStatus") or it.get("RemainingSeats"),
                "departure": it.get("DepartureTime") or "",
            })
        return results

    async def get_curbside_parking(self, city: str, limit: int = 10) -> list:
        city_code = normalize_city(city)
        url = f"{BASE_URL}/basic/v1/Parking/Road/OnStreet/ParkingSegment/City/{city_code}"
        params = {"$format": "JSON", "$top": limit}
        try:
            data = await self._request("GET", url, params=params)
        except Exception:
            # fallback
            url = f"{BASE_URL}/basic/v1/Parking/OnStreet/ParkingSegment/City/{city_code}"
            try:
                data = await self._request("GET", url, params=params)
            except Exception:
                return []
        items = data if isinstance(data, list) else []
        results = []
        for it in items[:limit]:
            results.append({
                "name": it.get("ParkingSegmentName") or it.get("Name", ""),
                "spaces": it.get("Spaces") or it.get("TotalSpaces"),
                "fee": it.get("FareDescription") or it.get("Fee", ""),
            })
        return results
