from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models
from django.utils import timezone

User = get_user_model()


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SiteTheme(TimeStampedModel):
    class Preset(models.TextChoices):
        CLASSIC = 'classic', 'Major Classic'
        OCEAN = 'ocean', 'Ocean Blue'
        EMERALD = 'emerald', 'Emerald'
        VIOLET = 'violet', 'Royal Violet'
        MIDNIGHT = 'midnight', 'Midnight'
        GRAPHITE = 'graphite', 'Graphite'

    class Navigation(models.TextChoices):
        TOP = 'top', 'Сверху'
        SIDEBAR = 'sidebar', 'Слева'

    class CardStyle(models.TextChoices):
        ELEVATED = 'elevated', 'С тенью'
        BORDERED = 'bordered', 'С рамкой'
        GLASS = 'glass', 'Стекло'
        FLAT = 'flat', 'Плоские'

    class VehicleCardStyle(models.TextChoices):
        HORIZONTAL = 'horizontal', 'Горизонтальные'
        SQUARE = 'square', 'Квадратная сетка'
        COMPACT = 'compact', 'Компактные'
        MINIMAL = 'minimal', 'Минималистичные'

    primary_color = models.CharField(max_length=7, default='#b4232f')
    preset = models.CharField(max_length=16, choices=Preset.choices, default=Preset.CLASSIC)
    navigation = models.CharField(max_length=16, choices=Navigation.choices, default=Navigation.TOP)
    card_style = models.CharField(max_length=16, choices=CardStyle.choices, default=CardStyle.ELEVATED)
    radius = models.PositiveSmallIntegerField(default=16)
    compact = models.BooleanField(default=False)
    vehicle_card_style = models.CharField(max_length=16, choices=VehicleCardStyle.choices, default=VehicleCardStyle.HORIZONTAL)

    @classmethod
    def get_current(cls):
        theme, _ = cls.objects.get_or_create(pk=1)
        return theme

    def __str__(self):
        return f'Основной цвет: {self.primary_color}'


class Role(models.Model):
    class RoleName(models.TextChoices):
        ADMIN = 'admin', 'Админ'
        SALES_HEAD = 'sales_head', 'Руководитель отдела продаж'
        MANAGER = 'manager', 'Менеджер'
        CREDIT_SPECIALIST = 'credit_specialist', 'Кредитный специалист'
        ACCOUNTANT = 'accountant', 'Бухгалтер'
        LOGISTICS = 'logistics', 'Склад/логистика'
        SERVICE = 'service', 'Сервис/СТО'
        CALL_CENTER = 'call_center', 'Call-центр'

    name = models.CharField(max_length=64, choices=RoleName.choices, unique=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.get_name_display()


class RolePermission(models.Model):
    role = models.OneToOneField(Role, on_delete=models.CASCADE, related_name='permissions')
    can_view_finance = models.BooleanField(default=False)
    can_edit_prices = models.BooleanField(default=False)
    can_delete_deals = models.BooleanField(default=False)
    can_export_data = models.BooleanField(default=False)
    can_manage_inventory = models.BooleanField(default=False)
    can_manage_users = models.BooleanField(default=False)
    can_access_documents = models.BooleanField(default=False)

    def __str__(self):
        return f'Права: {self.role.get_name_display()}'


class EmployeeProfile(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='employee_profile')
    role = models.ForeignKey(Role, on_delete=models.PROTECT)
    phone = models.CharField(max_length=32, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f'{self.user} ({self.role.get_name_display()})'


class AuditEntry(models.Model):
    class ActionType(models.TextChoices):
        CREATE = 'create', 'Создание'
        UPDATE = 'update', 'Обновление'
        DELETE = 'delete', 'Удаление'
        LOGIN = 'login', 'Вход'
        EXPORT = 'export', 'Экспорт'

    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=32, choices=ActionType.choices)
    model_name = models.CharField(max_length=128)
    object_id = models.CharField(max_length=64)
    summary = models.CharField(max_length=255, blank=True)
    changes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_action_display()} {self.model_name} #{self.object_id}'


class LeadSource(models.Model):
    name = models.CharField(max_length=128, unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class LeadStage(models.Model):
    name = models.CharField(max_length=128, unique=True)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    is_won = models.BooleanField(default=False)
    is_lost = models.BooleanField(default=False)

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


class LossReason(models.Model):
    name = models.CharField(max_length=128, unique=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Customer(TimeStampedModel):
    class PurchaseType(models.TextChoices):
        CASH = 'cash', 'Наличные'
        CREDIT = 'credit', 'Кредит'
        LEASE = 'lease', 'Лизинг'
        TRADE_IN = 'trade_in', 'Обмен/трейд-ин'

    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=32)
    inn = models.CharField(max_length=16, blank=True)
    passport_series = models.CharField(max_length=16, blank=True)
    passport_number = models.CharField(max_length=32, blank=True)
    pinfl = models.CharField(max_length=32, blank=True)
    passport_issued_date = models.DateField(blank=True, null=True)
    passport_issued_by = models.CharField(max_length=255, blank=True)
    address = models.CharField(max_length=255, blank=True)
    telegram = models.CharField(max_length=64, blank=True)
    instagram = models.CharField(max_length=64, blank=True)
    lead_source = models.ForeignKey(LeadSource, on_delete=models.SET_NULL, null=True, blank=True)
    preferred_make = models.CharField(max_length=128, blank=True)
    preferred_model = models.CharField(max_length=128, blank=True)
    preferred_year = models.PositiveIntegerField(null=True, blank=True)
    budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    purchase_type = models.CharField(max_length=32, choices=PurchaseType.choices, blank=True)
    assigned_manager = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='customers',
    )
    notes = models.TextField(blank=True)
    contract_number = models.CharField(max_length=64, blank=True)
    contract_file = models.FileField(upload_to='customer_contracts/', blank=True, null=True)
    contract_file_second = models.FileField(upload_to='customer_contracts/', blank=True, null=True)
    power_of_attorney_file = models.FileField(
        upload_to='customer_powers_of_attorney/',
        blank=True,
        null=True,
    )

    def __str__(self):
        return self.full_name


class PowerOfAttorney(TimeStampedModel):
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='powers_of_attorney',
    )
    trustor_name = models.CharField(max_length=255, blank=True)
    company_full_text = models.TextField(blank=True)
    vehicle_name = models.CharField(max_length=255, blank=True)
    make = models.CharField(max_length=255, blank=True)
    model_year = models.CharField(max_length=64, blank=True)
    dvs = models.CharField(max_length=64, blank=True)
    new_status = models.CharField(max_length=64, blank=True)
    body_number = models.CharField(max_length=255, blank=True)
    engine_number = models.CharField(max_length=255, blank=True)
    engine_type = models.CharField(max_length=255, blank=True)
    color = models.CharField(max_length=255, blank=True)
    skd = models.CharField(max_length=255, blank=True)
    engine_volume = models.CharField(max_length=64, blank=True)
    euro = models.CharField(max_length=64, blank=True)
    year = models.CharField(max_length=64, blank=True)
    authorized_name_1 = models.CharField(max_length=255, blank=True)
    passport_1 = models.CharField(max_length=255, blank=True)
    passport_issued_date_1 = models.DateField(null=True, blank=True)
    passport_issued_by_1 = models.CharField(max_length=255, blank=True)
    authorized_name_2 = models.CharField(max_length=255, blank=True)
    passport_2 = models.CharField(max_length=255, blank=True)
    passport_issued_date_2 = models.DateField(null=True, blank=True)
    passport_issued_by_2 = models.CharField(max_length=255, blank=True)
    authorized_name_3 = models.CharField(max_length=255, blank=True)
    passport_3 = models.CharField(max_length=255, blank=True)
    passport_issued_date_3 = models.DateField(null=True, blank=True)
    passport_issued_by_3 = models.CharField(max_length=255, blank=True)
    start_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    logo_text = models.CharField(max_length=255, blank=True)
    logo_text_bold = models.BooleanField(default=True)
    logo_text_italic = models.BooleanField(default=False)
    logo_text_underline = models.BooleanField(default=False)
    logo_width = models.CharField(max_length=64, blank=True)
    logo_font_size = models.CharField(max_length=64, blank=True)
    logo_align = models.CharField(max_length=32, blank=True)
    logo_margin_top = models.CharField(max_length=64, blank=True)
    logo_margin_bottom = models.CharField(max_length=64, blank=True)
    logo_show_image = models.BooleanField(default=True)
    logo_image_data = models.TextField(blank=True)
    address_text = models.TextField(blank=True)
    header_city = models.CharField(max_length=255, blank=True)
    address_font_size = models.CharField(max_length=64, blank=True)
    address_bold = models.BooleanField(default=False)
    address_italic = models.BooleanField(default=True)
    address_underline = models.BooleanField(default=False)
    doc_text = models.TextField(blank=True)
    doc_show_image = models.BooleanField(default=True)
    doc_image_width = models.CharField(max_length=64, blank=True)
    doc_font_size = models.CharField(max_length=64, blank=True)
    doc_justify = models.CharField(max_length=32, blank=True)
    doc_margin_top = models.CharField(max_length=64, blank=True)
    doc_text_align = models.CharField(max_length=32, blank=True)
    doc_image_data = models.TextField(blank=True)

    def __str__(self):
        return f'Доверенность #{self.pk}'


class CustomerDocument(TimeStampedModel):
    class DocumentType(models.TextChoices):
        PASSPORT = 'passport', 'Паспорт'
        INCOME = 'income', 'Справка о доходах'
        CONSENT = 'consent', 'Согласие'
        OTHER = 'other', 'Другое'

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='documents')
    document_type = models.CharField(max_length=32, choices=DocumentType.choices)
    file = models.FileField(upload_to='customer_documents/')
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    restricted_to_role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return f'{self.get_document_type_display()} - {self.customer.full_name}'


class Interaction(TimeStampedModel):
    class InteractionType(models.TextChoices):
        CALL = 'call', 'Звонок'
        MESSAGE = 'message', 'Сообщение'
        MEETING = 'meeting', 'Встреча'

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='interactions')
    lead = models.ForeignKey('Lead', on_delete=models.SET_NULL, null=True, blank=True)
    interaction_type = models.CharField(max_length=32, choices=InteractionType.choices)
    channel = models.CharField(max_length=64, blank=True)
    summary = models.TextField(blank=True)
    occurred_at = models.DateTimeField()
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['-occurred_at']

    def __str__(self):
        return f'{self.customer.full_name}: {self.get_interaction_type_display()}'


class ReminderTask(TimeStampedModel):
    class TaskStatus(models.TextChoices):
        OPEN = 'open', 'Открыта'
        IN_PROGRESS = 'in_progress', 'В работе'
        DONE = 'done', 'Выполнена'
        CANCELED = 'canceled', 'Отменена'

    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True)
    lead = models.ForeignKey('Lead', on_delete=models.SET_NULL, null=True, blank=True)
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    due_at = models.DateTimeField()
    status = models.CharField(max_length=32, choices=TaskStatus.choices, default=TaskStatus.OPEN)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_tasks',
    )

    def __str__(self):
        return self.title


class Lead(TimeStampedModel):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='leads')
    stage = models.ForeignKey(LeadStage, on_delete=models.PROTECT)
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    source = models.ForeignKey(LeadSource, on_delete=models.SET_NULL, null=True, blank=True)
    loss_reason = models.ForeignKey(LossReason, on_delete=models.SET_NULL, null=True, blank=True)
    sla_minutes = models.PositiveIntegerField(default=10)
    first_response_at = models.DateTimeField(null=True, blank=True)
    last_contact_at = models.DateTimeField(null=True, blank=True)
    auto_assigned = models.BooleanField(default=False)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'Лид #{self.pk} - {self.customer.full_name}'


class LeadEntry(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = 'open', 'Открытый'
        WAITING = 'waiting', 'В ожидании'
        CLOSED = 'closed', 'Закрытый'

    class Source(models.TextChoices):
        # Empty value: the lead was added by hand in the CRM.
        INSTAGRAM = 'instagram', 'Instagram'
        FACEBOOK = 'facebook', 'Facebook'
        WEBSITE = 'website', 'Сайт'
        TELEGRAM = 'telegram', 'Telegram'
        OTHER = 'other', 'Другое'

    name = models.CharField(max_length=255)
    phone = models.CharField(max_length=32)
    source = models.CharField(
        max_length=16,
        choices=Source.choices,
        blank=True,
        default='',
        verbose_name='Источник',
    )
    source_detail = models.CharField(max_length=255, blank=True, verbose_name='Реклама / форма')
    comment = models.TextField(blank=True)
    visit_date = models.DateField(null=True, blank=True)
    visit_count = models.PositiveIntegerField(default=0)
    last_call_at = models.DateField(null=True, blank=True)
    call_count = models.PositiveIntegerField(default=0)
    next_action_date = models.DateField(
        null=True,
        blank=True,
        verbose_name='Дата покупки или повторного звонка',
    )
    next_action_notified_date = models.DateField(
        null=True,
        blank=True,
        editable=False,
        verbose_name='Дата действия, о которой уведомили',
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    employee = models.ForeignKey(
        'CashEmployee',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lead_entries',
    )
    manager_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        choices=[(i, str(i)) for i in range(1, 11)],
        verbose_name='Оценка менеджера',
    )

    def __str__(self):
        return f'{self.name} ({self.phone})'


class LeadContact(models.Model):
    """One visit or call of a lead, so the full contact history can be shown."""

    class ContactType(models.TextChoices):
        VISIT = 'visit', 'Посещение'
        CALL = 'call', 'Звонок'
        REQUEST = 'request', 'Онлайн-заявка'

    lead = models.ForeignKey(LeadEntry, on_delete=models.CASCADE, related_name='contacts')
    contact_type = models.CharField(max_length=16, choices=ContactType.choices, verbose_name='Тип обращения')
    source = models.CharField(
        max_length=16,
        choices=LeadEntry.Source.choices,
        blank=True,
        default='',
        verbose_name='Источник',
    )
    # Id of the request in the ad platform, so a repeated webhook does not create a second contact.
    external_id = models.CharField(max_length=64, blank=True, db_index=True, verbose_name='Внешний id заявки')
    contacted_on = models.DateField(default=timezone.localdate, verbose_name='Дата обращения')
    employee = models.ForeignKey(
        'CashEmployee',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lead_contacts',
        verbose_name='Кто обслужил',
    )
    comment = models.TextField(blank=True, verbose_name='Комментарий')
    manager_rating = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name='Оценка менеджера')
    next_action_date = models.DateField(null=True, blank=True, verbose_name='Следующая дата')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lead_contacts_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['contacted_on', 'created_at', 'id']
        verbose_name = 'Обращение лида'
        verbose_name_plural = 'Обращения лидов'

    def __str__(self):
        return f'{self.lead}: {self.get_contact_type_display()} {self.contacted_on:%d.%m.%Y}'


class ManagerRating(models.Model):
    """One manager rating per lead contact, so monthly points keep their history."""

    lead = models.ForeignKey(LeadEntry, on_delete=models.CASCADE, related_name='ratings')
    employee = models.ForeignKey(
        'CashEmployee',
        on_delete=models.CASCADE,
        related_name='manager_ratings',
        verbose_name='Менеджер',
    )
    score = models.PositiveSmallIntegerField(
        choices=[(i, str(i)) for i in range(1, 11)],
        verbose_name='Оценка',
    )
    rated_on = models.DateField(default=timezone.localdate, verbose_name='Дата оценки')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-rated_on', '-id']
        indexes = [models.Index(fields=['rated_on', 'employee'], name='mgr_rating_date_emp_idx')]
        verbose_name = 'Оценка менеджера'
        verbose_name_plural = 'Оценки менеджеров'

    def __str__(self):
        return f'{self.employee}: {self.score}/10 ({self.rated_on:%d.%m.%Y})'


class LeadCarInterest(models.Model):
    """A car a lead asked about; optionally the bot reminds to call once it is in stock."""

    lead = models.ForeignKey(LeadEntry, on_delete=models.CASCADE, related_name='car_interests')
    contact = models.ForeignKey(
        LeadContact, on_delete=models.SET_NULL, null=True, blank=True, related_name='car_interests'
    )
    vehicle = models.ForeignKey(
        'Vehicle',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lead_interests',
        verbose_name='Машина',
    )
    vehicle_label = models.CharField(max_length=255, blank=True, verbose_name='Машина (как была выбрана)')
    notify_when_available = models.BooleanField(default=False, verbose_name='Сообщить при наличии')
    body_colors = models.CharField(max_length=128, blank=True, verbose_name='Желаемый цвет кузова')
    interior_colors = models.CharField(max_length=128, blank=True, verbose_name='Желаемый цвет салона')
    # Same-name cars already on sale when the wish was saved (None for old wishes).
    seen_vehicle_ids = models.TextField(null=True, blank=True, editable=False)
    comment = models.TextField(blank=True, verbose_name='Комментарий')
    available_vehicle = models.ForeignKey(
        'Vehicle',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        verbose_name='Какая машина появилась',
    )
    available_since = models.DateTimeField(null=True, blank=True, verbose_name='Появилась в наличии')
    notified_at = models.DateTimeField(null=True, blank=True, verbose_name='Бот напомнил')
    resolved_at = models.DateTimeField(null=True, blank=True, verbose_name='Клиенту позвонили')
    employee = models.ForeignKey(
        'CashEmployee',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lead_car_interests',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lead_car_interests_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['notify_when_available', 'resolved_at'], name='lead_car_wait_idx'),
        ]
        verbose_name = 'Интерес лида к машине'
        verbose_name_plural = 'Интересы лидов к машинам'

    def __str__(self):
        return f'{self.lead}: {self.vehicle_label or self.vehicle}'

    @property
    def is_waiting(self):
        return self.notify_when_available and not self.resolved_at and not self.available_since

    @property
    def needs_call(self):
        return self.notify_when_available and not self.resolved_at and bool(self.available_since)


class VehicleOption(models.Model):
    name = models.CharField(max_length=128, unique=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Vehicle(TimeStampedModel):
    class VehicleStatus(models.TextChoices):
        FOR_SALE = 'for_sale', 'В продаже'
        SOLD = 'sold', 'Продано'
        RESERVED = 'reserved', 'Бронь'
        INACTIVE = 'inactive', 'Неактивный'

    class AcquisitionType(models.TextChoices):
        PURCHASE = 'purchase', 'Закуп'
        TRADE_IN = 'trade_in', 'Трейд-ин'
        CONSIGNMENT = 'consignment', 'Комиссия'

    class Currency(models.TextChoices):
        USD = 'usd', 'USD'
        UZS = 'uzs', 'UZS'

    class EngineType(models.TextChoices):
        ELECTRIC = 'electric', 'Электро'
        ATMOSPHERIC = 'atmospheric', 'Атмосферный'
        TURBO = 'turbo', 'Турбина'
        HYBRID = 'hybrid', 'Гибрид'
        GASOLINE = 'gasoline', 'Бензин'
        DIESEL = 'diesel', 'Дизель'

    class Condition(models.TextChoices):
        NEW = 'new', 'Новая'
        USED = 'used', 'С пробегом'

    class TrimLevel(models.TextChoices):
        STANDARD = 'standard', 'Standard'
        COMFORT = 'comfort', 'Comfort'
        LUXURY = 'luxury', 'Luxury'

    class Transmission(models.TextChoices):
        AUTOMATIC = 'automatic', 'Автомат'
        MANUAL = 'manual', 'Механика'
        ROBOT = 'robot', 'Робот'
        CVT = 'cvt', 'Вариатор'

    vin = models.CharField(max_length=32, unique=True, null=True, blank=True)
    name = models.CharField(max_length=255)
    make = models.CharField(max_length=128)
    model = models.CharField(max_length=128)
    year = models.PositiveIntegerField(null=True, blank=True)
    model_year = models.PositiveIntegerField(null=True, blank=True)
    mileage = models.PositiveIntegerField(null=True, blank=True)
    color = models.CharField(max_length=64, blank=True)
    body_colors = models.CharField(max_length=128, blank=True, verbose_name='Цвета кузова в наличии')
    interior_colors = models.CharField(max_length=128, blank=True, verbose_name='Цвета салона в наличии')
    body_type = models.CharField(max_length=128, blank=True)
    engine_number = models.CharField(max_length=128, blank=True)
    purchase_price = models.DecimalField(max_digits=12, decimal_places=2)
    purchase_currency = models.CharField(
        max_length=8,
        choices=Currency.choices,
        default=Currency.UZS,
    )
    sale_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    sale_currency = models.CharField(
        max_length=8,
        choices=Currency.choices,
        default=Currency.UZS,
    )
    stock_count = models.PositiveIntegerField(default=1)
    seat_count = models.PositiveIntegerField(null=True, blank=True)
    engine_type = models.CharField(max_length=255, blank=True)
    engine_volume = models.PositiveIntegerField(null=True, blank=True)
    horsepower = models.PositiveIntegerField(null=True, blank=True)
    transmission = models.CharField(max_length=32, choices=Transmission.choices, blank=True)
    fuel_consumption = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    range_km = models.CharField(max_length=32, null=True, blank=True)
    condition = models.CharField(max_length=32, choices=Condition.choices, default=Condition.NEW)
    country = models.CharField(max_length=128, blank=True)
    trim_level = models.CharField(max_length=32, choices=TrimLevel.choices, default=TrimLevel.STANDARD)
    gross_weight = models.PositiveIntegerField(null=True, blank=True)
    description = models.TextField(blank=True)
    options = models.ManyToManyField(VehicleOption, related_name='vehicles', blank=True)
    status = models.CharField(max_length=32, choices=VehicleStatus.choices, default=VehicleStatus.FOR_SALE)
    acquisition_type = models.CharField(
        max_length=32,
        choices=AcquisitionType.choices,
        default=AcquisitionType.PURCHASE,
        blank=True,
    )
    counterparty_name = models.CharField(max_length=255, blank=True)
    arrived_at = models.DateField(null=True, blank=True)
    location = models.CharField(max_length=128, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        vin_display = self.vin or '—'
        return f'{self.name} ({vin_display})'

    @property
    def body_color_list(self):
        from .colors import BODY_LABELS, infer_from_text, parse_keys
        return parse_keys(self.body_colors, BODY_LABELS) or [k for k in infer_from_text(self.color) if k in BODY_LABELS]

    @property
    def interior_color_list(self):
        from .colors import INTERIOR_LABELS, parse_keys
        return parse_keys(self.interior_colors, INTERIOR_LABELS)

    @property
    def colors_complete(self):
        """A car is ready for sale only with both body and interior colours chosen."""
        from .colors import BODY_LABELS, INTERIOR_LABELS, parse_keys
        return bool(parse_keys(self.body_colors, BODY_LABELS) and parse_keys(self.interior_colors, INTERIOR_LABELS))

    @classmethod
    def status_for_colors(cls, status, complete, was_complete):
        """No colours -> inactive; colours just added -> on sale. Sold / reserved stay as they are."""
        if status in (cls.VehicleStatus.SOLD, cls.VehicleStatus.RESERVED):
            return status
        if not complete:
            return cls.VehicleStatus.INACTIVE
        if not was_complete:
            return cls.VehicleStatus.FOR_SALE
        return status

    def available_status(self):
        """Status for a car that comes back to the showroom."""
        return self.VehicleStatus.FOR_SALE if self.colors_complete else self.VehicleStatus.INACTIVE

    @property
    def engine_type_list(self):
        if not self.engine_type:
            return []
        return [value.strip() for value in self.engine_type.split(',') if value.strip()]

    @property
    def engine_type_labels(self):
        labels = dict(self.EngineType.choices)
        return [labels.get(code, code) for code in self.engine_type_list]


class VehicleUnit(TimeStampedModel):
    class UnitStatus(models.TextChoices):
        AVAILABLE = 'available', 'В наличии'
        SOLD = 'sold', 'Продано'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='units')
    vin = models.CharField(max_length=32, unique=True, null=True, blank=True)
    engine_number = models.CharField(max_length=128, blank=True)
    color = models.CharField(max_length=64, blank=True)
    year = models.PositiveIntegerField(null=True, blank=True)
    mileage = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=UnitStatus.choices, default=UnitStatus.AVAILABLE)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        vin_display = self.vin or '—'
        return f'{self.vehicle} · VIN {vin_display}'


class VehicleMedia(TimeStampedModel):
    class MediaType(models.TextChoices):
        PHOTO = 'photo', 'Фото'
        VIDEO = 'video', 'Видео'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='media')
    media_type = models.CharField(max_length=16, choices=MediaType.choices)
    file = models.FileField(upload_to='vehicle_media/')
    description = models.TextField(blank=True)

    def __str__(self):
        return f'{self.vehicle} - {self.get_media_type_display()}'


class VehicleDefect(TimeStampedModel):
    class Severity(models.TextChoices):
        LOW = 'low', 'Низкая'
        MEDIUM = 'medium', 'Средняя'
        HIGH = 'high', 'Высокая'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='defects')
    description = models.TextField()
    severity = models.CharField(max_length=16, choices=Severity.choices)
    detected_at = models.DateField(null=True, blank=True)

    def __str__(self):
        return f'{self.vehicle} - {self.get_severity_display()}'


class TradeInRecord(TimeStampedModel):
    vehicle = models.OneToOneField(Vehicle, on_delete=models.CASCADE, related_name='trade_in_record')
    appraised_value = models.DecimalField(max_digits=12, decimal_places=2)
    previous_owners_count = models.PositiveIntegerField(default=0)
    inspection_report = models.TextField(blank=True)
    evaluated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return f'Трейд-ин {self.vehicle}'


class Reservation(TimeStampedModel):
    class ReservationStatus(models.TextChoices):
        ACTIVE = 'active', 'Активна'
        EXPIRED = 'expired', 'Истекла'
        CANCELED = 'canceled', 'Отменена'
        COMPLETED = 'completed', 'Завершена'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name='reservations')
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    reserved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    reserved_by_name = models.CharField(max_length=255, blank=True)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    deposit_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    deposit_terms = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=ReservationStatus.choices, default=ReservationStatus.ACTIVE)

    def __str__(self):
        return f'Бронь {self.vehicle} для {self.customer.full_name}'


class TestDrive(TimeStampedModel):
    class TestDriveStatus(models.TextChoices):
        PLANNED = 'planned', 'Запланирован'
        COMPLETED = 'completed', 'Завершен'
        CANCELED = 'canceled', 'Отменен'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT)
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    manager = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    scheduled_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=TestDriveStatus.choices, default=TestDriveStatus.PLANNED)
    signed_document = models.FileField(upload_to='test_drives/', blank=True)
    checklist_before = models.TextField(blank=True)
    checklist_after = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'Тест-драйв {self.vehicle} для {self.customer.full_name}'


class Deal(TimeStampedModel):
    class DealStatus(models.TextChoices):
        DRAFT = 'draft', 'Черновик'
        NEGOTIATION = 'negotiation', 'Переговоры'
        SIGNED = 'signed', 'Подписан'
        COMPLETED = 'completed', 'Завершен'
        CANCELED = 'canceled', 'Отменен'

    class FinancingType(models.TextChoices):
        CASH = 'cash', 'Наличные'
        CREDIT = 'credit', 'Кредит'
        LEASE = 'lease', 'Лизинг'
        TRADE_IN = 'trade_in', 'Трейд-ин'

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='deals')
    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name='deals')
    vehicle_unit = models.ForeignKey(
        VehicleUnit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='deals',
    )
    manager = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    sold_by_name = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=16, choices=DealStatus.choices, default=DealStatus.DRAFT)
    sale_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    commission_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    financing_type = models.CharField(max_length=16, choices=FinancingType.choices)
    certificate_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    down_payment_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    bank_transfer_amount_uzs = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    bank_rate_used = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    trade_in_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    contract_number = models.CharField(max_length=64, blank=True)
    contract_file = models.FileField(upload_to='deal_contracts/', blank=True, null=True)
    power_of_attorney_file = models.FileField(upload_to='deal_powers_of_attorney/', blank=True, null=True)

    def __str__(self):
        return f'Сделка #{self.pk} - {self.customer.full_name}'


class CashEmployee(TimeStampedModel):
    external_id = models.CharField(max_length=64, unique=True)
    first_name = models.CharField(max_length=128)
    last_name = models.CharField(max_length=128)
    position = models.CharField(max_length=128, blank=True)
    start_date = models.DateField(null=True, blank=True)
    phone_primary = models.CharField(max_length=32, blank=True)
    phone_secondary = models.CharField(max_length=32, blank=True)
    salary_day = models.PositiveSmallIntegerField(null=True, blank=True)
    salary_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=16, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cash_employees_created',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cash_employees_updated',
    )

    class Meta:
        ordering = ['last_name', 'first_name']

    def __str__(self):
        return f'{self.last_name} {self.first_name}'.strip()


class AccountantClient(TimeStampedModel):
    full_name = models.CharField(max_length=255)
    vehicle_name = models.CharField(max_length=255)
    manager = models.ForeignKey(CashEmployee, on_delete=models.SET_NULL, null=True, blank=True, related_name='accountant_clients')
    client_date = models.DateField(default=timezone.localdate)
    certificate_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='accountant_clients_created')

    class Meta:
        ordering = ['-client_date', '-id']
        verbose_name = 'Клиент бухгалтера'
        verbose_name_plural = 'Клиенты бухгалтера'

    def __str__(self):
        return f'{self.full_name} — {self.vehicle_name}'


class AccountantExpense(TimeStampedModel):
    client = models.ForeignKey(AccountantClient, on_delete=models.CASCADE, related_name='expenses')
    description = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    expense_date = models.DateField(default=timezone.localdate)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='accountant_expenses_created')

    class Meta:
        ordering = ['-expense_date', '-id']
        verbose_name = 'Расход клиента бухгалтера'
        verbose_name_plural = 'Расходы клиентов бухгалтера'

    def __str__(self):
        return f'{self.description} — {self.amount}'


class AccountantOtherExpense(TimeStampedModel):
    description = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    expense_date = models.DateField(default=timezone.localdate)
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='accountant_other_expenses_created',
    )

    class Meta:
        ordering = ['-expense_date', '-id']
        verbose_name = 'Прочий расход бухгалтера'
        verbose_name_plural = 'Прочие расходы бухгалтера'

    def __str__(self):
        return f'{self.description} — {self.amount}'


class EmployeeSalaryTransaction(TimeStampedModel):
    class TransactionType(models.TextChoices):
        SALARY = 'salary', 'Зарплата'
        ADVANCE = 'advance', 'Аванс'

    employee = models.ForeignKey(CashEmployee, on_delete=models.PROTECT, related_name='salary_transactions')
    transaction_type = models.CharField(max_length=16, choices=TransactionType.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date = models.DateField(default=timezone.localdate)
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='employee_salary_transactions_created',
    )

    class Meta:
        ordering = ['-payment_date', '-id']
        verbose_name = 'Выплата зарплаты сотруднику'
        verbose_name_plural = 'Выплаты зарплаты сотрудникам'
        indexes = [models.Index(fields=['payment_date', 'employee'], name='sal_tx_date_emp_idx')]

    def __str__(self):
        return f'{self.get_transaction_type_display()} — {self.employee}: {self.amount}'


class DealExtra(TimeStampedModel):
    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name='extras')
    name = models.CharField(max_length=128)
    price = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f'{self.name} ({self.deal_id})'


class DealDocument(TimeStampedModel):
    class DocumentType(models.TextChoices):
        CONTRACT = 'contract', 'Договор купли-продажи'
        INVOICE = 'invoice', 'Счет'
        TRANSFER = 'transfer', 'Акт передачи'
        RECEIPT = 'receipt', 'Расписка'
        POWER_OF_ATTORNEY = 'power_of_attorney', 'Доверенность'
        OTHER = 'other', 'Другое'

    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name='documents')
    document_type = models.CharField(max_length=32, choices=DocumentType.choices)
    file = models.FileField(upload_to='deal_documents/')
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'{self.get_document_type_display()} для сделки {self.deal_id}'


class Payment(TimeStampedModel):
    class PaymentMethod(models.TextChoices):
        CASH = 'cash', 'Наличные'
        CARD = 'card', 'Карта'
        TRANSFER = 'transfer', 'Перевод'

    class PaymentKind(models.TextChoices):
        DEPOSIT = 'deposit', 'Предоплата'
        ADDITIONAL = 'additional', 'Доплата'
        FINAL = 'final', 'Финальный платеж'
        REFUND = 'refund', 'Возврат'

    class PaymentStatus(models.TextChoices):
        PLANNED = 'planned', 'Запланирован'
        PAID = 'paid', 'Оплачен'
        OVERDUE = 'overdue', 'Просрочен'

    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=16, choices=PaymentMethod.choices)
    payment_kind = models.CharField(max_length=16, choices=PaymentKind.choices)
    status = models.CharField(max_length=16, choices=PaymentStatus.choices, default=PaymentStatus.PLANNED)
    due_date = models.DateField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    received_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'Платеж {self.amount} по сделке {self.deal_id}'


class VehicleExpense(TimeStampedModel):
    class ExpenseCategory(models.TextChoices):
        PURCHASE = 'purchase', 'Закуп авто'
        DELIVERY = 'delivery', 'Доставка'
        REPAIR = 'repair', 'Ремонт'
        DETAILING = 'detailing', 'Химчистка'
        COMMISSION = 'commission', 'Комиссия'
        PENALTY = 'penalty', 'Штрафы'
        OTHER = 'other', 'Другое'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='expenses')
    deal = models.ForeignKey(Deal, on_delete=models.SET_NULL, null=True, blank=True)
    category = models.CharField(max_length=16, choices=ExpenseCategory.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    occurred_at = models.DateField()
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'{self.get_category_display()} {self.amount}'


class CashAccount(TimeStampedModel):
    uzs_balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    usd_balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = 'Касса'
        verbose_name_plural = 'Касса'

    def __str__(self):
        return 'Касса'

    @classmethod
    def get_current(cls):
        account, _ = cls.objects.get_or_create(pk=1, defaults={'uzs_balance': 0, 'usd_balance': 0})
        return account


class BankAccount(TimeStampedModel):
    uzs_balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    usd_balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        verbose_name = 'Банковский счет'
        verbose_name_plural = 'Банковские счета'

    def __str__(self):
        return 'Банковский счет'

    @classmethod
    def get_current(cls):
        account, _ = cls.objects.get_or_create(pk=1, defaults={'uzs_balance': 0, 'usd_balance': 0})
        return account


class CashShift(TimeStampedModel):
    opened_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='opened_shifts')
    closed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='closed_shifts')
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    closing_balance = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'Смена кассы #{self.pk}'


class CurrencyRate(TimeStampedModel):
    class Currency(models.TextChoices):
        USD = 'usd', 'USD'
        UZS = 'uzs', 'UZS'

    base_currency = models.CharField(max_length=8, choices=Currency.choices, default=Currency.USD)
    quote_currency = models.CharField(max_length=8, choices=Currency.choices, default=Currency.UZS)
    rate = models.DecimalField(max_digits=12, decimal_places=4)
    effective_date = models.DateField()
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-effective_date', '-created_at']

    def __str__(self):
        return f'1 {self.base_currency.upper()} = {self.rate} {self.quote_currency.upper()}'


class CashConversion(TimeStampedModel):
    class Currency(models.TextChoices):
        USD = 'usd', 'USD'
        UZS = 'uzs', 'UZS'

    shift = models.ForeignKey(CashShift, on_delete=models.SET_NULL, null=True, blank=True, related_name='conversions')
    from_currency = models.CharField(max_length=8, choices=Currency.choices)
    to_currency = models.CharField(max_length=8, choices=Currency.choices)
    amount_from = models.DecimalField(max_digits=12, decimal_places=2)
    amount_to = models.DecimalField(max_digits=12, decimal_places=2)
    rate_used = models.DecimalField(max_digits=12, decimal_places=4)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.amount_from} {self.from_currency.upper()} → {self.amount_to} {self.to_currency.upper()}'


class CreditApplication(TimeStampedModel):
    class CreditStatus(models.TextChoices):
        SENT = 'sent', 'Отправлено'
        APPROVED = 'approved', 'Одобрено'
        DECLINED = 'declined', 'Отказ'
        IN_REVIEW = 'in_review', 'На рассмотрении'

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='credit_applications')
    deal = models.ForeignKey(Deal, on_delete=models.SET_NULL, null=True, blank=True)
    bank_name = models.CharField(max_length=128)
    status = models.CharField(max_length=16, choices=CreditStatus.choices, default=CreditStatus.IN_REVIEW)
    requested_amount = models.DecimalField(max_digits=12, decimal_places=2)
    approved_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    term_months = models.PositiveIntegerField()
    interest_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    monthly_payment = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'Кредит {self.bank_name} ({self.customer.full_name})'


class CreditPaymentSchedule(TimeStampedModel):
    class ScheduleStatus(models.TextChoices):
        PLANNED = 'planned', 'Запланирован'
        PAID = 'paid', 'Оплачен'
        OVERDUE = 'overdue', 'Просрочен'

    credit_application = models.ForeignKey(
        CreditApplication,
        on_delete=models.CASCADE,
        related_name='payment_schedule',
    )
    due_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=16, choices=ScheduleStatus.choices, default=ScheduleStatus.PLANNED)
    paid_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'Платеж по кредиту {self.credit_application_id}'


class InsurancePolicy(TimeStampedModel):
    class PolicyType(models.TextChoices):
        OSAGO = 'osago', 'ОСАГО'
        KASKO = 'kasko', 'КАСКО'
        OTHER = 'other', 'Другое'

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='insurance_policies')
    deal = models.ForeignKey(Deal, on_delete=models.SET_NULL, null=True, blank=True)
    policy_type = models.CharField(max_length=16, choices=PolicyType.choices)
    insurer = models.CharField(max_length=128, blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    premium = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'{self.get_policy_type_display()} для {self.customer.full_name}'


class Warranty(TimeStampedModel):
    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name='warranties')
    provider = models.CharField(max_length=128)
    start_date = models.DateField()
    end_date = models.DateField()
    terms = models.TextField(blank=True)

    def __str__(self):
        return f'Гарантия {self.provider} для сделки {self.deal_id}'


class AddonSale(TimeStampedModel):
    deal = models.ForeignKey(Deal, on_delete=models.CASCADE, related_name='addons')
    name = models.CharField(max_length=128)
    price = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f'{self.name} ({self.deal_id})'


class ServiceOrder(TimeStampedModel):
    class ServiceStatus(models.TextChoices):
        OPEN = 'open', 'Открыт'
        IN_PROGRESS = 'in_progress', 'В работе'
        CLOSED = 'closed', 'Закрыт'
        CANCELED = 'canceled', 'Отменен'

    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name='service_orders')
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True)
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=ServiceStatus.choices, default=ServiceStatus.OPEN)
    mileage = models.PositiveIntegerField(null=True, blank=True)
    total_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f'Заказ-наряд {self.vehicle}'


class TicTacToeGame(TimeStampedModel):
    class Status(models.TextChoices):
        WAITING = 'waiting', 'Ожидает соперника'
        ACTIVE = 'active', 'Идёт игра'
        FINISHED = 'finished', 'Завершена'

    player_x = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tic_tac_toe_games_as_x')
    player_o = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tic_tac_toe_games_as_o', null=True, blank=True)
    board = models.CharField(max_length=9, default='---------')
    current_turn = models.CharField(max_length=1, default='X')
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    winner = models.CharField(max_length=1, blank=True)
    version = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f'Крестики-нолики #{self.pk}'


class CheckersGame(TimeStampedModel):
    class Status(models.TextChoices):
        WAITING = 'waiting', 'Ожидает соперника'
        ACTIVE = 'active', 'Идёт игра'
        FINISHED = 'finished', 'Завершена'

    player_white = models.ForeignKey(User, on_delete=models.CASCADE, related_name='checkers_games_as_white')
    player_black = models.ForeignKey(User, on_delete=models.CASCADE, related_name='checkers_games_as_black', null=True, blank=True)
    board = models.JSONField(default=list)
    current_turn = models.CharField(max_length=1, default='w')
    forced_piece = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    winner = models.CharField(max_length=1, blank=True)
    finish_reason = models.CharField(max_length=32, blank=True)
    draw_offered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='checkers_draw_offers')
    history = models.JSONField(default=list, blank=True)
    version = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f'Шашки #{self.pk}'


class SnakeScore(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='snake_score')
    best_score = models.PositiveIntegerField(default=0)
    games_played = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-best_score', 'updated_at']

    def __str__(self):
        return f'{self.user}: {self.best_score}'


class ClassicSnakeScore(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='classic_snake_score')
    best_score = models.PositiveIntegerField(default=0)
    games_played = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-best_score', 'updated_at']

    def __str__(self):
        return f'{self.user}: {self.best_score}'


class Game2048Score(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='game_2048_score')
    best_score = models.PositiveIntegerField(default=0)
    best_tile = models.PositiveIntegerField(default=0)
    games_played = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-best_score', '-best_tile', 'updated_at']

    def __str__(self):
        return f'{self.user}: {self.best_score} (плитка {self.best_tile})'


class BattleshipGame(TimeStampedModel):
    class Status(models.TextChoices):
        WAITING = 'waiting', 'Ожидает соперника'
        PLACING = 'placing', 'Расстановка кораблей'
        ACTIVE = 'active', 'Идёт игра'
        FINISHED = 'finished', 'Завершена'

    player_one = models.ForeignKey(User, on_delete=models.CASCADE, related_name='battleship_games_as_one')
    player_two = models.ForeignKey(User, on_delete=models.CASCADE, related_name='battleship_games_as_two', null=True, blank=True)
    board_one = models.JSONField(default=list, blank=True)
    board_two = models.JSONField(default=list, blank=True)
    shots_one = models.JSONField(default=list, blank=True)
    shots_two = models.JSONField(default=list, blank=True)
    ready_one = models.BooleanField(default=False)
    ready_two = models.BooleanField(default=False)
    current_turn = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    winner = models.PositiveSmallIntegerField(null=True, blank=True)
    finish_reason = models.CharField(max_length=32, blank=True)
    version = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f'Морской бой #{self.pk}'


class ServiceItem(TimeStampedModel):
    service_order = models.ForeignKey(ServiceOrder, on_delete=models.CASCADE, related_name='items')
    description = models.TextField()
    cost = models.DecimalField(max_digits=12, decimal_places=2)
    labor_hours = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    parts = models.TextField(blank=True)

    def __str__(self):
        return f'Работа {self.service_order_id}'


class InstagramAccount(models.Model):
    """The salon's Instagram account for Direct in the CRM."""

    ig_user_id = models.CharField(max_length=64, unique=True, verbose_name='ID Instagram')
    username = models.CharField(max_length=128, blank=True)
    name = models.CharField(max_length=255, blank=True)
    profile_pic = models.URLField(max_length=1000, blank=True)
    access_token = models.TextField(verbose_name='Токен')
    # Hash of the .env token this row came from: a new token in .env replaces it.
    env_token_sha = models.CharField(max_length=64, blank=True)
    # True: connected through the Facebook page (page token, graph.facebook.com);
    # False: Instagram Login (Instagram user token, graph.instagram.com).
    via_page = models.BooleanField(default=False)
    token_refreshed_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Instagram-аккаунт'
        verbose_name_plural = 'Instagram-аккаунты'

    def __str__(self):
        return f'@{self.username or self.ig_user_id}'


class DirectConversation(models.Model):
    """A chat with one person in Instagram Direct."""

    igsid = models.CharField(max_length=64, unique=True, verbose_name='ID собеседника')
    username = models.CharField(max_length=128, blank=True)
    name = models.CharField(max_length=255, blank=True)
    profile_pic = models.URLField(max_length=1000, blank=True)
    profile_fetched_at = models.DateTimeField(null=True, blank=True)
    lead = models.ForeignKey(
        LeadEntry, on_delete=models.SET_NULL, null=True, blank=True, related_name='direct_conversations',
    )
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_message_text = models.CharField(max_length=255, blank=True)
    last_message_outgoing = models.BooleanField(default=False)
    # Meta allows answering from the API only within 24 hours after the client's last message.
    last_incoming_at = models.DateTimeField(null=True, blank=True)
    unread_count = models.PositiveIntegerField(default=0)
    # Everything we sent up to this moment was seen by the client.
    client_seen_at = models.DateTimeField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-last_message_at']
        verbose_name = 'Переписка в Директ'
        verbose_name_plural = 'Переписки в Директ'

    def __str__(self):
        return self.title

    @property
    def title(self):
        return self.name or (f'@{self.username}' if self.username else f'Instagram {self.igsid[-6:]}')


class DirectMessage(models.Model):
    class Direction(models.TextChoices):
        IN = 'in', 'Входящее'
        OUT = 'out', 'Исходящее'

    conversation = models.ForeignKey(DirectConversation, on_delete=models.CASCADE, related_name='messages')
    mid = models.CharField(max_length=255, unique=True)
    direction = models.CharField(max_length=3, choices=Direction.choices)
    text = models.TextField(blank=True)
    # [{'type': 'image', 'url': '...'}]
    attachments = models.JSONField(default=list, blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='direct_messages',
    )
    created_at = models.DateTimeField(db_index=True)
    is_deleted = models.BooleanField(default=False)
    # Bumped by edits and deletes, so open chats pick up the change.
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ['created_at', 'id']
        verbose_name = 'Сообщение в Директ'
        verbose_name_plural = 'Сообщения в Директ'

    def __str__(self):
        return f'{self.get_direction_display()}: {self.text[:40]}'
