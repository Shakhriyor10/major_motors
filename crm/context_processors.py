from datetime import datetime

from django.conf import settings
from django.db import OperationalError, ProgrammingError
from django.utils import timezone

from .access import first_page
from .models import BankAccount, CashAccount, CurrencyRate, DirectConversation, SiteTheme


def cash_account(request):
    account = CashAccount.get_current()
    bank_account = BankAccount.get_current()
    rate = CurrencyRate.objects.order_by('-effective_date', '-created_at').first()
    return {
        'cash_account': account,
        'bank_account': bank_account,
        'cash_rate': rate.rate if rate else 0,
    }


def site_theme(request):
    try:
        theme = SiteTheme.get_current()
    except (OperationalError, ProgrammingError):
        theme = None
    palettes = {
        'classic': {'background': '#f5f6f8', 'surface': '#ffffff', 'text': '#20242a', 'muted': '#6c757d', 'nav': '#66141d'},
        'ocean': {'background': '#eef6fb', 'surface': '#ffffff', 'text': '#123047', 'muted': '#60798b', 'nav': '#073b5c'},
        'emerald': {'background': '#eff8f3', 'surface': '#ffffff', 'text': '#173b2b', 'muted': '#60766b', 'nav': '#064e3b'},
        'violet': {'background': '#f5f1fb', 'surface': '#ffffff', 'text': '#2e2340', 'muted': '#756a82', 'nav': '#3b1763'},
        'midnight': {'background': '#0b1220', 'surface': '#141e2f', 'text': '#e8eef8', 'muted': '#9aa9bd', 'nav': '#070c15'},
        'graphite': {'background': '#17191d', 'surface': '#24272d', 'text': '#f0f1f3', 'muted': '#a5a8ae', 'nav': '#101114'},
    }
    palette = palettes.get(theme.preset if theme else 'classic', palettes['classic'])
    return {
        'site_theme': theme,
        'site_primary_color': theme.primary_color if theme else '#b4232f',
        'site_palette': palette,
    }


def new_year(request):
    """New Year decoration: by itself from 10 December to 14 January, or NEW_YEAR_DECOR=on/off in .env."""
    now = timezone.localtime()
    in_season = (now.month == 12 and now.day >= 10) or (now.month == 1 and now.day <= 14)
    if settings.NEW_YEAR_DECOR == 'off' or (settings.NEW_YEAR_DECOR != 'on' and not in_season):
        return {'new_year': None}
    year = now.year if now.month == 1 else now.year + 1
    target = timezone.make_aware(datetime(year, 1, 1))
    user = getattr(request, 'user', None)
    # The banner is only for the first page after login, not for its filters and other sections.
    hero = bool(user and user.is_authenticated and not request.GET and request.path == first_page(user))
    return {'new_year': {'year': str(year), 'target': target.isoformat(), 'countdown': now < target, 'hero': hero}}


def direct_unread(request):
    """Unread Instagram Direct chats for the menu badge."""
    if not getattr(request, 'user', None) or not request.user.is_authenticated:
        return {}
    try:
        count = DirectConversation.objects.filter(unread_count__gt=0).count()
    except (OperationalError, ProgrammingError):
        count = 0
    return {'direct_unread_chats': count}
