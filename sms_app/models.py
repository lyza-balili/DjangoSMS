from django.db import models


class Contact(models.Model):
    """A saved recipient (contact management feature)."""

    name = models.CharField(max_length=60)
    phone = models.CharField(max_length=20, unique=True)  # stored normalized: +639XXXXXXXXX
    note = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.phone})'


class SMSLog(models.Model):
    """One record per sending attempt (powers the history page)."""

    class Status(models.TextChoices):
        SUBMITTED = 'SUBMITTED', 'Submitted to provider'
        FAILED = 'FAILED', 'Failed'

    class Delivery(models.TextChoices):
        """Delivery status reported by TextBee after the request was accepted."""
        PENDING = 'PENDING', 'Waiting for phone'
        SENT = 'SENT', 'Sent by phone'
        DELIVERED = 'DELIVERED', 'Delivered'
        FAILED = 'FAILED', 'Not delivered'
        UNKNOWN = 'UNKNOWN', 'Unknown'

    recipient = models.CharField(max_length=20)
    message = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices)
    detail = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # Message status tracking
    batch_id = models.CharField(max_length=64, blank=True)  # TextBee smsBatchId
    delivery_status = models.CharField(max_length=12, choices=Delivery.choices, blank=True)
    status_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.recipient} - {self.status}'

    @property
    def is_trackable(self):
        """Only accepted messages with a TextBee batch ID can be tracked."""
        return self.status == self.Status.SUBMITTED and bool(self.batch_id)

    @property
    def is_final(self):
        """Delivered or failed messages will not change any more."""
        return self.delivery_status in (self.Delivery.DELIVERED, self.Delivery.FAILED)
