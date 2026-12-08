"""Shared test fixtures: isolate the cache dir and mock all TDX HTTP traffic."""

import os
import tempfile

# Must be set before tdx_mcp.cache is imported, since it resolves CACHE_DIR at import time.
os.environ["TDX_CACHE_DIR"] = tempfile.mkdtemp(prefix="tdx-mcp-test-")
os.environ.setdefault("TDX_CLIENT_ID", "test-id")
os.environ.setdefault("TDX_CLIENT_SECRET", "test-secret")

from typing import Callable
from urllib.parse import unquote

import httpx
import pytest

import tdx_mcp.server as srv


class MockTdx:
    """Routes requests to a handler and records (path, params) for assertions."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.routes: list[tuple[str, Callable[[httpx.Request], httpx.Response]]] = []

    def on(self, path_fragment: str, json=None, status: int = 200, handler=None):
        """Respond to any request whose decoded path contains `path_fragment`."""
        if handler is None:
            def handler(_req, _json=json, _status=status):
                return httpx.Response(_status, json=_json)
        self.routes.append((path_fragment, handler))
        return self

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        self.calls.append((path, dict(request.url.params)))
        for fragment, handler in self.routes:
            if fragment in path:
                return handler(request)
        return httpx.Response(404, text=f"unmocked path: {path}")

    def paths(self) -> list[str]:
        return [p for p, _ in self.calls]


@pytest.fixture
def tdx(monkeypatch) -> MockTdx:
    """Patch the server's TDX client so no real network calls are made."""
    mock = MockTdx()

    async def fake_token(_client):
        return "test-token"

    monkeypatch.setattr(srv.auth, "get_token", fake_token)
    monkeypatch.setattr(srv.tdx, "client", httpx.AsyncClient(transport=httpx.MockTransport(mock)))
    srv.tdx._geocode_cache.clear()
    return mock
