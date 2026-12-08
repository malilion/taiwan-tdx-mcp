# Taiwan TDX Transport MCP Server (tdx-mcp)

![Icon](assets/icon.png)

交通部 TDX 運輸資料流通服務平臺的**完整** MCP Server。  
讓 Claude Desktop、Cursor、Grok、ChatGPT、VS Code 等所有支援 MCP 的 Agent，都能以自然語言查詢台灣全領域交通資訊。

作者：Malilion <malilion.dev@gmail.com>

## 功能總覽（v1.0 完整版）

### 公車
- `get_bus_eta`：即時預估到站時間
- `get_bus_routes`：列出路線（可關鍵字）
- `get_bus_stops`：路線站牌順序
- `get_bus_schedule`：班表
- `get_bus_realtime`：即時車輛位置／到離站

### 軌道（台鐵 / 高鐵 / 捷運 / 阿里山）
- `query_train_schedule`：台鐵／高鐵時刻表
- `get_train_fare`：台鐵／高鐵票價
- `get_tra_live_delay`：台鐵即時誤點看板
- `get_mrt_live_board`：捷運即時到站
- `get_thsr_seats`：高鐵剩餘座位
- `get_afr_schedule`：阿里山林業鐵路班表

### 公共自行車 & 停車 & 充電
- `find_nearby_youbike`：附近 YouBike
- `find_nearby_parking`：附近路外停車場
- `get_curbside_parking`：路邊停車路段
- `find_nearby_ev_chargers`：附近電動車充電站

### 路況與道路事件
- `get_freeway_traffic` / `get_freeway_events`：國道
- `get_road_traffic` / `get_road_events`：國道或省道
- `get_city_traffic` / `get_city_events`：縣市

### 航空
- `get_flight_board`：機場即時出境／入境看板
- `get_airport_weather`：機場氣象（METAR）

### 航運
- `get_ship_schedule`：國內船班時刻
- `get_ship_ports`：港口清單
- `get_ship_live`：即時到離港看板

### 觀光 & 無障礙
- `get_tourist_spots`：觀光景點
- `get_taiwan_trip`：台灣好行路線
- `get_sound_signals`：盲人有聲號誌位置

## 前置需求

1. 至 [TDX](https://tdx.transportdata.tw/) 註冊會員
2. 會員中心 → 資料服務 → API 金鑰 取得 Client ID / Client Secret

## 安裝

```bash
git clone https://github.com/malilion/Taiwan-TDX-Transport-MCP-Server.git
cd Taiwan-TDX-Transport-MCP-Server
uv sync
cp .env.example .env
# 填入 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET
```

## 各品牌 Agent 連線

### 本地（stdio）— Claude Desktop / Cursor 等

```json
{
  "mcpServers": {
    "tdx": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/Taiwan-TDX-Transport-MCP-Server", "tdx-mcp"],
      "env": {
        "TDX_CLIENT_ID": "your-id",
        "TDX_CLIENT_SECRET": "your-secret"
      }
    }
  }
}
```

### 遠端（Streamable HTTP）— 多 Agent 共用

```bash
export MCP_TRANSPORT=streamable-http
export MCP_HOST=0.0.0.0
export MCP_PORT=8000
uv run tdx-mcp
# 端點：http://<host>:8000/mcp
```

```json
{
  "mcpServers": {
    "tdx": { "url": "http://your-server:8000/mcp" }
  }
}
```

## 使用範例

- 「台北市 307 公車站牌順序與即時車輛位置」
- 「今天下午台北到左營高鐵班次、票價與剩餘座位」
- 「阿里山林業鐵路今天有哪些班次」
- 「桃園機場現在出境航班與機場氣象」
- 「基隆港附近船班與即時到離港」
- 「高雄有哪些觀光景點與台灣好行路線」
- 「國道 1 號林口段路況與道路事件」
- 「附近有聲號誌位置」

## 架構特點

- 自動 OAuth2 Token 快取與刷新
- 站名／縣市正規化（台／臺、中英對照）
- httpx 非同步 + 429 退避重試
- 低 Token 消耗（`$format=JSON` + `$top`）
- 同時支援 stdio 與 Streamable HTTP

## 開發里程碑

- [x] Phase 1–3（PRD）
- [x] 路況、事件、充電、航班、縣市、船班、票價
- [x] **v1.0 完整版**：公車全功能、AFR、機場氣象、航運港口／即時、觀光、有聲號誌、高鐵座位、路邊停車

## License

MIT
