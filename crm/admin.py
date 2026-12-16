from django.contrib import admin

from . import models
from .i18n import tr_lazy


admin.site.site_header = tr_lazy('Major Motors — управление')
admin.site.site_title = 'Major Motors'
admin.site.index_title = tr_lazy('Панель управления')
admin.site.enable_nav_sidebar = True
admin.ModelAdmin.list_per_page = 50
admin.ModelAdmin.save_on_top = True
admin.ModelAdmin.empty_value_display = '—'

FIELD_TITLES = {
    'id': 'ID', 'name': tr_lazy('Название'), 'description': tr_lazy('Описание'), 'status': tr_lazy('Статус'),
    'created_at': tr_lazy('Создано'), 'updated_at': tr_lazy('Изменено'), 'created_by': tr_lazy('Создал'),
    'updated_by': tr_lazy('Изменил'), 'user': tr_lazy('Пользователь'), 'role': tr_lazy('Роль'), 'phone': tr_lazy('Телефон'),
    'is_active': tr_lazy('Активен'), 'actor': tr_lazy('Пользователь'), 'action': tr_lazy('Действие'),
    'model_name': tr_lazy('Раздел'), 'object_id': tr_lazy('ID объекта'), 'summary': tr_lazy('Описание действия'),
    'order': tr_lazy('Порядок'), 'is_won': tr_lazy('Успешный этап'), 'is_lost': tr_lazy('Проигранный этап'),
    'full_name': tr_lazy('ФИО'), 'inn': tr_lazy('ИНН'), 'pinfl': tr_lazy('ПИНФЛ'), 'lead_source': tr_lazy('Источник'),
    'assigned_manager': tr_lazy('Менеджер'), 'purchase_type': tr_lazy('Тип покупки'), 'customer': tr_lazy('Клиент'),
    'document_type': tr_lazy('Тип документа'), 'uploaded_by': tr_lazy('Загрузил'),
    'restricted_to_role': tr_lazy('Доступ для роли'), 'interaction_type': tr_lazy('Тип взаимодействия'),
    'occurred_at': tr_lazy('Дата взаимодействия'), 'title': tr_lazy('Название'), 'assigned_to': tr_lazy('Ответственный'),
    'due_at': tr_lazy('Срок'), 'stage': tr_lazy('Этап'), 'sla_minutes': tr_lazy('SLA, минут'),
    'auto_assigned': tr_lazy('Назначен автоматически'), 'visit_date': tr_lazy('Дата посещения'),
    'visit_count': tr_lazy('Посещений'), 'last_call_at': tr_lazy('Последний звонок'), 'call_count': tr_lazy('Звонков'),
    'employee': tr_lazy('Менеджер'), 'next_action_date': tr_lazy('Следующее действие'),
    'next_action_notified_date': tr_lazy('Уведомление отправлено для даты'), 'vin': 'VIN',
    'make': tr_lazy('Марка'), 'model': tr_lazy('Модель'), 'year': tr_lazy('Год'), 'purchase_price': tr_lazy('Цена закупки'),
    'sale_price': tr_lazy('Цена продажи'), 'stock_count': tr_lazy('Количество'), 'acquisition_type': tr_lazy('Тип поступления'),
    'media_type': tr_lazy('Тип файла'), 'vehicle': tr_lazy('Автомобиль'), 'severity': tr_lazy('Серьёзность'),
    'detected_at': tr_lazy('Дата обнаружения'), 'appraised_value': tr_lazy('Оценочная стоимость'),
    'previous_owners_count': tr_lazy('Количество владельцев'), 'evaluated_by': tr_lazy('Оценил'),
    'reserved_by': tr_lazy('Забронировал'), 'reserved_by_name': tr_lazy('Имя менеджера'), 'start_at': tr_lazy('Начало'),
    'end_at': tr_lazy('Окончание'), 'manager': tr_lazy('Менеджер'), 'scheduled_at': tr_lazy('Запланировано'),
    'financing_type': tr_lazy('Форма оплаты'), 'down_payment_amount': tr_lazy('Первоначальный взнос'),
    'bank_transfer_amount_uzs': tr_lazy('Банковский перевод, UZS'), 'last_name': tr_lazy('Фамилия'),
    'first_name': tr_lazy('Имя'), 'position': tr_lazy('Должность'), 'phone_primary': tr_lazy('Основной телефон'),
    'start_date': tr_lazy('Дата начала'), 'deal': tr_lazy('Сделка'), 'price': tr_lazy('Цена'), 'amount': tr_lazy('Сумма'),
    'method': tr_lazy('Способ оплаты'), 'payment_kind': tr_lazy('Тип платежа'), 'due_date': tr_lazy('Срок оплаты'),
    'category': tr_lazy('Категория'), 'uzs_balance': tr_lazy('Остаток UZS'), 'usd_balance': tr_lazy('Остаток USD'),
    'opened_by': tr_lazy('Открыл'), 'opened_at': tr_lazy('Открыта'), 'closed_at': tr_lazy('Закрыта'),
    'opening_balance': tr_lazy('Начальный остаток'), 'closing_balance': tr_lazy('Конечный остаток'),
    'base_currency': tr_lazy('Базовая валюта'), 'quote_currency': tr_lazy('Валюта курса'), 'rate': tr_lazy('Курс'),
    'effective_date': tr_lazy('Дата курса'), 'shift': tr_lazy('Смена'), 'from_currency': tr_lazy('Из валюты'),
    'to_currency': tr_lazy('В валюту'), 'amount_from': tr_lazy('Отдано'), 'amount_to': tr_lazy('Получено'),
    'bank_name': tr_lazy('Банк'), 'requested_amount': tr_lazy('Запрошено'), 'approved_amount': tr_lazy('Одобрено'),
    'credit_application': tr_lazy('Кредитная заявка'), 'policy_type': tr_lazy('Тип полиса'),
    'premium': tr_lazy('Страховая премия'), 'provider': tr_lazy('Поставщик'), 'service_order': tr_lazy('Заказ сервиса'),
    'total_cost': tr_lazy('Общая стоимость'), 'cost': tr_lazy('Стоимость'), 'labor_hours': tr_lazy('Часы работы'),
}


class RussianModelAdmin(admin.ModelAdmin):
    """Translate field captions in admin without modifying database migrations."""

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        if formfield and db_field.name in FIELD_TITLES:
            formfield.label = FIELD_TITLES[db_field.name]
        return formfield

    def get_list_display(self, request):
        translated = []
        for item in super().get_list_display(request):
            if not isinstance(item, str) or item not in FIELD_TITLES:
                translated.append(item)
                continue
            try:
                field = self.model._meta.get_field(item)
            except Exception:
                translated.append(item)
                continue

            def value(obj, field_name=item, choices=bool(field.choices)):
                if choices:
                    return getattr(obj, f'get_{field_name}_display')()
                return getattr(obj, field_name)

            value.short_description = FIELD_TITLES[item]
            value.admin_order_field = item
            value.boolean = field.get_internal_type() == 'BooleanField'
            translated.append(value)
        return translated


# All CRM registrations below inherit the localized behavior.
admin.ModelAdmin = RussianModelAdmin

# Русские названия в меню без миграций базы данных.
models.Role._meta.app_config.verbose_name = 'Major Motors CRM'
MODEL_TITLES = {
    models.Role: (tr_lazy('Роль'), tr_lazy('Роли')),
    models.RolePermission: (tr_lazy('Права роли'), tr_lazy('Права ролей')),
    models.EmployeeProfile: (tr_lazy('Профиль сотрудника'), tr_lazy('Профили сотрудников')),
    models.AuditEntry: (tr_lazy('Запись аудита'), tr_lazy('Журнал действий')),
    models.LeadSource: (tr_lazy('Источник лида'), tr_lazy('Источники лидов')),
    models.LeadStage: (tr_lazy('Этап лида'), tr_lazy('Этапы лидов')),
    models.LossReason: (tr_lazy('Причина отказа'), tr_lazy('Причины отказа')),
    models.Customer: (tr_lazy('Клиент'), tr_lazy('Клиенты')),
    models.CustomerDocument: (tr_lazy('Документ клиента'), tr_lazy('Документы клиентов')),
    models.Interaction: (tr_lazy('Взаимодействие'), tr_lazy('Взаимодействия')),
    models.ReminderTask: (tr_lazy('Задача'), tr_lazy('Задачи и напоминания')),
    models.Lead: (tr_lazy('Лид CRM'), tr_lazy('Лиды CRM')),
    models.LeadEntry: (tr_lazy('Обращение лида'), tr_lazy('Обращения лидов')),
    models.Vehicle: (tr_lazy('Автомобиль'), tr_lazy('Автомобили')),
    models.VehicleOption: (tr_lazy('Опция автомобиля'), tr_lazy('Опции автомобилей')),
    models.VehicleMedia: (tr_lazy('Фото или видео'), tr_lazy('Фото и видео автомобилей')),
    models.VehicleDefect: (tr_lazy('Дефект автомобиля'), tr_lazy('Дефекты автомобилей')),
    models.TradeInRecord: (tr_lazy('Оценка Trade-in'), tr_lazy('Оценки Trade-in')),
    models.Reservation: (tr_lazy('Бронирование'), tr_lazy('Бронирования')),
    models.TestDrive: (tr_lazy('Тест-драйв'), tr_lazy('Тест-драйвы')),
    models.Deal: (tr_lazy('Сделка'), tr_lazy('Сделки')),
    models.CashEmployee: (tr_lazy('Сотрудник'), tr_lazy('Сотрудники')),
    models.DealExtra: (tr_lazy('Дополнение к сделке'), tr_lazy('Дополнения к сделкам')),
    models.DealDocument: (tr_lazy('Документ сделки'), tr_lazy('Документы сделок')),
    models.Payment: (tr_lazy('Платёж'), tr_lazy('Платежи')),
    models.VehicleExpense: (tr_lazy('Расход по автомобилю'), tr_lazy('Расходы по автомобилям')),
    models.CashAccount: (tr_lazy('Касса'), tr_lazy('Касса')),
    models.BankAccount: (tr_lazy('Банковский счёт'), tr_lazy('Банковские счета')),
    models.CashShift: (tr_lazy('Кассовая смена'), tr_lazy('Кассовые смены')),
    models.CurrencyRate: (tr_lazy('Курс валюты'), tr_lazy('Курсы валют')),
    models.CashConversion: (tr_lazy('Обмен валюты'), tr_lazy('Обмены валюты')),
    models.CreditApplication: (tr_lazy('Кредитная заявка'), tr_lazy('Кредитные заявки')),
    models.CreditPaymentSchedule: (tr_lazy('Платёж по кредиту'), tr_lazy('Графики кредитных платежей')),
    models.InsurancePolicy: (tr_lazy('Страховой полис'), tr_lazy('Страховые полисы')),
    models.Warranty: (tr_lazy('Гарантия'), tr_lazy('Гарантии')),
    models.AddonSale: (tr_lazy('Дополнительная продажа'), tr_lazy('Дополнительные продажи')),
    models.ServiceOrder: (tr_lazy('Заказ сервиса'), tr_lazy('Заказы сервиса')),
    models.ServiceItem: (tr_lazy('Работа сервиса'), tr_lazy('Работы сервиса')),
}
for model, (singular, plural) in MODEL_TITLES.items():
    model._meta.verbose_name = singular
    model._meta.verbose_name_plural = plural


@admin.register(models.Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ('name', 'description')


@admin.register(models.RolePermission)
class RolePermissionAdmin(admin.ModelAdmin):
    list_display = (
        'role',
        'can_view_finance',
        'can_edit_prices',
        'can_delete_deals',
        'can_export_data',
        'can_manage_inventory',
        'can_manage_users',
        'can_access_documents',
    )


@admin.register(models.EmployeeProfile)
class EmployeeProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'phone', 'is_active')


@admin.register(models.AuditEntry)
class AuditEntryAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'actor', 'action', 'model_name', 'object_id')
    list_filter = ('action', 'model_name')
    search_fields = ('summary', 'object_id')


@admin.register(models.LeadSource)
class LeadSourceAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active')
    list_filter = ('is_active',)


@admin.register(models.LeadStage)
class LeadStageAdmin(admin.ModelAdmin):
    list_display = ('name', 'order', 'is_active', 'is_won', 'is_lost')
    list_filter = ('is_active', 'is_won', 'is_lost')


@admin.register(models.LossReason)
class LossReasonAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active')


@admin.register(models.Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'phone', 'inn', 'pinfl', 'lead_source', 'assigned_manager')
    search_fields = ('full_name', 'phone', 'inn', 'pinfl', 'telegram', 'instagram')
    list_filter = ('lead_source', 'purchase_type')
    list_select_related = ('lead_source', 'assigned_manager')
    ordering = ('full_name',)
    fieldsets = (
        (tr_lazy('Основная информация'), {'fields': ('full_name', 'phone', 'address')}),
        (tr_lazy('Документы'), {'fields': ('inn', 'pinfl', 'passport_series', 'passport_number', 'passport_issued_date', 'passport_issued_by'), 'classes': ('collapse',)}),
        (tr_lazy('Продажа'), {'fields': ('lead_source', 'assigned_manager', 'purchase_type', 'budget', 'preferred_make', 'preferred_model', 'preferred_year')}),
        (tr_lazy('Контакты и заметки'), {'fields': ('telegram', 'instagram', 'notes')}),
        (tr_lazy('Файлы договора'), {'fields': ('contract_number', 'contract_file', 'contract_file_second', 'power_of_attorney_file'), 'classes': ('collapse',)}),
    )


@admin.register(models.CustomerDocument)
class CustomerDocumentAdmin(admin.ModelAdmin):
    list_display = ('customer', 'document_type', 'uploaded_by', 'restricted_to_role')
    list_filter = ('document_type', 'restricted_to_role')


@admin.register(models.Interaction)
class InteractionAdmin(admin.ModelAdmin):
    list_display = ('customer', 'interaction_type', 'occurred_at', 'created_by')
    list_filter = ('interaction_type',)


@admin.register(models.ReminderTask)
class ReminderTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'assigned_to', 'status', 'due_at')
    list_filter = ('status',)


@admin.register(models.Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ('id', 'customer', 'stage', 'assigned_to', 'sla_minutes', 'auto_assigned')
    list_filter = ('stage', 'auto_assigned')


@admin.register(models.LeadEntry)
class LeadEntryAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'phone',
        'visit_date',
        'visit_count',
        'last_call_at',
        'call_count',
        'status',
        'source',
        'employee',
        'next_action_date',
    )
    list_filter = ('status', 'source', 'employee', 'next_action_date')
    search_fields = ('name', 'phone')
    ordering = ('next_action_date', '-updated_at')
    date_hierarchy = 'next_action_date'
    readonly_fields = ('next_action_notified_date', 'created_at', 'updated_at')
    fieldsets = (
        (tr_lazy('Клиент'), {'fields': ('name', 'phone', 'employee', 'manager_rating', 'status')}),
        (tr_lazy('Источник'), {'fields': ('source', 'source_detail')}),
        (tr_lazy('Следующее действие'), {'fields': ('next_action_date', 'next_action_notified_date')}),
        (tr_lazy('История обращений'), {'fields': (('visit_date', 'visit_count'), ('last_call_at', 'call_count'))}),
        (tr_lazy('Комментарий'), {'fields': ('comment',)}),
        (tr_lazy('Системная информация'), {'fields': ('created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(models.Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ('vin', 'name', 'make', 'model', 'status', 'purchase_price', 'sale_price', 'stock_count')
    list_filter = ('status', 'acquisition_type', 'condition', 'make', 'year')
    search_fields = ('vin', 'name', 'make', 'model')
    ordering = ('-sale_price', '-created_at')
    filter_horizontal = ('options',)
    fieldsets = (
        (tr_lazy('Автомобиль'), {'fields': ('name', ('make', 'model'), ('year', 'model_year'), 'vin', 'engine_number')}),
        (tr_lazy('Цена и наличие'), {'fields': (('purchase_price', 'purchase_currency'), ('sale_price', 'sale_currency'), 'stock_count', 'status')}),
        (tr_lazy('Характеристики'), {'fields': (('condition', 'mileage'), ('color', 'body_type'), ('engine_type', 'engine_volume', 'horsepower'), ('transmission', 'fuel_consumption', 'range_km'), ('seat_count', 'country', 'trim_level', 'gross_weight'))}),
        (tr_lazy('Закупка'), {'fields': ('acquisition_type', 'counterparty_name', 'arrived_at', 'location')}),
        (tr_lazy('Описание и комплектация'), {'fields': ('description', 'description_uz', 'description_en', 'options', 'notes')}),
    )


@admin.register(models.VehicleOption)
class VehicleOptionAdmin(admin.ModelAdmin):
    list_display = ('name',)


@admin.register(models.VehicleMedia)
class VehicleMediaAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'media_type', 'created_at')


@admin.register(models.VehicleDefect)
class VehicleDefectAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'severity', 'detected_at')


@admin.register(models.TradeInRecord)
class TradeInRecordAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'appraised_value', 'previous_owners_count', 'evaluated_by')


@admin.register(models.Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'customer', 'reserved_by', 'reserved_by_name', 'start_at', 'end_at', 'status')
    list_filter = ('status',)


@admin.register(models.TestDrive)
class TestDriveAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'customer', 'manager', 'scheduled_at', 'status')
    list_filter = ('status',)


@admin.register(models.Deal)
class DealAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'customer',
        'vehicle',
        'manager',
        'status',
        'sale_price',
        'down_payment_amount',
        'bank_transfer_amount_uzs',
    )
    list_filter = ('status', 'financing_type')
    search_fields = ('id', 'customer__full_name', 'customer__phone', 'vehicle__name', 'contract_number')
    list_select_related = ('customer', 'vehicle', 'manager')
    ordering = ('-created_at',)
    fieldsets = (
        (tr_lazy('Участники сделки'), {'fields': ('customer', 'vehicle', 'vehicle_unit', 'manager', 'sold_by_name')}),
        (tr_lazy('Статус и оплата'), {'fields': ('status', 'financing_type', 'sale_price', 'discount_amount', 'commission_amount', 'certificate_amount', 'down_payment_amount', 'bank_transfer_amount_uzs', 'bank_rate_used', 'trade_in_value')}),
        (tr_lazy('Документы'), {'fields': ('contract_number', 'contract_file', 'power_of_attorney_file', 'signed_at')}),
        (tr_lazy('Примечание'), {'fields': ('notes',)}),
    )


@admin.register(models.CashEmployee)
class CashEmployeeAdmin(admin.ModelAdmin):
    list_display = ('last_name', 'first_name', 'position', 'phone_primary', 'status', 'start_date')
    list_filter = ('status',)
    search_fields = ('last_name', 'first_name', 'phone_primary')
    ordering = ('last_name', 'first_name')
    readonly_fields = ('created_at', 'updated_at')
    fieldsets = (
        (tr_lazy('Сотрудник'), {'fields': ('external_id', ('last_name', 'first_name'), 'position', 'status', 'start_date')}),
        (tr_lazy('Контакты'), {'fields': ('phone_primary', 'phone_secondary')}),
        (tr_lazy('Зарплата'), {'fields': ('salary_amount', 'salary_day')}),
        (tr_lazy('Системная информация'), {'fields': ('created_by', 'updated_by', 'created_at', 'updated_at'), 'classes': ('collapse',)}),
    )


@admin.register(models.DealExtra)
class DealExtraAdmin(admin.ModelAdmin):
    list_display = ('deal', 'name', 'price')


@admin.register(models.DealDocument)
class DealDocumentAdmin(admin.ModelAdmin):
    list_display = ('deal', 'document_type', 'uploaded_by')


@admin.register(models.Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('deal', 'amount', 'method', 'payment_kind', 'status', 'due_date')
    list_filter = ('method', 'payment_kind', 'status')


@admin.register(models.VehicleExpense)
class VehicleExpenseAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'category', 'amount', 'occurred_at')
    list_filter = ('category',)


@admin.register(models.CashAccount)
class CashAccountAdmin(admin.ModelAdmin):
    list_display = ('id', 'uzs_balance', 'usd_balance', 'updated_by', 'updated_at')


@admin.register(models.BankAccount)
class BankAccountAdmin(admin.ModelAdmin):
    list_display = ('id', 'uzs_balance', 'usd_balance', 'updated_by', 'updated_at')


@admin.register(models.CashShift)
class CashShiftAdmin(admin.ModelAdmin):
    list_display = ('id', 'opened_by', 'opened_at', 'closed_at', 'opening_balance', 'closing_balance')


@admin.register(models.CurrencyRate)
class CurrencyRateAdmin(admin.ModelAdmin):
    list_display = ('base_currency', 'quote_currency', 'rate', 'effective_date', 'created_by')
    list_filter = ('base_currency', 'quote_currency')


@admin.register(models.CashConversion)
class CashConversionAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'shift', 'from_currency', 'to_currency', 'amount_from', 'amount_to')
    list_filter = ('from_currency', 'to_currency')


@admin.register(models.CreditApplication)
class CreditApplicationAdmin(admin.ModelAdmin):
    list_display = ('customer', 'bank_name', 'status', 'requested_amount', 'approved_amount')
    list_filter = ('status',)


@admin.register(models.CreditPaymentSchedule)
class CreditPaymentScheduleAdmin(admin.ModelAdmin):
    list_display = ('credit_application', 'due_date', 'amount', 'status')
    list_filter = ('status',)


@admin.register(models.InsurancePolicy)
class InsurancePolicyAdmin(admin.ModelAdmin):
    list_display = ('customer', 'policy_type', 'start_date', 'end_date', 'premium')
    list_filter = ('policy_type',)


@admin.register(models.Warranty)
class WarrantyAdmin(admin.ModelAdmin):
    list_display = ('deal', 'provider', 'start_date', 'end_date')


@admin.register(models.AddonSale)
class AddonSaleAdmin(admin.ModelAdmin):
    list_display = ('deal', 'name', 'price')


@admin.register(models.ServiceOrder)
class ServiceOrderAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'status', 'opened_at', 'closed_at', 'total_cost')
    list_filter = ('status',)


@admin.register(models.ServiceItem)
class ServiceItemAdmin(admin.ModelAdmin):
    list_display = ('service_order', 'cost', 'labor_hours')


@admin.register(models.AccountantClient)
class AccountantClientAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'vehicle_name', 'manager', 'client_date', 'certificate_amount')
    list_filter = ('client_date',)
    search_fields = ('full_name', 'vehicle_name')


@admin.register(models.AccountantExpense)
class AccountantExpenseAdmin(admin.ModelAdmin):
    list_display = ('client', 'description', 'amount', 'expense_date')
    list_filter = ('expense_date',)
    search_fields = ('client__full_name', 'description')


@admin.register(models.AccountantOtherExpense)
class AccountantOtherExpenseAdmin(admin.ModelAdmin):
    list_display = ('description', 'amount', 'expense_date', 'note', 'created_by')
    list_filter = ('expense_date',)
    search_fields = ('description', 'note')


@admin.register(models.EmployeeSalaryTransaction)
class EmployeeSalaryTransactionAdmin(admin.ModelAdmin):
    list_display = ('employee', 'transaction_type', 'amount', 'payment_date', 'created_by')
    list_filter = ('transaction_type', 'payment_date')
    search_fields = ('employee__first_name', 'employee__last_name', 'note')


@admin.register(models.ManagerRating)
class ManagerRatingAdmin(admin.ModelAdmin):
    list_display = ('employee', 'score', 'rated_on', 'lead')
    list_filter = ('employee', 'rated_on')
    search_fields = ('lead__name', 'lead__phone', 'employee__first_name', 'employee__last_name')
    raw_id_fields = ('lead',)


@admin.register(models.LeadContact)
class LeadContactAdmin(admin.ModelAdmin):
    list_display = ('lead', 'contact_type', 'call_direction', 'source', 'contacted_on', 'employee', 'manager_rating')
    list_filter = ('contact_type', 'call_direction', 'source', 'contacted_on', 'employee')
    search_fields = ('lead__name', 'lead__phone', 'comment')
    raw_id_fields = ('lead',)


@admin.register(models.LeadCarInterest)
class LeadCarInterestAdmin(admin.ModelAdmin):
    list_display = ('lead', 'vehicle_label', 'notify_when_available', 'available_since', 'notified_at', 'resolved_at')
    list_filter = ('notify_when_available', 'resolved_at', 'available_since')
    search_fields = ('lead__name', 'lead__phone', 'vehicle_label', 'comment')
    raw_id_fields = ('lead', 'contact', 'vehicle', 'available_vehicle')


@admin.register(models.InstagramAccount)
class InstagramAccountAdmin(admin.ModelAdmin):
    list_display = ('username', 'name', 'ig_user_id', 'token_refreshed_at')
    exclude = ('access_token', 'env_token_sha')
    readonly_fields = ('ig_user_id', 'username', 'name', 'profile_pic', 'token_refreshed_at')


class DirectMessageInline(admin.TabularInline):
    model = models.DirectMessage
    extra = 0
    fields = ('created_at', 'direction', 'text', 'sent_by', 'is_deleted')
    readonly_fields = fields
    can_delete = False
    show_change_link = False


@admin.register(models.DirectConversation)
class DirectConversationAdmin(admin.ModelAdmin):
    list_display = ('title', 'username', 'lead', 'last_message_at', 'unread_count')
    search_fields = ('username', 'name', 'igsid')
    raw_id_fields = ('lead',)
    readonly_fields = ('igsid', 'profile_fetched_at', 'last_message_at', 'last_incoming_at', 'client_seen_at', 'notified_at')
    inlines = [DirectMessageInline]
