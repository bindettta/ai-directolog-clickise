"""One Direct export per request. No disk storage or external services."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from email.parser import BytesHeaderParser
from html import escape
from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile
import zlib

import audit_model
import audit_trends
from demand import report
from review import norm

LIMIT = 5 * 1024 * 1024
FORM = """<details id="audit"><summary>Аудит кампании по отчёту Excel</summary>
<p>Выгрузите из Директа поисковые запросы или площадки РСЯ за один период.
Нужны № кампании, расход в ₽, клики и конверсии. Для РСЯ добавьте тип условия показа.
Один лист, до 5 МБ и 10 000 строк с заголовками. Файл не сохраняется.</p>
<form action="/audit" method="post" enctype="multipart/form-data" target="_blank" rel="noopener">
<label>Продукт или бренд<input name="product" required maxlength="120" placeholder="Например, NOVA RP"></label>
<label>История изменений и внешних событий (необязательно)
<textarea name="events" maxlength="1500" placeholder="Дата, номер кампании, что изменилось. Без персональных данных"></textarea></label>
<p>Для разбора по неделям добавьте в Excel столбец «День». История видна только в этом отчёте и не передаётся модели.</p>
<label>Отчёт Директа<input type="file" name="report" accept=".xlsx" required></label>
<button>Открыть аудит в новой вкладке</button></form></details>"""


def form(enabled):
    if not enabled:
        return FORM
    return FORM.replace("</form>", """<p>Дополнительно для одной кампании. Модель получит канал,
суммарные расходы, клики и конверсии по сегментам и число аномальных строк.
Один платный запрос по тарифу провайдера. Файл, бренд, номера кампаний,
площадки и тексты запросов не передаются.</p>
<button formaction="/audit-ai">Открыть аудит с ИИ</button></form>""")


def parts(headers, body):
    boundary = headers.get_boundary()
    if headers.get_content_type() != "multipart/form-data" or not boundary or len(boundary) > 70:
        raise ValueError
    start, *parts_list, end = body.split(b"--" + boundary.encode("ascii"), 4)
    if len(parts_list) not in (2,3) or start or end.rstrip() != b"--":
        raise ValueError
    fields = {}
    for part in parts_list:
        head, value = part.split(b"\r\n\r\n", 1)
        if len(head) > 4096 or not value.endswith(b"\r\n"):
            raise ValueError
        meta = BytesHeaderParser().parsebytes(head.strip())
        name = meta.get_param("name", header="content-disposition")
        if name == "report" and not (meta.get_filename() or "").lower().endswith(".xlsx"):
            raise ValueError
        fields[name] = value[:-2]
    product = fields["product"].decode().strip()
    if not 0 < len(product) <= 120 or len(fields["report"]) > LIMIT:
        raise ValueError
    events = fields.get("events", b"").decode()
    if len(events)>1600:
        raise ValueError
    return product, fields["report"], events


def elements(book, path, tag):
    raw = book.read(path)
    if b"\x00" in raw or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw or raw.count(b"<") > 950000:
        raise ValueError
    for _, node in ET.iterparse(BytesIO(raw)):
        if node.tag.split("}")[-1] == tag:
            yield node
            node.clear()


def read_rows(data):
    with ZipFile(BytesIO(data)) as book:
        names = book.namelist()
        if (len(names) > 100 or sum(i.file_size for i in book.infolist()) > 24*1024*1024
                or [n for n in names if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)]
                != ["xl/worksheets/sheet1.xml"]):
            raise ValueError
        strings = []
        if "xl/sharedStrings.xml" in names:
            for item in elements(book, "xl/sharedStrings.xml", "si"):
                strings.append("".join(item.itertext()))
        header = {}
        period = ""
        required = {"№ Кампании", "Расход, ₽", "Клики", "Конверсии"}
        for i, row in enumerate(elements(book, "xl/worksheets/sheet1.xml", "row")):
            if i >= 10000:
                raise ValueError
            cells = {}
            for cell in row.findall("{*}c"):
                col = re.sub(r"\d+$", "", cell.attrib["r"])
                if header and col != "A" and col not in header:
                    continue
                value = cell.findtext("{*}v", "")
                if cell.get("t") == "s":
                    value = strings[int(value)]
                elif cell.get("t") == "inlineStr":
                    value = "".join(cell.itertext())
                if len(value) > 4096:
                    raise ValueError
                cells[col] = value.strip()
            if not header:
                if cells.get("A", "").startswith("Период"):
                    period = cells["A"][:100]
                labels = set(cells.values())
                if required <= labels:
                    if "Поисковый запрос" not in labels and not {"Название площадки", "Тип условия показа", "Тип площадки"} <= labels:
                        raise ValueError
                    keep = required | {"День", "Поисковый запрос", "Название площадки", "Тип условия показа",
                                       "Тип площадки", "Упоминания брендов в запросах", "Категория запроса"}
                    header = {k:v for k,v in cells.items() if v in keep}
                continue
            if not any(cells.values()) or cells.get("A") == "Итого":
                continue
            result = {v:cells.get(k,"") for k,v in header.items()}
            if not result["№ Кампании"].isdigit() or len(result["№ Кампании"]) > 20:
                raise ValueError
            if "Поисковый запрос" not in result and result["Тип площадки"] != "Сети":
                raise ValueError
            for key in ("Расход, ₽", "Клики", "Конверсии"):
                if not re.fullmatch(r"\d{1,15}([.,]\d{1,10})?", result[key]):
                    raise ValueError
            yield result, period


def conclusion(channel, items, anomalies):
    """Prioritize checks within a campaign, without inferring lead quality."""
    search = channel == "Поиск"
    steps = []
    if anomalies:
        steps.append(f"<b>Сверить учёт целей.</b> Строк, где конверсий больше, чем кликов — {anomalies}. "
                     "Разделите цели и проверьте повторные события до оценки цены обращения.")
    totals = defaultdict(lambda: [0, 0, 0])
    labels = {}
    segments = defaultdict(lambda: [0, 0])
    hidden = 0
    for _, _, group, term, cost, clicks, goals, *_ in items:
        segments[group][0] += cost
        segments[group][1] += goals
        key = norm(term) if search else term.strip().casefold()
        if not key:
            hidden += cost
            continue
        labels.setdefault(key, term)
        stats = totals[key]
        stats[0] += cost
        stats[1] += clicks
        stats[2] += goals
    if hidden:
        field = "запроса" if search else "площадки"
        steps.append(f"<b>Проверить детализацию.</b> Расход без названия {field} — {hidden:.2f} ₽. "
                     "Сверьте исходную выгрузку перед исключениями.")
    spend = sum(v[0] for v in segments.values())
    pending = sorted(((cost, clicks, key) for key, (cost, clicks, goals) in totals.items()
                      if cost and not goals), reverse=True)
    if pending:
        amount = sum(v[0] for v in pending)
        action = ("Сверьте смысл запроса с объявлением и страницей." if search else
                  "Проверьте условия показа на каждой площадке до её отключения.")
        examples = "".join(f"<li>{escape(labels[key])} · {cost:.2f} ₽ · кликов {clicks}</li>"
                           for cost, clicks, key in pending[:3])
        steps.append(f"<b>Проверить расход без конверсий.</b> {amount:.2f} ₽ "
                     f"({amount / spend:.1%} расхода кампании). Начните с самых дорогих позиций."
                     f"<ul>{examples}</ul>{action} Дождитесь окончания срока атрибуции.")
    if not any(v[1] for v in segments.values()):
        steps.insert(0, "<b>Проверить сбор данных.</b> " + (
            "Нет расхода. Сверьте период и наличие показов." if not spend else
            "Нет конверсий. Проверьте выбранную цель в Метрике и прохождение тестовой заявки или события."))
    else:
        group, (cost, goals) = max(segments.items(), key=lambda pair: pair[1][1])
        steps.append(f"<b>Сверить качество конверсий.</b> Больше всего событий в сегменте "
                     f"«{escape(group)}» — {goals}, CPA {cost/goals:.2f} ₽. "
                     "Перед ростом бюджета сравните уникальные целевые действия по сегментам.")
    return ('<section id="priorities-' + items[0][0] + '"><h3>Что проверить в первую очередь</h3><ol>'
            + "".join(f"<li>{step}</li>" for step in steps) + "</ol></section>")


def render(product, data, events="", *, ai=False):
    rows = list(read_rows(data))
    if not rows:
        raise ValueError
    raw = defaultdict(list)
    anomalies = defaultdict(int)
    for row, _ in rows:
        raw[row["№ Кампании"]].append(row)
        if Decimal(row["Конверсии"].replace(",", ".")) > Decimal(row["Клики"].replace(",", ".")):
            anomalies[row["№ Кампании"]] += 1
    groups = defaultdict(list)
    for entry in report(product, (r for r, _ in rows)):
        groups[entry[:2]].append(entry)
    html = ['''<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Аудит Директа</title>
<style>body{font:16px/1.5 system-ui;color:#162946;max-width:850px;margin:auto;padding:18px;overflow-wrap:anywhere}
article,details{padding:14px;background:#eff5fc;border-radius:12px;margin:12px 0}
table{border-collapse:collapse;width:100%;text-align:right}td,th{padding:8px;white-space:nowrap;border-bottom:1px solid #ddd}td:first-child,th:first-child{text-align:left}summary{cursor:pointer;color:#174c95}li{margin:12px 0}h1{font-size:26px}</style>
<a href="/#audit">Другой отчёт</a>''', f'<h1>Аудит · {escape(product)}</h1>',
            escape(rows[0][1]), f' · Строк в отчёте — {len(rows)}',
            '<p>Суммы по строкам могут отличаться от итога из-за округления. Конверсии могут включать несколько целей. Изменений в Директе нет.</p>']
    if len(groups) > 1:
        html.append(f'<article>В отчёте несколько кампаний или каналов — {len(groups)}. '
                    'Показатели разделены по номеру и каналу. Не приписывайте общий CPA одной кампании. '
                    'Перед сложением выгрузок проверьте пересечения по номеру и датам.</article>')
    def metrics(items):
        cost, clicks, goals = (sum(x[i] for x in items) for i in (4,5,6))
        cpa = f"{cost/goals:.2f} ₽" if goals else "—"
        return f"{cost:.2f} ₽ · кликов {clicks} · конверсий {goals} · CPA {cpa}"
    for (number, channel), items in groups.items():
        html.append(f"<h2>{channel} · № {number}</h2><article>{metrics(items)}</article>")
        html.append(audit_trends.render(raw[number], events))
        html.append(conclusion(channel, items, anomalies[number]))
        if channel == "Поиск":
            html.append('<details><summary>Как выбрать объём трафика при ручных ставках</summary>'
                        '<p>Учитывайте нишу и экономику проекта. Ориентир средней цены клика равен '
                        'допустимому CPL, умноженному на долю кликов с уникальной заявкой. '
                        'Сначала исключите повторы звонков и форм. Ставка в аукционе может отличаться.</p>'
                        '<p>Если верхние позиции слишком дороги, согласуйте тест на более низких позициях. '
                        'Сравните цену, объём и качество заявок за сопоставимые периоды.</p></details>')
        if ai:
            if len(groups) != 1:
                note = "Для ИИ выберите одну кампанию. Запрос не отправлен."
            else:
                try:
                    note = audit_model.analyze(channel, items, anomalies[number])
                except (RuntimeError, ValueError, TypeError, LookupError, OSError, AttributeError):
                    note = "Ответ модели получить не удалось. Локальный аудит доступен. Повторный запрос может быть платным."
            html.append('<h3>Гипотезы ИИ · требуют проверки</h3><article style="white-space:pre-wrap">'
                        + escape(note) + '</article>')
        html.append("<h3>Детализация по сегментам</h3>")
        buckets = defaultdict(list)
        for x in items:
            buckets[x[2]].append(x)
        for label, subset in buckets.items():
            html.append(f"<details><summary>{escape(label)} · {metrics(subset)}</summary><ol>")
            for x in subset:
                html.append(f"<li><b>{escape(x[3] or 'Без названия')}</b><br>{metrics([x])}<br>{escape(x[-1])}</li>")
            html.append("</ol></details>")
    return "".join(html).encode()


def upload(headers, body, *, ai=False):
    try:
        return 200, render(*parts(headers, body), ai=ai)
    except (ValueError, KeyError, IndexError, BadZipFile, InvalidOperation, ET.ParseError,
            RuntimeError, EOFError, zlib.error, LookupError, OverflowError):
        return 400, ('<meta charset="utf-8">Не удалось прочитать отчёт. Проверьте формат XLSX, один лист, '
                     'столбцы и числовые значения. Выберите выгрузку запросов или площадок РСЯ. '
                     '<a href="/#audit">Повторить</a>').encode()
