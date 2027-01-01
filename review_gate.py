"""Local evidence and period checks. Never write to an ad account."""
from datetime import date
from html import escape
import re
from ad_fields import valid

FIELDS = [
    ('proof','Проверка преимущества · статус | услуга | регион | филиал | источник или причина | действует до ГГГГ-ММ-ДД | условие. Статусы — Подтверждено, Подтверждено с условиями, Требует уточнения, Опровергнуто. Без записи действует личное подтверждение в поле преимущества.'),
    ('branch_name','Филиал для проверки условий (если один, укажите «основной»)'),
    ('price_scope','Прошлый тест цены · услуга | регион | сегмент. Без совпадения результат не применяется.'),
    ('angles','Гипотезы в порядке приоритета · потребность | подтверждённая выгода | действие, по строке. Варианты для обсуждения.'),
    ('test_min','Минимальный бюджет одной гипотезы за неделю, ₽'),
    ('economy','Один период · реклама | API | часы | ₽ в час | заявки | оплаты | маржа с заказа до рекламы в ₽. Целые числа через |'),
    ('baseline','Предыдущий сопоставимый период · те же семь чисел'),
    ('check_result','Для сравнения введите «сверено», если оплаты дозрели, периоды равны, спрос, сезонность, сайт, звонки, цели, отдел продаж и пересечения кампаний проверены и меняли один фактор. Иначе укажите помеху.'),
    ('other_terms','Фразы других кампаний этого клиента по одной на строку для сверки пересечений'),
]


def parts(raw):
    return [s.strip() for s in raw.split('|')]


def period(raw):
    cells = parts(raw)
    if len(cells)!=7 or not all(re.fullmatch('[0-9]{1,10}',s) for s in cells):
        raise ValueError('Для экономики нужны семь целых неотрицательных чисел.')
    ads, api, hours, rate, leads, orders, margin = map(int,cells)
    if orders>leads:
        raise ValueError('Для сравнения учитывайте одну первую оплату на заявку.')
    cost = ads + api + hours*rate
    return cost, leads, orders, orders*margin-cost


def review(v):
    notes=[]
    offer=v.get('benefit','').strip()
    if v.get('proof'):
        fields=parts(v['proof'])
        if len(fields)!=7:
            raise ValueError('Заполните семь полей проверки преимущества. Для пустого условия поставьте прочерк.')
        status,service,geo,branch,src,end,condition=fields
        if status in ('Опровергнуто','Требует уточнения'):
            raise ValueError(f'{status}. Уберите преимущество и запись проверки перед сборкой. Уточните у клиента действующие условия. Причина — {src}')
        if status not in ('Подтверждено','Подтверждено с условиями') or not src or src=='-' or not offer:
            raise ValueError('Проверьте статус, преимущество и источник.')
        if not branch or [service,geo,branch]!=[v.get(k,'').strip() for k in ('niche','geography','branch_name')]:
            raise ValueError('Подтверждение относится к другой услуге, территории или филиалу.')
        try:
            expired=date.fromisoformat(end)<date.today()
        except ValueError:
            raise ValueError('Укажите дату окончания подтверждения ГГГГ-ММ-ДД.') from None
        if expired:
            raise ValueError('Подтверждение истекло. Повторно сверьте условия и страницу.')
        if status=='Подтверждено с условиями':
            if condition in ('','-'):
                raise ValueError('Укажите ограничение для объявления.')
            offer=offer.rstrip('.')+'. '+condition
        elif condition not in ('','-'):
            raise ValueError('Для ограничения нужен статус «Подтверждено с условиями».')
        if not valid(offer,81,23) or re.search(r'[<>]|https?://',offer,re.I):
            raise ValueError('Сократите преимущество, сохранив ограничения.')
        if v.get("price") and v.get("price_mode","all")!="off" and v.get("price_type","fixed")=="fixed":
            if not valid(f'Цена — {v["price"]} ₽. '+offer,81,23):
                raise ValueError('Цена и преимущество вместе слишком длинные. Сократите текст или отключите вставку цены.')
        notes.append(f'{status} · {branch} до {end}. Сверьте страницу с источником перед запуском.')
    if v.get('angles'):
        rows=[]
        for line in v['angles'].splitlines():
            if not line.strip():
                continue
            row=parts(line)
            if len(row)!=3 or not all(row):
                raise ValueError('В каждой гипотезе нужны потребность, выгода и действие.')
            if row[0].casefold() not in [r[0].casefold() for r in rows]:
                rows.append(row)
        minimum=v.get('test_min','')
        if not re.fullmatch('[1-9][0-9]{0,8}',minimum):
            raise ValueError('Укажите бюджет теста одной гипотезы.')
        count=min(3,int(re.sub(r'\D','',v.get('budget','')) or 0)//int(minimum))
        for i,row in enumerate(rows):
            notes.append(('На проверку' if i<count else 'В резерв')+' · '+' → '.join(row))
    def terms(k):
        return {' '.join(t.casefold().replace('ё','е').split()) for t in v.get(k,'').splitlines() if t.strip()}
    overlap=terms('phrases') & terms('other_terms')
    if overlap:
        notes.append('Совпали фразы — '+', '.join(sorted(overlap))+'. Сверьте общий прирост оплат по клиенту.')
    if v.get('economy'):
        cost,leads,orders,net=period(v['economy'])
        cpl=f'{cost/leads:.2f} ₽' if leads else 'нет заявок'
        notes.append(f'Все расходы {cost} ₽ · CPL {cpl} · остаток маржи {net} ₽.')
        if v.get('baseline'):
            old=period(v['baseline'])
            if overlap or v.get('check_result','').casefold()!='сверено' or min(leads,old[1])<30 or min(orders,old[2])<5:
                notes.append('Вывод отложен. Проверьте помехи и объём данных (ориентир от 30 заявок и 5 оплат в каждом периоде).')
            else:
                delta=net-old[3]
                action='Обсудить откат' if delta<0 or net<0 else 'Продолжить наблюдение без увеличения бюджета'
                notes.append(f'Изменение остатка {delta:+} ₽. {action}. Причинность не установлена.')
    elif v.get('baseline'):
        raise ValueError('Добавьте текущий период для сравнения.')
    return offer,notes


def panel(draft):
    return ''.join('<p>'+escape(t)+'</p>' for t in draft.get('Проверка решений',[]))
