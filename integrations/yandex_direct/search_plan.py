"""Offline search transfer rehearsal. No credentials or network transport."""
import re
import negative_checks as checks
from urllib.parse import urlsplit, parse_qsl


def prepare(card, website, region, exclusions):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", region):
        raise ValueError("Укажите ID региона и сверьте его с географией показа.")
    url = urlsplit(website)
    if any(k.lower().startswith("utm_") for k, _ in parse_qsl(url.query, keep_blank_values=True)):
        raise ValueError("Согласуйте существующие UTM-метки посадочной страницы.")
    groups = []
    seen = set()
    negatives = list(dict.fromkeys(t.strip() for t in exclusions.splitlines() if t.strip()))
    rules = checks.masks(negatives)
    if len(rules) != len(negatives):
        raise ValueError("Проверьте минус-фразы без слов.")
    for group in card["Группы"]:
        terms = group["Фразы"]
        if not terms or not group["Варианты"]:
            raise ValueError("Заполните фразы и объявления во всех группах.")
        for term in terms:
            key = " ".join(term.casefold().split())
            if not key or key in seen:
                raise ValueError("Проверьте пустые или повторяющиеся фразы.")
            hits = checks.intersections(term, rules)
            if hits:
                raise ValueError(f"Фраза «{term}» пересекается с минус-фразой «{hits[0]}». Сверьте слова и операторы.")
            seen.add(key)
        info = {"Name": group["Название"], "RegionIds": [int(region)]}
        if negatives:
            info["NegativeKeywords"] = {"Items": negatives}
        href = url._replace(query="&".join(filter(None, (url.query, group["Параметры URL"])))).geturl()
        ads = [{"Title": ad["Заголовок"], "Text": ad["Текст"], "Href": href,
                "Mobile": "NO"} for ad in group["Варианты"]]
        for ad, item in zip(ads, group["Варианты"]):
            if item.get("Дополнительный заголовок"):
                ad["Title2"] = item["Дополнительный заголовок"]
            if group.get("Путь"):
                ad["DisplayUrlPath"] = group["Путь"]
        packet = {"AdGroup": info, "Keywords": list(terms), "TextAds": ads}
        attach_extensions(packet,group,website)
        candidate = group.get("Выбранное объявление ИИ на проверку")
        if candidate:
            packet["Кандидат на согласование вне пробной отправки"] = {
                "Title": candidate["Заголовок"], "Text": candidate["Текст"],
                "Href": href, "Mobile": "NO"}
        groups.append(packet)
    if not groups:
        raise ValueError("Добавьте группы Поиска.")
    return groups


def attach_extensions(packet,group,website):
    links = [{"Title":x["Заголовок"],"Href":x["URL"],**({"Description":x["Описание"]} if x.get("Описание") else {})}
             for x in group.get("Быстрые ссылки",[]) if x.get("URL") and urlsplit(x["URL"]).hostname==urlsplit(website).hostname]
    calls = [x.rsplit(" · ",1)[0] for x in group.get("Уточнения",[])]
    if links:
        packet["SitelinksSets"] = [{"Sitelinks":links}]
    if calls:
        packet["AdExtensions"] = [{"Callout":{"CalloutText":v}} for v in calls]


def rehearse(groups, campaign_id, add):
    """Inject a simulator returning per-item results in request order."""
    def batch(service, items):
        results = add(service, items)
        if len(results) != len(items) or any(
                row.get("Errors") or type(row.get("Id")) is not int or row["Id"] <= 0
                for row in results):
            raise ValueError("Неполный результат " + service)
        ids = [row["Id"] for row in results]
        if len(set(ids)) != len(ids):
            raise ValueError("Повтор ID " + service)
        return ids

    ids = batch("AdGroups", [dict(g["AdGroup"], CampaignId=campaign_id) for g in groups])
    pairs = list(zip(ids, groups))
    keys = batch("Keywords", [{"AdGroupId": i, "Keyword": k} for i, g in pairs for k in g["Keywords"]])
    from json import dumps
    resources = {}
    ready = []
    for group_id, group in pairs:
        extra = {}
        for service, key in (("SitelinksSets","SitelinkSetId"),("AdExtensions","AdExtensionIds")):
            if group.get(service):
                identity = service,dumps(group[service],sort_keys=True)
                if identity not in resources:
                    resources[identity] = batch(service,group[service])
                values = resources[identity]
                extra[key] = values[0] if service=="SitelinksSets" else values
        ready.extend({"AdGroupId":group_id,"TextAd":dict(ad,**extra)} for ad in group["TextAds"])
    ads = batch("Ads",ready)
    return f"Групп — {len(ids)}, фраз — {len(keys)}, объявлений — {len(ads)}."


def preview(layout, source, region):
    for card in layout["Кампании"]:
        if card["Канал"] != "Поиск":
            continue
        try:
            groups = prepare(card, source["website"], region, source["exclusions"])
            summary = rehearse(groups, 1, lambda _, rows: [{"Id": i+1} for i in range(len(rows))])
        except ValueError as error:
            layout["Проверить"].append(str(error))
            card["Пробная сборка"] = str(error)
        else:
            card["Пробная сборка"] = summary + " Только локальные варианты. В Директ ничего не отправлено."
            card["Пакет Поиска для проверки"] = groups


def populate(api, campaign_id, groups, record):
    """Populate only a new verified draft. Fail closed on partial results."""
    if type(campaign_id) is not int or campaign_id <= 0 or not groups:
        raise ValueError("Нет проверенного черновика")
    def add(service, items):
        replies = []
        for pos in range(0, len(items), 10):
            batch = items[pos:pos+10]
            response = api.http.post(api.base_url + "/" + ("sitelinks" if service=="SitelinksSets" else service.lower()), api._headers,
                                     {"method": "add", "params": {service: batch}})
            results = response.get("result", {}).get("AddResults", [])
            record(service, pos, [row.get("Id") for row in results])
            if "error" in response or len(results) != len(batch) or any(
                    row.get("Errors") or row.get("Warnings") or type(row.get("Id")) is not int
                    or row["Id"] <= 0 for row in results):
                raise ValueError("Сверьте ответ Директа для " + service)
            replies.extend(results)
        return replies
    return rehearse(groups, campaign_id, add)
