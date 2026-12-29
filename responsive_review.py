"""Review actual responsive ad combinations against confirmed group constraints."""
from itertools import product
from review import fits, norm
from semantics import analyze
from draft import detect_intent
from urgency import assess


def check(niche, phrases, negatives, titles, texts, mandatory=()):
    _, rows = analyze(niche, phrases, negatives, detect_intent)
    errors = []
    if len(titles) != 7 or len(texts) != 3 or len(set(map(norm,titles))) != 7 or len(set(map(norm,texts))) != 3:
        errors.append("Для полной сборки нужны 7 разных заголовков и 3 разных текста")
    pairs = list(product(titles, texts))
    for title, text in pairs:
        if not fits(title, text) or not all(norm(x) in norm(title+' '+text) for x in mandatory):
            errors.append((title, text))
    return dict(pairs=len(pairs), errors=errors, rows=rows, demand=assess(niche, phrases)["Категория"])
