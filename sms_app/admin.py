from django.contrib import admin

from .models import Contact, SMSLog


@admin.register(SMSLog)
class SMSLogAdmin(admin.ModelAdmin):
    list_display = ('recipient', 'status', 'delivery_status', 'created_at')
    list_filter = ('status', 'delivery_status')


@admin.register(Contact)
class ContactAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone', 'note', 'created_at')
    search_fields = ('name', 'phone')
