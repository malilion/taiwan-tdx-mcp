<div align="center">

<img src="assets/icon.png" alt="tdx-mcp" width="64" />

# Taiwan TDX Transport MCP Server

**用自然語言查詢台灣所有交通資料，讓任何 MCP Agent 都能回答「下一班車什麼時候到？」**

[![CI](https://github.com/malilion/taiwan-tdx-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/malilion/taiwan-tdx-mcp/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/malilion/taiwan-tdx-mcp/blob/main/pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-stdio%20%7C%20Streamable%20HTTP-purple)](https://modelcontextprotocol.io/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[English](README.en.md) | **繁體中文**

</div>

> **非官方專案。** 本專案與交通部及 TDX 運輸資料流通服務平臺無任何隸屬或背書關係。

---

`tdx-mcp` 把交通部 [TDX 運輸資料流通服務平臺](https://tdx.transportdata.tw/) 包裝成 **33 個 MCP 工具**，涵蓋市區公車與公路客運、台鐵、高鐵、捷運、阿里山林鐵、YouBike、停車、充電樁、地理編碼、國道／省道／縣市路況、航班、船班、觀光與無障礙資訊。

接上 Claude Desktop、Claude Code、Cursor、VS Code 等支援 MCP 的客戶端後，直接問就好：

> 「今天下午台北到左營的高鐵還有位子嗎？票價多少？」
> 「我在台北車站附近，最近的 YouBike 還有幾台車？」
> 「國道 1 號林口段現在塞不塞？有沒有事故？」

「附近」類工具可以直接輸入地名或地址，不必先換算經緯度。

## 目錄

- [快速開始](#快速開始)
- [連線設定](#連線設定)
- [工具一覽](#工具一覽)
- [使用範例](#使用範例)
- [環境變數](#環境變數)
- [架構](#架構)
- [常見問題](#常見問題)
- [開發](#開發)

## 快速開始

### 1. 取得 TDX 金鑰

1. 至 [TDX](https://tdx.transportdata.tw/) 註冊會員（免費）
2. 會員中心 → 資料服務 → **API 金鑰**，取得 `Client ID` 與 `Client Secret`

### 2. 執行

最簡單的方式是用 [uv](https://docs.astral.sh/uv/) 的 `uvx`，它會直接從 GitHub 取得程式並執行，不用安裝也不用 clone：

```bash
TDX_CLIENT_ID=你的ID TDX_CLIENT_SECRET=你的Secret uvx --from git+https://github.com/malilion/taiwan-tdx-mcp taiwan-tdx-mcp
```

要固定版本，可以在網址後加上 tag，例如 `git+https://github.com/malilion/taiwan-tdx-mcp@v1.1.0`。

沒有錯誤訊息、程式停在等待輸入，就代表 stdio 模式已正常啟動（按 `Ctrl+C` 結束）。接著把它接到你的 Agent。

<details>
<summary>其他安裝方式</summary>

**pip**（Python 3.10+）：

```bash
pip install git+https://github.com/malilion/taiwan-tdx-mcp
tdx-mcp
```

**從原始碼：**

```bash
git clone https://github.com/malilion/taiwan-tdx-mcp.git
cd taiwan-tdx-mcp
uv sync
cp .env.example .env   # 填入 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET
uv run tdx-mcp
```

</details>

## 連線設定

### Claude Desktop / Cursor / 其他 stdio 客戶端

在客戶端的 MCP 設定檔加入：

```json
{
  "mcpServers": {
    "tdx": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/malilion/taiwan-tdx-mcp", "taiwan-tdx-mcp"],
      "env": {
        "TDX_CLIENT_ID": "your-client-id",
        "TDX_CLIENT_SECRET": "your-client-secret"
      }
    }
  }
}
```

| 客戶端 | 設定檔位置 |
| --- | --- |
| Claude Desktop (macOS) | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Claude Desktop (Windows) | `%APPDATA%\Claude\claude_desktop_config.json` |
| Cursor | `~/.cursor/mcp.json` 或專案內 `.cursor/mcp.json` |

> 從原始碼執行時，改用 `"command": "uv"`、`"args": ["run", "--directory", "/path/to/taiwan-tdx-mcp", "tdx-mcp"]`；若金鑰已寫在該資料夾的 `.env`，`env` 區塊可省略。

### Claude Code

```bash
claude mcp add tdx -e TDX_CLIENT_ID=你的ID -e TDX_CLIENT_SECRET=你的Secret -- uvx --from git+https://github.com/malilion/taiwan-tdx-mcp taiwan-tdx-mcp
```

### 遠端部署（Streamable HTTP，多 Agent 共用）

在伺服器上以 HTTP 模式啟動：

```bash
MCP_TRANSPORT=streamable-http MCP_HOST=0.0.0.0 MCP_PORT=8000 uvx --from git+https://github.com/malilion/taiwan-tdx-mcp taiwan-tdx-mcp
```

客戶端改用 URL 連線：

```json
{
  "mcpServers": {
    "tdx": { "url": "http://your-server:8000/mcp" }
  }
}
```

> ⚠️ HTTP 模式本身沒有驗證機制。對外公開時請放在反向代理（HTTPS + 驗證）或內網之後，以免他人消耗你的 TDX 配額。

## 工具一覽

`?` 表示選填參數。

### 🚌 公車

所有公車工具都有 `city` 參數。查國道／公路客運（如國光、統聯）時，`city` 填 `公路客運` 即可。

| 工具 | 參數 | 說明 |
| --- | --- | --- |
| `get_bus_eta` | `city, route_name, stop_keyword?, direction?` | 即時預估到站時間 |
| `get_bus_routes` | `city, keyword?, limit?` | 列出縣市公車路線 |
| `get_bus_stops` | `city, route_name, direction?` | 路線站牌順序 |
| `get_bus_schedule` | `city, route_name` | 路線班表 |
| `get_bus_realtime` | `city, route_name?, limit?` | 即時車輛位置／到離站 |
| `get_bus_fare` | `city, route_name, origin_stop?, destination_stop?` | 路線票價（段次或起迄站計費） |
| `get_bus_first_last` | `city, route_name` | 首末班車時間 |
| `get_bus_alerts` | `city, route_name?, limit?` | 營運通阻：改道、停駛、班次異動 |
| `get_taiwan_trip` | `limit?` | 台灣好行觀光公車路線 |

### 🚆 軌道

| 工具 | 參數 | 說明 |
| --- | --- | --- |
| `query_train_schedule` | `mode, origin, destination, date?, after_time?, limit?` | 台鐵（`TRA`）／高鐵（`THSR`）時刻表 |
| `get_train_fare` | `mode, origin, destination` | 台鐵／高鐵票價 |
| `get_thsr_seats` | `origin, destination, train_date?` | 高鐵剩餘座位 |
| `get_tra_live_delay` | `station?, train_no?` | 台鐵即時到離站與誤點 |
| `get_mrt_live_board` | `system, station?` | 捷運即時到站（`TRTC` 台北、`KRTC` 高雄、`TYMC` 桃園機場、`TMRT` 台中） |
| `get_afr_schedule` | `origin?, destination?, limit?` | 阿里山林業鐵路班表 |

### 📍 定位・自行車・停車・充電

`find_nearby_*` 工具可以傳 `place`（地名或地址），或傳 `lat` + `lon`。

| 工具 | 參數 | 說明 |
| --- | --- | --- |
| `geocode_place` | `query, limit?` | 地名／地標／地址轉經緯度 |
| `find_nearby_youbike` | `place? \| lat?, lon?, radius?, limit?` | 附近 YouBike 站與可借／可還數 |
| `find_nearby_parking` | `place? \| lat?, lon?, radius?, limit?, city?` | 附近路外停車場剩餘車位 |
| `get_curbside_parking` | `city, limit?` | 縣市路邊停車路段 |
| `find_nearby_ev_chargers` | `place? \| lat?, lon?, radius?, limit?` | 附近電動車充電站 |

### 🛣️ 路況與道路事件

| 工具 | 參數 | 說明 |
| --- | --- | --- |
| `get_freeway_traffic` | `keyword?, limit?, only_congested?` | 國道即時路況（依壅塞排序） |
| `get_freeway_events` | `keyword?, limit?` | 國道事故、施工、災害 |
| `get_road_traffic` | `network?, keyword?, limit?, only_congested?` | 國道（`freeway`）或省道（`highway`）路況 |
| `get_road_events` | `network?, keyword?, limit?` | 國道或省道道路事件 |
| `get_city_traffic` | `city, keyword?, limit?, only_congested?` | 縣市道路車速與壅塞 |
| `get_city_events` | `city, keyword?, limit?` | 縣市道路事件 |

### ✈️ 航空

| 工具 | 參數 | 說明 |
| --- | --- | --- |
| `get_flight_board` | `airport, direction?, limit?` | 機場即時出境（`departure`）／入境（`arrival`）看板 |
| `get_airport_weather` | `airport` | 機場氣象（METAR） |

機場可用代碼或中文名稱，例如 `TPE`／桃園、`TSA`／松山、`KHH`／高雄、`RMQ`／台中。

### ⛴️ 航運

| 工具 | 參數 | 說明 |
| --- | --- | --- |
| `get_ship_schedule` | `origin?, destination?, limit?` | 國內船班時刻 |
| `get_ship_ports` | `limit?` | 國內港口清單 |
| `get_ship_live` | `limit?` | 即時到離港看板 |

### 🏞️ 觀光・無障礙

| 工具 | 參數 | 說明 |
| --- | --- | --- |
| `get_tourist_spots` | `city?, keyword?, limit?` | 觀光景點 |
| `get_sound_signals` | `city, limit?` | 盲人有聲號誌位置 |

## 使用範例

| 你問 | Agent 會用到 |
| --- | --- |
| 台北市 307 公車的站牌順序和現在車子在哪？ | `get_bus_stops`, `get_bus_realtime` |
| 今天下午台北到左營的高鐵班次、票價和剩餘座位 | `query_train_schedule`, `get_train_fare`, `get_thsr_seats` |
| 台北 101 附近還有幾台 YouBike？ | `find_nearby_youbike`（用 `place`） |
| 國光 1610 台北到高雄多少錢？末班車幾點？ | `get_bus_fare`, `get_bus_first_last` |
| 台鐵 123 次現在誤點多久？ | `get_tra_live_delay` |
| 阿里山林鐵今天有哪些班次？ | `get_afr_schedule` |
| 桃園機場現在的出境航班和天氣 | `get_flight_board`, `get_airport_weather` |
| 基隆港附近的船班與即時到離港 | `get_ship_schedule`, `get_ship_live` |
| 國道 1 號林口段路況與事故 | `get_freeway_traffic`, `get_freeway_events` |
| 高雄有哪些景點？可以搭台灣好行嗎？ | `get_tourist_spots`, `get_taiwan_trip` |

## 環境變數

| 變數 | 必填 | 預設 | 說明 |
| --- | --- | --- | --- |
| `TDX_CLIENT_ID` | ✅ | — | TDX API Client ID |
| `TDX_CLIENT_SECRET` | ✅ | — | TDX API Client Secret |
| `MCP_TRANSPORT` | | `stdio` | `stdio` 或 `streamable-http` |
| `MCP_HOST` | | `0.0.0.0` | HTTP 模式監聽位址 |
| `MCP_PORT` | | `8000` | HTTP 模式監聽埠，端點為 `/mcp` |
| `TDX_CACHE_DIR` | | `~/.cache/tdx-mcp` | 站點等靜態資料的快取位置 |

可寫在 `.env`，或由 MCP 客戶端設定的 `env` 傳入。

## 架構

```
src/tdx_mcp/
├── server.py    # FastMCP 工具定義與進入點（stdio / Streamable HTTP）
├── client.py    # TDX API 非同步呼叫（httpx）
├── auth.py      # OAuth2 Client Credentials，Token 快取與自動刷新
├── cache.py     # 站點等靜態資料的本地快取（30 天，存於 ~/.cache/tdx-mcp）
└── mappings.py  # 縣市、站名、機場等中英文對照
```

- **自動認證**：OAuth2 Token 快取，過期前自動刷新
- **名稱正規化**：自動處理「台／臺」、去除「站」「車站」等字尾、中英文縣市對照
- **穩定性**：httpx 非同步請求，遇到 429 自動退避重試
- **省 Token**：固定 `$format=JSON` 並以 `$top` 限制筆數，回傳精簡的 Markdown 摘要
- **雙傳輸**：本地 stdio 與遠端 Streamable HTTP

## 常見問題

**Q：查詢回傳認證失敗？**
確認 `TDX_CLIENT_ID`／`TDX_CLIENT_SECRET` 正確，且已在 MCP 設定的 `env` 或 `.env` 中提供。

**Q：出現 429 Too Many Requests？**
TDX 對每個金鑰有呼叫頻率限制。伺服器會自動退避重試，若持續發生請降低查詢頻率或申請更高配額。

**Q：台北捷運查不到預估時間？**
部分捷運系統只在列車即將到站時才提供預估時間，屬於資料來源限制。

**Q：站名打「台中」還是「臺中」？**
都可以，會自動正規化。

## 開發

```bash
git clone https://github.com/malilion/taiwan-tdx-mcp.git
cd taiwan-tdx-mcp
uv sync
uv run pytest
```

測試會模擬所有 TDX 請求，不需要金鑰也不需要網路。每次 push 和 pull request，CI 都會在 Python 3.10–3.13 上跑測試。

**發佈新版：** 修改 `src/tdx_mcp/__init__.py` 的 `__version__` 並 commit，再推送對應的 tag（例如 `git tag v1.1.0 && git push origin v1.1.0`）。發佈流程會自動測試、建置，並建立附上套件檔的 GitHub Release。（目前尚未上架 PyPI。）

## 授權

[MIT](LICENSE) © Malilion

資料來源：交通部 [TDX 運輸資料流通服務平臺](https://tdx.transportdata.tw/)。使用時請遵守 TDX 的服務條款。
