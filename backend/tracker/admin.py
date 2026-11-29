from django.contrib import admin

from .models import FreeThrow, PracticeLocation, PracticeSession, Rebound, Shot


@admin.register(Shot)
class ShotAdmin(admin.ModelAdmin):
    list_display = ['player', 'result', 'x', 'y', 'date', 'deleted']
    list_filter = ['result', 'deleted']


@admin.register(FreeThrow)
class FreeThrowAdmin(admin.ModelAdmin):
    list_display = ['player', 'made', 'date', 'deleted']


@admin.register(Rebound)
class ReboundAdmin(admin.ModelAdmin):
    list_display = ['player', 'kind', 'date', 'deleted']


@admin.register(PracticeLocation)
class PracticeLocationAdmin(admin.ModelAdmin):
    list_display = ['name', 'owner', 'deleted']


@admin.register(PracticeSession)
class PracticeSessionAdmin(admin.ModelAdmin):
    list_display = ['location', 'shot', 'made', 'attempts', 'date', 'deleted']
