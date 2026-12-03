# AI-Powered HR Outreach Automation

A production-ready Python project for personalized HR outreach using CSV contacts, Gmail SMTP, resume attachments, safe batching, retries, logging, analytics, and an optional Streamlit dashboard.

The project starts in `DRY_RUN=true` mode so you can test the workflow without sending real emails.

## Features

- Read HR contacts from CSV
- Generate human-written style personalized email variations
- Attach a resume PDF automatically
- Send emails through Gmail SMTP with STARTTLS
- Run in dry-run, test, or production mode
- Batch outreach with random delays and daily limits
- Detect duplicate HR emails before sending
- Skip contacts already marked as sent in logs
- Retry failed sends safely with retry limits
- Track sent time, delivery status, SMTP attempts, and failure reason
- View analytics, failed emails, uploads, previews, and automation controls in Streamlit

## Project Architecture

```text
HR_Automation/
|-- app/
|   |-- main.py              # CLI entrypoint and outreach orchestration
|   |-- email_sender.py      # Gmail SMTP, TLS, retries, attachment validation
|   |-- personalization.py   # Email variation and personalization engine
|   |-- dashboard.py         # Streamlit dashboard
|   |-- scheduler.py         # Scheduled daily automation
|   |-- logger.py            # Rotating file and console logging
|   |-- terminal.py          # Colored CLI output helpers
|   `-- utils.py             # Settings, CSV IO, logs, throttling helpers
|-- data/
|   |-- hr_list.csv          # HR contact input and status tracking
|   `-- sent_log.csv         # Append-only send event log
|-- logs/
|   `-- app.log              # Runtime log file
|-- resume/
|   `-- resume.pdf           # Resume attachment
|-- templates/
|   `-- email_template.txt   # Legacy template support
|-- .env.example             # Example environment variables
|-- requirements.txt
`-- README.md
```

## Requirements

- Python 3.10 or newer
- Gmail account with 2-Step Verification enabled
- Gmail App Password
- Resume PDF
- HR contact CSV

## Setup

1. Clone or open the project folder.

```bash
cd HR_Automation
```

2. Create a virtual environment.

Windows:

```bash
python -m venv venv
venv\Scripts\activate
```

macOS/Linux:

```bash
python -m venv venv
source venv/bin/activate
```

3. Install dependencies.

```bash
pip install -r requirements.txt
```

4. Create your local environment file.

```bash
copy .env.example .env
```

On macOS/Linux:

```bash
cp .env.example .env
```

5. Add your resume PDF.

Place your resume at:

```text
resume/resume.pdf
```

The app validates that the attachment exists, is a PDF, is not empty, and is within the configured size limit.

## Gmail App Password Setup

Gmail does not allow most automation tools to log in with your normal password. Use an App Password instead.

1. Open your Google Account settings.
2. Go to `Security`.
3. Enable `2-Step Verification` if it is not already enabled.
4. Go to `App passwords`.
5. Create a new app password for `Mail`.
6. Copy the generated 16-character password.
7. Paste it into `.env` as `EMAIL_PASSWORD`.

Example `.env` values:

```text
EMAIL_ADDRESS=your_email@gmail.com
EMAIL_PASSWORD=your_16_character_app_password
SENDER_EMAIL=your_email@gmail.com
SENDER_NAME=Your Name

DRY_RUN=true
TEST_MODE=false
TEST_EMAIL=

BATCH_SIZE=10
MIN_DELAY_BETWEEN_EMAILS_SECONDS=45
MAX_DELAY_BETWEEN_EMAILS_SECONDS=120
DELAY_BETWEEN_BATCHES_SECONDS=900
MAX_RETRIES=2
SMTP_MAX_RETRIES=3
SMTP_TIMEOUT_SECONDS=30
DAILY_SEND_LIMIT=50
```

## Example CSV Format

Minimum required columns:

```csv
name,email,company
Priya Sharma,priya.sharma@example.com,Acme Corp
Rahul Mehta,rahul.mehta@example.com,ABC Ltd
```

The app automatically adds tracking columns after a run:

```text
role,status,last_sent_at,attempts,error
```

Sendable statuses:

```text
pending, retry, failed
```

Skipped statuses:

```text
sent, dry_run, opted_out, do_not_contact, invalid
```

## Execution Steps

### 1. Safe Dry Run

Use this first. It simulates sending and updates logs/statuses without contacting SMTP.

```bash
python -m app.main --dry-run --no-delay
```

### 2. Test Mode

Test mode processes one eligible contact and redirects it to a single inbox.

Dry-run test:

```bash
python -m app.main --test-email you@example.com --no-delay
```

Real SMTP test:

```bash
python -m app.main --production --test-email you@example.com
```

### 3. Production Mode

Only run production after reviewing your CSV, resume, delays, and Gmail credentials.

```bash
python -m app.main --production
```

### 4. Scheduled Mode

Runs daily at `09:30` local machine time by default.

```bash
python -m app.scheduler
```

Change the schedule in `app/scheduler.py`.

### 5. Streamlit Dashboard

```bash
streamlit run app/dashboard.py
```

Dashboard capabilities:

- Upload HR CSV
- Upload resume PDF
- Preview personalized emails
- Configure batch size and delays
- Start or stop automation
- Monitor live sending status
- View analytics charts
- Review failed emails

## Logging and Tracking

Runtime logs are written to:

```text
logs/app.log
```

Send events are written to:

```text
data/sent_log.csv
```

Tracked fields include:

- timestamp
- recipient email
- contact name
- company
- status
- delivery status
- sent time
- subject
- content fingerprint
- SMTP attempts
- failure reason

## Security Best Practices

- Never commit `.env` to GitHub.
- Use a Gmail App Password, not your main Google password.
- Keep `DRY_RUN=true` until setup is verified.
- Start with `--test-email` before production.
- Keep daily limits conservative.
- Use realistic delays between emails and batches.
- Do not send to contacts who opted out.
- Review all CSV rows before production sending.
- Rotate your app password if it may have been exposed.
- Follow Gmail limits and applicable email outreach laws.

## Anti-Spam Safeguards

The system includes:

- Duplicate email detection inside the HR CSV
- Sent-log skip protection
- Daily send limit
- Batch size limit
- Random delay between emails
- Delay between batches
- Retry caps
- Invalid email validation
- Opt-out and do-not-contact status skipping
- Personalized subject/body variation

## Troubleshooting

### `ModuleNotFoundError: No module named 'pandas'`

Activate your virtual environment and install dependencies:

```bash
pip install -r requirements.txt
```

### Gmail authentication fails

Check that:

- `EMAIL_ADDRESS` is your Gmail address.
- `EMAIL_PASSWORD` is a Gmail App Password.
- 2-Step Verification is enabled.
- You did not paste spaces into the app password.

### Resume validation fails

Confirm that:

- The file exists at `resume/resume.pdf`.
- The file is a real PDF.
- The file is not empty.
- The file size is below `MAX_ATTACHMENT_MB`.

### Contacts are skipped

Common reasons:

- The email already appears as sent in `data/sent_log.csv`.
- The row status is `sent`, `dry_run`, `invalid`, `opted_out`, or `do_not_contact`.
- The email address is duplicated in the CSV.
- The email format is invalid.

### Streamlit dashboard does not start

Install dependencies and run:

```bash
streamlit run app/dashboard.py
```

If Streamlit is slow to refresh, ensure `watchdog` is installed from `requirements.txt`.

### Emails are not sending in production

Check:

- You used `--production`.
- `DRY_RUN=false` or CLI production mode is enabled.
- Gmail credentials are valid.
- Network access to `smtp.gmail.com:587` is available.
- Your Gmail account has not hit sending limits.

## Future Improvements

- Add a database backend such as SQLite or PostgreSQL
- Add OAuth-based Gmail authentication
- Add unsubscribe link management
- Add contact import from Google Sheets
- Add richer campaign templates
- Add HTML email support
- Add bounce tracking
- Add role/company-specific personalization
- Add unit and integration tests
- Add Docker support
- Add deployment guide for cloud hosting
- Add multi-account sender rotation with strict compliance controls

## Disclaimer

Use this project for respectful, low-volume, consent-aware outreach. Always follow email provider policies, local regulations, and recipient preferences.
