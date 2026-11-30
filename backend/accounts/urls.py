from django.urls import path

from . import views

urlpatterns = [
    path('register/', views.register),
    path('login/', views.login),
    path('logout/', views.logout),
    path('me/', views.me),
    path('password/', views.change_password),
    path('account-type/', views.change_account_type),
    path('claim/start/', views.claim_start),
    path('claim/finish/', views.claim_finish),
    path('verify-email/start/', views.verify_email_start),
    path('verify-email/confirm/', views.verify_email_confirm),
    path('login-links/', views.login_link_create),
    path('login-links/use/', views.login_link_use),
    path('youth/', views.youth_create),
    path('parent-invites/', views.parent_invite_create),
    path('parent-invites/info/', views.parent_invite_info),
    path('parent-invites/accept/', views.parent_invite_accept),
]
