"""Private operator actions. No activation or budget increase."""
import os
from html import escape
from datetime import date
from integrations.config import secret
from integrations.yandex_direct.client import YandexDirectClient
from integrations.yandex_direct.draft_campaign import ENDPOINT
from projects import Project
from launch_flow import event


def register(store, version, campaign, name, groups, prefix, source=None, key=None):
    total = sum(len(g["TextAds"]) for g in groups)
    ids = []
    for pos in range(0,total,10):
        ids.extend((source or store).get(key or version,prefix+str(pos)) or [])
    if not ids or len(ids)!=total or len(set(ids))!=total or not all(type(i)==int and i>0 for i in ids):
        raise ValueError("Неполный список объявлений")
    state=store.get("current","control") or {}
    channel="РСЯ" if source else "Поиск"
    cap=state.get("split",{}).get(channel,0)
    store.put("current","direct_"+str(campaign),dict(version=version, campaign=campaign, name=name, ids=ids,cap=cap))
    campaigns=store.get("current","direct_ids") or []
    store.put("current","direct_ids",list(dict.fromkeys(campaigns+[campaign])))
    event(store,f"Черновик №{campaign} · {total} объявлений")


def request(api, service, method, params):
    response=api.http.post(api.base_url+"/"+service,api._headers,{"method":method,"params":params})
    result=response.get("result")
    if response.get("error") or not result or result.get("LimitedBy"):
        raise ValueError("Не получен полный ответ Директа")
    return result


def action(api,service,method,ids):
    results=request(api,service,method,{"SelectionCriteria":{"Ids":ids}})[method.title()+"Results"]
    if len(results)!=len(ids) or any(row.get("Errors") or row.get("Warnings") or row.get("Id")!=idx
                                    for row,idx in zip(results,ids)):
        raise ValueError("Проверьте результат в Директе")


def inspect_campaign(api,item):
    row,=request(api,"campaigns","get",{"SelectionCriteria":{"Ids":[item["campaign"]]},
                 "FieldNames":["Id","Name","State","Status","StartDate"]})["Campaigns"]
    if row["Id"]!=item["campaign"] or row["Name"]!=item["name"]:
        raise ValueError("Не совпадают данные кампании")
    return row


def execute(store,api,item,operation):
    campaign=item["campaign"]
    if api.client_login!=store.key[0] or item!=store.get("current","direct_"+str(campaign)):
        raise ValueError("Другой кабинет или проект")
    row=inspect_campaign(api,item)
    if operation=="stop":
        if row["State"]!="SUSPENDED":
            action(api,"campaigns","suspend",[campaign])
        if inspect_campaign(api,item)["State"]!="SUSPENDED":
            raise ValueError("Остановка не подтверждена")
        event(store,f"Остановлена кампания №{campaign}")
        return "Остановка подтверждена Директом."
    state=store.get("current","control") or {}
    if operation!="moderate" or state.get("status")!="Согласовано" or state.get("version")!=item["version"]:
        raise ValueError("Нужна актуальная версия")
    if row["State"]!="SUSPENDED" or date.fromisoformat(row["StartDate"])<=date.today():
        raise ValueError("Сначала остановите кампанию и проверьте будущую дату начала")
    ads=request(api,"ads","get",{"SelectionCriteria":{"CampaignIds":[campaign]},
                "FieldNames":["Id","CampaignId","Status"]})["Ads"]
    if (not ads or len(ads)!=len(item["ids"]) or {ad["Id"] for ad in ads}!=set(item["ids"])
            or any(ad["CampaignId"]!=campaign or ad["Status"]!="DRAFT" for ad in ads)):
        raise ValueError("Изменился состав черновика")
    store.reserve("moderation-"+str(campaign))
    event(store,f"Запрос модерации №{campaign}")
    action(api,"ads","moderate",item["ids"])
    event(store,"Передано на модерацию")
    if inspect_campaign(api,item)["State"]!="SUSPENDED":
        raise ValueError("Сверьте состояние кампании")
    return "Директ принял запрос модерации. Показы остановлены."


def submit(values):
    account=values["account"]
    if account=="demo" or account!=os.getenv("CLICKISE_MODERATION_LOGIN"):
        raise ValueError
    store=Project(account,values["project"])
    item=store.get("current","direct_"+str(int(values["campaign_id"])))
    if not item or values["confirm"]!=item["name"] or values["version"]!=item["version"]:
        raise ValueError
    key="guard_"+str(item["campaign"])
    if values["operation"] in ("arm","disarm"):
        state=store.get("current","control") or {}
        rule=None
        if values["operation"]=="arm":
            limit=int(values.get("cap",""))
            if state.get("version")!=item["version"] or state.get("status")!="Согласовано" or not 0<limit<=item["cap"]:
                raise ValueError
            rule=dict(version=item["version"],campaign=item["campaign"],limit=limit)
        store.put("current",key,rule)
        note=f'№{item["campaign"]} · '+(f'Разрешён автостоп при {limit} ₽ за неделю' if rule else 'Автостоп отключён')
        event(store,note)
        return note
    api=YandexDirectClient(secret("YANDEX_DIRECT_OAUTH_TOKEN"),account,base_url=ENDPOINT)
    return execute(store,api,item,values["operation"])


def form(store):
    account,project=store.key
    if account=="demo" or account!=os.getenv("CLICKISE_MODERATION_LOGIN"):
        return ""
    html=""
    for cid in store.get("current","direct_ids") or []:
        item=store.get("current","direct_"+str(cid))
        rule=store.get("current","guard_"+str(cid))
        status=f'Разрешён до {rule["limit"]} ₽' if rule else "Отключён"
        html+=f"""<form method=post action="/moderation"><h3>Директ · №{cid}</h3>
        <input type=hidden name=account value="{escape(account)}"><input type=hidden name=project value="{escape(project)}">
        <input type=hidden name=campaign_id value="{cid}"><input type=hidden name=version value="{escape(item['version'])}">
        <label>Для действия в Директе введите точное название «{escape(item['name'])}»<input required name=confirm></label>
        <button name=operation value=stop>Остановить в Директе</button>
        <button name=operation value=moderate>Передать остановленный черновик на модерацию</button>
        <p>Автостоп в Директе · {status}. Отдельная проверка по расписанию оператора, не непрерывное наблюдение. Расход с понедельника с НДС. Только рублёвый кабинет.</p>
        <label>Лимит кампании, до {item["cap"]} ₽<input name=cap inputmode=numeric></label>
        <button name=operation value=arm>Разрешить приостановку при лимите</button>
        <button name=operation value=disarm>Отключить автостоп</button></form>"""
    return html


def guard(store,api,item,token,today):
    """One explicit scheduled check of an opted-in campaign, Monday through today."""
    from datetime import timedelta
    from performance import campaign_stats
    cid=item["campaign"]
    key=f"guard_{cid}"
    rule=store.get("current",key)
    state=store.get("current","control") or {}
    if (not rule or rule["version"]!=item["version"] or state.get("version")!=item["version"]
            or api.client_login!=store.key[0] or rule["campaign"]!=cid):
        return "Автостоп не разрешён для текущей версии."
    start=today-timedelta(days=today.weekday())
    report=campaign_stats(store.key[0],str(start),str(today),token)
    if not report or cid not in report:
        event(store,f"№{cid} · расход не подтверждён, нужна ручная сверка")
        return "Расход неизвестен."
    cost=report[cid][2]
    event(store,f"№{cid} · расход с НДС {cost} ₽ из {rule['limit']} ₽")
    if cost<rule["limit"]:
        return "В пределах лимита."
    if store.get("current","control")!=state:
        return "Условия изменились."
    store.claim(key,rule)
    event(store,f"№{cid} · запрос автоостановки, повтор запрещён до сверки")
    return execute(store,api,item,"stop")


if __name__=="__main__":
    import argparse
    from datetime import datetime
    from zoneinfo import ZoneInfo
    parser=argparse.ArgumentParser(description="Сверить недельный лимит одной разрешённой кампании")
    parser.add_argument("project")
    parser.add_argument("campaign",type=int)
    args=parser.parse_args()
    login=secret("CLICKISE_MODERATION_LOGIN")
    if login=="demo":
        raise ValueError
    store=Project(login,args.project)
    item=store.get("current","direct_"+str(args.campaign))
    token=secret("YANDEX_DIRECT_OAUTH_TOKEN")
    print(guard(store,YandexDirectClient(token,login,base_url=ENDPOINT),item,token,
                datetime.now(ZoneInfo("Europe/Moscow")).date()))
