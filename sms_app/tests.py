from unittest.mock import MagicMock, patch

import requests
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import normalize_ph_number
from .models import SMSLog

CREDS = dict(TEXTBEE_API_KEY='test-key', TEXTBEE_DEVICE_ID='test-device')


def fake_response(status=201, json_data=None):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = json_data or {}
    return r


class PhoneNormalizationTests(TestCase):
    def test_accepted_formats(self):
        for raw in ('09171234567', '+639171234567', '639171234567', '0917 123 4567', '0917-123-4567'):
            self.assertEqual(normalize_ph_number(raw), '+639171234567')

    def test_rejected_formats(self):
        for raw in ('', '123', '0817123456', '09171234', 'abcdef', '+14155550123'):
            with self.assertRaises(ValueError):
                normalize_ph_number(raw)


@override_settings(**CREDS)
class SendViewTests(TestCase):
    url = reverse('send')

    def post(self, recipient='09171234567', message='Hello'):
        return self.client.post(self.url, {'recipient': recipient, 'message': message}, follow=True)

    def test_empty_phone(self):
        r = self.post(recipient='')
        self.assertContains(r, 'Enter the recipient phone number.')
        self.assertEqual(SMSLog.objects.count(), 0)

    def test_empty_message(self):
        r = self.post(message='   ')
        self.assertContains(r, 'Write a message before sending.')
        self.assertEqual(SMSLog.objects.count(), 0)

    def test_invalid_phone(self):
        r = self.post(recipient='12345')
        self.assertContains(r, 'Philippine mobile number')

    @patch('sms_app.services.requests.post', return_value=fake_response(201))
    def test_success_does_not_claim_delivery(self, _):
        r = self.post()
        self.assertContains(r, 'submitted to the provider')
        self.assertContains(r, 'Delivery is not confirmed')
        self.assertEqual(SMSLog.objects.get().status, 'SUBMITTED')

    @patch('sms_app.services.requests.post', return_value=fake_response(401))
    def test_bad_credentials(self, _):
        r = self.post()
        self.assertContains(r, 'rejected the API credentials')
        self.assertNotContains(r, 'test-key')
        self.assertEqual(SMSLog.objects.get().status, 'FAILED')

    @patch('sms_app.services.requests.post', return_value=fake_response(400, {'message': 'Invalid recipient'}))
    def test_provider_rejects_message(self, _):
        self.assertContains(self.post(), 'Invalid recipient')

    @patch('sms_app.services.requests.post', return_value=fake_response(503))
    def test_provider_down(self, _):
        self.assertContains(self.post(), 'having problems')

    @patch('sms_app.services.requests.post', side_effect=requests.exceptions.ConnectionError)
    def test_network_error(self, _):
        self.assertContains(self.post(), 'Could not reach the SMS provider')

    @patch('sms_app.services.requests.post', side_effect=requests.exceptions.Timeout)
    def test_timeout(self, _):
        self.assertContains(self.post(), 'too long to respond')

    @override_settings(TEXTBEE_API_KEY='', TEXTBEE_DEVICE_ID='')
    def test_missing_credentials(self):
        self.assertContains(self.post(), 'not configured')


class HistoryTests(TestCase):
    def test_history_page_lists_attempts(self):
        SMSLog.objects.create(recipient='+639171234567', message='Hi', status='SUBMITTED')
        r = self.client.get(reverse('history'))
        self.assertContains(r, '+639171234567')

    def test_history_filter_by_status(self):
        SMSLog.objects.create(recipient='+639171111111', message='ok', status='SUBMITTED')
        SMSLog.objects.create(recipient='+639172222222', message='bad', status='FAILED')
        r = self.client.get(reverse('history'), {'status': 'failed'})
        self.assertContains(r, '+639172222222')
        self.assertNotContains(r, '+639171111111')

    def test_send_again_prefills_form(self):
        r = self.client.get(reverse('send'), {'to': '+639171234567', 'msg': 'Hello again'})
        self.assertContains(r, 'value="+639171234567"')
        self.assertContains(r, 'Hello again')
