import logging
from html import escape

from asgiref.sync import async_to_sync
from django.conf import settings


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


def format_lead_message(lead, contact_type, created=True, car_interest=None, request_info=None):
    if request_info is not None:
        return format_request_message(lead, created, request_info)
    employee = str(lead.employee) if lead.employee_id else 'Не указан'
    interaction = 'Позвонил' if contact_type == 'call' else 'Посетил автосалон'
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
    if car_interest:
        from .lead_cars import wish_colors

        on_sale = bool(car_interest.vehicle and car_interest.vehicle.status == 'for_sale')
        if car_interest.notify_when_available:
            state = 'нет в нужном цвете' if on_sale else 'нет в наличии'
            state += ' · сообщить при наличии'
        else:
            state = 'в наличии' if on_sale else 'нет в наличии'
        car_line = f'<b>Интересует машина:</b> {escape(car_interest.vehicle_label)} ({state})\n'
        colors = wish_colors(car_interest)
        if colors:
            car_line += f'<b>Желаемый цвет:</b> {escape(colors)}\n'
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


def notify_lead_saved(lead, contact_type, created=True, car_interest=None, request_info=None):
    """Notify Telegram without making lead creation depend on Telegram uptime."""
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_LEADS_CHAT_ID:
        return False
    try:
        async_to_sync(_send_lead_message)(
            format_lead_message(
                lead, contact_type, created=created, car_interest=car_interest, request_info=request_info
            )
        )
        return True
    except Exception:
        logger.exception('Could not send lead #%s to Telegram', lead.pk)
        return False
