"""Conservative lexical review only. Never rewrite a Yandex expression."""
import re


def tokens(value):
    return frozenset(re.findall(r"\w+", value.casefold().replace("ё", "е")))


def masks(phrases):
    return [(raw, words) for raw in phrases if (words := tokens(raw))]


def intersections(term, rules):
    words = tokens(term)
    return [raw for raw, mask in rules if mask <= words]


def group_overlaps(active, limit=30):
    """Show one more specific example per broad term and destination."""
    index, examples = {}, []
    for phrase, group in active.items():
        words = tokens(phrase)
        for word in words:
            index.setdefault(word, {})[phrase] = (group, words)
    for phrase, group in active.items():
        words = tokens(phrase)
        if not words:
            continue
        candidates = min((index[w] for w in sorted(words)), key=len)
        seen = set()
        for other, (target, more) in candidates.items():
            if target != group and target not in seen and words < more:
                examples.append(f"«{phrase}» ({group}) → «{other}» ({target})")
                seen.add(target)
                if len(examples) >= limit:
                    return examples
    return examples
