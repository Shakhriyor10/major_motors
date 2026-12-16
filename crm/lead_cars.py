"""Cars that leads ask about, and "notify me when it is in stock" reminders.

A wish is fulfilled when the chosen car itself is back on sale, or when a new
car with the same name arrives after the wish was recorded (new arrivals are
usually added as new vehicles, not by re-activating the old one).
"""
import json
import re
from html import escape

from datetime import timedelta

from django.db.models import Exists, OuterRef
from django.utils import timezone

from django.utils.translation import override

from .colors import BODY_LABELS, INTERIOR_LABELS, clean_keys, describe_wish, parse_keys
from .i18n import tr
from .models import LeadCarInterest, LeadEntry, Vehicle


AVAILABLE_STATUS = Vehicle.VehicleStatus.FOR_SALE
# How long a lead stays under the "recently called" filter after "Called" was pressed.
CALLED_RECENT_DAYS = 7


def normalize_name(name):
    return re.sub(r'\s+', ' ', (name or '').strip()).casefold()


def format_price(amount, currency):
    if not amount:
        return ''
    text = f'{int(round(amount)):,}'.replace(',', ' ')
    return f'${text}' if currency == Vehicle.Currency.USD else f'{text} {tr("сум")}'


def current_price_label(vehicle):
    """"Текущая цена": the sale price, or the purchase price when none is set."""
    if vehicle.sale_price:
        return format_price(vehicle.sale_price, vehicle.sale_currency)
    return format_price(vehicle.purchase_price, vehicle.purchase_currency)


def vehicle_label(vehicle):
    price = current_price_label(vehicle)
    return f'{vehicle.name} — {price}' if price else vehicle.name


def interest_name(interest):
    return interest.vehicle.name if interest.vehicle else interest.vehicle_label.split(' — ')[0]


def color_match(vehicle, body_keys, interior_keys):
    """'yes', 'no', or 'unknown' when the car card has no colour for a wished part."""
    results = []
    for wanted, have in ((body_keys, vehicle.body_color_list), (interior_keys, vehicle.interior_color_list)):
        if not wanted:
            results.append('yes')
        elif not have:
            results.append('unknown')
        else:
            results.append('yes' if set(wanted) & set(have) else 'no')
    if 'no' in results:
        return 'no'
    return 'unknown' if 'unknown' in results else 'yes'


def _on_sale_by_name(names=None):
    on_sale = {}
    for vehicle in Vehicle.objects.filter(status=AVAILABLE_STATUS).order_by('-created_at'):
        key = normalize_name(vehicle.name)
        if names is None or key in names:
            on_sale.setdefault(key, []).append(vehicle)
    return on_sale


def vehicle_picker_options():
    """Every car we have or had (not sold), cars on sale first, with their colours."""
    vehicles = list(
        Vehicle.objects.exclude(status=Vehicle.VehicleStatus.SOLD)
        .only('id', 'name', 'make', 'model', 'year', 'color', 'body_colors', 'interior_colors', 'status',
              'sale_price', 'sale_currency', 'purchase_price', 'purchase_currency', 'created_at')
        .order_by('name', '-created_at')
    )
    options = []
    for vehicle in vehicles:
        details = ' '.join(str(part) for part in (vehicle.make, vehicle.model, vehicle.year or '') if part)
        body = vehicle.body_color_list
        interior = vehicle.interior_color_list
        colors = describe_wish(body, interior)
        options.append({
            'id': vehicle.id,
            'name': vehicle.name,
            'name_key': normalize_name(vehicle.name),
            'details': ' · '.join(part for part in (details, colors) if part),
            'price': current_price_label(vehicle),
            'available': vehicle.status == AVAILABLE_STATUS,
            'status': vehicle.get_status_display(),
            'body': body,
            'interior': interior,
        })
    options.sort(key=lambda option: (not option['available'], option['name_key']))
    return options


def best_on_sale_match(name, body_keys, interior_keys, on_sale=None, seen_ids=None):
    """The on-sale car of this model that fits the wish: (vehicle, 'yes'|'unknown') or (None, None).

    A car with no colour in its card counts only if it was not on sale yet when
    the wish was saved (seen_ids), so a known-black car does not trigger forever.
    """
    on_sale = on_sale if on_sale is not None else _on_sale_by_name({normalize_name(name)})
    unknown = None
    for vehicle in on_sale.get(normalize_name(name), []):
        result = color_match(vehicle, body_keys, interior_keys)
        if result == 'yes':
            return vehicle, 'yes'
        if result == 'unknown' and unknown is None and (seen_ids is None or vehicle.id not in seen_ids):
            unknown = vehicle
    return (unknown, 'unknown') if unknown else (None, None)


def record_car_interest(lead, vehicle_id, notify, comment, contact=None, employee_id=None, user=None,
                        body_colors=(), interior_colors=()):
    """Save the car chosen in the add-lead form; returns the interest or None."""
    vehicle = Vehicle.objects.filter(pk=vehicle_id).first() if vehicle_id else None
    if not vehicle:
        return None
    body = clean_keys(body_colors, BODY_LABELS)
    interior = clean_keys(interior_colors, INTERIOR_LABELS)
    body_keys, interior_keys = parse_keys(body), parse_keys(interior)
    on_sale = _on_sale_by_name({normalize_name(vehicle.name)})
    _, kind = best_on_sale_match(vehicle.name, body_keys, interior_keys, on_sale, seen_ids=set())
    # "Notify" only makes sense when no car of this model in the wished colours is on sale
    # (a car with no colour in its card may still be the wrong one, so it does not block).
    notify = bool(notify) and kind != 'yes'
    seen_ids = ','.join(str(v.id) for v in on_sale.get(normalize_name(vehicle.name), []))
    existing = None
    if notify:
        existing = lead.car_interests.filter(
            vehicle=vehicle, body_colors=body, interior_colors=interior, notify_when_available=True,
            resolved_at__isnull=True, available_since__isnull=True,
        ).first()
    if existing:
        # The client asked about the same car again: keep one waiting wish.
        if comment and comment not in existing.comment:
            existing.comment = f'{existing.comment}\n{comment}'.strip()
        existing.contact = contact or existing.contact
        existing.employee_id = employee_id or existing.employee_id
        existing.save(update_fields=['comment', 'contact', 'employee'])
        return existing
    with override('ru'):  # saved text does not depend on the manager's language
        label = vehicle_label(vehicle)
    return LeadCarInterest.objects.create(
        lead=lead,
        contact=contact,
        vehicle=vehicle,
        vehicle_label=label,
        body_colors=body,
        interior_colors=interior,
        seen_vehicle_ids=seen_ids,
        notify_when_available=notify,
        comment=comment,
        employee_id=employee_id,
        created_by=user if user and user.is_authenticated else None,
    )


MAX_CARS_PER_CONTACT = 10


def parse_car_choices(post):
    """Cars picked in the add-lead form: the ones added to the list plus the one still in the picker.

    Each item is (vehicle_id, body colour keys, interior colour keys, notify). Repeats are dropped.
    """
    items = []
    try:
        data = json.loads(post.get('cars_json') or '[]')
    except ValueError:
        data = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        body, interior = item.get('body'), item.get('interior')
        items.append((
            str(item.get('vehicle_id') or '').strip(),
            [str(key) for key in body] if isinstance(body, list) else [],
            [str(key) for key in interior] if isinstance(interior, list) else [],
            bool(item.get('notify')),
        ))
    current = (post.get('vehicle_id') or '').strip()
    if current:
        items.append((
            current,
            post.getlist('car_body_colors'),
            post.getlist('car_interior_colors'),
            post.get('car_notify') == '1',
        ))
    unique, seen = [], set()
    for vehicle_id, body, interior, notify in items:
        if not vehicle_id.isdigit():
            continue
        key = (vehicle_id, tuple(sorted(set(body))), tuple(sorted(set(interior))))
        if key in seen:
            continue
        seen.add(key)
        unique.append((vehicle_id, body, interior, notify))
    return unique[:MAX_CARS_PER_CONTACT]


def resolve_called(lead):
    """A new call or visit after the car arrived means the client was reached."""
    return lead.car_interests.filter(
        notify_when_available=True, resolved_at__isnull=True, available_since__isnull=False
    ).update(resolved_at=timezone.now())


def _open_interests():
    return (
        LeadCarInterest.objects.filter(notify_when_available=True, resolved_at__isnull=True)
        .exclude(lead__status=LeadEntry.Status.CLOSED)
        .select_related('lead', 'lead__employee', 'vehicle', 'available_vehicle', 'employee')
    )


def _seen_ids(interest):
    if interest.seen_vehicle_ids is None:
        return None
    return {int(i) for i in interest.seen_vehicle_ids.split(',') if i.strip().isdigit()}


def sync_car_interests():
    """Mark wishes whose car (model + colours) is on sale; back to waiting if it is gone.

    Returns wishes that are available but the group was not told yet.
    """
    interests = list(_open_interests())
    if not interests:
        return []
    on_sale = _on_sale_by_name({normalize_name(interest_name(i)) for i in interests})

    now = timezone.now()
    to_notify = []
    for interest in interests:
        seen = _seen_ids(interest)
        if seen is None:
            # Wishes saved before colours existed: a twin must be a new arrival.
            seen = {
                v.id for v in on_sale.get(normalize_name(interest_name(interest)), [])
                if v.created_at <= interest.created_at and v.id != interest.vehicle_id
            }
            candidates = {k: [v for v in vs if v.id not in seen] for k, vs in on_sale.items()}
        else:
            candidates = on_sale
        match, _ = best_on_sale_match(
            interest_name(interest), parse_keys(interest.body_colors), parse_keys(interest.interior_colors),
            candidates, seen_ids=seen,
        )
        if match and not interest.available_since:
            interest.available_vehicle = match
            interest.available_since = now
            interest.save(update_fields=['available_vehicle', 'available_since'])
        elif not match and interest.available_since:
            # Sold, hidden or recoloured before anyone called: wait for the next one.
            interest.available_vehicle = None
            interest.available_since = None
            interest.notified_at = None
            interest.save(update_fields=['available_vehicle', 'available_since', 'notified_at'])
        if interest.available_since and not interest.notified_at:
            to_notify.append(interest)
    return to_notify


def wish_colors(interest):
    return describe_wish(parse_keys(interest.body_colors), parse_keys(interest.interior_colors))


def mark_notified(interest_id):
    LeadCarInterest.objects.filter(pk=interest_id, notified_at__isnull=True).update(notified_at=timezone.now())


def car_ready_text(interest):
    lead = interest.lead
    car = interest.available_vehicle or interest.vehicle
    manager = interest.employee or lead.employee
    asked_on = timezone.localtime(interest.created_at).strftime('%d.%m.%Y')
    lines = [
        '<b>🚗 Машина в наличии — позвоните клиенту!</b>',
        '',
        f'<b>Машина:</b> {escape(vehicle_label(car) if car else interest.vehicle_label)}',
        f'<b>Клиент:</b> {escape(lead.name)}',
        f'<b>Телефон:</b> {escape(lead.phone)}',
        f'<b>Менеджер:</b> {escape(str(manager) if manager else "Не указан")}',
        f'<b>Спрашивал:</b> {asked_on}',
    ]
    wished = wish_colors(interest)
    if wished:
        lines.insert(3, f'<b>Хотел цвет:</b> {escape(wished)}')
        if car and color_match(car, parse_keys(interest.body_colors), parse_keys(interest.interior_colors)) == 'unknown':
            lines.insert(4, '⚠️ <i>В карточке машины цвет не указан — уточните цвет перед звонком</i>')
        elif car:
            have = describe_wish(car.body_color_list, car.interior_color_list)
            if have:
                lines.insert(4, f'<b>В наличии:</b> {escape(have)}')
    if interest.comment:
        lines.append(f'<b>Комментарий:</b> {escape(interest.comment[:1000])}')
    return '\n'.join(lines)


def describe_lead_cars(lead):
    """Labels for the leads list from prefetched car_interests."""
    interests = list(lead.car_interests.all())
    need_call = [i for i in interests if i.needs_call]
    for interest in need_call:
        interest.available_vehicle_price = (
            current_price_label(interest.available_vehicle) if interest.available_vehicle else ''
        )
    waiting = [i for i in interests if i.is_waiting]
    called_since = timezone.now() - timedelta(days=CALLED_RECENT_DAYS)
    called = [i for i in interests if i.notify_when_available and i.resolved_at and i.resolved_at >= called_since]
    for interest in interests:
        interest.colors_label = wish_colors(interest)
    # Cars asked about on the last visit or call (several when the client compared models).
    recent = []
    if interests:
        latest = interests[0]
        same_visit = [i for i in interests if latest.contact_id and i.contact_id == latest.contact_id]
        recent = [i for i in (same_visit or [latest]) if not i.notify_when_available]
    return {
        'need_call': need_call,
        'called': called,
        'waiting': waiting,
        'recent': recent,
    }


def car_call_due_exists():
    """Subquery: the lead has a car that arrived and nobody called yet."""
    return Exists(LeadCarInterest.objects.filter(
        lead=OuterRef('pk'),
        notify_when_available=True,
        resolved_at__isnull=True,
        available_since__isnull=False,
    ))


def car_called_recent_exists():
    """Subquery: someone marked "called" about an arrived car in the last days."""
    return Exists(LeadCarInterest.objects.filter(
        lead=OuterRef('pk'),
        notify_when_available=True,
        resolved_at__gte=timezone.now() - timedelta(days=CALLED_RECENT_DAYS),
    ))


def car_waiting_exists():
    return Exists(LeadCarInterest.objects.filter(
        lead=OuterRef('pk'),
        notify_when_available=True,
        resolved_at__isnull=True,
        available_since__isnull=True,
    ))
