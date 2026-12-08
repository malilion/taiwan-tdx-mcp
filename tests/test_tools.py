import asyncio

import tdx_mcp.server as srv


def run(coro):
    return asyncio.run(coro)


def test_all_tools_registered():
    tools = {t.name: t for t in run(srv.mcp.list_tools())}
    assert len(tools) == 33
    for name in ("geocode_place", "get_bus_fare", "get_bus_first_last", "get_bus_alerts"):
        assert name in tools
    youbike = tools["find_nearby_youbike"].inputSchema
    assert {"place", "lat", "lon"} <= set(youbike["properties"])
    assert not youbike.get("required")


# ---------- nearby + geocoding ----------

BIKE_STATION = [{"StationUID": "A", "StationName": {"Zh_tw": "市政府站"}, "StationPosition": {}}]
BIKE_AVAIL = [{"StationUID": "A", "AvailableRentBikes": 3, "AvailableReturnBikes": 7, "ServiceStatus": 1}]


def _mock_bikes(tdx):
    tdx.on("Bike/Station/NearBy", json=BIKE_STATION).on("Bike/Availability/NearBy", json=BIKE_AVAIL)


def test_youbike_by_place(tdx):
    _mock_bikes(tdx)
    tdx.on("/Markname/", json=[{"Name": "台北101", "Address": "", "Geometry": "POINT (121.5645 25.0339)"}])
    out = run(srv.find_nearby_youbike(place="台北101"))
    assert "台北101 附近 YouBike" in out
    assert "可借 3 輛" in out
    bike_call = next(params for path, params in tdx.calls if "Bike/Station" in path)
    assert bike_call["$spatialFilter"] == "nearby(25.0339,121.5645,500)"


def test_youbike_coordinates_take_priority(tdx):
    _mock_bikes(tdx)
    out = run(srv.find_nearby_youbike(place="台北101", lat=25.0, lon=121.5))
    assert "市政府站" in out
    assert not any("GeoCode" in p for p in tdx.paths())


def test_nearby_requires_a_location(tdx):
    out = run(srv.find_nearby_parking())
    assert "請提供 place" in out
    assert tdx.calls == []


def test_nearby_place_not_found(tdx):
    tdx.on("/GeoCode/", json=[])
    out = run(srv.find_nearby_ev_chargers(place="不存在的地方"))
    assert "找不到「不存在的地方」" in out


def test_geocode_place_tool(tdx):
    tdx.on("/Address/", json=[{"Address": "臺北市信義區市府路1號", "Geometry": "POINT (121.5654 25.0375)"}])
    out = run(srv.geocode_place("台北市信義區市府路1號"))
    assert "25.037500, 121.565400" in out


# ---------- intercity buses ----------

INTERCITY_FARE = [{
    "RouteName": "1610", "SubRouteName": "1610", "IsFreeBus": 0,
    "ODFares": [
        {"OriginStop": {"StopName": "臺北轉運站"}, "DestinationStop": {"StopName": "建國站"},
         "Fares": [{"TicketType": 1, "FareClass": 1, "Price": 360}, {"TicketType": 1, "FareClass": 2, "Price": -1}]},
        {"OriginStop": {"StopName": "臺北轉運站"}, "DestinationStop": {"StopName": "九如站"},
         "Fares": [{"FareName": "全票", "Price": 380}]},
    ],
}]


def test_intercity_fare(tdx):
    tdx.on("RouteFare/InterCity/1610", json=INTERCITY_FARE)
    out = run(srv.get_bus_fare("公路客運", "1610"))
    assert "臺北轉運站 → 建國站: 一般票/成人 360 元" in out
    assert "-1" not in out  # "not sold" fares are hidden
    assert "九如站" in out


def test_intercity_fare_filter(tdx):
    tdx.on("RouteFare/InterCity/1610", json=INTERCITY_FARE)
    out = run(srv.get_bus_fare("公路客運", "1610", origin_stop="台北", destination_stop="九如"))
    assert "九如站: 全票 380 元" in out
    assert "建國站" not in out


def test_city_section_fare(tdx):
    tdx.on("RouteFare/City/Taipei/307", json=[{"RouteName": "307", "SectionFares": [{"Fares": [{"TicketType": 1, "FareClass": 1, "Price": 15}]}]}])
    assert "段次計費: 一般票/成人 15 元" in run(srv.get_bus_fare("台北市", "307"))


def test_free_bus(tdx):
    tdx.on("RouteFare/City/", json=[{"RouteName": "F1", "IsFreeBus": 1}])
    assert "免費公車" in run(srv.get_bus_fare("新北市", "F1"))


def test_first_last_intercity_uses_filter(tdx):
    tdx.on("FirstLastTripInfo/InterCity", json=[{
        "RouteName": {"Zh_tw": "1610"}, "SubRouteName": {"Zh_tw": "1610"}, "Direction": 0,
        "FirstLastTrips": [{"ServiceDay": {"ServiceTag": "平日"}, "FirstTripDepTime": "00:10", "LastTripDepTime": "23:50"}],
    }])
    out = run(srv.get_bus_first_last("公路客運", "1610"))
    assert "去程［平日］: 首班 00:10，末班 23:50" in out
    path, params = tdx.calls[0]
    assert path.endswith("/FirstLastTripInfo/InterCity")
    assert params["$filter"] == "RouteName/Zh_tw eq '1610'"


def test_first_last_city_uses_route_path(tdx):
    tdx.on("FirstLastTripInfo/City/Taipei/307", json=[])
    out = run(srv.get_bus_first_last("台北市", "307"))
    assert "查無" in out
    assert "$filter" not in tdx.calls[0][1]


def test_alerts_filtered_by_route(tdx):
    tdx.on("Alert/InterCity", json=[
        {"Title": "1610 改道", "Description": "因施工改道", "Status": 2,
         "Scope": {"Routes": [{"RouteName": {"Zh_tw": "1610"}}]}, "StartTime": "2026-12-01T00:00:00+08:00"},
        {"Title": "其他路線", "Status": 2, "Scope": {"Routes": [{"RouteName": {"Zh_tw": "9999"}}]}},
    ])
    out = run(srv.get_bus_alerts("公路客運", "1610"))
    assert "1610 改道" in out and "因施工改道" in out and "2026-12-01 00:00" in out
    assert "其他路線" not in out


def test_no_alerts(tdx):
    tdx.on("Alert/City/Taipei", json=[])
    assert "目前沒有" in run(srv.get_bus_alerts("台北市"))


def test_eta_intercity_path(tdx):
    tdx.on("EstimatedTimeOfArrival/InterCity/1610", json=[{"Direction": 0, "StopName": {"Zh_tw": "臺北轉運站"}, "EstimateTime": 300}])
    out = run(srv.get_bus_eta("國道客運", "1610"))
    assert "去程 臺北轉運站: 約 5 分鐘" in out


def test_tool_reports_api_errors(tdx):
    tdx.on("RouteFare/", status=500, json={})
    assert run(srv.get_bus_fare("台北市", "307")).startswith("查詢公車票價失敗")
