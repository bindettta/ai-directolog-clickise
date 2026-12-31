"""Reproducible campaign comparisons using integer kopecks for thresholds."""
from decimal import Decimal
from html import escape
import re

FIELDS=dict(before='Расход до, ₽', previous='Заявки до', spend='Расход сейчас, ₽',
            current='Заявки сейчас', limit='Лимит текущего периода, ₽',
            pending='Сколько полных дней осталось до учёта отложенных заявок')


def fields():
    return ('<details><summary>Сравнить расходы и заявки</summary><p>Заполните все шесть полей за сопоставимые периоды. Берите уникальные заявки CRM. Если учёт завершён, укажите 0 дней. При запросе совета модель получит расчёт.</p>'
            + ''.join(f'<label>{label}<input name="{key}" inputmode="decimal" maxlength=14></label>' for key,label in FIELDS.items())
            + '<p>По желанию заполните все три поля за тот же период и по той же атрибуции. Если затрат нет, впишите 0. ДРР учитывает только Директ, ROMI — весь маркетинг.</p>'
            + ''.join(f'<label>{label}<input name="{key}" inputmode="decimal" maxlength=14></label>' for key,label in EXTRA.items())
            + '<button formnovalidate name=action value=calculate>Посчитать без ИИ</button></details>')


def calculate(data):
    values=[]
    for key in FIELDS:
        value=data.get(key,'').strip().replace(',','.')
        money=key in ('before','spend','limit')
        if not re.fullmatch(r'[0-9]{1,10}(?:\.[0-9]{1,2})?' if money else r'[0-9]{1,8}',value):
            raise ValueError
        values.append(int(Decimal(value)*100) if money else int(value))
    before,previous,spend,current,limit,pending=values
    def rub(n,count=1):
        return f'{Decimal(n)/(100*count):.2f} ₽'
    def unit(n,count):
        return rub(n,count) if count else 'нет заявок, цена не определена'
    lines=[f'Расход {rub(before)} → {rub(spend)}. Заявки {previous} → {current}.']
    if spend>limit:
        percent=f' ({Decimal(spend-limit)*100/limit:+.1f}%)' if limit else ''
        lines.append(f'Лимит {rub(limit)} превышен на {rub(spend-limit)}{percent}. Сверить списания и не согласовывать новые расходы до разбора.')
    elif spend==limit:
        lines.append(f'Лимит {rub(limit)} исчерпан. Дополнительные расходы требуют согласования.')
    else:
        lines.append(f'До лимита {rub(limit)} осталось {rub(limit-spend)}. Это не рекомендация потратить остаток.')
    change=''
    if before and previous and current:
        change=f' ({(Decimal(spend*previous)/(before*current)-1)*100:+.1f}%)'
    lines.append(f'CPL {unit(before,previous)} → {unit(spend,current)}{change}.')
    if pending:
        lines.append(f'Осталось дней до завершения учёта — {pending}. Оценка CPL предварительная. Повторить сверку CRM после задержки.')
        if spend:
            lines.append('При том же расходе, если учтутся поздние заявки, +1 даст CPL '+rub(spend,current+1)+', +2 дадут '+rub(spend,current+2)+'. Это сценарии, не прогноз.')
    if previous and before and spend:
        required=(spend*previous+before-1)//before
        if required>current:
            lines.append(f'Для возврата к прежнему CPL при этом расходе нужно минимум {required} заявок, ещё {required-current}.')
    if (previous and not before) or (current and not spend):
        lines.append('Есть заявки при нулевом расходе. Сверить источники и периоды.')
    if any(data.get(k) for k in EXTRA):
        lines.extend(economics(data,spend))
    return lines


def render(lines):
    return '<main><h2>Проверенные расчёты</h2>'+''.join('<p>'+escape(line)+'</p>' for line in lines)+'</main>'


EXTRA=dict(revenue='Выручка от рекламы за вычетом возвратов, ₽',
           variable='Переменные затраты по этим продажам без маркетинга, ₽',
           other='Прочий маркетинг без расхода Директа, ₽')


def economics(data,spend):
    def amount(k):
        raw=data.get(k,'').strip().replace(',','.')
        if not re.fullmatch(r'[0-9]{1,10}(?:\.[0-9]{1,2})?',raw):
            raise ValueError
        return Decimal(raw)
    revenue,variable,other=map(amount,EXTRA)
    ad=Decimal(spend)/100
    marketing=ad+other
    margin=revenue-variable
    net=margin-marketing
    def pct(a,b):
        return f'{100*a/b:.2f}%' if b else 'не определено'
    return [f'Маржинальный доход до маркетинга {margin:.2f} ₽ · маржинальность {pct(margin,revenue)}.',
            f'ДРР по Директу {pct(ad,revenue)}. Все расходы на маркетинг {marketing:.2f} ₽.',
            f'После маркетинга остаётся {net:.2f} ₽ · ROMI {pct(net,marketing)}.',
            'Постоянные расходы и налоги не учтены. При задержке продаж оценка предварительная.']
