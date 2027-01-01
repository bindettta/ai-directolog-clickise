"""Owner-reviewed search experiments. Never launch or edit ads."""
from ab_patterns import AUTO, clean, summaries, label
from ab_csv import ImportIssue

IDEAS = {
    'Ключевые фразы': ('Текущий набор фраз','Только фразы с явным намерением заказать','Доля целевых обращений может вырасти при сужении семантики.'),
    AUTO: ('Целевые + Узкие','Целевые','Проверить, окупаются ли узкие запросы при неизменных объявлениях.'),
    'Объявление': ('Текущий заголовок','Заголовок с указанием района обслуживания','Уточнение географии может отсечь обращения из других районов.'),
    'Предложение': ('Текущие условия','Фиксированная цена пакета вместо цены от','Понятная итоговая цена может повысить долю оплат. Согласуйте цену и проверьте маржу.'),
    'Посадочная страница': ('Текущая форма','Та же форма без необязательных полей','Упрощение формы может увеличить число обращений без потери качества.')
}


def generate(data, rows):
    niche=clean(data.get('niche'),80).casefold()
    project=clean(data.get('project'),80).casefold()
    if not niche or not project:
        raise ImportIssue('Укажите нишу и код проекта.')
    fields=('cost','clicks','leads','handled','good','paid','cpl','limit','lag')
    if any(type(data.get(k)) is not int or not 0<=data[k]<=10**10 for k in fields):
        raise ImportIssue('Заполните все поля целыми неотрицательными числами.')
    cost,clicks,leads,handled,good,paid,cpl,limit,lag=(data[k] for k in fields)
    if not paid<=good<=handled<=leads<=clicks or not cpl or lag>365:
        raise ImportIssue('Проверьте последовательность от кликов до оплат, стоимость заявки и срок до 365 дней.')
    checks=[f'{n*cpl} ₽ — {msg}' for n,msg in [(2,'проверить аналитику и трафик'),(3,'разобрать причины и предложить правки'),(5,'рассмотреть паузу и пересмотр гипотезы')]]
    blocks=[]
    if data.get('verified') is not True:
        blocks.append('Проверьте цели, звонки и передачу обращений.')
    if handled<leads:
        blocks.append(f'Сначала обработайте оставшиеся заявки — {leads-handled}.')
    if data.get('mature') is not True:
        blocks.append('Дождитесь оплат и возвратов за исходный период.')
    if not clicks:
        blocks.append('Нет кликов. Проверьте показы, ставки и сбор данных.')
    if not leads and cost>=2*cpl:
        blocks.append('Без заявок. '+checks[2 if cost>=5*cpl else 1 if cost>=3*cpl else 0])
    if limit<10*cpl:
        blocks.append(f'Для ориентира в 10 заявок не хватает {10*cpl-limit} ₽. Лимит не повышается.')
    if not leads or cost>leads*cpl:
        order=['Посадочная страница','Ключевые фразы','Объявление',AUTO,'Предложение']
        why=f'Кликов {clicks}, заявок {leads}. '+(f'Цена заявки {cost/leads:.2f} ₽ при цели {cpl} ₽.' if leads else 'Проверьте путь от клика до формы.')
    elif leads-good>=good:
        order=['Ключевые фразы',AUTO,'Объявление','Посадочная страница','Предложение']
        why=f'Из {leads} заявок целевых {good}. Сверьте причины отказов.'
    elif paid*2<good:
        order=['Предложение','Посадочная страница','Объявление','Ключевые фразы',AUTO]
        why=f'Оплат {paid} из {good} целевых обращений. Проверьте работу отдела продаж до смены условий.'
    else:
        order=['Объявление','Предложение',AUTO,'Ключевые фразы','Посадочная страница']
        why='Явного узкого места по этим правилам нет. Начните с проверки заголовка.'
    records=[r for r in rows if r.get('niche','').casefold()==niche and r.get('single') is True]
    seen={(r['kind'],tuple(sorted(label(r,k) for k in 'AB'))) for r in records if r['project'].casefold()==project}
    evidence={}
    for s in summaries(records):
        wins=s['wins1']+s['wins2']
        if wins>=5 and s['projects']>=2 and max(s['wins1'],s['wins2'])>=.7*(wins+s['unknown']):
            pair=(s['first'],s['second'])
            if (s['kind'],pair) not in seen and s['kind']!=AUTO:
                best=pair[0] if s['wins1']>s['wins2'] else pair[1]
                evidence.setdefault(s['kind'],(pair[1] if best==pair[0] else pair[0],best,
                    f'В этой нише B выигрывал в {max(s["wins1"],s["wins2"])} из {wins+s["unknown"]} раундов. Проверьте применимость обоих вариантов.'))
    ideas=[]
    for kind in order:
        a,b,reason=evidence.get(kind,IDEAS[kind])
        if (kind,tuple(sorted((a,b)))) in seen:
            continue
        ideas.append(dict(kind=kind,a=a,b=b,reason=reason))
    if not ideas:
        blocks.append('Все доступные пары уже проверялись. Сформулируйте новый вариант.')
    budget=0 if blocks else min(limit,20*cpl)
    return dict(why=why,blocks=blocks,checks=checks,ideas=ideas[:3],budget=budget-budget%2,days=14,lag=lag)
