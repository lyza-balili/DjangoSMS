from unittest.mock import MagicMock, patch

import requests
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import normalize_ph_number
from .models import Contact, SMSLog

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

    @patch('sms_app.services.requests.post',
           return_value=fake_response(201, {'data': {'success': True, 'smsBatchId': 'batch-123'}}))
    def test_success_saves_tracking_id(self, _):
        self.post()
        log = SMSLog.objects.get()
        self.assertEqual(log.batch_id, 'batch-123')
        self.assertEqual(log.delivery_status, 'PENDING')

    @patch('sms_app.services.requests.post', return_value=fake_response(201))
    def test_success_message_uses_contact_name(self, _):
        Contact.objects.create(name='Juan', phone='+639171234567')
        self.assertContains(self.post(), 'Juan (+639171234567)')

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


@override_settings(**CREDS)
class DeliveryStatusTests(TestCase):
    def make_log(self, **kwargs):
        data = dict(recipient='+639171234567', message='Hi', status='SUBMITTED',
                    batch_id='batch-1', delivery_status='PENDING')
        data.update(kwargs)
        return SMSLog.objects.create(**data)

    def check(self, log):
        return self.client.post(reverse('refresh_status', args=[log.pk]), follow=True)

    def batch(self, status, **extra):
        message = {'_id': 'sms-1', 'status': status, **extra}
        return fake_response(200, {'data': {'batch': {'status': status}, 'messages': [message]}})

    def test_delivered(self):
        log = self.make_log()
        with patch('sms_app.services.requests.get', return_value=self.batch('delivered')) as get:
            r = self.check(log)
        self.assertIn('/sms-batch/batch-1', get.call_args[0][0])
        log.refresh_from_db()
        self.assertEqual(log.delivery_status, 'DELIVERED')
        self.assertIsNotNone(log.status_checked_at)
        self.assertContains(r, 'Delivered')

    def test_sent_and_pending_values(self):
        for textbee, ours in (('sent', 'SENT'), ('dispatched', 'PENDING'), ('pending', 'PENDING'),
                              ('weird-new-value', 'UNKNOWN')):
            log = self.make_log()
            with patch('sms_app.services.requests.get', return_value=self.batch(textbee)):
                self.check(log)
            log.refresh_from_db()
            self.assertEqual(log.delivery_status, ours, textbee)

    def test_failed_delivery_keeps_reason(self):
        log = self.make_log()
        with patch('sms_app.services.requests.get',
                   return_value=self.batch('failed', errorMessage='Generic failure')):
            self.check(log)
        log.refresh_from_db()
        self.assertEqual(log.delivery_status, 'FAILED')
        self.assertIn('Generic failure', log.detail)

    def test_bad_credentials_when_checking(self):
        log = self.make_log()
        with patch('sms_app.services.requests.get', return_value=fake_response(401)):
            r = self.check(log)
        self.assertContains(r, 'rejected the API credentials')
        self.assertNotContains(r, 'test-key')
        log.refresh_from_db()
        self.assertEqual(log.delivery_status, 'PENDING')

    def test_network_error_when_checking(self):
        log = self.make_log()
        with patch('sms_app.services.requests.get', side_effect=requests.exceptions.ConnectionError):
            self.assertContains(self.check(log), 'Could not reach the SMS provider')

    def test_untrackable_message_is_not_checked(self):
        log = self.make_log(batch_id='', delivery_status='')
        with patch('sms_app.services.requests.get') as get:
            r = self.check(log)
        get.assert_not_called()
        self.assertContains(r, 'cannot be tracked')

    def test_check_requires_post(self):
        log = self.make_log()
        self.assertEqual(self.client.get(reverse('refresh_status', args=[log.pk])).status_code, 405)

    def test_check_all_skips_final_messages(self):
        self.make_log(batch_id='open-1')
        self.make_log(batch_id='done-1', delivery_status='DELIVERED')
        with patch('sms_app.services.requests.get', return_value=self.batch('sent')) as get:
            r = self.client.post(reverse('refresh_all'), follow=True)
        self.assertEqual(get.call_count, 1)
        self.assertContains(r, 'Checked the status of 1 message')

    def test_history_shows_delivery_and_contact_name(self):
        Contact.objects.create(name='Maria', phone='+639171234567')
        self.make_log(delivery_status='DELIVERED')
        r = self.client.get(reverse('history'))
        self.assertContains(r, 'Maria')
        self.assertContains(r, 'pill DELIVERED')
        r = self.client.get(reverse('history'), {'status': 'delivered'})
        self.assertContains(r, '+639171234567')


class ContactTests(TestCase):
    url = reverse('contacts')

    def add(self, name='Juan Dela Cruz', phone='0917 123 4567', note=''):
        return self.client.post(self.url, {'name': name, 'phone': phone, 'note': note}, follow=True)

    def test_add_contact_normalizes_number(self):
        r = self.add()
        self.assertContains(r, 'was added to your contacts')
        self.assertEqual(Contact.objects.get().phone, '+639171234567')

    def test_add_contact_validation(self):
        r = self.add(name='  ', phone='12345')
        self.assertContains(r, 'Enter a name for this contact.')
        self.assertContains(r, 'Philippine mobile number')
        self.assertEqual(Contact.objects.count(), 0)

    def test_duplicate_number_rejected(self):
        self.add()
        r = self.add(name='Someone else', phone='+639171234567')
        self.assertContains(r, 'already saved as a contact')
        self.assertEqual(Contact.objects.count(), 1)

    def test_edit_contact(self):
        c = Contact.objects.create(name='Old', phone='+639171234567')
        self.client.post(reverse('contact_edit', args=[c.pk]),
                         {'name': 'New', 'phone': '09181234567', 'note': ''})
        c.refresh_from_db()
        self.assertEqual((c.name, c.phone), ('New', '+639181234567'))

    def test_delete_contact_keeps_history(self):
        c = Contact.objects.create(name='Juan', phone='+639171234567')
        SMSLog.objects.create(recipient=c.phone, message='Hi', status='SUBMITTED')
        self.assertEqual(self.client.get(reverse('contact_delete', args=[c.pk])).status_code, 405)
        self.client.post(reverse('contact_delete', args=[c.pk]))
        self.assertEqual(Contact.objects.count(), 0)
        self.assertEqual(SMSLog.objects.count(), 1)

    def test_search(self):
        Contact.objects.create(name='Maria', phone='+639171111111')
        Contact.objects.create(name='Pedro', phone='+639172222222')
        r = self.client.get(self.url, {'q': 'mar'})
        self.assertContains(r, 'Maria')
        self.assertNotContains(r, 'Pedro')

    def test_send_page_lists_contacts_in_picker(self):
        Contact.objects.create(name='Maria', phone='+639171111111')
        r = self.client.get(reverse('send'))
        self.assertContains(r, 'id="contact-picker"')
        self.assertContains(r, 'data-name="Maria"')


class PhoneLengthTests(TestCase):
    def post(self, recipient):
        return self.client.post(reverse('send'), {'recipient': recipient, 'message': 'Hi'}, follow=True)

    def test_too_many_digits_rejected(self):
        for number in ('091712345678', '+6391712345678', '6391712345678'):
            self.assertContains(self.post(number), 'Too many digits', msg_prefix=number)
        self.assertEqual(SMSLog.objects.count(), 0)

    def test_overlong_input_rejected(self):
        self.assertContains(self.post('7' * 20), 'too long for a Philippine mobile number')

    def test_formatted_number_still_accepted(self):
        from .forms import normalize_ph_number
        self.assertEqual(normalize_ph_number('+63 917 123 4567'), '+639171234567')
        self.assertEqual(normalize_ph_number('0917-123-4567'), '+639171234567')

    def test_phone_inputs_have_length_limit(self):
        for url in (reverse('send'), reverse('contacts')):
            r = self.client.get(url)
            self.assertContains(r, 'maxlength="16"')
            self.assertContains(r, 'data-ph-number')

    def test_contact_too_many_digits_rejected(self):
        r = self.client.post(reverse('contacts'), {'name': 'Juan', 'phone': '091712345678', 'note': ''})
        self.assertContains(r, 'Too many digits')
        self.assertEqual(Contact.objects.count(), 0)
