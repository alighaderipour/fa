# DEPLOYMENT

**Version:** Phase 0 v2.6.2 · **Status:** Approved · **Target:** Linux host, Nginx + Gunicorn + MySQL 8.4 + cron

## 1. Runtime topology

- Nginx serves the built Vue SPA at `/` and `/admin/`, proxies `/api/` and `/django-admin/` to Gunicorn, and terminates TLS for the single origin `https://fafashirini.ir` (`www` -> apex 301, Q8a).
- Django 5.2 (Gunicorn workers, no Celery) runs the API, admin, expiry worker and reconciliation command.
- MySQL 8.4 InnoDB stores all state.
- Cron runs two management commands: order expiry and payment reconciliation.

## 2. Settings and environment

| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | required | Secret, environment only |
| `DEBUG` | `false` | Never true in production |
| `ALLOWED_HOSTS` | `fafashirini.ir` | |
| `CSRF_TRUSTED_ORIGINS` | `https://fafashirini.ir` | |
| `DATABASE_URL` | required | `mysql://fa:***@127.0.0.1:3306/fa` |
| `DJANGO_ADMIN_PATH` | `django-admin` | Django Admin mount path (Q9; not a security control) |
| `SESSION_COOKIE_SECURE` | `true` | Q6 |
| `SESSION_COOKIE_HTTPONLY` | `true` | Always |
| `SESSION_COOKIE_SAMESITE` | `Lax` | Host-only, no `Domain` attribute |
| `ZARINPAL_MERCHANT_ID` | required | Secret |
| `ZARINPAL_SANDBOX` | `false` | Sandbox until go-live |
| `ORDER_PAYMENT_WINDOW_MINUTES` | `60` | Expiry window |
| `PAYMENT_MAX_VERIFY_ATTEMPTS` | `5` | Automatic claims |
| `PAYMENT_MAX_MANUAL_RETRIES` | `3` | Manual authorisations |
| `PAYMENT_MAX_CLAIMS_PER_MANUAL_AUTHORIZATION` | `3` | Claims per authorisation |
| `PAYMENT_MAX_LATE_CLAIMS` | `3` | Late claims |
| `PAYMENT_VERIFY_LEASE_SECONDS` | `120` | Claim lease |
| `PAYMENT_AUTHORITY_SAFETY_WINDOW_MINUTES` | `30` | Used while S5 is open |
| `PAYMENT_EXPIRED_RECONCILE_WINDOW_DAYS` | `7` | Class 4 horizon |

`TIME_ZONE = UTC`, `USE_TZ = True`. Secrets are never committed.

## 3. MySQL 8.4 configuration

```ini
[mysqld]
default-storage-engine       = InnoDB
character-set-server         = utf8mb4
collation-server             = utf8mb4_0900_ai_ci
default-time-zone            = '+00:00'
transaction-isolation        = REPEATABLE-READ
sql_mode                     = STRICT_TRANS_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION
innodb_lock_wait_timeout     = 10
innodb_buffer_pool_size      = 2G
log_bin                      = ON
binlog_expire_logs_seconds   = 1209600
max_connections              = 150
```

`REPEATABLE-READ` is why aggregates use locking reads (ARCHITECTURE W9). The low lock-wait timeout surfaces lock-order bugs as errors in tests.

## 4. Initial migration runbook

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
mysql -u root -p -e "CREATE DATABASE fa CHARACTER SET utf8mb4; CREATE USER 'fa'@'localhost' IDENTIFIED BY '...'; GRANT ALL ON fa.* TO 'fa'@'localhost';"
python manage.py migrate --plan     # must show 0001_initial then 0002_triggers
python manage.py migrate
mysql -u fa -p fa -e "SHOW TRIGGERS;"   # exactly T1-T14
python manage.py createsuperuser
python manage.py collectstatic --noinput
```

`0002_triggers` is written idempotently: each trigger is preceded by `DROP TRIGGER IF EXISTS`, so a re-run after a partial failure is safe.

## 5. Partial-DDL recovery

MySQL DDL is not transactional, so a failed migration can leave tables or triggers behind.

1. Diagnose: `python manage.py showmigrations`, `SHOW TABLES`, `SHOW TRIGGERS`.
2. `0001_initial` failed midway, fresh install (no data, v2.6-c): drop and recreate the database, then run `migrate` again.
3. `0001_initial` failed on a database with data: restore the latest backup (section 6) before retrying.
4. `0002_triggers` failed midway: drop all of T1-T14 (`DROP TRIGGER IF EXISTS ...`), re-run `migrate` - the migration is unrecorded and re-executes; its `DROP IF EXISTS` guards make this safe.
5. Never hand-edit `django_migrations`; use `--fake` only after a documented manual repair and record it in the incident log.

## 6. Backup and restore

```bash
mysqldump --single-transaction --triggers --routines --events -u fa -p fa > fa_$(date +%F_%H%M).sql
```

- `--triggers` is mandatory: a dump without T1-T14 violates every append-only guarantee on restore.
- Keep nightly dumps offsite and encrypted; binlogs (PITR) cover the time between dumps.
- Restore drill: create an empty database, load the dump, then `python manage.py migrate --check`, `SHOW TRIGGERS` = 14 rows, and run the counter-equation check. A restore without this drill is not a backup.

## 7. Scheduled commands

```cron
* * * * *  flock -n /tmp/expiry.lock  /srv/fa/.venv/bin/python /srv/fa/manage.py expire_orders        >> /var/log/fa/expiry.log 2>&1
*/5 * * * * flock -n /tmp/reconcile.lock /srv/fa/.venv/bin/python /srv/fa/manage.py payments_reconcile >> /var/log/fa/reconcile.log 2>&1
```

Overlapping runs must never happen (`flock`). Alert on attention events in either log.

## 8. Go-live checklist (Q8b OPEN)

TLS certificate valid; `www` 301 to apex; no `api.` subdomain; `DJANGO_ADMIN_PATH` set; secure cookies observed; staff accounts created; backups + restore drill done; cron active; ZarinPal live credentials; S5 either closed or accepted with the safety window; monitoring and attention alerts delivered.

## 9. Rollback

Code is rolled back by redeploying the previous release. Migrations are forward-only: `0002_triggers` reverses by dropping T1-T14, `0001_initial` reverses by dropping tables - acceptable only together with a database restore from the pre-release backup. Application rollback never runs `migrate` backwards on a live database.
