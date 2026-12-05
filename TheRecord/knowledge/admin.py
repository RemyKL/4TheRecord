from django import forms
from django.contrib import admin, messages

from .models import CareProfile, KnowledgeSource, PromptRule
from .rag.intents import FACTUAL, STRATEGIES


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


class PromptRuleForm(forms.ModelForm):
    base_intent = forms.ChoiceField(
        required=False, label="Base question type",
        choices=[("", "Detect automatically")] + [(s.intent, s.label) for s in (*STRATEGIES, FACTUAL)],
        help_text=PromptRule._meta.get_field("base_intent").help_text,
    )

    class Meta:
        model = PromptRule
        fields = "__all__"


@admin.register(PromptRule)
class PromptRuleAdmin(admin.ModelAdmin):
    form = PromptRuleForm
    list_display = ("name", "enabled", "priority", "match_type", "pattern", "action",
                    "care_profile", "match_count", "last_matched_at")
    list_editable = ("enabled", "priority")
    list_filter = ("enabled", "action", "match_type", "care_profile")
    search_fields = ("name", "pattern", "response_text", "instructions")
    readonly_fields = ("match_count", "last_matched_at", "updated_at")
    raw_id_fields = ("care_profile",)
    list_select_related = ("care_profile",)
    fieldsets = (
        (None, {"fields": ("name", "enabled", "priority", "care_profile")}),
        ("When a question matches", {"fields": ("match_type", "pattern")}),
        ("Do this", {"fields": ("action", "response_text", "instructions", "base_intent")}),
        ("Usage", {"fields": ("match_count", "last_matched_at", "updated_at")}),
    )
    change_list_template = "knowledge/prompt_rule_changelist.html"

    def changelist_view(self, request, extra_context=None):
        """Optional ?test_question= preview: which enabled rule would answer it."""
        question = request.GET.get("test_question", "").strip()[:2000]
        if question:
            request.GET = request.GET.copy()
            request.GET.pop("test_question")
            rule = next((r for r in PromptRule.objects.filter(enabled=True) if r.matches(question)), None)
            if rule is None:
                messages.info(request, f"No enabled rule matches \u201c{question}\u201d; the built-in "
                                       "question types handle it.")
            else:
                scope = f" for {rule.care_profile}" if rule.care_profile else ""
                messages.success(request, f"\u201c{question}\u201d matches \u201c{rule.name}\u201d"
                                          f"{scope} ({rule.get_action_display().lower()}).")
        extra_context = {**(extra_context or {}), "test_question": question}
        return super().changelist_view(request, extra_context)
