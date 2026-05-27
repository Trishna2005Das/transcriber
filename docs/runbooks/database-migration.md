# Runbook: applying a database migration

Covers both the Phase-1 SQLite store (`sessions.db`) and the Phase-2
Postgres store (`db/migrations/*.sql`). Migrations on `sessions.db` are
auto-applied on `init_db()` — there is no manual step in dev. This page
exists for the Postgres path, which is forward-only and unforgiving.

## Symptoms (when this page is relevant)

- A new file landed under `db/migrations/`.
- You ran `python db/migrate.py status` and see `· ####_*.sql` rows.
- A deploy is failing because the code expects a column the DB doesn't
  have.

## Triage

```bash
# 1. Which migrations are applied vs pending?
DATABASE_URL=... python db/migrate.py status

# 2. What state is the schema_migrations table in?
psql "$DATABASE_URL" -c "SELECT version, applied_at FROM schema_migrations ORDER BY version;"

# 3. Is anyone connected to the DB right now?
psql "$DATABASE_URL" -c "SELECT pid, usename, application_name, query_start, state, query FROM pg_stat_activity WHERE datname = current_database();"
```

## Dev box

```bash
# Bring up the dev stack if it isn't already
docker compose -f docker/docker-compose.yml up -d postgres

# Apply pending migrations
export DATABASE_URL=postgresql://transcriber:transcriber@localhost:5432/transcriber
python db/migrate.py up

# Verify
python db/migrate.py status
DATABASE_URL=... pytest tests/test_tenant_isolation.py
```

## Staging / production

`[OPS]` Cloud + deploy strategy not yet picked (runbook §PRODUCT-1.3).
The shape of the procedure is the same regardless of host:

1. **Take a logical backup before touching anything.**
   ```bash
   pg_dump --format=custom --no-owner --no-privileges \
       "$DATABASE_URL" > "/backups/pre-migration-$(date +%FT%H%M).pgcustom"
   ```
   Copy the file off the database host. A migration that fails halfway
   without a backup is how you lose tenant data.

2. **Drain writes if the migration is destructive.** Look at the SQL —
   `ALTER TABLE … DROP COLUMN`, `ALTER COLUMN … TYPE`, anything that
   takes an `ACCESS EXCLUSIVE` lock. For those, scale ASR and TTS to 0
   replicas first; resume after step 4.

3. **Apply.**
   ```bash
   DATABASE_URL=... python db/migrate.py up
   ```
   The runner wraps each `.sql` file in a transaction. If a file errors
   mid-way, Postgres rolls back the file and `schema_migrations` is not
   marked as applied — re-running is safe.

4. **Verify.**
   ```bash
   # Schema is what we expect
   psql "$DATABASE_URL" -c "\d+ sessions"
   psql "$DATABASE_URL" -c "\d+ messages"

   # RLS policies are present
   psql "$DATABASE_URL" -c "SELECT schemaname, tablename, policyname FROM pg_policies ORDER BY tablename;"

   # Application boots against the new schema
   docker compose pull asr tts
   docker compose up -d asr tts
   ```

5. **Smoke test.** Hit `/metrics` on both services; mint a test key with
   `scripts/manage_keys.py`; run one TTS request and one ASR session.

## Migrating Phase-1 SQLite → Phase-2 Postgres (one-shot)

```bash
# 0. Postgres must already be migrated to 0001_initial_schema.sql
DATABASE_URL=... python db/migrate.py up

# 1. Run the import
SESSIONS_DB=./sessions.db \
DATABASE_URL=... \
DEFAULT_TENANT_SLUG=trishna-dev \
    python scripts/migrate_sqlite_to_postgres.py

# 2. Verify counts match
sqlite3 sessions.db 'SELECT COUNT(*) FROM messages'
psql "$DATABASE_URL" -c "SELECT COUNT(*) FROM messages"

# 3. Archive the SQLite file
mv sessions.db "sessions-archived-$(date +%F).db"
```

The script is **not** idempotent — re-running it will duplicate rows.
Run once, archive the SQLite file immediately, point the app at
Postgres via `DATABASE_URL`.

## Rollback

The migration runner is forward-only by design. To roll back:

1. Restore the logical backup taken in step 1.
   ```bash
   pg_restore --clean --if-exists --no-owner --no-privileges \
       -d "$DATABASE_URL" "/backups/pre-migration-<timestamp>.pgcustom"
   ```
2. Re-deploy the previous container image tag.

If you find yourself wanting a `migrate down` command, that's the
signal to switch to Alembic (called out in `db/migrate.py` docstring).
Don't hand-roll reverse migrations under pressure.

## Backstop

- Lost backup → escalate. Whoever set up the host should have a
  point-in-time recovery (PITR) configured by Phase 2 (`[OPS]`).
- Schema partially applied → manually mark in `schema_migrations` only
  after confirming via `\d+` that the table state matches what the
  migration *should* have produced.
- Capture `pg_stat_activity` + the last 1000 lines of Postgres logs in
  the post-mortem.
