# SafeReport Cloud PostgreSQL Demo Guide (`DEMO_DB.md`)

## 1. Connecting to Neon or Supabase
1. Create a PostgreSQL database in Neon or Supabase and copy the connection URI.
2. Ensure `sslmode=require` is present:
   ```bash
   export DATABASE_URL="postgresql+psycopg2://user:password@ep-example.us-east-2.aws.neon.tech/safereport?sslmode=require"
   export FIELD_ENCRYPTION_KEY="<your-32-byte-urlsafe-base64-fernet-key>"
   ```
3. Initialize tables, run migrations, and verify:
   ```bash
   cd backend
   python scripts/setup_db.py
   python scripts/db_check.py
   ```
4. Seed the 18-handler demo team (~180 cases) in development:
   ```bash
   DEMO_STAFF_PASSWORD="YourDemoPassword123!" python -m app.seed_team --reset
   ```

---

## 2. Ready-to-Paste SQL Queries (Neon / Supabase SQL Editor)

### 1. Row counts per table
```sql
SELECT 'users' AS tbl, COUNT(*) FROM users
UNION ALL SELECT 'reports', COUNT(*) FROM reports
UNION ALL SELECT 'risk_assessments', COUNT(*) FROM risk_assessments
UNION ALL SELECT 'report_fields', COUNT(*) FROM report_fields
UNION ALL SELECT 'case_events', COUNT(*) FROM case_events
UNION ALL SELECT 'case_tasks', COUNT(*) FROM case_tasks
UNION ALL SELECT 'case_notes', COUNT(*) FROM case_notes
UNION ALL SELECT 'referrals', COUNT(*) FROM referrals
UNION ALL SELECT 'case_messages', COUNT(*) FROM case_messages
UNION ALL SELECT 'audit_logs', COUNT(*) FROM audit_logs;
```

### 2. Cases per staff member (open vs solved)
```sql
SELECT u.username,
       u.is_available,
       COUNT(r.id) FILTER (WHERE r.status IN ('new', 'under_review')) AS open_cases,
       COUNT(r.id) FILTER (WHERE r.status = 'closed') AS solved_cases,
       COUNT(r.id) AS total_cases
FROM users u
LEFT JOIN reports r ON r.assigned_to = u.id
WHERE u.role = 'case_handler'
GROUP BY u.id, u.username, u.is_available
ORDER BY open_cases ASC, solved_cases DESC, u.id ASC;
```

### 3. Status distribution
```sql
SELECT status, COUNT(*) AS count
FROM reports
GROUP BY status
ORDER BY count DESC;
```

### 4. Latest case events
```sql
SELECT ce.id, r.case_id, ce.event_type, ce.meta, ce.created_at
FROM case_events ce
JOIN reports r ON r.id = ce.report_id
ORDER BY ce.id DESC
LIMIT 20;
```

### 5. Auto-assignment events with rule metadata
```sql
SELECT ce.id, r.case_id, u.username AS assigned_to, ce.meta, ce.created_at
FROM case_events ce
JOIN reports r ON r.id = ce.report_id
LEFT JOIN users u ON u.id = r.assigned_to
WHERE ce.event_type = 'auto_assigned'
ORDER BY ce.id DESC
LIMIT 20;
```

### 6. Sample of encrypted narratives (confirming `fernet:` prefix)
```sql
SELECT id, case_id, LEFT(description, 40) AS encrypted_preview, LEFT(contact, 40) AS contact_preview
FROM reports
ORDER BY id DESC
LIMIT 10;
```

### 7. Risk assessments with Jev source and confidence fields
```sql
SELECT ra.report_id, r.case_id, ra.risk_score, ra.risk_level, ra.jev_source, ra.jev_model,
       ra.jev_latency_ms, ra.needs_review, ra.attention_flag, ra.human_override
FROM risk_assessments ra
JOIN reports r ON r.id = ra.report_id
ORDER BY ra.id DESC
LIMIT 20;
```

### 8. Most recent audit logs (confirming zero narrative leakage)
```sql
SELECT id, actor_id, actor_role, action, report_id, details, timestamp
FROM audit_logs
ORDER BY id DESC
LIMIT 25;
```
