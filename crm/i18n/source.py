"""Finds the Russian text in a template source and replaces it with translations.

It works on the source, before Django compiles it, so data coming from the database
(names, comments) is never touched. A unit is one run of text between tags, one human-readable
attribute, or one JavaScript string. Variables inside a unit become {0}, {1}... so that a
translation may move them: "Всего {0} лидов" -> "{0} leads in total".
"""
import re


CYRILLIC = re.compile('[А-Яа-яЁё]')
_DJANGO = re.compile(r'\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\}')
_TAG = re.compile(r'''<!--.*?-->|<[a-zA-Z/!](?:"[^"]*"|'[^']*'|[^>"'])*>''', re.S)
_ATTRIBUTE = re.compile(r'''([\w:@.-]+)(\s*=\s*)("[^"]*"|'[^']*')''')
_TEXT_ATTRIBUTES = {'placeholder', 'title', 'aria-label', 'alt', 'label', 'data-confirm', 'data-label', 'data-title', 'data-vehicle-engine', 'data-vehicle-consumption', 'data-vehicle-range'}
_FILTER_ARGUMENT = re.compile(r'''(\|\s*(?:default|default_if_none|yesno)\s*:\s*)("[^"]*"|'[^']*')''')
_INCLUDE_ARGUMENT = re.compile(r'''(\b(?:label|title|placeholder|text)=)("[^"]*"|'[^']*')''')
_TOKEN_BASE = 0xF0000  # private-use characters stand for Django tags and ${...}
_TOKEN = re.compile('[\U000f0000-\U000ffffd]')
_JS_REGEX_BEFORE = set('(,=:[!&|?{};+\n')
_DATE_CALL = re.compile(r'(?:toLocaleDateString|toLocaleTimeString|DateTimeFormat)\(\s*$')
_JS_LOCALES = {'en': 'en-GB', 'uz': 'uz-Latn-UZ'}


class SourceTranslator:
    """``lookup(text)`` returns the translation or None; it also sees every unit (for extraction)."""

    def __init__(self, lookup, language=None):
        self.lookup = lookup
        self.language = language
        self.tokens = []

    # -- placeholders ---------------------------------------------------------------------------
    def _token(self, text, is_block=False):
        self.tokens.append((text, is_block))
        return chr(_TOKEN_BASE + len(self.tokens) - 1)

    def _restore(self, text):
        while _TOKEN.search(text):
            text = _TOKEN.sub(lambda match: self.tokens[ord(match.group()) - _TOKEN_BASE][0], text)
        return text

    def _django(self, match):
        code = match.group()
        if CYRILLIC.search(code) and not code.startswith('{#'):
            pattern = _FILTER_ARGUMENT if code.startswith('{{') else (
                _INCLUDE_ARGUMENT if code[2:].lstrip().startswith('include') else None
            )
            if pattern:
                code = pattern.sub(lambda m: m[1] + m[2][0] + self.unit(m[2][1:-1]) + m[2][0], code)
        return self._token(code, is_block=not code.startswith('{{'))

    # -- units ----------------------------------------------------------------------------------
    def unit(self, text):
        if not CYRILLIC.search(text):
            return text
        body = text.strip()
        start = text.index(body)
        names = []

        def number(match):
            names.append(match.group())
            return '{%d}' % (len(names) - 1)

        key = ' '.join(_TOKEN.sub(number, body).split())
        translated = self.lookup(key)
        if translated is None:
            return text
        for index, token in enumerate(names):
            translated = translated.replace('{%d}' % index, token)
        return text[:start] + translated + text[start + len(body):]

    def text(self, text):
        """Text between tags: {% if %} and similar split it, {{ value }} does not."""
        parts, last = [], 0
        for match in _TOKEN.finditer(text):
            if self.tokens[ord(match.group()) - _TOKEN_BASE][1]:
                parts += [self.unit(text[last:match.start()]), match.group()]
                last = match.end()
        return ''.join(parts) + self.unit(text[last:])

    # -- HTML -----------------------------------------------------------------------------------
    def _attribute(self, match):
        name, equals, quoted = match.groups()
        value, quote = quoted[1:-1], quoted[0]
        if not CYRILLIC.search(value):
            return match.group()
        if name.lower() in _TEXT_ATTRIBUTES:
            value = self.text(value)
        elif name.lower().startswith('on'):
            value = self.javascript(value)
        return f'{name}{equals}{quote}{value}{quote}'

    def html(self, source):
        out, position = [], 0
        while True:
            match = _TAG.search(source, position)
            if not match:
                out.append(self.text(source[position:]))
                return ''.join(out)
            out.append(self.text(source[position:match.start()]))
            tag = match.group()
            position = match.end()
            if tag.startswith('<!--'):
                out.append(tag)
                continue
            out.append(_ATTRIBUTE.sub(self._attribute, tag))
            name = re.match(r'<(script|style)\b', tag, re.I)
            if name:
                end = re.compile(r'</%s\s*>' % name[1], re.I).search(source, position)
                stop = end.start() if end else len(source)
                body = source[position:stop]
                if name[1].lower() == 'script' and 'json' not in tag:
                    body = self.javascript(body)
                out.append(body)
                position = stop

    # -- JavaScript -----------------------------------------------------------------------------
    def _js_text(self, text):
        return self.html(text) if '<' in text else self.text(text)

    def _js_template(self, source, position):
        """Content of a `template literal` starting after the opening quote -> (text, next position)."""
        out = []
        while position < len(source):
            char = source[position]
            if char == '\\':
                out.append(source[position:position + 2])
                position += 2
            elif char == '`':
                return self._js_text(''.join(out)), position + 1
            elif source.startswith('${', position):
                code, position = self._js(source, position + 2, nested=True)
                out.append(self._token('${' + code + '}'))
            else:
                out.append(char)
                position += 1
        raise ValueError('Unclosed template literal')

    def _js(self, source, position=0, nested=False):
        out, depth, size = [], 0, len(source)
        significant = '\n'
        while position < size:
            char = source[position]
            if source.startswith('//', position):
                end = source.find('\n', position)
                end = size if end < 0 else end
                out.append(source[position:end])
                position = end
                continue
            if source.startswith('/*', position):
                end = source.find('*/', position)
                end = size if end < 0 else end + 2
                out.append(source[position:end])
                position = end
                continue
            if char in '\'"':
                end = position + 1
                while end < size and source[end] != char:
                    end += 2 if source[end] == '\\' else 1
                text = source[position + 1:end]
                if text == 'ru-RU' and self.language and _DATE_CALL.search(''.join(out[-60:])):
                    text = _JS_LOCALES.get(self.language, text)
                out.append(char + self._js_text(text) + char)
                position = end + 1
                significant = char
                continue
            if char == '`':
                text, position = self._js_template(source, position + 1)
                out.append('`' + text + '`')
                significant = char
                continue
            if char == '/' and (significant in _JS_REGEX_BEFORE or ''.join(out[-12:]).rstrip().endswith('return')):
                match = re.compile(r'/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/\w*').match(source, position)
                if match:
                    out.append(match.group())
                    position = match.end()
                    significant = '/'
                    continue
            if nested and char == '{':
                depth += 1
            elif nested and char == '}':
                if not depth:
                    return ''.join(out), position + 1
                depth -= 1
            out.append(char)
            if not char.isspace():
                significant = char
            position += 1
        if nested:
            raise ValueError('Unclosed ${ in a template literal')
        return ''.join(out), position

    def javascript(self, source):
        return self._js(source)[0]

    # -- entry point ----------------------------------------------------------------------------
    def translate(self, source):
        result = self._restore(self.html(_DJANGO.sub(self._django, source)))
        if self.language:
            result = result.replace('<html lang="ru"', f'<html lang="{self.language}"')
        return result


def translate_source(source, lookup, language=None):
    return SourceTranslator(lookup, language).translate(source)
