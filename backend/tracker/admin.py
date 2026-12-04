from django.contrib import admin

from .models import DrillSession, PracticeLocation, PracticeSession, Stat


@admin.register(Stat)
class StatAdmin(admin.ModelAdmin):
    list_display = ['player', 'sport', 'kind', 'outcome', 'x', 'y', 'date', 'deleted']
    list_filter = ['sport', 'kind', 'outcome', 'deleted']


@admin.register(PracticeLocation)
class PracticeLocationAdmin(admin.ModelAdmin):
    list_display = ['name', 'sport', 'owner', 'deleted']


@admin.register(PracticeSession)
class PracticeSessionAdmin(admin.ModelAdmin):
    list_display = ['location', 'sport', 'shot', 'made', 'attempts', 'date', 'deleted']


@admin.register(DrillSession)
class DrillSessionAdmin(admin.ModelAdmin):
    list_display = ['player', 'sport', 'drill', 'sets', 'date', 'deleted']
    list_filter = ['sport', 'drill', 'deleted']
