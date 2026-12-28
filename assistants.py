"""Явный запрос рекомендаций без записи в рекламный кабинет."""
from review import prompt, review_model
import hashlib
import json
from urllib.parse import urlsplit

from integrations.config import secret
from integrations.http import JsonHttpClient
from integrations.wordstat import WordstatClient


def revision(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def checked(items, limit):
    if not isinstance(items, list) or not items or len(items) > limit:
        raise ValueError
    if any(not isinstance(s, str) or not s.strip() or len(s) > 400 for s in items):
        raise ValueError
    return list(dict.fromkeys(s.strip() for s in items))


def demand(phrase, client=None, *, region=None):
    if client is None:
        client = WordstatClient(secret("YANDEX_WORDSTAT_API_KEY"), secret("YANDEX_WORDSTAT_FOLDER_ID"))
    if region is not None:
        rows = client.top_requests(phrase, 50, region=region)["results"]
        return regional_report(rows)
    rows = client.top_requests(phrase, 10)["results"]
    return checked([r["phrase"] for r in rows], 10)


def propose(data, http=None):
    url = secret("DRAFT_CHAT_URL")
    if urlsplit(url).scheme != "https":
        raise ValueError
    response = (http or JsonHttpClient()).post(
        url, {"Authorization": "Bearer " + secret("DRAFT_CHAT_KEY")},
        {"model": secret("DRAFT_CHAT_MODEL"), "messages": [
            {"role": "system", "content": prompt()},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]})
    answer = json.loads(response["choices"][0]["message"]["content"])
    return review_model(answer, data)


def regional_report(rows):
    import re
    from draft import group_terms
    if not isinstance(rows, list) or len(rows) > 50:
        raise ValueError
    counts = {}
    negatives = set()
    for row in rows:
        term = checked([row["phrase"]], 1)[0]
        if not re.fullmatch("[0-9]{1,19}", str(row["count"])):
            raise ValueError
        counts[term] = int(row["count"])
        negatives.update(re.findall(r"\b(?:бесплатно|вакансии|работа|своими руками|скачать)\b", term.lower()))
    groups = group_terms(sorted(counts, key=counts.get, reverse=True))
    return {"Запросы за 30 дней": {k: {t: counts[t] for t in terms} for k, terms in groups.items()},
            "Возможные минус-фразы, проверить вручную": sorted(negatives)}
