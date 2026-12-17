"""Instagram Direct inside the CRM.

Two ways to connect, the first one configured wins:
- Instagram Login: INSTAGRAM_ACCESS_TOKEN, calls go to graph.instagram.com, the token is refreshed weekly.
- The Facebook page linked to the Instagram account: META_PAGE_ACCESS_TOKEN (with instagram_basic and
  instagram_manage_messages), calls go to graph.facebook.com; the page token does not expire.

- Meta posts every Direct event to /webhooks/meta/ (object "instagram"); handle_instagram_webhook saves it.
- Managers read and answer on /direct/; answers go out through <host>/<version>/me/messages.
- A phone number written in the chat turns the person into a lead with the Instagram source.
- The salon's token lives in InstagramAccount and is refreshed by the bot every week (tokens last 60 days).
"""
import hashlib
import json
import logging
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone as dt_timezone
from html import escape

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import DirectConversation, DirectMessage, InstagramAccount, LeadEntry
from .i18n import tr
from .lead_intake import _deliver, normalize_phone, save_incoming_lead
from .telegram_leads import notify_text


logger = logging.getLogger(__name__)

REPLY_WINDOW = timedelta(hours=24)
TOKEN_REFRESH_EVERY = timedelta(days=7)
PROFILE_REFRESH_EVERY = timedelta(days=1)
# A new message after this much silence is announced in Telegram again.
NOTIFY_AFTER_SILENCE = timedelta(minutes=30)
MAX_TEXT = 1000  # Instagram rejects longer text messages


class InstagramError(Exception):
    def __init__(self, message, code=None, subcode=None):
        super().__init__(message)
        self.code = code
        self.subcode = subcode


# --- API ------------------------------------------------------------------------------------

def _version():
    return settings.INSTAGRAM_GRAPH_VERSION


def _request(method, path, token, params=None, body=None, timeout=10, via_page=False):
    """Call the Graph API; the token goes in a header so it never shows up in URLs or logs."""
    if via_page:
        url = f'https://graph.facebook.com/{settings.META_GRAPH_VERSION}/{path.lstrip("/")}'
    else:
        url = f'https://graph.instagram.com/{_version()}/{path.lstrip("/")}'
    if params:
        url += '?' + urllib.parse.urlencode(params)
    data = None
    headers = {'Authorization': f'Bearer {token}'}
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode('utf-8') or '{}')
    except urllib.error.HTTPError as error:
        try:
            info = json.loads(error.read().decode('utf-8')).get('error') or {}
        except ValueError:
            info = {}
        raise InstagramError(
            info.get('error_user_msg') or info.get('message') or f'HTTP {error.code}',
            info.get('code'),
            info.get('error_subcode'),
        ) from None
    except urllib.error.URLError as error:
        raise InstagramError(tr('Нет связи с Instagram: {0}', error.reason)) from None


def _token_sha(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _env_token():
    """(token, via_page) from .env: Instagram Login first, then the Facebook page token."""
    if settings.INSTAGRAM_ACCESS_TOKEN:
        return settings.INSTAGRAM_ACCESS_TOKEN, False
    # Several page tokens (comma separated) are for ad leads; Direct uses the first page.
    page_token = (settings.META_PAGE_ACCESS_TOKEN or '').split(',')[0].strip()
    if page_token:
        return page_token, True
    return '', False


def _load_profile(token, via_page):
    if via_page:
        page = _request(
            'GET', 'me', token, {'fields': 'instagram_business_account{id,username,name,profile_picture_url}'},
            via_page=True,
        )
        me = page.get('instagram_business_account') or {}
        if not me.get('id'):
            raise InstagramError(tr('К странице Facebook не привязан Instagram, или у токена страницы нет разрешения instagram_basic.'))
        return str(me['id']), me
    me = _request('GET', 'me', token, {'fields': 'user_id,username,name,profile_picture_url'})
    ig_user_id = str(me.get('user_id') or me.get('id') or '')
    if not ig_user_id:
        raise InstagramError(tr('Instagram не вернул ID аккаунта'))
    return ig_user_id, me


def get_account():
    """The connected account; picks up a new token put in .env."""
    token, via_page = _env_token()
    account = InstagramAccount.objects.order_by('-updated_at').first()
    if token and (account is None or account.env_token_sha != _token_sha(token)):
        ig_user_id, me = _load_profile(token, via_page)
        account, _ = InstagramAccount.objects.update_or_create(
            ig_user_id=ig_user_id,
            defaults={
                'username': me.get('username') or '',
                'name': me.get('name') or '',
                'profile_pic': me.get('profile_picture_url') or '',
                'access_token': token,
                'env_token_sha': _token_sha(token),
                'via_page': via_page,
                'token_refreshed_at': timezone.now(),
            },
        )
        InstagramAccount.objects.exclude(pk=account.pk).delete()
    return account


def _api(account, method, path, params=None, body=None, timeout=10):
    return _request(method, path, account.access_token, params, body, timeout, via_page=account.via_page)


def is_configured():
    return bool(_env_token()[0] or InstagramAccount.objects.exists())


def refresh_token_if_needed():
    """Instagram Login tokens live 60 days; page tokens do not expire."""
    if not settings.INSTAGRAM_ACCESS_TOKEN:
        return False
    account = get_account()
    if account is None or account.via_page or timezone.now() - account.token_refreshed_at < TOKEN_REFRESH_EVERY:
        return False
    url = 'https://graph.instagram.com/refresh_access_token?' + urllib.parse.urlencode(
        {'grant_type': 'ig_refresh_token', 'access_token': account.access_token}
    )
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            data = json.loads(response.read().decode('utf-8'))
    except (urllib.error.URLError, ValueError) as error:
        logger.warning('Instagram token refresh failed: %s', type(error).__name__)
        return False
    if data.get('access_token'):
        account.access_token = data['access_token']
        account.token_refreshed_at = timezone.now()
        account.save(update_fields=['access_token', 'token_refreshed_at', 'updated_at'])
        return True
    return False


def update_profile(conversation, force=False):
    if not force and conversation.profile_fetched_at and (
        timezone.now() - conversation.profile_fetched_at < PROFILE_REFRESH_EVERY
    ):
        return
    try:
        account = get_account()
        if account is None:
            return
        info = _api(account, 'GET', conversation.igsid, {'fields': 'name,username,profile_pic'}, timeout=5)
    except InstagramError as error:
        logger.info('Instagram profile %s not loaded: %s', conversation.igsid, error)
        info = {}
    conversation.name = info.get('name') or conversation.name
    conversation.username = info.get('username') or conversation.username
    conversation.profile_pic = info.get('profile_pic') or conversation.profile_pic
    conversation.profile_fetched_at = timezone.now()
    conversation.save(update_fields=['name', 'username', 'profile_pic', 'profile_fetched_at'])


# --- Saving messages ------------------------------------------------------------------------

def _from_ms(value):
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=dt_timezone.utc)
    except (TypeError, ValueError):
        return timezone.now()


def _attachments(message):
    items = []
    for attachment in message.get('attachments') or []:
        kind = attachment.get('type') or 'file'
        payload = attachment.get('payload') or {}
        items.append({'type': kind, 'url': payload.get('url') or '', 'title': payload.get('title') or ''})
    story = (message.get('reply_to') or {}).get('story')
    if story:
        items.append({'type': 'story_reply', 'url': story.get('url') or '', 'title': ''})
    return items


# Saved in Russian as the last message of a chat; the chat list translates them.
PREVIEWS = {
    '📷 Фото', '🎬 Видео', '🎤 Голосовое сообщение', '📣 Упомянул вас в истории', '↗️ Публикация', '📎 Вложение',
}


# Saved as the text of a message Instagram does not pass on; translated when shown.
UNSUPPORTED = 'Сообщение этого типа Instagram не передаёт'


def preview_text(text, attachments):
    if text:
        return text[:255]
    kinds = {item.get('type') for item in attachments or []}
    if 'image' in kinds:
        return '📷 Фото'
    if kinds & {'video', 'ig_reel', 'reel'}:
        return '🎬 Видео'
    if 'audio' in kinds:
        return '🎤 Голосовое сообщение'
    if 'story_mention' in kinds:
        return '📣 Упомянул вас в истории'
    if 'share' in kinds:
        return '↗️ Публикация'
    return '📎 Вложение' if kinds else ''


_PHONE_RE = re.compile(r'(?<![\d+])(?:\+?\s*998[\s\-()]*)?\(?\d{2}\)?[\s\-]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)')
# Uzbek mobile operator codes; other 9-digit numbers in a chat are usually prices.
_MOBILE_CODES = {'20', '33', '50', '55', '77', '88', '90', '91', '93', '94', '95', '97', '98', '99'}
_MONEY_AFTER = re.compile(r'^\s*(?:сум|сўм|so.?m|млн|mln|\$|usd|у\.?е)', re.IGNORECASE)


def find_phone(text):
    """'мой номер 90 123 45 67' -> '+998 90-123-45-67'; None when there is no Uzbek mobile number."""
    text = text or ''
    for match in _PHONE_RE.finditer(text):
        digits = re.sub(r'\D', '', match.group())
        if len(digits) == 12 and digits.startswith('998'):
            digits = digits[3:]
        if len(digits) != 9 or digits[:2] not in _MOBILE_CODES:
            continue
        if digits.endswith('0000') or _MONEY_AFTER.match(text[match.end():]):
            continue  # 900 000 000 сум is a price, not a phone
        return normalize_phone(digits)
    return None


def link_lead(conversation, phone, *, name='', comment='', user=None):
    """Attach the chat to the lead with this phone (or a new one) and tell the group about a new client."""
    request_comment = '\n'.join(
        part for part in (
            f'Instagram: @{conversation.username}' if conversation.username else 'Instagram Директ',
            comment and f'Сообщение: {comment}',
        ) if part
    )
    lead, created, contact = save_incoming_lead(
        name=name or conversation.name or (f'@{conversation.username}' if conversation.username else ''),
        phone=phone,
        source=LeadEntry.Source.INSTAGRAM,
        detail='Директ Instagram',
        comment=request_comment,
        external_id=f'igdm:{conversation.igsid}'[:64],
    )
    if conversation.lead_id != lead.id:
        conversation.lead = lead
        conversation.save(update_fields=['lead'])
    if contact is not None:
        _in_background(_deliver, lead, created, contact, LeadEntry.Source.INSTAGRAM, 'Директ Instagram', request_comment)
    return lead, created


def _in_background(function, *args):
    if getattr(settings, 'DIRECT_NOTIFY_SYNC', False):
        function(*args)
        return
    threading.Thread(target=function, args=args, daemon=True).start()


def _direct_link(conversation):
    return f'{settings.SITE_URL}/direct/?c={conversation.pk}'


def _announce(conversation, text):
    who = conversation.title
    if conversation.username and conversation.name:
        who = f'{conversation.name} (@{conversation.username})'
    notify_text(
        f'💬 <b>Новое сообщение в Директ</b>\n'
        f'<b>От:</b> {escape(who)}\n'
        f'«{escape(text[:300])}»\n\n'
        f'Ответить: {_direct_link(conversation)}'
    )


def save_message(*, client_id, mid, outgoing, text='', attachments=None, created_at=None, user=None):
    """Store one Direct message once (webhooks and our own sends can repeat it). Returns the message or None."""
    if not client_id or not mid:
        return None
    attachments = attachments or []
    created_at = created_at or timezone.now()
    conversation, new_chat = DirectConversation.objects.get_or_create(igsid=client_id)
    try:
        with transaction.atomic():
            message = DirectMessage.objects.create(
                conversation=conversation,
                mid=mid,
                direction=DirectMessage.Direction.OUT if outgoing else DirectMessage.Direction.IN,
                text=text or '',
                attachments=attachments,
                sent_by=user,
                created_at=created_at,
            )
    except IntegrityError:
        existing = DirectMessage.objects.filter(mid=mid).first()
        if existing and user and not existing.sent_by_id:
            existing.sent_by = user
            existing.save(update_fields=['sent_by', 'updated_at'])
        return None

    previous_incoming = conversation.last_incoming_at
    fields = {}
    if not conversation.last_message_at or created_at >= conversation.last_message_at:
        fields.update(
            last_message_at=created_at,
            last_message_text=preview_text(text, attachments),
            last_message_outgoing=outgoing,
        )
    if outgoing:
        # Answering from the Instagram app also means the chat was read.
        fields['unread_count'] = 0
    else:
        fields['unread_count'] = F('unread_count') + 1
        if not previous_incoming or created_at > previous_incoming:
            fields['last_incoming_at'] = created_at
    DirectConversation.objects.filter(pk=conversation.pk).update(**fields)
    conversation.refresh_from_db()

    if not outgoing:
        if new_chat or not conversation.username:
            update_profile(conversation, force=True)
        if not conversation.lead_id:
            phone = find_phone(text)
            if phone:
                try:
                    link_lead(conversation, phone, comment=text)
                except ValueError:
                    pass
        quiet = previous_incoming is None or created_at - previous_incoming >= NOTIFY_AFTER_SILENCE
        if quiet or conversation.notified_at is None:
            DirectConversation.objects.filter(pk=conversation.pk).update(notified_at=timezone.now())
            _in_background(_announce, conversation, preview_text(text, attachments))
    return message


def _events(entry):
    """Messaging events from both webhook shapes: entry.messaging[] and entry.changes[].value."""
    for event in entry.get('messaging') or []:
        yield event
    for change in entry.get('changes') or []:
        value = change.get('value') or {}
        if change.get('field') in ('messages', 'message_edit', 'messaging_seen', 'message_reactions') and value:
            yield value


def handle_instagram_webhook(payload):
    account = InstagramAccount.objects.order_by('-updated_at').first()
    for entry in payload.get('entry') or []:
        business_id = str(entry.get('id') or (account.ig_user_id if account else ''))
        for event in _events(entry):
            try:
                _handle_event(event, business_id)
            except Exception:  # noqa: BLE001 — one bad event must not drop the rest
                logger.exception('Instagram Direct event failed')


def _handle_event(event, business_id):
    sender = str((event.get('sender') or {}).get('id') or '')
    recipient = str((event.get('recipient') or {}).get('id') or '')
    message = event.get('message')
    if message:
        mid = message.get('mid') or ''
        if message.get('is_deleted'):
            DirectMessage.objects.filter(mid=mid).update(is_deleted=True, text='', attachments=[], updated_at=timezone.now())
            return
        if message.get('is_unsupported'):
            message = {**message, 'text': message.get('text') or UNSUPPORTED}
        outgoing = bool(message.get('is_echo')) or (business_id and sender == business_id)
        save_message(
            client_id=recipient if outgoing else sender,
            mid=mid,
            outgoing=outgoing,
            text=message.get('text') or '',
            attachments=_attachments(message),
            created_at=_from_ms(event.get('timestamp')),
        )
        return
    edit = event.get('message_edit')
    if edit and edit.get('mid') and edit.get('text') is not None:
        DirectMessage.objects.filter(mid=edit['mid']).update(text=edit['text'], updated_at=timezone.now())
        return
    read = event.get('read')
    if read and sender and sender != business_id:
        seen_at = _from_ms(event.get('timestamp'))
        if read.get('mid'):
            read_message = DirectMessage.objects.filter(mid=read['mid']).first()
            if read_message:
                seen_at = max(seen_at, read_message.created_at)
        conversation = DirectConversation.objects.filter(igsid=sender).first()
        if conversation and (not conversation.client_seen_at or seen_at > conversation.client_seen_at):
            conversation.client_seen_at = seen_at
            conversation.save(update_fields=['client_seen_at'])


# --- Sending --------------------------------------------------------------------------------

def can_reply(conversation):
    return bool(conversation.last_incoming_at and timezone.now() - conversation.last_incoming_at < REPLY_WINDOW)


def _send(conversation, message_body, user, text='', attachments=None):
    account = get_account()
    if account is None:
        raise InstagramError(tr('Instagram не подключён'))
    if not can_reply(conversation):
        raise InstagramError(tr('Прошло больше 24 часов после последнего сообщения клиента — ответьте из приложения Instagram.'))
    result = _api(
        account, 'POST', 'me/messages',
        body={'recipient': {'id': conversation.igsid}, 'message': message_body},
        timeout=15,
    )
    mid = result.get('message_id')
    if not mid:
        raise InstagramError(tr('Instagram не подтвердил отправку'))
    message = save_message(
        client_id=conversation.igsid, mid=mid, outgoing=True, text=text, attachments=attachments, user=user,
    )
    return message or DirectMessage.objects.get(mid=mid)


def send_text(conversation, text, user=None):
    text = (text or '').strip()
    if not text:
        raise InstagramError(tr('Пустое сообщение'))
    if len(text) > MAX_TEXT:
        raise InstagramError(tr('Слишком длинное сообщение: не больше {0} символов', MAX_TEXT))
    return _send(conversation, {'text': text}, user, text=text)


def send_image(conversation, public_url, user=None):
    return _send(
        conversation,
        {'attachment': {'type': 'image', 'payload': {'url': public_url}}},
        user,
        attachments=[{'type': 'image', 'url': public_url, 'title': ''}],
    )


def mark_seen(conversation):
    """Show "Просмотрено" to the client; best effort, in the background."""
    account = InstagramAccount.objects.order_by('-updated_at').first()
    if account is None or not can_reply(conversation):
        return

    def run(account, igsid):
        try:
            _api(account, 'POST', 'me/messages', body={'recipient': {'id': igsid}, 'sender_action': 'mark_seen'}, timeout=5)
        except InstagramError:
            pass

    _in_background(run, account, conversation.igsid)


# --- History --------------------------------------------------------------------------------

def sync_history(conversations=50, messages=30):
    """Load recent chats that were written before the CRM was connected. Returns (chats, new messages)."""
    account = get_account()
    if account is None:
        raise InstagramError(tr('Instagram не подключён'))
    message_fields = f'messages.limit({messages}){{id,created_time,from,to,message,attachments}}'
    params = {'platform': 'instagram', 'limit': conversations, 'fields': f'id,updated_time,participants,{message_fields}'}
    try:
        data = _api(account, 'GET', 'me/conversations', params, timeout=30)
    except InstagramError:
        params['fields'] = f'id,updated_time,participants,messages.limit({messages}){{id,created_time,from,to,message}}'
        data = _api(account, 'GET', 'me/conversations', params, timeout=30)
    business_ids = {account.ig_user_id}
    chats = saved = 0
    for chat in data.get('data') or []:
        people = (chat.get('participants') or {}).get('data') or []
        client = next(
            (p for p in people if str(p.get('id')) not in business_ids and p.get('username') != account.username),
            None,
        )
        if not client:
            continue
        chats += 1
        conversation, _ = DirectConversation.objects.get_or_create(igsid=str(client['id']))
        if client.get('username') and not conversation.username:
            conversation.username = client['username']
            conversation.save(update_fields=['username'])
        for item in reversed((chat.get('messages') or {}).get('data') or []):
            sender = (item.get('from') or {})
            outgoing = str(sender.get('id')) in business_ids or sender.get('username') == account.username
            attachments = []
            for attachment in (item.get('attachments') or {}).get('data') or []:
                image = (attachment.get('image_data') or {}).get('url')
                video = (attachment.get('video_data') or {}).get('url')
                if image:
                    attachments.append({'type': 'image', 'url': image, 'title': ''})
                elif video:
                    attachments.append({'type': 'video', 'url': video, 'title': ''})
                elif attachment.get('file_url'):
                    attachments.append({'type': 'file', 'url': attachment['file_url'], 'title': ''})
            created = timezone.now()
            if item.get('created_time'):
                try:
                    created = datetime.strptime(item['created_time'], '%Y-%m-%dT%H:%M:%S%z')
                except ValueError:
                    pass
            if DirectMessage.objects.filter(mid=item.get('id')).exists():
                continue
            message = DirectMessage.objects.create(
                conversation=conversation, mid=item['id'],
                direction=DirectMessage.Direction.OUT if outgoing else DirectMessage.Direction.IN,
                text=item.get('message') or '', attachments=attachments, created_at=created,
            )
            saved += 1
            fields = set()
            if not conversation.last_message_at or created >= conversation.last_message_at:
                conversation.last_message_at = created
                conversation.last_message_text = preview_text(message.text, attachments)
                conversation.last_message_outgoing = outgoing
                fields |= {'last_message_at', 'last_message_text', 'last_message_outgoing'}
            if not outgoing and (not conversation.last_incoming_at or created > conversation.last_incoming_at):
                conversation.last_incoming_at = created
                fields.add('last_incoming_at')
            if fields:
                conversation.save(update_fields=list(fields))
        update_profile(conversation)
    return chats, saved
