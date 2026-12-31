"""Run from any directory. Synthetic offline fixture only."""
import json, subprocess, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
batch = root/'skills/review-batch-ru/scripts/batch.py'
render = root/'skills/review-report-ru/scripts/render.py'

def run(*args, expected=0):
    p = subprocess.run([sys.executable, '-X', 'utf8', *args], capture_output=True, encoding='utf8')
    if p.returncode != expected:
        raise RuntimeError(p.stdout + p.stderr)

def put(file, value):
    file.write_text(json.dumps(value, ensure_ascii=False), encoding='utf8')

def read(file):
    return json.loads(file.read_text(encoding='utf8'))

def test_reviews():
    with tempfile.TemporaryDirectory() as temp:
        w = Path(temp)/'Пример отзывов'
        w.mkdir()
        one, two = w/'one.json', w/'two.json'
        put(one, {'reviews':[{'id':'1','text':'Чисто, но долго.'},{'id':'1','text':'Чисто, но долго.'},{'id':'2','text':'Без оценки.'}]})
        put(two, [{'text':'Очень чисто.'}])
        args = [batch, 'prepare', w, f'Компания={one}', f'Конкурент={two}']
        run(*args)
        jobs = list(w.glob('tasks-*/*.json'))
        assert len(jobs)==1
        items = read(jobs[0])
        assert len(items)==3
        labels = {'Чисто, но долго.':[['+','Чистота','Чисто'],['-','Ожидание','долго']], 'Без оценки.':[], 'Очень чисто.':[['+','Чистота','Очень чисто']]}
        answer = w/'answers/demo.json'
        put(answer, {})
        run(batch,'merge',w,expected=2)
        put(answer, {next(iter(items)):[['+','Тема','Несуществующая фраза']]})
        run(batch,'merge',w,expected=1)
        put(answer, {k:labels[v] for k,v in items.items()})
        run(batch,'merge',w)
        stats = w/'stats.json'
        x=read(stats)
        assert x['sizes']==[2,1] and x['split']==1
        assert [[n for n,qs in v] for t,v in x['data']]==[[1,1],[1,0]]
        run(*args)
        assert read(stats)==x
        put(w/'options.json',{'search':[['Тема','Заголовок','Текст']], 'rsya':[['Тема','Заголовок','Текст','Надпись','Сюжет']]})
        run(render,stats,w/'demo.html',w/'options.json')
        page=(w/'demo.html').read_text(encoding='utf8')
        assert '@@PAYLOAD@@' not in page and 'Очень чисто' not in page and 'Чистота' in page and 'Сюжет' in page

if __name__=='__main__':
    test_reviews()
    print('OK: prepare, validation, merge, cache, HTML')
