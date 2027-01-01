"""Anonymous one-to-one experiment exports. Money remains exact until display."""
import csv
import re
from decimal import Decimal

AUDIENCE = 'Участник;Кампания;Категория;Расход'
OUTCOMES = 'Участник;Заявка;Качественная;Продажа;Маржа;Возврат'


class ImportIssue(ValueError):
    pass


def numbers(fields):
    result = []
    for i, value in enumerate(fields):
        money = i in (0,4,5)
        pattern = r'[0-9]{1,12}([.,][0-9]{1,2})?' if money else r'[0-9]{1,12}'
        if not re.fullmatch(pattern, value):
            raise ImportIssue('Проверьте числа. Для денег допустимо до двух знаков после запятой.')
        result.append(Decimal(value.replace(',', '.')) if money else int(value))
    return result


def read_rows(raw, header):
    reader = csv.reader(raw.strip().lstrip('\ufeff').splitlines(), delimiter=';', strict=True)
    titles = header.split(';')
    if next(reader,None) != titles:
        raise ImportIssue('Ожидается заголовок «'+header+'».')
    for row in reader:
        if len(row)!=len(titles) or not row[0].strip():
            raise ImportIssue(f'Проверьте код и число полей в строке {reader.line_num}.')
        row[0]=row[0].strip()
        yield row


def join(audience, outcomes):
    sales = {}
    for uid,*values in read_rows(outcomes,OUTCOMES):
        if uid in sales:
            raise ImportIssue('Повтор кода в CRM. Соберите одну строку на участника.')
        sales[uid]=values
    seen=set()
    for row in read_rows(audience,AUDIENCE):
        uid=row[0]
        if uid in seen:
            raise ImportIssue('Участник повторяется в аудитории.')
        seen.add(uid)
        if uid not in sales:
            raise ImportIssue('Для части аудитории нет строки CRM. Подтвердите нулевые результаты явно.')
        yield row+sales.pop(uid)
    if sales:
        raise ImportIssue(f'Лишних кодов в CRM вне аудитории эксперимента — {len(sales)}.')
