from django import template

from . import tr


register = template.Library()


@register.filter(name='tr')
def tr_filter(value):
    """Translate a standard name kept in the database ("Кондиционер"); other values stay as they are."""
    return tr(value) if value else value
