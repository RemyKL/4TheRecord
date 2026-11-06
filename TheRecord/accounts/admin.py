from django.contrib import admin

from .models import CaregiverAccess


@admin.register(CaregiverAccess)
class CaregiverAccessAdmin(admin.ModelAdmin):
    list_display = ("caregiver", "care_profile", "granted_at")
    search_fields = ("caregiver__username", "care_profile__display_name")
    raw_id_fields = ("caregiver", "care_profile")
    list_select_related = ("caregiver", "care_profile")
