import ast
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from crm.i18n import CATALOG_LANGUAGES, catalog
from crm.i18n.source import CYRILLIC, translate_source


PLACEHOLDER = re.compile(r'\{\d+\}')


def template_texts():
    found = {}
    for path in sorted(Path(settings.BASE_DIR, 'templates').rglob('*.html')):
        translate_source(path.read_text(encoding='utf-8'), lambda text, path=path: found.setdefault(text, path.name) and None)
    return found


def python_texts():
    found = {}
    for path in sorted(Path(settings.BASE_DIR, 'crm').rglob('*.py')):
        if 'migrations' in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if not isinstance(node, ast.Call) or getattr(node.func, 'id', '') not in ('tr', 'tr_lazy', 'plural'):
                continue
            for argument in node.args[:2]:
                if isinstance(argument, ast.Constant) and CYRILLIC.search(str(argument.value)):
                    found.setdefault(argument.value, path.name)
    return found


def problems():
    """(missing texts, broken translations, entries nobody uses)."""
    used = {**template_texts(), **python_texts()}
    entries = catalog()
    missing = {text: place for text, place in used.items() if text not in entries}
    broken = []
    for text, entry in entries.items():
        if entry is None:  # kept in Russian on purpose
            continue
        if len(entry) != len(CATALOG_LANGUAGES) or not all(entry):
            broken.append(text)
        elif any(sorted(PLACEHOLDER.findall(text)) != sorted(PLACEHOLDER.findall(value)) for value in entry):
            broken.append(text)
        # A straight quote or a backslash would end the JavaScript string or the attribute around it.
        elif any(re.search(r'''["'`\\<]''', value) for value in entry):
            broken.append(text)
    return missing, broken, [text for text in entries if text not in used]


class Command(BaseCommand):
    help = 'Lists texts without an English or Uzbek translation (crm/i18n/translations.json).'

    def handle(self, *args, **options):
        missing, broken, unused = problems()
        for text, place in missing.items():
            self.stdout.write(f'НЕТ ПЕРЕВОДА [{place}] {text}')
        for text in broken:
            self.stdout.write(f'ОШИБКА В ПЕРЕВОДЕ {text}')
        self.stdout.write(f'Без перевода: {len(missing)}, с ошибкой: {len(broken)}, лишних: {len(unused)}')
