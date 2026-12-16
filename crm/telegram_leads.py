import logging
from html import escape

from asgiref.sync import async_to_sync
from django.conf import settings
from django.utils.translation import override


logger = logging.getLogger(__name__)


def format_request_message(lead, created, request_info):
    """A request from an ad form: who, from where, the answers, and a call-now nudge."""
    from .lead_intake import source_label

    label = source_label(request_info.get('source')) or '📥 Онлайн'
    heading = f'Новая заявка · {label}' if created else f'Повторная заявка · {label}'
    lines = [
        f'<b>🔥 {escape(heading)}</b>\n',
        f'<b>Имя:</b> {escape(lead.name)}',
        f'<b>Телефон:</b> {escape(lead.phone)}',
    ]
    if request_info.get('detail'):
        lines.append(f'<b>Реклама:</b> {escape(request_info["detail"])}')
    comment = request_info.get('comment') or ''
    if comment:
        if len(comment) > 2500:
            comment = comment[:2499] + '…'
        lines.append(f'<b>Ответы:</b>\n{escape(comment)}')
    if not created:
        lines.append(f'<b>Уже был в базе:</b> {escape(str(lead.employee) if lead.employee_id else "менеджер не указан")}')
    lines.append('\n📞 Позвоните клиенту как можно скорее.')
    return '\n'.join(lines)


CALL_LABELS = {'outgoing': 'Звонок: мы позвонили', 'incoming': 'Звонок: позвонил сам'}


def format_lead_message(lead, contact_type, created=True, car_interest=None, request_info=None, call_direction=''):
    if request_info is not None:
        return format_request_message(lead, created, request_info)
    employee = str(lead.employee) if lead.employee_id else 'Не указан'
    if contact_type == 'call':
        interaction = CALL_LABELS.get(call_direction, 'Звонок')
    else:
        interaction = 'Посетил автосалон'
    heading = 'Новый лид' if created else 'Новое обращение лида'
    comment = lead.comment or '—'
    if len(comment) > 2500:
        comment = comment[:2499] + '…'
    next_action = (
        lead.next_action_date.strftime('%d.%m.%Y')
        if lead.next_action_date
        else 'Не указана'
    )
    car_line = ''
    interests = car_interest if isinstance(car_interest, (list, tuple)) else [car_interest] if car_interest else []
    if interests:
        from .lead_cars import wish_colors

        rows = []
        for interest in interests:
            on_sale = bool(interest.vehicle and interest.vehicle.status == 'for_sale')
            if interest.notify_when_available:
                state = 'нет в нужном цвете' if on_sale else 'нет в наличии'
                state += ' · сообщить при наличии'
            else:
                state = 'в наличии' if on_sale else 'нет в наличии'
            colors = wish_colors(interest)
            rows.append(
                f'{escape(interest.vehicle_label)} ({state})'
                + (f'\n    цвет: {escape(colors)}' if colors else '')
            )
        if len(rows) == 1:
            car_line = f'<b>Интересует машина:</b> {rows[0]}\n'
        else:
            car_line = '<b>Интересуют машины:</b>\n' + ''.join(f'{n}. {row}\n' for n, row in enumerate(rows, 1))
    return (
        f'<b>🔔 {heading}</b>\n\n'
        f'<b>Имя:</b> {escape(lead.name)}\n'
        f'<b>Телефон:</b> {escape(lead.phone)}\n'
        f'<b>Тип обращения:</b> {interaction}\n'
        f'<b>Кто обслужил:</b> {escape(employee)}\n'
        f'<b>Оценка менеджера:</b> {f"{lead.manager_rating}/10" if lead.manager_rating else "—"}\n'
        f'{car_line}'
        f'<b>Дата покупки / повторного звонка:</b> {next_action}\n'
        f'<b>Комментарий:</b> {escape(comment)}'
    )


async def _send_lead_message(text):
    from aiogram import Bot
    from aiogram.enums import ParseMode

    bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
    try:
        await bot.send_message(
            chat_id=settings.TELEGRAM_LEADS_CHAT_ID,
            text=text,
            parse_mode=ParseMode.HTML,
        )
    finally:
        await bot.session.close()


def notify_text(text):
    """Send ready HTML text to the leads group; never raises."""
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_LEADS_CHAT_ID:
        return False
    try:
        async_to_sync(_send_lead_message)(text)
        return True
    except Exception:
        logger.exception('Could not send a message to Telegram')
        return False


def notify_lead_saved(lead, contact_type, created=True, car_interest=None, request_info=None, call_direction=''):
    """Notify Telegram without making lead creation depend on Telegram uptime."""
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_LEADS_CHAT_ID:
        return False
    try:
        with override('ru'):  # one group reads it, whatever language the manager works in
            text = format_lead_message(
                lead,
                contact_type,
                created=created,
                car_interest=car_interest,
                request_info=request_info,
                call_direction=call_direction,
            )
        async_to_sync(_send_lead_message)(text)
        return True
    except Exception:
        logger.exception('Could not send lead #%s to Telegram', lead.pk)
        return False
