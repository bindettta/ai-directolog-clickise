"""Owner-only, read-only Yandex directory and manual Maps review."""
from html import escape
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from urllib.parse import parse_qsl
from owner_dashboard import STYLE

spec = spec_from_file_location('business_profiles', Path(__file__).parent/'skills/yandex-business-maps/scripts/maps_audit.py')
maps = module_from_spec(spec)
spec.loader.exec_module(maps)

METRICS = ['Звонки','Маршруты','Переходы на сайт','Заказы CRM']
EXTRA = ['Проверенная услуга и её польза','Условия реальной акции','Срок акции','Замечание из отзыва без личных данных']
LABELS = [*maps.FIELDS.values(),*maps.MANUAL]
HEAD = f'''<!doctype html><html lang="ru"><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Яндекс Бизнес · Карты</title><style>{STYLE}
input,select,textarea{{display:block;width:100%;padding:10px;font:inherit;border:1px solid #ccc;border-radius:8px}}
label{{display:block;margin:10px 0}}article{{overflow-wrap:anywhere;min-width:0}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:10px}}main{{overflow-wrap:anywhere}}summary{{cursor:pointer;font-weight:bold}}.warn{{color:#93440e}}small{{margin-bottom:12px}}</style>
<nav><a href="/owner/center">Центр управления</a><a href="/owner/insights#reviews">Отзывы и конкуренты</a><a href="/owner/week">План недели</a></nav>
<h1>Яндекс Бизнес и Карты</h1>
<p>Чтение через Директ. Публикация, изменение карточек и запуск рекламы отключены.</p>
<main><form method=post><button name=action value=list>Загрузить организации</button></form>
<details><summary>Как получить доступ</summary><p>Попросите владельца выбрать организацию или филиал в Яндекс Бизнесе, открыть «Доступы» и назначить согласованный Яндекс ID представителем. Проверьте роль в кабинете. Доступ к рекламе проверяется отдельно.</p>
<a href="https://yandex.ru/support/business-priority/ru/manage/accesses">Справка Яндекса</a></details></main>'''


def config(folder):
    login = (folder/'aidirectolog-login').read_text().strip()
    if not login or not login.isascii() or any(c.isspace() for c in login):
        raise ValueError
    return dict(prefix='yandex',login=login)


def directory(cfg):
    rows = maps.branches(cfg)
    if not rows:
        return '<aside>Директ не вернул профилей. Сверьте логин и привязку организации.</aside>'
    cards = []
    for key,r in rows.items():
        name = escape(r.get('Name') or 'Без названия')
        address = escape(r.get('Address') or 'Адрес не указан')
        state = 'Опубликовано' if r.get('IsPublished')=='YES' else 'Проверить публикацию'
        cards.append(f'<article><small>№ {int(key)} · {state}</small><b>{name}</b><p>{address}</p><form method=post><input type=hidden name=id value="{int(key)}"><button name=action value=open>Проверить филиал</button></form></article>')
    return '<aside>Видимость в Директе не подтверждает права представителя.</aside><div class=grid>'+''.join(cards)+'</div>'


def profile(cfg, key):
    if key not in maps.branches(cfg):
        raise ValueError
    return maps.read(dict(cfg,business_id=key))


def form(row=None):
    row = row or {}
    fields=[]
    for i,(key,label) in enumerate([*maps.FIELDS.items(),*((None,t) for t in maps.MANUAL)]):
        value=row.get(key)
        if isinstance(value,dict):
            value=', '.join(value.get('Items') or [])
        fields.append(f'<label>{label}<input maxlength=600 name=f{i} value="{escape(value or "")}"></label>')
    for i,label in enumerate(EXTRA):
        fields.append(f'<label>{label}<input maxlength=600 name=e{i}></label>')
    metrics=''.join(f'<label>{label} · {period}<input type=number min=0 max=999999999 name=m{i}{j}></label>'
                    for i,label in enumerate(METRICS) for j,period in enumerate(('до','после')))
    key=row.get('Id','')
    title='Ручная проверка' if not row else f'Филиал № {int(key)} · '+escape(row.get('Name') or '')
    status = ('Опубликовано' if row.get('IsPublished')=='YES' else 'Проверить публикацию') if row else 'Без обращения к Яндексу'
    return f'''<main><h2>{title}</h2><p>{status}</p><form method=post><input type=hidden name=id value="{key}">
    <p>Проверьте значения. Пустое поле без данных API останется непроверенным. Знак «-» означает проверенное пустое поле. Для неприменимых укажите «н/п причина».</p>
    <div class=grid>{''.join(fields)}</div>
    <label>Дополнительные поля категории, каждое с новой строки в формате название = значение<textarea name=extra maxlength=3000></textarea></label>
    <details><summary>Сравнение с конкурентами</summary><p>Для сопоставимых услуг укажите название, цену в рублях и рейтинг через |. Первая строка — ваш филиал, затем до четырёх конкурентов. Проверьте состав услуги и период.</p>
    <textarea name=peers maxlength=1500 placeholder="Наш филиал | 1200 | 4,7"></textarea></details>
    <details><summary>Динамика за два равных периода</summary><p>Введите данные вручную за одинаковые полные периоды. Ноль и отсутствие данных учитываются отдельно.</p><div class=grid>{metrics}</div></details>
    <small>Данные формы не сохраняются после закрытия. Сохраните результат через печать в PDF.</small>
    <button name=action value=audit>Собрать аудит и черновики</button></form></main>'''


def result(data, row=None):
    row=row or {}
    fields={}
    reasons={}
    def add(label,value):
        if value.startswith('н/п '):
            reasons[label]=value[4:].strip()
        elif value:
            fields[label]='' if value=='-' else value
    for i,label in enumerate(LABELS):
        add(label,data.get(f'f{i}',''))
    for line in data.get('extra','').splitlines():
        if line.strip():
            key,sep,val=line.partition('=')
            key=key.strip()
            if not sep or not key or key in LABELS or key in fields or key in reasons:
                raise ValueError
            add(key,val.strip() or '-')
    audit=maps.audit(dict(business_id=row.get('Id'),fields=fields,not_applicable=reasons),row or None)
    title=fields.get('Название') or row.get('Name') or 'Ручная проверка'
    out=[f"<main><h2>{escape(title)} · {escape(str(row.get('Id','')))}</h2><p>{audit['Источник']} · {audit['Публикация']}</p>"]
    tasks=audit['Поля']
    for heading,match in [('Заполнить','Уточнить'),('Проверить','Проверить'),('Сверить актуальность','Есть данные'),('Исключения','Неприменимо')]:
        items=[f'<li>{escape(k)} — {escape(v)}</li>' for k,v in tasks.items() if v.startswith(match)]
        if items:
            out.append(f'<h3>{heading} · {len(items)}</h3><ul>'+''.join(items)+'</ul>')
    out.append('</main><main><h2>Действия и продажи</h2><div class=grid>')
    for i,label in enumerate(METRICS):
        numbers=[data.get(f'm{i}{j}','') for j in (0,1)]
        if any(s and (not s.isdecimal() or len(s)>9) for s in numbers):
            raise ValueError
        a,b=[int(x) if x else None for x in numbers]
        line='Нет пары для сравнения'
        if None not in (a,b):
            line=f'{a} → {b} ({b-a:+d})'+(f' · {(b-a)/a:+.1%}' if a else '')
        out.append(f'<article>{label}<b>{line}</b></article>')
    out.append('</div><p>Маршруты и звонки могут пересекаться. Заказы сверяйте по CRM.</p></main>')
    if data.get('peers'):
        peers=[]
        for line in data['peers'].splitlines():
            if not line.strip():
                continue
            name,price,rating=[x.strip() for x in line.split('|')]
            rating=float(rating.replace(',','.'))
            if not name or not price.isdecimal() or not 0<int(price)<10**10 or not 1<=rating<=5:
                raise ValueError
            peers.append((name,int(price),rating))
        if not 2<=len(peers)<=5 or len({p[0].casefold() for p in peers})!=len(peers):
            raise ValueError
        name,price,rating=peers[0]
        out.append(f'<main><h2>Сравнение · {escape(name)}</h2><p>Ваша цена {price} ₽ · рейтинг {rating:g}. Разница конкурентов с вашим филиалом по введённым данным.</p>')
        for other,value,stars in peers[1:]:
            out.append(f'<p>{escape(other)} · {value} ₽ ({value-price:+d} ₽) · рейтинг {stars:g} ({stars-rating:+.2f})</p>')
        out.append('<p>Перед выводами проверьте число отзывов и комплектацию услуги.</p></main>')
    benefit,promo,end,issue=[escape(data.get(f'e{i}','')) for i in range(4)]
    out.append('<main><h2>Черновики для согласования</h2>')
    if benefit:
        out.append(f'<h3>Публикация</h3><p>{escape(title)}. {benefit}. Уточните детали в карточке организации.</p><h3>История</h3><p>{benefit}. Кнопка «Подробнее». Сверьте посадочную страницу и UTM.</p>')
    if promo and end:
        out.append(f'<h3>Акция</h3><p>{promo}. Срок действия — {end}. Проверьте даты перед размещением.</p>')
    if issue:
        out.append(f'<h3>Ответ на отзыв</h3><p>Спасибо, что обратили наше внимание на этот вопрос. Уточните, пожалуйста, дату визита в личном сообщении, чтобы мы могли проверить детали.</p><small>Тема для проверки · {issue}</small>')
    if not (benefit or issue or (promo and end)):
        out.append('<p>Добавьте проверенную пользу услуги, условия и срок акции или замечание из отзыва.</p>')
    return ''.join(out)+'</main><p><a href="/owner/business">Новая проверка</a></p>'


def handle(h,folder):
    if h.command=='GET':
        return h.reply((HEAD+form()).encode())
    try:
        size=int(h.headers.get('Content-Length',0))
        if not 0<size<=131072:
            raise ValueError
        data={k:v.strip() for k,v in parse_qsl(h.rfile.read(size).decode(),max_num_fields=50)}
        if data['action']=='list':
            body=directory(config(folder))
        else:
            row=profile(config(folder),int(data['id'])) if data.get('id') else None
            if data['action']=='open' and row:
                body=form(row)
            elif data['action']=='audit':
                body=result(data,row)
            else:
                raise ValueError
        return h.reply((HEAD+body).encode())
    except (ValueError,TypeError,KeyError,OSError,AttributeError):
        return h.reply((HEAD+'<aside>Проверьте ID, значения полей и доступ Директа. Вернитесь назад для исправления.</aside>').encode(),400)
