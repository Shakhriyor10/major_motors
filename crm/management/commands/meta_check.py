"""Which Facebook pages CRM takes ad leads from, and whether each one works.

    python manage.py meta_check              # pages, linked Instagram, forms, leads of the last 3 days
    python manage.py meta_check --subscribe  # also turn on instant lead delivery (webhook) for every page

Tokens are never printed.
"""
import urllib.error

from django.core.management.base import BaseCommand
from django.utils import timezone

from crm import lead_intake as li


class Command(BaseCommand):
    help = 'Проверить страницы Facebook, с которых приходят заявки из рекламы'

    def add_arguments(self, parser):
        parser.add_argument('--subscribe', action='store_true', help='подписать приложение на заявки каждой страницы')

    def handle(self, *args, subscribe=False, **options):
        if not li.meta_is_configured():
            self.stdout.write('Ключ Meta не задан: META_SYSTEM_USER_TOKEN или META_PAGE_ACCESS_TOKEN в .env')
            return
        pages, errors = li.meta_pages(refresh=True)
        for text in errors:
            self.stdout.write(self.style.ERROR(f'✗ {text}'))
        if not pages:
            self.stdout.write(self.style.ERROR('Нет ни одной рабочей страницы.'))
            return
        since = timezone.now() - li.META_POLL_LOOKBACK
        for page in pages:
            self.stdout.write(self.style.SUCCESS(f'\n✓ Страница «{page.name}» (id {page.id})'))
            try:
                info = li._graph_get(page.id, {'fields': 'instagram_business_account{username}'}, token=page.token)
                username = (info.get('instagram_business_account') or {}).get('username')
                self.stdout.write(f'  Instagram: @{username}' if username else '  Instagram: не привязан')
            except urllib.error.HTTPError as error:
                self.stdout.write(f'  Instagram: не удалось узнать ({li.graph_error(error)[1]})')
            if subscribe:
                try:
                    li._graph_post(f'{page.id}/subscribed_apps', {'subscribed_fields': 'leadgen'}, page.token)
                    self.stdout.write('  Мгновенная доставка заявок: включена')
                except urllib.error.HTTPError as error:
                    self.stdout.write(self.style.WARNING(
                        f'  Мгновенная доставка не включилась ({li.graph_error(error)[1]}); '
                        'заявки всё равно придут в течение минуты'))
            try:
                apps = li._graph_get(f'{page.id}/subscribed_apps', {}, token=page.token).get('data') or []
                on = any('leadgen' in (app.get('subscribed_fields') or []) for app in apps)
                self.stdout.write('  Мгновенная доставка заявок: ' + ('да' if on else 'нет (раз в минуту)'))
            except urllib.error.HTTPError as error:
                self.stdout.write(f'  Мгновенная доставка: не удалось узнать ({li.graph_error(error)[1]})')
            try:
                forms = li._graph_get(f'{page.id}/leadgen_forms', {'fields': 'id,name,status', 'limit': 100},
                                      token=page.token).get('data') or []
            except urllib.error.HTTPError as error:
                self.stdout.write(self.style.ERROR(f'  Формы: нет доступа ({li.graph_error(error)[1]})'))
                continue
            self.stdout.write(f'  Форм заявок: {len(forms)}')
            for form in forms:
                try:
                    count = len(li._form_leads(form['id'], since, page.token))
                except urllib.error.HTTPError as error:
                    count = f'нет доступа ({li.graph_error(error)[1]})'
                self.stdout.write(f'   · {form.get("name")} [{form.get("status")}] — заявок за 3 дня: {count}')
