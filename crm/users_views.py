"""Users of the CRM and the sections each of them may open (administrators only)."""
from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from .access import SECTION_HINTS, SECTIONS, blocked_sections, set_blocked
from .i18n import tr
from .models import Role


User = get_user_model()


def _admin_only(view):
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_superuser:
            from .access import no_access

            return no_access(request)
        return view(request, *args, **kwargs)

    wrapper.__name__ = view.__name__
    return wrapper


def _sections(blocked):
    return [
        {'key': key, 'label': label, 'hint': SECTION_HINTS.get(key, ''), 'open': key not in blocked}
        for key, label, *_ in SECTIONS
    ]


def _posted_blocked(request):
    opened = set(request.POST.getlist('sections'))
    return [key for key, *_ in SECTIONS if key not in opened]


def _kind(user):
    if user.is_superuser:
        return 'admin'
    profile = getattr(user, 'employee_profile', None)
    if profile and profile.role.name == Role.RoleName.ACCOUNTANT:
        return 'accountant'
    return 'employee'


def _password_errors(password, user):
    try:
        validate_password(password, user)
    except ValidationError as error:
        return list(error.messages)
    return []


def _other_active_admins(user):
    return User.objects.filter(is_superuser=True, is_active=True).exclude(pk=user.pk).exists()


@_admin_only
def users(request):
    errors = []
    form = {'username': '', 'first_name': '', 'last_name': '', 'is_admin': False, 'blocked': []}
    if request.method == 'POST':
        form = {
            'username': request.POST.get('username', '').strip(),
            'first_name': request.POST.get('first_name', '').strip()[:150],
            'last_name': request.POST.get('last_name', '').strip()[:150],
            'is_admin': request.POST.get('is_admin') == '1',
            'blocked': _posted_blocked(request),
        }
        password = request.POST.get('password', '')
        username = form['username']
        if not username:
            errors.append(tr('Укажите логин.'))
        else:
            try:
                UnicodeUsernameValidator()(username)
            except ValidationError:
                errors.append(tr('В логине можно использовать только буквы, цифры и символы @ . + - _'))
            if len(username) > 150:
                errors.append(tr('Логин должен быть не длиннее 150 символов.'))
            if User.objects.filter(username__iexact=username).exists():
                errors.append(tr('Пользователь с таким логином уже есть.'))
        if not password:
            errors.append(tr('Укажите пароль.'))
        elif password != request.POST.get('password2', ''):
            errors.append(tr('Пароли не совпадают.'))
        else:
            errors += _password_errors(password, User(username=username, first_name=form['first_name'], last_name=form['last_name']))
        if not errors:
            with transaction.atomic():
                user = User(
                    username=username, first_name=form['first_name'], last_name=form['last_name'],
                    is_superuser=form['is_admin'], is_staff=form['is_admin'],
                )
                user.set_password(password)
                user.save()
                set_blocked(user, [] if form['is_admin'] else form['blocked'])
            messages.success(request, tr('Пользователь {0} создан.', username))
            return redirect('users')
    rows = []
    for user in User.objects.select_related('employee_profile__role').order_by('-is_active', '-is_superuser', 'username'):
        blocked = blocked_sections(user)
        rows.append({
            'user': user,
            'kind': _kind(user),
            'closed': [label for key, label, *_ in SECTIONS if key in blocked],
        })
    return render(request, 'crm/users.html', {
        'rows': rows,
        'errors': errors,
        'form': form,
        'sections': _sections(set(form['blocked'])),
    })


@_admin_only
def user_edit(request, user_id):
    user = get_object_or_404(User, pk=user_id)
    is_self = user.pk == request.user.pk
    errors = []
    if request.method == 'POST':
        first_name = request.POST.get('first_name', '').strip()[:150]
        last_name = request.POST.get('last_name', '').strip()[:150]
        is_admin = request.POST.get('is_admin') == '1'
        is_active = request.POST.get('is_active') == '1'
        password = request.POST.get('password', '')
        if is_self and (not is_admin or not is_active):
            errors.append(tr('Себе нельзя снять права администратора или отключить вход.'))
        if user.is_superuser and user.is_active and (not is_admin or not is_active) and not _other_active_admins(user):
            errors.append(tr('Должен остаться хотя бы один действующий администратор.'))
        if password:
            if password != request.POST.get('password2', ''):
                errors.append(tr('Пароли не совпадают.'))
            else:
                user.first_name, user.last_name = first_name, last_name
                errors += _password_errors(password, user)
        if not errors:
            with transaction.atomic():
                user.first_name, user.last_name = first_name, last_name
                user.is_superuser = user.is_staff = is_admin
                user.is_active = is_active
                if password:
                    user.set_password(password)
                user.save()
                set_blocked(user, [] if is_admin else _posted_blocked(request))
            if is_self and password:
                update_session_auth_hash(request, user)  # stay signed in after changing one's own password
            messages.success(request, tr('Изменения для {0} сохранены.', user.username))
            return redirect('users')
    blocked = set(_posted_blocked(request)) if errors else blocked_sections(user)
    return render(request, 'crm/user_edit.html', {
        'edited': user,
        'kind': _kind(user),
        'is_self': is_self,
        'errors': errors,
        'sections': _sections(blocked),
        'posted': request.POST if errors else None,
    })
