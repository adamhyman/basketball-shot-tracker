from django.contrib import admin

from .models import CoachAvailability, CoachEvent, CoachLocation, DateOverride


@admin.register(CoachAvailability)
class CoachAvailabilityAdmin(admin.ModelAdmin):
    list_display = ['coach', 'timezone', 'updated_at']


@admin.register(DateOverride)
class DateOverrideAdmin(admin.ModelAdmin):
    list_display = ['coach', 'date', 'ranges']
    list_filter = ['date']


@admin.register(CoachLocation)
class CoachLocationAdmin(admin.ModelAdmin):
    list_display = ['name', 'coach', 'address', 'archived']
    list_filter = ['archived']


@admin.register(CoachEvent)
class CoachEventAdmin(admin.ModelAdmin):
    list_display = ['title', 'coach', 'date', 'start', 'end', 'location']
    list_filter = ['date']
