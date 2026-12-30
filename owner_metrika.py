"""Read-only Metrika requests for the authenticated owner."""
import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from integrations.config import optional

GROUPS = {"sources": "lastTrafficSource", "campaigns": "lastDirectClickOrder",
          "sites": "lastDirectPlatform"}
BASE = "https://api-metrika.yandex.net/"


def get(token, path, **params):
    req = Request(BASE + path + "?" + urlencode(params),
                  headers={"Authorization": "OAuth " + token})
    with urlopen(req, timeout=8) as response:
        return json.load(response)


def identifier(value):
    if not re.fullmatch(r"[1-9][0-9]{0,11}", str(value)):
        raise ValueError
    return str(value)


def listing(items):
    return [[identifier(x["id"]), x.get("name") or x.get("site") or str(x["id"])]
            for x in items]


def access_token(folder):
    key = folder / "yandex-metrika-token"
    token = optional("YANDEX_METRIKA_TOKEN")
    if not token and key.is_file() and not key.stat().st_mode & 0o077:
        token = key.read_text().strip()
    return token


def read(data, folder, periods):
    token = access_token(folder)
    if not token:
        return {"error": "Нет токена Метрики. Нужен доступ metrika:read."}
    try:
        if data["action"] == "counters":
            result = get(token, "management/v1/counters", per_page=1000)
            return listing(result["counters"])
        counter = identifier(data["counter"])
        if data["action"] == "goals":
            return listing(get(token, f"management/v1/counter/{counter}/goals")["goals"])
        metrics = ["visits", "users", "bounceRate", "pageDepth", "avgVisitDurationSeconds"]
        if data.get("goal"):
            goal = identifier(data["goal"])
            metrics.extend([f"goal{goal}reaches", f"goal{goal}conversionRate"])
        rows = []
        for start, end in periods:
            result = get(token, "stat/v1/data", ids=counter, date1=start, date2=end,
                         metrics=",".join("ym:s:" + m for m in metrics), accuracy="full",
                         dimensions="ym:s:" + GROUPS[data["group"]], sort="-ym:s:visits",
                         limit=50, include_undefined="true")
            rows.append(dict(dates=f"{start} — {end}", sampled=result.get("sampled", False),
                             totals=result["totals"], items=[
                                 [item["dimensions"][0].get("name") or "Без источника", item["metrics"]]
                                 for item in result["data"]]))
        return rows
    except HTTPError as exc:
        return {"error": {401: "Обновите токен Метрики.", 403: "Нет доступа к Метрике или счётчику.",
                          429: "Лимит запросов. Повторите позже."}.get(exc.code, f"Ошибка Метрики {exc.code}")}
