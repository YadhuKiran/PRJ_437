# SafeReport Database Architecture & Operations (`DATABASE.md`)

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ reports : "assigned_to"
    users ||--o{ risk_assessments : "override_by"
    users ||--o{ case_events : "actor_id"
    users ||--o{ case_notes : "author_id"
    users ||--o{ case_tasks : "created_by / completed_by"
    users ||--o{ consent_records : "recorded_by"
    users ||--o{ info_requests : "requested_by"
    users ||--o{ referrals : "created_by"

    reports ||--o| risk_assessments : "report_id"
    reports ||--o{ report_fields : "report_id"
    reports ||--o{ report_revisions : "report_id"
    reports ||--o{ info_requests : "report_id"
    reports ||--o{ case_events : "report_id"
    reports ||--o{ case_notes : "report_id"
    reports ||--o{ case_tasks : "report_id"
    reports ||--o{ consent_records : "report_id"
    reports ||--o{ referrals : "report_id"
    reports ||--o{ case_messages : "report_id"

    users {
        int id PK
        string username UK
        string password_hash
        string salt
        string role
        datetime created_at
    }
    reports {
        int id PK
        string case_id UK
        string reporter_type
        encrypted contact
        bool safe_to_call
        bool safe_to_text
        bool safe_to_email
        string best_time
        string location
        string loc_city
        float loc_lat_coarse
        float loc_lon_coarse
        string loc_kind
        encrypted loc_precise
        string incident_date
        encrypted description
        string tracking_passphrase_hash
        string tracking_salt
        string status
        int assigned_to FK
        datetime assigned_at
        datetime first_response_at
        datetime sla_due_at
        string closed_reason
        datetime closed_at
        datetime follow_up_at
        bool reporter_updated
        datetime created_at
    }
    risk_assessments {
        int id PK
        int report_id FK
        int risk_score
        string risk_level
        json abuse_types
        json threat_indicators
        text ai_summary
        bool ai_available
        json jev_answers
        string jev_model
        string jev_source
        int jev_latency_ms
        bool needs_review
        json review_reasons
        bool attention_flag
        bool stale
        string human_override
        text override_reason
        int override_by FK
        datetime override_at
    }
    report_fields {
        int id PK
        int report_id FK
        string field
        encrypted value
        float confidence
        string source
        string status
        int char_start
        int char_end
        datetime created_at
        datetime updated_at
    }
    report_revisions {
        int id PK
        int report_id FK
        string source
        json changed_fields
        encrypted old_values
        encrypted new_values
        datetime created_at
    }
    info_requests {
        int id PK
        int report_id FK
        json requested_fields
        encrypted message
        string status
        int requested_by FK
        datetime created_at
        datetime answered_at
    }
    case_events {
        int id PK
        int report_id FK
        int actor_id FK
        string event_type
        json meta
        datetime created_at
    }
    case_notes {
        int id PK
        int report_id FK
        int author_id FK
        encrypted body
        datetime created_at
    }
    case_tasks {
        int id PK
        int report_id FK
        string title
        string status
        datetime due_at
        int completed_by FK
        datetime completed_at
        int created_by FK
        datetime created_at
    }
    consent_records {
        int id PK
        int report_id FK
        string scope
        string status
        encrypted note
        int recorded_by FK
        datetime recorded_at
    }
    referrals {
        int id PK
        int report_id FK
        string type
        string organization
        string status
        encrypted notes
        int created_by FK
        datetime created_at
        datetime updated_at
    }
    case_messages {
        int id PK
        int report_id FK
        string sender
        encrypted body
        datetime created_at
        datetime read_at
    }
    audit_logs {
        int id PK
        int actor_id
        string actor_role
        string action
        int report_id
        json details
        datetime timestamp
    }
```

## 2. Data Classification

| Table & Field | Classification | Who Can Read |
|---|---|---|
| `reports.description`, `reports.contact`, `reports.loc_precise` | **Encrypted (`EncryptedText` / Fernet)** | Case owner (`case_handler`), `admin`, reporter (with valid Case ID + passphrase) |
| `reports.loc_city`, `loc_lat_coarse`, `loc_lon_coarse`, `loc_kind` | **Plaintext (coarse/city-level only)** | Case owner (`case_handler`), `admin` (never `viewer`) |
| `reports.case_id`, `status`, `assigned_to`, `sla_due_at`, `closed_reason` | **Metadata-only / Plaintext** | All authenticated staff (`admin`, `case_handler`, `viewer`); reporter sees `case_id`, `status`, generic `assigned` boolean |
| `report_fields.value` | **Encrypted (`EncryptedText`)** | Case owner (`case_handler`), `admin` |
| `report_fields.field`, `confidence`, `source`, `status`, `char_start`, `char_end` | **Metadata-only** | Case owner (`case_handler`), `admin` |
| `report_revisions.old_values`, `report_revisions.new_values` | **Encrypted (`EncryptedText`)** | Case owner (`case_handler`), `admin` |
| `info_requests.message` | **Encrypted (`EncryptedText`)** | Case owner (`case_handler`), `admin`, reporter (with passphrase) |
| `case_notes.body` | **Encrypted (`EncryptedText`)** | Case owner (`case_handler`), `admin` |
| `consent_records.note` | **Encrypted (`EncryptedText`)** | Case owner (`case_handler`), `admin` |
| `referrals.notes` | **Encrypted (`EncryptedText`)** | Case owner (`case_handler`), `admin` |
| `case_messages.body` | **Encrypted (`EncryptedText`)** | Case owner (`case_handler`), `admin`, reporter (with passphrase) |
| `case_events.meta`, `audit_logs.details` | **Metadata-only (never narrative/notes/messages/coords)** | `case_events`: owner/`admin`; `audit_logs`: `admin` only |
| `users.password_hash`, `reports.tracking_passphrase_hash` | **Salted PBKDF2-HMAC-SHA256 hash** | Never exposed via API |

## 3. Backup & Restore Procedure (PostgreSQL)

Automated weekly backups are configured in [`.github/workflows/db-backup.yml`](../.github/workflows/db-backup.yml):
1. Runs `pg_dump "$DATABASE_URL"` on Sundays at `02:00 UTC` (or manually via `workflow_dispatch`).
2. Compresses with `gzip` and encrypts with AES-256 (`openssl enc -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE`).
3. Uploads the encrypted `.sql.gz.enc` file as a 30-day GitHub Actions artifact.

To restore into a fresh PostgreSQL database:
```bash
openssl enc -d -aes-256-cbc -pbkdf2 -in backup.sql.gz.enc -out backup.sql.gz -pass env:BACKUP_PASSPHRASE
gunzip backup.sql.gz
psql "$TARGET_DATABASE_URL" < backup.sql
python backend/scripts/db_check.py
```

## 4. Key Management Notes
- **`FIELD_ENCRYPTION_KEY`**: 32-byte URL-safe base64 Fernet key. Must be backed up separately from the database; losing it renders all `fernet:`-prefixed columns unreadable. Required in `ENV=production`.
- **`JWT_SECRET`**: Minimum 32 characters in `ENV=production`. Rotating it invalidates active staff sessions cleanly.

## 5. Retention Policy
- Controlled by `RETENTION_DAYS` (default `0` = disabled in dev; set to e.g. `90` or `365` in production).
- On startup (and via `POST /api/reports/admin/purge-expired`), `purge_expired_closed_reports()` deletes `closed` reports older than `RETENTION_DAYS` along with all child rows (`report_fields`, `case_tasks`, `consent_records`, `info_requests`, `report_revisions`, `case_notes`, `case_messages`, `referrals`, `case_events`, `risk_assessments`) and records a metadata-only `retention_purge` audit event.
