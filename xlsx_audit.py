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
import order_segments
from demand import report
from review import norm

LIMIT = 8 * 1024 * 1024
FORM = """<details id="audit"><summary>Аудит кампании по отчёту Excel</summary>
<p>Выгрузите из Директа поисковые запросы или площадки РСЯ за один период.
Для сравнения групп добавьте «Название группы» и «№ Группы». Выберите цели отправки форм или другие целевые действия. Нужны № кампании, расход в ₽, клики и конверсии. Для РСЯ добавьте тип условия показа.
Один лист, до 8 МБ и 75 000 строк с заголовками. Файл не сохраняется.</p>
<form action="/audit" method="post" enctype="multipart/form-data" target="_blank" rel="noopener">
<label>Продукт или бренд<input name="product" required maxlength="120" placeholder="Например, NOVA RP"></label>
<label>История изменений и внешних событий (необязательно)
<textarea name="events" maxlength="1500" placeholder="Дата, номер кампании, что изменилось. Без персональных данных"></textarea></label>
<p>Для разбора по неделям добавьте в Excel столбец «День». История видна только в этом отчёте и не передаётся модели.</p>
<fieldset><legend>Цели и экономика</legend>
<label><input name="checked" type="checkbox" value="yes">Сверил цели в Директе и проверил тестовую отправку. Для анализа с ИИ требуется подтверждение.</label>
<p>Для оценки маржи по заказам заполните чек и маржу. Для порога CPL дополнительно укажите долю продаж. Маржа до рекламы учитывает переменные затраты. Расчёт общий для всех кампаний файла.</p>
<label>Средний чек, ₽<input name="ticket" type="number" step="0.01" min="0.01" max="999999999"></label>
<label>Маржа до рекламы, %<input name="margin" type="number" step="0.01" min="0" max="100"></label>
<label>Доля уникальных заявок, дошедших до продажи, %<input name="sale" type="number" step="0.01" min="0" max="100"></label>
<label>Предел CPL, ₽<input name="cpl" type="number" min="1" max="999999999"></label>
<label>Предел CPQL, ₽<input name="cpql" type="number" min="1" max="999999999"></label>
<label>Из CRM за тот же период, по одной кампании в строке. Номер кампании, уникальные заявки, квалифицированные заявки через пробел. Четвёртым числом можно указать, сколько квалифицированных заявок обработал отдел продаж. Неизвестные этапы в конце строки пропустите.
<textarea name="crm" maxlength="4000" placeholder="123456 12 5 4"></textarea></label>
<p>Пределы общие для файла. Сверьте атрибуцию и полноту расходов. Данные CRM остаются в локальном расчёте.</p></fieldset>
<fieldset><legend>Заказы из CRM · по желанию</legend>
<label>Целевая цена заказа, ₽<input name="cpo" type="number" min="1" max="999999999"></label>
<label>Номер кампании и число заказов через пробел за период XLSX
<textarea name="orders" maxlength="4000" placeholder="123456 0&#10;123457 8 30000"></textarea></label>
<p>Для трёх сценариев цены заказа (текущая и ±20%) добавьте третьим числом плановый бюджет кампании в целых рублях за сопоставимый период. Заполните средний чек и маржу. Укажите 0, если заказов нет. Пропустите кампанию, если данные неизвестны. Используйте только заказы, соответствующие расходам в файле. Расчёт локальный, модель заказов не видит.</p></fieldset>
<label>Отчёт Директа<input type="file" name="report" accept=".xlsx" required></label>
<button>Открыть аудит в новой вкладке</button></form></details>"""


def form(enabled):
    if not enabled:
        return FORM
    return FORM.replace("</form>", """<p>Дополнительно для одной кампании. Модель получит канал,
суммарные расходы, клики и конверсии по сегментам и число аномальных строк.
По умолчанию один платный запрос по тарифу провайдера. Файл, бренд, номера кампаний,
площадки и тексты запросов не передаются.</p>
<label><input type="checkbox" name="review" value="yes">При рекомендациях по расходам или отключениям передать агрегаты и ответ первой модели Claude Opus 5.6 для проверки. Возможен второй платный запрос.</label>
<button formaction="/audit-ai">Открыть аудит с ИИ</button></form>""")


def parts(headers, body):
    boundary = headers.get_boundary()
    if headers.get_content_type() != "multipart/form-data" or not boundary or len(boundary) > 70:
        raise ValueError
    start, *parts_list, end = body.split(b"--" + boundary.encode("ascii"), 14)
    if not 2 <= len(parts_list) <= 13 or start or end.rstrip() != b"--":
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
        if name in fields:
            raise ValueError
        fields[name] = value[:-2]
    product = fields["product"].decode().strip()
    if not 0 < len(product) <= 120 or len(fields["report"]) > LIMIT:
        raise ValueError
    events = fields.get("events", b"").decode()
    if len(events)>1600:
        raise ValueError
    economy = economics(fields)
    unit = tuple(Decimal(fields[k].decode().strip().replace(",", ".")) for k in ("ticket", "margin")) if fields.get("ticket", b"").strip() else None
    return (product, fields["report"], events, fields.get("checked") == b"yes", economy,
            fields.get("review") == b"yes", order_input(fields), unit)


class InputError(ValueError):
    pass


def order_input(fields):
    target = fields.get("cpo", b"").strip()
    raw = fields.get("orders", b"")
    if len(raw) > 4000 or (target and not re.fullmatch(rb"[1-9][0-9]{0,8}", target)):
        raise InputError("Проверьте цену заказа в целых рублях и длину списка заказов.")
    orders, plans = {}, {}
    for line in raw.decode().splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([0-9]{1,20})[ \t]+([0-9]{1,9})(?:[ \t]+([1-9][0-9]{0,11}))?", line.strip())
        if not match or match[1] in orders:
            raise InputError("Для заказов укажите номер кампании и целое число заказов без повторов кампании.")
        orders[match[1]] = match[2]
        if match[3]:
            plans[match[1]] = Decimal(match[3])
    if plans and not fields.get("ticket", b"").strip():
        raise InputError("Для прогноза заполните средний чек и маржу.")
    if target and not orders:
        raise InputError("Для сравнения с целью добавьте заказы из CRM.")
    return (orders, int(target) if target else None, plans) if orders else None


def order_report(raw, data):
    orders, target, _ = data
    if orders.keys() - raw.keys():
        raise InputError("В заказах есть кампания, которой нет в XLSX.")
    table = []
    for number, rows in raw.items():
        cost = sum(Decimal(r["Расход, ₽"].replace(",", ".")) for r in rows)
        table.append((f"Кампания № {number}", f"{cost:.2f}", orders.get(number, "")))
    lines = order_segments.rank(table, target)
    return ("<h2>Заказы из CRM по кампаниям</h2><article>" +
            "<br>".join(map(escape, lines)) +
            "</article><p>Суммы по кампании включают все её каналы в файле. "
            "Одна кампания с несколькими каналами не даёт разбивки заказов по каналам. "
            "Ниже приведены события Директа. Перед изменением бюджета сверьте их с заказами.</p>")


def price_scenarios(cost, orders, contribution, target, plan):
    lines = ["Сценарии при полном расходовании плана. Изменение цены заказа на ±20% — "
             "допущение для оценки риска. Дробное число заказов отражает среднее."]
    for name, percent in (("Пессимистичный", 120), ("Базовый", 100), ("Оптимистичный", 80)):
        scaled = cost * percent
        base = orders * 100
        price = scaled / base
        volume = plan * base / scaled
        # Compare before rounding so a break-even scenario stays exactly zero.
        spread = contribution * base - scaled
        net = plan * spread / scaled
        status = "убыток" if spread < 0 else "окупаемость без запаса" if not spread else "расход покрыт"
        if target:
            status += ", цель соблюдена" if scaled <= target * base else ", цена выше цели"
        lines.append(f"{name} · цена заказа {price:.2f} ₽ ({percent-100:+d}%) · "
                     f"расчётный объём · {volume:.2f} · маржа после рекламы {net:.2f} ₽ · "
                     f"ROMI {spread/scaled:.2%} · {status}.")
    return lines


def forecast(cost, n, contribution, target, plan, blocked, verified):
    if not contribution:
        return ["При нулевой марже положительный расход не окупится. Бюджет на рекламу по марже 0 ₽. Рост отложить."]
    cap = min(contribution, Decimal(target)) if target else contribution
    ceiling = (cap * n).quantize(Decimal("0.01"), rounding="ROUND_DOWN")

    def required(spend, limit):
        return int((spend / limit).to_integral_value(rounding="ROUND_CEILING"))

    lines = [f"Для покрытия текущего расхода нужно заказов · {required(cost, contribution)}.",
             f"При {n} заказах предел бюджета с учётом маржи и заданных ограничений · {ceiling:.2f} ₽. "
             "На границе окупаемости запаса прибыли нет."]
    if plan is not None:
        minimum = required(plan, cap)
        summary = f"План {plan:.2f} ₽ · для окупаемости нужно заказов {required(plan, contribution)}"
        if target:
            summary += f", с учётом цели по цене заказа · {minimum}"
        lines.append(summary + ".")
        if plan > cost:
            extra = max(required(plan-cost, cap), minimum-n)
            lines.append(f"Для роста без превышения предела на дополнительном расходе минимум дополнительных заказов · {extra}.")
        if cost and n and not blocked:
            lines.extend(price_scenarios(cost, n, contribution, target, plan))
    if blocked:
        lines.append("До роста сверить воронку и обработку заявок в CRM.")
    elif not cost or not n:
        lines.append("Для оценки роста нужны расходы и подтверждённые заказы.")
    elif cost >= ceiling:
        lines.append("Рост отложить. Запаса до предела нет.")
    elif not verified:
        lines.append("Отложить рост до сверки целей, событий и атрибуции заказов.")
    elif cost * 120 > cap * n * 100:
        lines.append("При удорожании заказа на 20% предел будет превышен. До теста проверить дорогие сегменты.")
    else:
        lines.append("Перед тестом роста проверить стабильность цены заказа, сроки оплаты и загрузку отдела продаж. "
                     "Остановить рост, если дополнительные заказы не покрывают расход или превышают целевую цену.")
    return lines


def funnel_report(raw, crm, data, unit, checked, anomalies):
    orders, target, plans = data or ({}, None, {})
    blocks = []
    for number, rows in raw.items():
        counts = crm.get(number, [])
        n = int(orders[number]) if number in orders else None
        if not counts and n is None:
            continue
        clicks = sum(Decimal(r["Клики"].replace(",", ".")) for r in rows)
        cost = sum(Decimal(r["Расход, ₽"].replace(",", ".")) for r in rows)
        lines = [f"Кампания № {number} · кликов {clicks}"]
        previous = clicks
        for label, count in zip(("Заявки", "Квалифицированные", "Обработанные отделом продаж"), counts):
            rate = f"{count / previous:.2%}" if previous and count <= previous else "проверьте базу сравнения" if count else "—"
            lines.append(f"{label} · {count} · {rate}")
            previous = Decimal(count)
        if len(counts) == 3 and counts[1] > counts[2]:
            lines.append(f"Без отметки об обработке · {counts[1]-counts[2]}. Сверить сроки первого контакта и статусы CRM.")
        if n is None:
            lines.append("Число заказов неизвестно.")
        elif counts and n > previous:
            lines.append("Заказов больше, чем заявок на предыдущем этапе. Проверить повторные покупки и период. Конверсия в заказ не рассчитана.")
        elif counts and previous:
            lines.append(f"Заказы · {n} · {n/previous:.2%} от предыдущего этапа · {Decimal(n)/counts[0]:.2%} от всех заявок.")
            if previous > n:
                lines.append(f"Без заказа на последнем этапе · {previous-n}. Проверить открытые сделки, сроки оплаты и причины отказов.")
        else:
            lines.append(f"Заказы · {n}. Конверсия из заявок недоступна.")
        if n is not None and unit:
            ticket, margin = unit
            revenue = n * ticket
            gross = revenue * margin / 100
            net = gross - cost
            lines.append(f"Оценка по среднему чеку · выручка {revenue:.2f} ₽ · маржа до рекламы {gross:.2f} ₽ · расход {cost:.2f} ₽ · маржа после рекламы {net:.2f} ₽.")
            if cost:
                lines.append(f"ROMI {net/cost:.2%}.")
            blocked = bool(crm_issue(counts, n, clicks))
            verified = checked and not anomalies[number] and clicks and any(
                Decimal(r["Конверсии"].replace(",", ".")) for r in rows)
            lines.extend(forecast(cost, n, ticket * margin / 100, target, plans.get(number), blocked, verified))
        blocks.append("<article>" + "<br>".join(map(escape, lines)) + "</article>")
    return ("<h2>Воронка по кампаниям</h2><p>Проценты считаются от предыдущего известного этапа. "
            "Сравнивайте одну группу заявок за одинаковый срок наблюдения, по одному заказу на заявку. "
            "Отсутствие заказа не доказывает ошибку менеджера. Постоянные расходы в расчёт маржи не входят.</p>"
            + "".join(blocks))


def economics(fields):
    limits = []
    for key in ("cpl", "cpql"):
        value = fields.get(key, b"").strip()
        if value and not re.fullmatch(rb"[1-9][0-9]{0,8}", value):
            raise InputError("Пределы CPL и CPQL задайте в целых рублях от 1 до 999999999.")
        limits.append(int(value) if value else None)
    values = [fields.get(k, b"").strip() for k in ("ticket", "margin", "sale")]
    if any(values):
        has_sale = bool(values[2])
        if not has_sale and fields.get("orders", b"").strip():
            values[2] = b"0"
        if not all(re.fullmatch(rb"[0-9]{1,9}([.,][0-9]{1,2})?", v) for v in values):
            raise InputError("Заполните чек, маржу и долю продаж с точностью до сотых.")
        ticket, margin, sale = [Decimal(v.decode().replace(",", ".")) for v in values]
        if not 0 < ticket <= 999999999 or margin > 100 or sale > 100:
            raise InputError("Проверьте чек и проценты от 0 до 100.")
        ceiling = (ticket * margin * sale / 10000).quantize(Decimal("0.01"), rounding="ROUND_DOWN")
        if has_sale:
            limits.append(ceiling)
    crm = {}
    raw = fields.get("crm", b"")
    if len(raw) > 4000:
        raise InputError("Сократите данные CRM до 4000 символов.")
    for line in raw.decode().splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if (len(parts) not in (2, 3, 4) or not re.fullmatch(r"[0-9]{1,20}", parts[0])
                or parts[0] in crm or any(not re.fullmatch(r"[0-9]{1,9}", n) for n in parts[1:])):
            raise InputError("Укажите один номер кампании на строку и от одного до трёх целых количеств через пробел.")
        counts = list(map(int, parts[1:]))
        if len(counts) >= 2 and counts[1] > counts[0]:
            raise InputError("Квалифицированных заявок больше, чем уникальных. Проверьте CRM.")
        if len(counts) == 3 and counts[2] > counts[1]:
            raise InputError("Обработанных заявок больше, чем квалифицированных.")
        crm[parts[0]] = counts
    return limits, crm


def lead_report(rows, limits, counts):
    cost = sum(Decimal(r["Расход, ₽"].replace(",", ".")) for r in rows)
    clicks = sum(Decimal(r["Клики"].replace(",", ".")) for r in rows)
    lines = []
    if len(limits) == 3:
        ceiling = limits[2]
        effective = min(limits[0], ceiling) if limits[0] is not None else ceiling
        lines.append(f"Порог CPL по марже — {ceiling} ₽ (чек × доля маржи × доля продаж). "
                     "На пороге маржа уходит на рекламу. Для прибыли нужен запас. "
                     f"Для сравнения принят предел {effective} ₽.")
        if not counts or not counts[0] or cost >= effective * counts[0]:
            lines.append("Не увеличивайте бюджет до проверки заявок и экономики.")
        limits = [effective, limits[1]]
    for i, label in enumerate(("CPL", "CPQL")):
        limit = limits[i]
        if i >= len(counts):
            lines.append(label + " — нет данных CRM")
            continue
        n = counts[i]
        line = f"{label} по CRM · {n} шт. · " + (f"{cost/n:.2f} ₽" if n else "нет заявок для расчёта")
        if limit is not None:
            line += f" · предел {limit} ₽"
            if n:
                line += " · в пределах" if cost <= n * limit else " · выше предела"
                if clicks:
                    line += f" · ориентир средней цены клика при той же конверсии {limit*n/clicks:.2f} ₽"
            elif cost >= limit:
                line += " · проверьте атрибуцию и запросы до увеличения бюджета"
        lines.append(line)
    return "<article>" + "<br>".join(lines) + "</article>"


def elements(book, path, tag):
    parser = ET.XMLPullParser(events=("end",))
    tail = b""
    count = 0
    with book.open(path) as stream:
        while chunk := stream.read(65536):
            probe = tail + chunk
            count += chunk.count(b"<")
            if b"\x00" in probe or b"<!DOCTYPE" in probe or b"<!ENTITY" in probe or count > (9000000 if tag == "row" else 950000):
                raise ValueError
            tail = probe[-10:]
            parser.feed(chunk)
            for _, node in parser.read_events():
                if node.tag.split("}")[-1] == tag:
                    yield node
                    node.clear()
        parser.close()


def read_rows(data):
    with ZipFile(BytesIO(data)) as book:
        names = book.namelist()
        if (len(names) > 100 or sum(i.file_size for i in book.infolist()) > 90*1024*1024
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
            if i >= 75000:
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
                    if "Поисковый запрос" not in labels and not {"Название площадки", "Тип условия показа"} <= labels:
                        raise ValueError
                    keep = required | {"Тип устройства", "Тип стратегии", "Можно запретить площадку", "Название группы", "№ Группы", "День", "Поисковый запрос", "Название площадки", "Тип условия показа",
                                       "Тип площадки", "Упоминания брендов в запросах", "Категория запроса"}
                    header = {k:v for k,v in cells.items() if v in keep}
                continue
            if not any(cells.values()) or cells.get("A") == "Итого":
                continue
            result = {v:cells.get(k,"") for k,v in header.items()}
            if not result["№ Кампании"].isdigit() or len(result["№ Кампании"]) > 20:
                raise ValueError
            if "Поисковый запрос" not in result and result.get("Тип площадки", "Сети") != "Сети":
                raise ValueError
            for key in ("Расход, ₽", "Клики", "Конверсии"):
                if not re.fullmatch(r"\d{1,15}([.,]\d{1,10})?", result[key]):
                    raise ValueError
            yield result, period


def cpa_sensitivity(cost, goals, anomalies):
    """Compare fixed spend scenarios, without assuming independent leads."""
    if anomalies:
        return "Сначала проверьте повторные события и состав целей. Сравнение CPA отложено."
    if not goals:
        return "CPA пока не определён. Проверьте задержку учёта, звонки и формы до отключения рекламы."
    if not cost:
        return "Расход нулевой. Сверьте выгрузку расходов до оценки CPA."
    lower = (f"CPA составит {cost/(goals-1):.2f} ₽ (+{100/(goals-1):.1f}%)"
             if goals > 1 else "конверсий не останется, CPA определить нельзя")
    return (f"Если исключить одно событие как дубль, {lower}. "
            f"Если добавится одно запоздалое событие, CPA составит {cost/(goals+1):.2f} ₽. "
            "Оба расчёта предполагают тот же расход. Перед увеличением бюджета сверьте заявки с CRM.")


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
    focus = ""
    if pending:
        top_cost, top_clicks, key = pending[0]
        field = "запрос" if search else "площадку"
        focus = (f"Проверить {field} «{labels[key]}» после завершения атрибуции. "
                 f"Расход {top_cost:.2f} ₽, кликов {top_clicks}, событий нет.")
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
            + "".join(f"<li>{step}</li>" for step in steps) + "</ol></section>"), focus


def group_table(rows):
    totals = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0)])
    if not any(row.get("Название группы") or row.get("№ Группы") for row in rows):
        return ""
    for row in rows:
        key = (row.get("Название группы") or "Без названия", row.get("№ Группы", ""))
        for i, field in enumerate(("Расход, ₽", "Клики", "Конверсии")):
            totals[key][i] += Decimal(row[field].replace(",", "."))
    parts = ['<details><summary>Группы по расходу</summary>',
             '<p>CPA — цена события по выбранным целям. Для расчёта CPL проверьте цели и исключите повторные обращения.</p>',
             '<div style="overflow:auto"><table><tr><th>Группа</th><th>Расход, ₽</th>'
             '<th>Клики</th><th>Конверсии</th><th>CR, %</th><th>CPA, ₽</th></tr>']
    for (name, number), (cost, clicks, goals) in sorted(totals.items(), key=lambda item: -item[1][0]):
        cr = f"{100 * goals / clicks:.2f}" if clicks else "—"
        cpa = f"{cost / goals:.2f}" if goals else "—"
        label = name + (f" · № {number}" if number else "")
        parts.append(f"<tr><td>{escape(label)}</td><td>{cost:.2f}</td><td>{clicks:g}</td>"
                     f"<td>{goals:g}</td><td>{cr}</td><td>{cpa}</td></tr>")
    return "".join(parts) + "</table></div></details>"


def comparisons(rows):
    parts = []
    if "Название площадки" in rows[0] and "Тип площадки" not in rows[0]:
        parts.append("<p>Тип площадки отсутствует. Принадлежность к РСЯ не подтверждена.</p>")
    for field in ("Тип условия показа", "Тип устройства", "Категория запроса", "Тип стратегии", "Можно запретить площадку"):
        if field not in rows[0]:
            continue
        totals = defaultdict(lambda: [Decimal(0), 0, 0])
        for row in rows:
            stats = totals[row[field] or "Не указано"]
            for i, key in enumerate(("Расход, ₽", "Клики", "Конверсии")):
                stats[i] += Decimal(row[key].replace(",", "."))
        parts.append(f'<details><summary>{field}</summary><div style="overflow:auto"><table>'
                     '<tr><th>Сегмент</th><th>Расход ₽</th><th>Клики</th><th>CPC ₽</th><th>Конверсии</th><th>CPA ₽</th></tr>')
        for name, (cost, clicks, goals) in sorted(totals.items(), key=lambda t: -t[1][0]):
            cpc = f"{cost/clicks:.2f}" if clicks else "—"
            cpa = f"{cost/goals:.2f}" if goals else "—"
            parts.append(f"<tr><td>{escape(name)}</td><td>{cost:.2f}</td><td>{clicks:g}</td>"
                         f"<td>{cpc}</td><td>{goals:g}</td><td>{cpa}</td></tr>")
        parts.append("</table></div></details>")
    if parts:
        parts.insert(0, "<h3>Сравнение внутри кампании</h3><p>Это разные разрезы одного расхода. Не складывайте таблицы. "
                     "Сверьте качество заявок и сроки атрибуции до корректировок. CPC не показывает заданную ставку.</p>")
    return "".join(parts)


def crm_issue(counts, n, clicks):
    if (counts and counts[0] > clicks) or (n is not None and n > (counts[-1] if counts else clicks)):
        return "Сверить период, дубли и повторные заказы. Число действий превышает объём предыдущего этапа."
    if len(counts) == 3 and counts[1] > counts[2]:
        return f"Проверить срок первого контакта. Без отметки об обработке · {counts[1]-counts[2]}."
    return ""


def action_plan(raw, crm, data, unit, anomalies, checked, focus):
    orders, target, _ = data or ({}, None, {})
    cap = unit[0] * unit[1] / 100 if unit else None
    if target:
        cap = min(cap, target) if cap is not None else target
    queues = [[], [], [], []]
    for number, rows in raw.items():
        spend, clicks, events = (sum(Decimal(r[k].replace(",", ".")) for r in rows)
                                 for k in ("Расход, ₽", "Клики", "Конверсии"))
        n = int(orders[number]) if number in orders else None
        counts = crm.get(number, [])
        issue = crm_issue(counts, n, clicks)
        amount = spend
        required_orders = None
        if anomalies[number] or issue or (spend and not clicks):
            stage = 0
            task = issue or ("Разделить цели и исключить дубли событий." if anomalies[number]
                             else "Проверить списания без кликов и модель оплаты.")
            if (len(counts) == 3 and counts[0] <= clicks and counts[1] > counts[2]
                    and n is not None and n <= counts[2] and spend and cap is not None and spend > n * cap):
                task += f" По текущим оплатам сверх предела {spend - n * cap:.2f} ₽. До сверки открытых сделок не увеличивать расход."
        elif n is not None and spend and (not n or (cap is not None and spend > n * cap)):
            stage = 1
            if cap is not None:
                amount = spend - cap * n
                task = f"Сверх предела {amount:.2f} ₽ при {n} заказах. "
                if cap:
                    required_orders = int((spend / cap).to_integral_value(rounding="ROUND_CEILING"))
                    task += f"При том же расходе не хватает заказов · {required_orders - n}. "
            else:
                task = "Заказов нет. "
            task += "Сверить оплаты и задержку заказов. До сверки не увеличивать расход."
        elif not spend:
            stage, task = 3, "Сверить период и наличие показов."
        elif n is None:
            stage = 2
            task = ("Сверить цель и тестовую отправку. " if not events else "")
            task += "Сопоставить клики и заявки с оплаченными заказами CRM за тот же период."
        elif cap is None:
            stage, task = 2, "Указать целевую цену заказа или чек и маржу для оценки бюджета."
        elif spend == cap * n:
            stage, task = 1, "Достигнут предел расходов. Запаса для роста нет."
            amount = 0
        elif not checked or not events:
            stage, task = 2, "Сверить цели Директа и атрибуцию заказов в CRM до изменения расходов."
        elif spend * 120 > cap * n * 100:
            stage, task = 3, "При росте цены заказа на 20% предел будет превышен. Проверить дорогие сегменты до теста."
        else:
            stage, task = 3, "Проверить устойчивость цены заказа за сопоставимый период и согласовать предел теста."
        if counts and counts[0] and spend and n is not None and not issue and not anomalies[number] and clicks:
            leads = counts[0]
            price = f"{spend/n:.2f} ₽" if n else "нет оплат"
            task += f" По CRM заявка {spend/leads:.2f} ₽, оплаченный заказ · {price}. Оплачено {n} из {leads} заявок."
            if required_orders is not None:
                if required_orders > leads:
                    task += " Даже оплата всех текущих заявок не позволит уложиться в предел цены заказа. Проверьте стоимость привлечения и полноту CRM."
                else:
                    task += f" При этом расходе для соблюдения предела нужны оплаты по {required_orders} из {leads} заявок. Сверьте открытые сделки."
        if focus[number]:
            task += " " + " ".join(focus[number])
        queues[stage].append((amount, number, spend, task))
    blocks = ['<section id="action-plan"><h2>План действий по кампаниям</h2>',
              '<p>Сначала проверьте данные, затем отклонения от меньшего из доступных пределов по марже и цене заказа. '
              'Превышение не гарантирует экономию. Заказы CRM нельзя распределять по запросам без атрибуции.</p>']
    if not checked:
        blocks.append("<strong>До подтверждения целей отложите изменения бюджета.</strong>")
    for title, queue in zip(("Исправить данные", "Проверить расходы", "Дополнить данные", "Контроль перед тестом"), queues):
        if not queue:
            continue
        blocks.append(f"<h3>{title}</h3><ol>")
        for _, number, spend, task in sorted(queue, key=lambda x: (-x[0], x[1])):
            blocks.append(f'<li><a href="#campaign-{number}">№ {number}</a> · расход {spend:.2f} ₽. {escape(task)}</li>')
        blocks.append("</ol>")
    return "".join(blocks) + "</section>"


def render(product, data, events="", checked=False, economy=None, review=False, orders=None, unit=None, *, ai=False):
    rows = list(read_rows(data))
    if not rows:
        raise ValueError
    raw = defaultdict(list)
    anomalies = defaultdict(int)
    for row, _ in rows:
        raw[row["№ Кампании"]].append(row)
        if Decimal(row["Конверсии"].replace(",", ".")) > Decimal(row["Клики"].replace(",", ".")):
            anomalies[row["№ Кампании"]] += 1
    limits, crm = economy or ([None, None], {})
    if crm.keys() - raw.keys():
        raise InputError("В CRM указан номер кампании, которого нет в файле.")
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
    conclusions = {}
    focus = defaultdict(list)
    for (number, channel), items in groups.items():
        detail, hint = conclusion(channel, items, anomalies[number])
        conclusions[number, channel] = detail
        if hint:
            focus[number].append(hint)
    html.append(action_plan(raw, crm, orders, unit, anomalies, checked, focus))
    if orders:
        html.append(order_report(raw, orders))
    if crm or orders:
        html.append(funnel_report(raw, crm, orders, unit, checked, anomalies))
    if len(groups) > 1:
        html.append(f'<article>В отчёте несколько кампаний или каналов — {len(groups)}. '
                    'Показатели разделены по номеру и каналу. Не приписывайте общий CPA одной кампании. '
                    'Перед сложением выгрузок проверьте пересечения по номеру и датам.</article>')
    def metrics(items):
        cost, clicks, goals = (sum(x[i] for x in items) for i in (4,5,6))
        cpa = f"{cost/goals:.2f} ₽" if goals else "—"
        return f"{cost:.2f} ₽ · кликов {clicks} · конверсий {goals} · CPA {cpa}"
    linked = set()
    for (number, channel), items in groups.items():
        if number not in linked:
            html.append(f'<a id="campaign-{number}" href="#action-plan">К плану действий</a>')
            linked.add(number)
        html.append(f"<h2>{channel} · № {number}</h2><article>{metrics(items)}</article>")
        sensitivity = cpa_sensitivity(sum(x[4] for x in items), sum(x[6] for x in items), anomalies[number])
        html.append(f"<article><b>Как одно событие влияет на CPA</b><br>{sensitivity}</article>")
        if not checked:
            html.append("<strong>Цели не подтверждены. Сверьте выбранные события и дубли. CPA пока отражает только события. Запрос к ИИ не отправлен.</strong>")
        if economy:
            html.append(lead_report(raw[number], limits, crm.get(number, [])))
        html.append(comparisons(raw[number]))
        html.append(group_table(raw[number]))
        html.append(audit_trends.render(raw[number], events))
        html.append(conclusions[number, channel])
        if channel == "Поиск":
            html.append('<details><summary>Как выбрать объём трафика при ручных ставках</summary>'
                        '<p>Учитывайте нишу и экономику проекта. Ориентир средней цены клика равен '
                        'допустимому CPL, умноженному на долю кликов с уникальной заявкой. '
                        'Сначала исключите повторы звонков и форм. Ставка в аукционе может отличаться.</p>'
                        '<p>Если верхние позиции слишком дороги, согласуйте тест на более низких позициях. '
                        'Сравните цену, объём и качество заявок за сопоставимые периоды.</p></details>')
        if ai and checked:
            if len(groups) != 1:
                note = "Для ИИ выберите одну кампанию. Запрос не отправлен."
            else:
                try:
                    note = audit_model.analyze(channel, items, anomalies[number], review=review)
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
    except InputError as error:
        return 400, ('<meta charset="utf-8">' + escape(str(error)) + ' <a href="/#audit">Вернуться</a>').encode()
    except (ValueError, KeyError, IndexError, BadZipFile, InvalidOperation, ET.ParseError,
            RuntimeError, EOFError, zlib.error, LookupError, OverflowError):
        return 400, ('<meta charset="utf-8">Не удалось прочитать отчёт. Проверьте формат XLSX, один лист, '
                     'столбцы и числовые значения. Выберите выгрузку запросов или площадок РСЯ. '
                     '<a href="/#audit">Повторить</a>').encode()
