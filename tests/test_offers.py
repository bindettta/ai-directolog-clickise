from pathlib import Path
import runpy,copy
o=runpy.run_path(str(Path(__file__).resolve().parents[1]/'skills/review-report-ru/scripts/offers.py'))
s=dict(split=6,data=[[str(i),[[i,['текст']]]] for i in range(1,7)])
top=[r['topic'] for r in o['rank'](s)]
assert top==list('65432')
ctx={'sources':{'A':'Есть своя лаборатория для протезов'}}
raw=dict(motives={k:'проверено' for k in top},search=[['тема','Тест','Пример']],rsya=[],evidence=dict(search=[dict(topic='6',benefit='своя лаборатория',service='услуга',facts=[['A','Есть своя лаборатория']])]))
assert set(o['check'](s,raw,ctx))=={'search','rsya'}
for i in range(5):
 r=copy.deepcopy(raw)
 if i==0:r['motives'].pop('6')
 if i==1:r['search']*=2;r['evidence']['search']*=2
 if i==2:r['evidence']['search'][0]['facts'][0][1]='Придуманное условие акции'
 if i==3:r['search'][0][1]='All-on-4 и All-on-6'
 if i==4:r['evidence']['search'][0]['topic']='другое'
 try:o['check'](s,r,ctx)
 except ValueError:pass
 else:raise AssertionError(i)
print('Ad plan and evidence OK')
