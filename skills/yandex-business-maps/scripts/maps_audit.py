"""Read one explicitly identified business. No changes or model calls."""
import argparse
import json
from pathlib import Path
import sys
from urllib.request import Request, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'yandex-services/scripts'))
from check import secret, Stop

API = 'https://api.direct.yandex.com/json/v501/businesses'
FIELDS = dict(Name='Название', Rubric='Категория', Address='Адрес', Phone='Телефон',
              Urls='Сайт и соцсети', ProfileUrl='Ссылка на профиль')
MANUAL = ['Часы работы', 'Описание', 'Услуги и товары', 'Цены', 'Фото', 'Вход и маршрут',
          'Публикации', 'Истории и ссылки', 'Действующие акции', 'Отзывы и ответы',
          'Особенности категории', 'Статистика переходов и действий']


def request_profiles(cfg, params):
    headers = {'Authorization': 'Bearer '+secret(cfg['prefix']+'-direct-token'),
               'Content-Type':'application/json'}
    if cfg.get('login'):
        headers['Client-Login'] = cfg['login']
    req = Request(API, json.dumps({'method':'get','params':params}).encode(), headers)
    with build_opener(Stop).open(req, timeout=12) as res:
        return json.load(res)['result']


def branches(cfg):
    profiles = {}
    offset = 0
    for _ in range(20):
        result = request_profiles(cfg, {'FieldNames':['Id','Name','Address','IsPublished'],
                                       'Page':{'Limit':1000,'Offset':offset}})
        for row in result['Businesses']:
            profiles[row['Id']] = row
        if 'LimitedBy' not in result:
            return profiles
        if result['LimitedBy'] <= offset:
            raise ValueError
        offset = result['LimitedBy']
    raise ValueError('Уточните филиал')


def read(cfg):
    key = cfg['business_id']
    if type(key) is not int or not 0 < key < 2**63:
        raise ValueError
    params = {'SelectionCriteria': {'Ids':[key]}, 'FieldNames':['Id','IsPublished','HasOffice',*FIELDS]}
    rows = request_profiles(cfg, params)['Businesses']
    if len(rows)!=1 or rows[0]['Id']!=key:
        raise ValueError('Не подтверждён ID филиала')
    return rows[0]


def filled(value):
    if isinstance(value,dict):
        return filled(value.get('Items'))
    if isinstance(value,list):
        return any(filled(v) for v in value)
    return isinstance(value,str) and bool(value.strip())


def audit(cfg, profile=None):
    if profile is not None and profile.get('Id') != cfg.get('business_id'):
        raise ValueError
    fields = cfg.get('fields',{})
    reasons = cfg.get('not_applicable',{})
    keys = list(dict.fromkeys([*FIELDS.values(),*MANUAL,*fields,*reasons]))
    values = {label:profile[k] for k,label in FIELDS.items() if profile and k in profile}
    values.update(fields)
    tasks = {}
    for label in keys:
        if label in reasons:
            if not filled(reasons[label]) or filled(values.get(label)):
                raise ValueError
            tasks[label] = 'Неприменимо · '+reasons[label].strip()
        elif label not in values:
            tasks[label] = 'Проверить вручную'
        elif not filled(values[label]):
            tasks[label] = 'Уточнить и заполнить'
        else:
            tasks[label] = 'Есть данные · сверить актуальность'
    if profile and profile.get('HasOffice')=='NO' and not filled(values.get('Адрес')) and 'Адрес' not in reasons:
        tasks['Адрес']='Проверить формат работы без офиса. Не добавлять фиктивный адрес'
    state = (profile or {}).get('IsPublished')
    return {'Источник':'Директ и ручные сведения' if profile else 'Ручные сведения без API',
            'ID':cfg.get('business_id'),
            'Публикация':{'YES':'Опубликовано','NO':'Не опубликовано · проверить модерацию'}.get(state,'Не проверена'),
            'Доступ':'Сверить роль в Яндекс Бизнесе. Изменения отключены',
            'Поля':tasks}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('config',type=Path)
    parser.add_argument('--live',action='store_true')
    args=parser.parse_args()
    try:
        cfg=json.loads(args.config.read_text(encoding='utf-8-sig'))
        print(json.dumps(audit(cfg,read(cfg) if args.live else None),ensure_ascii=False,indent=2))
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        parser.exit(1,'Проверьте конфиг, доступ Директа и ID филиала. '+type(exc).__name__+'\n')
