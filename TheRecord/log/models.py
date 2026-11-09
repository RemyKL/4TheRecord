from django.db import models


class QueryLog(models.Model):
    class Status(models.TextChoices):
        ANSWERED = "answered", "Answered"
        INSUFFICIENT_EVIDENCE = "insufficient_evidence", "Insufficient evidence"
        CONFLICTING_EVIDENCE = "conflicting_evidence", "Conflicting evidence"
        INVALID_INPUT = "invalid_input", "Invalid input"
        KNOWLEDGE_NOT_READY = "knowledge_not_ready", "Knowledge not ready"
        CONTEXT_LIMIT_EXCEEDED = "context_limit_exceeded", "Context limit exceeded"
        UNAVAILABLE = "unavailable", "Service unavailable"
        INVALID_RESPONSE = "invalid_response", "Invalid response"
        ERROR = "error", "Unexpected service error"

    created_at = models.DateTimeField(auto_now_add=True)
    care_profile_id = models.PositiveBigIntegerField(null=True, blank=True)
    response_time_ms = models.PositiveIntegerField()
    sources_cited = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=32, choices=Status.choices)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Query at {self.created_at:%Y-%m-%d %H:%M:%S} ({self.status})"
