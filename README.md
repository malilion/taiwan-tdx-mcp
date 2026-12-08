<div align="center">

<img src="https://raw.githubusercontent.com/malilion/taiwan-tdx-mcp/main/assets/icon.png" alt="tdx-mcp" width="64" />

# Taiwan TDX Transport MCP Server

**Ask about any transport in Taiwan in plain language — let any MCP agent answer "When's the next train?"**

[![CI](https://github.com/malilion/taiwan-tdx-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/malilion/taiwan-tdx-mcp/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/malilion/taiwan-tdx-mcp/blob/main/pyproject.toml)
[![MCP](https://img.shields.io/badge/MCP-stdio%20%7C%20Streamable%20HTTP-purple)](https://modelcontextprotocol.io/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/malilion/taiwan-tdx-mcp/blob/main/LICENSE)

**English** | [繁體中文](https://github.com/malilion/taiwan-tdx-mcp/blob/main/README.zh-TW.md)

</div>

> **Unofficial project.** Not affiliated with or endorsed by the Ministry of Transportation and Communications (MOTC) or TDX.

---

`tdx-mcp` wraps Taiwan's Ministry of Transportation and Communications [TDX (Transport Data eXchange)](https://tdx.transportdata.tw/) platform as **33 MCP tools**, covering city and intercity buses, TRA (Taiwan Railway), THSR (High Speed Rail), metro systems, the Alishan Forest Railway, YouBike, parking, EV chargers, geocoding, freeway / highway / city traffic, flights, ferries, tourism and accessibility data.

Connect it to Claude Desktop, Claude Code, Cursor, VS Code or any other MCP client, then just ask:

> "Are there still seats on a THSR train from Taipei to Zuoying this afternoon? How much is the fare?"
> "I'm near Taipei Main Station — how many YouBikes are at the nearest dock?"
> "Is Freeway 1 congested around Linkou right now? Any accidents?"

Station and city names work in Chinese (e.g. 台北, 左營); many lookups also accept English names or codes. "Nearby" tools take a place name or address directly — no need to look up coordinates first.

## Contents

- [Quick start](#quick-start)
- [Client setup](#client-setup)
- [Tools](#tools)
- [Examples](#examples)
- [Environment variables](#environment-variables)
- [Architecture](#architecture)
- [FAQ](#faq)
- [Development](#development)

## Quick start

### 1. Get TDX API keys

1. Register for a free account at [TDX](https://tdx.transportdata.tw/)
2. Go to Member Center → Data Services → **API Keys** and copy your `Client ID` and `Client Secret`

### 2. Run

The easiest way is [uv](https://docs.astral.sh/uv/)'s `uvx`, which fetches the package straight from GitHub and runs it, with nothing to install or clone:

```bash
TDX_CLIENT_ID=your-id TDX_CLIENT_SECRET=your-secret uvx --from git+https://github.com/malilion/taiwan-tdx-mcp taiwan-tdx-mcp
```

To pin a release, append its tag, e.g. `git+https://github.com/malilion/taiwan-tdx-mcp@v1.1.0`.

If it starts without errors and waits for input, stdio mode is working (press `Ctrl+C` to quit). Now connect it to your agent.

<details>
<summary>Other ways to install</summary>

**pip** (Python 3.10+):

```bash
pip install git+https://github.com/malilion/taiwan-tdx-mcp
tdx-mcp
```

**From source:**

```bash
git clone https://github.com/malilion/taiwan-tdx-mcp.git
cd taiwan-tdx-mcp
uv sync
cp .env.example .env   # fill in TDX_CLIENT_ID and TDX_CLIENT_SECRET
uv run tdx-mcp
```

</details>

## Client setup

### Claude Desktop / Cursor / other stdio clients

Add this to your client's MCP config:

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

| Client | Config file |
| --- | --- |
| Claude Desktop (macOS) | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Claude Desktop (Windows) | `%APPDATA%\Claude\claude_desktop_config.json` |
| Cursor | `~/.cursor/mcp.json` or `.cursor/mcp.json` in your project |

> Running from source? Use `"command": "uv"` with `"args": ["run", "--directory", "/path/to/taiwan-tdx-mcp", "tdx-mcp"]`; if your keys are in that folder's `.env`, you can omit the `env` block.

### Claude Code

```bash
claude mcp add tdx -e TDX_CLIENT_ID=your-id -e TDX_CLIENT_SECRET=your-secret -- uvx --from git+https://github.com/malilion/taiwan-tdx-mcp taiwan-tdx-mcp
```

### Remote deployment (Streamable HTTP, shared by multiple agents)

Start the server in HTTP mode:

```bash
MCP_TRANSPORT=streamable-http MCP_HOST=0.0.0.0 MCP_PORT=8000 uvx --from git+https://github.com/malilion/taiwan-tdx-mcp taiwan-tdx-mcp
```

Point clients at the URL:

```json
{
  "mcpServers": {
    "tdx": { "url": "http://your-server:8000/mcp" }
  }
}
```

> ⚠️ HTTP mode has no built-in authentication. If you expose it publicly, put it behind a reverse proxy (HTTPS + auth) or keep it on a private network, so others can't use up your TDX quota.

## Tools

`?` marks an optional parameter.

### 🚌 Bus

Every bus tool takes a `city`. Pass `公路客運` (intercity / highway buses, e.g. Kuo-Kuang, UBus) instead of a city to query intercity routes.

| Tool | Parameters | Description |
| --- | --- | --- |
| `get_bus_eta` | `city, route_name, stop_keyword?, direction?` | Real-time estimated arrival times |
| `get_bus_routes` | `city, keyword?, limit?` | List bus routes in a city |
| `get_bus_stops` | `city, route_name, direction?` | Stop sequence of a route |
| `get_bus_schedule` | `city, route_name` | Route timetable |
| `get_bus_realtime` | `city, route_name?, limit?` | Live vehicle positions / arrivals |
| `get_bus_fare` | `city, route_name, origin_stop?, destination_stop?` | Route fares (section or origin–destination) |
| `get_bus_first_last` | `city, route_name` | First and last departure times |
| `get_bus_alerts` | `city, route_name?, limit?` | Service alerts: detours, suspensions |
| `get_taiwan_trip` | `limit?` | Taiwan Tourist Shuttle routes |

### 🚆 Rail

| Tool | Parameters | Description |
| --- | --- | --- |
| `query_train_schedule` | `mode, origin, destination, date?, after_time?, limit?` | TRA (`TRA`) / THSR (`THSR`) timetable |
| `get_train_fare` | `mode, origin, destination` | TRA / THSR fares |
| `get_thsr_seats` | `origin, destination, train_date?` | THSR seat availability |
| `get_tra_live_delay` | `station?, train_no?` | TRA live board and delays |
| `get_mrt_live_board` | `system, station?` | Metro live arrivals (`TRTC` Taipei, `KRTC` Kaohsiung, `TYMC` Taoyuan Airport, `TMRT` Taichung) |
| `get_afr_schedule` | `origin?, destination?, limit?` | Alishan Forest Railway timetable |

### 📍 Location, bikes, parking & charging

The `find_nearby_*` tools accept either `place` (a place name or address) or `lat` + `lon`.

| Tool | Parameters | Description |
| --- | --- | --- |
| `geocode_place` | `query, limit?` | Place name / landmark / address → coordinates |
| `find_nearby_youbike` | `place? \| lat?, lon?, radius?, limit?` | Nearby YouBike docks with bikes / empty slots |
| `find_nearby_parking` | `place? \| lat?, lon?, radius?, limit?, city?` | Nearby off-street car parks and free spaces |
| `get_curbside_parking` | `city, limit?` | On-street parking segments in a city |
| `find_nearby_ev_chargers` | `place? \| lat?, lon?, radius?, limit?` | Nearby EV charging stations |

### 🛣️ Traffic & road events

| Tool | Parameters | Description |
| --- | --- | --- |
| `get_freeway_traffic` | `keyword?, limit?, only_congested?` | Live freeway traffic, sorted by congestion |
| `get_freeway_events` | `keyword?, limit?` | Freeway accidents, roadworks, hazards |
| `get_road_traffic` | `network?, keyword?, limit?, only_congested?` | Freeway (`freeway`) or provincial highway (`highway`) traffic |
| `get_road_events` | `network?, keyword?, limit?` | Freeway or highway road events |
| `get_city_traffic` | `city, keyword?, limit?, only_congested?` | City road speeds and congestion |
| `get_city_events` | `city, keyword?, limit?` | City road events |

### ✈️ Air

| Tool | Parameters | Description |
| --- | --- | --- |
| `get_flight_board` | `airport, direction?, limit?` | Live departures (`departure`) / arrivals (`arrival`) board |
| `get_airport_weather` | `airport` | Airport weather (METAR) |

Airports accept codes or Chinese names, e.g. `TPE` / 桃園, `TSA` / 松山, `KHH` / 高雄, `RMQ` / 台中.

### ⛴️ Ferry

| Tool | Parameters | Description |
| --- | --- | --- |
| `get_ship_schedule` | `origin?, destination?, limit?` | Domestic ferry timetable |
| `get_ship_ports` | `limit?` | Domestic port list |
| `get_ship_live` | `limit?` | Live port arrivals / departures |

### 🏞️ Tourism & accessibility

| Tool | Parameters | Description |
| --- | --- | --- |
| `get_tourist_spots` | `city?, keyword?, limit?` | Tourist attractions |
| `get_sound_signals` | `city, limit?` | Accessible pedestrian (audible) signal locations |

## Examples

| You ask | The agent uses |
| --- | --- |
| Stop list for Taipei bus 307, and where are the buses now? | `get_bus_stops`, `get_bus_realtime` |
| THSR trains from Taipei to Zuoying this afternoon, with fares and seats | `query_train_schedule`, `get_train_fare`, `get_thsr_seats` |
| How many YouBikes are near Taipei 101? | `find_nearby_youbike` (with `place`) |
| Fare and last bus for Kuo-Kuang 1610 from Taipei to Kaohsiung | `get_bus_fare`, `get_bus_first_last` |
| How late is TRA train 123 running? | `get_tra_live_delay` |
| What Alishan Forest Railway trains run today? | `get_afr_schedule` |
| Departures and weather at Taoyuan Airport right now | `get_flight_board`, `get_airport_weather` |
| Ferries near Keelung and live port status | `get_ship_schedule`, `get_ship_live` |
| Traffic and accidents on Freeway 1 near Linkou | `get_freeway_traffic`, `get_freeway_events` |
| What to see in Kaohsiung, and is there a Tourist Shuttle? | `get_tourist_spots`, `get_taiwan_trip` |

## Environment variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `TDX_CLIENT_ID` | ✅ | — | TDX API Client ID |
| `TDX_CLIENT_SECRET` | ✅ | — | TDX API Client Secret |
| `MCP_TRANSPORT` | | `stdio` | `stdio` or `streamable-http` |
| `MCP_HOST` | | `0.0.0.0` | Listen address in HTTP mode |
| `MCP_PORT` | | `8000` | Listen port in HTTP mode; endpoint is `/mcp` |
| `TDX_CACHE_DIR` | | `~/.cache/tdx-mcp` | Where static data (stations etc.) is cached |

Set them in `.env`, or pass them through the `env` block of your MCP client config.

## Architecture

```
src/tdx_mcp/
├── server.py    # FastMCP tool definitions and entry point (stdio / Streamable HTTP)
├── client.py    # Async TDX API calls (httpx)
├── auth.py      # OAuth2 client credentials, token caching and auto-refresh
├── cache.py     # Local cache for static data such as stations (30 days, in ~/.cache/tdx-mcp)
└── mappings.py  # City, station and airport name mappings (Chinese / English)
```

- **Automatic auth**: OAuth2 token is cached and refreshed before it expires
- **Name normalization**: handles 台 / 臺, strips suffixes like 站 / 車站, maps Chinese and English city names
- **Resilience**: async httpx requests with automatic back-off on HTTP 429
- **Token-efficient**: always uses `$format=JSON` with `$top` limits and returns compact Markdown summaries
- **Two transports**: local stdio and remote Streamable HTTP

## FAQ

**Q: Queries fail with an authentication error?**
Check that `TDX_CLIENT_ID` / `TDX_CLIENT_SECRET` are correct and provided via the MCP config `env` block or `.env`.

**Q: Getting 429 Too Many Requests?**
TDX rate-limits each key. The server retries with back-off automatically; if it keeps happening, query less often or request a higher quota.

**Q: No arrival estimates for the Taipei Metro?**
Some metro systems only publish estimates when a train is about to arrive. This is a limitation of the data source.

**Q: Should I type 台中 or 臺中?**
Either works — names are normalized automatically.

## Development

```bash
git clone https://github.com/malilion/taiwan-tdx-mcp.git
cd taiwan-tdx-mcp
uv sync
uv run pytest
```

Tests mock every TDX request, so they need no API keys or network. CI runs them on Python 3.10–3.13 for every push and pull request.

**Releasing:** bump `__version__` in `src/tdx_mcp/__init__.py`, commit, then push a matching tag (e.g. `git tag v1.1.0 && git push origin v1.1.0`). The release workflow tests, builds and creates a GitHub release with the sdist and wheel attached. (The package is not on PyPI yet.)

## License

[MIT](https://github.com/malilion/taiwan-tdx-mcp/blob/main/LICENSE) © Malilion

Data source: [TDX Transport Data eXchange](https://tdx.transportdata.tw/), Ministry of Transportation and Communications, Taiwan. Please follow the TDX terms of service.
