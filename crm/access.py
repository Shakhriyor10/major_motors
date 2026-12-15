"""Which CRM sections a user may open.

Administrators (superusers) open everything and manage users on /users/.
Other users open every section except those switched off for them (UserAccess.blocked_sections).
"""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render

from .i18n import tr_lazy
from .models import UserAccess


# key, label, url prefixes, page to open. Order = menu order.
SECTIONS = (
    ('dashboard', tr_lazy('Дашборд'), ('/dashboard/',), '/dashboard/'),
    ('customers', tr_lazy('Клиенты'), ('/customers/',), '/customers/'),
    ('leads', tr_lazy('Лиды'), ('/leads/',), '/leads/'),
    ('direct', tr_lazy('Директ'), ('/direct/',), '/direct/'),
    ('autosalon', tr_lazy('Автосалон'), ('/autosalon/',), '/autosalon/'),
    ('attorney', tr_lazy('Доверенность'), (), '/autosalon/'),
    ('inventory', tr_lazy('Общий список'), ('/inventory/',), '/inventory/'),
    ('deals', tr_lazy('Сделки'), ('/deals/',), '/deals/'),
    ('cash', tr_lazy('Касса'), ('/cash/',), '/cash/'),
    ('settings', tr_lazy('Настройки'), ('/settings/', '/roles/'), '/settings/'),
    ('lounge', tr_lazy('Салон'), ('/lounge/',), '/lounge/'),
)
SECTION_KEYS = tuple(key for key, *_ in SECTIONS)
SECTION_HINTS = {
    'attorney': tr_lazy('Вкладка в Автосалоне'),
    'lounge': tr_lazy('Игры для сотрудников'),
    'settings': tr_lazy('Дизайн системы'),
}


def blocked_sections(user):
    if not user.is_authenticated or user.is_superuser:
        return set()
    cached = getattr(user, '_crm_blocked', None)
    if cached is None:
        access = UserAccess.objects.filter(user=user).only('blocked_sections').first()
        cached = {key for key in (access.blocked_sections if access else []) if key in SECTION_KEYS}
        user._crm_blocked = cached
    return cached


def can_open(user, key):
    return key not in blocked_sections(user)


def first_page(user):
    """Where "/" leads: the showroom, or the first section left open."""
    blocked = blocked_sections(user)
    if 'autosalon' not in blocked:
        return '/autosalon/'
    for key, _, prefixes, page in SECTIONS:
        if key not in blocked and prefixes:
            return page
    return None


def set_blocked(user, keys):
    UserAccess.objects.update_or_create(
        user=user, defaults={'blocked_sections': [key for key in SECTION_KEYS if key in set(keys)]},
    )


def section_of(path):
    for key, _, prefixes, _ in SECTIONS:
        if any(path.startswith(prefix) for prefix in prefixes):
            return key
    return None


class AccessMiddleware:
    """Closes switched-off sections, pages and their API alike."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and not user.is_superuser:
            key = section_of(request.path)
            if key and not can_open(user, key):
                return no_access(request)
        return self.get_response(request)


def no_access(request):
    wants_json = (
        request.method != 'GET'
        or '/api/' in request.path
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in request.headers.get('Accept', '')
    )
    if wants_json:
        from .i18n import tr

        return JsonResponse({'error': tr('Нет доступа к этому разделу.')}, status=403)
    return render(request, 'crm/no_access.html', {'next_page': first_page(request.user)}, status=403)


@login_required
def home(request):
    page = first_page(request.user)
    return redirect(page) if page else render(request, 'crm/no_access.html', {'next_page': None}, status=403)


def context(request):
    """{{ access.cash }} etc. in templates: True when the section is open."""
    user = getattr(request, 'user', None)
    if user is None:
        return {}
    blocked = blocked_sections(user)
    return {'access': {key: key not in blocked for key in SECTION_KEYS}}
