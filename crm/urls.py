from django.contrib.auth import views as auth_views
from django.urls import path
from django.views.generic import TemplateView

from . import views
from . import access
from . import users_views
from . import lead_intake
from . import direct_views
from . import checkers as checkers_views
from . import snake as snake_views
from . import battleship as battleship_views
from . import classic_snake as classic_snake_views
from . import game_2048 as game_2048_views

urlpatterns = [
    # Public page, linked from Meta lead forms and the Meta app settings.
    path('privacy/', TemplateView.as_view(template_name='crm/privacy.html'), name='privacy'),
    path('webhooks/meta/', lead_intake.meta_webhook, name='webhook-meta'),
    path('webhooks/leads/<str:token>/', lead_intake.incoming_lead_webhook, name='webhook-leads'),
    path('direct/', direct_views.inbox, name='direct'),
    path('direct/api/updates/', direct_views.updates, name='direct-updates'),
    path('direct/api/unread/', direct_views.unread, name='direct-unread'),
    path('direct/api/sync/', direct_views.sync, name='direct-sync'),
    path('direct/api/<int:conversation_id>/send/', direct_views.send, name='direct-send'),
    path('direct/api/<int:conversation_id>/lead/', direct_views.make_lead, name='direct-lead'),
    path('accountant/login/', views.accountant_login, name='accountant-login'),
    path('accountant/logout/', views.accountant_logout, name='accountant-logout'),
    path('accountant/', views.accountant, name='accountant'),
    path('accountant/clients/', views.accountant_clients, name='accountant-clients'),
    path('accountant/expenses/', views.accountant_expenses, name='accountant-expenses'),
    path('accountant/expenses/api/', views.accountant_expenses_api, name='accountant-expenses-api'),
    path('accountant/overview/api/', views.accountant_overview_api, name='accountant-overview-api'),
    path('accountant/api/', views.accountant_api, name='accountant-api'),
    path('accountant/salaries/', views.accountant_salary, name='accountant-salary'),
    path('accountant/salaries/api/', views.accountant_salary_api, name='accountant-salary-api'),
    path('login/', auth_views.LoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('', access.home, name='home'),
    path('users/', users_views.users, name='users'),
    path('users/<int:user_id>/', users_views.user_edit, name='user-edit'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('settings/', views.theme_settings, name='theme-settings'),
    path('roles/', views.roles, name='roles'),
    path('customers/', views.customers, name='customers'),
    path('leads/', views.leads, name='leads'),
    path('leads/phone-history/', views.lead_phone_history, name='lead-phone-history'),
    path('leads/history/<int:lead_id>/', views.lead_history, name='lead-history'),
    path('leads/<int:manager_id>/', views.leads, name='leads-by-manager'),
    path('autosalon/', views.autosalon, name='autosalon'),
    path('inventory/', views.inventory, name='inventory'),
    path('deals/', views.deals, name='deals'),
    path('cash/', views.cash_dashboard, name='cash-dashboard'),
    path('lounge/', views.lounge, name='lounge'),
    path('lounge/reset/', views.games_reset, name='games-reset'),
    path('lounge/tic-tac-toe/', views.tic_tac_toe_page, name='tic-tac-toe'),
    path('lounge/tic-tac-toe/lobby/', views.tic_tac_toe_lobby, name='tic-tac-toe-lobby'),
    path('lounge/tic-tac-toe/create/', views.tic_tac_toe_create, name='tic-tac-toe-create'),
    path('lounge/tic-tac-toe/<int:game_id>/join/', views.tic_tac_toe_join, name='tic-tac-toe-join'),
    path('lounge/tic-tac-toe/<int:game_id>/state/', views.tic_tac_toe_state, name='tic-tac-toe-state'),
    path('lounge/tic-tac-toe/<int:game_id>/move/', views.tic_tac_toe_move, name='tic-tac-toe-move'),
    path('lounge/checkers/', checkers_views.page, name='checkers'),
    path('lounge/checkers/lobby/', checkers_views.lobby, name='checkers-lobby'),
    path('lounge/checkers/create/', checkers_views.create, name='checkers-create'),
    path('lounge/checkers/<int:game_id>/join/', checkers_views.join, name='checkers-join'),
    path('lounge/checkers/<int:game_id>/state/', checkers_views.state, name='checkers-state'),
    path('lounge/checkers/<int:game_id>/move/', checkers_views.move, name='checkers-move'),
    path('lounge/checkers/<int:game_id>/resign/', checkers_views.resign, name='checkers-resign'),
    path('lounge/checkers/<int:game_id>/draw/', checkers_views.draw, name='checkers-draw'),
    path('lounge/checkers/<int:game_id>/rematch/', checkers_views.rematch, name='checkers-rematch'),
    path('lounge/snake/', snake_views.page, name='snake'),
    path('lounge/snake/state/', snake_views.state, name='snake-state'),
    path('lounge/snake/submit/', snake_views.submit, name='snake-submit'),
    path('lounge/classic-snake/', classic_snake_views.page, name='classic-snake'),
    path('lounge/classic-snake/state/', classic_snake_views.state, name='classic-snake-state'),
    path('lounge/classic-snake/submit/', classic_snake_views.submit, name='classic-snake-submit'),
    path('lounge/2048/', game_2048_views.page, name='game-2048'),
    path('lounge/2048/state/', game_2048_views.state, name='game-2048-state'),
    path('lounge/2048/submit/', game_2048_views.submit, name='game-2048-submit'),
    path('lounge/battleship/', battleship_views.page, name='battleship'),
    path('lounge/battleship/lobby/', battleship_views.lobby, name='battleship-lobby'),
    path('lounge/battleship/create/', battleship_views.create, name='battleship-create'),
    path('lounge/battleship/<int:game_id>/join/', battleship_views.join, name='battleship-join'),
    path('lounge/battleship/<int:game_id>/state/', battleship_views.state, name='battleship-state'),
    path('lounge/battleship/<int:game_id>/setup/', battleship_views.setup, name='battleship-setup'),
    path('lounge/battleship/<int:game_id>/shoot/', battleship_views.shoot, name='battleship-shoot'),
    path('lounge/battleship/<int:game_id>/resign/', battleship_views.resign, name='battleship-resign'),
    path('lounge/battleship/<int:game_id>/rematch/', battleship_views.rematch, name='battleship-rematch'),
    path('cash/employees/save/', views.cash_employee_save, name='cash-employee-save'),
    path('cash/employees/delete/', views.cash_employee_delete, name='cash-employee-delete'),
]
