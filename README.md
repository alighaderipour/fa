# fafashirini.ir

Backend foundation for the fafashirini.ir bakery/confectionery shop.

**Architecture (approved, Phase 0 v2.6.2):** see `docs/`.
- Django 5.2 REST API + MySQL 8.4 / InnoDB.
- Vue 3 SPA + Vite (frontend/dev), Nginx (production).
- Session authentication with CSRF (Q6). Single origin `https://fafashirini.ir` (Q8a).
- ZarinPal is the only payment gateway (BR-02). Payment, order, inventory and production business logic are **not** implemented in Phase 1A.

## Directory layout

```
backend/   Django project (config, apps/accounts, apps/health, tests)
frontend/  Vue 3 + Vite SPA (Composition API, JavaScript)
docs/      Approved Phase 0 specification (do not modify)
```

## Local development

### Prerequisites

- Python 3.14 (verified working with Django 5.2.20).
- MySQL 8.4 - the local MySQL 9.3 service is **not** used for this project.

Option A (recommended): MySQL 8.4 in Docker, bound to `127.0.0.1:3307`.

```powershell
docker volume create fa_mysql_data
docker run --name fa-mysql-dev -d `
  -e MYSQL_ROOT_PASSWORD=root-dev-only `
  -e MYSQL_DATABASE=fa `
  -e MYSQL_USER=fa_dev `
  -e MYSQL_PASSWORD=fa-dev-only `
  -p 127.0.0.1:3307:3306 `
  -v fa_mysql_data:/var/lib/mysql `
  mysql:8.4
```

If Docker is unavailable, install MySQL 8.4 locally on port 3307 with the same database/user/password and grant:

```sql
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES, DROP, TRIGGER ON fa.* TO 'fa_dev'@'%';
GRANT ALL PRIVILEGES ON `test_fa`.* TO 'fa_dev'@'%';
```

The `fa_dev` user must not receive global `CREATE`/`DROP` database privileges.

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version        # expect Python 3.14.6
Copy-Item .env.example .env
# edit backend/.env if needed (DATABASE_URL=mysql://fa_dev:fa-dev-only@127.0.0.1:3307/fa)
python -m pip install --upgrade pip
python -m pip install -r requirements/dev.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

### Frontend

```powershell
cd frontend
npm install
npm run dev   # http://localhost:5173; proxies /api and /django-admin to http://127.0.0.1:8000
```

Open http://localhost:5173 - the home view shows the Django health status fetched through the proxy.

### Production

Production dependencies are locked in `backend/requirements/lock-linux-prod.txt`, generated inside the Linux runtime (never from a Windows freeze). Building the production image requires MySQL client build dependencies for `mysqlclient` (e.g. Debian/Ubuntu: `build-essential pkg-config default-libmysqlclient-dev`) unless a prebuilt wheel is used.

Django never serves the Vue application:

- Nginx serves `frontend/dist` at `/` (and `/admin/` as the Vue staff dashboard).
- Nginx proxies `/api/` and `/django-admin/` to Gunicorn.
- Vite dev server is used only in development; `vite.config.js` configures the equivalent proxy.

Django Admin static files at `/django-admin/` are handled by Django's `collectstatic` output served by Nginx (not compiled by Vite).

### Tests

Backend tests run **against MySQL 8.4, never SQLite**:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
python manage.py check --settings=config.settings.development
python manage.py check --settings=config.settings.production
python -m pytest
```

Test database: `test_fa` (created and dropped by pytest-django against the `fa_dev` credentials above).

### Security

- `backend/.env` and `frontend/.env` are ignored by Git; only `.env.example` files are committed.
- Production cookies are Secure, HttpOnly (session), SameSite=Lax and host-only (Q6).
- No secrets are committed.