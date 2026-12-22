"""Minimal read-only Yandex Direct API v5 client.

The OAuth token is supplied by the runtime. This client intentionally exposes
only read operations during the development stage.
"""
from typing import Optional, Sequence

from integrations.http import ApiError, JsonHttpClient


class YandexDirectClient:
    def __init__(
        self,
        oauth_token: str,
        client_login: str,
        http: Optional[JsonHttpClient] = None,
        base_url: str = "https://api.direct.yandex.com/json/v5",
    ):
        if not oauth_token or not client_login:
            raise ValueError("oauth_token and client_login are required")
        self.http = http or JsonHttpClient()
        self.client_login = client_login
        self.base_url = base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {oauth_token}",
            "Client-Login": client_login,
            "Accept-Language": "ru",
        }

    def get_campaigns(self, fields: Optional[Sequence[str]] = None) -> dict:
        """Return campaigns without changing anything in the account."""
        payload = {
            "method": "get",
            "params": {
                "SelectionCriteria": {},
                "FieldNames": list(fields or (
                    "Id", "Name", "Status", "State", "Type", "DailyBudget",
                )),
            },
        }
        result = self.http.post(f"{self.base_url}/campaigns", self._headers, payload)
        if "error" in result:
            raise ApiError(f"Yandex Direct error: {result['error']}")
        return result
