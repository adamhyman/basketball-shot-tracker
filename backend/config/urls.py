from django.contrib import admin
from django.urls import include, path

from accounts import people
from accounts.views import login_link_page, parent_invite_page

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('accounts.urls')),
    path('api/sync/', include('sync.urls')),
    path('api/people/<str:role>/<str:username>/', people.profile_page),
    path('api/coach-requests/', people.coach_request_create),
    path('api/coach-requests/<int:request_id>/', people.coach_request),
    path('api/notifications/', people.notifications),
    path('api/notifications/read/', people.notifications_read),
    path('api/', include('scheduling.urls')),
    path('login/<str:token>/', login_link_page, name='login-link-page'),
    path('invite/<str:token>/', parent_invite_page, name='parent-invite-page'),
]
