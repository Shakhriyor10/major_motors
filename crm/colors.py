"""Fixed body / interior colour palettes, so "белый", "Белая" and "oq" mean the same."""
import re

BODY_COLORS = [
    ('white', 'Белый', '#ffffff'),
    ('black', 'Чёрный', '#111111'),
    ('matte_black', 'Чёрный матовый', 'linear-gradient(135deg, #3a3a3a, #1c1c1c)'),
    ('gray', 'Серый', '#7d838a'),
    ('wet_asphalt', 'Мокрый асфальт', '#4a5059'),
    ('silver', 'Серебристый', '#c9ced3'),
    ('blue', 'Синий', '#1f4fa3'),
    ('red', 'Красный', '#c62828'),
    ('green', 'Зелёный', '#2e7d32'),
    ('brown', 'Коричневый', '#6d4c41'),
    ('beige', 'Бежевый', '#d8c3a0'),
    ('other', 'Другой', 'conic-gradient(#e53935, #fdd835, #43a047, #1e88e5, #8e24aa, #e53935)'),
]

INTERIOR_COLORS = [
    ('black', 'Чёрный', '#111111'),
    ('beige', 'Бежевый', '#d8c3a0'),
    ('brown', 'Коричневый', '#6d4c41'),
    ('gray', 'Серый', '#7d838a'),
    ('white', 'Белый', '#ffffff'),
    ('red', 'Красный', '#c62828'),
    ('blue', 'Синий', '#1f4fa3'),
    ('orange', 'Оранжевый', '#ef6c00'),
    ('other', 'Другой', 'conic-gradient(#e53935, #fdd835, #43a047, #1e88e5, #8e24aa, #e53935)'),
]

BODY_LABELS = {key: label for key, label, _ in BODY_COLORS}
INTERIOR_LABELS = {key: label for key, label, _ in INTERIOR_COLORS}

# Free-text colour words (Russian, Uzbek, English) -> palette key.
_SYNONYMS = [
    ('matte_black', r'ч[её]рн\w*\s+мат|мат\w*\s+ч[её]рн|matte?\s*black|qora\s+mat'),
    ('wet_asphalt', r'мокр\w*\s+асфальт|asfalt|asphalt'),
    ('white', r'бел|\boq\b|white|перламутр'),
    ('black', r'ч[её]рн|\bqora\b|black'),
    ('silver', r'серебр|kumush|silver'),
    ('gray', r'сер(ый|ая|ого|\b)|графит|kulrang|gr[ae]y'),
    ('blue', r'син|голуб|\bko.?k\b|blue'),
    ('red', r'красн|бордо|вишн|qizil|red'),
    ('green', r'зел[её]н|yashil|green'),
    ('brown', r'коричн|jigar|brown'),
    ('orange', r'оранж|apelsin|to.?q sariq|orange'),
    ('beige', r'беж|beige|krem'),
]


def parse_keys(value, palette_labels=None):
    keys = [key.strip() for key in (value or '').split(',') if key.strip()]
    if palette_labels is not None:
        keys = [key for key in keys if key in palette_labels]
    return list(dict.fromkeys(keys))


def clean_keys(values, palette_labels):
    """Form values -> stored "white,black" string with only known keys."""
    return ','.join(key for key in dict.fromkeys(values) if key in palette_labels)


def labels(keys, palette_labels):
    return [palette_labels[key] for key in keys if key in palette_labels]


def infer_from_text(text):
    """Best guess from the old free-text "Цвет" field."""
    text = (text or '').casefold()
    keys = [key for key, pattern in _SYNONYMS if re.search(pattern, text)]
    if 'matte_black' in keys and 'black' in keys:
        keys.remove('black')  # "чёрный матовый" is its own colour
    return keys


def describe_wish(body_keys, interior_keys):
    """"кузов белый/серый · салон бежевый" — empty when any colour is fine."""
    parts = []
    if body_keys:
        parts.append('кузов ' + '/'.join(label.lower() for label in labels(body_keys, BODY_LABELS)))
    if interior_keys:
        parts.append('салон ' + '/'.join(label.lower() for label in labels(interior_keys, INTERIOR_LABELS)))
    return ' · '.join(parts)
