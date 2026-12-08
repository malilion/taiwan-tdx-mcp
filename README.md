# Taiwan TDX Transport MCP Server (tdx-mcp)

交通部 TDX 運輸資料流通服務平臺的 MCP Server，讓 AI 助理（Claude Desktop、Cursor、自建 Agent）能以自然語言查詢台灣即時交通資訊。

依據 [PRD v1.0](PRD.pdf) 開發（Phase 1 MVP）。

作者：Malilion <malilion.dev@gmail.com>

## 功能（Phase 1 + Phase 2 + Phase 3）

- **get_bus_eta**：查詢指定縣市公車路線的即時預估到站時間（支援中文縣市、站牌關鍵字、方向）
- **find_nearby_youbike**：依經緯度查詢附近 YouBike 站點與即時可借/可還數量
- **query_train_schedule**：以中文站名查詢台鐵（TRA）或高鐵（THSR）時刻表，自動處理「台/臺」字體
- **find_nearby_parking**：依經緯度查詢附近路外停車場剩餘車位
- **get_tra_live_delay**：查詢台鐵即時到離站看板與誤點分鐘數
- **get_mrt_live_board**：查詢台北／高雄／桃園等捷運即時到站看板
- **get_freeway_traffic**：查詢國道（高速公路）即時路況，支援關鍵字篩選與壅塞排序
- **get_freeway_events**：查詢國道即時道路事件公告（事故、施工、災害等）

## 前置需求

1. 至 [TDX 運輸資料流通服務](https://tdx.transportdata.tw/) 註冊會員
2. 在會員中心 → 資料服務 → API 金鑰 取得 **Client ID** 與 **Client Secret**

## 安裝與執行

建議使用 [uv](https://docs.astral.sh/uv/)：

```bash
# 複製專案
git clone https://github.com/malilion/Taiwan-TDX-Transport-MCP-Server.git
cd Taiwan-TDX-Transport-MCP-Server

# 安裝依賴
uv sync

# 設定環境變數
cp .env.example .env
# 編輯 .env 填入 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET
```

### Claude Desktop / Cursor 設定

在 MCP 設定檔加入：

```json
{
  "mcpServers": {
    "tdx": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/Taiwan-TDX-Transport-MCP-Server", "tdx-mcp"],
      "env": {
        "TDX_CLIENT_ID": "your-client-id",
        "TDX_CLIENT_SECRET": "your-client-secret"
      }
    }
  }
}
```

或使用 `python -m` / 直接執行 `src/tdx_mcp/server.py`。

### 遠端部署（Streamable HTTP）

設定環境變數後以 HTTP 模式啟動：

```bash
export MCP_TRANSPORT=streamable-http
uv run tdx-mcp
# 預設監聽 http://127.0.0.1:8000/mcp
```

客戶端可透過 URL 連線（例如 Cursor / Claude 支援 HTTP MCP）。

## 使用範例

- 「台北市 307 公車往台北車站還有幾分鐘？」
- 「緯度 25.0478 經度 121.5170 附近 500 公尺有哪些 YouBike 可借？」
- 「今天下午從台北到左營的高鐵班次」

## 架構

- **AuthManager**：自動 OAuth2 Client Credentials，Token 記憶體快取，過期前 5 分鐘刷新
- **StaticCache**：台鐵/高鐵站名對照表本地快取（30 天）
- **TdxClient**：httpx 非同步請求，429 指數退避重試，Timeout 15 秒
- 縣市代碼自動映射（台北市 / 臺北市 → Taipei）

## 非功能需求

- 低 Token 消耗：使用 `$format=JSON`、`$top`、`$select`（未來可加強）
- 安全性：憑證僅從環境變數載入
- 錯誤處理：清楚文字提示，不暴露 Secret

## 開發里程碑

- [x] Milestone 1：Auth、縣市映射、公車、YouBike
- [x] Milestone 2：雙鐵時刻表 + 本地快取
- [x] Milestone 3（Phase 2）：停車場、台鐵誤點、捷運即時看板
- [x] Phase 3：國道路況（含道路事件） + Streamable HTTP 遠端部署

## License

MIT
