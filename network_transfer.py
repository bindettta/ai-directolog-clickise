"""Private operator tool for reviewed keyword-based network drafts."""
import json
import os
from pathlib import Path
from integrations.config import secret
from integrations.yandex_direct.client import YandexDirectClient
from integrations.yandex_direct.draft_campaign import ENDPOINT
from integrations.yandex_direct.search_plan import populate, attach_extensions
from projects import Project


def prepare(export, title, text, image):
    cards = export["Структура кампаний"]["Кампании"]
    card, = [c for c in cards if c["Канал"] == "РСЯ"]
    packet, = card["Пакет РСЯ для проверки"]
    if packet["Название"] != "Широкие ключи" or not packet["Условия"]:
        raise ValueError("Нужен отдельный экспорт только с широкими ключами РСЯ.")
    if not all(s.strip() for s in (title, text, image)) or not packet["Ссылка"].startswith("https://"):
        raise ValueError("Проверьте текст, изображение и ссылку.")
    from review import fits
    if not fits(title,text):
        raise ValueError("Проверьте длину заголовка и текста РСЯ.")
    groups = [{"AdGroup": {"Name": packet["Название"], "RegionIds": [packet["Регион"]]},
             "Keywords": packet["Условия"], "TextAds": [{"Title": title, "Text": text,
             "Href": packet["Ссылка"], "AdImageHash": image, "Mobile": "NO"}]}]


    ext = export.get("Расширения для всех вариантов · на проверку",{})
    attach_extensions(groups[0],ext,packet["Ссылка"])
    item=groups[0]["TextAds"][0]
    path=ext.get("Отображаемый путь","").split(" · ")[0]
    if path:
        item["DisplayUrlPath"]=path
    for ad in export.get("Варианты объявлений",[]):
        if (ad["Заголовок"],ad["Текст"])==(title,text) and ad.get("Дополнительный заголовок"):
            item["Title2"]=ad["Дополнительный заголовок"]
            break
    return groups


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


def reviewed_package(project,export,groups,name,campaign):
    state=project.get("current","control")
    if not state or state!=export.get("Контроль передачи") or state["status"]!="Согласовано":
        raise ValueError("Нужно актуальное согласование в проекте")
    version=state["version"]
    network, = [c for c in export["Структура кампаний"]["Кампании"] if c["Канал"]=="РСЯ"]
    if (project.get(version,"reviewed_network")!=network or
        project.get(version,"approved_ext")!=export.get("Расширения для всех вариантов · на проверку") or
        project.get(version,"approved_ads")!=export.get("Варианты объявлений")):
        raise ValueError("Пакет РСЯ изменился после согласования")
    ad=groups[0]["TextAds"][0]
    if not any((ad["Title"],ad["Text"])==(x["Заголовок"],x["Текст"]) for x in project.get(version,"approved_ads")):
        raise ValueError("Выберите утверждённые заголовок и текст из одного варианта")
    return dict(account=project.key[0],project=project.key[1],name=name,campaign=campaign,state=state,groups=groups)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("export", type=Path)
    parser.add_argument("campaign", type=int)
    for field in ("account", "name", "title", "text", "image"):
        parser.add_argument("--" + field, required=True)
    actions=parser.add_mutually_exclusive_group()
    actions.add_argument("--submit", action="store_true")
    actions.add_argument("--approve", action="store_true")
    args = parser.parse_args()
    export = json.loads(args.export.read_text())
    groups = prepare(export, args.title, args.text, args.image)
    print(json.dumps(groups, ensure_ascii=False, indent=2))
    if not args.submit and not args.approve:
        return
    if (args.account == "demo" or args.account != os.getenv("CLICKISE_NETWORK_DRAFT_LOGIN")
            or args.campaign <= 0):
        raise ValueError("Запись отключена.")
    if export.get("Кабинет Директа") != args.account:
        raise ValueError("Кабинет не совпадает с экспортом")
    project = Project(args.account,export["Проект"])
    package=reviewed_package(project,export,groups,args.name,args.campaign)
    state=package["state"]
    key="approved_rsya_"+str(args.campaign)
    if args.approve:
        if input("Для отдельного согласования введите хеш проверенного изображения: ")!=args.image:
            raise ValueError("Отменено")
        project.put("current",key,package)
        print("Пакет согласован. Записи в Директ не было.")
        return
    store = Project(args.account, "network")
    phrase = f"{args.account} {args.campaign} {args.name}"
    if input(f"Для записи введите «{phrase}» полностью: ") != phrase:
        raise ValueError("Отменено.")
    api = YandexDirectClient(secret("YANDEX_DIRECT_OAUTH_TOKEN"), args.account, base_url=ENDPOINT)
    if reviewed_package(project,export,groups,args.name,args.campaign)!=package:
        raise ValueError("Согласование изменилось")
    project.claim(key,package)
    print(transfer(api, args.campaign, args.name, groups, store))
    from moderation import register
    register(project,state["version"],args.campaign,args.name,groups,"Ads_",store,f"network-{args.campaign}")


if __name__ == "__main__":
    main()
