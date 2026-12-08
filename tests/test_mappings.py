import pytest

from tdx_mcp.cache import normalize_name
from tdx_mcp.mappings import bus_scope, is_intercity, normalize_city


@pytest.mark.parametrize(
    "name, code",
    [
        ("台北市", "Taipei"),
        ("臺北市", "Taipei"),
        ("台北", "Taipei"),
        ("新北市", "NewTaipei"),
        ("臺東縣", "TaitungCounty"),
        ("嘉義縣", "ChiayiCounty"),
        ("嘉義市", "Chiayi"),
        ("Taipei", "Taipei"),
        (" 高雄市 ", "Kaohsiung"),
    ],
)
def test_normalize_city(name, code):
    assert normalize_city(name) == code


def test_normalize_city_unknown_passes_through():
    assert normalize_city("Atlantis") == "Atlantis"


@pytest.mark.parametrize("name", ["公路客運", "國道客運", "客運", "InterCity", " intercity "])
def test_is_intercity(name):
    assert is_intercity(name)


@pytest.mark.parametrize("name", ["台北市", "", "新竹縣"])
def test_is_not_intercity(name):
    assert not is_intercity(name)


def test_bus_scope():
    assert bus_scope("公路客運") == "InterCity"
    assert bus_scope("臺中市") == "City/Taichung"


@pytest.mark.parametrize(
    "raw, expected",
    [("台北車站", "臺北"), ("板橋站", "板橋"), (" 台 中 ", "臺中"), ("", "")],
)
def test_normalize_station_name(raw, expected):
    assert normalize_name(raw) == expected
