"""Build Telegram drafts locally. No network or message delivery."""
import html, json, re, sys
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlsplit

def money(n):
    return format(n.quantize(Decimal('1'),rounding=ROUND_HALF_UP),',f').replace(',',' ')+' ₽'

def amount(x):
    v=Decimal(str(x))
    if not v.is_finite() or v<0: raise ValueError('Проверьте сумму')
    return v

def metric(label,count,spend):
    if count is None:return label+' — данных пока нет'
    if type(count) is not int or count<0:raise ValueError('Проверьте число результатов')
    return label+' — '+str(count)+(' по '+money(spend/count) if count else '')

def compose(r):
    spend=amount(r['spend'])
    period=r['period'].strip()
    if not period:raise ValueError('Укажите период')
    head='**'+period+'** · Расход '+money(spend)
    if r.get('budget') is not None:head+=' из '+money(amount(r['budget']))
    metrics=r['metrics']
    if not metrics:raise ValueError('Укажите результат или null')
    lines=[metric(k,v,spend) for k,v in metrics.items()]
    return '\n\n'.join([head,'\n'.join(lines)]+[p.strip() for p in r.get('paragraphs',[]) if p.strip()])

def build(data):
    week,month=data.get('week'),data.get('month')
    if not week and not month:raise ValueError('Нужен week или month')
    tabs=[];cards=[];messages={};demo=data.get('demo') is True
    for key,r,title,ident in [('week',week,'За неделю','m24'),('month',month,'За месяц','m25')]:
        if not r:continue
        if 'message' in r and 'metrics' in r:raise ValueError('Выберите текст или расчёт')
        msg=r['message'].strip() if 'message' in r else compose(r)
        if not msg: raise ValueError('Пустое сообщение')
        link=r.get('url',data.get('url',''))
        if link:
            parsed=urlsplit(link)
            if parsed.scheme!='https' or not parsed.hostname or parsed.username or any(c.isspace() for c in link):
                raise ValueError('Проверьте ссылку HTTPS')
        elif demo:link='[ссылка на статистику проекта]'
        if not demo and '[ссылка на статистику проекта]' in msg:raise ValueError('Замените заглушку')
        if link:msg+='\n\nПодробности — '+link+('.' if demo and link.startswith('[') else '')
        plain=msg.replace('**','')
        if len(plain)>4096:raise ValueError('Сократите сообщение')
        messages[key]=plain
        rich=re.sub(r'\*\*([^\n]+?)\*\*',r'<b>\1</b>',html.escape(msg))
        if link:
            clean=html.escape(link)
            tag='<span class="link">'+clean+'</span>' if link.startswith('[') else '<a class="link" href="'+clean+'" rel="noreferrer">'+clean+'</a>'
            before,sep,after=rich.rpartition(clean)
            if sep:rich=before+tag+after
        tabs.append('<button aria-pressed="'+('false' if cards else 'true')+'">'+title+'</button>')
        cards.append('<article id="'+ident+'" '+('hidden' if cards else '')+'><div class="bubble"><div class="sender">Команда рекламы</div><div class="text">'+rich+'</div><time>10:00</time></div></article>')
    page=(Path(__file__).resolve().parents[1]/'assets/telegram.html').read_text('utf8')
    parts={'TABS':''.join(tabs),'CARDS':''.join(cards),'LABEL':html.escape(data['project'])+(' · Условные данные' if demo else ''),'FOOTER':'Перед отправкой замените текст в квадратных скобках ссылкой на статистику проекта.' if demo else 'Черновик для проверки ответственным сотрудником.'}
    return re.sub(r'@@([A-Z]+)@@',lambda m:parts[m[1]],page),messages

if __name__=='__main__':
    source,dest=sys.argv[1:]
    page,msg=build(json.loads(Path(source).read_text('utf-8-sig')))
    out=Path(dest);out.mkdir(parents=True,exist_ok=True)
    for k,v in msg.items():(out/(k+'.txt')).write_text(v,'utf8')
    (out/'telegram.html').write_text(page,'utf8')
    print(', '.join([k+'.txt' for k in msg]+['telegram.html']))
