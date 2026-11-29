from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import redirect, render

from .forms import SMSForm
from .models import SMSLog
from .services import SMSError, send_sms


def send_view(request):
    if request.method == 'POST':
        form = SMSForm(request.POST)
        if form.is_valid():
            recipient = form.cleaned_data['recipient']
            text = form.cleaned_data['message']
            try:
                detail = send_sms(recipient, text)
            except SMSError as exc:
                SMSLog.objects.create(recipient=recipient, message=text,
                                      status=SMSLog.Status.FAILED, detail=str(exc)[:255])
                messages.error(request, str(exc))
            else:
                SMSLog.objects.create(recipient=recipient, message=text,
                                      status=SMSLog.Status.SUBMITTED, detail=detail)
                messages.success(
                    request,
                    f'Message submitted to the provider for {recipient}. '
                    'Delivery is not confirmed yet - check your phone or the TextBee dashboard.',
                )
                return redirect('send')  # Post/Redirect/Get: avoids double-sending on refresh
    else:
        # "Send again" links from the History page pre-fill the form (?to=...&msg=...)
        form = SMSForm(initial={
            'recipient': request.GET.get('to', ''),
            'message': request.GET.get('msg', ''),
        })
    return render(request, 'sms_app/send.html', {'form': form})


def history_view(request):
    status = request.GET.get('status', '').upper()
    logs = SMSLog.objects.all()
    if status in SMSLog.Status.values:
        logs = logs.filter(status=status)
    else:
        status = ''

    stats = SMSLog.objects.aggregate(
        total=Count('id'),
        submitted=Count('id', filter=Q(status=SMSLog.Status.SUBMITTED)),
        failed=Count('id', filter=Q(status=SMSLog.Status.FAILED)),
    )
    stats['rate'] = round(stats['submitted'] * 100 / stats['total']) if stats['total'] else 0

    return render(request, 'sms_app/history.html', {
        'logs': logs[:50],
        'stats': stats,
        'status': status,
    })
