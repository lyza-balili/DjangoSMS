"""SMS provider integration (TextBee).

To use a different provider (httpSMS, SMS8.io), only this file needs to change:
keep the `send_sms(recipient, message)` signature and the SMSError exception.
"""
import requests
from django.conf import settings


class SMSError(Exception):
    """Raised for any problem sending. The text is safe to show to the user."""


def send_sms(recipient, message):
    """Submit an SMS to TextBee. Returns a short status string.

    NOTE: a successful response means the provider ACCEPTED the request.
    It does NOT confirm the message was delivered to the handset.
    """
    api_key = settings.TEXTBEE_API_KEY
    device_id = settings.TEXTBEE_DEVICE_ID
    if not api_key or not device_id:
        raise SMSError('SMS provider is not configured. Set TEXTBEE_API_KEY and TEXTBEE_DEVICE_ID in the .env file.')

    url = f'{settings.TEXTBEE_BASE_URL}/gateway/devices/{device_id}/send-sms'
    try:
        response = requests.post(
            url,
            json={'recipients': [recipient], 'message': message},
            headers={'x-api-key': api_key},
            timeout=settings.SMS_REQUEST_TIMEOUT,
        )
    except requests.exceptions.Timeout:
        raise SMSError('The SMS provider took too long to respond. Try again.')
    except requests.exceptions.ConnectionError:
        raise SMSError('Could not reach the SMS provider. Check your internet connection.')
    except requests.exceptions.RequestException:
        raise SMSError('Unexpected network error while contacting the SMS provider.')

    if response.status_code in (401, 403):
        raise SMSError('The SMS provider rejected the API credentials. Check TEXTBEE_API_KEY and TEXTBEE_DEVICE_ID.')
    if response.status_code == 404:
        raise SMSError('Device not found. Check TEXTBEE_DEVICE_ID.')
    if 400 <= response.status_code < 500:
        reason = _provider_reason(response)
        raise SMSError(f'The provider rejected the message: {reason}')
    if response.status_code >= 500:
        raise SMSError('The SMS provider is having problems. Try again later.')

    return 'Submitted to the provider'


def _provider_reason(response):
    try:
        data = response.json()
        reason = data.get('message') or data.get('error') or ''
        if isinstance(reason, list):
            reason = '; '.join(str(r) for r in reason)
        return str(reason)[:200] or f'HTTP {response.status_code}'
    except ValueError:
        return f'HTTP {response.status_code}'
