"""Interface languages: Russian (the source), Uzbek and English.

Every translation lives in ``translations.json``: ``{"русский текст": ["English", "Oʻzbekcha"]}``.
Python code marks text with ``tr`` (translated now) or ``tr_lazy`` (module level, models, choices).
Templates need no marks: ``loader.py`` translates their Russian text while loading them.
Text without a translation stays Russian. ``manage.py translations`` lists what is missing.
"""
import json
from functools import lru_cache
from pathlib import Path

from django.utils.functional import lazy
from django.utils.translation import get_language


CATALOG_PATH = Path(__file__).with_name('translations.json')
SOURCE_LANGUAGE = 'ru'
# Position of each language in a catalog entry.
CATALOG_LANGUAGES = ('en', 'uz')


@lru_cache(maxsize=1)
def catalog():
    return json.loads(CATALOG_PATH.read_text(encoding='utf-8'))


def current_language():
    language = (get_language() or SOURCE_LANGUAGE).split('-')[0]
    return language if language in CATALOG_LANGUAGES else SOURCE_LANGUAGE


def lookup(text, language):
    entry = catalog().get(text)
    if not entry or language not in CATALOG_LANGUAGES:
        return None
    return entry[CATALOG_LANGUAGES.index(language)] or None


def tr(text, *args, **params):
    """Translate text to the current language; ``{0}`` and ``{name}`` parts are filled in."""
    text = str(text)
    result = lookup(text, current_language()) or text
    return result.format(*args, **params) if args or params else result


tr_lazy = lazy(tr, str)


def plural(number, forms):
    """Word form for a number: ``forms`` is "день|дня|дней" (one, few, many)."""
    parts = tr(forms).split('|')
    if current_language() == SOURCE_LANGUAGE:
        if number % 10 == 1 and number % 100 != 11:
            return parts[0]
        if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
            return parts[1]
        return parts[2]
    return parts[0] if number == 1 else parts[-1]
