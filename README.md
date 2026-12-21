# Krikbuzz Live

Krikbuzz Live is a cricket match centre for AccioJob’s Round 2 Full Stack Developer challenge. Batch 1 provides the match-centre shell and fan and admin authentication. The public page shows an empty match state while live coverage is pending.

- `backend/app/` contains the FastAPI routes, authentication, PostgreSQL model and admin CLI. It uses Python 3.13, SQLAlchemy, Psycopg, Pydantic Settings, PyJWT and Argon2.
- `backend/alembic/` contains the PostgreSQL migrations. `backend/tests/` contains the Pytest suite.
- `frontend/` is the React and TypeScript client, built with Vite, Tailwind, Lucide and React Router. Frontend tests use Vitest and Testing Library.

## Local setup

Run these commands from Windows CMD at the repository root. The Batch 1 workspace already has the virtual environment and dependencies installed.

```cmd
"C:\Users\SMART\AppData\Local\Programs\Python\Python313\python.exe" -m venv venv
venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend ci
```

### PostgreSQL setup

Connect with an existing PostgreSQL administrator. Substitute its role name if it differs from `postgres` and enter its current password when prompted.

```cmd
"C:\Program Files\PostgreSQL\18\bin\psql.exe" -X -h localhost -p 5432 -U postgres -d postgres -W
```

In `psql`, check the dedicated names first.

```sql
\set ON_ERROR_STOP on
SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = 'krikbuzz_app';
SELECT datname, pg_get_userbyid(datdba) AS owner FROM pg_database WHERE datname IN ('krikbuzz_live', 'krikbuzz_live_test');
```

If the role query returns no rows, create the role and set its initial password using the hidden prompts. Use a unique password from your password manager. For an existing role, use its current password. Continue only if it has login rights and the three admin privilege flags shown above are false. If either existing database has a different owner, have the PostgreSQL administrator verify its ownership and purpose before proceeding.

```sql
CREATE ROLE krikbuzz_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\password krikbuzz_app
```

Create any missing dedicated databases. The query limits both creation and the access change to missing names.

```sql
SELECT format('CREATE DATABASE %I OWNER krikbuzz_app', name),
       format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC', name)
FROM (VALUES ('krikbuzz_live'), ('krikbuzz_live_test')) AS wanted(name)
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = wanted.name)
\gexec
\q
```

From CMD at the repository root, create the ignored `.env` using the app role password. This prompts without echo, URL-encodes the password in both database URLs, generates the JWT secret locally, and refuses to overwrite an existing file.

```cmd
venv\Scripts\python.exe -c "from getpass import getpass, GetPassWarning; from pathlib import Path; from secrets import token_urlsafe; from urllib.parse import quote; import warnings; p=Path('.env'); p.exists() and exit('.env already exists'); warnings.simplefilter('error', GetPassWarning); password=getpass('krikbuzz_app password: '); password or exit('A password is required'); url='postgresql+psycopg://krikbuzz_app:'+quote(password,safe='')+'@localhost:5432/'; template=Path('.env.example').read_text(encoding='utf-8'); config=template.replace('postgresql+psycopg://krikbuzz_app:REPLACE_ME@localhost:5432/',url,1).replace('JWT_SECRET=\n','JWT_SECRET='+token_urlsafe(48)+'\n',1).replace('TEST_DATABASE_URL=\n','TEST_DATABASE_URL='+url+'krikbuzz_live_test\n',1); p.open('x',encoding='utf-8').write(config)"
```

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://krikbuzz_app:<password>@localhost:5432/krikbuzz_live` |
| `TEST_DATABASE_URL` | Same format with database `krikbuzz_live_test`. Leave blank to skip database integration tests. |
| `JWT_SECRET` | Random signing secret. The setup command generates it locally. |
| `JWT_TTL_MINUTES` | Access token lifetime, 60 minutes by default. |
| `CORS_ORIGINS` | JSON array of permitted HTTP(S) origins. Use `[]` for a same-origin setup. |

Apply the app database migration, confirm its head is present, and check connectivity to the test database with the configured role.

```cmd
venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
venv\Scripts\python.exe -m alembic -c backend\alembic.ini current --check-heads
venv\Scripts\python.exe -c "from dotenv import dotenv_values; from psycopg import connect; url=dotenv_values('.env')['TEST_DATABASE_URL'].replace('postgresql+psycopg://','postgresql://',1); db=connect(url,connect_timeout=5); assert db.execute('SELECT current_database(), current_user').fetchone()==('krikbuzz_live_test','krikbuzz_app'); db.close(); print('krikbuzz_live_test connection OK')"
```

### Run the app

Start the API and frontend in separate CMD windows at the repository root.

```cmd
venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --app-dir backend --reload --reload-dir backend --host 127.0.0.1 --port 8000
```

```cmd
npm --prefix frontend run dev
```

```cmd
start "" http://localhost:5173
```

Vite forwards `/api` to FastAPI at `http://127.0.0.1:8000`. The liveness endpoint `GET /api/health` returns `{"status":"ok"}`. Signup, login and session restoration use `/api/auth/signup`, `/api/auth/login` and `/api/auth/me`.

### Create an administrator

After migrating, run this in an interactive terminal and enter a 12–128 character password at the hidden prompts. Use an email address without an existing account. Public signup creates fans.

```cmd
pushd backend
..\venv\Scripts\python.exe -m app.admin --email admin@example.com --name "Match Administrator"
popd
```

### Validate

```cmd
venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -q
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

When configured, the integration suite verifies the dedicated database and role before migrating. It creates uniquely named test accounts in `krikbuzz_live_test`.

## Technical walkthrough

- Signup validates input, trims names, normalizes emails and hashes passwords with Argon2id. PostgreSQL’s unique email constraint resolves races between concurrent signups. The public response uses an explicit user schema.
- Login verifies the hash and returns a signed, expiring JWT. Protected requests verify the token and fetch the user and role from PostgreSQL. Future admin routes can reuse `require_admin`.
- React stores the Bearer token in per-tab `sessionStorage` so a reload can restore the session with `/api/auth/me`. Logout clears the browser’s copy. Browser scripts can read this storage, so an XSS bug could expose the token until it expires. Serve production traffic over HTTPS and minimize script exposure.
- API calls use relative `/api` URLs. A future same-origin release can serve Vite’s built files through FastAPI and add an SPA fallback after the API routes. Live match coverage is scheduled for later batches.
