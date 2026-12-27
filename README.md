# Krikbuzz Live

Krikbuzz Live is a cricket match centre built for AccioJob’s Round 2 Full Stack Developer challenge. It gives spectators a common scorecard and ball-by-ball feed while giving match administrators a way to publish scores, run synthetic demonstrations and moderate fan chat. The project combines a repeatable cricket scoring engine, persisted match history and a same-origin web interface.

Guests can discover fixtures, filter by schedule and format, and read scores, chat, analytics and commentary. Registered fans can save matches, make predictions before play, view results and rankings, participate in chat and ask match questions. Administrators manage teams and fixtures, score deliveries, control the simulator and review moderation recommendations.

- `backend/app/` contains the FastAPI routes, authentication, PostgreSQL models, cricket engine, WebSocket stream and admin CLI. It uses Python 3.13, SQLAlchemy, Psycopg, Pydantic Settings, PyJWT and Argon2.
- `backend/alembic/` contains the PostgreSQL migrations. `backend/tests/` contains the Pytest suite.
- `frontend/` is the React and TypeScript client, built with Vite, Tailwind, Lucide and React Router. Frontend tests use Vitest and Testing Library.
- `compose.yaml` starts Caddy, FastAPI, a migration job and PostgreSQL. `deploy/` contains the PostgreSQL initialization for new volumes.

[Public source](https://github.com/Sarthak-S-2005/Krikbuzz-Live) | [Release evidence and owner launch steps](docs/batch-8-release-acceptance.md) | [20-minute AI walkthrough](docs/competition-walkthrough.md)

**Evaluator quick start.** Open `/matches/demo` on the deployed origin once the hosted checks pass. Guests can watch immediately. Sign up for a fan account to predict, chat and ask ?What is the current score?? The demo simulates five overs a side. Public acceptance is pending. The latest local 50-client run delivered 300/300 observations in order with p95 110 ms. Free Groq capacity covers a fraction of deliveries. Grounded local commentary fills the gaps.

## Competition demo and test login

Choose **Watch the live demo** on Match Centre or open [the demo](http://127.0.0.1:5173/matches/demo). The exact public ID is `demo`. The simulated competition scorer starts with the API, targets a delivery every two seconds and starts a fresh five-over-per-side fixture after the result. Existing fixtures keep their configured length, including a two-over game already in progress. The public cursor continues across fixtures.

Guests can follow the scoreboard, commentary, chat and standings. Use **Sign up** with a unique address and a disposable 12–128 character password for a fan account. For local QA, an unused address under `example.com` works. Sign in from a second browser session to check replay and chat. Use a separate private account for administration. The CLI below prompts for its password. Keep all passwords and tokens out of screenshots and source control.

See the [architecture](ARCHITECTURE.md) and [acceptance report](docs/batch-7ef-final-acceptance.md) for evidence, provider limits and deployment prerequisites.

### Official competition API

Replace `{id}` with `demo` or a local match UUID. Send JSON with `Content-Type: application/json`. Protected calls use `Authorization: Bearer <token>`. The external cricket cache uses its own fixture IDs and routes.

| Method and route | Input and result |
| --- | --- |
| `GET /api/health` | Public. Returns `{"status":"ok"}`. |
| `POST /api/auth/signup` | Send `name`, `email` and `password` for a fan account. Returns `token` and `user`. |
| `POST /api/auth/login` | Send `email` and `password`. Returns `token` and `user`. |
| `GET /api/matches` | Public array with the competition fixture listed as `id: "demo"`. |
| `GET /api/matches/{id}/balls?since=0` | Returns `{"balls":[...]}` in ascending order through the committed head at request time. |
| `WS /ws?matchId=demo&since=0` | Each delivery includes `type: "ball"`, an increasing integer `seq`, `innings`, `over`, `ball`, runs, extras, legality and score. |
| `POST /api/matches/{id}/predictions` | Fan. Example `{"innings":2,"over":2,"bucket":"6-10"}`. Innings and overs start at 1. Choose `0-5`, `6-10` or `11+`. |
| `GET /api/matches/{id}/leaderboard` | Public ranked points in `leaderboard` and `has_more`. Page with `limit` and `offset`. |
| `POST /api/matches/{id}/chat` | Fan. Send `{"text":"That was well bowled."}`. The original `body` and optional `submission_id` also work. |
| `POST /api/matches/{id}/ask` | Signed-in user. Send `{"question":"What is the current score?"}` for `{"answer":"..."}`. The UI uses `/ask/details` for source and sequence. |
| `POST /api/matches/{id}/simulate` | Admin. An empty request starts an eligible match. On `demo` this reports the automatic scorer. Ordinary fixtures also accept simulator controls. |

Read `GET /api/matches/demo` for `current_match_id` and the latest `seq`. Subscribe with that cursor to follow new balls. On reconnect use the last applied **ball seq**. Omitting `since` starts at the head. Zero requests every retained delivery. State changes can leave gaps. Ignore heartbeats and refresh the standings on a `leaderboard` frame. The scorecard's original `sequence` is local to the fixture.

The first delivery locks an over, including a wide or no-ball. Runs include extras. An exact prediction earns 10 points, an adjacent one 3 and the far bucket 0. A repeat of the same prediction before lock is safe. Switching buckets returns HTTP 409. Each demo fixture has its own rankings. Use the fixture UUID to revisit its standings after rollover. Winner picks use the original separate leaderboard.

### Status, AI usage and limits

M1–M5 have local contract and integration evidence. M6 has local and mocked evidence. M7 has focused desktop and mobile coverage. G2 innings reports cover batting, bowling and a delivery highlight or legal-ball count. Multi-instance scaling, push, voice and PWA support remain deferred.

During Batch 7E/7F, OpenAI Codex assisted with the contract audit, implementation, tests and documentation. The app ran with `AI_PROVIDERS=local`. Grounded templates, deterministic analytics and rule-based moderation supplied the observed results. Synthetic provider responses exercised the adapters and failure paths. The [7G.7 application check](docs/batch-7g-live-acceptance.md) later observed Groq-assisted question routing. A subsequent provider error and the remote commentary and moderation results still need confirmation. The coding assistant operates separately from runtime cricket intelligence.

Production defaults keep `CRICKET_PROVIDER=disabled`, `CRICKET_SYNC_ENABLED=false` and `CRICKET_ADVANCED_FEEDS=[]`. The private cache and discovery pages remain available subject to freshness checks. Verify public display rights before enabling synchronization. Review database growth and replay cost regularly. The continuously scored demo retains every cycle.

See [Batch 7G stabilization](docs/batch-7g-stabilization.md) for the acceptance evidence, quota limits and release checklist.

## Local setup

Run these commands from Windows CMD at the repository root with Python 3.13, Node.js 24 or newer and PostgreSQL available.

```cmd
py -3.13 -m venv venv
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
| `COMPETITION_DEMO_ENABLED` | Defaults to `true`. Disable for isolated fixture tests. |
| `APP_ENV` | Defaults to `development`. The Compose backend uses `production`. |
| `DATABASE_URL` | `postgresql+psycopg://krikbuzz_app:<password>@localhost:5432/krikbuzz_live` |
| `TEST_DATABASE_URL` | Same format with database `krikbuzz_live_test`. Leave blank to skip database integration tests. |
| `JWT_SECRET` | Random signing secret. The setup command generates it locally. |
| `JWT_TTL_MINUTES` | Access token lifetime, 60 minutes by default. |
| `CORS_ORIGINS` | JSON array of permitted HTTP(S) origins. Use `[]` for a same-origin setup. |

Apply the app database migration and confirm that its revision is current. Revision `0002` adds the cricket tables after `0001`. Revisions `0003` and `0004` add fan engagement and cricket intelligence. Revision `0005` adds match favorites. Revisions 0006 and 0007 add the CricketData cache. Revision 0008 adds demo cycles and over predictions. Revision 0009 adds the persistent AI attempt ledger. The forward migrations preserve existing data. The first command checks the configured test database and role. Validate the isolated downgrade and re-upgrade before applying the forward migration to the application database.

```cmd
venv\Scripts\python.exe -c "from dotenv import dotenv_values; from psycopg import connect; url=dotenv_values('.env')['TEST_DATABASE_URL'].replace('postgresql+psycopg://','postgresql://',1); db=connect(url,connect_timeout=5); assert db.execute('SELECT current_database(), current_user').fetchone()==('krikbuzz_live_test','krikbuzz_app'); db.close(); print('krikbuzz_live_test connection OK')"
venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests\test_matches.py -q -k migration_downgrade_upgrade
venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
venv\Scripts\python.exe -m alembic -c backend\alembic.ini current --check-heads
venv\Scripts\python.exe -m alembic -c backend\alembic.ini check
```

### Run the app

Start the API and frontend in separate CMD windows at the repository root.

```cmd
venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --app-dir backend --ws wsproto --host 127.0.0.1 --port 8000
```

```cmd
npm --prefix frontend run dev
```

```cmd
start "" http://localhost:5173
```

Vite forwards `/api` and upgrades `/ws` connections to FastAPI at `http://127.0.0.1:8000`. The liveness endpoint `GET /api/health` returns `{"status":"ok"}`. The readiness endpoint `GET /api/ready` checks database connectivity, the Alembic head, the AI worker and a recent delivery when the demo is enabled, and returns HTTP 503 when unavailable. Signup, login and session restoration use `/api/auth/signup`, `/api/auth/login` and `/api/auth/me`.

### Create an administrator

After migrating, run this in an interactive terminal and enter a 12–128 character password at the hidden prompts. Use an email address without an existing account. Public signup creates fans.

```cmd
pushd backend
..\venv\Scripts\python.exe -m app.admin --email admin@example.com --name "Match Administrator"
popd
```

## Score a match

1. Log in as an administrator and open **Manage matches**. Add teams with unique 2–6 character codes and 2–11 players in batting order, or use the demo lineups below.
2. Select two teams, a venue, a scheduled start in your local time, a format and an overs limit. Mark synthetic fixtures **Simulated**. The administrator starts play. The scheduled time also serves as an upper bound on the fan prediction deadline.
3. Open the match, choose the toss winner and decision, and select **Start match**. To score manually, select the bowler, runs, extras and any dismissal, then select **Record delivery**. For a run-out, choose the dismissed batter and record crossing on the incomplete run where applicable.
4. At the first innings break select **Start second innings**. The second innings completes automatically when the chasing side reaches the target, is all out or runs out of overs. The public scorecard shows the winner and margin or a tie.
5. To run a synthetic match, choose the delivery interval in seconds and optionally enter a random seed, then select **Start simulator**. **Pause** waits for an in-flight delivery to finish, **Resume** continues the same random sequence, and **Stop** ends the task without changing the recorded score. Starting again uses the current innings and the newly selected seed. The simulator advances the innings and stops after the result. Any match scored by the simulator is marked **Simulated**.

### Demo fixture

From CMD at the repository root, apply the forward migration if needed, then run the explicit demo command.

```cmd
pushd backend
..\venv\Scripts\python.exe -m app.demo
popd
```

The command creates one scheduled, two-over fixture between Harbour Hawks and Summit Strikers with synthetic lineups. Repeating the command returns the same fixture and preserves its score. Select those teams in **Manage matches** to schedule a fresh demo with the same lineups. This optional fixture has its own UUID. The competition demo starts automatically. The seed test runs in a rolled-back transaction on the dedicated test database.

### Browser demo

Open two independent browser sessions at the same public match URL. In the administrator session, start the match and record a boundary. Check that both fans see the same score and ball-by-ball entry. Disconnect one fan, record another ball, and reconnect. The fan should catch up automatically and see a single copy of each entry. Refresh to verify the persisted scorecard, and try opening `/admin` while logged in as a fan.

## REST API

All public routes work without a token. The administrator routes require an existing admin account and a Bearer token.

| Method and route | Behavior |
| --- | --- |
| `GET /api/matches?limit=30&offset=0` | Browse fixtures in descending scheduled order with a stable ID tie-break. |
| `GET /api/matches/{id}` | UUIDs return the match and scorecards with the 40 latest events. The demo alias returns the active UUID and global cursor. |
| `GET /api/matches/{id}/scorecard` | Current match and both innings scorecards. |
| `GET /api/matches/{id}/events?since=0&limit=100` | Event sequences greater than `since`, in ascending order, with `next_since` and `has_more`. The limit is 200. Use `before` in place of `since` to fetch a bounded ascending page immediately preceding a known sequence. |
| `GET /api/admin/teams`, `POST /api/admin/teams` | List lineups or create a team and its ordered players. |
| `POST /api/admin/matches` | Schedule a match from two existing teams. |
| `POST /api/admin/matches/{id}/start` | Accept `toss_winner_id` and `toss_decision` (`bat` or `bowl`). |
| `POST /api/admin/matches/{id}/deliveries` | Score one delivery. Supply a UUID `submission_id` and optionally an `expected_sequence` equal to the score the administrator is viewing. Retry with the same body and ID after an ambiguous response. |
| `POST /api/admin/matches/{id}/innings` | Start innings two after innings one ends. |
| `GET /api/admin/matches/{id}/simulator`, `POST /api/admin/matches/{id}/simulator` | Read status or send an `action` of `start`, `pause`, `resume` or `stop`. Start accepts `interval` (0.05–60 seconds) and an optional `seed`. |

Errors use `{"error":{"code":"…","message":"…"}}`, with `fields` on request-validation errors. A stale expected sequence or reuse of a submission ID with a different body returns a conflict. Development OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

## WebSocket protocol

Connect to `/ws/matches/{id}?since={sequence}` with the last successfully applied sequence. Omit `since` to subscribe from the first snapshot. The stream is public and read-only.

| Frame `type` | Payload and behavior |
| --- | --- |
| `snapshot` | `match_id`, `sequence`, `match` and `recent_events`. The sequence is the snapshot's committed head. With an explicit cursor, the server also sends every event after that cursor. |
| `delivery` or `state` | `match_id`, `sequence`, `event` and `replay`. Frames at or before the handshake head are replay. The server adds `match` when the frame reaches the head of its database read, so the scorecard and sequence agree. |
| `heartbeat` | `match_id` and `sequence` during otherwise idle periods. The sequence is informational. |
| `error` | `match_id`, `code` and `message`. Bad IDs or cursors close with 4400, unknown matches close with 4404, and temporary database failures close with 1011. |

Sequences are contiguous per match across match-start, innings-start and delivery events. An innings break or final result is included in the delivery that caused it. A subscriber registers before the first read. PostgreSQL supplies the ordered history in bounded pages, so writes during the handshake continue into the live feed. Each socket has one wake-up signal, a paged read and a send deadline. Scoring commits independently of socket speed. The browser bootstraps with the REST snapshot, deduplicates events by sequence, applies newer server scorecards only, and reconnects with exponential backoff. The timeline shows the latest deliveries first and can load older pages.

## Cricket rules and scope

- The engine scores two-innings limited-overs fixtures. T20 is capped at 20 overs, ODI at 50, and Custom accepts 1–50. Both teams use the configured innings limit. Team membership doubles as the playing lineup, and batter replacements follow that order. A bowler can be selected at the beginning of an over and cannot bowl consecutive overs.
- Supported batting outcomes are 0, 1, 2, 3, 4 and 6. Four and six off the bat are recorded as boundaries. Wides and no-balls incur a one-run penalty and repeat the legal ball position. A no-ball may include bat runs. The engine supports 1–4 byes or leg-byes on legal balls and up to five wide runs including the penalty. Batter balls faced include no-balls and exclude wides. The bowler concedes bat runs, wides and no-ball penalties. The scorecard tracks legal balls, runs, wickets, wides and no-balls for each bowler.
- A no-ball makes the next legal delivery a free hit. Supported dismissals are bowled, caught, LBW, stumped, hit wicket and run out. Run-outs may include up to three completed runs and any delivery penalty. They can dismiss either batter and are excluded from the bowler's wicket count. During a free hit or on a no-ball, run out is the supported dismissal. Ordinary wides also allow stumped and hit wicket.
- The innings ends when the legal-ball limit or all-out threshold is reached. A chase stops at the first winning run and credits the full allowance for a winning boundary when applicable. A level score at the end of a chase is a tie. Run rates use legal balls. Overs such as `5.4` mean five completed overs and four legal balls.
- Simplifications include fixed lineups, automatic batting order, and no per-bowler quotas, substitutions, retirements, no-ball-plus-byes, overthrows, penalty-run awards, abandoned matches, DLS, Super Overs or score corrections. Format tags use a common scoring subset. [MCC Laws of Cricket](https://lawsofcricket.lords.org/)

## Architecture and walkthrough

- `app/services/scoring.py` applies the cricket rules to validated inputs. `app/services/matches.py` loads the match and prepares the innings scorecard, sequence and factual event for the caller to commit in one transaction. Replaying the stored inputs through the engine reproduces the scorecard. Run out, illegal-ball status, positions and player identities are available as structured fields.
- The database keeps teams, ordered players, matches and innings relational. Innings store the current figures as JSONB. Events have a composite primary key on match and sequence, foreign keys to the relevant innings and players, and a unique per-match submission ID. PostgreSQL locks the match row before validating a write and allocating the next sequence. Readers assembling a snapshot hold a shared lock for the duration of the read.
- After commit, the API or simulator wakes subscribers. The stream reads PostgreSQL rather than relying on the notification as an event log. Demonstrate reconnecting with an older cursor and inspect the resulting frames to show how a score can be replayed after a process restart.
- The asyncio simulator uses the same delivery service as manual scoring. Each live match has at most one task in a process. A seed reproduces delivery choices from the same starting position when there are no interleaved manual changes. Shutdown drains in-flight work and stops the tasks.
- Batch 1 account creation, session restoration and login retain the existing Argon2id and JWT flows. The authenticated user and role are fetched from PostgreSQL on protected requests. Every admin route uses `require_admin`. The frontend role guard keeps management screens out of the fan workflow.
- For the walkthrough, follow a manual delivery from the administrator form to the match-row lock, committed event and innings update, then through two browser clients. Finish by pulling the event history and comparing it with the scorecard.

| Migration | Data |
| --- | --- |
| `0001` | Users, normalized unique emails and roles |
| `0002` | Teams, players, matches, innings and sequenced match events |
| `0003` | Predictions, chat messages and moderation actions |
| `0004` | Durable commentary, summary and advisory moderation work |
| `0005` | Per-account match favorites |
| `0006` | External fixtures, budget and sync state |
| `0007` | Cached external fixture details |
| `0008` | Durable competition cycles and per-over predictions |
| `0009` | Per-provider AI attempt reservations and rolling budgets |

## Testing

```cmd
venv\Scripts\python.exe -m pip check
npm --prefix frontend ls --all
npm --prefix frontend audit
venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -q
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

The backend suite runs scoring, authentication, PostgreSQL, authorization, WebSocket and simulator checks. Integration tests verify the dedicated `krikbuzz_live_test` database and `krikbuzz_app` role before migrating or cleaning up tagged fixtures. Migration reversal is tested only there, in a rolled-back transaction. A blank test URL skips tests that need PostgreSQL. Use `-m postgres` to select tests marked for PostgreSQL.

## Deployment

### Render Free with Neon Free

Use the root [Blueprint](render.yaml) and [launch checklist](docs/batch-8-release-acceptance.md#owner-launch-checklist). The root Dockerfile builds the React app and packages only its static output with the API. Render supplies PORT, hostname, TLS and WebSocket upgrades. Set DATABASE_URL and JWT_SECRET privately. Direct Neon URLs require TLS. The entry point selects psycopg, verifies the server certificate, migrates to head and starts one Uvicorn worker. Probe /api/ready. Sleep, compute, egress and storage limits put continuous availability at risk.

### Compose and Caddy


Docker Compose builds the Vite frontend with `npm ci` and serves the static files through Caddy. Caddy terminates TLS, serves the SPA and forwards `/api` and `/ws` on the same origin. FastAPI runs as a non-root container user with one Uvicorn worker using `wsproto`. The only published ports belong to Caddy. The API trusts forwarded headers from Caddy's configured network address. PostgreSQL 18 data and Caddy's TLS data are in named volumes. The PostgreSQL bootstrap creates a dedicated application database and a role without server-wide administrative privileges.

### Start a local deployment

Install Docker Engine or Docker Desktop with the Compose plugin and confirm ports 80 and 443 are free. From Windows CMD at the repository root, generate the ignored settings file. The command refuses to overwrite an existing file. On Linux, use `python3` in place of `venv\Scripts\python.exe`.

```cmd
venv\Scripts\python.exe -c "from pathlib import Path; from secrets import token_urlsafe; lines=Path('.env.production.example').read_text(encoding='utf-8').splitlines(); keys={'POSTGRES_PASSWORD','APP_DB_PASSWORD','JWT_SECRET'}; Path('.env.production').open('x',encoding='utf-8').write('\n'.join(line+token_urlsafe(48) if line.partition('=')[0] in keys else line for line in lines)+'\n')"
docker compose --env-file .env.production config --quiet
docker compose --env-file .env.production up -d --build
docker compose --env-file .env.production ps -a
docker compose --env-file .env.production logs migrate
```

The startup order is PostgreSQL health, successful `alembic upgrade head`, API readiness and then Caddy. The local sample uses `https://localhost` and binds the published ports to loopback. Caddy issues a certificate from its local CA. Pass the public CA certificate to curl and add it to your local user's trust store if you want to use the browser. Keep Caddy's CA private key in its TLS volume.

```cmd
docker compose --env-file .env.production cp web:/data/caddy/pki/authorities/local/root.crt krikbuzz-local-ca.crt
curl.exe --cacert krikbuzz-local-ca.crt https://localhost/api/health
curl.exe --cacert krikbuzz-local-ca.crt https://localhost/api/ready
certutil -user -addstore Root krikbuzz-local-ca.crt
start "" https://localhost
```

For an authorized public deployment, set `PUBLIC_ORIGIN` to the canonical `https://` domain without a trailing slash, bind `WEB_BIND` to the intended host interface and make TCP ports 80 and 443 reachable. Point DNS at the host so Caddy can provision and renew a certificate. Use the canonical hostname in links and health checks. Keep `CORS_ORIGINS=[]` for the same-origin deployment. If the Docker subnet conflicts with an existing network, set `EDGE_SUBNET` and an `EDGE_PROXY_IP` inside it together. The baseline assumes Caddy faces clients directly. An additional proxy or CDN requires an explicit trusted-proxy configuration at Caddy. [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)

Keep the three generated secrets independent. Use a URL-safe `APP_DB_PASSWORD` because Compose builds the connection URL from it. The database initialization script runs on a fresh volume. Updating the environment file alone leaves existing PostgreSQL passwords in place. Rotate them through PostgreSQL and the deployment configuration together. A JWT secret change invalidates outstanding tokens.

### Administrator, demo and upgrades

```cmd
docker compose --env-file .env.production exec api python -m app.admin --email admin@example.com --name "Match Administrator"
docker compose --env-file .env.production exec api python -m app.demo
docker compose --env-file .env.production exec api python -m alembic current --check-heads
docker compose --env-file .env.production exec api python -m alembic check
```

The administrator command prompts twice for a hidden password and refuses an existing email address. The demo seed is optional and creates a reusable simulated fixture. To also demonstrate fan predictions, schedule a new match with those teams and a future start time.

Back up before an upgrade. In the deployment project, stop entry traffic and the single API worker, build the release, run the forward migration explicitly and start the stack.

```cmd
docker compose --env-file .env.production stop web api
docker compose --env-file .env.production build
docker compose --env-file .env.production run --rm migrate
docker compose --env-file .env.production up -d
docker compose --env-file .env.production ps -a
```

Check the migration exit status and API readiness before returning traffic. `docker compose down` keeps the named volumes. Removing those volumes deletes the database and local TLS materials.

### Back up and restore PostgreSQL

From Windows CMD, use a fresh filename for each custom-format backup. Keep an encrypted copy with limited access. Restores preserve data and schema from the archive, including the Alembic revision. PostgreSQL role passwords and Caddy's local CA belong to the deployment configuration and TLS volume.

```cmd
if not exist backups mkdir backups
docker compose --env-file .env.production exec -T db sh -c "PGPASSWORD=$APP_DB_PASSWORD exec pg_dump -h 127.0.0.1 -U krikbuzz_app -d krikbuzz_live -Fc --no-owner --no-privileges" > backups\krikbuzz-live.dump
docker compose --env-file .env.production exec -T db pg_restore --list < backups\krikbuzz-live.dump
```

Restore first into a fresh Compose project and an empty `krikbuzz_live` database. Choose an unused project name, confirm its volume is new, and leave its web service stopped while checking the data. The following commands use `krikbuzz-restore` as the recovery project.

```cmd
docker compose --env-file .env.production -p krikbuzz-restore up -d --wait db
docker compose --env-file .env.production -p krikbuzz-restore exec -T db sh -c "PGPASSWORD=$APP_DB_PASSWORD exec pg_restore --exit-on-error --single-transaction --no-owner --no-privileges -h 127.0.0.1 -U krikbuzz_app -d krikbuzz_live" < backups\krikbuzz-live.dump
docker compose --env-file .env.production -p krikbuzz-restore build migrate
docker compose --env-file .env.production -p krikbuzz-restore run --rm migrate python -m alembic current --check-heads
docker compose --env-file .env.production -p krikbuzz-restore run --rm migrate python -m alembic check
```

Verify the restored fixtures, match scores and account inventory before cutover. Use environment and volume names belonging to the recovery project. Protect backup files as application data. [PostgreSQL backup and restore](https://www.postgresql.org/docs/18/backup-dump.html)

### Security and operating limits

- Production requires an HTTPS origin, explicit database credentials and a generated JWT secret. Interactive API schema routes are disabled. HTTPS, CSP and response security headers are set at Caddy. API responses prevent caching. Clients receive generic messages for unexpected API errors.
- Bearer tokens expire after 60 minutes by default and live in session storage. Logout clears the browser copy. A previously issued token can still be used until expiry or signing-key rotation. Role and account existence are checked on protected requests.
- The public WebSockets provide read-only scores, chat and insights. Production checks browser origins. The competition feed also accepts clients that omit Origin. Caddy and the API bound request handling. The API caps request bodies at 64 KiB, receives WebSocket messages up to 4 KiB under the supplied Uvicorn command, and caps live sockets at 240 overall. Each address has separate budgets of 64 competition sockets and 24 scorecard, chat and insights sockets. Login and signup share a 12-per-address and 120-per-process one-minute budget, plus a four-request concurrency cap. Existing fan chat and Ask the Match limits still apply. No cross-instance rate or session state is coordinated.
- PostgreSQL restores committed scores, chat history and insight jobs after a restart. Abandoned AI claims become available after the 75-second lease and are retried locally. Admin-started simulations require an explicit restart. The competition demo resumes automatically under a database lock. The current deployment supports one API process. Shared simulator ownership, rate limiting and stream routing need coordination before scaling horizontally.
- Future work includes coordinated multi-worker operation, central metrics and alerting, background notifications for saved matches and additional cricket rule variants.

## Batch 3 fan engagement

### Predictions and rankings

Upcoming predictions list scheduled fixtures whose start time is still in the future. Fans can save or change one team pick per fixture from the match detail page. The deadline is the earlier of scheduled start and actual play. The published schedule still leaves the administrator in control of starting the cricket match. Actual start comes from the first committed match event.

Revision `0003` adds `predictions`, `chat_messages` and `chat_moderation`. It leaves the existing account and cricket tables in place. Predictions use a composite primary key on match and fan, with a team foreign key and an index for the fan's history. The API checks team membership and tests the PostgreSQL clock after taking the same exclusive match-row lock used by match start and scoring. A repeat save of the same pick preserves its timestamps.

The final delivery settles each still-unsettled pick in the scoring transaction, using the winner already declared by the engine. The same path runs for manual deliveries and the simulator. A settlement has a timestamp and an outcome. Correct picks are worth 10 recreational points. Incorrect and void picks are worth zero. A tie or completed match with no winner voids the picks. Points are derived from stored outcomes, so scoring retries and repeated settlement cannot duplicate them. If settlement fails, PostgreSQL rolls back both the final score and the outcomes, and the final scoring request can be retried. The internal settlement function can also be rerun safely for an exceptionally unsettled completed match while holding its match-row lock.

The leaderboard ranks fans with at least one settled prediction by points descending, incorrect count ascending, then user UUID ascending. Voids count toward settled predictions. Accuracy uses only correct and incorrect picks, and displays a dash when both counts are zero. Fans without settlements see unranked zero totals in **My account** and on **Leaderboard**. Public rankings contain display names and prediction statistics. Upcoming fixtures, rankings and personal history return 20 rows per page.

### Match chat and moderation

Each match owns a public chat history and a separate read-only stream. A fan writes through the authenticated REST endpoint. The server takes the sender from the existing authenticated account and generates the timestamp. Messages contain 1–500 Unicode characters after trimming. React renders the body as plain text. The server rejects empty or invalid text, limits each fan to five accepted messages per room in any rolling ten seconds and rejects repeated identical text in that window. The submission UUID is unique per fan and room. The server supplies one if omitted. Reusing it with the same text returns the same message ID, including removal status.

A PostgreSQL transaction lock scoped to the room serializes message and moderation writes independently of scoring. These writes share a sequence and wake chat subscribers after commit. Sequence values are decimal strings to preserve precision in JavaScript. Values increase within a room and may have gaps. The first history response contains up to 40 visible messages in ascending order and the room cursor from the same database read. Use `before` for earlier history.

Connect to `/ws/chat/{id}?since={cursor}` from the frontend origin. The browser reconnects with exponential backoff and the last applied cursor. The server replays committed changes after that cursor in pages of 100. If the cursor is omitted, the connection starts at the current head. Idle sockets receive heartbeats and periodically check PostgreSQL for committed changes. Connections accept the same origin or an explicit `CORS_ORIGINS` entry. The socket carries no credentials and closes if a client attempts to send an application frame. Prediction, message and moderator writes use the normal bearer-token checks, including expiration. The score stream keeps its existing endpoint and protocol.

| Chat frame | Meaning |
| --- | --- |
| `ready` | The subscription is ready at the requested or current cursor. |
| `message` | An ordered update containing the message ID, display name, body and creation time. |
| `removed` | A tombstone identifying the message to discard. Replay substitutes a tombstone for any original message already removed when the page is read. |
| `restriction` | A generic room change. Each authenticated fan refreshes their own mute status over REST. |
| `heartbeat` | The connection is idle and healthy. |
| `error` | A match, cursor or protocol error. The socket closes after sending the error. |

Administrators open **Moderate chat** from a match in **Manage matches**. Select a posted message to remove it or mute its author for 1–1,440 minutes. Muting and unmuting require a reason, as does removal. The admin view shows message and restriction status, and its log records the moderator, target, reason and time. The moderation table doubles as the audit log and source of room restrictions. The latest mute or unmute determines permission to post, and a unique removal record hides each message from public reads. Original content is retained for authorized review. A live frame already in transit may reach a client before its ordered removal arrives. History and subsequent replay read current visibility from PostgreSQL.

| HTTP operation | Access |
| --- | --- |
| `GET /api/predictions/upcoming`, `GET /api/leaderboard` | Public |
| `GET` or `POST /api/matches/{id}/prediction`, `GET /api/predictions/history`, `GET /api/leaderboard/me` | Fan |
| `GET /api/matches/{id}/chat` | Public |
| `POST /api/matches/{id}/chat`, `GET /api/matches/{id}/chat/me` | Fan |
| `GET /api/admin/matches/{id}/chat` and `/chat/actions` | Administrator |
| `POST /api/admin/matches/{id}/chat/messages/{message_id}/remove`, `POST /api/admin/matches/{id}/chat/fans/{fan_id}` | Administrator |

### Local checks and walkthrough

From Windows CMD at the repository root, run the test suite and verify the migration before applying it to the app database. The PostgreSQL tests only accept the configured `krikbuzz_live_test` database with the `krikbuzz_app` role. The downgrade and re-upgrade checks run in a rolled-back test transaction.

```cmd
venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -q
venv\Scripts\python.exe -m pip check
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
venv\Scripts\python.exe -m alembic -c backend\alembic.ini current --check-heads
venv\Scripts\python.exe -m alembic -c backend\alembic.ini check
```

Run the API and Vite in separate windows as shown in **Run the app**. Use an isolated database and synthetic accounts for acceptance.

1. In **Manage matches**, schedule a new short simulated fixture using existing lineups and a start time in the future. An existing demo fixture whose start has passed is suitable for score and chat viewing. Keep its record intact and use a new fixture to exercise prediction entry.
2. Use two separate fan sessions. Pick opposite teams, change one pick and restore it, then start the fixture in the administrator session. Both fans should see locked picks.
3. Exchange chat messages while recording a delivery. Disconnect one fan, send two messages from the other and reconnect. Verify chronological replay with one copy of each message and continued score updates.
4. Remove a message and verify it disappears in both fan sessions and after refresh. Mute and unmute its author and verify the composer and posting permissions. Check the moderation log.
5. Complete the fixture through manual scoring or the simulator. Verify the winner, prediction history and leaderboard totals. Refresh the match and repeat the checks at 360 px.

For local latency measurements, record a monotonic timestamp immediately before each authenticated HTTP submission and again when a separate chat subscription receives the matching persisted frame. Report sample count, median, nearest-rank p95 and maximum. Space samples within the configured rate limit and describe the client and network used.

### Current limitations

Chat and scoring follow the documented single-worker setup. Each process can catch up from PostgreSQL, while immediate wake-ups and simulator ownership are in-process. Chat history and moderator audit records have no automatic retention policy. Rate limiting is per fan and match. Public connections and request volume have no application-level global quota. Production sizing and multi-worker capacity require separate load validation. Guest viewing is public, and moderation can hide messages from future reads while an already delivered copy remains with its recipient. The moderation UI selects fans from their message history. The cricket engine's existing result and correction limits continue to apply.

## Batch 4 cricket intelligence

**Ask the Match**, ball-by-ball commentary and innings and match summaries use the committed scorecard and delivery history. Simulated matches retain the existing **Simulated** label and assistant replies identify the simulated fixture. The cricket engine still owns the score, match result and prediction settlement.

### Providers and configuration

Start with the existing API and Vite commands. With the default `AI_PROVIDERS=local`, all four intelligence features work on local rules and templates. To enable a provider, set both its backend key and a model identifier supported by that provider. Use a comma-separated order such as `AI_PROVIDERS=gemini,groq` to enable failover. The provider list is tried in order, with a local fallback at the end. An explicit `local` ends the list. External moderation requires separate opt-in.

| Setting | Default and purpose |
| --- | --- |
| `AI_PROVIDERS` | `local`. Eligible remote choices are `gemini` and `groq`. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Blank. Gemini API key and selected Generate Content model. |
| `GROQ_API_KEY`, `GROQ_MODEL` | Blank. Groq API key and selected Chat Completions model. |
| `AI_EXTERNAL_MODERATION` | `false`. Opt in to classification of minimized match chat text. |
| `AI_TIMEOUT_SECONDS` | 2.5 seconds per attempt, within a nine-second provider operation deadline. |
| `AI_REQUESTS_PER_MINUTE` | 10 rolling attempts per provider. Groq has an additional ceiling of 10 when configured higher. |
| `AI_DAILY_LIMIT` | 80 total attempts per provider in the preceding 24 hours, including failures and retries. |
| `AI_COMMENTARY_DAILY_LIMIT` | 30 commentary attempts. At default settings, at least 48 minutes between attempts. |
| `AI_QA_DAILY_LIMIT` | 30 attempts for question routing. Recognized questions are answered locally. |
| `AI_MODERATION_DAILY_LIMIT` | 20 attempts for opt-in external chat classification. |
| `AI_CONCURRENCY` | 2 active operations per process. Commentary leaves one interactive slot free. |

Apply revision `0009` before enabling remote providers. The example environments and Compose use `AI_PROVIDERS=local` by default. A zero daily limit disables the corresponding external traffic. Lower the minute and daily caps to match any stricter project limits. Keep external moderation off until chat data handling has been approved. Never ship provider keys in a frontend build.

The observed free Groq allowance of 100 calls per day leaves 20 attempts in reserve at the default application cap. Other consumers of the same organization can use that headroom. At two seconds per delivery, continuous simulation produces about 43,200 deliveries per day. **The free quota cannot fund an external LLM request for every delivery.** Each delivery gets grounded local commentary. A provider may select wording on eligible deliveries. This leaves the competition's per-delivery external LLM requirement partially met.

The backend HTTP client uses the fixed Gemini and Groq endpoints with authentication in headers. Model identifiers are validated for URL-safe syntax. No default remote models are selected. A malformed optional configuration leaves the rest of Krikbuzz Live running in local mode. Requests can retry a transient network failure or 5xx once, with backoff and a cooldown before further attempts. Rate limits respect a bounded numeric `Retry-After` when available. Provider saturation or failure can use the next configured endpoint or local analysis. Public status reports availability by provider without exposing keys or model identifiers. See the [Gemini Generate Content reference](https://aistudio.google.com/api-reference/generate-content) and [Groq Chat Completions reference](https://console.groq.com/docs/api-reference).

### Durable commentary and summaries

Revision `0004` adds `ai_work`, with separate, unique foreign-key references to a committed delivery or chat message in the same match. PostgreSQL triggers record work alongside the source insert. Scoring or chat rollback also rolls back its work record. A single background consumer claims a row with a short transaction, releases the claim lock, reads the necessary committed data in a repeatable-read transaction, then closes that transaction before doing provider work. The consumer persists one result per source only after checking its claim attempt. An expired lease is reclaimed after restart. Recovered or older jobs use local analysis, which avoids repeated paid calls. Historical deliveries are read locally on demand and do not enter the provider queue.

A delivery uses the score recorded at its own sequence. Pending commentary renders immediately from local facts. Innings summaries include batting, bowling and a recorded key delivery or legal-ball count. The final delivery of each innings records its summary, and the final match delivery also records the match summary. These summaries include recorded totals, leaders and relevant recent events. The model can select among vetted wording and highlight options. Scores, results and event claims are built by the application. The existing timeline remains the authoritative ball history. A separate `/ws/insights/{id}` stream carries the latest 40 commentary entries and summary snapshot. Reconnection replaces that window by stable delivery sequence, and earlier history comes from bounded REST pages. The score and chat WebSockets keep their respective protocols.

### Assistant and moderation

Ask the Match requires an authenticated session and accepts a single question of 3–320 characters. It reads the selected match only. For example, "Who has contributed the most with the bat?" compares recorded batting runs across that match and reports the leaders, including ties. The current score, previous completed over and chase requirements also use deterministic answers. For an unfamiliar phrasing, a configured provider may select an approved topic. The server then formats the relevant match facts. Provider text is never displayed directly. There are no tools or state-changing actions. The server neither stores nor forwards a conversation history. Each account can submit six questions per minute and one at a time. The frontend displays up to five recent answers in the current view.

Local checks and the optional classifier block threats, abuse, hate and harassment with HTTP 422 before persistence. Spam and disruption recommendations remain advisory. Local checks look for defined patterns of abuse, harassment, hate, threats, spam or repeated disruption. Ordinary sporting criticism remains visible. Optional external classification receives only the bounded chat text with common contact details and links redacted. Messages matching credential patterns stay local. Provider responses must use the closed label schema. Local signals remain available through an outage. Recommendations are private to administrators, who can mark them reviewed or use the existing reasoned removal and mute controls. A recommendation cannot hide a message or sanction an account automatically.

| Operation | Access |
| --- | --- |
| `GET /api/ai/status` | Public availability |
| `GET /api/matches/{id}/insights?before={sequence}` | Public commentary and summaries |
| `POST /api/matches/{id}/ask/details` with `{"question":"..."}` | Authenticated question |
| `GET /api/admin/matches/{id}/chat/recommendations?before={id}` | Administrator review list |
| `POST /api/admin/matches/{id}/chat/recommendations/{id}/review` | Administrator acknowledgement |
| `/ws/insights/{id}` | Public read-only snapshot, subject to the origin allowlist |

### Checks and migration

Use the dedicated test database for synthetic data. The existing test setup verifies its identity before migration. The migration test downgrades and re-upgrades it inside a transaction that is rolled back. After isolated validation, apply only the forward migration to the existing application database.

```cmd
venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -q
venv\Scripts\python.exe -m pip check
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
venv\Scripts\python.exe -m alembic -c backend\alembic.ini current --check-heads
venv\Scripts\python.exe -m alembic -c backend\alembic.ini check
```

Provider tests use mocked HTTP replies. Verify each configured account and model with a small authorized smoke test before enabling its service for other users. The local fallback works without external network access.

### Limitations

The local assistant covers supported cricket topics and the latest 32 deliveries. Highlights describe recorded incidents. The application does not infer an unrecorded turning point or predict a live winner. External models choose from grounded responses and wording rather than generating unrestricted match reports. Local moderation patterns can miss obfuscated content or other languages. Redaction is heuristic, so review provider data-handling terms before enabling external moderation.

PostgreSQL shares provider attempt counts across processes using the same database. Ask limits, provider concurrency and immediate notifications remain process-local. The worker bounds active processing rather than dropping committed work, so the durable backlog can grow during a long outage or sustained write load. Its older jobs are handled locally. There is no automatic work or moderation retention policy. Measure production load before adding capacity, and coordinate interactive limits, simulator ownership and wake-ups before scaling workers.

## Batch 5 product enhancements

### Discover and save fixtures

Search for a team name, team code or venue in **Match centre**, then combine the search with status and format filters. The URL keeps the filters and page for refresh and browser navigation. Live matches lead the combined view, followed by the nearest upcoming fixtures and the latest results. Results are paged in PostgreSQL. The first page of **All matches** and **Live** refreshes every 30 seconds while the tab is visible.

After signing in as a fan or administrator, select **Save match** on a scorecard. The **Saved** button removes that match when pressed again. Open **Saved matches** from **My account**, the match centre, or a saved scorecard. Favorites are private to the signed-in account, and removing a favorite leaves the fixture and score intact.

### Match analytics and live alerts

Select **Show analytics** for cumulative runs by over, a side-by-side innings comparison, and counts of fours, sixes and dot balls. The chart labels a partial over by its legal ball count and distinguishes an innings in progress from a completed innings. Dot balls are legal deliveries that add zero runs. The score header shows the chase target, runs needed, legal balls remaining and required run rate during an active chase.

Analytics group stored scoring events under the same match read lock as the scorecard. A response identifies the committed scoring sequence and contains at most 50 over rows per innings. Opening the chart loads it on demand. During play, the chart coalesces score changes and refreshes when visible. It shows the last loaded sequence during a refresh.

**Live alerts** appear on the scorecard for match start, wickets, the first innings ending and the match result. The alert list shows up to three recent scoring events. Clear it or toggle the alerts off for the browser tab. A reconnect can surface milestones missed while the page was open. Refreshing starts from the current score and leaves past milestones in the timeline.

### Additional API behavior

| Method and route | Behavior |
| --- | --- |
| `GET /api/matches` | Optional `q` (up to 120 characters), `status` (`live`, `scheduled` or `completed`), `format` (`T20`, `ODI` or `Custom`) and `live_first=true`. Search is a case-insensitive literal substring of a team name, code or venue. The default array response and default scheduled-date ordering are preserved. |
| `GET /api/matches/{id}/analytics` | Public innings statistics and per-over totals at the returned scoring sequence. |
| `GET /api/account/favorites?limit=20&offset=0` | Private page of match cards in most recently saved order. |
| `GET /api/account/favorites/{id}` | Read the signed-in account's saved status. |
| `PUT /api/account/favorites/{id}` | Save a fixture for the signed-in account. Repeated saves converge on one row. |
| `DELETE /api/account/favorites/{id}` | Remove the signed-in account's bookmark. Repeated removals return the same saved status. |

Favorite status routes return `{"saved": true}` or `{"saved": false}`. All favorite routes require the existing Bearer token. Revision `0005` adds `match_favorites` with a composite account and match primary key. Reversing the revision removes the favorites table and any saved bookmarks. Use the isolated test database for downgrade validation. Batch 5 uses the existing Python and Node dependencies.

### Local validation and limits

From Windows CMD at the repository root, run the commands in **Testing**, then check the installed Node packages and schema.

```cmd
npm --prefix frontend ls --all
venv\Scripts\python.exe -m alembic -c backend\alembic.ini current --check-heads
venv\Scripts\python.exe -m alembic -c backend\alembic.ini check
git diff --check
```

For the browser walkthrough, use independent administrator and fan sessions. Filter persisted fixtures, save a match, refresh and revisit it from **My account**. Open analytics, start scoring from the administrator session, and check the fan scorecard and alerts during play and after reconnect. The consolidated PostgreSQL regression suite exercises migration reversal, ownership, duplicate writes and analytics with legal and illegal deliveries.

Alerts are scoped to the open scorecard. Prediction settlements appear on the prediction panel, account and leaderboard. Incomplete innings show the deliveries scored so far. Historical player statistics, partnership breakdowns and a background notification inbox are future enhancements. See the [7G stabilization notes](docs/batch-7g-stabilization.md) for the scope of provider validation.

## Batch 7A external cricket foundation

The provider cache, isolated migration and setup instructions are documented in the [Batch 7A report](docs/batch-7a.md). External synchronization defaults to disabled. The Batch 7A migration was validated against the isolated test database.

## Batch 7B real-world cricket

Match Centre shows CricketData fixtures from the shared PostgreSQL cache alongside simulated and manual matches. Real-world scorecards display available innings totals and the timestamp of the last successful update. The local application was migrated forward to revision `0006` and verified with the authorized free account. The tracked production configuration defaults to disabled. See the [Batch 7B report](docs/batch-7b.md) for private local launch commands, provider coverage and acceptance results.

## Batch 7C cricket discovery

Use Live Scores, Schedule, Results, Series, Teams and India Cricket from the main navigation. The match ticker and expandable directory read the same PostgreSQL cache as Match Centre. Series and team detail pages derive activity from the fixtures the provider supplied. See the [Batch 7C report](docs/batch-7c.md) for route coverage, classification, private launch commands and acceptance.

## Batch 7D international discovery and match hub

The global ticker prioritizes live cricket and then international fixtures within each match status, with space for upcoming matches and recent results. External match pages have linkable information, scorecard, squads, overs, graphs, highlights, commentary and statistics views. Advanced sections depend on authorized CricketData coverage and stay unavailable until their data is cached. Batch 7D used revision `0007`. See the [Batch 7D report](docs/batch-7d.md) for private launch, provider limits and validation.
