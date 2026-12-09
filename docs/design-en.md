# Design

[← README](../README-en.md) · [日本語](design.md)

## Data model

```mermaid
erDiagram
    positions ||--o{ candidates : "applied for"
    users ||--o{ resume_documents : "uploads / confirms"
    users ||--o{ candidates : creates
    users }o--o{ candidates : "interviews (candidate_interviewer)"
    candidates ||--o{ work_histories : has
    candidates ||--o| resume_documents : "created from"
    candidates ||--o{ audit_logs : has
    users ||--o{ audit_logs : performs

    users { string role "admin / hr / interviewer" }
    positions { string title }
    resume_documents {
        string source "staff / application"
        string status "uploaded / processing / extracted / failed / confirmed"
        json extracted_data "sanitized draft"
        json warnings "items to review"
        json raw_response "raw extractor response (for audit)"
        bigint confirmed_by FK "who confirmed the draft"
    }
    candidates {
        bigint position_id FK "position applied for"
        string stage "document_screening ... offer / rejected"
    }
    work_histories { string started_on "YYYY-MM" }
    audit_logs { string action  json properties }
```

- `resume_documents.source`: `staff` means HR uploaded it in 履歴書取込 (HR reviews the draft); `application` means an applicant uploaded it on the public careers page (the applicant reviews it).
- On delete: deleting a candidate also deletes their work history, interviewer assignments and audit logs, and only unlinks their resume. Deleting a position or user sets the reference to `null`, so candidates and audit logs are kept.
- The candidate's profile columns (address, education, preferences and so on, about 25) are left out of the diagram.

## Design decisions

1. **LLM output is only a draft: validate it, then a person confirms it**
   Nothing extracted reaches the candidate tables without human confirmation: HR confirms drafts in `ConfirmResume`, and applicants confirm their own auto-filled drafts on the public form in `SubmitApplication`. On the public pages an applicant can only reach their own upload (its id lives in the session, never the URL).
2. **Three layers of validation**
   Azure OpenAI Structured Outputs (schema enforced) → Pydantic → Laravel `ExtractionResult`.
   A broken response envelope fails the job; a broken **individual field** (email format, year-month, etc.) is dropped and surfaced as a warning on screen, so one bad value does not discard a useful draft.
3. **Separate retryable from non-retryable failures**
   Timeouts and 5xx are transient and retried by the queue. Schema violations and unreadable PDFs give the same result on the same input, so they fail immediately, avoiding pointless retries (and LLM cost).
4. **Make AI quality measurable**
   On confirmation, the fields the reviewer corrected from the AI draft (`corrected_fields`) go into the audit log, giving a cheap accuracy signal when comparing extraction engines.
5. **Personal data handling**
   Resumes are stored on a private disk and served only through permission-checked routes. Interviewers cannot access originals. The extractor stores no files and never logs resume text, even in errors. Service-to-service calls authenticate with a shared token.
   - A draft that has not been confirmed yet (awaiting review or parse failed) can be deleted; this removes the file as well as the database row. The audit log leaves out the file name, as it often contains the person's name.
   - Gender is optional and self-reported only (blank allowed), as it is on the standard Japanese resume form.
   - The HR note (備考) and referral source are internal only and cannot be set through the public application form.
6. **Stage transitions are enforced in the domain**
   The `Stage` enum defines the allowed transitions, and `Candidate::transitionTo()` validates the move and writes the audit log in one transaction.
7. **Year-months are stored as `YYYY-MM` strings**
   Work history on a resume only has month precision, so the app avoids inventing a day that does not exist.
8. **Resume parsing runs asynchronously on a job queue**
   AI extraction takes 10–60 seconds, so it does not run inside the upload request. The upload only stores the file, dispatches `ExtractResumeJob` and responds right away; a queue worker calls the extractor. The page polls `resumes/{id}/status` and refreshes automatically when done.
   - Avoids browser timeouts and tied-up web processes; the upload itself succeeds even if the extractor is slow or down.
   - Transient failures are retried automatically with `--tries=3 --backoff=10`; anything that finally fails is marked "parse failed" and a person can re-run it (see 3).
   - State is managed by the `ResumeStatus` state machine (queued → processing → awaiting review / parse failed), so a duplicate job run cannot overwrite a draft that was already confirmed.
   - The demo uses the `database` queue driver (SQLite `jobs` table); it can be switched to Redis or SQS without code changes.
   - Note: `queue:work` keeps the code it booted with in memory, so run `php artisan queue:restart` after a deploy (use `queue:listen` during development).
9. **PDF text is rebuilt from character positions**
   Most Japanese resumes are forms and tables, and in many exported PDFs the printed labels (氏名, 性別, 会社名 …) and the typed values are separate layers. Reading in stream order puts every label first and every value at the end, so the LLM can no longer tell which value belongs to which label. `extractor/app/pdf.py` uses pdfplumber to rebuild lines from character coordinates instead, so each value stays on (or just below) the line of its label and each table row keeps its cells in column order.
   - `layout=True` is not used: it also widens spaces inside values (架空 太郎 → 架空    太郎).
   - NFKC normalization folds lookalike characters that some fonts emit (⽣年⽉⽇ → 生年月日, full-width digits).
10. **The extraction model is chosen by benchmark**
   Two fictional resumes with hand-written answers (`extractor/eval/cases`) score each engine field by field and time it (`extractor/scripts/eval_extractors.py`). gpt-4.1 was briefly the default (the same accuracy as gpt-6-luna at about a third of the time); the default is now back to **gpt-6-luna** (low reasoning). Claude Haiku 5.5 was also compared; it missed one end date on the table-form career sheet. Details in [ADR 0001](adr/0001-extractor-model-gpt-4.1.md) (Japanese; [charts](adr/0001-extractor-model-gpt-4.1.md#結果のまとめ)). With only two samples, the numbers are indicative.
