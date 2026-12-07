from django.contrib import admin

from .models import Account, CaregiverAccess


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ("user", "account_type")
    list_filter = ("account_type",)
    search_fields = ("user__username",)
    raw_id_fields = ("user",)
    list_select_related = ("user",)


@admin.register(CaregiverAccess)
class CaregiverAccessAdmin(admin.ModelAdmin):
    list_display = ("caregiver", "care_profile", "granted_at", "is_active_grant")
    search_fields = ("caregiver__username", "care_profile__display_name")
    raw_id_fields = ("caregiver", "care_profile")
    list_select_related = ("caregiver__account", "care_profile")

    @admin.display(boolean=True, description="Active")
    def is_active_grant(self, access):
        """False for grants kept from before account types, held by a non-caregiver."""
        return not access.is_paused
