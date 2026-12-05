"""SMS provider integration (TextBee).

To use a different provider (httpSMS, SMS8.io), only this file needs to change:
keep the `send_sms(recipient, message)` and `get_delivery_status(batch_id)`
signatures and the SMSError exception.
"""
from collections import namedtuple

import requests
from django.conf import settings


class SMSError(Exception):
    """Raised for any problem talking to the provider. The text is safe to show to the user."""


# detail: short text saved in the history; batch_id: TextBee ID used to track delivery later
SendResult = namedtuple('SendResult', ['detail', 'batch_id'])

# TextBee status values -> our SMSLog.Delivery values
_STATUS_MAP = {
    'pending': 'PENDING',
    'dispatched': 'PENDING',
    'processing': 'PENDING',
    'sent': 'SENT',
    'completed': 'SENT',
    'delivered': 'DELIVERED',
    'failed': 'FAILED',
}


def _credentials():
    api_key = settings.TEXTBEE_API_KEY
    device_id = settings.TEXTBEE_DEVICE_ID
    if not api_key or not device_id:
        raise SMSError('SMS provider is not configured. Set TEXTBEE_API_KEY and TEXTBEE_DEVICE_ID in the .env file.')
    return api_key, device_id


def _request(method, url, api_key, **kwargs):
    """Call TextBee and turn network problems into SMSError."""
    send = getattr(requests, method)  # requests.post / requests.get (easy to mock in tests)
    try:
        return send(
            url,
            headers={'x-api-key': api_key},
            timeout=settings.SMS_REQUEST_TIMEOUT,
            **kwargs,
        )
    except requests.exceptions.Timeout:
        raise SMSError('The SMS provider took too long to respond. Try again.')
    except requests.exceptions.ConnectionError:
        raise SMSError('Could not reach the SMS provider. Check your internet connection.')
    except requests.exceptions.RequestException:
        raise SMSError('Unexpected network error while contacting the SMS provider.')


def _check_response(response, not_found_message):
    """Raise SMSError for any non-success HTTP status."""
    if response.status_code in (401, 403):
        raise SMSError('The SMS provider rejected the API credentials. Check TEXTBEE_API_KEY and TEXTBEE_DEVICE_ID.')
    if response.status_code == 404:
        raise SMSError(not_found_message)
    if 400 <= response.status_code < 500:
        raise SMSError(f'The provider rejected the message: {_provider_reason(response)}')
    if response.status_code >= 500:
        raise SMSError('The SMS provider is having problems. Try again later.')


def _json_data(response):
    """Return the "data" object of a TextBee response, or {} if there is none."""
    try:
        body = response.json()
    except ValueError:
        return {}
    if not isinstance(body, dict):
        return {}
    data = body.get('data', body)
    return data if isinstance(data, dict) else {}


def send_sms(recipient, message):
    """Submit an SMS to TextBee. Returns a SendResult.

    NOTE: a successful response means the provider ACCEPTED the request.
    It does NOT confirm the message was delivered to the handset.
    """
    api_key, device_id = _credentials()
    # Same endpoint the original integration used; the batch ID shape follows TextBee's docs.
    response = _request(
        'post',
        f'{settings.TEXTBEE_BASE_URL}/gateway/devices/{device_id}/send-sms',
        api_key,
        json={'recipients': [recipient], 'message': message},
    )
    _check_response(response, 'Device not found. Check TEXTBEE_DEVICE_ID.')

    batch_id = str(_json_data(response).get('smsBatchId') or '')[:64]
    return SendResult('Submitted to the provider', batch_id)


def get_delivery_status(batch_id):
    """Ask TextBee what happened to a submitted message.

    Returns (delivery_status, error_text) where delivery_status is one of
    PENDING, SENT, DELIVERED, FAILED or UNKNOWN (see SMSLog.Delivery).
    """
    if not batch_id:
        raise SMSError('This message has no tracking ID, so its status cannot be checked.')
    api_key, device_id = _credentials()
    response = _request(
        'get',
        f'{settings.TEXTBEE_BASE_URL}/gateway/devices/{device_id}/sms-batch/{batch_id}',
        api_key,
    )
    _check_response(response, 'TextBee could not find this message. It may have been sent from a different device.')

    data = _json_data(response)
    messages = data.get('messages') or []
    first = messages[0] if messages and isinstance(messages[0], dict) else {}
    batch = data.get('batch') if isinstance(data.get('batch'), dict) else {}

    raw_status = str(first.get('status') or batch.get('status') or '').lower()
    error_text = str(first.get('errorMessage') or '')[:200]
    return _STATUS_MAP.get(raw_status, 'UNKNOWN'), error_text


def _provider_reason(response):
    try:
        data = response.json()
        reason = data.get('message') or data.get('error') or ''
        if isinstance(reason, list):
            reason = '; '.join(str(r) for r in reason)
        return str(reason)[:200] or f'HTTP {response.status_code}'
    except (ValueError, AttributeError):
        return f'HTTP {response.status_code}'
