"""City code mapping for Taiwan TDX API."""

CITY_MAP = {
    # Chinese to TDX English code
    "台北市": "Taipei",
    "臺北市": "Taipei",
    "台北": "Taipei",
    "臺北": "Taipei",
    "新北市": "NewTaipei",
    "新北": "NewTaipei",
    "桃園市": "Taoyuan",
    "桃園": "Taoyuan",
    "台中市": "Taichung",
    "臺中市": "Taichung",
    "台中": "Taichung",
    "臺中": "Taichung",
    "台南市": "Tainan",
    "臺南市": "Tainan",
    "台南": "Tainan",
    "臺南": "Tainan",
    "高雄市": "Kaohsiung",
    "高雄": "Kaohsiung",
    "基隆市": "Keelung",
    "基隆": "Keelung",
    "新竹市": "Hsinchu",
    "新竹": "Hsinchu",
    "新竹縣": "HsinchuCounty",
    "苗栗縣": "MiaoliCounty",
    "苗栗": "MiaoliCounty",
    "彰化縣": "ChanghuaCounty",
    "彰化": "ChanghuaCounty",
    "南投縣": "NantouCounty",
    "南投": "NantouCounty",
    "雲林縣": "YunlinCounty",
    "雲林": "YunlinCounty",
    "嘉義市": "Chiayi",
    "嘉義": "Chiayi",
    "嘉義縣": "ChiayiCounty",
    "屏東縣": "PingtungCounty",
    "屏東": "PingtungCounty",
    "宜蘭縣": "YilanCounty",
    "宜蘭": "YilanCounty",
    "花蓮縣": "HualienCounty",
    "花蓮": "HualienCounty",
    "台東縣": "TaitungCounty",
    "臺東縣": "TaitungCounty",
    "台東": "TaitungCounty",
    "臺東": "TaitungCounty",
    "澎湖縣": "PenghuCounty",
    "澎湖": "PenghuCounty",
    "金門縣": "KinmenCounty",
    "金門": "KinmenCounty",
    "連江縣": "LienchiangCounty",
    "連江": "LienchiangCounty",
    # English aliases
    "Taipei": "Taipei",
    "NewTaipei": "NewTaipei",
    "Taoyuan": "Taoyuan",
    "Taichung": "Taichung",
    "Tainan": "Tainan",
    "Kaohsiung": "Kaohsiung",
}


def normalize_city(city: str) -> str:
    """Normalize city name to TDX code. Supports 台/臺 and common aliases."""
    if not city:
        return city
    key = city.strip().replace("臺", "台")
    # Try exact, then without 市/縣
    if key in CITY_MAP:
        return CITY_MAP[key]
    key_no_suffix = key.replace("市", "").replace("縣", "")
    if key_no_suffix in CITY_MAP:
        return CITY_MAP[key_no_suffix]
    # Fallback: return as-is if already English-like
    return city


# Aliases that mean "highway / intercity buses" (公路客運) instead of a city.
INTERCITY_ALIASES = {
    "公路客運", "國道客運", "客運", "公路", "公路總局", "公路局",
    "intercity", "inter-city", "intercitybus",
}


def is_intercity(city: str) -> bool:
    """True if `city` refers to intercity / highway buses rather than a city."""
    if not city:
        return False
    return city.strip().replace(" ", "").lower() in INTERCITY_ALIASES


def bus_scope(city: str) -> str:
    """Path segment for TDX bus APIs: 'InterCity' for 公路客運, else 'City/{code}'."""
    if is_intercity(city):
        return "InterCity"
    return f"City/{normalize_city(city)}"
