"""Локальная предварительная проверка текстово-графических объявлений."""
import re
from urllib.parse import urlsplit

# Консервативный набор, остальные символы считаем обычными.
PUNCT = ".,!?:;\""


def count(value):
    marks = sum(c in PUNCT for c in value)
    return len(value) - marks, marks


def meter(value, limit):
    size, marks = count(value)
    return f"{size}/{limit} · пунктуация {marks}/15"


def valid(value, limit, word):
    size, marks = count(value)
    return (0 < size <= limit and marks <= 15 and any(c.isalnum() for c in value)
            and all(len(w.strip(PUNCT)) <= word for w in value.split()))


def shorten(text):
    for old, new in (("Оставьте заявку на консультацию", "Запросите консультацию"),
                     ("Оставьте заявку на ", "Подайте заявку на "),
                     ("и получите расчёт", "для расчёта"),
                     ("чтобы оформить обращение и передать", "чтобы передать"),
                     ("чтобы согласовать детали заказа", "для согласования заказа"),
                     ("чтобы получить подходящий вариант", "для подбора"),
                     ("для того чтобы", "чтобы"), ("в настоящее время", "сейчас"),
                     ("получить информацию о", "узнать о"), ("на нашем сайте", "на сайте"),
                     ("и выбрать следующий шаг", "")):
        if old not in text:
            continue
        text = text.replace(old, new).replace(" .", ".").strip()
        if valid(text, 81, 23):
            return text
    return None


def decorate(ad, geo):
    title, text = ad["Заголовок"], ad["Текст"]
    intent = ad.get("Сегмент", "")
    candidates = [geo, "Уточните стоимость" if intent == "Стоимость" else "Узнайте условия"]
    extra = next((v for v in candidates if valid(v, 30, 22)
                  and v.casefold() not in (title + " " + text).casefold()), "")
    ad["Дополнительный заголовок"] = extra
    ad["Счётчики"] = {"Заголовок": f"{len(title)}/56", "Дополнительный": meter(extra, 30),
                       "Текст": meter(text, 81)}
    return ad


def extensions(data):
    notes, links, calls = [], [], []
    raw = data.get("links", "").strip()
    if not raw:
        notes.append("Укажите реальные адреса разделов. Предложения без URL не готовы к показу.")
        raw = "Условия | Уточнить условия заказа |\nСтоимость | Узнать стоимость |\nКонтакты | Связаться с компанией |"
    names, urls = set(), set()
    for i, line in enumerate(raw.splitlines(), 1):
        fields = [v.strip() for v in line.split("|")]
        if len(fields) != 3:
            notes.append(f"Ссылка {i} — нужны три поля через |")
            continue
        name, desc, url = fields
        if (not name or len(name)>30 or len(desc)>60 or len(links)>=8
                or name.casefold() in names or (url and url in urls)
                or re.search(r"[^а-яёa-z0-9 .,;:()«»—–’'/-]", name + desc, re.I)):
            notes.append(f"Ссылка {i} исключена. Проверьте повторы, символы и длину {len(name)}/30, {len(desc)}/60. Максимум 8 ссылок.")
            continue
        if url:
            try:
                parsed = urlsplit(url)
                if (parsed.scheme not in ("https", "http") or not parsed.hostname
                        or parsed.username is not None or parsed.port == 0 or re.search(r"\s", url)):
                    raise ValueError
                if parsed.hostname != urlsplit(data["website"]).hostname:
                    notes.append(f"Ссылка {i} ведёт на другой домен. Проверьте допустимость.")
            except ValueError:
                notes.append(f"Ссылка {i} исключена. Проверьте URL.")
                continue
        else:
            notes.append(f"Для «{name}» нужен URL.")
        names.add(name.casefold())
        urls.add(url)
        links.append({"Заголовок": name, "Описание": desc, "URL": url,
                      "Длина": f"{len(name)}/30 · {len(desc)}/60"})
    total = 0
    for line in (data.get("callouts") or data["geography"]).splitlines():
        v = line.strip()
        if not v:
            continue
        if len(v)>25 or total+len(v)>132 or v.casefold() in {c.casefold() for c in calls}:
            notes.append(f"Уточнение «{v}» исключено. Проверьте повтор и длину {len(v)}/25.")
            continue
        calls.append(v)
        total += len(v)
    mobile = []
    for v in calls:
        if sum(map(len, mobile))+len(v)<=76:
            mobile.append(v)
    if total > 76:
        notes.append("Для мобильных предложен сокращённый набор уточнений.")
    path = re.sub(r"[^а-яёa-z0-9]+", "-", data["niche"].lower()).strip("-")
    while len(path)>20:
        path = path.rpartition("-")[0]
    if not path:
        notes.append("Подберите короткий отображаемый путь.")
    return {"Посадочная": data["website"], "Отображаемый путь": f"{path} · {len(path)}/20",
            "Быстрые ссылки": links, "Уточнения": [f"{v} · {len(v)}/25" for v in calls],
            "Компьютеры": f"{total}/132", "Мобильные": f"{sum(map(len,mobile))}/76",
            "Мобильный набор": mobile, "Проверить": notes + ["Сверить содержание и доступность страниц вручную."]}


def coverage(draft, local):
    ext = draft["Расширения для всех вариантов · на проверку"]
    links = ext["Быстрые ссылки"]
    complete = sum(bool(x["URL"] and x["Описание"]) for x in links)
    tasks = []
    if complete < 8:
        tasks.append("Добавить адреса и описания полезных разделов, если они есть на сайте.")
    if not local["callouts"].strip() or not ext["Уточнения"]:
        tasks.append("Запросить подтверждённые преимущества для уточнений.")
    if not ext["Отображаемый путь"].split(" · ")[0]:
        tasks.append("Указать отображаемый путь.")
    sets = {"Локальные": draft["Варианты объявлений"]}
    model = draft.get("Предложения модели для проверки")
    if model is not None:
        sets["Модель"] = [ad for group in model["Гипотезы модели"] for ad in group["Варианты"]]
    for label, ads in sets.items():
        if not ads:
            tasks.append(f"{label} — нет вариантов после проверки.")
        for i, ad in enumerate(ads, 1):
            for field in ("Заголовок", "Дополнительный заголовок", "Текст"):
                if not ad.get(field):
                    tasks.append(f"{label} №{i} — заполнить поле «{field}».")
    return {"Быстрые ссылки с URL и описанием": f"{complete}/8",
            "Уточнений": len(ext["Уточнения"]), "Что дополнить": tasks,
            "Сверить с форматом вручную": [
                "Изображения, видео, логотип и кнопка действия",
                "Контакты организации, цена и промоакция при подтверждённых условиях",
                "Остальные доступные элементы в кабинете. Зафиксировать причины пропусков."]}
