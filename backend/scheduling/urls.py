from django.urls import path

from . import views

urlpatterns = [
    path('availability/', views.availability),
    path('availability/calendar/', views.availability_calendar),
    path('availability/dates/<str:day>/', views.availability_date),
    path('availability/holidays/', views.holidays),
    path('locations/', views.locations),
    path('locations/<int:location_id>/', views.location),
    path('events/', views.events),
    path('events/<int:event_id>/', views.event),
    path('events/<int:event_id>/page/', views.event_page),
    path('events/link/<str:slug>/', views.event_page_by_slug),
    path('events/<int:event_id>/signups/', views.event_signups),
    path('events/<int:event_id>/signups/<int:signup_id>/', views.event_signup),
    path('schedule/', views.my_schedule),
]
