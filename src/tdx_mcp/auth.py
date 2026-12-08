"""OAuth2 AuthManager for TDX API."""

import os
import time
from typing import Optional

import httpx
from dotenv import load_dotenv

load_dotenv()

TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"


class AuthManager:
    def __init__(self):
        self.client_id = os.getenv("TDX_CLIENT_ID")
        self.client_secret = os.getenv("TDX_CLIENT_SECRET")
        self._token: Optional[str] = None
        self._expires_at: float = 0

    async def get_token(self, client: httpx.AsyncClient) -> str:
        """Get valid access token, refreshing if needed (5 min before expiry)."""
        if not self.client_id or not self.client_secret:
            raise RuntimeError(
                "未設定 TDX_CLIENT_ID 或 TDX_CLIENT_SECRET。\n"
                "請至 https://tdx.transportdata.tw/ 註冊並取得 API 金鑰，"
                "然後設定環境變數或 .env 檔案。"
            )

        now = time.time()
        if self._token and now < self._expires_at - 300:
            return self._token

        data = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }
        try:
            resp = await client.post(TOKEN_URL, data=data, timeout=15.0)
            resp.raise_for_status()
            body = resp.json()
            self._token = body["access_token"]
            expires_in = int(body.get("expires_in", 3600))
            self._expires_at = now + expires_in
            return self._token
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                raise RuntimeError("TDX 憑證無效，請檢查 TDX_CLIENT_ID 與 TDX_CLIENT_SECRET。") from e
            raise RuntimeError(f"取得 Access Token 失敗: {e}") from e
        except Exception as e:
            raise RuntimeError(f"認證失敗: {e}") from e
