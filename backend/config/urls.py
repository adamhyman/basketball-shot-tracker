from django.contrib import admin
from django.urls import include, path

from accounts.views import login_link_page, parent_invite_page

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('accounts.urls')),
    path('api/sync/', include('sync.urls')),
    path('api/', include('scheduling.urls')),
    path('login/<str:token>/', login_link_page, name='login-link-page'),
    path('invite/<str:token>/', parent_invite_page, name='parent-invite-page'),
]
