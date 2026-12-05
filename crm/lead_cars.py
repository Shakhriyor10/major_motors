"""Cars that leads ask about, and "notify me when it is in stock" reminders.

A wish is fulfilled when the chosen car itself is back on sale, or when a new
car with the same name arrives after the wish was recorded (new arrivals are
usually added as new vehicles, not by re-activating the old one).
"""
import re
from html import escape

from django.db.models import Exists, OuterRef
from django.utils import timezone

from .models import LeadCarInterest, LeadEntry, Vehicle


AVAILABLE_STATUS = Vehicle.VehicleStatus.FOR_SALE


def normalize_name(name):
    return re.sub(r'\s+', ' ', (name or '').strip()).casefold()


def format_price(amount, currency):
    if not amount:
        return ''
    text = f'{int(round(amount)):,}'.replace(',', ' ')
    return f'${text}' if currency == Vehicle.Currency.USD else f'{text} сум'


def current_price_label(vehicle):
    """"Текущая цена": the sale price, or the purchase price when none is set."""
    if vehicle.sale_price:
        return format_price(vehicle.sale_price, vehicle.sale_currency)
    return format_price(vehicle.purchase_price, vehicle.purchase_currency)


def vehicle_label(vehicle):
    price = current_price_label(vehicle)
    return f'{vehicle.name} — {price}' if price else vehicle.name


def vehicle_picker_options():
    """Every car we have or had (not sold), cars on sale first."""
    vehicles = list(
        Vehicle.objects.exclude(status=Vehicle.VehicleStatus.SOLD)
        .only('id', 'name', 'make', 'model', 'year', 'color', 'status', 'sale_price',
              'sale_currency', 'purchase_price', 'purchase_currency', 'created_at')
        .order_by('name', '-created_at')
    )
    on_sale_by_name = {}
    for vehicle in vehicles:
        if vehicle.status == AVAILABLE_STATUS:
            on_sale_by_name.setdefault(normalize_name(vehicle.name), vehicle)
    options = []
    for vehicle in vehicles:
        available = vehicle.status == AVAILABLE_STATUS
        twin = None if available else on_sale_by_name.get(normalize_name(vehicle.name))
        details = ' '.join(str(part) for part in (vehicle.make, vehicle.model, vehicle.year or '', vehicle.color) if part)
        options.append({
            'id': vehicle.id,
            'name': vehicle.name,
            'details': details,
            'price': current_price_label(vehicle),
            'available': available,
            'status': vehicle.get_status_display(),
            'twin_id': twin.id if twin else None,
            'twin_price': current_price_label(twin) if twin else '',
        })
    options.sort(key=lambda option: (not option['available'], normalize_name(option['name'])))
    return options


def record_car_interest(lead, vehicle_id, notify, comment, contact=None, employee_id=None, user=None):
    """Save the car chosen in the add-lead form; returns the interest or None."""
    vehicle = Vehicle.objects.filter(pk=vehicle_id).first() if vehicle_id else None
    if not vehicle:
        return None
    # "Notify" only makes sense for a car that is not on sale right now.
    notify = bool(notify) and vehicle.status != AVAILABLE_STATUS
    existing = None
    if notify:
        existing = lead.car_interests.filter(
            vehicle=vehicle, notify_when_available=True, resolved_at__isnull=True, available_since__isnull=True
        ).first()
    if existing:
        # The client asked about the same car again: keep one waiting wish.
        if comment and comment not in existing.comment:
            existing.comment = f'{existing.comment}\n{comment}'.strip()
        existing.contact = contact or existing.contact
        existing.employee_id = employee_id or existing.employee_id
        existing.save(update_fields=['comment', 'contact', 'employee'])
        return existing
    return LeadCarInterest.objects.create(
        lead=lead,
        contact=contact,
        vehicle=vehicle,
        vehicle_label=vehicle_label(vehicle),
        notify_when_available=notify,
        comment=comment,
        employee_id=employee_id,
        created_by=user if user and user.is_authenticated else None,
    )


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


def sync_car_interests():
    """Mark wishes whose car is on sale; put them back to waiting if it is gone again.

    Returns wishes that are available but the group was not told yet.
    """
    interests = list(_open_interests())
    if not interests:
        return []
    names = {normalize_name(i.vehicle.name if i.vehicle else i.vehicle_label.split(' — ')[0]) for i in interests}
    on_sale = {}
    for vehicle in Vehicle.objects.filter(status=AVAILABLE_STATUS).order_by('-created_at'):
        key = normalize_name(vehicle.name)
        if key in names:
            on_sale.setdefault(key, []).append(vehicle)

    now = timezone.now()
    to_notify = []
    for interest in interests:
        if interest.vehicle and interest.vehicle.status == AVAILABLE_STATUS:
            match = interest.vehicle
        else:
            name = interest.vehicle.name if interest.vehicle else interest.vehicle_label.split(' — ')[0]
            match = next(
                (v for v in on_sale.get(normalize_name(name), []) if v.created_at > interest.created_at),
                None,
            )
        if match and not interest.available_since:
            interest.available_vehicle = match
            interest.available_since = now
            interest.save(update_fields=['available_vehicle', 'available_since'])
        elif not match and interest.available_since:
            # Sold or hidden again before anyone called: wait for the next one.
            interest.available_vehicle = None
            interest.available_since = None
            interest.notified_at = None
            interest.save(update_fields=['available_vehicle', 'available_since', 'notified_at'])
        if interest.available_since and not interest.notified_at:
            to_notify.append(interest)
    return to_notify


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
    latest = interests[0] if interests else None
    return {
        'need_call': need_call,
        'waiting': waiting,
        'latest': latest if latest and not latest.notify_when_available else None,
    }


def car_call_due_exists():
    """Subquery: the lead has a car that arrived and nobody called yet."""
    return Exists(LeadCarInterest.objects.filter(
        lead=OuterRef('pk'),
        notify_when_available=True,
        resolved_at__isnull=True,
        available_since__isnull=False,
    ))


def car_waiting_exists():
    return Exists(LeadCarInterest.objects.filter(
        lead=OuterRef('pk'),
        notify_when_available=True,
        resolved_at__isnull=True,
        available_since__isnull=True,
    ))
