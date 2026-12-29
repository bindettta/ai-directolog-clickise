"""Explicit empty search draft only. No moderation or activation operations."""
from datetime import date
from integrations.yandex_direct.client import YandexDirectClient

ENDPOINT = "https://api.direct.yandex.com/json/v501"
FIELDS = ["Id", "Name", "Type", "Status", "State", "StartDate"]


def find(api, name):
    result = api.get_campaigns(FIELDS)["result"]
    if result.get("LimitedBy"):
        raise ValueError("Incomplete campaign list")
    return [c for c in result["Campaigns"] if c["Name"].strip().casefold() == name.strip().casefold()]


def create_empty(token, login, name, start, *, confirmation, http=None):
    if not name.startswith("ТЕСТ CLICKISE — ") or confirmation != (login, name, start):
        raise ValueError("Confirm the exact draft and account")
    if date.fromisoformat(start) <= date.today():
        raise ValueError("Future date required")
    api = YandexDirectClient(token, login, http=http, base_url=ENDPOINT)
    matches = find(api, name)
    if matches:
        return {"existing": matches}
    item = {"Name": name, "StartDate": start, "UnifiedCampaign": {"BiddingStrategy": {
        "Search": {"BiddingStrategyType": "HIGHEST_POSITION"},
        "Network": {"BiddingStrategyType": "SERVING_OFF"}}}}
    response = api.http.post(ENDPOINT + "/campaigns", api._headers,
                             {"method": "add", "params": {"Campaigns": [item]}})
    if "error" in response:
        return response["error"]
    result = response["result"]["AddResults"][0]
    if "Id" not in result:
        return result
    return {"created": result, "verified": [c for c in find(api, name) if c["Id"] == result["Id"]]}
