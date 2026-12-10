# Daily Sales Summary – automated email

Reads daily sales from one Google Sheet per region, checks the data, calculates
daily / week-to-date / month-to-date figures and week-on-week growth, and emails
an HTML summary with two charts to leadership every morning at 8:00 AM IST.

![Sample email](docs/sample-email.png)

> The screenshot is from the included demo with **dummy data**. You can run it
> yourself in two minutes; see [Try the demo](#try-the-demo).

---

## What it does

| Step | Detail |
|---|---|
| **Read** | One Google Sheet per region via the Sheets API, using a service account with **read-only** access. No personal Google passwords. |
| **Check** | Each region is checked for a missing figure for the report day, blank or non-numeric values, duplicate rows, gaps in the month, and sheets that can't be reached. |
| **Calculate** | Daily (yesterday, IST), week-to-date (from Monday), month-to-date, growth vs the same weekday last week, and % of the pro-rated month target. |
| **Highlight** | Regions whose month-to-date is below target are shown in red with a ▼ marker, so they're still readable in dark mode or for colour-blind readers. |
| **Email** | Inline-styled HTML table plus two charts embedded as inline images, so they display in Gmail and Outlook. A plain-text version is included. |
| **Alert** | Data problems → an alert email goes to the ops contact, and the report still goes out with the broken region marked *no data* and left out of totals. Total failure → alert email + non-zero exit, so the Cloud Run failure alert fires. |
| **No duplicates** | A small marker file per sent date means a retry never emails leadership twice. |

When a region is missing data, the report looks like this: [example](docs/sample-email-missing-data.png). Here's the [alert email](docs/sample-alert.html).

---

## Try the demo

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python sample_data/generate_dummy_data.py --end 2026-12-09
python -m sales_report.main --config config.demo.yaml --date 2026-12-09 --dry-run
# open output/report.html in a browser
```

To see the missing-data handling, run the generator with `--break East`, then run the report again.

Run the tests with `python -m pytest -q`.

---

## Project layout

```
sales_report/
  main.py        entry point: read → check → calculate → render → send
  config.py      settings from config.yaml and (optionally) a Config Google Sheet
  sources.py     reads the regional sheets (or CSVs for the demo)
  validate.py    data checks; problems are collected, not crashed on
  metrics.py     all business definitions (daily, WTD, MTD, growth, target)
  charts.py      the two matplotlib charts
  render.py      builds the HTML email and the alert email
  mailer.py      SMTP sending with inline images
  state.py       "already sent" markers (Cloud Storage or local folder)
  templates/report.html   the email layout (inline styles only)
tests/           tests for the calculations and data checks
deploy/deploy.sh one-time Google Cloud setup and redeploy
```

**To change how a figure is calculated**, edit `metrics.py`. The definitions are documented at the top of the file.

---

## Sheet format

Each regional sheet needs a header row with **`Date`** and **`Sales`** columns (other columns are ignored):

| Date | Sales |
|---|---|
| 01/12/2026 | 4,25,000 |
| 02/12/2026 | ₹4,40,500 |

`₹`, commas and spaces in amounts are handled. Set `date_format` in the config to match how dates are typed (for example `%d/%m/%Y`).

Share every regional sheet with the **service account email** as **Viewer**.

---

## Changing recipients and targets

**Option A: Config Google Sheet (recommended, no code or redeploy).**
Create a sheet with two tabs, share it with the service account as Viewer, and set `config_sheet_id` (or the `CONFIG_SHEET_ID` environment variable):

| Regions tab: Region | Sheet ID | Range | Monthly Target |
|---|---|---|---|
| North | 1AbC… | Sales!A:B | 16000000 |

| Recipients tab: Email | Type |
|---|---|
| ceo@company.com | report |
| ops@company.com | alert |

Changes take effect from the next morning's run.

**Option B: `config.yaml`.** Edit the file and redeploy (`./deploy/deploy.sh`).

---

## Hosting: Google Cloud Run Job + Cloud Scheduler

- **Cloud Scheduler** starts the job at `0 8 * * *` in the **Asia/Kolkata** timezone.
- **Cloud Run Job** runs the container once and exits. You pay only for the seconds it runs. A daily job like this normally falls within Google Cloud's free usage tier, but check current pricing for your account.
- The job runs **as the service account**, so no JSON key file is needed in production.
- **Secret Manager** stores the SMTP password or API key.
- **Cloud Storage** holds the tiny "already sent" markers.

### Deploy

1. Copy `config.example.yaml` to `config.yaml` and fill it in.
2. Pick an email provider with SMTP (Brevo, SendGrid, Amazon SES, or a Google Workspace SMTP relay). Verify the sender domain and set up **SPF and DKIM** so the report doesn't go to spam.
3. Run:
   ```bash
   PROJECT_ID=your-project \
   SERVICE_ACCOUNT=sales-report@your-project.iam.gserviceaccount.com \
   SMTP_HOST=smtp-relay.brevo.com SMTP_USER=your-smtp-login \
   ./deploy/deploy.sh
   ```
4. Test straight away: `gcloud run jobs execute daily-sales-report --region asia-south1 --wait`

### Get alerted if the job itself fails

In Cloud Console → **Monitoring → Alerting → Create policy**, choose the metric *Cloud Run Job → Completed executions*, filter `result = failed`, and add an email notification channel. This catches failures that happen before the script can send its own alert, such as a bad deploy.

---

## Day-to-day operations

| Task | How |
|---|---|
| See logs | Cloud Console → Cloud Run → Jobs → `daily-sales-report` → Logs |
| **Re-running a day** (after fixing a sheet) | `gcloud run jobs execute daily-sales-report --region asia-south1 --args="--date,2026-12-09,--force"` |
| Change send time | `SCHEDULE="30 7 * * *" ./deploy/deploy.sh` |
| Pause | Cloud Console → Cloud Scheduler → `daily-sales-report-daily` → Pause |
| Rotate the SMTP key | `printf "NEWKEY" \| gcloud secrets versions add smtp-password --data-file=-` |
| Test locally against real sheets | `gcloud auth application-default login`, then `python -m sales_report.main --dry-run` |

Command-line options: `--date YYYY-MM-DD`, `--dry-run` (write files to `output/`, send nothing), `--force` (resend a date already sent), `--json-logs`.
