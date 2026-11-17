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
    indexed_digest = models.CharField(max_length=64, blank=True)
    index_signature = models.CharField(max_length=255, blank=True)
    indexed_chunk_count = models.PositiveIntegerField(default=0)
    # A queued job is due at this time. While claimed, it holds the lease deadline.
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
