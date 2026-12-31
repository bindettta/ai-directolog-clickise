"""Read-only checks for a public HTTPS landing page and draft campaign."""
import ipaddress
import re
import socket
import subprocess
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, parse_qsl, urlencode

from assistants import revision
from urgency import assess


def download(url):
    address = urlsplit(url)
    host = address.hostname or ""
    if (address.scheme != "https" or address.netloc.lower() != host or address.query
            or not re.fullmatch(r"[a-z0-9.-]+", host) or "." not in host or "\\" in url):
        raise ValueError
    ip = ipaddress.IPv4Address(socket.gethostbyname(host))
    if not ip.is_global or ip.is_multicast:
        raise ValueError
    result = subprocess.run(["curl", "-q", "--silent", "--fail", "--globoff", "--noproxy", "*",
                             "--proto", "=https", "--max-time", "12", "--max-filesize", "1500000",
                             "--resolve", f"{host}:443:{ip}", "--write-out", "\n%{http_code}:%{content_type}",
                             "--url", url], capture_output=True, timeout=15, check=True)
    body, status = result.stdout.rsplit(b"\n", 1)
    if not status.lower().startswith(b"200:text/html"):
        raise ValueError
    return body.decode("utf-8", "replace")


class Landing(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url = url
        self.skip = 0
        self.anchor = None
        self.links = {}
        self.tags = set()
        self.words = []

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "template", "title"):
            self.skip += 1
        if self.skip:
            return
        self.tags.add(tag)
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if href.startswith("tel:"):
                self.tags.add("phone")
            self.anchor = (href, [])

    def handle_endtag(self, tag):
        if tag in ("style", "script", "template", "title"):
            self.skip = max(0, self.skip - 1)
        if tag == "a" and self.anchor:
            href, parts = self.anchor
            self.anchor = None
            if not href or "\\" in href or not parts:
                return
            target = urlsplit(urljoin(self.url, href))
            if (target.scheme == "https" and target.netloc == urlsplit(self.url).netloc
                    and not target.query and target.geturl() != self.url and len(self.links) < 8):
                self.links[target.geturl()] = " ".join(parts)[:80]

    def handle_data(self, data):
        if self.skip or not data.strip():
            return
        self.words.append(data.strip())
        if self.anchor:
            self.anchor[1].append(data.strip())


def inspect_site(data, version, *, include_text=False):
    page = Landing(data["website"])
    try:
        page.feed(download(page.url))
        page.close()
    except (ValueError, OSError, subprocess.SubprocessError, AssertionError):
        return {"Версия": version, "Ошибка": "Нужен конечный публичный HTTPS-адрес без параметров. Проверьте доступность и перенаправления."}
    body = " ".join(" ".join(page.words).split())
    issues = []
    matches = {}
    for key, label in [("niche", "Продукт"), ("geography", "Регион"), ("benefit", "Преимущество")]:
        value = data.get(key, "").strip()
        if value:
            matches[label] = value.casefold().replace("‑", "-") in body.casefold().replace("‑", "-")
            if not matches[label]:
                issues.append(f"{label} — точного совпадения в HTML нет. Сверить вручную.")
    if "h1" not in page.tags:
        issues.append("Не найден H1.")
    if not page.tags.intersection({"form", "phone", "button"}):
        issues.append("Не найдены форма, кнопка или телефонная ссылка.")
    return {**({"text":body} if include_text else {}), "Версия": version, "Адрес": page.url, "Совпадения": matches,
            "Цены для сверки": re.findall(r"\b\d[\d ]{0,14}(?:₽|руб\b)", body, re.I)[:10],
            "Разделы для быстрых ссылок": page.links, "Замечания": issues,
            "Вручную": "Проверить первый экран, мобильную форму, доверие и передачу заявки. JavaScript не выполнялся."}


def prepare(draft, data, settings, site, psi):
    version = draft["Версия брифа"]
    qa = draft["Контроль семантики"]
    issues = list(qa["Ошибки"])
    if qa["Проверить"]:
        issues.append("Разобрать спорные запросы и кандидатов в минус-фразы.")
    if not site or site.get("Ошибка"):
        issues.append("Завершить анализ страницы.")
    issues.extend(site.get("Замечания", []))
    if not all(isinstance(psi.get(mode), dict) for mode in ("mobile", "desktop")):
        issues.append("Нужны оба замера PageSpeed.")
    elif any(psi[mode].get("Конечный URL") != data["website"] for mode in ("mobile", "desktop")):
        issues.append("Сверить конечный адрес после перехода.")
    if draft["Пересечения по точным словам"]:
        issues.append("Разобрать пересечения с минус-фразами.")
    if not draft["Варианты объявлений"]:
        issues.append("Нет объявлений.")
    issues.extend(draft["Полнота объявления"]["Что дополнить"])
    issues.extend(draft["Расширения для всех вариантов · на проверку"]["Проверить"])
    for key, label in [("region", "ID региона"), ("counter", "счётчик Метрики"), ("objective", "цель Метрики")]:
        if not re.fullmatch("[1-9][0-9]{0,18}", settings.get(key, "")):
            issues.append("Сверить " + label)
    if not settings.get("hours"):
        issues.append("Уточнить расписание и часовой пояс.")
    amount = int(re.sub(r"\D", "", data["budget"]))
    share = settings.get("share", "")
    terms = [t for group in draft["Сегменты по намерению · гипотезы"] for t in group["Фразы"]]
    demand = draft["Срочность спроса"] = assess(data["niche"], terms)
    category = demand["Категория"]
    mixed = category == "Смешанный" and any(r["Спрос"] == "Срочный" for r in demand["Разбор"])
    if category == "Срочный":
        if share and share != "100":
            issues.append(f"Введено {share}% на Поиск. Для срочного спроса предложено 100%. Согласуйте расхождение.")
        share = "100"
        issues.append("Проверить часы приёма звонков, зону обслуживания и фактическое время ответа.")
    elif mixed:
        issues.append("Вынести срочные запросы в отдельную кампанию только на Поиске. Остальные оценить отдельно.")
        share = ""
    if mixed:
        split = {"Не распределено": amount}
        draft["РСЯ"] = {"Статус": "Решение после разделения запросов"}
    elif not re.fullmatch(r"100|[1-9]?[0-9]", share):
        issues.append("Уточнить долю Поиска от 0 до 100%.")
        split = {"Не распределено": amount}
    else:
        search = amount * int(share) // 100
        split = {"Поиск": search, "РСЯ": amount-search}
    if share == "100":
        draft["РСЯ"] = {"Статус": "Отключена в плане"}
    url = urlsplit(data["website"])
    params = dict(parse_qsl(url.query, keep_blank_values=True))
    added = {}
    for k, v in dict(utm_source="yandex_direct", utm_medium="cpc", utm_campaign=version).items():
        if k in params and params[k] != v:
            issues.append("Проверить существующую метку " + k)
        if k not in params:
            added[k] = v
    from campaign_plan import tracking_params
    from creative_specs import GUIDE, SIZES
    media = []
    audiences = []
    if not mixed and share != "100":
        for key, label, scene in [
            ("rsya_terms", "Широкие ключи", "Показать продукт в использовании и основную выгоду"),
            ("rsya_sites", "Сайты конкурентов", "Показать подтверждённое преимущество без чужих брендов"),
            ("rsya_interests", "Интересы", "Показать сценарий для тех, кто пока выбирает формат")]:
            items = list(dict.fromkeys(x.strip() for x in settings.get(key, "").splitlines() if x.strip()))
            audiences.append({"Название": label, "Условия": items,
                              "Параметры URL": tracking_params("РСЯ"),
                              "Статус": "На проверку" if items else "Требуется заполнить"})
            media.append({"Сегмент": label, "Продукт": data["niche"], "Сюжет": scene,
                          "Призыв": draft["Цель"], "Макеты для адаптации": list(SIZES), "Требования к макетам": GUIDE,
                          "Проверка": "Сверить посадочную, заголовки, тексты, уточнения, ссылки и кадрирование."})
        draft["РСЯ"]["Группы РСЯ"] = audiences
    draft["Аудит посадочной"] = site or "Нет анализа текущей версии."
    draft["ТЗ на креативы"] = [] if mixed or share == "100" else media
    from campaign_plan import search_strategy
    draft["Настройки для согласования"] = {
        "Бюджет на неделю, ₽": split, "Регион": data["geography"], "Расписание": settings.get("hours"),
        "Счётчик": settings.get("counter"), "Цель Метрики": settings.get("objective"),
        "Стратегия для обсуждения": search_strategy(split.get("Поиск"), settings),
        "Корректировки": adjustments(data, settings, issues),
        "URL для проверки": url._replace(query="&".join(filter(None, (url.query, urlencode(added))))).geturl()}
    draft["Перед запуском"] = {"Версия материалов": revision(draft), "Открытые вопросы": issues,
        "Требуют проверки": draft["До запуска"] + draft["Полнота объявления"]["Сверить с форматом вручную"],
        "Статус": "Только черновик. Требуется отдельное согласование этой версии. Запуск недоступен."}


def adjustments(data, settings, issues):
    lines = []
    seen = set()
    for field in ("approved_limits", "candidate_limits"):
        for row in settings.get(field, "").splitlines():
            if not row.strip():
                continue
            parts = [v.strip() for v in row.split("|")]
            if len(parts) != 2 or not all(parts):
                issues.append("Уточнить сегмент и причину исключения в брифе")
                continue
            segment, reason = parts
            key = segment.casefold()
            if key in seen:
                issues.append("Сверить повторное исключение " + segment)
                lines = [line for line in lines if line[0] != key]
                continue
            seen.add(key)
            status = "Согласовано в брифе" if field == "approved_limits" else "Предложение"
            if field == "candidate_limits":
                issues.append("Согласовать исключение сегмента " + segment)
            lines.append((key, f"{status} — {segment} −100% ({reason})."))
    brief = (data.get("niche", "") + " " + data.get("lead_definition", "")).lower()
    result = [line for _, line in lines]
    if re.search(r"нарколог|18\+|совершеннолет", brief) and not seen.intersection(
            {"младше 18", "младше 18 лет", "до 18", "до 18 лет"}):
        question = "Младше 18 лет — уточнить, допускает ли бриф обращения несовершеннолетних и родственников до исключения."
        issues.append(question)
        result.append(question)
    history = settings.get("segment_history", "").strip()
    return " ".join(["Старт.", *(result or ["Без исключений."]),
        "История — " + (history or "данные не предоставлены") + ".",
        "Проверить совместимость со стратегией. После запуска сравнить прибыль, стоимость покупателя и качество заявок. При нехватке данных оставить без изменений. Самостоятельно до ±20% от согласованного значения раз в 14 дней на сегмент или реже. Выход за лимит и новые полные исключения согласовать."])
