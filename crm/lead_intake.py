"""Leads that arrive by themselves: Instagram / Facebook ad forms and other webhooks.

Two entry points:
- /webhooks/meta/ — Meta Lead Ads (instant forms in Instagram and Facebook ads).
  Meta sends only the lead id; the answers are fetched from the Graph API with the page token.
  As a backup the Telegram bot process also pulls new form leads every minute (poll_meta_leads).
- /webhooks/leads/<token>/ — any other service (Make, Zapier, a site form) posts name and phone.

Each request becomes an "Онлайн-заявка" contact of the lead with the same phone (or a new lead),
the lead gets its source, and the Telegram group is told at once.
"""
import hashlib
import hmac
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotAllowed, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import LeadContact, LeadEntry
from .telegram_leads import notify_lead_saved, notify_text


logger = logging.getLogger(__name__)

SOURCE_ICONS = {
    LeadEntry.Source.INSTAGRAM: '📸',
    LeadEntry.Source.FACEBOOK: '📘',
    LeadEntry.Source.WEBSITE: '🌐',
    LeadEntry.Source.TELEGRAM: '✈️',
    LeadEntry.Source.OTHER: '📥',
}

_SOURCE_ALIASES = {
    'ig': LeadEntry.Source.INSTAGRAM,
    'insta': LeadEntry.Source.INSTAGRAM,
    'instagram': LeadEntry.Source.INSTAGRAM,
    'fb': LeadEntry.Source.FACEBOOK,
    'facebook': LeadEntry.Source.FACEBOOK,
    'messenger': LeadEntry.Source.FACEBOOK,
    'site': LeadEntry.Source.WEBSITE,
    'web': LeadEntry.Source.WEBSITE,
    'website': LeadEntry.Source.WEBSITE,
    'сайт': LeadEntry.Source.WEBSITE,
    'tg': LeadEntry.Source.TELEGRAM,
    'telegram': LeadEntry.Source.TELEGRAM,
}

# Form field names that hold the client's name and phone (Meta standard fields and common variants).
_NAME_FIELDS = ('full_name', 'name', 'имя', 'фио', 'ism')
_FIRST_NAME_FIELDS = ('first_name',)
_LAST_NAME_FIELDS = ('last_name',)
_PHONE_FIELDS = ('phone_number', 'phone', 'телефон', 'номер', 'номер_телефона', 'tel', 'telefon')
_SKIP_FIELDS = {'source', 'campaign', 'campaign_name', 'ad_name', 'adset_name', 'form_name', 'id', 'external_id',
                'comment', 'token', 'platform'}


def source_label(source):
    """'instagram' -> '📸 Instagram'; empty for leads added by hand."""
    if not source:
        return ''
    try:
        return f'{SOURCE_ICONS.get(source, "📥")} {LeadEntry.Source(source).label}'
    except ValueError:
        return ''


def clean_source(value, default=LeadEntry.Source.OTHER):
    value = (value or '').strip().lower()
    if value in LeadEntry.Source.values:
        return value
    return _SOURCE_ALIASES.get(value, default)


def normalize_phone(raw):
    """Same format as the leads form: '+998 93-333-44-55'. Foreign numbers keep their digits."""
    digits = re.sub(r'\D', '', raw or '')
    if len(digits) == 12 and digits.startswith('998'):
        digits = digits[3:]
    if len(digits) == 9:
        return f'+998 {digits[:2]}-{digits[2:5]}-{digits[5:7]}-{digits[7:]}'
    return f'+{digits}' if digits else ''


def find_lead_by_phone(phone):
    """The lead with this number however it was typed ('+998 93…', '93 333…')."""
    lead = LeadEntry.objects.filter(phone=phone).first()
    if lead:
        return lead
    digits = re.sub(r'\D', '', phone)
    tail = digits[-9:]
    if len(tail) < 7:
        return None
    for candidate in LeadEntry.objects.filter(phone__endswith=tail[-2:]).order_by('-updated_at'):
        if re.sub(r'\D', '', candidate.phone).endswith(tail):
            return candidate
    return None


def _field_key(name):
    return re.sub(r'[\s\-]+', '_', (name or '').strip().lower())


def _pretty_question(name):
    text = re.sub(r'[_]+', ' ', name or '').strip()
    return text[:1].upper() + text[1:] if text else ''


def split_answers(answers):
    """[(field, value), …] -> name, phone, ['Вопрос: ответ', …] for the comment."""
    name = phone = first = last = ''
    extra = []
    for field, value in answers:
        value = (value or '').strip() if isinstance(value, str) else str(value or '').strip()
        if not value:
            continue
        key = _field_key(field)
        if key in _PHONE_FIELDS and not phone:
            phone = value
        elif key in _NAME_FIELDS and not name:
            name = value
        elif key in _FIRST_NAME_FIELDS:
            first = value
        elif key in _LAST_NAME_FIELDS:
            last = value
        elif key not in _SKIP_FIELDS:
            extra.append(f'{_pretty_question(field)}: {value}')
    if not name:
        name = ' '.join(part for part in (first, last) if part)
    return name, phone, extra


def save_incoming_lead(*, name, phone, source, detail='', comment='', external_id=''):
    """Create or update the lead for one online request.

    Returns (lead, created, contact); contact is None when this request was already saved
    (Meta and other services may send the same webhook again).
    """
    phone = normalize_phone(phone)
    if not phone:
        raise ValueError('no phone')
    name = (name or '').strip()[:255] or 'Без имени'
    detail = (detail or '').strip()[:255]
    comment = (comment or '').strip()
    external_id = (external_id or '').strip()[:64]
    with transaction.atomic():
        if external_id:
            existing = LeadContact.objects.filter(external_id=external_id).select_related('lead').first()
            if existing:
                return existing.lead, False, None
        lead = find_lead_by_phone(phone)
        created = lead is None
        if created:
            lead = LeadEntry(name=name, phone=phone)
        if not lead.source:
            lead.source = source
            lead.source_detail = detail
        elif created or lead.source == source:
            lead.source_detail = detail or lead.source_detail
        if comment and not lead.comment:
            lead.comment = comment
        if lead.status == LeadEntry.Status.CLOSED:
            # A closed client asked again: they are interested once more.
            lead.status = LeadEntry.Status.OPEN
        lead.save()
        contact_comment = '\n'.join(part for part in (detail and f'Реклама: {detail}', comment) if part)
        contact = LeadContact.objects.create(
            lead=lead,
            contact_type=LeadContact.ContactType.REQUEST,
            source=source,
            external_id=external_id,
            contacted_on=timezone.localdate(),
            comment=contact_comment,
        )
    return lead, created, contact


def _deliver(lead, created, contact, source, detail, comment):
    if contact is None:
        return
    notify_lead_saved(
        lead,
        LeadContact.ContactType.REQUEST,
        created=created,
        request_info={'source': source, 'detail': detail, 'comment': comment},
    )


# --- Meta Lead Ads -------------------------------------------------------------------------

def verify_meta_signature(body, header):
    """X-Hub-Signature-256 check against the Meta app secret or the Instagram app secret.

    Skipped only when no secret is configured.
    """
    secrets = [secret for secret in (settings.META_APP_SECRET, settings.INSTAGRAM_APP_SECRET) if secret]
    if not secrets:
        return True
    return any(
        hmac.compare_digest('sha256=' + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), header or '')
        for secret in secrets
    )


def _graph_get(path, params):
    query = urllib.parse.urlencode({**params, 'access_token': settings.META_PAGE_ACCESS_TOKEN})
    url = f'https://graph.facebook.com/{settings.META_GRAPH_VERSION}/{path}?{query}'
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode('utf-8'))


def fetch_meta_lead(leadgen_id):
    """The answers of one instant-form lead. Ad names need extra permissions, so retry without them."""
    full = 'created_time,field_data,platform,form_id,ad_name,adset_name,campaign_name'
    try:
        return _graph_get(leadgen_id, {'fields': full})
    except urllib.error.HTTPError as error:
        if error.code != 400:
            raise
    return _graph_get(leadgen_id, {'fields': 'created_time,field_data,platform,form_id'})


def meta_lead_to_request(data):
    answers = []
    for field in data.get('field_data') or []:
        values = field.get('values') or []
        answers.append((field.get('name', ''), ', '.join(str(v) for v in values)))
    name, phone, extra = split_answers(answers)
    platform = (data.get('platform') or '').lower()
    source = LeadEntry.Source.FACEBOOK if platform == 'fb' else LeadEntry.Source.INSTAGRAM
    detail = ' · '.join(part for part in (data.get('campaign_name'), data.get('ad_name')) if part)
    return {'name': name, 'phone': phone, 'source': source, 'detail': detail, 'comment': '\n'.join(extra)}


_failed_meta_leads = set()


def handle_meta_leadgen(leadgen_id, data=None):
    """Save one Meta lead; data is the Graph lead object when the caller already has it."""
    external_id = f'meta:{leadgen_id}'
    if leadgen_id in _failed_meta_leads or LeadContact.objects.filter(external_id=external_id).exists():
        return
    try:
        if data is None:
            data = fetch_meta_lead(leadgen_id)
        request_data = meta_lead_to_request(data)
        lead, created, contact = save_incoming_lead(external_id=external_id, **request_data)
    except Exception as error:  # noqa: BLE001 — the group must learn about a lost request
        logger.exception('Could not save Meta lead %s', leadgen_id)
        # Polling sees the same lead every minute: alert about it once per process.
        _failed_meta_leads.add(leadgen_id)
        notify_text(
            '⚠️ <b>Пришла заявка из рекламы Instagram/Facebook, но CRM не смогла её сохранить.</b>\n'
            f'ID заявки: {leadgen_id}\nОшибка: {type(error).__name__}\n'
            'Откройте заявку в Meta Business Suite → Лиды и внесите клиента вручную.'
        )
        return
    _deliver(lead, created, contact, request_data['source'], request_data['detail'], request_data['comment'])


META_POLL_LOOKBACK = timedelta(days=3)


def _form_leads(form_id, since):
    params = {
        'limit': 100,
        'filtering': json.dumps([
            {'field': 'time_created', 'operator': 'GREATER_THAN', 'value': int(since.timestamp())},
        ]),
    }
    full = 'id,created_time,field_data,platform,ad_name,adset_name,campaign_name'
    try:
        return _graph_get(f'{form_id}/leads', {**params, 'fields': full}).get('data') or []
    except urllib.error.HTTPError as error:
        if error.code != 400:
            raise
    return _graph_get(f'{form_id}/leads', {**params, 'fields': 'id,created_time,field_data,platform'}).get('data') or []


def poll_meta_leads():
    """Pull recent instant-form leads of the page; already saved ones are skipped.

    Meta does not always deliver the leadgen webhook, so the bot runs this every minute.
    Returns how many leads were looked at.
    """
    if not settings.META_PAGE_ACCESS_TOKEN:
        return 0
    since = timezone.now() - META_POLL_LOOKBACK
    # With a page token, "me" is the page itself.
    forms = _graph_get('me/leadgen_forms', {'fields': 'id', 'limit': 100}).get('data') or []
    seen = 0
    for form in forms:
        for item in _form_leads(form['id'], since):
            seen += 1
            handle_meta_leadgen(str(item['id']), data=item)
    return seen


@csrf_exempt
def meta_webhook(request):
    if request.method == 'GET':
        # Subscription check from the Meta app settings.
        if (
            settings.META_VERIFY_TOKEN
            and request.GET.get('hub.mode') == 'subscribe'
            and hmac.compare_digest(request.GET.get('hub.verify_token', ''), settings.META_VERIFY_TOKEN)
        ):
            return HttpResponse(request.GET.get('hub.challenge', ''), content_type='text/plain')
        return HttpResponseForbidden('bad verify token')
    if request.method != 'POST':
        return HttpResponseNotAllowed(['GET', 'POST'])
    if not verify_meta_signature(request.body, request.headers.get('X-Hub-Signature-256')):
        return HttpResponseForbidden('bad signature')
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except ValueError:
        return HttpResponse('bad json', status=400)
    if payload.get('object') == 'instagram':
        from .instagram_direct import handle_instagram_webhook

        handle_instagram_webhook(payload)
        return HttpResponse('ok')
    for entry in payload.get('entry') or []:
        for change in entry.get('changes') or []:
            if change.get('field') != 'leadgen':
                continue
            leadgen_id = str((change.get('value') or {}).get('leadgen_id') or '')
            if leadgen_id:
                handle_meta_leadgen(leadgen_id)
    # Always 200: Meta switches a webhook off after repeated errors. Failures go to the Telegram group.
    return HttpResponse('ok')


# --- Generic webhook (Make, Zapier, site form) -----------------------------------------------

@csrf_exempt
def incoming_lead_webhook(request, token):
    if not settings.LEADS_WEBHOOK_TOKEN or not hmac.compare_digest(token, settings.LEADS_WEBHOOK_TOKEN):
        return JsonResponse({'ok': False, 'error': 'not found'}, status=404)
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    if 'json' in (request.content_type or ''):
        try:
            data = json.loads(request.body.decode('utf-8') or '{}')
        except ValueError:
            return JsonResponse({'ok': False, 'error': 'bad json'}, status=400)
        if not isinstance(data, dict):
            return JsonResponse({'ok': False, 'error': 'expected an object'}, status=400)
    else:
        data = {key: request.POST.get(key) for key in request.POST}
    answers = [(key, value) for key, value in data.items() if isinstance(value, (str, int, float))]
    name, phone, extra = split_answers(answers)
    if not phone:
        return JsonResponse({'ok': False, 'error': 'phone is required'}, status=400)
    source = clean_source(str(data.get('source') or ''))
    detail = ' · '.join(
        str(data[key]).strip() for key in ('campaign', 'campaign_name', 'ad_name', 'form_name') if data.get(key)
    )
    comment = '\n'.join(part for part in (str(data.get('comment') or '').strip(), *extra) if part)
    external_id = str(data.get('external_id') or data.get('id') or '').strip()
    try:
        lead, created, contact = save_incoming_lead(
            name=name,
            phone=phone,
            source=source,
            detail=detail,
            comment=comment,
            external_id=f'hook:{external_id}' if external_id else '',
        )
    except ValueError:
        return JsonResponse({'ok': False, 'error': 'bad phone'}, status=400)
    _deliver(lead, created, contact, source, detail, comment)
    return JsonResponse({'ok': True, 'lead_id': lead.id, 'created': created, 'duplicate': contact is None})
