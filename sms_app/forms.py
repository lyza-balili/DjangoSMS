import re

from django import forms

from .models import Contact

MAX_MESSAGE_LENGTH = 480  # 3 SMS segments


def normalize_ph_number(raw):
    """Convert 09XXXXXXXXX / 639XXXXXXXXX / +639XXXXXXXXX to +639XXXXXXXXX.

    Raises ValueError with a user-friendly message if the number is invalid.
    """
    number = re.sub(r'[\s\-().]', '', raw or '')
    if not number:
        raise ValueError('Enter the recipient phone number.')
    if not re.fullmatch(r'\+?\d+', number):
        raise ValueError('Phone number may only contain digits, spaces, dashes and a leading +.')

    if number.startswith('+63'):
        national = number[3:]
    elif number.startswith('63'):
        national = number[2:]
    elif number.startswith('09'):
        national = number[1:]
    else:
        raise ValueError('Use a Philippine mobile number, e.g. 09171234567 or +639171234567.')

    if not re.fullmatch(r'9\d{9}', national):
        raise ValueError('A Philippine mobile number has 10 digits after the country code and starts with 9.')
    return '+63' + national


class SMSForm(forms.Form):
    recipient = forms.CharField(
        label='Recipient phone number',
        max_length=20,
        error_messages={'required': 'Enter the recipient phone number.'},
        widget=forms.TextInput(attrs={'placeholder': '09171234567', 'inputmode': 'tel', 'autocomplete': 'off'}),
    )
    message = forms.CharField(
        label='Message',
        max_length=MAX_MESSAGE_LENGTH,
        error_messages={'required': 'Write a message before sending.'},
        widget=forms.Textarea(attrs={'rows': 5, 'maxlength': MAX_MESSAGE_LENGTH, 'id': 'id_message'}),
    )

    def clean_recipient(self):
        try:
            return normalize_ph_number(self.cleaned_data['recipient'])
        except ValueError as exc:
            raise forms.ValidationError(str(exc))

    def clean_message(self):
        message = self.cleaned_data['message'].strip()
        if not message:
            raise forms.ValidationError('Write a message before sending.')
        return message


class ContactForm(forms.ModelForm):
    """Add or edit a saved contact. The number is stored normalized (+639XXXXXXXXX)."""

    class Meta:
        model = Contact
        fields = ['name', 'phone', 'note']
        labels = {'phone': 'Mobile number', 'note': 'Note (optional)'}
        error_messages = {
            'name': {'required': 'Enter a name for this contact.'},
            'phone': {
                'required': 'Enter the contact\'s mobile number.',
                'unique': 'This number is already saved as a contact.',
            },
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': 'text-input', 'placeholder': 'Juan Dela Cruz', 'autocomplete': 'off'}),
            'phone': forms.TextInput(attrs={'class': 'text-input', 'placeholder': '09171234567', 'inputmode': 'tel', 'autocomplete': 'off'}),
            'note': forms.TextInput(attrs={'class': 'text-input', 'placeholder': 'e.g. Group member, test recipient'}),
        }

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if not name:
            raise forms.ValidationError('Enter a name for this contact.')
        return name

    def clean_phone(self):
        try:
            return normalize_ph_number(self.cleaned_data['phone'])
        except ValueError as exc:
            raise forms.ValidationError(str(exc))
