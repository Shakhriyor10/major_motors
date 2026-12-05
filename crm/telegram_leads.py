import logging
from html import escape

from asgiref.sync import async_to_sync
from django.conf import settings


logger = logging.getLogger(__name__)


def format_lead_message(lead, contact_type, created=True, car_interest=None):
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
        if car_interest.comment:
            car_line += f'<b>Комментарий по машине:</b> {escape(car_interest.comment[:1000])}\n'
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


def notify_lead_saved(lead, contact_type, created=True, car_interest=None):
    """Notify Telegram without making lead creation depend on Telegram uptime."""
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_LEADS_CHAT_ID:
        return False
    try:
        async_to_sync(_send_lead_message)(
            format_lead_message(lead, contact_type, created=created, car_interest=car_interest)
        )
        return True
    except Exception:
        logger.exception('Could not send lead #%s to Telegram', lead.pk)
        return False
