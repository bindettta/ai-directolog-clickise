"""Private operator tool for reviewed keyword-based network drafts."""
import json
import os
from pathlib import Path
from integrations.config import secret
from integrations.yandex_direct.client import YandexDirectClient
from integrations.yandex_direct.draft_campaign import ENDPOINT
from integrations.yandex_direct.search_plan import populate
from projects import Project


def prepare(export, title, text, image):
    cards = export["Структура кампаний"]["Кампании"]
    card, = [c for c in cards if c["Канал"] == "РСЯ"]
    packet, = card["Пакет РСЯ для проверки"]
    if packet["Название"] != "Широкие ключи" or not packet["Условия"]:
        raise ValueError("Нужен отдельный экспорт только с широкими ключами РСЯ.")
    if not all(s.strip() for s in (title, text, image)) or not packet["Ссылка"].startswith("https://"):
        raise ValueError("Проверьте текст, изображение и ссылку.")
    return [{"AdGroup": {"Name": packet["Название"], "RegionIds": [packet["Регион"]]},
             "Keywords": packet["Условия"], "TextAds": [{"Title": title, "Text": text,
             "Href": packet["Ссылка"], "AdImageHash": image, "Mobile": "NO"}]}]


def transfer(api, campaign, name, groups, store):
    def get(service, params):
        response = api.http.post(api.base_url + "/" + service, api._headers,
                                 {"method": "get", "params": params})
        if "error" in response or response["result"].get("LimitedBy"):
            raise ValueError("Не удалось полностью проверить кабинет.")
        return response["result"]

    row, = get("campaigns", {"SelectionCriteria": {"Ids": [campaign]},
                            "FieldNames": ["Id", "Name", "Status", "State"],
                            "UnifiedCampaignFieldNames": ["BiddingStrategy"]})["Campaigns"]
    if (row["Id"], row["Name"], row["Status"], row["State"]) != (campaign, name, "DRAFT", "OFF"):
        raise ValueError("Проверьте номер, название и статус черновика.")
    strategy = row["UnifiedCampaign"]["BiddingStrategy"]
    if (strategy["Search"]["BiddingStrategyType"] != "SERVING_OFF" or
            strategy["Network"]["BiddingStrategyType"] in ("SERVING_OFF", "UNKNOWN", "", None)):
        raise ValueError("Проверьте места показов.")
    if get("adgroups", {"SelectionCriteria": {"CampaignIds": [campaign]},
                        "FieldNames": ["Id"]})["AdGroups"]:
        raise ValueError("Черновик уже содержит группы.")
    version = f"network-{campaign}"
    store.reserve(version)
    def record(service, pos, ids):
        store.put(version, f"{service}_{pos}", ids)
    summary = populate(api, campaign, groups, record)
    store.put(version, "result", summary)
    return summary


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("export", type=Path)
    parser.add_argument("campaign", type=int)
    for field in ("account", "name", "title", "text", "image"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--submit", action="store_true")
    args = parser.parse_args()
    groups = prepare(json.loads(args.export.read_text()), args.title, args.text, args.image)
    print(json.dumps(groups, ensure_ascii=False, indent=2))
    if not args.submit:
        return
    if (args.account == "demo" or args.account != os.getenv("CLICKISE_NETWORK_DRAFT_LOGIN")
            or args.campaign <= 0):
        raise ValueError("Запись отключена.")
    store = Project(args.account, "network")
    phrase = f"{args.account} {args.campaign} {args.name}"
    if input(f"Для записи введите «{phrase}» полностью: ") != phrase:
        raise ValueError("Отменено.")
    api = YandexDirectClient(secret("YANDEX_DIRECT_OAUTH_TOKEN"), args.account, base_url=ENDPOINT)
    print(transfer(api, args.campaign, args.name, groups, store))


if __name__ == "__main__":
    main()
