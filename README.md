# Krikbuzz Live

Krikbuzz Live is a cricket match centre for AccioJob’s Round 2 Full Stack Developer challenge. The match centre shows scheduled matches, scorecards and ball-by-ball updates. Administrators can score fixtures manually or run a local simulator.

- `backend/app/` contains the FastAPI routes, authentication, PostgreSQL models, cricket engine, WebSocket stream and admin CLI. It uses Python 3.13, SQLAlchemy, Psycopg, Pydantic Settings, PyJWT and Argon2.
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

Apply the app database migration and confirm that its revision is current. Revision `0002` adds the cricket tables after `0001`. Revision `0003` adds the fan engagement tables. Both upgrades preserve existing data. The first command checks the configured test database and role. Validate the isolated downgrade and re-upgrade before applying the forward migration to the application database.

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

Vite forwards `/api` and upgrades `/ws` connections to FastAPI at `http://127.0.0.1:8000`. The liveness endpoint `GET /api/health` returns `{"status":"ok"}`. Signup, login and session restoration use `/api/auth/signup`, `/api/auth/login` and `/api/auth/me`.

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

The command creates one scheduled, two-over fixture between Harbour Hawks and Summit Strikers with synthetic lineups. Repeating the command returns the same fixture and preserves its score. Select those teams in **Manage matches** to schedule a fresh demo with the same lineups. The application starts without seeding demo data. The seed test runs in a rolled-back transaction on the dedicated test database.

### Browser demo

Open two independent browser sessions at the same public match URL. In the administrator session, start the match and record a boundary. Check that both fans see the same score and ball-by-ball entry. Disconnect one fan, record another ball, and reconnect. The fan should catch up automatically and see a single copy of each entry. Refresh to verify the persisted scorecard, and try opening `/admin` while logged in as a fan.

## REST API

All public routes work without a token. The administrator routes require an existing admin account and a Bearer token.

| Method and route | Behavior |
| --- | --- |
| `GET /api/matches?limit=30&offset=0` | Browse fixtures in descending scheduled order with a stable ID tie-break. |
| `GET /api/matches/{id}` | Match and scorecards with the most recent 40 stream events. |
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

## Testing

```cmd
venv\Scripts\python.exe -m pip check
venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -q
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

The backend suite runs scoring, authentication, PostgreSQL, authorization, WebSocket and simulator checks. Integration tests verify the dedicated `krikbuzz_live_test` database and `krikbuzz_app` role before migrating or cleaning up tagged fixtures. Migration reversal is tested only there, in a rolled-back transaction. A blank test URL skips tests that need PostgreSQL. Use `-m postgres` to select just the Batch 2 PostgreSQL suite.

## Deployment

Serve the Vite build from the same HTTPS origin as the API, with an SPA fallback for frontend routes and WebSocket upgrade forwarding for `/ws`. Use one Uvicorn worker with `wsproto` for this architecture. Notifications and simulator ownership are in-process. The database restores committed scores and missed history after restart, while the administrator explicitly starts a new simulator task. Scaling simulator ownership and immediate notifications across processes is outside this batch.

## Batch 3 fan engagement

### Predictions and rankings

Upcoming predictions list scheduled fixtures whose start time is still in the future. Fans can save or change one team pick per fixture from the match detail page. The deadline is the earlier of scheduled start and actual play. The published schedule still leaves the administrator in control of starting the cricket match. Actual start comes from the first committed match event.

Revision `0003` adds `predictions`, `chat_messages` and `chat_moderation`. It leaves the existing account and cricket tables in place. Predictions use a composite primary key on match and fan, with a team foreign key and an index for the fan's history. The API checks team membership and tests the PostgreSQL clock after taking the same exclusive match-row lock used by match start and scoring. A repeat save of the same pick preserves its timestamps.

The final delivery settles each still-unsettled pick in the scoring transaction, using the winner already declared by the engine. The same path runs for manual deliveries and the simulator. A settlement has a timestamp and an outcome. Correct picks are worth 10 recreational points. Incorrect and void picks are worth zero. A tie or completed match with no winner voids the picks. Points are derived from stored outcomes, so scoring retries and repeated settlement cannot duplicate them. If settlement fails, PostgreSQL rolls back both the final score and the outcomes, and the final scoring request can be retried. The internal settlement function can also be rerun safely for an exceptionally unsettled completed match while holding its match-row lock.

The leaderboard ranks fans with at least one settled prediction by points descending, incorrect count ascending, then user UUID ascending. Voids count toward settled predictions. Accuracy uses only correct and incorrect picks, and displays a dash when both counts are zero. Fans without settlements see unranked zero totals in **My account** and on **Leaderboard**. Public rankings contain display names and prediction statistics. Upcoming fixtures, rankings and personal history return 20 rows per page.

### Match chat and moderation

Each match owns a public chat history and a separate read-only stream. A fan writes through the authenticated REST endpoint. The server takes the sender from the existing authenticated account and generates the timestamp. Messages contain 1–500 Unicode characters after trimming. React renders the body as plain text. The server rejects empty or invalid text, limits each fan to five accepted messages per room in any rolling ten seconds and rejects repeated identical text in that window. A client-generated submission UUID is unique per fan and room. Reusing it with the same text returns the same message ID, including removal status.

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
