from django.contrib import admin
from django.urls import include, path

from accounts.views import login_link_page

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('accounts.urls')),
    path('api/sync/', include('sync.urls')),
    path('login/<str:token>/', login_link_page, name='login-link-page'),
]
