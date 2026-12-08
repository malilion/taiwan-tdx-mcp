import os
from pathlib import Path

from tdx_mcp import cache
from tdx_mcp.client import _odata_str, _parse_point, _seg, _zh
from tdx_mcp.server import _format_eta


def test_parse_point_returns_lat_lon():
    assert _parse_point("POINT (121.5645 25.0339)") == (25.0339, 121.5645)
    assert _parse_point("point(121 25)") == (25.0, 121.0)


def test_parse_point_invalid():
    assert _parse_point("") is None
    assert _parse_point("LINESTRING (1 2, 3 4)") is None


def test_seg_encodes_path_segment():
    assert _seg("藍15") == "%E8%97%8D15"
    assert "/" not in _seg("a/b")


def test_odata_str_escapes_quotes():
    assert _odata_str("O'Brien") == "O''Brien"


def test_zh():
    assert _zh({"Zh_tw": "台北", "En": "Taipei"}) == "台北"
    assert _zh({"En": "Taipei"}) == "Taipei"
    assert _zh("plain") == "plain"
    assert _zh(None) == ""


def test_format_eta():
    assert _format_eta(None) == "未知"
    assert _format_eta(-1) == "末班車已過"
    assert _format_eta(0) == "進站中"
    assert _format_eta(30) == "約 1 分鐘"
    assert _format_eta(305) == "約 5 分鐘"


def test_cache_dir_uses_env_override():
    assert cache.CACHE_DIR == Path(os.environ["TDX_CACHE_DIR"])


def test_cache_roundtrip():
    cache.save_cache("roundtrip", {"站": [1, 2]})
    assert cache.load_cache("roundtrip") == {"站": [1, 2]}
    assert cache.load_cache("missing") is None


def test_default_cache_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("TDX_CACHE_DIR")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert cache._default_cache_dir() == tmp_path / "tdx-mcp"
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert cache._default_cache_dir() == Path.home() / ".cache" / "tdx-mcp"
