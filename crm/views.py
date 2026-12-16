import json
import re
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Avg, BooleanField, Case, Count, F, IntegerField, OuterRef, Prefetch, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, Greatest
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.http import require_POST

from .models import (
    BankAccount,
    AccountantClient,
    AccountantExpense,
    AccountantOtherExpense,
    CashAccount,
    CashConversion,
    CashEmployee,
    BattleshipGame,
    ClassicSnakeScore,
    Game2048Score,
    CheckersGame,
    CurrencyRate,
    Customer,
    CustomerDocument,
    Deal,
    EmployeeProfile,
    EmployeeSalaryTransaction,
    Lead,
    LeadCarInterest,
    LeadContact,
    LeadEntry,
    ManagerRating,
    LeadSource,
    PowerOfAttorney,
    Reservation,
    Role,
    SnakeScore,
    SiteTheme,
    TicTacToeGame,
    Vehicle,
    VehicleUnit,
    VehicleOption,
    VehicleExpense,
    VehicleMedia,
)
from .colors import BODY_COLORS, BODY_LABELS, INTERIOR_COLORS, INTERIOR_LABELS, clean_keys
from .i18n import current_language, plural, tr, tr_lazy
from .access import can_open
from .lead_intake import source_label
from .search import phone_q
from .lead_cars import (
    car_call_due_exists,
    car_called_recent_exists,
    car_waiting_exists,
    describe_lead_cars,
    parse_car_choices,
    record_car_interest,
    resolve_called,
    sync_car_interests,
    vehicle_picker_options,
    wish_colors,
)
from .telegram_leads import notify_lead_saved


TIC_TAC_TOE_LINES = ((0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6))


def _tic_tac_toe_payload(game, user):
    symbol = 'X' if game.player_x_id == user.id else ('O' if game.player_o_id == user.id else '')
    return {'id': game.id, 'board': list(game.board), 'status': game.status,
            'turn': game.current_turn, 'winner': game.winner, 'version': game.version,
            'symbol': symbol, 'can_move': game.status == 'active' and game.current_turn == symbol,
            'player_x': game.player_x.get_username(),
            'player_o': game.player_o.get_username() if game.player_o else None,
            'updated_at': game.updated_at.isoformat()}


@login_required
def lounge(request):
    return render(request, 'crm/games.html', {
        'tic_tac_toe_count': TicTacToeGame.objects.count(),
        'checkers_count': CheckersGame.objects.count(),
        'snake_players': SnakeScore.objects.count(),
        'classic_snake_players': ClassicSnakeScore.objects.count(),
        'game_2048_players': Game2048Score.objects.count(),
        'battleship_count': BattleshipGame.objects.count(),
    })


@login_required
def tic_tac_toe_page(request):
    return render(request, 'crm/lounge.html')


@login_required
@require_POST
def games_reset(request):
    if not request.user.is_superuser:
        return JsonResponse({'error': tr('Полный сброс доступен только администратору.')}, status=403)
    with transaction.atomic():
        tic_count = TicTacToeGame.objects.count()
        checkers_count = CheckersGame.objects.count()
        snake_count = SnakeScore.objects.count()
        classic_snake_count = ClassicSnakeScore.objects.count()
        game_2048_count = Game2048Score.objects.count()
        battleship_count = BattleshipGame.objects.count()
        TicTacToeGame.objects.all().delete()
        CheckersGame.objects.all().delete()
        SnakeScore.objects.all().delete()
        ClassicSnakeScore.objects.all().delete()
        Game2048Score.objects.all().delete()
        BattleshipGame.objects.all().delete()
    return JsonResponse({
        'ok': True,
        'deleted': tic_count + checkers_count + snake_count + classic_snake_count + game_2048_count + battleship_count,
        'tic_tac_toe': tic_count,
        'checkers': checkers_count,
        'snake': snake_count,
        'classic_snake': classic_snake_count,
        'game_2048': game_2048_count,
        'battleship': battleship_count,
    })


@login_required
def tic_tac_toe_lobby(request):
    waiting = TicTacToeGame.objects.filter(status='waiting', player_o__isnull=True).exclude(player_x=request.user).select_related('player_x')[:20]
    mine = TicTacToeGame.objects.filter(Q(player_x=request.user) | Q(player_o=request.user), status__in=['waiting','active']).select_related('player_x','player_o').first()
    return JsonResponse({'waiting': [{'id': g.id, 'username': g.player_x.get_username()} for g in waiting],
                         'current_game': _tic_tac_toe_payload(mine, request.user) if mine else None})


@login_required
@require_POST
def tic_tac_toe_create(request):
    game = TicTacToeGame.objects.filter(Q(player_x=request.user) | Q(player_o=request.user), status__in=['waiting','active']).select_related('player_x','player_o').first()
    game = game or TicTacToeGame.objects.create(player_x=request.user)
    return JsonResponse(_tic_tac_toe_payload(game, request.user))


@login_required
@require_POST
def tic_tac_toe_join(request, game_id):
    with transaction.atomic():
        game = get_object_or_404(TicTacToeGame.objects.select_for_update(), pk=game_id)
        if game.player_x_id == request.user.id:
            return JsonResponse({'error': tr('Нельзя играть против самого себя.')}, status=400)
        if game.status != 'waiting' or game.player_o_id:
            return JsonResponse({'error': tr('Эту игру уже занял другой игрок.')}, status=409)
        if TicTacToeGame.objects.filter(Q(player_x=request.user) | Q(player_o=request.user), status__in=['waiting','active']).exclude(pk=game.pk).exists():
            return JsonResponse({'error': tr('Сначала завершите текущую игру.')}, status=409)
        game.player_o, game.status, game.version = request.user, 'active', game.version + 1
        game.save(update_fields=['player_o','status','version','updated_at'])
    return JsonResponse(_tic_tac_toe_payload(game, request.user))


@login_required
def tic_tac_toe_state(request, game_id):
    game = get_object_or_404(TicTacToeGame.objects.select_related('player_x','player_o'), pk=game_id)
    if request.user.id not in (game.player_x_id, game.player_o_id):
        return JsonResponse({'error': tr('Нет доступа к этой игре.')}, status=403)
    return JsonResponse(_tic_tac_toe_payload(game, request.user))


@login_required
@require_POST
def tic_tac_toe_move(request, game_id):
    try:
        position = int(json.loads(request.body or '{}').get('position'))
    except (TypeError, ValueError, json.JSONDecodeError):
        return JsonResponse({'error': tr('Некорректный ход.')}, status=400)
    if position not in range(9):
        return JsonResponse({'error': tr('Некорректная клетка.')}, status=400)
    with transaction.atomic():
        game = get_object_or_404(TicTacToeGame.objects.select_for_update().select_related('player_x','player_o'), pk=game_id)
        symbol = 'X' if game.player_x_id == request.user.id else ('O' if game.player_o_id == request.user.id else '')
        if not symbol:
            return JsonResponse({'error': tr('Нет доступа к этой игре.')}, status=403)
        if game.status != 'active' or game.current_turn != symbol:
            return JsonResponse({'error': tr('Сейчас нельзя сделать этот ход.')}, status=409)
        board = list(game.board)
        if board[position] != '-':
            return JsonResponse({'error': tr('Эта клетка уже занята.')}, status=409)
        board[position] = symbol
        game.board = ''.join(board)
        if any(board[a] == board[b] == board[c] == symbol for a,b,c in TIC_TAC_TOE_LINES):
            game.status, game.winner = 'finished', symbol
        elif '-' not in board:
            game.status, game.winner = 'finished', 'D'
        else:
            game.current_turn = 'O' if symbol == 'X' else 'X'
        game.version += 1
        game.save(update_fields=['board','current_turn','status','winner','version','updated_at'])
    return JsonResponse(_tic_tac_toe_payload(game, request.user))


def _split_passport_combined(passport_combined):
    normalized = re.sub(r'\s+', '', (passport_combined or '').strip())
    if not normalized:
        return '', ''
    if len(normalized) >= 2:
        return normalized[:2], normalized[2:]
    return normalized, ''


def _get_passport_parts(request, fallback_series='', fallback_number=''):
    passport_series = request.POST.get('passport_series', fallback_series).strip()
    passport_number = request.POST.get('passport_number', fallback_number).strip()
    if 'passport_combined' in request.POST:
        passport_combined = request.POST.get('passport_combined', '')
        passport_series, passport_number = _split_passport_combined(passport_combined)
        return passport_series, passport_number
    passport_combined = request.POST.get('passport_combined', '').strip()
    if passport_combined:
        passport_series, passport_number = _split_passport_combined(passport_combined)
    return passport_series, passport_number


def _normalize_range_km(value):
    value = re.sub(r'\s+', '', value or '')
    if not value:
        return None
    return value if re.fullmatch(r'\d+(?:/\d+)?', value) else None


def _is_accountant(user):
    if not user.is_authenticated:
        return False
    try:
        profile = user.employee_profile
    except EmployeeProfile.DoesNotExist:
        return False
    return not user.is_superuser and profile.is_active and profile.role.name == Role.RoleName.ACCOUNTANT


def _is_sales_manager(user):
    if not user.is_authenticated or user.is_superuser:
        return False
    try:
        profile = user.employee_profile
    except EmployeeProfile.DoesNotExist:
        return False
    return profile.role.name == Role.RoleName.MANAGER


def _accountant_ledger_balance():
    certificate_income, expenses = _accountant_ledger_totals()
    return certificate_income - expenses


def _accountant_ledger_totals(date_from=None, date_to=None):
    clients = AccountantClient.objects.all()
    client_expenses = AccountantExpense.objects.all()
    salary_expenses = EmployeeSalaryTransaction.objects.all()
    other_expenses = AccountantOtherExpense.objects.all()
    if date_from:
        clients = clients.filter(client_date__gte=date_from)
        client_expenses = client_expenses.filter(expense_date__gte=date_from)
        salary_expenses = salary_expenses.filter(payment_date__gte=date_from)
        other_expenses = other_expenses.filter(expense_date__gte=date_from)
    if date_to:
        clients = clients.filter(client_date__lte=date_to)
        client_expenses = client_expenses.filter(expense_date__lte=date_to)
        salary_expenses = salary_expenses.filter(payment_date__lte=date_to)
        other_expenses = other_expenses.filter(expense_date__lte=date_to)
    certificate_income = clients.aggregate(total=Coalesce(Sum('certificate_amount'), Decimal('0')))['total']
    total_expenses = sum((queryset.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total'] for queryset in (client_expenses, salary_expenses, other_expenses)), Decimal('0'))
    return certificate_income, total_expenses


def accountant_login(request):
    if request.user.is_authenticated and _is_accountant(request.user):
        return redirect('accountant')
    error = False
    if request.method == 'POST':
        user = authenticate(request, username=request.POST.get('username', '').strip(), password=request.POST.get('password', ''))
        if user and _is_accountant(user):
            login(request, user)
            return redirect('accountant')
        error = True
    return render(request, 'registration/accountant_login.html', {'error': error})


def accountant_logout(request):
    if request.method == 'POST':
        logout(request)
    return redirect('accountant-login')


@login_required(login_url='accountant-login')
def accountant(request):
    if not _is_accountant(request.user):
        return redirect('accountant-login')
    certificate_income, ledger_expenses = _accountant_ledger_totals()
    today = timezone.localdate()
    month_start = today.replace(day=1)
    return render(request, 'crm/accountant_home.html', {
        'rating_stats': manager_rating_stats(month_start, today),
        'rating_from': month_start,
        'rating_to': today,
        'client_count': AccountantClient.objects.count(),
        'employee_count': CashEmployee.objects.count(),
        'certificate_income': certificate_income,
        'ledger_expenses': ledger_expenses,
        'cash_balance': certificate_income - ledger_expenses,
    })


@login_required(login_url='accountant-login')
def accountant_clients(request):
    if not _is_accountant(request.user):
        return redirect('accountant-login')
    return render(request, 'crm/accountant.html')


@login_required(login_url='accountant-login')
def accountant_expenses(request):
    if not _is_accountant(request.user):
        return redirect('accountant-login')
    return render(request, 'crm/accountant_expenses.html')


@login_required(login_url='accountant-login')
def accountant_expenses_api(request):
    if not _is_accountant(request.user):
        return JsonResponse({'error': tr('Доступ только для бухгалтера.')}, status=403)
    if request.method == 'GET':
        date_from = parse_date(request.GET.get('from', '').strip()) if request.GET.get('from') else None
        date_to = parse_date(request.GET.get('to', '').strip()) if request.GET.get('to') else None
        if (request.GET.get('from') and not date_from) or (request.GET.get('to') and not date_to):
            return JsonResponse({'error': tr('Укажите корректный период дат.')}, status=400)
        if date_from and date_to and date_from > date_to:
            return JsonResponse({'error': tr('Дата начала периода позже даты окончания.')}, status=400)
        expenses = AccountantOtherExpense.objects.all()
        if date_from:
            expenses = expenses.filter(expense_date__gte=date_from)
        if date_to:
            expenses = expenses.filter(expense_date__lte=date_to)
        q = request.GET.get('q', '').strip()
        if q:
            expenses = expenses.filter(Q(description__icontains=q) | Q(note__icontains=q))
        total = expenses.count()
        amount_total = expenses.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
        page = Paginator(expenses.order_by('-expense_date', '-id'), 50).get_page(request.GET.get('page', 1))
        return JsonResponse({'results': [
            {'id': item.id, 'description': item.description, 'amount': str(item.amount), 'date': item.expense_date.isoformat(), 'note': item.note}
            for item in page.object_list
        ], 'total': total, 'amount_total': str(amount_total), 'page': page.number, 'pages': page.paginator.num_pages or 1})
    if request.method != 'POST':
        return JsonResponse({'error': tr('Метод не поддерживается.')}, status=405)
    action = request.POST.get('action', '')
    expense_id = request.POST.get('id', '').strip()
    try:
        if action == 'delete_other_expense':
            get_object_or_404(AccountantOtherExpense, pk=expense_id).delete()
            return JsonResponse({'ok': True})
        if action != 'save_other_expense':
            return JsonResponse({'error': tr('Неизвестное действие.')}, status=400)
        description = request.POST.get('description', '').strip()
        note = request.POST.get('note', '').strip()
        expense_date = parse_date(request.POST.get('date', ''))
        amount = Decimal(request.POST.get('amount', ''))
        if not description:
            raise ValueError(tr('Укажите название расхода.'))
        if len(description) > 255 or len(note) > 255:
            raise ValueError(tr('Текст не должен быть длиннее 255 символов.'))
        if not expense_date:
            raise ValueError(tr('Укажите корректную дату расхода.'))
        if not amount.is_finite() or amount <= 0 or amount >= Decimal('1000000000000') or amount.as_tuple().exponent < -2:
            raise ValueError(tr('Сумма расхода должна быть больше нуля и содержать не более двух знаков после запятой.'))
        expense = get_object_or_404(AccountantOtherExpense, pk=expense_id) if expense_id else AccountantOtherExpense(created_by=request.user)
        expense.description, expense.amount, expense.expense_date, expense.note = description, amount, expense_date, note
        expense.save()
        return JsonResponse({'ok': True, 'id': expense.id})
    except (InvalidOperation, TypeError, ValueError) as exc:
        return JsonResponse({'error': str(exc) or tr('Проверьте введённые данные.')}, status=400)


@login_required(login_url='accountant-login')
def accountant_overview_api(request):
    if not _is_accountant(request.user):
        return JsonResponse({'error': tr('Доступ только для бухгалтера.')}, status=403)

    if request.method == 'GET':
        date_from_raw = request.GET.get('from', '').strip()
        date_to_raw = request.GET.get('to', '').strip()
        date_from = parse_date(date_from_raw) if date_from_raw else None
        date_to = parse_date(date_to_raw) if date_to_raw else None
        if (date_from_raw and not date_from) or (date_to_raw and not date_to):
            return JsonResponse({'error': tr('Укажите корректный период дат.')}, status=400)
        if date_from and date_to and date_from > date_to:
            return JsonResponse({'error': tr('Дата начала периода позже даты окончания.')}, status=400)

        q = request.GET.get('q', '').strip()
        clients = AccountantClient.objects.all()
        client_expenses = AccountantExpense.objects.select_related('client').all()
        salaries = EmployeeSalaryTransaction.objects.select_related('employee').all()
        other_expenses = AccountantOtherExpense.objects.all()
        if date_from:
            clients = clients.filter(client_date__gte=date_from)
            client_expenses = client_expenses.filter(expense_date__gte=date_from)
            salaries = salaries.filter(payment_date__gte=date_from)
            other_expenses = other_expenses.filter(expense_date__gte=date_from)
        if date_to:
            clients = clients.filter(client_date__lte=date_to)
            client_expenses = client_expenses.filter(expense_date__lte=date_to)
            salaries = salaries.filter(payment_date__lte=date_to)
            other_expenses = other_expenses.filter(expense_date__lte=date_to)

        certificates = clients.filter(certificate_amount__gt=0).order_by('-client_date', '-id')
        expenses_by_client = client_expenses.order_by('-expense_date', '-id')
        payroll = salaries.order_by('-payment_date', '-id')
        other = other_expenses.order_by('-expense_date', '-id')
        matching_clients = clients
        if q:
            certificates = certificates.filter(Q(full_name__icontains=q) | Q(vehicle_name__icontains=q))
            expenses_by_client = expenses_by_client.filter(Q(description__icontains=q) | Q(client__full_name__icontains=q) | Q(client__vehicle_name__icontains=q))
            payroll = payroll.filter(Q(employee__first_name__icontains=q) | Q(employee__last_name__icontains=q) | Q(employee__position__icontains=q) | Q(note__icontains=q))
            other = other.filter(Q(description__icontains=q) | Q(note__icontains=q))
            matching_clients = matching_clients.filter(Q(full_name__icontains=q) | Q(vehicle_name__icontains=q))

        certificate_income = certificates.aggregate(total=Coalesce(Sum('certificate_amount'), Decimal('0')))['total']
        client_expense_total = expenses_by_client.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
        salary_expense_total = payroll.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
        other_expense_total = other.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
        all_expenses = client_expense_total + salary_expense_total + other_expense_total
        client_count = matching_clients.count()

        total = certificates.count() + expenses_by_client.count() + payroll.count() + other.count()
        try:
            page_number = max(1, int(request.GET.get('page', '1')))
        except (TypeError, ValueError):
            page_number = 1
        pages = max(1, (total + 49) // 50)
        page_number = min(page_number, pages)
        take = page_number * 50
        movements = []
        for item in certificates[:take]:
            movements.append({'id': item.id, 'date': item.client_date.isoformat(), 'type': 'income', 'type_label': tr('Приход сертификата'), 'source': item.full_name, 'description': item.vehicle_name, 'amount': str(item.certificate_amount), 'editable': False})
        for item in expenses_by_client[:take]:
            movements.append({'id': item.id, 'date': item.expense_date.isoformat(), 'type': 'expense', 'type_label': tr('Расход клиента'), 'source': item.client.full_name, 'description': item.description, 'amount': str(item.amount), 'editable': False})
        for item in payroll[:take]:
            movements.append({'id': item.id, 'date': item.payment_date.isoformat(), 'type': 'expense', 'type_label': item.get_transaction_type_display(), 'source': str(item.employee), 'description': item.note or item.get_transaction_type_display(), 'amount': str(item.amount), 'editable': False})
        for item in other[:take]:
            movements.append({'id': item.id, 'date': item.expense_date.isoformat(), 'type': 'expense', 'type_label': tr('Общий расход'), 'source': tr('Прочие расходы'), 'description': item.description, 'note': item.note, 'amount': str(item.amount), 'editable': True})
        movements.sort(key=lambda item: (item['date'], item['id'], item['type_label']), reverse=True)
        offset = (page_number - 1) * 50
        return JsonResponse({
            'client_count': client_count,
            'income': str(certificate_income),
            'client_expenses': str(client_expense_total),
            'salary_expenses': str(salary_expense_total),
            'other_expenses': str(other_expense_total),
            'expenses': str(all_expenses),
            'cash': str(certificate_income - all_expenses),
            'results': movements[offset:offset + 50],
            'total': total,
            'page': page_number,
            'pages': pages,
        })

    return JsonResponse({'error': tr('Метод не поддерживается.')}, status=405)


@login_required(login_url='accountant-login')
def accountant_api(request):
    if not _is_accountant(request.user):
        return JsonResponse({'error': tr('Доступ только для бухгалтера.')}, status=403)
    if request.method == 'GET':
        clients = AccountantClient.objects.select_related('manager').prefetch_related(
            Prefetch('expenses', queryset=AccountantExpense.objects.order_by('-expense_date', '-id')),
        ).annotate(expense_total=Coalesce(Sum('expenses__amount'), Decimal('0')))
        q = request.GET.get('q', '').strip()
        if q:
            clients = clients.filter(Q(full_name__icontains=q) | Q(vehicle_name__icontains=q) | Q(manager__first_name__icontains=q) | Q(manager__last_name__icontains=q))
        manager_filter = request.GET.get('manager', '').strip()
        if manager_filter == 'none':
            clients = clients.filter(manager__isnull=True)
        elif manager_filter.isdigit():
            clients = clients.filter(manager_id=int(manager_filter))
        date_from = parse_date(request.GET.get('from', '') or '')
        date_to = parse_date(request.GET.get('to', '') or '')
        if date_from:
            clients = clients.filter(client_date__gte=date_from)
        if date_to:
            clients = clients.filter(client_date__lte=date_to)
        clients = clients.order_by('-client_date', '-id')
        page = Paginator(clients, 50).get_page(request.GET.get('page', 1))
        client_rows = []
        for client in page.object_list:
            expenses = list(client.expenses.all())
            expense_total = client.expense_total or Decimal('0')
            client_rows.append({
                'id': client.id, 'name': client.full_name, 'vehicle': client.vehicle_name,
                'manager': str(client.manager) if client.manager else '', 'manager_id': client.manager_id,
                'date': client.client_date.isoformat(), 'certificate': str(client.certificate_amount),
                'expense_total': str(expense_total), 'balance': str(client.certificate_amount - expense_total),
                'expenses': [{'id': e.id, 'description': e.description, 'amount': str(e.amount), 'date': e.expense_date.isoformat()} for e in expenses],
            })
        summary_clients = AccountantClient.objects.all()
        if date_from:
            summary_clients = summary_clients.filter(client_date__gte=date_from)
        if date_to:
            summary_clients = summary_clients.filter(client_date__lte=date_to)
        if manager_filter == 'none':
            summary_clients = summary_clients.filter(manager__isnull=True)
        elif manager_filter.isdigit():
            summary_clients = summary_clients.filter(manager_id=int(manager_filter))
        income = summary_clients.aggregate(total=Coalesce(Sum('certificate_amount'), Decimal('0')))['total']
        summary_expenses = AccountantExpense.objects.all()
        if date_from:
            summary_expenses = summary_expenses.filter(expense_date__gte=date_from)
        if date_to:
            summary_expenses = summary_expenses.filter(expense_date__lte=date_to)
        if manager_filter == 'none':
            summary_expenses = summary_expenses.filter(client__manager__isnull=True)
        elif manager_filter.isdigit():
            summary_expenses = summary_expenses.filter(client__manager_id=int(manager_filter))
        expense_sum = summary_expenses.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
        if not manager_filter:
            salary_expenses = EmployeeSalaryTransaction.objects.all()
            other_expenses = AccountantOtherExpense.objects.all()
            if date_from:
                salary_expenses = salary_expenses.filter(payment_date__gte=date_from)
                other_expenses = other_expenses.filter(expense_date__gte=date_from)
            if date_to:
                salary_expenses = salary_expenses.filter(payment_date__lte=date_to)
                other_expenses = other_expenses.filter(expense_date__lte=date_to)
            expense_sum += salary_expenses.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
            expense_sum += other_expenses.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
        managers = [{'id': employee.id, 'name': str(employee)} for employee in CashEmployee.objects.order_by('last_name', 'first_name')]
        return JsonResponse({'results': client_rows, 'page': page.number, 'pages': page.paginator.num_pages, 'total': page.paginator.count, 'income': str(income), 'expenses': str(expense_sum), 'balance': str(income - expense_sum), 'managers': managers})
    if request.method != 'POST':
        return JsonResponse({'error': tr('Метод не поддерживается.')}, status=405)
    action = request.POST.get('action', '')
    try:
        if action in ('save_client', 'save_expense'):
            date_field = 'date'
            parsed_date = parse_date(request.POST.get(date_field, ''))
            if not parsed_date:
                raise ValueError(tr('Укажите корректную дату.'))
            amount = Decimal(request.POST.get('amount', ''))
            if not amount.is_finite() or amount >= Decimal('1000000000000') or amount.normalize().as_tuple().exponent < -2:
                raise ValueError(tr('Сумма должна содержать не более двух знаков после запятой.'))
            if amount < 0 or (action == 'save_expense' and amount <= 0):
                raise ValueError(tr('Сумма должна быть больше нуля.'))
            if action == 'save_client':
                client_id = request.POST.get('id', '').strip()
                client = get_object_or_404(AccountantClient, pk=client_id) if client_id else AccountantClient(created_by=request.user)
                name = request.POST.get('name', '').strip()
                vehicle = request.POST.get('vehicle', '').strip()
                if not name or not vehicle:
                    raise ValueError(tr('Заполните имя клиента и название машины.'))
                if len(name) > 255 or len(vehicle) > 255:
                    raise ValueError(tr('Имя клиента и название машины должны быть не длиннее 255 символов.'))
                manager_id = request.POST.get('manager', '').strip()
                if manager_id and not CashEmployee.objects.filter(pk=manager_id).exists():
                    raise ValueError(tr('Выбранный менеджер не найден. Обновите страницу и выберите его снова.'))
                client.full_name, client.vehicle_name = name, vehicle
                client.client_date, client.certificate_amount = parsed_date, amount
                client.manager = CashEmployee.objects.filter(pk=manager_id).first() if manager_id else None
                client.save()
            else:
                client = get_object_or_404(AccountantClient, pk=request.POST.get('client_id'))
                expense_id = request.POST.get('id', '').strip()
                expense = get_object_or_404(AccountantExpense, pk=expense_id, client=client) if expense_id else AccountantExpense(client=client, created_by=request.user)
                description = request.POST.get('description', '').strip()
                if not description:
                    raise ValueError(tr('Укажите описание расхода.'))
                if len(description) > 255:
                    raise ValueError(tr('Описание расхода должно быть не длиннее 255 символов.'))
                expense.description, expense.amount, expense.expense_date = description, amount, parsed_date
                expense.save()
            return JsonResponse({'ok': True})
        if action == 'delete_client':
            get_object_or_404(AccountantClient, pk=request.POST.get('id')).delete()
            return JsonResponse({'ok': True})
        if action == 'delete_expense':
            get_object_or_404(AccountantExpense, pk=request.POST.get('id')).delete()
            return JsonResponse({'ok': True})
        return JsonResponse({'error': tr('Неизвестное действие.')}, status=400)
    except ValueError as exc:
        return JsonResponse({'error': str(exc) or tr('Проверьте введённые данные.')}, status=400)
    except InvalidOperation:
        return JsonResponse({'error': tr('Укажите корректную сумму.')}, status=400)


@login_required(login_url='accountant-login')
def accountant_salary(request):
    if not _is_accountant(request.user):
        return redirect('accountant-login')
    return render(request, 'crm/accountant_salary.html')


@login_required(login_url='accountant-login')
def accountant_salary_api(request):
    if not _is_accountant(request.user):
        return JsonResponse({'error': tr('Доступ только для бухгалтера.')}, status=403)

    if request.method == 'GET':
        today = timezone.localdate()
        month_value = request.GET.get('month', '')
        month_start = parse_date(f'{month_value}-01') if re.fullmatch(r'\d{4}-\d{2}', month_value) else None
        if not month_start:
            month_start = today.replace(day=1)
            month_value = month_start.strftime('%Y-%m')
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        month_end = next_month - timedelta(days=1)

        employees = CashEmployee.objects.all().order_by('last_name', 'first_name')
        query = request.GET.get('q', '').strip()
        if query:
            employees = employees.filter(
                Q(first_name__icontains=query) | Q(last_name__icontains=query) |
                Q(position__icontains=query) | Q(phone_primary__icontains=query) |
                phone_q('phone_primary', query)
            )
        employee_rows = list(employees)
        employee_ids = [employee.id for employee in employee_rows]
        totals = {
            row['employee_id']: row
            for row in EmployeeSalaryTransaction.objects.filter(
                employee_id__in=employee_ids,
                payment_date__gte=month_start,
                payment_date__lte=month_end,
            ).values('employee_id').annotate(
                salary_paid=Coalesce(Sum('amount', filter=Q(transaction_type=EmployeeSalaryTransaction.TransactionType.SALARY)), Decimal('0')),
                advances=Coalesce(Sum('amount', filter=Q(transaction_type=EmployeeSalaryTransaction.TransactionType.ADVANCE)), Decimal('0')),
            )
        }
        rating_points = dict(
            ManagerRating.objects.filter(
                employee_id__in=employee_ids,
                rated_on__gte=month_start,
                rated_on__lte=min(month_end, today),
            ).values('employee_id').annotate(total=Sum('score')).values_list('employee_id', 'total')
        )
        employees_data = []
        for employee in employee_rows:
            paid = totals.get(employee.id, {})
            salary = employee.salary_amount or Decimal('0')
            salary_paid = paid.get('salary_paid', Decimal('0'))
            advances = paid.get('advances', Decimal('0'))
            employees_data.append({
                'id': employee.id,
                'first_name': employee.first_name,
                'last_name': employee.last_name,
                'name': str(employee),
                'position': employee.position,
                'phone': employee.phone_primary,
                'start_date': employee.start_date.isoformat() if employee.start_date else '',
                'salary_day': employee.salary_day,
                'salary': str(salary),
                'salary_paid': str(salary_paid),
                'advances': str(advances),
                'remaining': str(salary - salary_paid - advances),
                'rating_points': rating_points.get(employee.id, 0),
            })

        transactions = EmployeeSalaryTransaction.objects.select_related('employee').filter(
            payment_date__gte=month_start, payment_date__lte=month_end,
        )
        if query:
            transactions = transactions.filter(
                Q(employee__first_name__icontains=query) | Q(employee__last_name__icontains=query) |
                Q(employee__position__icontains=query) | Q(note__icontains=query)
            )
        page = Paginator(transactions.order_by('-payment_date', '-id'), 50).get_page(request.GET.get('page', 1))
        transaction_rows = [{
            'id': item.id,
            'employee_id': item.employee_id,
            'employee': str(item.employee),
            'type': item.transaction_type,
            'type_label': item.get_transaction_type_display(),
            'amount': str(item.amount),
            'date': item.payment_date.isoformat(),
            'note': item.note,
        } for item in page.object_list]
        month_transactions = EmployeeSalaryTransaction.objects.filter(payment_date__gte=month_start, payment_date__lte=month_end)
        salary_total = month_transactions.filter(transaction_type=EmployeeSalaryTransaction.TransactionType.SALARY).aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
        advance_total = month_transactions.filter(transaction_type=EmployeeSalaryTransaction.TransactionType.ADVANCE).aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total']
        certificate_income, accountant_expenses = _accountant_ledger_totals()
        return JsonResponse({
            'month': month_value,
            'income': str(certificate_income),
            'expenses': str(accountant_expenses),
            'cash': str(certificate_income - accountant_expenses),
            'salary_total': str(salary_total),
            'advance_total': str(advance_total),
            'employees': employees_data,
            'transactions': transaction_rows,
            'page': page.number,
            'pages': page.paginator.num_pages,
            'transaction_count': page.paginator.count,
        })

    if request.method != 'POST':
        return JsonResponse({'error': tr('Метод не поддерживается.')}, status=405)
    action = request.POST.get('action', '')
    try:
        if action == 'save_employee':
            employee_id = request.POST.get('id', '').strip()
            first_name = request.POST.get('first_name', '').strip()
            last_name = request.POST.get('last_name', '').strip()
            position = request.POST.get('position', '').strip()
            if not first_name or not last_name:
                raise ValueError(tr('Укажите имя и фамилию сотрудника.'))
            salary = Decimal(request.POST.get('salary', ''))
            if not salary.is_finite() or salary < 0 or salary >= Decimal('10000000000') or salary.as_tuple().exponent < -2:
                raise ValueError(tr('Укажите корректный размер месячной зарплаты.'))
            salary_day_raw = request.POST.get('salary_day', '').strip()
            salary_day = int(salary_day_raw) if salary_day_raw else None
            if salary_day is not None and not 1 <= salary_day <= 31:
                raise ValueError(tr('День выплаты должен быть от 1 до 31.'))
            start_date_raw = request.POST.get('start_date', '').strip()
            start_date = parse_date(start_date_raw) if start_date_raw else None
            if start_date_raw and not start_date:
                raise ValueError(tr('Укажите корректную дату начала работы.'))
            employee = get_object_or_404(CashEmployee, pk=employee_id) if employee_id else CashEmployee(external_id=uuid.uuid4().hex, created_by=request.user)
            employee.first_name = first_name
            employee.last_name = last_name
            employee.position = position
            employee.phone_primary = request.POST.get('phone', '').strip()[:32]
            employee.salary_amount = salary
            employee.salary_day = salary_day
            employee.start_date = start_date
            employee.updated_by = request.user
            employee.save()
            return JsonResponse({'ok': True, 'id': employee.id})

        if action in ('save_payment', 'delete_payment'):
            with transaction.atomic():
                if action == 'delete_payment':
                    payment = get_object_or_404(EmployeeSalaryTransaction.objects.select_for_update(), pk=request.POST.get('id'))
                    payment.delete()
                    return JsonResponse({'ok': True, 'cash': str(_accountant_ledger_balance())})

                employee = get_object_or_404(CashEmployee, pk=request.POST.get('employee_id'))
                payment_id = request.POST.get('id', '').strip()
                payment = get_object_or_404(EmployeeSalaryTransaction.objects.select_for_update(), pk=payment_id) if payment_id else EmployeeSalaryTransaction(created_by=request.user)
                transaction_type = request.POST.get('type', '').strip()
                if transaction_type not in EmployeeSalaryTransaction.TransactionType.values:
                    raise ValueError(tr('Выберите зарплату или аванс.'))
                payment_date = parse_date(request.POST.get('date', ''))
                if not payment_date:
                    raise ValueError(tr('Укажите корректную дату выплаты.'))
                amount = Decimal(request.POST.get('amount', ''))
                if not amount.is_finite() or amount <= 0 or amount >= Decimal('1000000000000') or amount.as_tuple().exponent < -2:
                    raise ValueError(tr('Сумма выплаты должна быть больше нуля и содержать не более двух знаков после запятой.'))
                old_amount = payment.amount if payment.pk else Decimal('0')
                difference = amount - old_amount
                available_cash = _accountant_ledger_balance()
                if difference > available_cash:
                    raise ValueError(tr('В кассе недостаточно денег для этой выплаты.'))
                payment.employee = employee
                payment.transaction_type = transaction_type
                payment.amount = amount
                payment.payment_date = payment_date
                payment.note = request.POST.get('note', '').strip()[:255]
                payment.save()
                return JsonResponse({'ok': True, 'cash': str(_accountant_ledger_balance())})

        return JsonResponse({'error': tr('Неизвестное действие.')}, status=400)
    except (InvalidOperation, TypeError, ValueError) as exc:
        return JsonResponse({'error': str(exc) or tr('Проверьте введённые данные.')}, status=400)


@login_required
def theme_settings(request):
    theme = SiteTheme.get_current()
    error = ''
    saved = request.GET.get('saved') == '1'

    if request.method == 'POST':
        primary_color = request.POST.get('primary_color', '').strip().lower()
        preset = request.POST.get('preset', '')
        navigation = request.POST.get('navigation', '')
        card_style = request.POST.get('card_style', '')
        vehicle_card_style = request.POST.get('vehicle_card_style', '')
        try:
            radius = int(request.POST.get('radius', '16'))
        except ValueError:
            radius = 16
        if not re.fullmatch(r'#[0-9a-f]{6}', primary_color):
            error = tr('Выберите корректный цвет в формате #RRGGBB.')
        elif preset not in SiteTheme.Preset.values or navigation not in SiteTheme.Navigation.values:
            error = tr('Выберите корректный дизайн и расположение меню.')
        elif card_style not in SiteTheme.CardStyle.values or radius not in (0, 8, 16, 24):
            error = tr('Выберите корректный стиль карточек.')
        elif vehicle_card_style not in SiteTheme.VehicleCardStyle.values:
            error = tr('Выберите корректный дизайн автомобильных карточек.')
        else:
            theme.primary_color = primary_color
            theme.preset = preset
            theme.navigation = navigation
            theme.card_style = card_style
            theme.radius = radius
            theme.compact = request.POST.get('compact') == '1'
            theme.vehicle_card_style = vehicle_card_style
            theme.save()
            return redirect(f"{reverse('theme-settings')}?saved=1")

    return render(request, 'crm/settings.html', {
        'theme': theme,
        'theme_error': error,
        'theme_saved': saved,
    })


@login_required
def dashboard(request):
    requested_start = parse_date(request.GET.get('start')) if request.GET.get('start') else None
    requested_end = parse_date(request.GET.get('end')) if request.GET.get('end') else None
    today = timezone.localdate()
    start_date = requested_start or (today - timedelta(days=30))
    end_date = requested_end or today
    if start_date > end_date:
        start_date, end_date = end_date, start_date

    visit_data = {
        item['visit_date']: item['total']
        for item in LeadEntry.objects.filter(visit_date__range=(start_date, end_date))
        .values('visit_date')
        .annotate(total=Sum('visit_count'))
    }
    call_data = {
        item['last_call_at']: item['total']
        for item in LeadEntry.objects.filter(last_call_at__range=(start_date, end_date))
        .values('last_call_at')
        .annotate(total=Sum('call_count'))
    }
    sold_data = {
        item['signed_at__date']: item['total']
        for item in Deal.objects.filter(
            status=Deal.DealStatus.COMPLETED,
            signed_at__date__range=(start_date, end_date),
        )
        .values('signed_at__date')
        .annotate(total=Count('id'))
    }

    chart_series = []
    current_date = start_date
    total_visits = total_calls = total_sold = 0
    while current_date <= end_date:
        visits = visit_data.get(current_date, 0) or 0
        calls = call_data.get(current_date, 0) or 0
        sold = sold_data.get(current_date, 0) or 0
        chart_series.append(
            {
                'date': current_date.strftime('%Y-%m-%d'),
                'visits': visits,
                'calls': calls,
                'sold': sold,
            }
        )
        total_visits += visits
        total_calls += calls
        total_sold += sold
        current_date += timedelta(days=1)

    leads_count = LeadEntry.objects.count()
    vehicles_in_stock = (
        VehicleUnit.objects.filter(
            status=VehicleUnit.UnitStatus.AVAILABLE,
            vin__isnull=False,
        )
        .exclude(vin='')
        .count()
    )
    stats = {
        'customers': Customer.objects.count(),
        'leads': leads_count,
        'vehicles': vehicles_in_stock,
        'deals': Deal.objects.count(),
        'visits': total_visits,
        'calls': total_calls,
        'sold': total_sold,
        'sales_total': total_sold,
    }
    return render(
        request,
        'crm/dashboard.html',
        {
            'stats': stats,
            'chart_series': chart_series,
            'chart_start': start_date,
            'chart_end': end_date,
        },
    )


@login_required
def roles(request):
    roles_qs = Role.objects.select_related('permissions').order_by('name')
    return render(request, 'crm/roles.html', {'roles': roles_qs})


@login_required
def customers(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'return_deal_vehicle':
            deal_id = request.POST.get('return_deal_id')
            customer_id = request.POST.get('customer_id')
            deal = (
                Deal.objects.select_related('vehicle', 'vehicle_unit')
                .filter(pk=deal_id, customer_id=customer_id)
                .first()
            )
            if deal:
                if deal.status != Deal.DealStatus.CANCELED:
                    deal.status = Deal.DealStatus.CANCELED
                    deal.save(update_fields=['status'])
                if deal.vehicle_unit:
                    deal.vehicle_unit.status = VehicleUnit.UnitStatus.AVAILABLE
                    deal.vehicle_unit.save(update_fields=['status'])
                    _sync_vehicle_stock(deal.vehicle_unit.vehicle)
                else:
                    vehicle = deal.vehicle
                    if vehicle.stock_count == 0:
                        vehicle.stock_count = 1
                    if vehicle.status != Vehicle.VehicleStatus.RESERVED:
                        vehicle.status = vehicle.available_status()
                    vehicle.save(update_fields=['stock_count', 'status'])
            return redirect('customers')
        if action == 'update_customer':
            customer_id = request.POST.get('customer_id')
            customer = Customer.objects.filter(pk=customer_id).first()
            if customer:
                update_fields = []
                customer.full_name = request.POST.get('full_name', customer.full_name).strip() or customer.full_name
                update_fields.append('full_name')
                customer.phone = request.POST.get('phone', customer.phone).strip() or customer.phone
                update_fields.append('phone')
                customer.inn = request.POST.get('inn', customer.inn).strip()
                update_fields.append('inn')
                customer.pinfl = request.POST.get('pinfl', customer.pinfl).strip()
                update_fields.append('pinfl')
                passport_series, passport_number = _get_passport_parts(
                    request,
                    customer.passport_series,
                    customer.passport_number,
                )
                customer.passport_series = passport_series
                update_fields.append('passport_series')
                customer.passport_number = passport_number
                update_fields.append('passport_number')
                passport_issued_date_value = request.POST.get('passport_issued_date')
                customer.passport_issued_date = parse_date(passport_issued_date_value) if passport_issued_date_value else None
                update_fields.append('passport_issued_date')
                customer.passport_issued_by = request.POST.get(
                    'passport_issued_by',
                    customer.passport_issued_by,
                ).strip()
                update_fields.append('passport_issued_by')
                customer.address = request.POST.get('address', customer.address).strip()
                update_fields.append('address')
                customer.notes = request.POST.get('notes', customer.notes).strip()
                update_fields.append('notes')

                customer.save(update_fields=update_fields)

                for deal in customer.deals.all():
                    deal_update_fields = []
                    contract_number_key = f'deal_contract_number_{deal.id}'
                    if contract_number_key in request.POST:
                        deal.contract_number = request.POST.get(contract_number_key, '').strip()
                        deal_update_fields.append('contract_number')
                    contract_file = request.FILES.get(f'deal_contract_file_{deal.id}')
                    if contract_file:
                        deal.contract_file = contract_file
                        deal_update_fields.append('contract_file')
                    power_of_attorney_file = request.FILES.get(f'deal_power_of_attorney_file_{deal.id}')
                    if power_of_attorney_file:
                        deal.power_of_attorney_file = power_of_attorney_file
                        deal_update_fields.append('power_of_attorney_file')
                    if deal_update_fields:
                        deal.save(update_fields=deal_update_fields)

                passport_front = request.FILES.get('passport_front')
                if passport_front:
                    front_doc = customer.documents.filter(
                        description='Паспорт (лицевая сторона)',
                        document_type=CustomerDocument.DocumentType.PASSPORT,
                    ).first()
                    if front_doc:
                        front_doc.file = passport_front
                        front_doc.save(update_fields=['file'])
                    else:
                        CustomerDocument.objects.create(
                            customer=customer,
                            document_type=CustomerDocument.DocumentType.PASSPORT,
                            file=passport_front,
                            uploaded_by=request.user if request.user.is_authenticated else None,
                            description='Паспорт (лицевая сторона)',
                        )

                passport_back = request.FILES.get('passport_back')
                if passport_back:
                    back_doc = customer.documents.filter(
                        description='Паспорт (обратная сторона)',
                        document_type=CustomerDocument.DocumentType.PASSPORT,
                    ).first()
                    if back_doc:
                        back_doc.file = passport_back
                        back_doc.save(update_fields=['file'])
                    else:
                        CustomerDocument.objects.create(
                            customer=customer,
                            document_type=CustomerDocument.DocumentType.PASSPORT,
                            file=passport_back,
                            uploaded_by=request.user if request.user.is_authenticated else None,
                            description='Паспорт (обратная сторона)',
                        )
            return redirect('customers')
        if action == 'delete_customer':
            customer_id = request.POST.get('customer_id')
            customer = Customer.objects.filter(pk=customer_id).first()
            if customer:
                customer.delete()
            return redirect('customers')
        lead_source = None
        lead_source_id = request.POST.get('lead_source')
        if lead_source_id:
            lead_source = LeadSource.objects.filter(pk=lead_source_id).first()
        passport_series, passport_number = _get_passport_parts(request)

        customer = Customer.objects.create(
            full_name=request.POST.get('full_name', '').strip(),
            phone=request.POST.get('phone', '').strip(),
            inn=request.POST.get('inn', '').strip(),
            passport_series=passport_series,
            passport_number=passport_number,
            pinfl=request.POST.get('pinfl', '').strip(),
            passport_issued_date=parse_date(request.POST.get('passport_issued_date') or ''),
            passport_issued_by=request.POST.get('passport_issued_by', '').strip(),
            address=request.POST.get('address', '').strip(),
            lead_source=lead_source,
            notes=request.POST.get('notes', '').strip(),
        )
        passport_front = request.FILES.get('passport_front')
        if passport_front:
            CustomerDocument.objects.create(
                customer=customer,
                document_type=CustomerDocument.DocumentType.PASSPORT,
                file=passport_front,
                uploaded_by=request.user if request.user.is_authenticated else None,
                description='Паспорт (лицевая сторона)',
            )
        passport_back = request.FILES.get('passport_back')
        if passport_back:
            CustomerDocument.objects.create(
                customer=customer,
                document_type=CustomerDocument.DocumentType.PASSPORT,
                file=passport_back,
                uploaded_by=request.user if request.user.is_authenticated else None,
                description='Паспорт (обратная сторона)',
            )
        return redirect('customers')

    search_query = request.GET.get('q', '').strip()
    completed_deals = Deal.objects.filter(
        status__in=[Deal.DealStatus.SIGNED, Deal.DealStatus.COMPLETED],
    ).select_related('vehicle', 'vehicle_unit')
    customers_qs = (
        Customer.objects.select_related('lead_source', 'assigned_manager')
        .prefetch_related('documents', Prefetch('deals', queryset=completed_deals))
        .order_by('full_name')
    )
    if search_query:
        customers_qs = customers_qs.filter(
            Q(full_name__icontains=search_query)
            | Q(phone__icontains=search_query)
            | phone_q('phone', search_query)
            | Q(inn__icontains=search_query)
            | Q(pinfl__icontains=search_query)
        )
    return render(
        request,
        'crm/customers.html',
        {
            'customers': customers_qs,
            'lead_sources': LeadSource.objects.order_by('name'),
            'search_query': search_query,
        },
    )


@login_required
def lead_phone_history(request):
    """Return the existing lead's call history before a new interaction is saved."""
    phone_digits = re.sub(r'\D', '', request.GET.get('phone', ''))
    local_digits = phone_digits[-9:]
    if len(local_digits) != 9:
        return JsonResponse({'exists': False})

    matches = []
    for lead in LeadEntry.objects.only('id', 'name', 'phone', 'last_call_at', 'call_count', 'updated_at'):
        stored_digits = re.sub(r'\D', '', lead.phone or '')
        if stored_digits[-9:] == local_digits:
            matches.append(lead)

    if not matches:
        return JsonResponse({'exists': False})

    lead = max(
        matches,
        key=lambda item: (item.last_call_at or date.min, item.updated_at),
    )
    last_call_at = lead.last_call_at
    return JsonResponse(
        {
            'exists': True,
            'id': lead.id,
            'name': lead.name,
            'has_calls': bool(lead.call_count and last_call_at),
            'call_count': lead.call_count or 0,
            'last_call_at': last_call_at.isoformat() if last_call_at else None,
            'last_call_display': last_call_at.strftime('%d.%m.%Y') if last_call_at else None,
            'called_today': last_call_at == date.today(),
        }
    )


def parse_manager_rating(value):
    try:
        rating = int(value)
    except (TypeError, ValueError):
        return None
    return rating if 1 <= rating <= 10 else None


def sync_latest_manager_rating(lead_id, employee_id, score):
    """Editing a lead corrects the rating of its most recent contact."""
    latest = ManagerRating.objects.filter(lead_id=lead_id).order_by('-rated_on', '-id').first()
    if not score or not employee_id:
        if latest:
            latest.delete()
        return
    if latest:
        if latest.score != score or latest.employee_id != int(employee_id):
            latest.score = score
            latest.employee_id = employee_id
            latest.save(update_fields=['score', 'employee'])
    else:
        ManagerRating.objects.create(lead_id=lead_id, employee_id=employee_id, score=score)


def manager_rating_stats(date_from, date_to):
    rows = (
        ManagerRating.objects.filter(rated_on__gte=date_from, rated_on__lte=date_to)
        .values('employee_id', 'employee__first_name', 'employee__last_name')
        .annotate(total=Sum('score'), count=Count('id'), average=Avg('score'))
        .order_by('-total', '-average')
    )
    return [
        {
            'name': f"{row['employee__last_name']} {row['employee__first_name']}".strip(),
            'total': row['total'],
            'count': row['count'],
            'average': round(row['average'], 1),
        }
        for row in rows
    ]


# Quick filters above the leads list; "all" keeps the smart order below.
LEAD_PERIOD_FILTERS = {
    'all': tr_lazy('Все'),
    'urgent': tr_lazy('Сегодня и просроченные 1–3 дня'),
    'fresh': tr_lazy('Новые за 3 дня'),
    'soon': tr_lazy('Ближайшие 7 дней'),
    'overdue_old': tr_lazy('Давно просроченные'),
    'car_ready': tr_lazy('Машина в наличии — позвонить'),
    'called_today': tr_lazy('Сегодня звонили'),
    'car_called': tr_lazy('Недавно позвонили'),
    'car_waiting': tr_lazy('Ждут машину'),
    'online_new': tr_lazy('Новые заявки — позвонить'),
    'online': tr_lazy('Из рекламы'),
}
LEAD_RECENT_OVERDUE_DAYS = 3
LEAD_FRESH_DAYS = 3
LEAD_SOON_DAYS = 7


def lead_period_conditions(today):
    fresh_since = today - timedelta(days=LEAD_FRESH_DAYS - 1)
    urgent = Q(next_action_date__gte=today - timedelta(days=LEAD_RECENT_OVERDUE_DAYS), next_action_date__lte=today)
    fresh = (Q(last_interaction_at__gte=fresh_since) | Q(created_at__date__gte=fresh_since)) & ~urgent
    return {
        'urgent': urgent,
        'fresh': fresh,
        'soon': Q(next_action_date__gt=today, next_action_date__lte=today + timedelta(days=LEAD_SOON_DAYS)) & ~fresh,
        'overdue_old': Q(next_action_date__lt=today - timedelta(days=LEAD_RECENT_OVERDUE_DAYS)) & ~fresh,
        'car_ready': Q(car_call_due=True),
        'called_today': Q(last_call_at=today),
        'car_called': Q(car_called=True),
        'car_waiting': Q(car_waiting=True),
        'online_new': Q(online_new=True),
        'online': ~Q(source=''),
    }


def annotate_lead_priority(queryset, today):
    """Smart order: what needs action now first, long-forgotten dates last.

    0 — next date is today or 1–3 days overdue (newest date first)
    1 — added or contacted in the last 3 days
    2 — next date in the coming 7 days (nearest first)
    3 — next date later than that (nearest first)
    4 — no next date (latest contact first)
    5 — next date overdue by more than 3 days (most recent first)
    """
    queryset = queryset.annotate(
        last_interaction_at=Greatest(
            Coalesce('visit_date', date(1900, 1, 1)),
            Coalesce('last_call_at', date(1900, 1, 1)),
        ),
        car_call_due=car_call_due_exists(),
        car_called=car_called_recent_exists(),
        car_waiting=car_waiting_exists(),
        # Came from an ad form and nobody has called or met the client yet.
        online_new=Case(
            When(
                ~Q(source='') & Q(call_count=0, visit_count=0) & ~Q(status=LeadEntry.Status.CLOSED),
                then=Value(True),
            ),
            default=Value(False),
            output_field=BooleanField(),
        ),
    )
    conditions = lead_period_conditions(today)
    queryset = queryset.annotate(
        priority=Case(
            When(conditions['urgent'], then=Value(0)),
            When(conditions['fresh'], then=Value(1)),
            When(conditions['soon'], then=Value(2)),
            When(next_action_date__gt=today, then=Value(3)),
            When(next_action_date__isnull=True, then=Value(4)),
            default=Value(5),
            output_field=IntegerField(),
        ),
    )
    return queryset.annotate(
        date_key_desc=Case(When(priority__in=[0, 5], then=F('next_action_date'))),
        date_key_asc=Case(When(priority__in=[1, 2, 3], then=F('next_action_date'))),
    )


def describe_today_call(call, lead, today):
    """Badge for a lead that was already called today: when, by whom and who dialled."""
    if not call and lead.last_call_at != today:
        return None
    if not call:
        return {'time': '', 'who': '', 'direction': ''}
    who = str(call.employee) if call.employee_id else ''
    if not who and call.created_by_id:
        who = call.created_by.get_full_name() or call.created_by.get_username()
    return {
        'time': timezone.localtime(call.created_at).strftime('%H:%M'),
        'who': who,
        'direction': call.call_direction,
    }


def phone_tel_href(phone):
    """'+998 93-333-44-55' -> 'tel:+998933334455', so a tap on the number starts a call."""
    digits = re.sub(r'\D', '', phone or '')
    if not digits:
        return ''
    if len(digits) == 9:
        digits = '998' + digits
    return f'tel:+{digits}' if digits.startswith('998') or (phone or '').strip().startswith('+') else f'tel:{digits}'


def describe_days_ago(day, today):
    if not day:
        return ''
    days = (today - day).days
    if days == 0:
        return tr('сегодня')
    if days == 1:
        return tr('вчера')
    if days > 1:
        return tr('{0} назад', f'{days} {plural(days, "день|дня|дней")}')
    return ''


def describe_lead_history(lead, today):
    """Labels that show at a glance how often the client called or came in."""
    visits = lead.visit_count or 0
    calls = lead.call_count or 0

    def level(count):
        return 'none' if count == 0 else 'one' if count == 1 else 'two' if count == 2 else 'many'

    total = visits + calls
    return {
        'visits_label': f'{visits} {plural(visits, "раз|раза|раз")}' if visits else '',
        'visits_level': level(visits),
        'visit_ago': describe_days_ago(lead.visit_date, today),
        'calls_label': f'{calls} {plural(calls, "звонок|звонка|звонков")}' if calls else '',
        'calls_level': level(calls),
        'call_ago': describe_days_ago(lead.last_call_at, today),
        'is_repeat': total >= 2,
        'total_label': f'{total} {plural(total, "обращение|обращения|обращений")}',
        'was_in_showroom': visits >= 1,
    }


def describe_lead_managers(lead):
    """Everyone who served the client: the current manager first, then the others, newest first.

    Uses the prefetched ``served_contacts``; each entry says how many visits and calls they had.
    """
    counts, last_seen = {}, {}
    for order, contact in enumerate(getattr(lead, 'served_contacts', [])):
        counts[contact.employee_id] = counts.get(contact.employee_id, 0) + 1
        last_seen[contact.employee_id] = (order, contact.employee)
    if lead.employee_id and lead.employee_id not in last_seen:
        last_seen[lead.employee_id] = (-1, lead.employee)
    ordered = sorted(
        last_seen.items(),
        key=lambda item: (item[0] != lead.employee_id, -item[1][0]),
    )
    return [
        {
            'id': employee_id,
            'name': str(employee),
            'count': counts.get(employee_id, 0),
            'is_current': employee_id == lead.employee_id,
        }
        for employee_id, (_, employee) in ordered
    ]


def describe_lead_due(next_action_date, today):
    """Short label and tone for the "next date" column."""
    if not next_action_date:
        return None
    days = (next_action_date - today).days
    if days == 0:
        return {'label': tr('сегодня'), 'tone': 'today'}
    if days == 1:
        return {'label': tr('завтра'), 'tone': 'soon'}
    if days < 0:
        tone = 'overdue' if -days <= LEAD_RECENT_OVERDUE_DAYS else 'overdue-old'
        return {'label': tr('просрочено {0} дн.', -days), 'tone': tone}
    if days <= LEAD_SOON_DAYS:
        return {'label': tr('через {0} дн.', days), 'tone': 'soon'}
    return {'label': '', 'tone': 'later'}


@login_required
def lead_history(request, lead_id):
    """Modal content: every visit and call of one lead, oldest first."""
    lead = get_object_or_404(LeadEntry, pk=lead_id)
    today = timezone.localdate()
    contacts = list(lead.contacts.select_related('employee').prefetch_related('car_interests'))
    recorded_visits = sum(1 for c in contacts if c.contact_type == LeadContact.ContactType.VISIT)
    recorded_calls = sum(1 for c in contacts if c.contact_type == LeadContact.ContactType.CALL)
    # Leads added before the history existed only have counters and last dates.
    legacy_visits = max((lead.visit_count or 0) - recorded_visits, 0)
    legacy_calls = max((lead.call_count or 0) - recorded_calls, 0)
    previous_day = None
    for number, contact in enumerate(contacts, start=legacy_visits + legacy_calls + 1):
        contact.number = number
        contact.ago = describe_days_ago(contact.contacted_on, today)
        contact.source_label = source_label(contact.source)
        if contact.contact_type == LeadContact.ContactType.CALL:
            contact.kind = {'outgoing': 'call-out', 'incoming': 'call-in'}.get(contact.call_direction, 'call')
        else:
            contact.kind = contact.contact_type
        # The pause since the previous step, so the path of the client reads step by step.
        contact.gap_label = ''
        if previous_day:
            gap = (contact.contacted_on - previous_day).days
            contact.gap_label = tr('в тот же день') if gap <= 0 else tr('через {0}', f'{gap} {plural(gap, "день|дня|дней")}')
        previous_day = contact.contacted_on
        contact.is_last = False
        for interest in contact.car_interests.all():
            interest.colors_label = wish_colors(interest)
    if contacts:
        contacts[-1].is_last = True
    total = len(contacts) + legacy_visits + legacy_calls
    outgoing = sum(1 for c in contacts if c.call_direction == LeadContact.CallDirection.OUTGOING)
    incoming = sum(1 for c in contacts if c.call_direction == LeadContact.CallDirection.INCOMING)
    dates = [d for d in [lead.visit_date, lead.last_call_at] + [c.contacted_on for c in contacts] if d]
    return render(request, 'crm/_lead_history.html', {
        'lead': lead,
        'history': describe_lead_history(lead, today),
        'contacts': contacts,
        'total_count': total,
        'visit_total': lead.visit_count or 0,
        'call_total': lead.call_count or 0,
        'request_total': sum(1 for c in contacts if c.contact_type == LeadContact.ContactType.REQUEST),
        'outgoing_calls': outgoing,
        'incoming_calls': incoming,
        'first_date': min(dates) if dates else None,
        'last_date': max(dates) if dates else None,
        'last_ago': describe_days_ago(max(dates), today) if dates else '',
        'legacy_visits': legacy_visits,
        'legacy_calls': legacy_calls,
        'legacy_visit_date': lead.visit_date if legacy_visits and not recorded_visits else None,
        'legacy_call_date': lead.last_call_at if legacy_calls and not recorded_calls else None,
    })


LEAD_SORTS = {
    'smart': tr_lazy('По важности'),
    'new': tr_lazy('Сначала новые'),
    'old': tr_lazy('Сначала старые'),
    'contact': tr_lazy('По последнему обращению'),
}


def lead_day_label(day, today):
    if day == today:
        return tr('Сегодня')
    if day == today - timedelta(days=1):
        return tr('Вчера')
    label = date_format(day, 'j E' if day.year == today.year else 'j E Y')
    # Uzbek writes dates as "4-noyabr".
    return label.replace(' ', '-', 1).lower() if current_language() == 'uz' else label


@login_required
def leads(request, manager_id=None):
    employees_qs = CashEmployee.objects.order_by('last_name', 'first_name')
    selected_manager = get_object_or_404(CashEmployee, pk=manager_id) if manager_id else None
    # A manager adding leads on their own page (/leads/<id>/) must not rate themselves.
    can_rate_manager = not manager_id and not _is_sales_manager(request.user)

    def get_return_url():
        return_url = request.POST.get('return_url', '').strip()
        if return_url.startswith('/'):
            return return_url
        if manager_id:
            return reverse('leads-by-manager', kwargs={'manager_id': manager_id})
        return 'leads'

    if request.method == 'POST':
        action = request.POST.get('action', 'add')
        if action == 'update_status':
            lead_id = request.POST.get('lead_id')
            status_value = request.POST.get('status')
            if lead_id and status_value in LeadEntry.Status.values:
                LeadEntry.objects.filter(pk=lead_id).update(status=status_value)
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'status': status_value, 'id': int(lead_id) if str(lead_id).isdigit() else None})
            return redirect(get_return_url())
        if action == 'edit':
            lead_id = request.POST.get('lead_id')
            if lead_id:
                next_action_date = parse_date(request.POST.get('next_action_date', ''))
                update_data = {
                    'name': request.POST.get('name', '').strip(),
                    'phone': request.POST.get('phone', '').strip(),
                    'comment': request.POST.get('comment', '').strip(),
                    'employee_id': request.POST.get('employee') or None,
                    'next_action_date': next_action_date,
                }
                if can_rate_manager:
                    update_data['manager_rating'] = parse_manager_rating(request.POST.get('manager_rating'))
                current_lead = LeadEntry.objects.only('next_action_date').filter(pk=lead_id).first()
                if current_lead and current_lead.next_action_date != next_action_date:
                    update_data['next_action_notified_date'] = None
                status_value = request.POST.get('status')
                if status_value in LeadEntry.Status.values:
                    update_data['status'] = status_value
                if not (update_data['name'] and update_data['phone']):
                    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                        return JsonResponse({'error': tr('Укажите имя и номер телефона.')}, status=400)
                if update_data['name'] and update_data['phone']:
                    LeadEntry.objects.filter(pk=lead_id).update(**update_data)
                    if can_rate_manager:
                        sync_latest_manager_rating(
                            lead_id, update_data['employee_id'], update_data['manager_rating']
                        )
                    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                        lead = LeadEntry.objects.select_related('employee').filter(pk=lead_id).first()
                        if lead:
                            return JsonResponse(
                                {
                                    'id': lead.id,
                                    'name': lead.name,
                                    'phone': lead.phone,
                                    'comment': lead.comment or '',
                                    'status': lead.status,
                                    'status_display': lead.get_status_display(),
                                    'employee_id': lead.employee_id,
                                    'employee_name': str(lead.employee) if lead.employee else '—',
                                    'manager_rating': lead.manager_rating or '',
                                    'next_action_date': lead.next_action_date.isoformat() if lead.next_action_date else '',
                                    'next_action_display': lead.next_action_date.strftime('%d.%m.%Y') if lead.next_action_date else '—',
                                }
                            )
            return redirect(get_return_url())
        if action == 'resolve_car':
            interest_id = request.POST.get('interest_id', '')
            interest = (
                LeadCarInterest.objects.select_related('lead').filter(pk=interest_id).first()
                if interest_id.isdigit() else None
            )
            if interest and not interest.resolved_at:
                interest.resolved_at = timezone.now()
                interest.save(update_fields=['resolved_at'])
                # "Called" can also go into the history as our outgoing call.
                if request.POST.get('log_call') == '1':
                    lead = interest.lead
                    comment = request.POST.get('comment', '').strip()
                    employee_id = manager_id or lead.employee_id
                    lead.call_count = (lead.call_count or 0) + 1
                    lead.last_call_at = date.today()
                    if comment:
                        lead.comment = comment
                    lead.save(update_fields=['call_count', 'last_call_at', 'comment', 'updated_at'])
                    resolve_called(lead)
                    LeadContact.objects.create(
                        lead=lead,
                        contact_type=LeadContact.ContactType.CALL,
                        call_direction=LeadContact.CallDirection.OUTGOING,
                        contacted_on=lead.last_call_at,
                        employee_id=employee_id,
                        comment=comment or tr('Позвонили: {0} в наличии', interest.vehicle_label),
                        next_action_date=lead.next_action_date,
                        created_by=request.user if request.user.is_authenticated else None,
                    )
                    notify_lead_saved(lead, 'call', created=False, call_direction='outgoing')
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                if not interest:
                    return JsonResponse({'error': tr('Запись не найдена. Обновите страницу.')}, status=404)
                return JsonResponse({'ok': True, 'id': interest.lead_id})
            return redirect(get_return_url())
        if action == 'delete':
            lead_id = request.POST.get('lead_id')
            deleted = 0
            if lead_id:
                deleted, _ = LeadEntry.objects.filter(pk=lead_id).delete()
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'deleted': bool(deleted)})
            return redirect(get_return_url())
        # "+" in the list: one more call or visit of a lead that is already there.
        is_quick = action == 'add_contact'
        quick_lead = None
        if is_quick:
            lead_id = request.POST.get('lead_id', '')
            quick_lead = LeadEntry.objects.filter(pk=lead_id).first() if lead_id.isdigit() else None
            if not quick_lead:
                return JsonResponse({'error': tr('Лид не найден. Обновите страницу.')}, status=404)
        name = request.POST.get('name', '').strip()
        phone = request.POST.get('phone', '').strip()
        comment = request.POST.get('comment', '').strip()
        contact_type = request.POST.get('contact_type', 'call' if is_quick else 'visit')
        call_direction = request.POST.get('call_direction', '')
        new_status = request.POST.get('status', '')
        # "+" → "Только статус": change the status, add no call or visit.
        if is_quick and contact_type == 'status':
            if new_status not in LeadEntry.Status.values:
                return JsonResponse({'error': tr('Выберите статус.')}, status=400)
            if quick_lead.status != new_status:
                quick_lead.status = new_status
                quick_lead.save(update_fields=['status', 'updated_at'])
            return JsonResponse({'id': quick_lead.id})
        # The add form has one select: visit, "we called" or "the lead called".
        if contact_type in ('call_outgoing', 'call_incoming'):
            contact_type, call_direction = 'call', contact_type.split('_', 1)[1]
        if contact_type != 'call':
            contact_type, call_direction = 'visit', ''
        elif call_direction not in LeadContact.CallDirection.values:
            message = tr('Выберите, кто звонил: мы или сам клиент.')
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'error': message}, status=400)
            messages.error(request, message)
            return redirect(get_return_url())
        employee_id = request.POST.get('employee') or manager_id or None
        manager_rating = parse_manager_rating(request.POST.get('manager_rating'))
        next_action_date = parse_date(request.POST.get('next_action_date', ''))
        if quick_lead or (name and phone):
            if quick_lead:
                lead, created = quick_lead, False
            else:
                lead, created = LeadEntry.objects.get_or_create(
                    phone=phone,
                    defaults={'name': name},
                )
            if name and lead.name != name:
                lead.name = name
            if comment:
                lead.comment = comment
            if lead.next_action_date != next_action_date:
                lead.next_action_notified_date = None
            lead.next_action_date = next_action_date
            if contact_type == 'call':
                lead.call_count = (lead.call_count or 0) + 1
                lead.last_call_at = date.today()
            else:
                lead.visit_count = (lead.visit_count or 0) + 1
                lead.visit_date = date.today()
            # The latest manager leads the client; the earlier ones stay in the contact history.
            manager_changed = bool(employee_id) and str(employee_id) != str(lead.employee_id or '')
            if employee_id:
                lead.employee_id = employee_id
            if is_quick and new_status in LeadEntry.Status.values:
                lead.status = new_status
            # The quick window has no rating: keep it, unless it belongs to another manager.
            if is_quick:
                if manager_changed:
                    lead.manager_rating = None
            elif can_rate_manager:
                lead.manager_rating = manager_rating
            lead.save()
            if can_rate_manager and manager_rating and employee_id:
                ManagerRating.objects.create(lead=lead, employee_id=employee_id, score=manager_rating)
            # A new call or visit after the wanted car arrived: the client was reached.
            resolve_called(lead)
            contact = LeadContact.objects.create(
                lead=lead,
                contact_type=LeadContact.ContactType.CALL if contact_type == 'call' else LeadContact.ContactType.VISIT,
                call_direction=call_direction,
                contacted_on=lead.last_call_at if contact_type == 'call' else lead.visit_date,
                employee_id=employee_id,
                comment=comment,
                manager_rating=manager_rating if can_rate_manager else None,
                next_action_date=next_action_date,
                created_by=request.user if request.user.is_authenticated else None,
            )
            car_interests = []
            for vehicle_id, body_colors, interior_colors, notify in parse_car_choices(request.POST):
                interest = record_car_interest(
                    lead,
                    vehicle_id,
                    notify=notify,
                    comment=comment,
                    contact=contact,
                    employee_id=employee_id,
                    user=request.user,
                    body_colors=body_colors,
                    interior_colors=interior_colors,
                )
                if interest and interest not in car_interests:
                    car_interests.append(interest)
            notify_lead_saved(lead, contact_type, created=created, car_interest=car_interests, call_direction=call_direction)
            if is_quick and request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'id': lead.id})
        return redirect(get_return_url())
    # Keep "car is in stock" labels right even if the bot is down.
    sync_car_interests()
    leads_qs = LeadEntry.objects.select_related('employee').prefetch_related(
        Prefetch('car_interests', queryset=LeadCarInterest.objects.select_related('vehicle', 'available_vehicle')),
        Prefetch(
            'contacts',
            queryset=LeadContact.objects.filter(employee__isnull=False).select_related('employee'),
            to_attr='served_contacts',
        ),
    )
    if selected_manager:
        # A manager's own page shows every lead they served, also when a colleague served it later.
        leads_qs = leads_qs.filter(
            Q(employee=selected_manager)
            | Q(pk__in=LeadContact.objects.filter(employee=selected_manager).values('lead_id'))
        )
    search_query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', 'active')
    period_filter = request.GET.get('period', 'all')
    if period_filter not in LEAD_PERIOD_FILTERS:
        period_filter = 'all'
    if search_query:
        leads_qs = leads_qs.filter(
            Q(name__icontains=search_query)
            | Q(phone__icontains=search_query)
            | phone_q('phone', search_query)
            | Q(comment__icontains=search_query)
        )
    # A search looks through every lead, closed ones too, unless a status is picked.
    if status_filter == 'active' and not search_query:
        leads_qs = leads_qs.exclude(status=LeadEntry.Status.CLOSED)
    elif status_filter in LeadEntry.Status.values:
        leads_qs = leads_qs.filter(status=status_filter)

    today = timezone.localdate()
    leads_qs = annotate_lead_priority(leads_qs, today)
    period_conditions = lead_period_conditions(today)
    car_period_keys = ('car_ready', 'car_called', 'car_waiting', 'online_new')
    period_counts = leads_qs.aggregate(
        all=Count('id'),
        **{
            key: Count('id', filter=condition)
            for key, condition in period_conditions.items()
            if key not in car_period_keys
        },
    )
    # Exists() annotations inside one combined aggregate get mixed up, so count them apart.
    for key in car_period_keys:
        period_counts[key] = leads_qs.filter(period_conditions[key]).count()
    if period_filter != 'all':
        leads_qs = leads_qs.filter(lead_period_conditions(today)[period_filter])

    sort = request.GET.get('sort', 'smart')
    if sort not in LEAD_SORTS and sort not in ('status', '-status'):
        sort = 'smart'
    if sort == 'new':
        leads_qs = leads_qs.order_by('-created_at', '-id')
    elif sort == 'old':
        leads_qs = leads_qs.order_by('created_at', 'id')
    elif sort == 'contact':
        # Latest day first; inside a day the client called or met most recently goes on top.
        latest_contact = LeadContact.objects.filter(
            lead=OuterRef('pk'),
            contact_type__in=[LeadContact.ContactType.CALL, LeadContact.ContactType.VISIT],
        ).order_by('-contacted_on', '-created_at').values('created_at')[:1]
        leads_qs = leads_qs.annotate(latest_contact_at=Subquery(latest_contact)).order_by(
            F('last_interaction_at').desc(nulls_last=True),
            F('latest_contact_at').desc(nulls_last=True),
            '-updated_at',
        )
    elif sort == 'status':
        leads_qs = leads_qs.order_by('status', '-last_interaction_at', '-created_at')
    elif sort == '-status':
        leads_qs = leads_qs.order_by('-status', '-last_interaction_at', '-created_at')
    else:
        leads_qs = leads_qs.order_by(
            F('car_call_due').desc(),
            F('online_new').desc(),
            'priority',
            F('date_key_desc').desc(nulls_last=True),
            F('date_key_asc').asc(nulls_last=True),
            '-last_interaction_at',
            '-created_at',
        )

    paginator = Paginator(leads_qs, 50)
    page_obj = paginator.get_page(request.GET.get('page'))
    previous_day = None
    header_shown = False
    # The latest call of today per lead on this page, so nobody calls the client twice.
    today_calls = {}
    for call in (
        LeadContact.objects.filter(
            lead_id__in=[lead.id for lead in page_obj],
            contact_type=LeadContact.ContactType.CALL,
            contacted_on=today,
        )
        .select_related('employee', 'created_by')
        .order_by('created_at', 'id')
    ):
        today_calls[call.lead_id] = call
    for lead in page_obj:
        lead.called_today = describe_today_call(today_calls.get(lead.id), lead, today)
        if sort in ('new', 'old'):
            # Day headers: "Сегодня", "Вчера", "5 декабря" between the rows.
            added_on = timezone.localtime(lead.created_at).date()
            if added_on != previous_day:
                lead.day_header = lead_day_label(added_on, today)
                previous_day = added_on
        elif sort == 'contact':
            # The same headers by the day of the last call or visit.
            contact_day = lead.last_interaction_at if lead.last_interaction_at.year > 1900 else None
            if contact_day != previous_day or not header_shown:
                header_shown = True
                lead.day_header = lead_day_label(contact_day, today) if contact_day else tr('Ещё не звонили и не приходили')
                previous_day = contact_day
        lead.due = describe_lead_due(lead.next_action_date, today)
        lead.history = describe_lead_history(lead, today)
        lead.cars = describe_lead_cars(lead)
        lead.managers = describe_lead_managers(lead)
        lead.tel_href = phone_tel_href(lead.phone)
        lead.source_label = source_label(lead.source)

    template_name = 'crm/_leads_results.html' if request.headers.get('x-requested-with') == 'XMLHttpRequest' else 'crm/leads.html'
    return render(
        request,
        template_name,
        {
            'leads': page_obj,
            'page_obj': page_obj,
            'employees': employees_qs,
            'sort': sort,
            'sort_options': LEAD_SORTS.items(),
            'search_query': search_query,
            'status_filter': status_filter,
            'period_filter': period_filter,
            'period_options': [
                (key, label, period_counts.get(key, 0)) for key, label in LEAD_PERIOD_FILTERS.items()
            ],
            'selected_manager': selected_manager,
            'can_rate_manager': can_rate_manager,
            'vehicle_options': vehicle_picker_options() if template_name == 'crm/leads.html' else [],
            'body_color_options': BODY_COLORS,
            'interior_color_options': INTERIOR_COLORS,
            'color_labels': {'body': BODY_LABELS, 'interior': INTERIOR_LABELS},
        },
    )


def _create_vehicle_from_form(request, options_qs):
    def serialize_engine_types(values):
        cleaned = []
        for value in values:
            value = (value or '').strip()
            if value and value not in cleaned:
                cleaned.append(value)
        return ','.join(cleaned)

    def to_decimal(value):
        if value in (None, ''):
            return None
        try:
            return Decimal(value)
        except InvalidOperation:
            return None

    def to_int(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    purchase_currency = Vehicle.Currency.UZS
    name = request.POST.get('name', '').strip()
    model = request.POST.get('model', '').strip()
    make = request.POST.get('make', '').strip() or model or name
    vin = request.POST.get('vin', '').strip() or None
    engine_number = request.POST.get('engine_number', '').strip()
    unit_color = request.POST.get('color', '').strip()
    unit_year = to_int(request.POST.get('year'))
    unit_mileage = to_int(request.POST.get('mileage'))
    vehicle = Vehicle.objects.create(
        vin=vin,
        name=name,
        make=make,
        model=model,
        year=unit_year,
        color=unit_color,
        body_type=request.POST.get('body_type', '').strip(),
        purchase_price=to_decimal(request.POST.get('purchase_price')) or Decimal('0'),
        purchase_currency=purchase_currency,
        sale_price=to_decimal(request.POST.get('sale_price')),
        sale_currency=Vehicle.Currency.UZS,
        stock_count=to_int(request.POST.get('stock_count')) or 1,
        seat_count=to_int(request.POST.get('seat_count')),
        engine_type=serialize_engine_types(request.POST.getlist('engine_type')),
        engine_volume=to_int(request.POST.get('engine_volume')),
        horsepower=to_int(request.POST.get('horsepower')),
        transmission=request.POST.get('transmission', ''),
        fuel_consumption=to_decimal(request.POST.get('fuel_consumption')),
        range_km=_normalize_range_km(request.POST.get('range_km')),
        condition=request.POST.get('condition') or Vehicle.Condition.NEW,
        mileage=unit_mileage,
        country=request.POST.get('country', '').strip(),
        model_year=to_int(request.POST.get('model_year')),
        engine_number=engine_number,
        gross_weight=to_int(request.POST.get('gross_weight')),
        description=request.POST.get('description', '').strip(),
        description_uz=request.POST.get('description_uz', '').strip(),
        description_en=request.POST.get('description_en', '').strip(),
        body_colors=clean_keys(request.POST.getlist('body_colors'), BODY_LABELS),
        interior_colors=clean_keys(request.POST.getlist('interior_colors'), INTERIOR_LABELS),
        status=Vehicle.status_for_colors(
            request.POST.get('status') or Vehicle.VehicleStatus.FOR_SALE,
            complete=bool(request.POST.getlist('body_colors') and request.POST.getlist('interior_colors')),
            was_complete=True,
        ),
        acquisition_type=request.POST.get('acquisition_type') or Vehicle.AcquisitionType.PURCHASE,
        counterparty_name=request.POST.get('counterparty_name', '').strip(),
    )
    if vin or engine_number or unit_color or unit_year or unit_mileage:
        try:
            VehicleUnit.objects.create(
                vehicle=vehicle,
                vin=vin,
                engine_number=engine_number,
                color=unit_color,
                year=unit_year,
                mileage=unit_mileage,
                status=VehicleUnit.UnitStatus.AVAILABLE,
            )
        except IntegrityError:
            pass
        _sync_vehicle_stock(vehicle)

    for photo in request.FILES.getlist('photos'):
        vehicle.media.create(
            media_type=VehicleMedia.MediaType.PHOTO,
            file=photo,
        )
    if vehicle.acquisition_type == Vehicle.AcquisitionType.PURCHASE:
        cash_account = CashAccount.get_current()
        total_cost = (vehicle.purchase_price or Decimal('0')) * Decimal(vehicle.stock_count or 0)
        if vehicle.purchase_currency == Vehicle.Currency.USD:
            cash_account.usd_balance -= total_cost
            cash_account.save(update_fields=['usd_balance', 'updated_at'])
        else:
            cash_account.uzs_balance -= total_cost
            cash_account.save(update_fields=['uzs_balance', 'updated_at'])
        VehicleExpense.objects.create(
            vehicle=vehicle,
            category=VehicleExpense.ExpenseCategory.PURCHASE,
            amount=total_cost,
            occurred_at=timezone.now().date(),
            notes='Автоматический расход при закупе автомобиля',
        )
    return vehicle


def _sync_vehicle_stock(vehicle):
    available_units = vehicle.units.filter(status=VehicleUnit.UnitStatus.AVAILABLE).count()
    if vehicle.units.exists():
        vehicle.stock_count = available_units
        if vehicle.stock_count == 0:
            vehicle.status = Vehicle.VehicleStatus.SOLD
        elif vehicle.status != Vehicle.VehicleStatus.RESERVED:
            vehicle.status = vehicle.available_status()
        vehicle.save(update_fields=['stock_count', 'status'])


def _update_vehicle_from_form(request, vehicle, options_qs):
    def serialize_engine_types(values):
        cleaned = []
        for value in values:
            value = (value or '').strip()
            if value and value not in cleaned:
                cleaned.append(value)
        return ','.join(cleaned)

    def to_decimal(value):
        if value in (None, ''):
            return None
        try:
            return Decimal(value)
        except InvalidOperation:
            return None

    def to_int(value):
        if value in (None, ''):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def has_field(name):
        return name in request.POST

    update_fields = []
    was_complete = vehicle.colors_complete
    if has_field('colors_present'):
        # Unchecked boxes are not sent, so a marker tells "all cleared" from "not on this form".
        vehicle.body_colors = clean_keys(request.POST.getlist('body_colors'), BODY_LABELS)
        vehicle.interior_colors = clean_keys(request.POST.getlist('interior_colors'), INTERIOR_LABELS)
        update_fields += ['body_colors', 'interior_colors']
    if has_field('vin'):
        vehicle.vin = request.POST.get('vin', '').strip() or None
        update_fields.append('vin')
    if has_field('name'):
        name = request.POST.get('name', '').strip()
        if name:
            vehicle.name = name
            update_fields.append('name')
    if has_field('make'):
        make = request.POST.get('make', '').strip()
        if make:
            vehicle.make = make
            update_fields.append('make')
    if has_field('model'):
        model = request.POST.get('model', '').strip()
        if model:
            vehicle.model = model
            update_fields.append('model')
    if has_field('year'):
        vehicle.year = to_int(request.POST.get('year'))
        update_fields.append('year')
    if has_field('mileage'):
        vehicle.mileage = to_int(request.POST.get('mileage'))
        update_fields.append('mileage')
    if has_field('color'):
        vehicle.color = request.POST.get('color', '').strip()
        update_fields.append('color')
    if has_field('body_type'):
        vehicle.body_type = request.POST.get('body_type', '').strip()
        update_fields.append('body_type')
    if has_field('purchase_price'):
        purchase_price_value = request.POST.get('purchase_price')
        vehicle.purchase_price = to_decimal(purchase_price_value) or Decimal('0')
        update_fields.append('purchase_price')
        vehicle.purchase_currency = Vehicle.Currency.UZS
        update_fields.append('purchase_currency')
    if has_field('sale_price'):
        sale_price_value = request.POST.get('sale_price')
        if sale_price_value not in (None, ''):
            vehicle.sale_price = to_decimal(sale_price_value)
            update_fields.append('sale_price')
        vehicle.sale_currency = Vehicle.Currency.UZS
        update_fields.append('sale_currency')
    if has_field('stock_count'):
        vehicle.stock_count = to_int(request.POST.get('stock_count')) or 1
        update_fields.append('stock_count')
    if has_field('seat_count'):
        vehicle.seat_count = to_int(request.POST.get('seat_count'))
        update_fields.append('seat_count')
    if has_field('engine_type'):
        vehicle.engine_type = serialize_engine_types(request.POST.getlist('engine_type'))
        update_fields.append('engine_type')
    if has_field('engine_volume'):
        vehicle.engine_volume = to_int(request.POST.get('engine_volume'))
        update_fields.append('engine_volume')
    if has_field('horsepower'):
        vehicle.horsepower = to_int(request.POST.get('horsepower'))
        update_fields.append('horsepower')
    if has_field('transmission'):
        vehicle.transmission = request.POST.get('transmission', '')
        update_fields.append('transmission')
    if has_field('fuel_consumption'):
        vehicle.fuel_consumption = to_decimal(request.POST.get('fuel_consumption'))
        update_fields.append('fuel_consumption')
    if has_field('range_km'):
        vehicle.range_km = _normalize_range_km(request.POST.get('range_km'))
        update_fields.append('range_km')
    if has_field('condition'):
        vehicle.condition = request.POST.get('condition') or Vehicle.Condition.NEW
        update_fields.append('condition')
    if has_field('country'):
        vehicle.country = request.POST.get('country', '').strip()
        update_fields.append('country')
    if has_field('model_year'):
        vehicle.model_year = to_int(request.POST.get('model_year'))
        update_fields.append('model_year')
    if has_field('engine_number'):
        vehicle.engine_number = request.POST.get('engine_number', '').strip()
        update_fields.append('engine_number')
    if has_field('gross_weight'):
        vehicle.gross_weight = to_int(request.POST.get('gross_weight'))
        update_fields.append('gross_weight')
    if has_field('description'):
        vehicle.description = request.POST.get('description', '').strip()
        update_fields.append('description')
    for field in ('description_uz', 'description_en'):
        if has_field(field):
            setattr(vehicle, field, request.POST.get(field, '').strip())
            update_fields.append(field)
    if has_field('status'):
        vehicle.status = request.POST.get('status') or Vehicle.VehicleStatus.FOR_SALE
        update_fields.append('status')
    if has_field('acquisition_type'):
        vehicle.acquisition_type = request.POST.get('acquisition_type') or Vehicle.AcquisitionType.PURCHASE
        update_fields.append('acquisition_type')
    if has_field('counterparty_name'):
        vehicle.counterparty_name = request.POST.get('counterparty_name', '').strip()
        update_fields.append('counterparty_name')
    if has_field('arrived_at'):
        vehicle.arrived_at = parse_date(request.POST.get('arrived_at') or '')
        update_fields.append('arrived_at')
    if has_field('location'):
        vehicle.location = request.POST.get('location', '').strip()
        update_fields.append('location')
    if has_field('notes'):
        vehicle.notes = request.POST.get('notes', '').strip()
        update_fields.append('notes')
    if has_field('colors_present'):
        new_status = Vehicle.status_for_colors(vehicle.status, vehicle.colors_complete, was_complete)
        if new_status != vehicle.status:
            vehicle.status = new_status
            if 'status' not in update_fields:
                update_fields.append('status')

    if update_fields:
        vehicle.save(update_fields=update_fields)
    delete_photo_ids = request.POST.getlist('delete_photos')
    if delete_photo_ids:
        VehicleMedia.objects.filter(vehicle=vehicle, id__in=delete_photo_ids).delete()

    for photo in request.FILES.getlist('photos'):
        vehicle.media.create(
            media_type=VehicleMedia.MediaType.PHOTO,
            file=photo,
        )

    return vehicle


@login_required
def autosalon(request):
    def parse_datetime_value(value, default_value=None):
        if not value:
            return default_value
        parsed = parse_datetime(value)
        if not parsed:
            return default_value
        if timezone.is_naive(parsed):
            return timezone.make_aware(parsed, timezone.get_current_timezone())
        return parsed

    def parse_bool(value, default=False):
        if value is None:
            return default
        return str(value).lower() in {'1', 'true', 'on', 'yes'}

    default_options = [
        'Кондиционер',
        'Климат-контроль',
        'Кожаный салон',
        'Подогрев сидений',
        'Камера заднего вида',
        'Парктроник',
    ]
    for option_name in default_options:
        VehicleOption.objects.get_or_create(name=option_name)
    options_qs = VehicleOption.objects.order_by('name')

    can_access_attorney = can_open(request.user, 'attorney')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'save_attorney':
            if not can_access_attorney:
                return HttpResponseForbidden(tr('У вас нет доступа к вкладке «Доверенность».'))
            attorney_id = request.POST.get('attorney_id')
            attorney_data = {
                'trustor_name': request.POST.get('attorney_trustor_name', '').strip(),
                'company_full_text': request.POST.get('attorney_company_full_text', '').strip(),
                'vehicle_name': request.POST.get('attorney_vehicle_name', '').strip(),
                'make': request.POST.get('attorney_make', '').strip(),
                'model_year': request.POST.get('attorney_model_year', '').strip(),
                'dvs': request.POST.get('attorney_dvs', '').strip(),
                'new_status': request.POST.get('attorney_new_status', '').strip(),
                'body_number': request.POST.get('attorney_body_number', '').strip(),
                'engine_number': request.POST.get('attorney_engine_number', '').strip(),
                'engine_type': request.POST.get('attorney_engine_type', '').strip(),
                'color': request.POST.get('attorney_color', '').strip(),
                'skd': request.POST.get('attorney_skd', '').strip(),
                'engine_volume': request.POST.get('attorney_engine_volume', '').strip(),
                'euro': request.POST.get('attorney_euro', '').strip(),
                'year': request.POST.get('attorney_year', '').strip(),
                'authorized_name_1': request.POST.get('attorney_authorized_name_1', '').strip(),
                'passport_1': request.POST.get('attorney_passport_1', '').strip(),
                'passport_issued_date_1': parse_date(request.POST.get('attorney_passport_issued_date_1') or ''),
                'passport_issued_by_1': request.POST.get('attorney_passport_issued_1', '').strip(),
                'authorized_name_2': request.POST.get('attorney_authorized_name_2', '').strip(),
                'passport_2': request.POST.get('attorney_passport_2', '').strip(),
                'passport_issued_date_2': parse_date(request.POST.get('attorney_passport_issued_date_2') or ''),
                'passport_issued_by_2': request.POST.get('attorney_passport_issued_2', '').strip(),
                'authorized_name_3': request.POST.get('attorney_authorized_name_3', '').strip(),
                'passport_3': request.POST.get('attorney_passport_3', '').strip(),
                'passport_issued_date_3': parse_date(request.POST.get('attorney_passport_issued_date_3') or ''),
                'passport_issued_by_3': request.POST.get('attorney_passport_issued_3', '').strip(),
                'start_date': parse_date(request.POST.get('attorney_start_date') or ''),
                'expiry_date': parse_date(request.POST.get('attorney_expiry') or ''),
                'logo_text': request.POST.get('attorney_logo_text', '').strip(),
                'logo_text_bold': parse_bool(request.POST.get('attorney_logo_text_bold')),
                'logo_text_italic': parse_bool(request.POST.get('attorney_logo_text_italic')),
                'logo_text_underline': parse_bool(request.POST.get('attorney_logo_text_underline')),
                'logo_width': request.POST.get('attorney_logo_width', '').strip(),
                'logo_font_size': request.POST.get('attorney_logo_font_size', '').strip(),
                'logo_align': request.POST.get('attorney_logo_align', '').strip(),
                'logo_margin_top': request.POST.get('attorney_logo_margin_top', '').strip(),
                'logo_margin_bottom': request.POST.get('attorney_logo_margin_bottom', '').strip(),
                'logo_show_image': parse_bool(request.POST.get('attorney_logo_show_image')),
                'logo_image_data': request.POST.get('attorney_logo_image_data', '').strip(),
                'address_text': request.POST.get('attorney_address_text', '').strip(),
                'header_city': request.POST.get('attorney_header_city', '').strip(),
                'address_font_size': request.POST.get('attorney_address_font_size', '').strip(),
                'address_bold': parse_bool(request.POST.get('attorney_address_bold')),
                'address_italic': parse_bool(request.POST.get('attorney_address_italic')),
                'address_underline': parse_bool(request.POST.get('attorney_address_underline')),
                'doc_text': request.POST.get('attorney_doc_text', '').strip(),
                'doc_show_image': parse_bool(request.POST.get('attorney_doc_show_image')),
                'doc_image_width': request.POST.get('attorney_doc_image_width', '').strip(),
                'doc_font_size': request.POST.get('attorney_doc_font_size', '').strip(),
                'doc_justify': request.POST.get('attorney_doc_justify', '').strip(),
                'doc_margin_top': request.POST.get('attorney_doc_margin_top', '').strip(),
                'doc_text_align': request.POST.get('attorney_doc_text_align', '').strip(),
                'doc_image_data': request.POST.get('attorney_doc_image_data', '').strip(),
            }
            attorney = PowerOfAttorney.objects.filter(pk=attorney_id).first() if attorney_id else None
            if attorney:
                for field, value in attorney_data.items():
                    setattr(attorney, field, value)
                if request.user.is_authenticated and attorney.created_by_id is None:
                    attorney.created_by = request.user
                attorney.save()
            else:
                attorney = PowerOfAttorney.objects.create(
                    created_by=request.user if request.user.is_authenticated else None,
                    **attorney_data,
                )
            print_flag = '&print=1' if request.POST.get('print_after_save') else ''
            return redirect(f"{reverse('autosalon')}?attorney_id={attorney.pk}{print_flag}#autosalon-attorney")
        if action == 'sell_vehicle':
            vehicle_id = request.POST.get('vehicle_id')
            if vehicle_id:
                vehicle = Vehicle.objects.get(pk=vehicle_id)
                selected_unit = None
                unit_id = request.POST.get('vehicle_unit_id')
                if unit_id:
                    selected_unit = (
                        VehicleUnit.objects.select_related('vehicle')
                        .filter(pk=unit_id, status=VehicleUnit.UnitStatus.AVAILABLE)
                        .first()
                    )
                    if selected_unit:
                        vehicle = selected_unit.vehicle
                active_reservation = Reservation.objects.select_related('customer').filter(
                    vehicle=vehicle,
                    status=Reservation.ReservationStatus.ACTIVE,
                ).first()
                if active_reservation:
                    customer = active_reservation.customer
                else:
                    customer_id = request.POST.get('customer_id')
                    if customer_id:
                        customer = Customer.objects.get(pk=customer_id)
                        customer.full_name = request.POST.get('full_name', customer.full_name).strip() or customer.full_name
                        customer.phone = request.POST.get('phone', customer.phone).strip() or customer.phone
                        customer.inn = request.POST.get('inn', customer.inn).strip()
                        passport_series, passport_number = _get_passport_parts(
                            request,
                            customer.passport_series,
                            customer.passport_number,
                        )
                        customer.passport_series = passport_series
                        customer.passport_number = passport_number
                        customer.pinfl = request.POST.get('pinfl', customer.pinfl).strip()
                        passport_issued_date_value = request.POST.get('passport_issued_date')
                        if passport_issued_date_value:
                            customer.passport_issued_date = parse_date(passport_issued_date_value)
                        customer.passport_issued_by = request.POST.get('passport_issued_by', customer.passport_issued_by).strip()
                        customer.address = request.POST.get('address', customer.address).strip()
                        customer.save(
                            update_fields=[
                                'full_name',
                                'phone',
                                'inn',
                                'passport_series',
                                'passport_number',
                                'pinfl',
                                'passport_issued_date',
                                'passport_issued_by',
                                'address',
                            ],
                        )
                    else:
                        passport_series, passport_number = _get_passport_parts(request)
                        customer = Customer.objects.create(
                            full_name=request.POST.get('full_name', '').strip(),
                            phone=request.POST.get('phone', '').strip(),
                            inn=request.POST.get('inn', '').strip(),
                            passport_series=passport_series,
                            passport_number=passport_number,
                            pinfl=request.POST.get('pinfl', '').strip(),
                            passport_issued_date=parse_date(request.POST.get('passport_issued_date') or ''),
                            passport_issued_by=request.POST.get('passport_issued_by', '').strip(),
                            address=request.POST.get('address', '').strip(),
                        )

                vehicle_update_fields = []
                vehicle_vin = request.POST.get('vehicle_vin', '').strip()
                vehicle_engine_number = request.POST.get('vehicle_engine_number', '').strip()
                vehicle_color = request.POST.get('vehicle_color', '').strip()
                vehicle_year_value = request.POST.get('vehicle_year', '').strip()
                vehicle_mileage_value = request.POST.get('vehicle_mileage', '').strip()
                if not selected_unit and vehicle_vin:
                    selected_unit = (
                        VehicleUnit.objects.filter(
                            vehicle=vehicle,
                            vin=vehicle_vin,
                            status=VehicleUnit.UnitStatus.AVAILABLE,
                        ).first()
                    )
                unit_year = None
                if vehicle_year_value:
                    try:
                        unit_year = int(vehicle_year_value)
                    except (TypeError, ValueError):
                        unit_year = None
                unit_mileage = None
                if vehicle_mileage_value:
                    try:
                        unit_mileage = int(vehicle_mileage_value)
                    except (TypeError, ValueError):
                        unit_mileage = None
                if selected_unit:
                    unit_update_fields = []
                    if vehicle_vin:
                        selected_unit.vin = vehicle_vin
                        unit_update_fields.append('vin')
                    if vehicle_engine_number:
                        selected_unit.engine_number = vehicle_engine_number
                        unit_update_fields.append('engine_number')
                    if vehicle_color:
                        selected_unit.color = vehicle_color
                        unit_update_fields.append('color')
                    if unit_year is not None:
                        selected_unit.year = unit_year
                        unit_update_fields.append('year')
                    if unit_mileage is not None:
                        selected_unit.mileage = unit_mileage
                        unit_update_fields.append('mileage')
                    if unit_update_fields:
                        selected_unit.save(update_fields=unit_update_fields)
                else:
                    if vehicle_vin or vehicle_engine_number or vehicle_color or unit_year or unit_mileage:
                        try:
                            selected_unit = VehicleUnit.objects.create(
                                vehicle=vehicle,
                                vin=vehicle_vin or None,
                                engine_number=vehicle_engine_number,
                                color=vehicle_color,
                                year=unit_year,
                                mileage=unit_mileage,
                                status=VehicleUnit.UnitStatus.SOLD,
                            )
                        except IntegrityError:
                            selected_unit = None
                    if vehicle_color:
                        vehicle.color = vehicle_color
                        vehicle_update_fields.append('color')
                    if unit_year is not None:
                        vehicle.year = unit_year
                        vehicle_update_fields.append('year')
                    if unit_mileage is not None:
                        vehicle.mileage = unit_mileage
                        vehicle_update_fields.append('mileage')
                    if vehicle_update_fields:
                        vehicle.save(update_fields=vehicle_update_fields)

                sale_price = request.POST.get('sale_price')
                try:
                    sale_price_value = Decimal(sale_price) if sale_price not in (None, '') else None
                except InvalidOperation:
                    sale_price_value = None
                if sale_price_value is None:
                    sale_price_value = vehicle.sale_price or vehicle.purchase_price
                certificate_amount = request.POST.get('certificate_amount')
                try:
                    certificate_value = (
                        Decimal(certificate_amount) if certificate_amount not in (None, '') else Decimal('0')
                    )
                except InvalidOperation:
                    certificate_value = Decimal('0')
                if certificate_value < 0:
                    certificate_value = Decimal('0')

                manager = None
                manager_name = request.POST.get('manager_name', '').strip()
                if request.user.is_authenticated:
                    current_user_name = request.user.get_full_name() or request.user.get_username()
                    if not manager_name:
                        manager_name = current_user_name
                    if manager_name == current_user_name:
                        manager = request.user

                deal = Deal.objects.create(
                    customer=customer,
                    vehicle=vehicle,
                    vehicle_unit=selected_unit,
                    manager=manager,
                    sold_by_name=manager_name,
                    sale_price=sale_price_value,
                    certificate_amount=certificate_value,
                    financing_type=request.POST.get('financing_type') or Deal.FinancingType.CASH,
                    status=Deal.DealStatus.COMPLETED,
                    signed_at=timezone.now(),
                    notes=request.POST.get('deal_notes', '').strip(),
                )

                cash_account = CashAccount.get_current()
                bank_account = BankAccount.get_current()
                sale_currency = vehicle.sale_currency or vehicle.purchase_currency or Vehicle.Currency.UZS
                if vehicle.acquisition_type == Vehicle.AcquisitionType.CONSIGNMENT:
                    profit_amount = sale_price_value - (vehicle.purchase_price or Decimal('0'))
                    if sale_currency == Vehicle.Currency.USD:
                        cash_account.usd_balance += profit_amount
                        cash_account.save(update_fields=['usd_balance', 'updated_at'])
                    else:
                        cash_account.uzs_balance += profit_amount
                        cash_account.save(update_fields=['uzs_balance', 'updated_at'])
                else:
                    financing_type = request.POST.get('financing_type') or Deal.FinancingType.CASH
                    down_payment_value = request.POST.get('down_payment_amount')
                    down_payment_type = request.POST.get('down_payment_type') or 'amount'
                    try:
                        down_payment_raw = (
                            Decimal(down_payment_value) if down_payment_value not in (None, '') else Decimal('0')
                        )
                    except InvalidOperation:
                        down_payment_raw = Decimal('0')
                    if down_payment_raw < 0:
                        down_payment_raw = Decimal('0')
                    if down_payment_type == 'percent':
                        if down_payment_raw > 100:
                            down_payment_raw = Decimal('100')
                        down_payment = (sale_price_value * down_payment_raw) / Decimal('100')
                    else:
                        down_payment = down_payment_raw
                    if down_payment < 0:
                        down_payment = Decimal('0')
                    if down_payment > sale_price_value:
                        down_payment = sale_price_value
                    if financing_type == Deal.FinancingType.CREDIT:
                        if sale_currency == Vehicle.Currency.USD:
                            cash_account.usd_balance += down_payment
                            cash_account.save(update_fields=['usd_balance', 'updated_at'])
                        else:
                            cash_account.uzs_balance += down_payment
                            cash_account.save(update_fields=['uzs_balance', 'updated_at'])

                        remaining_amount = sale_price_value - down_payment
                        bank_rate_used = None
                        bank_amount_uzs = Decimal('0')
                        if remaining_amount > 0:
                            if sale_currency == Vehicle.Currency.USD:
                                posted_rate_value = request.POST.get('bank_rate_used')
                                try:
                                    posted_rate = (
                                        Decimal(posted_rate_value)
                                        if posted_rate_value not in (None, '')
                                        else None
                                    )
                                except InvalidOperation:
                                    posted_rate = None
                                if posted_rate and posted_rate > 0:
                                    bank_rate_used = posted_rate
                                    bank_amount_uzs = remaining_amount * posted_rate
                                else:
                                    exchange_rate = CurrencyRate.objects.order_by('-effective_date', '-created_at').first()
                                    if exchange_rate:
                                        bank_rate_used = exchange_rate.rate
                                        bank_amount_uzs = remaining_amount * exchange_rate.rate
                            else:
                                bank_amount_uzs = remaining_amount

                        if bank_amount_uzs > 0:
                            bank_account.uzs_balance += bank_amount_uzs
                            bank_account.save(update_fields=['uzs_balance', 'updated_at'])

                        deal.down_payment_amount = down_payment
                        deal.bank_transfer_amount_uzs = bank_amount_uzs
                        deal.bank_rate_used = bank_rate_used
                        deal.save(update_fields=['down_payment_amount', 'bank_transfer_amount_uzs', 'bank_rate_used'])
                    else:
                        if sale_currency == Vehicle.Currency.USD:
                            cash_account.usd_balance += sale_price_value
                            cash_account.save(update_fields=['usd_balance', 'updated_at'])
                        else:
                            cash_account.uzs_balance += sale_price_value
                            cash_account.save(update_fields=['uzs_balance', 'updated_at'])

                if selected_unit and selected_unit.status == VehicleUnit.UnitStatus.AVAILABLE:
                    selected_unit.status = VehicleUnit.UnitStatus.SOLD
                    selected_unit.save(update_fields=['status'])
                    _sync_vehicle_stock(vehicle)
                else:
                    vehicle.stock_count = max(vehicle.stock_count - 1, 0)
                    if vehicle.stock_count == 0:
                        vehicle.status = Vehicle.VehicleStatus.SOLD
                    elif vehicle.status != Vehicle.VehicleStatus.RESERVED:
                        vehicle.status = vehicle.available_status()
                    vehicle.save(update_fields=['stock_count', 'status'])
                Reservation.objects.filter(
                    vehicle=vehicle,
                    status=Reservation.ReservationStatus.ACTIVE,
                ).update(status=Reservation.ReservationStatus.COMPLETED)

                return redirect(f"{reverse('autosalon')}?receipt={deal.pk}")
        if action == 'reserve_vehicle':
            vehicle_id = request.POST.get('vehicle_id')
            if vehicle_id:
                vehicle = Vehicle.objects.get(pk=vehicle_id)
                customer_id = request.POST.get('customer_id')
                if customer_id:
                    customer = Customer.objects.get(pk=customer_id)
                    customer.full_name = request.POST.get('full_name', customer.full_name).strip() or customer.full_name
                    customer.phone = request.POST.get('phone', customer.phone).strip() or customer.phone
                    passport_series, passport_number = _get_passport_parts(
                        request,
                        customer.passport_series,
                        customer.passport_number,
                    )
                    customer.passport_series = passport_series
                    customer.passport_number = passport_number
                    passport_issued_date_value = request.POST.get('passport_issued_date')
                    if passport_issued_date_value:
                        customer.passport_issued_date = parse_date(passport_issued_date_value)
                    customer.passport_issued_by = request.POST.get('passport_issued_by', customer.passport_issued_by).strip()
                    customer.address = request.POST.get('address', customer.address).strip()
                    customer.save(
                        update_fields=[
                            'full_name',
                            'phone',
                            'passport_series',
                            'passport_number',
                            'passport_issued_date',
                            'passport_issued_by',
                            'address',
                        ],
                    )
                else:
                    passport_series, passport_number = _get_passport_parts(request)
                    customer = Customer.objects.create(
                        full_name=request.POST.get('full_name', '').strip(),
                        phone=request.POST.get('phone', '').strip(),
                        passport_series=passport_series,
                        passport_number=passport_number,
                        passport_issued_date=parse_date(request.POST.get('passport_issued_date') or ''),
                        passport_issued_by=request.POST.get('passport_issued_by', '').strip(),
                        address=request.POST.get('address', '').strip(),
                    )

                now = timezone.now()
                start_at = parse_datetime_value(request.POST.get('start_at'), now)
                end_at = parse_datetime_value(request.POST.get('end_at'), start_at + timedelta(days=3))
                if end_at and start_at and end_at < start_at:
                    end_at = start_at + timedelta(days=3)

                deposit_amount = request.POST.get('deposit_amount')
                try:
                    deposit_value = Decimal(deposit_amount) if deposit_amount not in (None, '') else None
                except InvalidOperation:
                    deposit_value = None

                reserved_by = None
                reserved_by_name = request.POST.get('reserved_by_name', '').strip()
                if request.user.is_authenticated:
                    current_user_name = request.user.get_full_name() or request.user.get_username()
                    if not reserved_by_name:
                        reserved_by_name = current_user_name
                    if reserved_by_name == current_user_name:
                        reserved_by = request.user

                Reservation.objects.create(
                    vehicle=vehicle,
                    customer=customer,
                    reserved_by=reserved_by,
                    reserved_by_name=reserved_by_name,
                    start_at=start_at,
                    end_at=end_at,
                    deposit_amount=deposit_value,
                    deposit_terms=request.POST.get('deposit_terms', '').strip(),
                    status=Reservation.ReservationStatus.ACTIVE,
                )

                vehicle.status = Vehicle.VehicleStatus.RESERVED
                vehicle.save(update_fields=['status'])
            return redirect('autosalon')
        if action == 'cancel_reservation':
            reservation_id = request.POST.get('reservation_id')
            if reservation_id:
                reservation = Reservation.objects.select_related('vehicle').filter(
                    pk=reservation_id,
                    status=Reservation.ReservationStatus.ACTIVE,
                ).first()
                if reservation:
                    reservation.status = Reservation.ReservationStatus.CANCELED
                    reservation.save(update_fields=['status', 'updated_at'])
                    has_active = Reservation.objects.filter(
                        vehicle=reservation.vehicle,
                        status=Reservation.ReservationStatus.ACTIVE,
                    ).exists()
                    if not has_active:
                        reservation.vehicle.status = reservation.vehicle.available_status()
                        reservation.vehicle.save(update_fields=['status'])
            return redirect('autosalon')

    active_reservations = Reservation.objects.select_related('customer', 'reserved_by').filter(
        status=Reservation.ReservationStatus.ACTIVE,
    )
    available_units = VehicleUnit.objects.filter(status=VehicleUnit.UnitStatus.AVAILABLE)
    vehicles_qs = (
        Vehicle.objects.prefetch_related(
            'options',
            'media',
            Prefetch('reservations', queryset=active_reservations, to_attr='active_reservations'),
            Prefetch('units', queryset=available_units, to_attr='available_units'),
        )
        .distinct()
        .order_by(F('sale_price').desc(nulls_last=True), '-created_at')
    )
    vehicles = list(vehicles_qs)
    model_units_map = defaultdict(list)
    model_units_seen = defaultdict(set)
    showroom_units = []
    showroom_units_seen = set()
    for vehicle in vehicles:
        model_key = (vehicle.model or '').strip().lower() or f'__vehicle_{vehicle.id}'
        active_reservation = next(iter(getattr(vehicle, 'active_reservations', [])), None)
        reservation_customer_id = active_reservation.customer.id if active_reservation else None
        reservation_customer_name = active_reservation.customer.full_name if active_reservation else ''
        reservation_customer_phone = active_reservation.customer.phone if active_reservation else ''
        available_list = getattr(vehicle, 'available_units', [])
        if available_list:
            for unit in available_list:
                unique_key = f'unit-{unit.id}'
                if unique_key in model_units_seen[model_key]:
                    continue
                model_units_seen[model_key].add(unique_key)
                unit_payload = {
                    'id': unit.id,
                    'vin': unit.vin or '',
                    'engine_number': unit.engine_number or '',
                    'color': unit.color or '',
                    'year': unit.year,
                    'mileage': unit.mileage,
                    'vehicle_id': vehicle.id,
                    'vehicle_name': vehicle.name,
                    'vehicle_model': vehicle.model or '',
                    'reservation_customer_id': reservation_customer_id,
                    'reservation_customer_name': reservation_customer_name,
                    'reservation_customer_phone': reservation_customer_phone,
                    'sale_price': str(vehicle.sale_price or vehicle.purchase_price or ''),
                    'sale_currency': vehicle.sale_currency or vehicle.purchase_currency,
                }
                model_units_map[model_key].append(unit_payload)
                if unique_key not in showroom_units_seen:
                    showroom_units_seen.add(unique_key)
                    showroom_units.append(unit_payload)
        else:
            if vehicle.vin or vehicle.engine_number or vehicle.color or vehicle.year or vehicle.mileage:
                unique_key = f'vehicle-{vehicle.id}'
                if unique_key not in model_units_seen[model_key]:
                    model_units_seen[model_key].add(unique_key)
                    vehicle_payload = {
                        'id': None,
                        'vin': vehicle.vin or '',
                        'engine_number': vehicle.engine_number or '',
                        'color': vehicle.color or '',
                        'year': vehicle.year,
                        'mileage': vehicle.mileage,
                        'vehicle_id': vehicle.id,
                        'vehicle_name': vehicle.name,
                        'vehicle_model': vehicle.model or '',
                        'reservation_customer_id': reservation_customer_id,
                        'reservation_customer_name': reservation_customer_name,
                        'reservation_customer_phone': reservation_customer_phone,
                        'sale_price': str(vehicle.sale_price or vehicle.purchase_price or ''),
                        'sale_currency': vehicle.sale_currency or vehicle.purchase_currency,
                    }
                    model_units_map[model_key].append(vehicle_payload)
                    if unique_key not in showroom_units_seen:
                        showroom_units_seen.add(unique_key)
                        showroom_units.append(vehicle_payload)
    showroom_models = sorted({model for model in vehicles_qs.values_list('model', flat=True) if model})
    customers_qs = Customer.objects.order_by('full_name')
    receipt_deal = None
    receipt_id = request.GET.get('receipt')
    if receipt_id:
        receipt_deal = (
            Deal.objects.select_related('customer', 'vehicle', 'manager')
            .filter(pk=receipt_id)
            .first()
        )
    sold_deals = (
        Deal.objects.select_related('customer', 'vehicle', 'manager')
        .filter(status=Deal.DealStatus.COMPLETED)
        .order_by('-signed_at', '-created_at')
    )
    power_of_attorneys = PowerOfAttorney.objects.order_by('-updated_at') if can_access_attorney else []
    attorney_data = []
    if can_access_attorney:
        for record in power_of_attorneys:
            attorney_data.append(
                {
                    'id': record.pk,
                    'trustor_name': record.trustor_name,
                    'company_full_text': record.company_full_text,
                    'vehicle_name': record.vehicle_name,
                    'make': record.make,
                    'model_year': record.model_year,
                    'dvs': record.dvs,
                    'new_status': record.new_status,
                    'body_number': record.body_number,
                    'engine_number': record.engine_number,
                    'engine_type': record.engine_type,
                    'color': record.color,
                    'skd': record.skd,
                    'engine_volume': record.engine_volume,
                    'euro': record.euro,
                    'year': record.year,
                    'authorized_name_1': record.authorized_name_1,
                    'passport_1': record.passport_1,
                    'passport_issued_date_1': record.passport_issued_date_1.isoformat()
                    if record.passport_issued_date_1
                    else '',
                    'passport_issued_by_1': record.passport_issued_by_1,
                    'authorized_name_2': record.authorized_name_2,
                    'passport_2': record.passport_2,
                    'passport_issued_date_2': record.passport_issued_date_2.isoformat()
                    if record.passport_issued_date_2
                    else '',
                    'passport_issued_by_2': record.passport_issued_by_2,
                    'authorized_name_3': record.authorized_name_3,
                    'passport_3': record.passport_3,
                    'passport_issued_date_3': record.passport_issued_date_3.isoformat()
                    if record.passport_issued_date_3
                    else '',
                    'passport_issued_by_3': record.passport_issued_by_3,
                    'start_date': record.start_date.isoformat() if record.start_date else '',
                    'expiry_date': record.expiry_date.isoformat() if record.expiry_date else '',
                    'logo_text': record.logo_text,
                    'logo_text_bold': record.logo_text_bold,
                    'logo_text_italic': record.logo_text_italic,
                    'logo_text_underline': record.logo_text_underline,
                    'logo_width': record.logo_width,
                    'logo_font_size': record.logo_font_size,
                    'logo_align': record.logo_align,
                    'logo_margin_top': record.logo_margin_top,
                    'logo_margin_bottom': record.logo_margin_bottom,
                    'logo_show_image': record.logo_show_image,
                    'logo_image_data': record.logo_image_data,
                    'address_text': record.address_text,
                    'header_city': record.header_city,
                    'address_font_size': record.address_font_size,
                    'address_bold': record.address_bold,
                    'address_italic': record.address_italic,
                    'address_underline': record.address_underline,
                    'doc_text': record.doc_text,
                    'doc_show_image': record.doc_show_image,
                    'doc_image_width': record.doc_image_width,
                    'doc_font_size': record.doc_font_size,
                    'doc_justify': record.doc_justify,
                    'doc_margin_top': record.doc_margin_top,
                    'doc_text_align': record.doc_text_align,
                    'doc_image_data': record.doc_image_data,
                },
            )
    for vehicle in vehicles:
        vehicle.primary_photo = next((media for media in vehicle.media.all() if media.media_type == 'photo'), None)
        vehicle.active_reservation = next(iter(getattr(vehicle, 'active_reservations', [])), None)
        available_list = getattr(vehicle, 'available_units', [])
        vehicle.available_units_display = [
            {
                'id': unit.id,
                'vin': unit.vin or '',
                'engine_number': unit.engine_number or '',
                'color': unit.color or '',
                'year': unit.year,
                'mileage': unit.mileage,
            }
            for unit in available_list
        ]
        vehicle.available_units_json = json.dumps(vehicle.available_units_display, ensure_ascii=False)
        vehicle.available_vins = [unit.vin for unit in available_list if unit.vin]
        vehicle.available_units_count = len(available_list)
        model_key = (vehicle.model or '').strip().lower() or f'__vehicle_{vehicle.id}'
        vehicle.model_units_json = json.dumps(model_units_map.get(model_key, []), ensure_ascii=False)
        default_unit = available_list[0] if available_list else None
        vehicle.default_unit_vin = default_unit.vin if default_unit and default_unit.vin else vehicle.vin
        vehicle.default_unit_engine_number = (
            default_unit.engine_number if default_unit and default_unit.engine_number else vehicle.engine_number
        )
        vehicle.default_unit_color = default_unit.color if default_unit and default_unit.color else vehicle.color
        vehicle.default_unit_year = default_unit.year if default_unit and default_unit.year else vehicle.year
        vehicle.default_unit_mileage = default_unit.mileage if default_unit and default_unit.mileage else vehicle.mileage
    selected_attorney_id = request.GET.get('attorney_id')
    return render(
        request,
        'crm/autosalon_showroom.html',
        {
            'vehicles': vehicles,
            'showroom_models': showroom_models,
            'showroom_units': showroom_units,
            'customers': customers_qs,
            'receipt': receipt_deal,
            'sold_deals': sold_deals,
            'power_of_attorneys': power_of_attorneys,
            'attorney_data': attorney_data,
            'selected_attorney_id': selected_attorney_id if can_access_attorney else None,
            'can_access_attorney': can_access_attorney,
        },
    )


@login_required
def inventory(request):
    default_options = [
        'Кондиционер',
        'Климат-контроль',
        'Кожаный салон',
        'Подогрев сидений',
        'Камера заднего вида',
        'Парктроник',
    ]
    for option_name in default_options:
        VehicleOption.objects.get_or_create(name=option_name)
    options_qs = VehicleOption.objects.order_by('name')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create_vehicle':
            _create_vehicle_from_form(request, options_qs)
            return redirect('inventory')
        if action == 'update_vehicle':
            vehicle_id = request.POST.get('vehicle_id')
            if vehicle_id:
                vehicle = Vehicle.objects.filter(pk=vehicle_id).first()
                if vehicle:
                    _update_vehicle_from_form(request, vehicle, options_qs)
            return redirect('inventory')
        if action == 'add_vehicle_unit':
            vehicle_id = request.POST.get('vehicle_id')
            if vehicle_id:
                vehicle = Vehicle.objects.get(pk=vehicle_id)
                vin = request.POST.get('unit_vin', '').strip() or None
                engine_number = request.POST.get('unit_engine_number', '').strip()
                color = request.POST.get('unit_color', '').strip()
                try:
                    year = int(request.POST.get('unit_year')) if request.POST.get('unit_year') else None
                except (TypeError, ValueError):
                    year = None
                try:
                    mileage = int(request.POST.get('unit_mileage')) if request.POST.get('unit_mileage') else None
                except (TypeError, ValueError):
                    mileage = None
                try:
                    VehicleUnit.objects.create(
                        vehicle=vehicle,
                        vin=vin,
                        engine_number=engine_number,
                        color=color,
                        year=year,
                        mileage=mileage,
                        status=VehicleUnit.UnitStatus.AVAILABLE,
                    )
                    _sync_vehicle_stock(vehicle)
                except IntegrityError:
                    pass
            return redirect('inventory')
        if action == 'update_vehicle_unit':
            unit_id = request.POST.get('unit_id')
            if unit_id:
                unit = VehicleUnit.objects.select_related('vehicle').filter(pk=unit_id).first()
                if unit:
                    vin = request.POST.get('unit_vin', '').strip()
                    update_fields = []
                    if vin:
                        unit.vin = vin
                        update_fields.append('vin')
                    elif vin == '':
                        unit.vin = None
                        update_fields.append('vin')
                    unit.engine_number = request.POST.get('unit_engine_number', '').strip()
                    update_fields.append('engine_number')
                    unit.color = request.POST.get('unit_color', '').strip()
                    update_fields.append('color')
                    try:
                        unit.year = int(request.POST.get('unit_year')) if request.POST.get('unit_year') else None
                    except (TypeError, ValueError):
                        unit.year = None
                    update_fields.append('year')
                    try:
                        unit.mileage = int(request.POST.get('unit_mileage')) if request.POST.get('unit_mileage') else None
                    except (TypeError, ValueError):
                        unit.mileage = None
                    update_fields.append('mileage')
                    if update_fields:
                        try:
                            unit.save(update_fields=update_fields)
                        except IntegrityError:
                            pass
            return redirect('inventory')
        if action == 'delete_vehicle_unit':
            unit_id = request.POST.get('unit_id')
            if unit_id:
                unit = VehicleUnit.objects.select_related('vehicle').filter(pk=unit_id).first()
                if unit:
                    vehicle = unit.vehicle
                    unit.delete()
                    _sync_vehicle_stock(vehicle)
            return redirect('inventory')
        if action == 'return_to_autosalon':
            vehicle_id = request.POST.get('vehicle_id')
            if vehicle_id:
                vehicle = Vehicle.objects.get(pk=vehicle_id)
                if vehicle.stock_count == 0:
                    vehicle.stock_count = 1
                vehicle.status = vehicle.available_status()
                vehicle.save(update_fields=['stock_count', 'status'])
            return redirect('inventory')
        if action == 'delete_vehicle':
            vehicle_id = request.POST.get('vehicle_id')
            if vehicle_id:
                Vehicle.objects.filter(pk=vehicle_id).delete()
            return redirect('inventory')

    vehicles_qs = Vehicle.objects.prefetch_related(
        'options',
        'media',
        'deals__customer',
        Prefetch(
            'units',
            queryset=VehicleUnit.objects.filter(status=VehicleUnit.UnitStatus.AVAILABLE),
            to_attr='available_units',
        ),
    ).order_by('-created_at')[:50]
    vehicles = list(vehicles_qs)
    for vehicle in vehicles:
        vehicle.latest_deal = next(iter(vehicle.deals.all()), None)
        available_units = getattr(vehicle, 'available_units', [])
        vehicle.available_units_count = len(available_units)
        vehicle.available_units_preview = ', '.join(
            [unit.vin for unit in available_units if unit.vin]
        )
    active_vehicles = [vehicle for vehicle in vehicles if vehicle.status != Vehicle.VehicleStatus.SOLD]
    sold_vehicles = [vehicle for vehicle in vehicles if vehicle.status == Vehicle.VehicleStatus.SOLD]
    inventory_models = sorted({vehicle.model for vehicle in vehicles if vehicle.model})
    return render(
        request,
        'crm/autosalon.html',
        {
            'vehicles': active_vehicles + sold_vehicles,
            'options': options_qs,
            'vehicles_for_sale': Vehicle.objects.filter(status=Vehicle.VehicleStatus.FOR_SALE).count(),
            'inventory_models': inventory_models,
            'vehicles_for_unit': Vehicle.objects.order_by('name', 'model'),
            'body_color_options': BODY_COLORS,
            'interior_color_options': INTERIOR_COLORS,
        },
    )


@login_required
def deals(request):
    deals_qs = Deal.objects.select_related('customer', 'vehicle', 'manager').order_by('-created_at')[:50]
    return render(request, 'crm/deals.html', {'deals': deals_qs})


@login_required
def cash_dashboard(request):
    cash_account = CashAccount.get_current()
    bank_account = BankAccount.get_current()
    if request.method == 'POST' and request.user.is_superuser:
        action = request.POST.get('action')
        try:
            if action == 'update_bank_account':
                bank_account.uzs_balance = Decimal(request.POST.get('bank_uzs_balance', bank_account.uzs_balance))
                bank_account.usd_balance = Decimal(request.POST.get('bank_usd_balance', bank_account.usd_balance))
                bank_account.updated_by = request.user
                bank_account.save(update_fields=['uzs_balance', 'usd_balance', 'updated_by', 'updated_at'])
                return redirect('/cash/?reset_cash=1')
            if action == 'transfer_bank_cash':
                direction = request.POST.get('transfer_direction')
                currency = request.POST.get('transfer_currency')
                amount = Decimal(request.POST.get('transfer_amount', '0'))
                if amount <= 0:
                    return redirect('/cash/?reset_cash=1')
                if direction == 'bank_to_cash':
                    source_account = bank_account
                    target_account = cash_account
                elif direction == 'cash_to_bank':
                    source_account = cash_account
                    target_account = bank_account
                else:
                    return redirect('/cash/?reset_cash=1')

                if currency == 'usd':
                    if source_account.usd_balance < amount:
                        return redirect('/cash/?reset_cash=1')
                    source_account.usd_balance -= amount
                    target_account.usd_balance += amount
                else:
                    if source_account.uzs_balance < amount:
                        return redirect('/cash/?reset_cash=1')
                    source_account.uzs_balance -= amount
                    target_account.uzs_balance += amount
                source_account.updated_by = request.user
                target_account.updated_by = request.user
                source_account.save(update_fields=['uzs_balance', 'usd_balance', 'updated_by', 'updated_at'])
                target_account.save(update_fields=['uzs_balance', 'usd_balance', 'updated_by', 'updated_at'])
                return redirect('/cash/?reset_cash=1')
            cash_account.uzs_balance = Decimal(request.POST.get('uzs_balance', cash_account.uzs_balance))
            cash_account.usd_balance = Decimal(request.POST.get('usd_balance', cash_account.usd_balance))
        except (InvalidOperation, TypeError):
            return redirect('cash-dashboard')
        cash_account.updated_by = request.user
        cash_account.save(update_fields=['uzs_balance', 'usd_balance', 'updated_by', 'updated_at'])
        return redirect('/cash/?reset_cash=1')
    exchange_rate = CurrencyRate.objects.order_by('-effective_date', '-created_at').first()
    conversions = CashConversion.objects.select_related('shift').order_by('-created_at')[:10]
    recent_deals = (
        Deal.objects.select_related('vehicle', 'customer')
        .filter(status=Deal.DealStatus.COMPLETED)
        .order_by('-signed_at', '-created_at')[:10]
    )
    incomes = []
    for deal in recent_deals:
        vehicle = deal.vehicle
        sale_currency = vehicle.sale_currency or vehicle.purchase_currency or Vehicle.Currency.UZS
        if vehicle.acquisition_type == Vehicle.AcquisitionType.CONSIGNMENT:
            amount = deal.sale_price - (vehicle.purchase_price or Decimal('0'))
            income_type = tr('Комиссия')
        else:
            amount = deal.sale_price
            income_type = tr('Продажа авто')
        incomes.append(
            {
                'deal': deal,
                'vehicle': vehicle,
                'customer': deal.customer,
                'amount': amount,
                'currency': sale_currency,
                'income_type': income_type,
            },
        )
    cash_employees = list(CashEmployee.objects.select_related('created_by').all())
    cash_employees_payload = json.dumps(
        [
            {
                'id': employee.external_id,
                'firstName': employee.first_name,
                'lastName': employee.last_name,
                'position': employee.position,
                'startDate': employee.start_date.isoformat() if employee.start_date else '',
                'phonePrimary': employee.phone_primary,
                'phoneSecondary': employee.phone_secondary,
                'salaryDay': employee.salary_day,
                'salaryAmount': str(employee.salary_amount) if employee.salary_amount is not None else '',
                'status': employee.status,
                'createdBy': (
                    employee.created_by.get_full_name() or employee.created_by.username
                    if employee.created_by
                    else '—'
                ),
            }
            for employee in cash_employees
        ],
        ensure_ascii=False,
    )
    return render(
        request,
        'crm/cash.html',
        {
            'cash_account': cash_account,
            'bank_account': bank_account,
            'exchange_rate': exchange_rate,
            'conversions': conversions,
            'incomes': incomes,
            'cash_employees_json': cash_employees_payload,
        },
    )


@login_required
@require_POST
def cash_employee_save(request):
    try:
        payload = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'invalid_json'}, status=400)

    external_id = str(payload.get('id') or '').strip()
    if not external_id:
        return JsonResponse({'error': 'missing_id'}, status=400)

    start_date_value = payload.get('startDate')
    start_date = None
    if start_date_value:
        try:
            start_date = date.fromisoformat(start_date_value)
        except ValueError:
            start_date = None

    salary_day_value = payload.get('salaryDay')
    salary_day = None
    if salary_day_value not in (None, ''):
        try:
            salary_day = int(salary_day_value)
        except (TypeError, ValueError):
            salary_day = None

    salary_amount_value = payload.get('salaryAmount')
    salary_amount = None
    if salary_amount_value not in (None, ''):
        try:
            salary_amount = Decimal(str(salary_amount_value))
        except (InvalidOperation, TypeError, ValueError):
            salary_amount = None

    defaults = {
        'first_name': (payload.get('firstName') or '').strip(),
        'last_name': (payload.get('lastName') or '').strip(),
        'position': (payload.get('position') or '').strip(),
        'start_date': start_date,
        'phone_primary': (payload.get('phonePrimary') or '').strip(),
        'phone_secondary': (payload.get('phoneSecondary') or '').strip(),
        'salary_day': salary_day,
        'salary_amount': salary_amount,
        'status': (payload.get('status') or '').strip(),
        'updated_by': request.user,
    }

    employee, created = CashEmployee.objects.update_or_create(
        external_id=external_id,
        defaults=defaults,
    )
    if created and not employee.created_by:
        employee.created_by = request.user
        employee.save(update_fields=['created_by'])

    return JsonResponse({'status': 'ok'})


@login_required
@require_POST
def cash_employee_delete(request):
    try:
        payload = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'invalid_json'}, status=400)

    external_id = str(payload.get('id') or '').strip()
    if not external_id:
        return JsonResponse({'error': 'missing_id'}, status=400)

    employee = CashEmployee.objects.filter(external_id=external_id).first()
    if employee and EmployeeSalaryTransaction.objects.filter(employee=employee).exists():
        return JsonResponse({'error': tr('Нельзя удалить сотрудника с историей выплат.')}, status=400)
    if employee:
        employee.delete()
    return JsonResponse({'status': 'ok'})
