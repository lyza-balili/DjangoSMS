from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import ContactForm, SMSForm
from .models import Contact, SMSLog
from .services import SMSError, get_delivery_status, send_sms

# Messages whose status can still change. Delivered/failed ones are final.
OPEN_DELIVERY_STATUSES = [SMSLog.Delivery.PENDING, SMSLog.Delivery.SENT, SMSLog.Delivery.UNKNOWN, '']
REFRESH_ALL_LIMIT = 20  # keep "Refresh all" quick


def send_view(request):
    if request.method == 'POST':
        form = SMSForm(request.POST)
        if form.is_valid():
            recipient = form.cleaned_data['recipient']
            text = form.cleaned_data['message']
            try:
                result = send_sms(recipient, text)
            except SMSError as exc:
                SMSLog.objects.create(recipient=recipient, message=text,
                                      status=SMSLog.Status.FAILED, detail=str(exc)[:255])
                messages.error(request, str(exc))
            else:
                SMSLog.objects.create(
                    recipient=recipient, message=text,
                    status=SMSLog.Status.SUBMITTED, detail=result.detail,
                    batch_id=result.batch_id,
                    delivery_status=SMSLog.Delivery.PENDING if result.batch_id else '',
                )
                contact = Contact.objects.filter(phone=recipient).first()
                who = f'{contact.name} ({recipient})' if contact else recipient
                messages.success(
                    request,
                    f'Message submitted to the provider for {who}. '
                    'Delivery is not confirmed yet - use "Check status" on the History page.',
                )
                return redirect('send')  # Post/Redirect/Get: avoids double-sending on refresh
    else:
        # "Send again" / contact "Send" links pre-fill the form (?to=...&msg=...)
        form = SMSForm(initial={
            'recipient': request.GET.get('to', ''),
            'message': request.GET.get('msg', ''),
        })
    return render(request, 'sms_app/send.html', {
        'form': form,
        'contacts': Contact.objects.all(),
    })


def history_view(request):
    status = request.GET.get('status', '').upper()
    logs = SMSLog.objects.all()
    if status in SMSLog.Status.values:
        logs = logs.filter(status=status)
    elif status == 'DELIVERED':
        logs = logs.filter(delivery_status=SMSLog.Delivery.DELIVERED)
    else:
        status = ''

    stats = SMSLog.objects.aggregate(
        total=Count('id'),
        submitted=Count('id', filter=Q(status=SMSLog.Status.SUBMITTED)),
        failed=Count('id', filter=Q(status=SMSLog.Status.FAILED)),
        delivered=Count('id', filter=Q(delivery_status=SMSLog.Delivery.DELIVERED)),
    )
    stats['rate'] = round(stats['submitted'] * 100 / stats['total']) if stats['total'] else 0

    logs = list(logs[:50])
    names = dict(Contact.objects.filter(phone__in={log.recipient for log in logs})
                 .values_list('phone', 'name'))
    for log in logs:
        log.contact_name = names.get(log.recipient, '')

    trackable_open = SMSLog.objects.filter(
        status=SMSLog.Status.SUBMITTED, delivery_status__in=OPEN_DELIVERY_STATUSES,
    ).exclude(batch_id='').count()

    return render(request, 'sms_app/history.html', {
        'logs': logs,
        'stats': stats,
        'status': status,
        'trackable_open': trackable_open,
    })


def _back_to_history(request):
    """Return to the History page, keeping the current filter if there is one."""
    next_url = request.POST.get('next', '')
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect('history')


def _update_status(log):
    """Fetch the latest status from TextBee and save it. Raises SMSError."""
    delivery, error_text = get_delivery_status(log.batch_id)
    log.delivery_status = delivery
    log.status_checked_at = timezone.now()
    fields = ['delivery_status', 'status_checked_at']
    if delivery == SMSLog.Delivery.FAILED and error_text:
        log.detail = f'Not delivered: {error_text}'[:255]
        fields.append('detail')
    log.save(update_fields=fields)


@require_POST
def refresh_status_view(request, pk):
    log = get_object_or_404(SMSLog, pk=pk)
    if not log.is_trackable:
        messages.error(request, 'This message cannot be tracked (it was not accepted by the provider '
                                'or was sent before tracking was added).', extra_tags='Status not checked')
        return _back_to_history(request)
    try:
        _update_status(log)
    except SMSError as exc:
        messages.error(request, str(exc), extra_tags='Status not checked')
    else:
        messages.success(request, f'Message to {log.recipient}: {log.get_delivery_status_display()}.',
                         extra_tags='Status updated')
    return _back_to_history(request)


@require_POST
def refresh_all_view(request):
    logs = (SMSLog.objects.filter(status=SMSLog.Status.SUBMITTED, delivery_status__in=OPEN_DELIVERY_STATUSES)
            .exclude(batch_id='')[:REFRESH_ALL_LIMIT])
    updated = 0
    for log in logs:
        try:
            _update_status(log)
        except SMSError as exc:
            # Usually a credentials or network problem, so the rest would fail too.
            messages.error(request, f'Updated {updated} message(s), then stopped: {exc}',
                           extra_tags='Status not checked')
            return _back_to_history(request)
        updated += 1
    if updated:
        messages.success(request, f'Checked the status of {updated} message(s).', extra_tags='Status updated')
    else:
        messages.info(request, 'There are no messages waiting for a status update.', extra_tags='Nothing to check')
    return _back_to_history(request)


def contacts_view(request):
    if request.method == 'POST':
        form = ContactForm(request.POST)
        if form.is_valid():
            contact = form.save()
            messages.success(request, f'{contact.name} was added to your contacts.', extra_tags='Contact saved')
            return redirect('contacts')
    else:
        form = ContactForm()

    query = request.GET.get('q', '').strip()
    contacts = Contact.objects.all()
    if query:
        contacts = contacts.filter(Q(name__icontains=query) | Q(phone__icontains=query) | Q(note__icontains=query))

    return render(request, 'sms_app/contacts.html', {
        'form': form,
        'contacts': contacts,
        'query': query,
        'total': Contact.objects.count(),
    })


def contact_edit_view(request, pk):
    contact = get_object_or_404(Contact, pk=pk)
    if request.method == 'POST':
        form = ContactForm(request.POST, instance=contact)
        if form.is_valid():
            form.save()
            messages.success(request, f'{contact.name} was updated.', extra_tags='Contact saved')
            return redirect('contacts')
    else:
        form = ContactForm(instance=contact)
    return render(request, 'sms_app/contact_edit.html', {'form': form, 'contact': contact})


@require_POST
def contact_delete_view(request, pk):
    contact = get_object_or_404(Contact, pk=pk)
    name = contact.name
    contact.delete()
    messages.success(request, f'{name} was removed from your contacts. Their message history was kept.',
                     extra_tags='Contact deleted')
    return redirect('contacts')
