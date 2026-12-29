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
При нехватке данных задай конкретный вопрос. До 180 слов, обычный текст."""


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
    url = secret("DRAFT_CHAT_URL")
    if urlsplit(url).scheme != "https":
        raise ValueError
    response = (http or JsonHttpClient(timeout=45)).post(
        url, {"Authorization": "Bearer " + secret("DRAFT_CHAT_KEY")},
        {"model": secret("AUDIT_CHAT_MODEL", required=False) or secret("DRAFT_CHAT_MODEL"), "max_completion_tokens": 1500,
         "messages": [{"role":"system","content":PROMPT},
                      {"role":"user","content":json.dumps(data, ensure_ascii=False)}]})
    choice = response["choices"][0]
    text = choice["message"]["content"]
    if choice.get("finish_reason") != "stop" or not isinstance(text, str) or not text.strip() or len(text)>6000:
        raise ValueError
    return text.strip()
