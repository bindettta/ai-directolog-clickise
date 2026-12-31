"""Owner-only summaries for the supplied Maps collector, without model calls."""
import json
import re
from collections import Counter
from competitor_analysis import TOPICS, choice
from review_import import normalize


def report(blob):
    obj = json.loads(blob.decode('utf-8-sig'))
    orgs = obj['organizations'] if obj.get('schema') == 'reviews-batch/1' else [obj]
    if not isinstance(orgs,list) or not 1 <= len(orgs) <= 5:
        raise ValueError
    lines, evidence, branches = [], [], set()
    def clean(value):
        return ' '.join(str(value).replace('|',' ').split())
    for org in orgs:
        branch = str(org.get('branch','')).strip()
        if org.get('schema') != 'reviews/3' or not re.fullmatch('[0-9]{1,24}',branch) or branch in branches:
            raise ValueError
        branches.add(branch)
        label = clean(org.get('name') or 'Филиал')[:60]+' №'+branch
        data = normalize([dict(org,name=label,branch='',address='')],'')
        lines.append(data['notes'][0]+' · '+clean(org.get('address','')))
        rows = data['rows']
        scores = [int(r[1]) for r in rows if r[1]]
        rating = f'{sum(scores)/len(scores):.2f} из 5 по {len(scores)} оценкам' if scores else 'нет оценок'
        lines.append(f'Текстов {len(rows)} · среднее по выгрузке {rating} · оценок 1–2: {sum(s<=2 for s in scores)}')
        topics = Counter()
        reasons = 0
        for i,(_,score,text,day) in enumerate(rows,1):
            topics.update(k for k,v in TOPICS.items() if re.search(v,text,re.I))
            if match := choice(text):
                reasons += 1
                if reasons <= 3:
                    ref = f'{branch} / текст {i} / {day or "без даты"}'
                    quote = clean(text[max(0,match.start()-35):match.end()+140])
                    evidence.append(f'{label} | карты | {ref} | {quote}')
        lines.append('Упоминания по текстам · '+(', '.join(f'{k} {v}/{len(rows)}' for k,v in topics.most_common()) or 'нет'))
        lines.append(f'Возможных объяснений выбора {reasons}. Перенесено до трёх примеров. Сверьте контекст.')
    return dict(lines=lines,evidence=evidence)


def upload(handler,size):
    try:
        if not 0 < size <= 8*1024**2:
            raise ValueError
        data = report(handler.rfile.read(size))
    except (ValueError,TypeError,AttributeError,KeyError,RecursionError):
        return handler.reply(b'{}',422)
    return handler.reply(json.dumps(data).replace('<',r'\u003c').encode())


def form(summary):
    from html import escape
    return FORM.replace('<!--summary-->',escape(summary)).replace('<details>', '<details open>' if summary else '<details>',1)


FORM = """<details><summary>Яндекс Карты · сравнить до пяти филиалов</summary>
<p>В расширении «Сбор отзывов» 0.5.12 выберите карточки и общий период, запустите сбор и сохраните JSON. Выберите его здесь для разбора без ИИ. Используйте обезличенную выгрузку.</p>
<input type=file id=mapsFile accept=".json"><label>Сводка по загруженному файлу<textarea id=mapsReport name=maps_summary rows=8 readonly><!--summary--></textarea></label><p id=mapsStatus role=status></p>
<p>Средняя оценка выгрузки может отличаться от рейтинга Карт. Частичные периоды не ранжируйте. Проверьте цитаты в поле выше. Чтобы объединить их с сайтом, задайте одинаковую подпись компании и номера филиала.</p></details>
<script>
document.getElementById('mapsFile').onchange=async function(){
 const file=this.files[0], note=document.getElementById('mapsStatus'), summary=document.getElementById('mapsReport'), box=document.querySelector('[name=evidence]');
 if(!file)return;
 if(file.size>8388608){note.textContent='Выберите JSON до 8 МБ.';return}
 this.disabled=true;note.textContent='Проверяю выгрузку…';
 try{
 const res=await fetch('/owner/market',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Maps-Import':'1'},body:file});
 if(!res.ok)throw Error();
 const data=await res.json();
 summary.value=data.lines.join('\\n');
 const merged=[...new Set([...box.value.split(/\\r?\\n/),...data.evidence])].filter(Boolean).join('\\n');
 const fields=new URLSearchParams(new FormData(box.form));fields.set('evidence',merged);
 if(fields.toString().length>90000){note.textContent+='\\nПоле заполнено. Новые цитаты не добавлены.';return}
 box.value=merged;
 note.textContent='Сводка готова. Фрагментов в выгрузке · '+data.evidence.length+'. Проверьте прежние наблюдения перед сравнением.';
 }catch(e){note.textContent='Проверьте файл расширения, номера филиалов и доступ в кабинет.'}
 finally{this.disabled=false;this.value=''}
};
</script>"""
