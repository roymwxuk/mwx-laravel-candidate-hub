# Candidate Hub

**Live demo:** <https://candidate-hub.demo.roymwxuk.uk/> ([demo account](#demo-account-password-is-password))

![Demo: uploading a resume PDF and reviewing the AI draft](docs/demo.gif)

A Laravel app that uses an LLM to read semi-structured Japanese resumes (履歴書 / 職務経歴書, PDF) and auto-fill a resume form.
The LLM output is only a draft: it is validated, and a person always checks the pre-filled form against the original PDF, corrects it, and only then confirms it.
Confirmed data then flows into a recruiting workflow (selection stages, interviewer assignment, audit log).

[日本語](README.md)

![CI](https://github.com/roymwxuk/mwx-laravel-candidate-hub/actions/workflows/ci.yml/badge.svg)

## Why this problem

Japanese resumes follow a loosely standard format, but the order of sections and the wording vary from person to person. HR staff re-typing them by hand is a real cost in recruiting. Letting an AI register candidates fully automatically is too risky, because errors slip in, so the design is "the AI writes a draft, a person reviews and confirms it."

**Stack:** Laravel 13 (PHP 8.3+), Blade + Tailwind CSS, queued jobs, SQLite (dev) · Python 3.12 / FastAPI extractor (rule-based mock, Azure OpenAI or Claude structured outputs) · PHPUnit, pytest · GitHub Actions · Docker Compose.

## Features

**Resume auto-fill (core feature)**

| Feature | Description |
| --- | --- |
| AI extraction | Upload a PDF → a queued job runs → the extractor service (rule-based / Azure OpenAI) returns structured JSON |
| Review screen | Original PDF on the left, pre-filled form on the right. Invalid fields are shown as warnings; a person fixes them before confirming |
| Accuracy tracking | On confirmation, the fields the reviewer changed from the AI draft (`corrected_fields`) are recorded |
| Public careers pages | Open roles, job descriptions and an application form at `/jobs`, no login needed. When an applicant uploads a resume the form is auto-filled, and **the applicant reviews and corrects it before submitting**. The application enters document screening already tagged with the role. Consent to the privacy policy is required, and uploads are rate limited per IP |

**Recruiting workflow after registration**

| Feature | Description |
| --- | --- |
| Selection stages | Stage transition rules are enforced (no skipping stages, no moving back mid-process, no changes after an offer). A rejected candidate can be sent back to document screening after a confirmation dialog |
| Roles | Admin / HR / Interviewer. Interviewers only see candidates assigned to them and cannot open the original resume |
| Audit log | Records stage changes, interviewer assignments, and fields corrected from the AI draft |
| User management | Internal tool, so no self sign-up. Admins create accounts |

## Architecture

```mermaid
flowchart LR
    U[HR staff] -->|Upload PDF| L[Laravel app]
    L -->|Dispatch job| Q[(Queue)]
    Q --> J[ExtractResumeJob]
    J -->|multipart + X-Internal-Token| X[Extractor<br/>Python / FastAPI]
    X -->|mock / Azure OpenAI / Claude| X
    J -->|Validated, sanitized draft| DB[(DB)]
    U -->|Review, correct, confirm| L
    L -->|Candidates, work history, audit log| DB
```

- **Laravel**: the core of the domain. Owns candidates, selection stages, permissions, the audit log, and the human review flow.
- **Extractor (`./extractor`)**: a stateless microservice that only does PDF → structured JSON. It stores neither files nor results. The engine (rule-based / Azure OpenAI gpt-6-luna / Claude) is picked with `EXTRACTOR_PROVIDER`.
- Laravel depends only on the `ResumeExtractor` interface, so swapping the extraction engine does not touch domain code.

## Documentation

- [Design](docs/design-en.md): data model and design decisions (three layers of validation, retry policy, personal data, async processing and more)
- [Development and operations](docs/development-en.md): extraction engine settings, benchmark, tests, container images (ECR)
- [ADR 0001](docs/adr/0001-extractor-model-gpt-4.1.md) (Japanese): the extractor model benchmark (gpt-6-luna / gpt-4.1 / Claude Haiku; the default is now gpt-6-luna) ([benchmark charts](docs/adr/0001-extractor-model-gpt-4.1.md#結果のまとめ))

## Setup

### Docker (recommended)

```bash
docker compose up --build
# http://localhost:8000
```

### Local

```bash
composer setup                 # composer install / .env / key:generate / migrate / npm build
php artisan db:seed            # demo data
php artisan serve              # http://localhost:8000
php artisan queue:work         # separate terminal: worker for extraction jobs

cd extractor
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
EXTRACTOR_TOKEN=local-dev-token uvicorn app.main:app --port 8001
```

The default is rule-based extraction (no API key). To extract with Azure OpenAI or Claude, see [Development and operations](docs/development-en.md#extraction-engine-settings).

### Demo account (password is `password`)

| Email | Role |
| --- | --- |
| hr@example.com | HR |

<!-- Not tested yet: move these rows back into the table to show them again (also in resources/views/auth/login.blade.php)
| admin@example.com | Admin |
| interviewer@example.com | Interviewer (assigned to 2 candidates) |
-->

Samples (fictional people): `extractor/tests/fixtures/sample_resume.pdf` (履歴書) and `extractor/tests/fixtures/career_sheet.pdf` (a filled-in キャリアシート)

Data added or changed during a demo can be reset with the "reset demo data" button on the dashboard (admin / HR only) or `php artisan demo:reset`. Only available when `DEMO_MODE=true`.

## Tests

```bash
php artisan test                      # Laravel (Feature / Unit)
cd extractor && pytest                # Extractor
```

How the tests are set up and what CI runs: [Development and operations](docs/development-en.md#tests).

## Possible improvements

- OCR for image-only (scanned) PDFs
- Per-engine accuracy dashboard (aggregating `corrected_fields`)
- Interview evaluation sheets and scoring
- Production setup (MySQL, Redis queue, S3-compatible storage, Horizon)

## AI usage

Built in November 2026 while learning Laravel (my day-to-day stack is Node.js / Go).
I used Claude Code for implementation, but made the design decisions myself (data model, review flow, validation strategy, permission design) and reviewed and tested all of the code.
