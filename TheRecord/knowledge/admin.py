from django.contrib import admin

from .models import CareProfile, KnowledgeSource


admin.site.index_template = "knowledge/admin_index.html"


@admin.register(CareProfile)
class CareProfileAdmin(admin.ModelAdmin):
    list_display = ("display_name", "owner")
    search_fields = ("display_name", "owner__username")
    raw_id_fields = ("owner",)
    list_select_related = ("owner",)


@admin.register(KnowledgeSource)
class KnowledgeSourceAdmin(admin.ModelAdmin):
    list_display = ("title", "care_profile", "updated_at")
    list_filter = ("care_profile",)
    search_fields = ("title", "source_reference")
    readonly_fields = ("updated_at", "indexed_digest", "index_signature", "indexed_chunk_count")
    list_select_related = ("care_profile",)
