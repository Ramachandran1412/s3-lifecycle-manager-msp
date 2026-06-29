# S3 Lifecycle Manager (MSP Edition)

Multi-client Flask application for MSPs to manage S3 lifecycle policies across customer AWS accounts. Built for service providers who need a single pane of glass, audit trail, and safe rule application with preview.

## Features

- **Multi-client management** — onboard each customer with cross-account IAM role assumption or AWS CLI profile
- **Per-client bucket view** — list buckets, regions, existing lifecycle rules, and optional CloudWatch size metrics
- **Reusable rule templates** — system defaults plus custom templates stored in the database
- **Preview before apply** — see before/after JSON and which rules are added, removed, or preserved
- **Bulk operations** — apply templates to multiple buckets at once
- **Audit log** — every client change, connection test, and lifecycle apply is recorded
- **MSP authentication** — simple admin login for internal operator access

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env — set MSP_ADMIN_PASSWORD and SECRET_KEY

python run.py
```

Open **http://127.0.0.1:5001** and sign in with your MSP admin credentials.

## Client onboarding (cross-account role)

For each customer AWS account:

1. Create an IAM role (e.g. `MSP-S3Lifecycle`) with this trust policy:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "AWS": "arn:aws:iam::YOUR_MSP_ACCOUNT:root" },
    "Action": "sts:AssumeRole",
    "Condition": {
      "StringEquals": { "sts:ExternalId": "your-unique-external-id" }
    }
  }]
}
```

2. Attach a policy granting at minimum:

- `s3:ListAllMyBuckets`, `s3:GetBucketLocation`
- `s3:GetBucketLifecycleConfiguration`, `s3:PutBucketLifecycleConfiguration`
- `cloudwatch:ListMetrics`, `cloudwatch:GetMetricStatistics`
- `sts:GetCallerIdentity` (for connection tests)

3. In the app, go to **Clients → Add Client** and enter the role ARN and external ID.

Your MSP operator credentials (the ones running this app) need `sts:AssumeRole` on that client role.

## AWS CLI profile mode

For local development or single-account use, set access mode to **AWS CLI profile** and provide a profile name from `~/.aws/credentials`.

## Bucket metrics

Metrics are loaded on demand via the **Load sizes** button. The app tries:

1. S3 Storage Lens (per-client or global `S3_STORAGE_LENS_CONFIG_ID`)
2. S3 daily CloudWatch metrics (`BucketSizeBytes`, `NumberOfObjects`)

Metrics are daily values and may lag behind current bucket state.

## Project structure

```
app/
  auth.py              # MSP admin login
  config.py            # Environment configuration
  models.py            # Clients, templates, audit log
  routes/              # Dashboard, clients, buckets, admin, audit
  services/            # AWS access, lifecycle logic, metrics
  templates/           # UI
run.py                 # Application entry point
tests/
```

## Running tests

```bash
python -m unittest discover -s tests -v
```

## Legacy single-account app

The original single-file `app.py` is kept for reference. Use `run.py` for the MSP version.

## Production notes

- Set strong `SECRET_KEY` and `MSP_ADMIN_PASSWORD`
- Run behind HTTPS with a reverse proxy (nginx, ALB, etc.)
- Consider PostgreSQL via `DATABASE_URL` instead of SQLite
- Restrict network access to your MSP operator network or VPN
