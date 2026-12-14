from pathlib import Path

from django.conf import settings
from django.template.loaders.cached import Loader as CachedLoader

from . import SOURCE_LANGUAGE, current_language, lookup
from .source import translate_source


class Loader(CachedLoader):
    """Cached loader that keeps one compiled copy of every template per language."""

    own_templates = Path(settings.BASE_DIR, 'templates').resolve()

    def cache_key(self, template_name, skip=None):
        return f'{current_language()}:{super().cache_key(template_name, skip)}'

    def get_contents(self, origin):
        source = super().get_contents(origin)
        language = current_language()
        # Django's own templates (the admin) are translated by Django.
        if language == SOURCE_LANGUAGE or not Path(origin.name).resolve().is_relative_to(self.own_templates):
            return source
        return translate_source(source, lambda text: lookup(text, language), language)
