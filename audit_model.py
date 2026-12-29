"""Optional aggregate-only analysis. Never serialize workbook strings."""
import json
from urllib.parse import urlsplit
from integrations.config import secret
from integrations.http import JsonHttpClient

SEGMENTS = {"Свой бренд", "Конкуренты", "Информационный", "Коммерческий",
            "Общий тематический", "Околоцелевой", "Возможно нецелевой",
            "Запрос скрыт", "Уточнить связь", "Фраза", "Условие подбора аудитории"}
PROMPT = """Ты аналитик и стратег Яндекс Директа. Заверши планом действий по приоритету. На русском языке дай до трёх приоритетных
гипотез по агрегатам одной кампании. Для каждой укажи наблюдение из данных,
возможную причину, проверку и критерий решения. Различай Поиск и РСЯ.
Не выдумывай факты, бизнес, цели, периоды или нормативы. Конверсии не равны
уникальным лидам. Не суммируй пересекающиеся показатели. Не обещай экономию,
не предлагай отключения без проверки, не утверждай, что что-то изменено.
Агрегаты не показывают динамику. Не объясняй разницу перезапуском, аукционом
или стратегией без истории. Для Поиска проверь состав трафика, CPC и CR отдельно.
При ручных ставках выбирай объём трафика по нише и экономике. Если верхние позиции
дороги, предложи тест ниже. Ориентир среднего CPC = допустимый CPL × доля кликов
с уникальной заявкой. Не подставляй события вместо заявок и не выдавай CPC за ставку.
Не исключай категорию целиком по названию. При малом числе событий предложи наблюдение.
При выполнении целей допустимо сохранить настройки. Для теста укажи одну переменную,
критерий остановки и согласование с владельцем. При нехватке данных задай конкретный вопрос. До 180 слов, обычный текст."""


def analyze(channel, items, anomalies, http=None):
    segments = {}
    for _, _, group, _, cost, clicks, goals, *_ in items:
        label = group if group in SEGMENTS else "Прочее"
        stats = segments.setdefault(label, dict(рубли=0, клики=0, конверсии=0))
        stats["рубли"] += cost
        stats["клики"] += clicks
        stats["конверсии"] += goals
    for stats in segments.values():
        stats["рубли"] = str(round(stats["рубли"], 2))
    data = {"канал": channel, "сегменты": segments, "строк с конверсиями сверх кликов": anomalies}
    return complete(PROMPT, data, http)


def complete(prompt, data, http=None):
    url = secret("DRAFT_CHAT_URL")
    if urlsplit(url).scheme != "https":
        raise ValueError
    response = (http or JsonHttpClient(timeout=45)).post(
        url, {"Authorization": "Bearer " + secret("DRAFT_CHAT_KEY")},
        {"model": secret("AUDIT_CHAT_MODEL", required=False) or secret("DRAFT_CHAT_MODEL"), "max_completion_tokens": 1500,
         "messages": [{"role":"system","content":prompt},
                      {"role":"user","content":json.dumps(data, ensure_ascii=False)}]})
    choice = response["choices"][0]
    text = choice["message"]["content"]
    if choice.get("finish_reason") != "stop" or not isinstance(text, str) or not text.strip() or len(text)>6000:
        raise ValueError
    return text.strip()
