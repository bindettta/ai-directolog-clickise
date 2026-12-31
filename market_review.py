"""Private, opt-in Keys.so reports and local comparison of supplied evidence."""
import json
import preflight
import competitor_analysis
import maps_reviews
import pagespeed
from urllib.parse import urlsplit
import review_log
from html import escape
import re
from urllib.parse import urlencode, parse_qsl
from urllib.request import build_opener, Request
from integrations.config import secret
from performance import NoRedirect

ROUTES = {'rivals':('concurents','cnt'), 'ads':('ads','keyscnt')}


def domain(value):
    name=value.strip().lower().encode('idna').decode()
    if len(name)>253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}',name):
        raise ValueError
    return name


def fetch(kind,site,region):
    route,metric=ROUTES[kind]
    if not re.fullmatch('[a-z0-9_-]{1,40}',region):
        raise ValueError
    query=urlencode(dict(domain=domain(site),base=region,page=1,per_page=25,sort=metric+'|desc'))
    req=Request('https://api.keys.so/report/simple/context/'+route+'?'+query,
                headers={'X-Keyso-TOKEN':secret('KEYSO_TOKEN')})
    with build_opener(NoRedirect).open(req,timeout=12) as res:
        data=json.loads(res.read(2000000))['data']
    if not isinstance(data,list):
        raise ValueError
    return data[:25]


def ranked(rows,site):
    found={}
    for row in rows:
        name=domain(row['name'])
        key=name.removeprefix('www.')
        count=int(str(row['cnt']))
        if count>0 and key!=site.removeprefix('www.') and (key not in found or count>found[key][1]):
            found[key]=(name,count)
    return sorted(found.values(),key=lambda x:(-x[1],x[0]))


def rivals(rows,site):
    return [f'{name} · общих ключей {count}' for name,count in ranked(rows,site)[:10]]


def research(data, paid):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date

    site = domain(data['site'])
    region = data.get('region','').strip()
    if paid:
        if data.get('batch_consent') != 'yes' or not secret('KEYSO_TOKEN',False):
            return ['Нужны ключ и отдельное согласие на пакет Keys.so. Запросы не отправлены.']
        if not re.fullmatch('[a-z0-9_-]{1,40}',region):
            return ['Укажите код региональной базы Keys.so.']
        try:
            rows = fetch('rivals',site,region)
        except Exception:
            return ['Не удалось получить конкурентов Keys.so. Проверьте лимит перед повтором.']
    else:
        rows = []
        for line in data.get('manual','').splitlines():
            if line.strip():
                parts = line.split()
                if len(parts)>2:
                    raise ValueError
                rows.append(dict(name=parts[0],cnt=parts[1] if len(parts)==2 else 1))
    try:
        candidates = ranked(rows,site)[:3]
    except (KeyError,ValueError,TypeError,AttributeError):
        return ['Проверьте ответ Keys.so и лимит перед повтором.'] if paid else ['Укажите домен и при желании число общих ключей через пробел.']
    if not candidates:
        return ['Нет других доменов. Укажите конкурентов вручную по одному в строке или проверьте регион.']
    lines = [f'Сайт клиента {site}. Кандидатов {len(candidates)}. Сверьте регион, услугу и филиалы. HTML не показывает видимость на первом экране.']
    stamp = str(date.today())
    batch = {}
    own = data.get('landing','').strip()
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = {name:pool.submit(preflight.inspect_site,dict(website=f'https://{name}/'),'market',include_text=True)
                 for name in [site]+[n for n,_ in candidates]}
        ads_by_site = {n:pool.submit(fetch,'ads',n,region) for n,_ in candidates} if paid else {}
        for name,job in pages.items():
            try:
                page = job.result()
                text = page.get('text','')[:1200]
                if not text:
                    raise ValueError
            except Exception:
                lines.append(f'{name} · HTML недоступен или пуст. Проверьте конечный адрес вручную.')
                continue
            lines.extend(f'{name} · {issue}' for issue in page['Замечания'])
            if name == site:
                own = own or text
                lines.append('Сайт клиента · '+text[:250])
            else:
                lines.extend(attach(batch,name,'сайт',f'https://{name}/ {stamp}',[text],notify=False))
        for name,count in candidates:
            if paid:
                lines.append(f'{name} · общих ключей {count} · база {region}')
                try:
                    texts = list(dict.fromkeys(' '.join(str(r.get(k) or '') for k in ('header','txt')).strip()
                                               for r in ads_by_site[name].result()))
                    texts = [t[:350] for t in texts if t][:5]
                    if not texts:
                        raise ValueError
                    lines.extend(attach(batch,name,'keys.so',f'{name} {region} {stamp}',texts,notify=False))
                except Exception:
                    lines.append(f'{name} · нет доступных объявлений. Проверьте выборку и лимит.')
    evidence = batch.get('evidence','')
    lines.extend(competitor_analysis.compare(evidence,own))
    combined = '\n'.join(dict.fromkeys((data.get('evidence','')+'\n'+evidence).strip().splitlines()))
    if len(urlencode(dict(data,evidence=combined)))<=90000:
        data['evidence']=combined
    else:
        lines.append('Поле наблюдений заполнено. Новый отчёт показан отдельно.')
    return lines


def markers(text):
    patterns={'цена':r'₽|руб\b|рубл','гарантия':r'гарант','срок':r'\d+\s*(?:дн|час|минут|день)',
              'доставка':r'достав','скидка':r'скидк|\d+\s*%', 'расчёт':r'рассчит|расч[её]т'}
    return {k for k,v in patterns.items() if re.search(v,text,re.I)}


def ads(rows):
    texts=list(dict.fromkeys(' '.join(str(r.get(k) or '') for k in ('header','txt')).strip()
                             for r in rows))
    texts=[t for t in texts if t]
    if not texts:
        return []
    sets=[markers(t) for t in texts]
    return [f'Разных текстов в выборке — {len(texts)}']+[
        f'{key} · упоминаний в {sum(key in s for s in sets)} из {len(sets)} текстов'
        for key in sorted(set().union(*sets))]+['Проверьте вручную, какие условия вы тоже можете подтвердить. Частота упоминаний не показывает продажи.']


def attach(data, name, source, ref, texts, *, notify=True):
    def clean(value):
        return ' '.join(value.replace('|',' ').split())
    name = data.get('rival','').strip() or name
    extra = [f'{clean(name)} | {source} | {clean(ref)} | {clean(t)}' for t in texts if clean(t)]
    previous = data.get('evidence','').strip().splitlines()
    combined = '\n'.join(dict.fromkeys(previous + extra))
    if len(urlencode(dict(data,evidence=combined))) > 90000:
        return ['Для добавления результата сократите выборку.']
    if extra:
        data['evidence'] = combined
        if notify:
            return ['Добавлено в поле сравнения. Проверьте фрагменты и нажмите «Разобрать без API».']
    return []


def inspect(data):
    site = preflight.inspect_site(dict(website=data['url'],benefit=data.get('promise','')), 'market',include_text=True)
    if 'Ошибка' in site:
        return [site['Ошибка']]
    lines=['Проверен исходный HTML. Видимость на первом экране требует ручной проверки.',*site['Замечания'],site['Вручную']]
    if site['Цены для сверки']:
        lines.append('Цены на странице · '+', '.join(site['Цены для сверки']))
    if data.get('rival','').strip():
        lines.extend(attach(data,'','сайт',data['url'],[site['text'][:1500]]))
    if site['text'] and data.get('ad'):
        lines.extend(local(dict(ad=data['ad'],landing=site['text'])))
    return lines


def local(data):
    data={k:data.get(k,'') for k in FIELDS}
    lines=competitor_analysis.compare(data["evidence"],data["landing"])
    if data['manual'].strip():
        pairs=[]
        for line in data['manual'].splitlines():
            if line.strip():
                parts=line.split()
                if len(parts)==1:
                    domain(parts[0])
                    continue
                name,count=parts
                pairs.append(dict(name=name,cnt=count))
        lines+=rivals(pairs,domain(data['site']) if data['site'] else '')
    if data['texts'].strip():
        lines+=ads([dict(txt=t) for t in data['texts'].splitlines()])
    ad,landing=data['ad'],data['landing']
    if ad and landing:
        gap=markers(ad)-markers(landing)
        lines.append('Не нашли на странице упоминания — '+', '.join(sorted(gap)) if gap else
                     'Явных пропусков по словарю нет. Сверьте фактические цены и условия.')
        if not re.search('заказ|заявк|позвон|рассчит|запис|купить|оставить',landing,re.I):
            lines.append('Проверьте, виден ли призыв к действию и работает ли форма.')
        variable='подтверждение условия «'+sorted(gap)[0]+'» на первом экране' if gap else 'текст кнопки на первом экране'
        if 'цена' in gap:
            variable='цену и условия из объявления на первом экране'
            lines.append('Вариант B. Добавьте возле кнопки фактическую цену и условия из объявления после проверки актуальности.')
        elif not gap:
            lines.append('Вариант B. Если форма выдаёт расчёт, замените общую надпись кнопки на «Получить расчёт».')
        lines.append('A/B-тест. A — текущая страница. B — изменить только '+variable+
                     '. Гипотеза — снизится цена квалифицированной заявки. Разделите трафик случайно, сохраните аудиторию и ставки. Заранее задайте объём выборки, срок и лимит. При исчерпании лимита остановите тест. Сверьте CRM после задержки.')
    if data['metrics'].strip():
        scores=[]
        reference=None
        for i,line in enumerate(data['metrics'].strip().splitlines()):
            views,clicks,cost,leads=line.replace(',','.').split()
            v,c,n=int(views),int(clicks),int(leads)
            spend=float(cost)
            if not (0<=n<=c<=v<=10**12 and v and 0<=spend<=10**12):
                raise ValueError
            unit=f'{spend/n:.2f} ₽' if n else 'нет заявок'
            cr=f'{100*n/c:.2f}%' if c else 'нет кликов'
            if i==0:
                reference=(spend,n)
            elif n and all(reference) and spend:
                delta=100*((spend*reference[1])/(n*reference[0])-1)
                scores.append(f'Вариант {i+1} к контролю 1 · изменение цены квалифицированной заявки {delta:+.1f}% при {n} против {reference[1]} заявок.')
            elif i:
                scores.append(f'Вариант {i+1} · сравнение с контролем невозможно без расходов и заявок в обеих группах.')
            scores.append(f'{i+1}. CTR {100*c/v:.2f}% · конверсия {cr} · цена квалифицированной заявки {unit}')
        lines.extend(scores+['Сравнивайте при одинаковых условиях. Высокий CTR сам по себе не определяет победителя.'])
    if any(data.get(k) for k in ('judged','correct','danger')):
        total,good,bad=[int(data[k]) for k in ('judged','correct','danger')]
        if not (0<total<=100000 and min(good,bad)>=0 and good+bad<=total):
            raise ValueError
        lines.append(f'Ручная оценка ИИ · верно {good}/{total} ({100*good/total:.1f}%) · опасных {bad} · прочих {total-good-bad}.')
        if bad:
            lines.append('Разберите опасные советы со специалистом до применения.')
    return lines


FIELDS=dict(site='Домен без https://',region='Код базы Keys.so для нужного региона, например msk',
            manual='Конкуренты вручную · домен и общие ключи через пробел, по одному в строке',
            texts='Объявления конкурентов по одному в строке',ad='Ваше объявление',
            landing='Текст первого экрана посадочной страницы, включая кнопку',
            rival='Конкурент и филиал для добавления результатов проверок в сравнение (необязательно)',
            evidence='Компания и филиал | источник | ссылка или ID с датой | цитата или наблюдение',
            url='Конечная публичная HTTPS-ссылка без параметров',promise='Обещание из объявления для точной сверки',metrics='Первая строка — контроль. Креативы по строкам · показы, клики, расход в рублях, квалифицированные заявки через пробел',
            judged='Проверено рекомендаций ИИ',correct='Верных',danger='Опасных среди неверных')


def render(data,lines):
    from owner_dashboard import STYLE
    try:
        enabled=bool(secret('KEYSO_TOKEN',False))
    except OSError:
        enabled=False
    out=[f'<meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}',
         'input,textarea{width:100%;padding:8px;box-sizing:border-box;font:inherit}label{display:block;margin:12px 0}main{overflow-wrap:anywhere}</style>',
         '<a href="/owner/">Кабинет</a> <a href="/owner/week">План недели</a><h1>Конкуренты и проверка рекламы</h1>']
    if lines:
        out.append('<main><h2>Разбор</h2>'+''.join('<p>'+escape(t)+'</p>' for t in lines)+'</main>')
    out.append('<main><form method=post><button hidden name=action value=local>Локально</button><h2>Keys.so · контекстная реклама</h2><p>Для поиска конкурентов укажите свой сайт. Для разбора объявлений введите домен конкурента. Общие запросы не гарантируют совпадения услуг и региона. Уточните базу перед запросом.</p>')
    for k,label in FIELDS.items():
        value=escape(data.get(k,''))
        field=f'<textarea name="{k}">{value}</textarea>' if k in ('manual','texts','ad','landing','metrics','evidence') else f'<input name="{k}" value="{value}">'
        out.append(f'<label>{label}{field}</label>')
        if k=='manual':
            out.append('<h2>Сравнение с конкурентами</h2><p>Проверим главную страницу клиента и до трёх других сайтов по HTTPS. Укажите домены по одному в строке выше. Число общих ключей для этой кнопки необязательно. Без чисел берём первые три домена по алфавиту.</p><button name=action value=sites>Сравнить сайты без Keys.so</button>')
            if enabled:
                out.append('<p>Автопоиск по домену клиента и региону вместо ручного списка. До 4 запросов Keys.so по тарифу: поиск и объявления трёх конкурентов. До пяти текстов на домен. Также загрузим главные страницы.</p><label><input type=checkbox style="width:auto" name=batch_consent value=yes>Разрешаю до 4 запросов Keys.so</label><button name=action value=research>Найти и сравнить конкурентов</button>')
        if k=='evidence':
            out.append(maps_reviews.form(data.get('maps_summary','')))
            out.append('<p>Одна строка на наблюдение. Источники: '+', '.join(competitor_analysis.SOURCES)+
                       '. Пример: Сервис Юг | отзыв | №15 от 12.12 | Выбрал по рекомендации друга.</p>'
                       '<p>Используйте одинаковую подпись для одной точки. Если указан конкурент, проверки ниже добавят фрагмент HTML или замеры. Для Keys.so используйте кнопку объявлений выше. Данные не сохраняются после закрытия формы.</p>'
                       '<a href="/owner/insights#reviews">Импорт отзывов</a> <button name=action value=local>Сравнить без API</button>')
        if k=='promise':
            out.append('<p>Кнопка обращается к указанному сайту. Будут проверены заголовок, форма, кнопки, цены и текст объявления. Остальные поля остаются в кабинете.</p><button name=action value=inspect>Проверить HTML и предложить тест</button>')
            out.append('<p>Два запроса Google PageSpeed, только публичный адрес без параметров.</p><button name=action value=speed>Передать URL в Google и проверить телефон и компьютер</button>')
        if k=='region':
            if enabled:
                out.append('<p>Каждая кнопка отправит только домен и базу в Keys.so. Один запрос по тарифу, до 25 строк. Показываем до 10 конкурентов.</p><label><input style="width:auto" type=checkbox name=consent value=yes>Разрешаю запрос по тарифу Keys.so</label><button name=action value=rivals>Запросить конкурентов</button> <button name=action value=ads>Разобрать объявления домена</button>')
            else:
                out.append('<aside>Нет ключа Keys.so. Администратор может настроить KEYSO_TOKEN_FILE на сервере. Ниже доступен ручной режим.</aside>')
            out.append('<h2>Локальный разбор</h2><p>Заполняйте только нужные разделы. Без персональных данных. Для A/B-гипотезы нужны объявление и текст страницы.</p>')
    out.append('<button name=action value=local>Разобрать без API</button></form></main>')
    out.append(review_log.panel())
    return ''.join(out).encode()


def handle(handler):
    data={}
    lines=[]
    if handler.command=='POST':
        try:
            size=int(handler.headers.get('Content-Length',0))
            if handler.headers.get('X-Maps-Import')=='1':
                return maps_reviews.upload(handler,size)
            if not 0<size<=100000:
                raise ValueError
            data=dict(parse_qsl(handler.rfile.read(size).decode(),keep_blank_values=True,max_num_fields=24))
            kind=data['action']
            if kind=='grade':
                if review_log.save(data):
                    handler.send_response(303)
                    handler.send_header('Location','/owner/market')
                    return handler.end_headers()
                lines=['Этот совет уже оценён в проекте для данной модели. Повтор не учтён.']
            elif kind in ('sites','research'):
                lines=research(data,kind=='research')
            elif kind=='inspect':
                lines=inspect(data)
            elif kind=='speed':
                url=data['url']
                parsed=urlsplit(url)
                if parsed.scheme!='https' or parsed.query or parsed.fragment or not parsed.hostname or parsed.netloc!=parsed.hostname or chr(92) in url:
                    raise ValueError
                host=domain(parsed.hostname)
                if len(url)>250 or any(ch.isspace() for ch in url):
                    raise ValueError
                report=pagespeed.check(url,'market')
                for device in ('mobile','desktop'):
                    row=report[device]
                    lines.append(device+' · '+(json.dumps(row,ensure_ascii=False) if isinstance(row,dict) else row))
                if data.get('rival','').strip():
                    lines+=attach(data,host,'pagespeed',url,list(lines))
            elif kind=='local':
                lines=local(data)
            else:
                if data.get('consent')!='yes':
                    return handler.reply(render(data,['Подтвердите расход лимита Keys.so. Запрос не отправлен.']))
                site=domain(data['site'])
                rows=fetch(kind,site,data['region'])
                lines=rivals(rows,site) if kind=='rivals' else ads(rows)
                if kind=='ads' and data.get('rival','').strip():
                    lines+=attach(data,site,'keys.so',site+' '+data['region'],
                                  [' '.join(str(r.get(k) or '') for k in ('header','txt')) for r in rows])
                if lines:
                    lines.insert(0,f"Keys.so · {site} · {data['region']} · выборка {len(rows)} строк")
        except Exception:
            if data.get('action')=='speed':
                return handler.reply(render(data,['Проверьте публичный HTTPS-адрес без параметров и доступность PageSpeed.']))
            lines=['Не удалось выполнить запрос. Проверьте домен, базу, доступ и лимиты Keys.so. Повтор может расходовать лимит.' if data.get('action') in ROUTES else 'Сверьте число полей в строках и числовые значения.']
        if not lines:
            lines=['Нет данных для сравнения. Проверьте выборку и заполненные поля.']
    handler.reply(render(data,lines))
