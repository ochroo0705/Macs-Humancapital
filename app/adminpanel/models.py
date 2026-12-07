"""The admin panel's own audit table. One row per save or delete the panel makes, written by
adminpanel.audit.log_action.

It replaces the Django admin's LogEntry, which the panel used before the Django admin was removed (P4).
The columns keep LogEntry's meaning, so the rows copied from it (migrations 0002_copy_logentry) read the same."""

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone

# The action flags of Django's LogEntry, kept with the same numbers so copied rows keep their meaning.
ADDITION = 1
CHANGE = 2
DELETION = 3


class AdminAction(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    object_id = models.TextField(null=True, blank=True)  # noqa: DJ001 - same shape as Django's LogEntry.object_id
    object_repr = models.CharField(max_length=200)
    action_flag = models.PositiveSmallIntegerField()
    change_message = models.TextField(blank=True)
    action_time = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-action_time"]

    def __str__(self) -> str:
        return self.object_repr
