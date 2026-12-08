"""Taiwan TDX Transport MCP Server."""

import os
from datetime import datetime
from typing import Optional

from mcp.server.fastmcp import FastMCP

from .auth import AuthManager
from .client import TdxClient

mcp = FastMCP(
    "Taiwan TDX Transport MCP Server",
    instructions="查詢台灣交通部 TDX 運輸資料：公車到站、YouBike、台鐵/高鐵時刻表。需要設定 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET。",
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


@mcp.tool()
async def get_bus_eta(
    city: str,
    route_name: str,
    stop_keyword: Optional[str] = None,
    direction: Optional[int] = None,
) -> str:
    """查詢指定縣市與公車路線的即時預估到站時間。

    Args:
        city: 縣市名稱（支援「台北市」「臺北市」「Taipei」等）
        route_name: 公車路線名稱，例如 307、藍15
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
    lat: float,
    lon: float,
    radius: int = 500,
    limit: int = 5,
) -> str:
    """根據經緯度查詢附近 YouBike 站點與即時可借/可還數量。

    請先將地標轉換為經緯度後再呼叫此工具。

    Args:
        lat: 緯度，例如 25.0478
        lon: 經度，例如 121.5170
        radius: 搜尋半徑（公尺），預設 500，建議上限 1000
        limit: 回傳站點數量上限，預設 5
    """
    try:
        stations = await tdx.get_nearby_youbike(lat, lon, radius, limit)
        if not stations:
            return f"半徑 {radius} 公尺內查無 YouBike 站點。"

        lines = [f"**附近 YouBike 站點** (半徑 {radius}m)"]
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


def main():
    """Entry point for MCP server (stdio)."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
