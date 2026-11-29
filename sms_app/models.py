from django.db import models


class SMSLog(models.Model):
    """One record per sending attempt (powers the history page)."""

    class Status(models.TextChoices):
        SUBMITTED = 'SUBMITTED', 'Submitted to provider'
        FAILED = 'FAILED', 'Failed'

    recipient = models.CharField(max_length=20)
    message = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices)
    detail = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.recipient} - {self.status}'
