"""Owner-entered campaign cohorts. No contacts or ad writes."""
from contextlib import closing
from sales_budget import panel
import sales_patterns
from datetime import date
from html import escape
from pathlib import Path
import json
import re
import sqlite3
from urllib.parse import parse_qs

LABELS = {
    'spent':'Расход на рекламу, ₽', 'leads':'Уникальные заявки',
    'handled':'Обработано заявок', 'quality':'Из них целевых',
    'paid':'Клиентов с первой оплатой', 'margin':'Маржа первых продаж, ₽',
    'repeats':'Повторных покупок этих клиентов', 'extra':'Маржа повторных покупок, ₽',
    'refund':'Потерянная маржа из-за возвратов, ₽'}
EXAMPLE = dict(spent=12000, leads=40, handled=35, quality=20, paid=6,
               margin=15000, repeats=2, extra=4000, refund=1000)


def analyse(v, closed):
    if any(type(v[k]) is not int or not 0<=v[k]<=10**10 for k in LABELS):
        raise ValueError
    leads,handled,good,paid = (v[k] for k in ('leads','handled','quality','paid'))
    if not paid<=good<=handled<=leads:
        raise ValueError('Проверьте последовательность от заявок до оплат.')
    if (not paid and (v['margin'] or v['repeats'])) or (not v['repeats'] and v['extra']):
        raise ValueError('Укажите подтверждённые покупки для введённой маржи.')
    if v['refund']>v['margin']+v['extra']:
        raise ValueError('Проверьте сумму потерянной маржи.')
    cost=v['spent']
    net=v['margin']+v['extra']-v['refund']-cost
    tips=[]
    if not leads:
        tips.append('Проверьте форму заявки, телефон и учёт обращений.')
    if handled<leads:
        tips.append(f'Без обработки {leads-handled}. Проверьте пропущенные обращения и время ответа.')
    if handled>good:
        tips.append(f'Нецелевых заявок {handled-good}. Сверьте причины отказов с запросами и географией.')
    if good>paid:
        tips.append(f'Целевых без оплаты {good-paid}. Проверьте сроки сделки, предложение и причины отказов.')
    if not closed or handled<leads:
        tips.append('Итог предварительный. Дождитесь обработки, оплат и возвратов.')
    elif net<=0:
        tips.append('Не увеличивать бюджет. Проверьте стоимость привлечения и маржу.')
    elif v['margin']<=cost:
        tips.append('Первые продажи сами по себе не покрывают рекламу с прибылью. Сверьте повторные покупки.')
    else:
        tips.append('Перед увеличением бюджета проверьте результат на следующем периоде.')
    def price(n):
        return f'{cost/n:.2f} ₽' if n else 'нет данных'
    return net, [f'Цена заявки — {price(leads)}',f'Цена целевой заявки — {price(good)}',
                 f'Стоимость привлечения платящего клиента — {price(paid)}',*tips]


def save(root, form):
    keys=[form[k].strip() for k in ('project','campaign','start','end')]
    if not all(re.fullmatch(r'[\w .-]{1,60}',x) for x in keys[:2]):
        raise ValueError('Укажите проект и кампанию буквами или цифрами.')
    if not date.fromisoformat(keys[2])<=date.fromisoformat(keys[3])<=date.today():
        raise ValueError('Проверьте даты периода.')
    keys[2:]=[date.fromisoformat(x).isoformat() for x in keys[2:]]
    if any(not re.fullmatch('[0-9]{1,10}',form[k]) for k in LABELS):
        raise ValueError('Введите целые неотрицательные значения.')
    values={k:int(form[k]) for k in LABELS}
    if form.get('clicks','').strip():
        if not re.fullmatch('[0-9]{1,10}',form['clicks']) or int(form['clicks'])<values['leads']:
            raise ValueError('Кликов должно быть не меньше, чем уникальных заявок после клика.')
        values['clicks']=int(form['clicks'])
    closed=form.get('closed')=='yes'
    net,tips=analyse(values,closed)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    with closing(sqlite3.connect(root/'sales.sqlite3')) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS reports(project, campaign, start, end, payload)')
        sales_patterns.setup(db)
        sales_patterns.label(db,keys[0],form)
        payload=json.dumps([values,closed])
        last=db.execute('SELECT payload FROM reports WHERE project=? AND campaign=? AND start=? AND end=? ORDER BY rowid DESC LIMIT 1',keys).fetchone()
        if last and last[0]!=payload and form.get('revise')!='yes':
            raise ValueError('За этот период уже есть отчёт. Подтвердите сохранение новой версии.')
        if not last or last[0]!=payload:
            db.execute('INSERT INTO reports VALUES(?,?,?,?,?)',keys+[payload])
        rows=db.execute('SELECT campaign,payload FROM reports WHERE project=? AND start=? AND end=? ORDER BY rowid DESC',(keys[0],*keys[2:])).fetchall()
    comparison={}
    for campaign,body in rows:
        if campaign not in comparison:
            data,done=json.loads(body)
            total,_=analyse(data,done)
            comparison[campaign]=(total,done and data['handled']==data['leads'])
    return net,tips,comparison


def page(form=None,root=None):
    root=root or Path.home()/'.local/share/aidirectolog'
    form=form or {}
    dbfile=root/'sales.sqlite3'
    history=''
    loaded=False
    if dbfile.exists():
        with closing(sqlite3.connect(dbfile)) as db:
            if form.get('open'):
                row=db.execute('SELECT project,campaign,start,end,payload FROM reports WHERE rowid=?',(form['open'],)).fetchone()
                if row:
                    values,closed=json.loads(row[4])
                    form=dict(values,project=row[0],campaign=row[1],start=row[2],end=row[3],closed='yes' if closed else '')
                    loaded=True
            options=''.join(f'<option value="{i}">№{i} · {escape(a)} · {escape(b)} · {c} — {d}</option>' for i,a,b,c,d in db.execute('SELECT rowid,project,campaign,start,end FROM reports ORDER BY rowid DESC LIMIT 100'))
            if options:
                history='<form method="post"><label>Последние 100 версий <select style="max-width:100%" name="open">'+options+'</select></label><button>Открыть отчёт</button></form>'

    if form.get('action') in ('budget','decision'):
        try:
            if not dbfile.exists():
                raise ValueError
            return ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><a href="/owner/sales">Вернуться к отчётам</a>'+panel(dbfile,form)).encode()
        except (ValueError,KeyError):
            return 'Проверьте проект и даты.'.encode()
    demo=form.get('action')=='demo' 
    result=''
    if demo:
        form=dict(EXAMPLE,project='Учебный пример',campaign='Поиск')
        net,tips=analyse(EXAMPLE,False)
        comparison={}
    elif loaded:
        net,tips=analyse(form,closed)
        comparison={}
    elif form:
        try:
            net,tips,comparison=save(root,form)
        except (ValueError,KeyError,sqlite3.IntegrityError) as err:
            result='<p role="alert">'+escape(str(err) if isinstance(err,ValueError) else 'Проверьте поля и предыдущие версии отчёта.')+'</p>'
    if form and not result:
        result='<section><strong>'+('Пример без записи' if demo else 'Сохранённая версия' if loaded else 'Отчёт сохранён')+f' · остаток {net} ₽</strong>'
        result+=''.join('<p>'+t+'</p>' for t in tips)
        if comparison:
            result+='<h2>Кампании проекта за те же даты</h2>'
            for name,(amount,done) in comparison.items():
                result+=f'<p>{escape(name)} · {amount} ₽ · '+('период закрыт' if done else 'предварительно')+'</p>'
        result+='</section>'
        if not demo:
            result+=panel(dbfile,form)
    def field(key,label,kind):
        val=escape(str(form.get(key,'')))
        return f'<label>{label}<input required type="{kind}" name="{key}" value="{val}"></label>'
    return ("""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Продажи без CRM</title><style>body{max-width:740px;margin:auto;padding:20px;background:#eff4f7;color:#152943;font:17px/1.5 system-ui}section,form{padding:18px;background:white;border-radius:14px;margin:12px 0}label{display:block;margin:10px 0}input:not([type=checkbox]){display:block;width:94%;padding:8px;font:inherit}button{background:#006556;color:white;border:0;border-radius:8px;padding:12px;font:inherit}a{color:#006556}</style>
<a href="/owner/crm">← CRM и продажи</a><h1>Продажи без CRM</h1><a href="/owner/autotarget">Подобрать тест по отчёту Поиска</a>
<form method="post"><button name="action" value="demo">Посмотреть учебный пример</button></form>
<p>Одна кампания за один период. Считайте людей по дате первой заявки. Учитывайте только их оплаты, включая более поздние. Имена и телефоны не нужны.</p>
<p>Маржа — выручка за вычетом прямых затрат до рекламы и возвратов. Остаток учитывает рекламу и потерянную маржу, но не постоянные расходы. Суммы в целых рублях.</p>"""+history+result+'<form method="post">'+
    field('project','Проект','text')+field('campaign','Кампания','text')+sales_patterns.fields(form)+field('start','Начало','date')+field('end','Конец','date')+
    field('clicks','Клики для теста на Поиске (необязательно)','number').replace(' required','')+
    ''.join(field(k,label,'number') for k,label in LABELS.items())+
    """<label><input type="checkbox" name="closed" value="yes" """+('checked' if form.get('closed')=='yes' else '')+"""> Сроки оплат и возвратов прошли</label>
<label><input type="checkbox" name="revise" value="yes"> Сохранить уточнённую версию за те же даты</label>
<button>Сохранить и разобрать</button></form></html>""").encode()


def handle(h):
    if h.command=='GET':
        return h.reply(page())
    try:
        n=int(h.headers.get('Content-Length',0))
        if not 0<n<=4096 or h.headers.get_content_type()!='application/x-www-form-urlencoded':
            raise ValueError
        fields=parse_qs(h.rfile.read(n).decode(),strict_parsing=True,max_num_fields=20)
        if not fields or any(len(v)!=1 for v in fields.values()):
            raise ValueError
    except ValueError:
        return h.send_error(400)
    return h.reply(page({k:v[0] for k,v in fields.items()}))
