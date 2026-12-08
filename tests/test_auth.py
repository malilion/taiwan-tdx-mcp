import asyncio

import httpx
import pytest

from tdx_mcp.auth import AuthManager


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_missing_credentials(monkeypatch):
    monkeypatch.delenv("TDX_CLIENT_ID", raising=False)
    monkeypatch.delenv("TDX_CLIENT_SECRET", raising=False)
    auth = AuthManager()
    with pytest.raises(RuntimeError, match="TDX_CLIENT_ID"):
        asyncio.run(auth.get_token(_client(lambda r: httpx.Response(200))))


def test_token_is_cached():
    posts = []

    def handler(request):
        posts.append(request)
        return httpx.Response(200, json={"access_token": "abc", "expires_in": 86400})

    async def run():
        auth = AuthManager()
        client = _client(handler)
        return [await auth.get_token(client), await auth.get_token(client)]

    assert asyncio.run(run()) == ["abc", "abc"]
    assert len(posts) == 1


def test_invalid_credentials():
    auth = AuthManager()
    with pytest.raises(RuntimeError, match="憑證無效"):
        asyncio.run(auth.get_token(_client(lambda r: httpx.Response(401))))
