from django.conf import settings
from django.db import models


class CareProfile(models.Model):
    display_name = models.CharField(max_length=255)
    # The older adult whose records these are. Null for synthetic/demo profiles.
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="care_profile",
    )

    def __str__(self):
        return self.display_name


class KnowledgeSource(models.Model):
    care_profile = models.ForeignKey(
        CareProfile,
        on_delete=models.PROTECT,
        related_name="sources",
    )
    title = models.CharField(max_length=255)
    content = models.TextField()
    source_reference = models.CharField(max_length=500, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    # tracks whether a document's search index is up to date with its content
    indexed_digest = models.CharField(max_length=64, blank=True)
    index_signature = models.CharField(max_length=255, blank=True)
    indexed_chunk_count = models.PositiveIntegerField(default=0)
    index_due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    index_attempts = models.PositiveSmallIntegerField(default=0)

    def __str__(self):
        return self.title


class KnowledgeChunk(models.Model):
    source = models.ForeignKey(KnowledgeSource, on_delete=models.CASCADE, related_name="chunks")
    ordinal = models.PositiveIntegerField()
    text = models.TextField()
    embedding = models.JSONField()

    class Meta:
        ordering = ("source_id", "ordinal")
        constraints = [models.UniqueConstraint(fields=("source", "ordinal"), name="unique_source_chunk")]


class PromptRule(models.Model):
    """Admin-managed override for questions matching a pattern (US8).

    A matching rule either returns a fixed response written by an admin, without
    calling Gemini, or adds the admin's instructions to the generated prompt. Added
    instructions sit inside the intent section, which the grounding policy says can
    never relax its rules, so answers stay grounded in and cited from the records.
    """

    class MatchType(models.TextChoices):
        CONTAINS = "contains", "Question contains the phrase"
        EXACT = "exact", "Question is exactly the phrase"
        REGEX = "regex", "Question matches the regular expression"

    class Action(models.TextChoices):
        FIXED_RESPONSE = "fixed_response", "Reply with a fixed response (no AI call)"
        CUSTOM_INSTRUCTIONS = "custom_instructions", "Add instructions to the AI prompt"

    name = models.CharField(max_length=100, help_text="Shown in logs and the admin list.")
    enabled = models.BooleanField(default=True)
    priority = models.PositiveIntegerField(
        default=100, help_text="Rules are checked from the lowest number up; the first match wins.",
    )
    match_type = models.CharField(max_length=16, choices=MatchType.choices, default=MatchType.CONTAINS)
    pattern = models.CharField(
        max_length=300,
        help_text="Matching ignores capitalization and extra spaces. Regular expressions use Python syntax.",
    )
    care_profile = models.ForeignKey(
        CareProfile, on_delete=models.CASCADE, null=True, blank=True, related_name="prompt_rules",
        help_text="Leave blank to apply to every care profile.",
    )
    action = models.CharField(max_length=24, choices=Action.choices, default=Action.FIXED_RESPONSE)
    response_text = models.TextField(
        blank=True, max_length=2000,
        help_text="Fixed response: shown to the user exactly as written. It is not checked against the records.",
    )
    instructions = models.TextField(
        blank=True, max_length=2000,
        help_text="Custom instructions: added to the prompt. Answers must still cite the saved records.",
    )
    base_intent = models.CharField(
        max_length=32, blank=True,
        help_text="Custom instructions: question type to build on. Leave blank to detect it automatically.",
    )
    match_count = models.PositiveIntegerField(default=0, editable=False)
    last_matched_at = models.DateTimeField(null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("priority", "pk")

    def __str__(self):
        return self.name

    def clean(self):
        import re
        from django.core.exceptions import ValidationError
        from .rag.intents import STRATEGY_BY_INTENT, normalize

        errors = {}
        if not normalize(self.pattern):
            errors["pattern"] = "Enter a phrase or expression to match."
        elif self.match_type == self.MatchType.REGEX:
            try:
                re.compile(self.pattern, re.IGNORECASE)
            except re.error as exc:
                errors["pattern"] = f"Invalid regular expression: {exc}"
        if self.action == self.Action.FIXED_RESPONSE and not self.response_text.strip():
            errors["response_text"] = "Enter the response to show for matching questions."
        if self.action == self.Action.CUSTOM_INSTRUCTIONS and not self.instructions.strip():
            errors["instructions"] = "Enter the instructions to add to the prompt."
        if self.base_intent and self.base_intent not in STRATEGY_BY_INTENT:
            errors["base_intent"] = "Choose a known question type."
        if errors:
            raise ValidationError(errors)

    def matches(self, question):
        import re
        from .rag.intents import normalize

        text, pattern = normalize(question), normalize(self.pattern)
        if self.match_type == self.MatchType.EXACT:
            return text.rstrip("?.! ") == pattern.rstrip("?.! ")
        if self.match_type == self.MatchType.REGEX:
            try:
                return re.search(self.pattern, text, re.IGNORECASE) is not None
            except re.error:
                return False
        return pattern in text
