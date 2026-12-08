"""Search helpers shared by every page with a search box.

SQLite's built-in LIKE ignores case only for Latin letters, so "иван" never
found "Иван". On SQLite connections LIKE is replaced with a Python version that
ignores case for every alphabet, which fixes every ``icontains`` lookup at once.
"""
import re
from functools import lru_cache

from django.db.backends.signals import connection_created
from django.db.models import Q


@lru_cache(maxsize=256)
def _like_regex(pattern, escape):
    parts = []
    chars = iter(pattern)
    for char in chars:
        if escape and char == escape:
            parts.append(re.escape(next(chars, '')))
        elif char == '%':
            parts.append('.*')
        elif char == '_':
            parts.append('.')
        else:
            parts.append(re.escape(char))
    return re.compile(''.join(parts), re.IGNORECASE | re.DOTALL)


def _like(pattern, value, escape=None):
    if pattern is None or value is None:
        return None
    return _like_regex(str(pattern), escape).fullmatch(str(value)) is not None


def _register_like(sender, connection, **kwargs):
    if connection.vendor == 'sqlite':
        connection.connection.create_function('like', 2, _like, deterministic=True)
        connection.connection.create_function('like', 3, _like, deterministic=True)


def connect_signals():
    connection_created.connect(_register_like, dispatch_uid='crm_unicode_like')


def phone_q(field, query):
    """Match a phone however it was typed: "90 123 45 67" finds "+998 90-123-45-67"."""
    digits = re.sub(r'\D', '', query)
    if len(digits) < 3 or len(digits) < len(re.sub(r'[\s+()\-]', '', query)):
        return Q(pk__in=[])
    return Q(**{f'{field}__regex': r'\D*'.join(digits)})
