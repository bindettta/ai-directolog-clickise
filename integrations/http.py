"""Small dependency-free JSON HTTP helper."""
import json
from dataclasses import dataclass
from typing import Callable, Mapping
from urllib.request import Request, urlopen


class ApiError(RuntimeError):
    """An API request failed or returned an invalid response."""


@dataclass
class JsonHttpClient:
    opener: Callable = urlopen
    timeout: int = 30

    def post(self, url: str, headers: Mapping[str, str], payload: Mapping) -> dict:
        body = json.dumps(payload).encode("utf-8")
        request = Request(url, data=body, headers={
            "Content-Type": "application/json; charset=utf-8",
            **headers,
        }, method="POST")
        try:
            with self.opener(request, timeout=self.timeout) as response:
                raw = response.read()
        except Exception as exc:  # urllib errors vary by transport
            raise ApiError(f"POST {url} failed: {exc}") from exc
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(f"POST {url} returned invalid JSON") from exc
