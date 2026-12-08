"""Taiwan TDX Transport MCP Server."""

import os
from datetime import datetime
from typing import Optional

from mcp.server.fastmcp import FastMCP

from .auth import AuthManager
from .client import TdxClient

mcp = FastMCP(
    "Taiwan TDX Transport MCP Server",
    instructions="查詢台灣交通部 TDX 運輸資料：市區公車與公路客運、YouBike、台鐵/高鐵、停車場、捷運、國道/省道路況與事件、充電樁、航班、船班、觀光。「附近」類工具可直接傳地名或地址（place），不必先換算經緯度。需要設定 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET。支援 stdio 與 Streamable HTTP，可供各品牌 Agent 使用。",
)

auth = AuthManager()
tdx = TdxClient(auth)


def _format_eta(seconds: Optional[int]) -> str:
    if seconds is None:
        return "未知"
    if seconds < 0:
        return "末班車已過"
    if seconds == 0:
        return "進站中"
    minutes = max(1, seconds // 60)
    return f"約 {minutes} 分鐘"


def _status_text(item: dict) -> str:
    est = item.get("EstimateTime")
    if est is not None:
        return _format_eta(est)
    # Fallback codes
    status = item.get("StopStatus")
    mapping = {0: "正常", 1: "尚未發車", 2: "交管不停靠", 3: "末班車已過", 4: "今日未營運"}
    return mapping.get(status, "未知")


async def _resolve_location(
    lat: Optional[float], lon: Optional[float], place: Optional[str]
) -> tuple[Optional[float], Optional[float], str]:
    """Return (lat, lon, label). Uses lat/lon when given, otherwise geocodes `place`.

    On failure lat/lon are None and label holds an error message for the user.
    """
    if lat is not None and lon is not None:
        return lat, lon, f"{lat:.5f}, {lon:.5f}"
    if not place:
        return None, None, "請提供 place（地名或地址），或同時提供 lat 與 lon。"
    hits = await tdx.geocode(place, limit=1)
    if not hits:
        return None, None, f"找不到「{place}」的位置，請改用更完整的地址或地標名稱，或直接提供經緯度。"
    h = hits[0]
    label = h["name"] or h["address"] or place
    return h["lat"], h["lon"], label


@mcp.tool()
async def get_bus_eta(
    city: str,
    route_name: str,
    stop_keyword: Optional[str] = None,
    direction: Optional[int] = None,
) -> str:
    """查詢市區公車或公路客運路線的即時預估到站時間。

    Args:
        city: 縣市名稱（支援「台北市」「臺北市」「Taipei」等）；查國道／公路客運請填「公路客運」
        route_name: 公車路線名稱，例如 307、藍15、1610
        stop_keyword: 站牌關鍵字篩選，例如「台北車站」
        direction: 方向，0=去程、1=返程，未填則雙向
    """
    try:
        items = await tdx.get_bus_eta(city, route_name, stop_keyword, direction)
        if not items:
            return f"查無 {city} {route_name} 的到站資訊。若為跨縣市聯營路線，請嘗試鄰近縣市（例如新北市）。"

        lines = [f"**{city} {route_name} 即時到站**"]
        for item in items:
            dir_text = "去程" if item.get("Direction") == 0 else "返程" if item.get("Direction") == 1 else ""
            stop = item.get("StopName", {}).get("Zh_tw", "未知站")
            plate = item.get("PlateNumb", "")
            status = _status_text(item)
            extra = f" ({plate})" if plate else ""
            lines.append(f"- {dir_text} {stop}{extra}: {status}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢公車到站失敗: {e}"


@mcp.tool()
async def find_nearby_youbike(
    place: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    radius: int = 500,
    limit: int = 5,
) -> str:
    """查詢附近 YouBike 站點與即時可借/可還數量。

    給 place（地名或地址）即可，或直接給 lat/lon。

    Args:
        place: 地名或地址，例如「台北車站」「台北市信義區市府路1號」
        lat: 緯度，例如 25.0478（與 lon 一起提供時優先使用）
        lon: 經度，例如 121.5170
        radius: 搜尋半徑（公尺），預設 500，建議上限 1000
        limit: 回傳站點數量上限，預設 5
    """
    try:
        lat, lon, where = await _resolve_location(lat, lon, place)
        if lat is None:
            return where
        stations = await tdx.get_nearby_youbike(lat, lon, radius, limit)
        if not stations:
            return f"{where} 半徑 {radius} 公尺內查無 YouBike 站點。"

        lines = [f"**{where} 附近 YouBike 站點** (半徑 {radius}m)"]
        for s in stations:
            status = "營運中" if s.get("service_status") == 1 else "暫停或停用"
            detail = s.get("available_rent_detail") or {}
            rent_info = f"{s.get('available_rent', 0)} 輛"
            if detail:
                rent_info += f" (一般 {detail.get('GeneralBikes', 0)} / 電輔 {detail.get('ElectricBikes', 0)})"
            lines.append(
                f"- {s['name']}: 可借 {rent_info}，可還 {s.get('available_return', 0)} 空位，{status}"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"查詢 YouBike 失敗: {e}"


@mcp.tool()
async def query_train_schedule(
    mode: str,
    origin: str,
    destination: str,
    date: Optional[str] = None,
    after_time: Optional[str] = None,
    limit: int = 10,
) -> str:
    """查詢台鐵（TRA）或高鐵（THSR）時刻表。支援中文站名，自動處理「台/臺」。

    Args:
        mode: 運具類型，THSR（高鐵）或 TRA（台鐵）
        origin: 起站中文名稱，例如「台北」「板橋」
        destination: 迄站中文名稱，例如「左營」「台中」
        date: 查詢日期 YYYY-MM-DD，預設今日
        after_time: 僅列出此時間之後發車的班次，格式 HH:MM，預設當前時間
        limit: 回傳班次筆數上限，預設 10
    """
    try:
        mode = mode.upper()
        if mode not in ("THSR", "TRA"):
            return "mode 必須為 THSR 或 TRA。"

        if not date:
            date = datetime.now().strftime("%Y-%m-%d")
        if not after_time:
            after_time = datetime.now().strftime("%H:%M")

        origin_id = await tdx.resolve_station_id(mode, origin)
        dest_id = await tdx.resolve_station_id(mode, destination)
        if not origin_id:
            return f"找不到起站「{origin}」，請確認站名。"
        if not dest_id:
            return f"找不到迄站「{destination}」，請確認站名。"

        trains = await tdx.get_train_schedule(mode, origin_id, dest_id, date, after_time, limit)
        if not trains:
            return f"{date} {after_time} 之後，{origin} → {destination} 查無班次。"

        title = "高鐵" if mode == "THSR" else "台鐵"
        lines = [f"**{title} {origin} → {destination} ({date})**"]
        for t in trains:
            no = t.get("TrainNo", "")
            train_type = t.get("TrainTypeName", {}).get("Zh_tw", "") if isinstance(t.get("TrainTypeName"), dict) else t.get("TrainTypeName", "")
            dep = t.get("OriginStopTime", {}).get("DepartureTime", "")
            arr = t.get("DestinationStopTime", {}).get("ArrivalTime", "")
            lines.append(f"- {no} {train_type}: {dep} 發 → {arr} 到")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢時刻表失敗: {e}"


@mcp.tool()
async def find_nearby_parking(
    place: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    radius: int = 1000,
    limit: int = 5,
    city: Optional[str] = None,
) -> str:
    """查詢附近路外停車場剩餘車位與基本資訊。

    給 place（地名或地址）即可，或直接給 lat/lon。

    Args:
        place: 地名或地址，例如「台中車站」「高雄市前金區中正四路211號」
        lat: 緯度（與 lon 一起提供時優先使用）
        lon: 經度
        radius: 搜尋半徑（公尺），預設 1000
        limit: 回傳數量上限，預設 5
        city: 縣市名稱（選填，用於輔助查詢）
    """
    try:
        lat, lon, where = await _resolve_location(lat, lon, place)
        if lat is None:
            return where
        parks = await tdx.get_nearby_parking(lat, lon, radius, limit, city)
        if not parks:
            return f"{where} 半徑 {radius} 公尺內查無停車場資料。"

        lines = [f"**{where} 附近停車場** (半徑 {radius}m)"]
        for p in parks:
            avail = p.get("available", "未知")
            total = p.get("total", "")
            extra = f" / {total}" if total else ""
            lines.append(f"- {p['name']}: 剩餘 {avail}{extra} 車位")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢停車場失敗: {e}"


@mcp.tool()
async def get_tra_live_delay(
    station: Optional[str] = None,
    train_no: Optional[str] = None,
) -> str:
    """查詢台鐵即時到離站看板與誤點資訊。

    Args:
        station: 車站名稱（如「台北」「板橋」），查該站即時看板
        train_no: 車次號碼，查特定列車即時動態與誤點
    """
    try:
        if not station and not train_no:
            return "請提供 station 或 train_no 其中一個參數。"

        items = await tdx.get_tra_live_delay(station, train_no)
        if not items:
            return "查無即時資料。"

        lines = ["**台鐵即時動態**"]
        for item in items[:15]:
            no = item.get("TrainNo", "")
            delay = item.get("DelayTime", 0)
            delay_text = f"誤點 {delay} 分" if delay and delay > 0 else "準點"
            station_name = item.get("StationName", {}).get("Zh_tw", item.get("StationID", ""))
            lines.append(f"- {no} @ {station_name}: {delay_text}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢台鐵即時失敗: {e}"


@mcp.tool()
async def get_mrt_live_board(
    system: str,
    station: Optional[str] = None,
) -> str:
    """查詢捷運即時到站看板。

    Args:
        system: 捷運系統代碼，例如 TRTC（台北）、KRTC（高雄）、TYMC（桃園機場）、TMRT（台中）
        station: 車站名稱或代碼（選填）
    """
    try:
        items = await tdx.get_mrt_live_board(system, station)
        if not items:
            return f"查無 {system} 即時看板資料。注意：部分系統（如台北捷運）僅在到站時才提供預估時間。"

        lines = [f"**{system} 捷運即時看板**"]
        for item in items[:20]:
            st = item.get("StationName", {}).get("Zh_tw", item.get("StationID", ""))
            est = item.get("EstimateTime")
            est_text = f"{est} 分" if est is not None else "到站中或未知"
            direction = item.get("TripHeadSign", "") or item.get("DestinationStationName", {}).get("Zh_tw", "")
            lines.append(f"- {st} → {direction}: {est_text}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢捷運看板失敗: {e}"


@mcp.tool()
async def get_freeway_traffic(
    keyword: Optional[str] = None,
    limit: int = 15,
    only_congested: bool = True,
) -> str:
    """查詢國道（高速公路）即時路況，依壅塞程度排序。

    Args:
        keyword: 路段關鍵字，例如「國道1號」「林口」「新竹」
        limit: 回傳路段筆數上限，預設 15
        only_congested: 是否只顯示可能壅塞的路段（車速低或壅塞等級），預設 True
    """
    try:
        items = await tdx.get_freeway_traffic(keyword, limit, only_congested)
        if not items:
            return "查無符合條件的國道路況資料。"

        lines = ["**國道即時路況**" + (f" (關鍵字: {keyword})" if keyword else "")]
        for it in items:
            speed_txt = f"{it['speed']} km/h" if it["speed"] is not None else "未知"
            cong = it["congestion"] or ""
            time_txt = f"，旅行時間 {it['travel_time']} 分" if it["travel_time"] else ""
            lines.append(
                f"- {it['name']} ({it['section_id']}): 車速 {speed_txt}{time_txt} {cong}".strip()
            )
        return "\n".join(lines)
    except Exception as e:
        return f"查詢國道路況失敗: {e}"




@mcp.tool()
async def get_freeway_events(
    keyword: Optional[str] = None,
    limit: int = 15,
) -> str:
    """查詢國道（高速公路）即時道路事件公告（事故、施工、災害等）。

    Args:
        keyword: 關鍵字篩選，例如「國道1號」「林口」「事故」
        limit: 回傳事件筆數上限，預設 15
    """
    try:
        items = await tdx.get_freeway_events(keyword, limit)
        if not items:
            return "目前查無國道即時道路事件，或關鍵字無符合結果。"

        lines = ["**國道即時道路事件**" + (f" (關鍵字: {keyword})" if keyword else "")]
        for it in items:
            loc = f" @ {it['location']}" if it["location"] else ""
            time_info = ""
            if it["start"]:
                time_info = f" ({it['start']}"
                if it["end"]:
                    time_info += f" ~ {it['end']}"
                time_info += ")"
            impact = f" [{it['impact']}]" if it["impact"] else ""
            lines.append(f"- {it['title']}{loc}{time_info}{impact}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢國道事件失敗: {e}"



@mcp.tool()
async def get_road_traffic(
    network: str = "freeway",
    keyword: Optional[str] = None,
    limit: int = 15,
    only_congested: bool = True,
) -> str:
    """查詢國道或省道即時路況，依壅塞程度排序。

    Args:
        network: 路網類型，freeway（國道）或 highway（省道），預設 freeway
        keyword: 路段關鍵字，例如「國道1號」「台9線」「林口」
        limit: 回傳路段筆數上限，預設 15
        only_congested: 是否只顯示可能壅塞的路段，預設 True
    """
    try:
        items = await tdx.get_road_traffic(network, keyword, limit, only_congested)
        if not items:
            return f"查無符合條件的 {network} 路況資料。"

        title = "國道" if network.lower() in ("freeway", "國道") else "省道"
        lines = [f"**{title}即時路況**" + (f" (關鍵字: {keyword})" if keyword else "")]
        for it in items:
            speed_txt = f"{it['speed']} km/h" if it["speed"] is not None else "未知"
            cong = it["congestion"] or ""
            time_txt = f"，旅行時間 {it['travel_time']} 分" if it["travel_time"] else ""
            lines.append(
                f"- {it['name']} ({it['section_id']}): 車速 {speed_txt}{time_txt} {cong}".strip()
            )
        return "\n".join(lines)
    except Exception as e:
        return f"查詢路況失敗: {e}"


@mcp.tool()
async def get_road_events(
    network: str = "freeway",
    keyword: Optional[str] = None,
    limit: int = 15,
) -> str:
    """查詢國道或省道即時道路事件（事故、施工、災害等）。

    Args:
        network: 路網類型，freeway（國道）或 highway（省道），預設 freeway
        keyword: 關鍵字篩選，例如「台9線」「事故」「施工」
        limit: 回傳事件筆數上限，預設 15
    """
    try:
        items = await tdx.get_road_events(network, keyword, limit)
        if not items:
            return f"目前查無 {network} 即時道路事件，或關鍵字無符合結果。"

        title = "國道" if network.lower() in ("freeway", "國道") else "省道"
        lines = [f"**{title}即時道路事件**" + (f" (關鍵字: {keyword})" if keyword else "")]
        for it in items:
            loc = f" @ {it['location']}" if it["location"] else ""
            time_info = ""
            if it["start"]:
                time_info = f" ({it['start']}"
                if it["end"]:
                    time_info += f" ~ {it['end']}"
                time_info += ")"
            impact = f" [{it['impact']}]" if it["impact"] else ""
            lines.append(f"- {it['title']}{loc}{time_info}{impact}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢道路事件失敗: {e}"


@mcp.tool()
async def find_nearby_ev_chargers(
    place: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    radius: int = 1000,
    limit: int = 5,
) -> str:
    """查詢附近電動車充電站。TDX 充電樁資料涵蓋範圍依縣市而異。

    給 place（地名或地址）即可，或直接給 lat/lon。

    Args:
        place: 地名或地址，例如「新竹科學園區」
        lat: 緯度，例如 25.0478（與 lon 一起提供時優先使用）
        lon: 經度，例如 121.5170
        radius: 搜尋半徑（公尺），預設 1000
        limit: 回傳站點數量上限，預設 5
    """
    try:
        lat, lon, where = await _resolve_location(lat, lon, place)
        if lat is None:
            return where
        stations = await tdx.get_nearby_ev_chargers(lat, lon, radius, limit)
        if not stations:
            return f"{where} 半徑 {radius} 公尺內查無充電站，或該區域尚未提供 TDX 充電樁資料。"

        lines = [f"**{where} 附近電動車充電站** (半徑 {radius}m)"]
        for s in stations:
            avail = s.get("available")
            total = s.get("total")
            status = ""
            if avail is not None and total is not None:
                status = f"，可用 {avail}/{total}"
            elif avail is not None:
                status = f"，可用 {avail}"
            op = f" ({s['operator']})" if s.get("operator") else ""
            addr = f" - {s['address']}" if s.get("address") else ""
            lines.append(f"- {s['name']}{op}{status}{addr}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢充電站失敗: {e}"



@mcp.tool()
async def get_flight_board(
    airport: str,
    direction: str = "departure",
    limit: int = 15,
) -> str:
    """查詢機場即時航班看板（出境或入境）。

    Args:
        airport: 機場代碼或中文名稱，例如 TPE、桃園、TSA、松山、KHH、高雄、RMQ、台中
        direction: departure（出境/起飛）或 arrival（入境/抵達），預設 departure
        limit: 回傳航班筆數上限，預設 15
    """
    try:
        flights = await tdx.get_flight_board(airport, direction, limit)
        if not flights:
            return f"查無 {airport} {direction} 航班資料，或該機場目前無即時看板。"

        dir_text = "出境" if direction.lower() in ("departure", "departures", "出境", "起飛") else "入境"
        lines = [f"**{airport.upper()} 機場即時{dir_text}看板**"]
        for f in flights:
            status = f" [{f['status']}]" if f["status"] else ""
            time_info = f["scheduled"] or ""
            if f["actual"] and f["actual"] != f["scheduled"]:
                time_info += f" → {f['actual']}"
            gate = f" 閘門 {f['gate']}" if f["gate"] else ""
            term = f" 航廈 {f['terminal']}" if f["terminal"] else ""
            other = f" ↔ {f['other_airport']}" if f["other_airport"] else ""
            lines.append(f"- {f['flight']}{other}: {time_info}{term}{gate}{status}".strip())
        return "\n".join(lines)
    except Exception as e:
        return f"查詢航班看板失敗: {e}"


@mcp.tool()
async def get_city_traffic(
    city: str,
    keyword: Optional[str] = None,
    limit: int = 10,
    only_congested: bool = True,
) -> str:
    """查詢指定縣市的道路即時路況（車速與壅塞）。

    Args:
        city: 縣市名稱，例如「台北市」「臺中市」「高雄市」
        keyword: 路段關鍵字（選填）
        limit: 回傳路段筆數上限，預設 10
        only_congested: 是否只顯示可能壅塞路段，預設 True
    """
    try:
        items = await tdx.get_city_traffic(city, keyword, limit, only_congested)
        if not items:
            return f"查無 {city} 路況資料，或該縣市尚未提供即時路段資訊。"

        lines = [f"**{city} 即時路況**" + (f" (關鍵字: {keyword})" if keyword else "")]
        for it in items:
            speed_txt = f"{it['speed']} km/h" if it["speed"] is not None else "未知"
            cong = it["congestion"] or ""
            lines.append(f"- {it['name']}: 車速 {speed_txt} {cong}".strip())
        return "\n".join(lines)
    except Exception as e:
        return f"查詢縣市路況失敗: {e}"



@mcp.tool()
async def get_ship_schedule(
    origin: Optional[str] = None,
    destination: Optional[str] = None,
    limit: int = 10,
) -> str:
    """查詢國內航運／船班時刻（港口間）。

    Args:
        origin: 起港關鍵字（選填），例如「基隆」「高雄」
        destination: 迄港關鍵字（選填）
        limit: 回傳班次筆數上限，預設 10
    """
    try:
        items = await tdx.get_ship_schedule(origin, destination, limit)
        if not items:
            return "查無符合條件的船班資料，或該航線目前無公開班表。"

        lines = ["**國內船班時刻**"]
        for s in items:
            dep = s["departure"] or "?"
            arr = f" → {s['arrival']}" if s["arrival"] else ""
            ship = f" ({s['ship']})" if s["ship"] else ""
            op = f" [{s['operator']}]" if s["operator"] else ""
            lines.append(f"- {s['origin']} → {s['destination']}: {dep}{arr}{ship}{op}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢船班失敗: {e}"


@mcp.tool()
async def get_train_fare(
    mode: str,
    origin: str,
    destination: str,
) -> str:
    """查詢台鐵或高鐵起迄站票價。

    Args:
        mode: THSR（高鐵）或 TRA（台鐵）
        origin: 起站中文名稱，例如「台北」
        destination: 迄站中文名稱，例如「左營」
    """
    try:
        mode = mode.upper()
        if mode not in ("THSR", "TRA"):
            return "mode 必須為 THSR 或 TRA。"
        fares = await tdx.get_train_fare(mode, origin, destination)
        if not fares:
            return f"查無 {mode} {origin} → {destination} 票價資料。"

        lines = [f"**{mode} {origin} → {destination} 票價**"]
        for f in fares:
            price = f["price"] if f["price"] is not None else "未知"
            dist = f" ({f['distance']} km)" if f.get("distance") else ""
            lines.append(f"- {f['train_type']} / {f['ticket_type']}: {price} 元{dist}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢票價失敗: {e}"


@mcp.tool()
async def get_city_events(
    city: str,
    keyword: Optional[str] = None,
    limit: int = 10,
) -> str:
    """查詢指定縣市即時道路事件（事故、施工、活動等）。

    Args:
        city: 縣市名稱，例如「台北市」「高雄市」
        keyword: 關鍵字篩選（選填）
        limit: 回傳事件筆數上限，預設 10
    """
    try:
        items = await tdx.get_city_events(city, keyword, limit)
        if not items:
            return f"目前查無 {city} 即時道路事件，或該縣市尚未提供事件資料。"

        lines = [f"**{city} 即時道路事件**" + (f" (關鍵字: {keyword})" if keyword else "")]
        for it in items:
            loc = f" @ {it['location']}" if it["location"] else ""
            time_info = f" ({it['start']})" if it["start"] else ""
            impact = f" [{it['impact']}]" if it["impact"] else ""
            lines.append(f"- {it['title']}{loc}{time_info}{impact}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢縣市道路事件失敗: {e}"



@mcp.tool()
async def get_bus_routes(city: str, keyword: Optional[str] = None, limit: int = 15) -> str:
    """列出指定縣市的公車路線，或公路客運路線（可關鍵字篩選）。

    Args:
        city: 縣市名稱，例如「台北市」；查國道／公路客運請填「公路客運」
        keyword: 路線關鍵字（選填），例如「307」「紅」「1610」
        limit: 回傳筆數上限
    """
    try:
        items = await tdx.get_bus_routes(city, keyword, limit)
        if not items:
            return f"查無 {city} 公車路線。"
        lines = [f"**{city} 公車路線**" + (f" (關鍵字: {keyword})" if keyword else "")]
        for r in items:
            lines.append(f"- {r['route']}: {r['start']} → {r['end']}" + (f" [{r['operator']}]" if r['operator'] else ""))
        return "\n".join(lines)
    except Exception as e:
        return f"查詢公車路線失敗: {e}"


@mcp.tool()
async def get_bus_stops(city: str, route_name: str, direction: Optional[int] = None) -> str:
    """查詢公車路線的站牌順序。

    Args:
        city: 縣市名稱；查國道／公路客運請填「公路客運」
        route_name: 路線名稱，例如「307」
        direction: 方向 0 或 1（選填）
    """
    try:
        items = await tdx.get_bus_stops(city, route_name, direction)
        if not items:
            return f"查無 {city} {route_name} 站牌資料。"
        lines = [f"**{city} {route_name} 站牌**"]
        current_dir = None
        for s in items:
            if s["direction"] != current_dir:
                current_dir = s["direction"]
                lines.append(f"\n**方向 {current_dir}**")
            lines.append(f"{s['seq']}. {s['stop']}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢站牌失敗: {e}"


@mcp.tool()
async def get_bus_schedule(city: str, route_name: str) -> str:
    """查詢公車路線班表。

    Args:
        city: 縣市名稱；查國道／公路客運請填「公路客運」
        route_name: 路線名稱
    """
    try:
        items = await tdx.get_bus_schedule(city, route_name)
        if not items:
            return f"查無 {city} {route_name} 班表。"
        lines = [f"**{city} {route_name} 班表**"]
        for sch in items:
            times = ", ".join(str(t) for t in sch["times"][:6]) if sch["times"] else "無"
            lines.append(f"- 方向 {sch['direction']}: {times}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢班表失敗: {e}"


@mcp.tool()
async def get_bus_realtime(city: str, route_name: Optional[str] = None, limit: int = 10) -> str:
    """查詢公車即時車輛位置／到離站。

    Args:
        city: 縣市名稱；查國道／公路客運請填「公路客運」
        route_name: 路線名稱（選填，不填則列出該縣市部分車輛）
        limit: 回傳筆數
    """
    try:
        items = await tdx.get_bus_realtime(city, route_name, limit)
        if not items:
            return "查無即時公車資料。"
        title = f"**{city} 即時公車**" + (f" ({route_name})" if route_name else "")
        lines = [title]
        for it in items:
            lines.append(f"- {it['plate']} {it['route']} 方向{it['direction']} @ {it['stop']}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢即時公車失敗: {e}"


_DIRECTION_TEXT = {0: "去程", 1: "返程", 2: "迴圈", 10: "循環線"}
_FARE_CLASS = {1: "成人", 2: "學生", 3: "孩童", 4: "敬老", 5: "愛心", 6: "愛心孩童", 7: "愛心優待"}
_TICKET_TYPE = {1: "一般票", 2: "來回票", 3: "電子票證", 4: "回數票", 5: "定期票"}


def _fare_text(fares: list, max_items: int = 4) -> str:
    parts = []
    for f in (fares or [])[:max_items]:
        price = f.get("Price")
        if price is None or price < 0:
            continue
        label = f.get("FareName") or "/".join(
            x for x in (_TICKET_TYPE.get(f.get("TicketType"), ""), _FARE_CLASS.get(f.get("FareClass"), "")) if x
        )
        parts.append(f"{label or '票價'} {price} 元")
    return "、".join(parts) or "無票價資料"


def _stop_name(stop: dict) -> str:
    name = (stop or {}).get("StopName", "")
    return name.get("Zh_tw", "") if isinstance(name, dict) else (name or "")


@mcp.tool()
async def geocode_place(query: str, limit: int = 3) -> str:
    """把地名、地標或地址轉成經緯度（TDX 地理編碼）。

    「附近」類工具已可直接傳 place，通常不必先呼叫此工具；需要座標本身時再用。

    Args:
        query: 地名、地標或地址，例如「台北101」「台北市信義區市府路1號」
        limit: 回傳筆數上限，預設 3
    """
    try:
        hits = await tdx.geocode(query, limit)
        if not hits:
            return f"找不到「{query}」的位置，請改用更完整的地址或地標名稱。"
        lines = [f"**「{query}」定位結果**"]
        for h in hits:
            name = h["name"] or h["address"]
            addr = f"（{h['address']}）" if h["address"] and h["address"] != name else ""
            lines.append(f"- {name}{addr}: {h['lat']:.6f}, {h['lon']:.6f}")
        return "\n".join(lines)
    except Exception as e:
        return f"地理編碼失敗: {e}"


@mcp.tool()
async def get_bus_fare(
    city: str,
    route_name: str,
    origin_stop: Optional[str] = None,
    destination_stop: Optional[str] = None,
) -> str:
    """查詢市區公車或公路客運的路線票價。

    Args:
        city: 縣市名稱；查國道／公路客運請填「公路客運」
        route_name: 路線名稱，例如「307」「1610」
        origin_stop: 上車站關鍵字（選填，用於起迄站計費的路線，例如公路客運）
        destination_stop: 下車站關鍵字（選填）
    """
    try:
        items = await tdx.get_bus_fare(city, route_name)
        if not items:
            return f"查無 {city} {route_name} 的票價資料。"

        lines = [f"**{city} {route_name} 票價**"]
        for it in items[:3]:
            sub = it.get("SubRouteName") or ""
            if sub and sub != route_name:
                lines.append(f"\n**{sub}**")
            if it.get("IsFreeBus") == 1:
                lines.append("- 免費公車")
                continue

            for sec in it.get("SectionFares") or []:
                lines.append(f"- 段次計費: {_fare_text(sec.get('Fares'))}")

            pairs = []
            for od in it.get("ODFares") or []:
                o, d = _stop_name(od.get("OriginStop")), _stop_name(od.get("DestinationStop"))
                if origin_stop and origin_stop.replace("臺", "台") not in o.replace("臺", "台"):
                    continue
                if destination_stop and destination_stop.replace("臺", "台") not in d.replace("臺", "台"):
                    continue
                pairs.append(f"- {o} → {d}: {_fare_text(od.get('Fares'))}")
            for st in it.get("StageFares") or []:
                o, d = _stop_name(st.get("OriginStage")), _stop_name(st.get("DestinationStage"))
                pairs.append(f"- {o} → {d}: {_fare_text(st.get('Fares'))}")

            if pairs:
                shown = pairs[:15]
                lines.extend(shown)
                if len(pairs) > len(shown):
                    lines.append(f"…另有 {len(pairs) - len(shown)} 組起迄票價，可用 origin_stop / destination_stop 篩選。")
            elif (origin_stop or destination_stop) and not it.get("SectionFares"):
                lines.append("- 查無符合的起迄站票價")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢公車票價失敗: {e}"


@mcp.tool()
async def get_bus_first_last(city: str, route_name: str) -> str:
    """查詢市區公車或公路客運路線的首末班車時間。

    Args:
        city: 縣市名稱；查國道／公路客運請填「公路客運」
        route_name: 路線名稱，例如「307」「1610」
    """
    try:
        items = await tdx.get_bus_first_last(city, route_name)
        if not items:
            return f"查無 {city} {route_name} 的首末班車資料。"
        lines = [f"**{city} {route_name} 首末班車**"]
        for it in items[:12]:
            d = _DIRECTION_TEXT.get(it["direction"], "")
            tag = f"［{it['service_tag']}］" if it["service_tag"] else ""
            sub = it["sub_route"] if it["sub_route"] and it["sub_route"] != route_name else ""
            head = " ".join(x for x in (sub, d) if x)
            lines.append(f"- {head}{tag}: 首班 {it['first'] or '—'}，末班 {it['last'] or '—'}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢首末班車失敗: {e}"


@mcp.tool()
async def get_bus_alerts(city: str, route_name: Optional[str] = None, limit: int = 10) -> str:
    """查詢市區公車或公路客運的營運通阻（改道、停駛、班次異動等）。

    Args:
        city: 縣市名稱；查國道／公路客運請填「公路客運」
        route_name: 只列出影響此路線的通阻（選填）
        limit: 回傳筆數上限，預設 10
    """
    try:
        items = await tdx.get_bus_alerts(city, route_name, limit)
        target = f"{city} {route_name}" if route_name else city
        if not items:
            return f"{target} 目前沒有公車營運通阻資訊。"
        status_map = {0: "全部停駛", 1: "正常營運", 2: "部分異常"}
        lines = [f"**{target} 公車營運通阻**"]
        for it in items:
            status = status_map.get(it["status"], "")
            routes = f"（{'、'.join(it['routes'][:5])}）" if it["routes"] else ""
            period = " ~ ".join(x[:16].replace("T", " ") for x in (it["start"], it["end"]) if x)
            lines.append(f"- {it['title']}{routes}" + (f" [{status}]" if status else "") + (f" {period}" if period else ""))
            desc = (it["description"] or "").strip().replace("\n", " ")
            if desc and desc != it["title"]:
                lines.append(f"  {desc[:150]}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢公車通阻失敗: {e}"


@mcp.tool()
async def get_afr_schedule(origin: Optional[str] = None, destination: Optional[str] = None, limit: int = 8) -> str:
    """查詢阿里山林業鐵路（AFR）班表。

    Args:
        origin: 起站關鍵字（選填）
        destination: 迄站關鍵字（選填）
        limit: 回傳筆數
    """
    try:
        items = await tdx.get_afr_schedule(origin, destination, limit)
        if not items:
            return "查無阿里山林業鐵路班表。"
        lines = ["**阿里山林業鐵路班表**"]
        for t in items:
            lines.append(f"- {t['train_no']}: {t['origin']} {t['departure']} → {t['destination']} {t['arrival']}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢 AFR 失敗: {e}"


@mcp.tool()
async def get_airport_weather(airport: str) -> str:
    """查詢機場氣象（METAR）。

    Args:
        airport: 機場 IATA 代碼，例如 TPE、TSA、KHH
    """
    try:
        data = await tdx.get_airport_weather(airport)
        if not data:
            return f"查無 {airport} 機場氣象。"
        lines = [f"**{airport.upper()} 機場氣象**"]
        for k in ["Temperature", "WindSpeed", "Visibility", "Weather", "Cloud", "UpdateTime", "ObservationTime"]:
            if k in data and data[k] is not None:
                lines.append(f"- {k}: {data[k]}")
        # fallback dump key fields
        if len(lines) == 1:
            lines.append(str(data)[:300])
        return "\n".join(lines)
    except Exception as e:
        return f"查詢機場氣象失敗: {e}"


@mcp.tool()
async def get_ship_ports(limit: int = 20) -> str:
    """列出國內航運港口。"""
    try:
        items = await tdx.get_ship_ports(limit)
        if not items:
            return "查無港口資料。"
        lines = ["**國內航運港口**"]
        for p in items:
            lines.append(f"- {p['name']} ({p['id']})")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢港口失敗: {e}"


@mcp.tool()
async def get_ship_live(limit: int = 10) -> str:
    """查詢航運即時到離港看板。"""
    try:
        items = await tdx.get_ship_live(limit)
        if not items:
            return "查無即時船班到離港資料。"
        lines = ["**航運即時到離港**"]
        for s in items:
            lines.append(f"- {s['port']}: {s['ship']} {s['status']} {s['time']}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢即時船班失敗: {e}"


@mcp.tool()
async def get_tourist_spots(city: Optional[str] = None, keyword: Optional[str] = None, limit: int = 8) -> str:
    """查詢觀光景點。

    Args:
        city: 縣市（選填）
        keyword: 關鍵字（選填）
        limit: 筆數
    """
    try:
        items = await tdx.get_tourist_spots(city, keyword, limit)
        if not items:
            return "查無觀光景點。"
        title = "**觀光景點**" + (f" ({city})" if city else "") + (f" 關鍵字:{keyword}" if keyword else "")
        lines = [title]
        for s in items:
            lines.append(f"- {s['name']}: {s['address']}")
            if s["description"]:
                lines.append(f"  {s['description'][:80]}...")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢景點失敗: {e}"


@mcp.tool()
async def get_taiwan_trip(limit: int = 10) -> str:
    """列出台灣好行觀光公車路線。"""
    try:
        items = await tdx.get_taiwan_trip(limit)
        if not items:
            return "查無台灣好行路線。"
        lines = ["**台灣好行路線**"]
        for r in items:
            lines.append(f"- {r['route']}: {r['start']} → {r['end']}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢台灣好行失敗: {e}"


@mcp.tool()
async def get_sound_signals(city: str, limit: int = 10) -> str:
    """查詢指定縣市盲人有聲號誌位置（無障礙）。

    Args:
        city: 縣市名稱
        limit: 筆數
    """
    try:
        items = await tdx.get_sound_signals(city, limit)
        if not items:
            return f"查無 {city} 有聲號誌資料（或該縣市尚未提供）。"
        lines = [f"**{city} 有聲號誌**"]
        for it in items:
            coord = f" ({it['lat']},{it['lon']})" if it["lat"] else ""
            lines.append(f"- {it['location']}{coord}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢有聲號誌失敗: {e}"


@mcp.tool()
async def get_thsr_seats(origin: str, destination: str, train_date: Optional[str] = None) -> str:
    """查詢高鐵剩餘座位。

    Args:
        origin: 起站中文名稱
        destination: 迄站中文名稱
        train_date: 日期 YYYY-MM-DD（選填，預設今天）
    """
    try:
        items = await tdx.get_thsr_seats(origin, destination, train_date)
        if not items:
            return f"查無 {origin} → {destination} 高鐵座位資料。"
        lines = [f"**高鐵 {origin} → {destination} 剩餘座位**"]
        for it in items:
            lines.append(f"- 車次 {it['train_no']} {it['departure']}: 剩餘 {it['available']}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢高鐵座位失敗: {e}"


@mcp.tool()
async def get_curbside_parking(city: str, limit: int = 8) -> str:
    """查詢縣市路邊停車路段資訊。

    Args:
        city: 縣市名稱
        limit: 筆數
    """
    try:
        items = await tdx.get_curbside_parking(city, limit)
        if not items:
            return f"查無 {city} 路邊停車資料。"
        lines = [f"**{city} 路邊停車**"]
        for p in items:
            fee = f" ({p['fee']})" if p["fee"] else ""
            spaces = f" {p['spaces']} 格" if p["spaces"] else ""
            lines.append(f"- {p['name']}{spaces}{fee}")
        return "\n".join(lines)
    except Exception as e:
        return f"查詢路邊停車失敗: {e}"


def main():
    """Entry point for MCP server.

    Compatible with any MCP client (Claude Desktop, Cursor, Grok, ChatGPT, etc.):
    - Default: stdio transport (local agents)
    - Set MCP_TRANSPORT=streamable-http for remote / multi-agent use.
      Optional: MCP_HOST (default 0.0.0.0), MCP_PORT (default 8000).
      Endpoint: http://<host>:<port>/mcp
    """
    import os
    transport = os.getenv("MCP_TRANSPORT", "stdio").lower()
    if transport in ("http", "streamable-http"):
        host = os.getenv("MCP_HOST", "0.0.0.0")
        port = int(os.getenv("MCP_PORT", "8000"))
        # FastMCP 1.x uses settings for host/port
        if hasattr(mcp, "settings"):
            mcp.settings.host = host
            mcp.settings.port = port
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

