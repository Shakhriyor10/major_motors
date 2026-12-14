"""Pages and JSON endpoints of the Instagram Direct inbox (/direct/)."""
import os
import uuid

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from . import instagram_direct as direct
from .i18n import tr
from .models import DirectConversation, DirectMessage


IMAGE_TYPES = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/gif': '.gif', 'image/webp': '.webp'}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
LIST_LIMIT = 200
FIRST_PAGE = 60


def _iso(value):
    return value.isoformat() if value else None


def _conversation_json(conversation):
    lead = conversation.lead
    last_text = conversation.last_message_text
    return {
        'id': conversation.pk,
        'title': conversation.title,
        'name': conversation.name,
        'username': conversation.username,
        'pic': conversation.profile_pic,
        'last_text': tr(last_text) if last_text in direct.PREVIEWS or last_text == direct.UNSUPPORTED else last_text,
        'last_at': _iso(conversation.last_message_at),
        'last_outgoing': conversation.last_message_outgoing,
        'unread': conversation.unread_count,
        'lead': {'id': lead.pk, 'name': lead.name, 'phone': lead.phone} if lead else None,
    }


def _message_json(message):
    user = message.sent_by
    return {
        'id': message.pk,
        'out': message.direction == DirectMessage.Direction.OUT,
        'text': tr(message.text) if message.text == direct.UNSUPPORTED else message.text,
        'attachments': message.attachments,
        'at': _iso(message.created_at),
        'deleted': message.is_deleted,
        'by': (user.get_full_name() or user.get_username()) if user else '',
    }


def _chat_state(conversation):
    window_ends = conversation.last_incoming_at + direct.REPLY_WINDOW if conversation.last_incoming_at else None
    return {
        **_conversation_json(conversation),
        'can_reply': direct.can_reply(conversation),
        'window_ends': _iso(window_ends),
        'seen_at': _iso(conversation.client_seen_at),
    }


def unread_total():
    """Chats with unread messages (the menu badge counts chats, like Instagram)."""
    return DirectConversation.objects.filter(unread_count__gt=0).count()


@login_required
def inbox(request):
    account = None
    error = ''
    try:
        account = direct.get_account() if direct.is_configured() else None
    except direct.InstagramError as exc:
        error = str(exc)
    return render(request, 'crm/direct.html', {
        'account': account,
        'account_error': error,
        'open_id': request.GET.get('c', ''),
    })


@login_required
def updates(request):
    """Everything the open page needs since its last poll: chat list, new messages of the open chat."""
    conversations = DirectConversation.objects.select_related('lead').filter(last_message_at__isnull=False)
    data = {
        'now': _iso(timezone.now()),
        'unread_total': unread_total(),
        'conversations': [_conversation_json(c) for c in conversations[:LIST_LIMIT]],
    }
    chat_id = request.GET.get('c')
    if chat_id and chat_id.isdigit():
        conversation = DirectConversation.objects.select_related('lead').filter(pk=chat_id).first()
        if conversation:
            if request.GET.get('read') == '1' and conversation.unread_count:
                DirectConversation.objects.filter(pk=conversation.pk).update(unread_count=0)
                direct.mark_seen(conversation)
                conversation.unread_count = 0
                data['unread_total'] = unread_total()
                for item in data['conversations']:
                    if item['id'] == conversation.pk:
                        item['unread'] = 0
            messages = conversation.messages.select_related('sent_by')
            after = parse_datetime(request.GET.get('after') or '')
            before = request.GET.get('before')
            if before and before.isdigit():
                # Older messages when the manager scrolls up.
                first = DirectMessage.objects.filter(pk=before).first()
                page = list(messages.filter(
                    Q(created_at__lt=first.created_at) | Q(created_at=first.created_at, pk__lt=first.pk)
                ).order_by('-created_at', '-id')[:FIRST_PAGE]) if first else []
                page.reverse()
                data['older'] = [_message_json(m) for m in page]
                data['has_more'] = len(page) == FIRST_PAGE
            elif after:
                data['messages'] = [_message_json(m) for m in messages.filter(updated_at__gt=after)]
            else:
                page = list(messages.order_by('-created_at', '-id')[:FIRST_PAGE])
                page.reverse()
                data['messages'] = [_message_json(m) for m in page]
                data['has_more'] = len(page) == FIRST_PAGE
                data['full'] = True
            latest = conversation.messages.order_by('-updated_at').values_list('updated_at', flat=True).first()
            data['cursor'] = _iso(latest) if latest else None
            data['chat'] = _chat_state(conversation)
    return JsonResponse(data)


@login_required
def unread(request):
    return JsonResponse({'unread_total': unread_total()})


def _error(message, status=400):
    return JsonResponse({'ok': False, 'error': message}, status=status)


@login_required
@require_POST
def send(request, conversation_id):
    conversation = get_object_or_404(DirectConversation, pk=conversation_id)
    upload = request.FILES.get('image')
    try:
        if upload:
            extension = IMAGE_TYPES.get(upload.content_type)
            if not extension:
                return _error(tr('Можно отправить только фото: JPG, PNG, GIF или WEBP'))
            if upload.size > MAX_IMAGE_BYTES:
                return _error(tr('Фото больше 8 МБ'))
            path = default_storage.save(
                os.path.join('direct', timezone.localdate().strftime('%Y-%m'), f'{uuid.uuid4().hex}{extension}'),
                upload,
            )
            message = direct.send_image(conversation, f'{settings.SITE_URL}{settings.MEDIA_URL}{path}', request.user)
        else:
            message = direct.send_text(conversation, request.POST.get('text', ''), request.user)
    except direct.InstagramError as exc:
        return _error(str(exc), 502 if exc.code else 400)
    return JsonResponse({'ok': True, 'message': _message_json(message)})


@login_required
@require_POST
def make_lead(request, conversation_id):
    conversation = get_object_or_404(DirectConversation, pk=conversation_id)
    phone = direct.find_phone(request.POST.get('phone', '')) or direct.normalize_phone(request.POST.get('phone', ''))
    digits = ''.join(ch for ch in phone if ch.isdigit())
    if len(digits) < 9:
        return _error(tr('Введите номер телефона, например 90 123 45 67'))
    name = request.POST.get('name', '').strip()
    try:
        lead, created = direct.link_lead(conversation, phone, name=name, user=request.user)
    except ValueError:
        return _error(tr('Неверный номер телефона'))
    return JsonResponse({'ok': True, 'created': created, 'lead': {'id': lead.pk, 'name': lead.name, 'phone': lead.phone}})


@login_required
@require_POST
def sync(request):
    try:
        chats, saved = direct.sync_history()
    except direct.InstagramError as exc:
        return _error(str(exc), 502)
    return JsonResponse({'ok': True, 'chats': chats, 'messages': saved})
