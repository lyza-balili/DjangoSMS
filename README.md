# SMS Sender (Django + TextBee)

**Course:** IT 120 – Integrative Programming and Technologies
**Group members and responsibilities**

| Member | Responsibility |
|---|---|
| Member 1 – Lyza Kyth Balili | Django project setup, views, URLs, application logic |
| Member 2 – Sophia Lhyn Guhiting | UI, forms, validation, user feedback |
| Member 3 – Marc Red Caspe | SMS provider integration, testing, documentation, demo |

## Description
A Django web app where a user enters a Philippine mobile number and a message, and the app sends the SMS through the **TextBee** gateway (your own Android phone acts as the sender). Intended users: students/staff sending short notifications to authorized test recipients.

## Main features
- SMS form: recipient number, message, **Send SMS** button
- Server-side validation (empty/invalid number, empty message, 480-char limit)
- Accepts `09XXXXXXXXX`, `639XXXXXXXXX`, `+639XXXXXXXXX` (normalized to `+639XXXXXXXXX`)
- Error handling: missing/incorrect credentials, network errors, timeouts, provider rejections, provider downtime
- Honest status: shows **"submitted"** right after sending, and only shows **"Delivered"** after TextBee confirms it
- **Extras:**
  - **Contact management:** add, edit, delete and search saved contacts (numbers are validated and stored as `+639XXXXXXXXX`); pick a contact from a dropdown on the Send page; contact names appear in the success message and the history
  - **Message status tracking:** each accepted message keeps TextBee's batch ID. "Check status" (one message) or "Check all statuses" asks TextBee for the latest status: *Waiting for phone → Sent by phone → Delivered*, or *Not delivered* with the reason
  - Live character counter with SMS segment count and a progress bar
  - Live phone-style message preview
  - Sending history dashboard: total / submitted / delivered / failed / success rate
  - Filter history by status (All / Submitted / Delivered / Failed)
  - "Send again" button that pre-fills the form from a past message
  - Clear button, loading spinner while sending, dismissible alerts, light and dark mode
- CSRF protection, credentials only in environment variables

## Technologies and dependencies
| Technology | Purpose |
|---|---|
| Python 3.10+ | Programming language |
| Django 5.2 | Web framework (views, forms, templates, ORM, CSRF protection) |
| requests | Calls the TextBee REST API |
| python-dotenv | Loads credentials from the `.env` file |
| SQLite | Stores the sending history and contacts |
| HTML / CSS / JavaScript | User interface, character counter, live preview |
| TextBee | SMS gateway (uses an Android phone as the sender) |

Exact versions are listed in `requirements.txt` (generated with `pip freeze`).

## Project structure
```
DjangoSMS/
├── manage.py
├── requirements.txt
├── .env.example            # placeholder config (the real .env is git-ignored)
├── sms_project/            # Django project: settings.py, urls.py
└── sms_app/                # Django application
    ├── forms.py            # SMSForm + phone number validation/normalization
    ├── services.py         # TextBee integration (send_sms, get_delivery_status, SMSError)
    ├── views.py            # sending, history dashboard, status checks, contacts
    ├── models.py           # SMSLog (one row per attempt + delivery status), Contact
    ├── urls.py             # "/", "/history/", "/contacts/" and the status-check actions
    ├── tests.py            # automated tests (provider mocked)
    └── templates/sms_app/  # base.html (layout + shared styles), send.html, history.html,
                            # contacts.html, contact_edit.html, _contact_fields.html
```

## SMS workflow
| Step | What happens | Where |
|---|---|---|
| 1. Open app | User opens the Send page (`/`) | `views.send_view` → `send.html` |
| 2. Recipient | User types a PH mobile number; preview updates live | `send.html` |
| 3. Message | User types the message; counter shows characters and SMS segments | `send.html` |
| 4. Validate | Server checks for empty/invalid number and empty/too-long message. If invalid, the form is shown again with the error under the field and **nothing is sent** | `forms.SMSForm` |
| 5. Send | App sends `POST /gateway/devices/{device_id}/send-sms` to TextBee with the API key in the `x-api-key` header | `services.send_sms` |
| 6. Feedback | Success: green "submitted to the provider – delivery not confirmed" message. Failure: red message explaining the problem (credentials, network, rejection). Every attempt is saved to History with TextBee's batch ID | `views.send_view`, `history.html` |
| 7. Track | On History, "Check status" calls `GET /gateway/devices/{device_id}/sms-batch/{batch_id}` and shows *Waiting for phone*, *Sent by phone*, *Delivered* or *Not delivered* | `services.get_delivery_status`, `views.refresh_status_view` |

**Submitted vs. delivered:** an accepted API request only means TextBee received the request, so the app first reports "Submitted". It shows "Delivered" only after TextBee reports that the carrier confirmed delivery (via "Check status"). Some carriers don't send delivery reports, so a message can stay at "Sent by phone" even when it arrived. Check the recipient phone to be sure.

## Security
- The TextBee API key and device ID are read from environment variables (`.env`) in `settings.py` and never appear in source code.
- `.env`, `venv/` and `db.sqlite3` are listed in `.gitignore`. Only `.env.example` (placeholders) is committed.
- Error messages never include the API key or raw provider responses.
- All forms use Django's CSRF protection (`{% csrf_token %}`).
- Messages are only sent to authorized test recipients (group members' own phones).

## Installation
```bash
git clone <your-repo-url>
cd DjangoSMS
python -m venv venv
venv\Scripts\activate          # Windows   (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
```
Run `python manage.py migrate` again after pulling updates, so new tables (such as contacts) are created.

## Configure TextBee
1. Create an account at https://textbee.dev.
2. Install the TextBee Android app on a phone with an active SIM and sign in / scan the QR code to register the device.
3. In the dashboard, generate an **API key** and copy your **Device ID**.
4. Copy `.env.example` to `.env` and fill in `TEXTBEE_API_KEY` and `TEXTBEE_DEVICE_ID`.
   Never commit `.env` and never show it in screenshots or videos.

## Run
```bash
python manage.py runserver
```
Open http://127.0.0.1:8000/ (history at `/history/`, contacts at `/contacts/`).

## Testing
Automated tests (provider is mocked, no real SMS sent): `python manage.py test`

| Test case | Expected result | Result |
|---|---|---|
| Valid number + message | Submitted message shown, logged as SUBMITTED, no delivery claim | Pass |
| Empty phone number | Validation message, nothing sent | Pass |
| Empty / whitespace message | Validation message, nothing sent | Pass |
| Invalid phone number | Validation error | Pass |
| Missing credentials | "Provider is not configured", no secrets shown | Pass |
| Wrong credentials (HTTP 401) | Credentials error, key not exposed | Pass |
| Provider rejects (HTTP 400) | Provider reason displayed | Pass |
| Provider down (HTTP 503) | Understandable failure message | Pass |
| Network error / timeout | Understandable failure message | Pass |
| Accepted message | TextBee batch ID saved, status "Waiting for phone" | Pass |
| Check status (sent / delivered / failed) | Status updated; failure reason shown | Pass |
| Check status with wrong credentials or no internet | Error shown, status unchanged, key not exposed | Pass |
| Check all statuses | Only messages that can still change are checked | Pass |
| Add contact (valid / invalid / duplicate number) | Saved normalized / validation error / "already saved" | Pass |
| Edit, delete and search contacts | Changes saved; deleting keeps message history | Pass |
| Contact picker on Send page | Saved contacts listed; picking fills the number | Pass |

Manual test with a real authorized phone (December 5, 2026): a test SMS was sent through Marc's TextBee device (Tecno Camon 40) to an authorized group member's phone (number not shown). The message arrived on the recipient phone, and the app showed the green "submitted" message and saved the attempt in History. Before the correct key was set, the app showed the "rejected the API credentials" error without revealing the key. All automated tests passed (`python manage.py test`).

## Known limitations
- Delivery status is checked when you click "Check status" (it is not updated automatically in the background).
- "Delivered" depends on the carrier sending a delivery report; some don't, so a message may stay at "Sent by phone".
- Messages sent before tracking was added show "Not tracked".
- No user login; history and contacts are shared for the whole app.
- TextBee needs the Android phone online with a SIM and load/SMS plan.
- Philippine mobile numbers only.
