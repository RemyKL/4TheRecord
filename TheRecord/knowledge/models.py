from django.db import models


class CareProfile(models.Model):
    display_name = models.CharField(max_length=255)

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

    def __str__(self):
        return self.title
