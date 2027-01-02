"""Brief validation, per-project timing and bounded automation."""
from html import escape
from datetime import datetime, timezone
import re
import time
from ad_fields import decorate, valid

CITIES = {"казань":"43","новороссийск":"970","москва":"213","санкт-петербург":"2",
          "екатеринбург":"54","краснодар":"35","новосибирск":"65","ростов-на-дону":"39",
          "самара":"51","уфа":"172","сочи":"239","нижний новгород":"47","воронеж":"193"}
FIELDS = [("brand","Фирменный стиль · цвет, шрифт, правила, версия логотипа"),
          ("materials","Материалы бренда · описание или открытые ссылки на фото и видео"),
          ("custom","Другие условия · произвольные поля по одной строке"),
          ("audience","Аудитория · возраст, пол, интересы, устройства и ограничения")]


def region_error(city, code):
    if code and not re.fullmatch("[1-9][0-9]{0,9}",code):
        return "Некорректный ID региона. Нужен положительный числовой код."
    name = re.sub(r"^(?:город +|г\. *|г +)", "", city.strip().casefold())
    expected = CITIES.get(name)
    if expected and code and expected != code:
        return f"География и ID не совпадают. Для города {city} ожидается {expected}. Перенос заблокирован."
    if code and not expected:
        return "Город вне локального справочника. Для переноса подтвердите соответствие ID вручную."
    return ""


def enrich(draft, data):
    draft["Материалы брифа"] = {label:data.get(k,"") for k,label in FIELDS}
    benefit = " ".join(data["benefit"].split())
    if not benefit:
        return
    offer = (f'Цена — {data["price"]} ₽. ' if data["price"] else "") + benefit
    if not valid(offer,81,23) or re.search(r'[<>]|https?://',offer,re.I):
        draft["До запуска"].append("Сократите преимущество и проверьте его содержание. Оно не добавлено в объявления.")
        return
    for group in draft["Сегменты по намерению · гипотезы"]:
        group["Предложение"] = offer
    for ad in draft["Варианты объявлений"]:
        original = ad["Текст"].removeprefix(f'Цена — {data["price"]} ₽. ')
        text = offer.rstrip(".")+". "+original
        ad["Текст"] = text if valid(text,81,23) else offer
        decorate(ad,draft["Регион"])


def event(store, action, seconds=0):
    key = "current"
    now = int(time.time())
    journal = store.get(key,"worklog") or {"start":now-seconds,"manual":0,"events":[]}
    journal["manual"] += seconds
    journal["events"].append({"utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
                              "action":action,"seconds":seconds,"elapsed":max(0,now-journal["start"])})
    if action=="Передано на модерацию":
        journal.setdefault("moderation_seconds",journal["events"][-1]["elapsed"])
    store.put(key,"worklog",journal)
    return journal


def controls(store, version, budget, values, changes):
    state = store.get("current","control") or {}
    if state.get("version") != version:
        state = dict(version=version, mode="review", status="Проверка", limit=budget,
                     **({"spent":state["spent"]} if "spent" in state else {}))

    note = values.get("work_note","")[:250]
    seconds = values.get("work_seconds","0") or "0"
    seconds = int(seconds) if re.fullmatch(r"[0-9]{1,5}",seconds) and int(seconds)<=86400 else 0
    action = values.get("control","")
    log = "Обновление брифа" if changes else "Проверка материалов"
    raw=values.get("actual_spend","")
    invalid=False
    if raw:
        if re.fullmatch(r"[0-9]{1,10}",raw):
            state["spent"]=int(raw)
        else:
            invalid=True
    if action:
        if values.get("control_version") != version:
            log = "Версия изменилась. Действие отменено, согласуйте новую версию."
        elif action=="auto":
            state["mode"]="auto"
            log="Разрешена автоматическая блокировка при достижении лимита"
        elif action=="review":
            state["mode"]="review"
            log="Автоматизация отключена"
        elif action=="stop":
            state["status"]="Стоп"
            log="Передача заблокирована вручную"
        elif action=="approve" and state.get("spent",0)<budget:
            state["status"]="Согласовано"
            log="Материалы согласованы для подготовки черновика"
        elif action=="reject":
            state["status"]="Доработка"
            log="Отклонено, передача заблокирована"
        elif action=="check":
            raw=values.get("actual_spend","")
            if re.fullmatch(r"[0-9]{1,10}",raw):
                state["spent"]=int(raw)
                log=f"Сверка расхода {raw} ₽"
            else:
                state["status"]="Сверить расход"
                log="Введите расход целым числом"
    if invalid:
        state["status"]="Сверить расход"
        log="Недопустимый расход. Согласование отменено."
    if state.get("spent",0)>=budget:
        state["status"]="Стоп" if state["mode"]=="auto" else "Лимит исчерпан"
        log="Лимит исчерпан, новые расходы запрещены"
    if changes:
        log+=" · "+" ".join(changes)
    journal=event(store,log+(" · "+note if note else ""),seconds)
    return state,journal


def panel(state,journal):
    rows="".join(f'<li>{e["utc"][:19]} UTC · {escape(e["action"])} · {e["seconds"]} с</li>' for e in reversed(journal["events"][-20:]))
    mode="Автостоп" if state["mode"]=="auto" else "С подтверждением"
    return f"""<section id="control"><h2>Контроль передачи</h2><p>{mode} · {state["status"]} · расход {state.get("spent","нет данных")} / {state["limit"]} ₽</p>
<p>Правило проверяет введённый расход при пересчёте. Блокирует дальнейшую передачу из проекта. Уже работающие кампании в Директе этим экраном не останавливаются.</p>
<input form="campaign" type=hidden name=control_version value="{state['version']}">
<label>Расход за неделю, ₽<input form="campaign" type=number min=0 name=actual_spend></label>
{''.join(f'<button form="campaign" formaction="/#control" name=control value="{k}">{v}</button> ' for k,v in [('check','Проверить расход'),('auto','Автоблокировка передачи'),('review','Ручная проверка передачи'),('approve','Согласовать'),('reject','На доработку'),('stop','Остановить передачу')])}
<p>Прошло с первого брифа {journal['events'][-1]['elapsed']} с · ручная работа {journal['manual']} с</p>
<details open><summary>Журнал · последние 20 записей</summary><ol>{rows}</ol></details></section>"""


TIMER = """<fieldset><legend>Ручная работа</legend>
<label>Что меняете<input name=work_note maxlength=250></label>
<label>Секунды работы с последней отправки<input id=workSeconds name=work_seconds type=number min=0 max=86400 value=0></label>
<button type=button id=workToggle>Начать отсчёт</button>
<p>Таймер считает время активной вкладки после первого ввода. При сборке запись попадёт в журнал проекта. Перед экспортом завершите отсчёт.</p></fieldset>
<script>
(()=>{let on=false;const b=document.getElementById('workToggle'),s=document.getElementById('workSeconds'),f=document.getElementById('campaign');
function set(v){on=v;b.textContent=v?'Пауза':'Начать отсчёт'}
b.onclick=()=>set(!on);f.addEventListener('input',e=>{if(e.target!==s)set(true)},{once:true});
setInterval(()=>{if(on&&!document.hidden)s.value=Math.min(86400,Number(s.value)+1)},1000);
f.addEventListener('submit',e=>{set(false);if(e.submitter?.getAttribute('formaction')==='/export')setTimeout(()=>{s.value=0},100)})})();
</script>"""
