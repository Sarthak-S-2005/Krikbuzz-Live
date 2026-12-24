# Batch 7E + 7F final acceptance

December 24, 2026 IST · Krikbuzz Live · `feature/real-world-cricket-integration`

The work started at clean `908f92b`. Local competition flows are ready for a deployment rehearsal. Public availability and the provider-dependent portion of M6 remain open. The competition deadline is December 27, 2026 at 11:59 PM IST.

## Contract audit

The supplied competition brief is the contract. Health, authentication, bearer validation and discovery already existed. The original UUID fixture simulator required manual startup and ended after a result. The existing event stream included state changes and fixtures had independent cursors. The old winner-pick API, chat payload, enriched question response and simulator paths differed from the required interface.

| Contract | Implementation and evidence |
| --- | --- |
| `GET /api/health` | Exact `{"status":"ok"}` via integration and production proxy checks. |
| `POST /api/auth/signup`, `POST /api/auth/login` | Contract test signs up with name, email and password, then logs in with email and password. Both responses have exactly `token` and `user`. |
| Bearer authentication | Protected fan and admin calls, public signup role rejection, invalid and expired token cases. |
| `GET /api/matches` | Public array includes the active simulated match with string ID `demo`. The browser links directly from Match Centre. |
| `GET /api/matches/{id}/balls?since={seq}` | Exactly `{"balls":[...]}`. The server pages through delivery rows to a fixed head. Sequence state changes are excluded. |
| `WS /ws?matchId={id}&since={seq}` | Persistent ordering, `type: "ball"` and increasing integer `seq`. UUID and demo replay use the same database reads as REST. |
| `POST /api/matches/{id}/predictions` | One-based innings and over, buckets `0-5`, `6-10`, `11+`. The API serializes against the scorer and rejects a late pick with 409. |
| `GET /api/matches/{id}/leaderboard` | Exact, adjacent and far results, settlement retry and a socket notification verified. |
| `POST /api/matches/{id}/chat` | Accepts text alone. The earlier body and submission UUID remain supported. A rejected message produces HTTP 422 before persistence. |
| `POST /api/matches/{id}/ask` | A signed-in request with `question` returns exactly `{"answer":"..."}`. Existing UI metadata lives on `/ask/details`. |
| `POST /api/matches/{id}/simulate` | Anonymous 401, fan 403, admin start 200 on a synthetic fixture. An admin start on `demo` reports automatic operation. |

The internal snapshot, analytics, events, winner picks and score, chat and commentary streams remain available. The browser follows each physical demo match and switches UUIDs after rollover. The public ball cursor spans the durable archive. Prediction submissions from the browser use the displayed fixture UUID to avoid sending a late pick to a new cycle.

## Compliance

| Area | Local outcome | Evidence and boundaries |
| --- | --- | --- |
| M1 authentication and roles | Pass | Argon2id storage, signed token checks, fresh database role lookup and fan-only public signup. The admin CLI prompts privately. |
| M2 scoring and persistence | Pass | PostgreSQL events, legal-ball overs, totals, dismissals, run rate, wides, no-balls, extras, innings transitions and retry protection. |
| M3 realtime and demo | Pass locally | Automatic start, rotation, application restart recovery against the existing database, advisory lock contention, replay after process recreation and a stalled AI worker. Network measurements below. |
| M4 over predictions | Pass locally | First wide locks the over. Three fans scored 10, 3 and 0 from a five-run over. A repeated scoring submission preserved the totals. A leaderboard frame followed the final ball. |
| M5 chat | Pass locally and with mocks | Persisted match-specific history, cross-session broadcast, five messages in ten seconds and HTTP 429 on the sixth. Local rules returned 422. An opted-in mock classifier rejected a labelled message, a mocked 429 fell back safely and local checks continued blocking abuse. |
| M6 intelligence | Partial | Immediate local delivery commentary during a stalled worker, queued narration, grounded score answers and refusal of unsupported questions. Mocked provider integration and real local fallback passed. Live Gemini/Groq access remains unverified. |
| M7 quality | Focused pass | Production-build Chromium through Caddy at 1440×900 and 390×844. Keyboard entry, connected score, commentary, login prompts, signup, saved over prediction, cross-session chat, rejection and Ask. No horizontal page overflow, page exception or CSP violation in the passing run. Full screen-reader and device certification remains open. |

**G1** multi-instance Redis scaling is deferred. PostgreSQL arbitrates automatic demo ticks. Socket notifications and several limits still depend on one process. **G2** uses the existing innings job with three grounded observations covering batting, bowling and a recent wicket or boundary, with a legal-ball count when needed. A local completed-match test checks the two innings reports and the match report. The provider can choose among vetted formats. Push notifications, voice, PWA and full score corrections remain deferred. The existing in-page alerts continue to work independently.

## Consolidated evidence

| Check | Result |
| --- | --- |
| Full backend run | 158 collected, 157 passed, 1 failure, 0 skipped. The moderation redaction test expected one mocked call. The preflight optimization had suppressed it at the shared classifier level. Moving the short circuit to message submission restored the classifier contract. All 10 provider cases passed on the focused rerun. |
| Affected backend coverage | 22 passed across AI match behavior, contracts, production checks and migration reversal. Two further checks passed for the new socket-budget regression and the affected public endpoint. The two additional cases bring the distinct backend total to **160 passed, 0 unresolved failures, 0 skipped** across runs. The Starlette TestClient deprecation warning remains. |
| Full frontend run | 39 collected, 37 passed, 2 failed, 0 skipped. Duplicate controls shared accessible names. Distinct over-prediction labels fixed both cases. All 7 affected engagement cases passed, giving **39 distinct passes, 0 unresolved failures, 0 skipped**. |
| Frontend tooling | TypeScript and Vite build passed. Final production JavaScript was 119.59 kB gzip. |
| Dependencies and deployment | Python package consistency and npm dependency tree passed. Compose parsed offline with disposable settings. The local browser run used Caddy, Uvicorn and isolated PostgreSQL. Container startup and public hosting remain unverified. |
| Data | Alembic head 0008 in both databases. Schema comparison found zero drift. The isolated transaction exercised migration reversal and re-upgrade. Zero residual test rows across all 16 application tables. |

The focused runs overlap the full runs. Counts describe distinct cases and their final observed results. The frontend and backend totals combine the original runs with affected reruns.

### Bounded local WebSocket sample

The network harness used one production-mode Uvicorn process, local persistent PostgreSQL and Caddy WSS on loopback. The automated simulation used the ordinary interval. Node clients compared each observed sequence list with REST over the same bounded cursor range. Timings use server event creation to client receipt on the same Windows host. They include scoring and commit time. The 40 continuously connected clients supplied the latency distribution.

| Measurement | Result |
| --- | ---: |
| Concurrent competition clients | 50 |
| Deliveries per client | 6 |
| Expected and observed client-delivery pairs | 300 / 300 |
| Live latency samples | 240 |
| Median / p95 / maximum | 220 / 845 / 1,122 ms |
| Largest persisted interval between deliveries | 2,280 ms |
| Missing / duplicate / out of order | 0 / 0 / 0 |
| Reconnected clients | 10 |
| Offline observations replayed before subsequent live balls | 20 / 20 |

Opening additional browser streams from the same address during this run exposed a shared per-address admission limit. The official stream now has an independent 64-socket per-address budget, with a separate 24 for the UI and the combined 240 limit. A targeted middleware test covered overlap, rejection at the cap and an invalid origin. The browser-only rerun used a narrower innings selector after a locator timeout. The passing checks verified both layouts and the synthetic fixtures were removed. The 50-client measurements precede that admission-accounting fix. The sample covers local delivery and replay only. Internet latency, cold starts and sustained hosting capacity require public verification.

### Storage and external cricket

The primary database received only forward revision `0008`. A short transaction locked the 14 existing application tables and compared every pre-existing row before migration, inside the transaction and after commit. All 65 matched. The inventory included 3 accounts, 2 teams, 12 players, 2 local matches, 44 cached external fixtures, 1 sync row and 1 detail row. Both new tables began empty. This check used the observed local inventory. The Batch 7D report had recorded 43 fixtures at its earlier checkpoint.

The current runtime selected `local` with no authorized Gemini or Groq key present. Live commentary, Q&A and external moderation calls made during this acceptance numbered zero. Local rules can miss obfuscation or unfamiliar languages. External moderation is an opt-in pre-publication check and may delay a chat request. Ball delivery runs separately.

The existing Match Centre, India and international priority, navigation, live listing, schedule, results and detail-tab regression suites ran with the other checks. The 7D manual result remains **2/5**. The three individual failures were unspecified. Account entitlement, authentic advanced scorecard and squad payloads, usable delivery history, real in-play freshness and public display rights remain open questions. Advanced feeds stayed disabled. No diagnostic CricketData request or scraping was performed. The production profile defaults to disabled synchronization.

## Local launch and operator checklist

Run these from the repository root in PowerShell. This checkout already has its virtual environment, local database, dependencies and migration. The environment overrides in the first window last for that process tree and keep the synthetic demo independent from private feed configuration.

```powershell
Set-Location 'D:\My_Project\Krikbuzz-Live'
$env:CRICKET_PROVIDER = 'disabled'
$env:CRICKET_SYNC_ENABLED = 'false'
$env:CRICKET_ADVANCED_FEEDS = '[]'
$env:COMPETITION_DEMO_ENABLED = 'true'
.\venv\Scripts\python.exe -m alembic -c backend\alembic.ini current --check-heads
.\venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --app-dir backend --ws wsproto --host 127.0.0.1 --port 8000
```

```powershell
Set-Location 'D:\My_Project\Krikbuzz-Live'
npm.cmd --prefix frontend run dev -- --host 127.0.0.1
```

Open [the public demo locally](http://127.0.0.1:5173/matches/demo). The [README](../README.md) has first-time setup, account provisioning and environment settings.

For public operation through **January 31, 2027**, the owner needs an authorized always-on host, persistent PostgreSQL, automatic process restart, DNS, HTTPS and WebSocket upgrades, funded capacity, secrets and an operator to respond to failures. Set the canonical HTTPS `PUBLIC_ORIGIN`, the intended `WEB_BIND`, independently generated database and JWT secrets and `COMPETITION_DEMO_ENABLED=true`. Keep the production API at one worker. Caddy routes both `/ws` and `/ws/*`. Use the hidden-password administrator CLI privately, and give judges the public demo URL or individual fan signups. Configure optional AI only with authorized keys, models, quotas and a moderation privacy decision. Keep CricketData synchronization disabled pending rights approval.

Back up the database and test restoration before public launch. Monitor `/api/health`, `/api/ready`, increasing demo `seq`, socket disconnects, disk space, worker backlog and certificate renewal. The scorer writes continuously, so plan for event history, completed fixtures and leased work growth. Verify HTTPS, stream replay and availability from a separate network after deployment. The public URL, provider-backed acceptance and the January availability commitment remain outstanding. This batch stayed local.

## Proposed Git checkpoint

Run from the repository root in PowerShell. The staging command uses a single Git invocation.

```powershell
git add -- .env.example `
  .env.production.example `
  ARCHITECTURE.md `
  README.md `
  backend/alembic/env.py `
  backend/alembic/versions/0008_add_competition_demo.py `
  backend/app/api/chat.py `
  backend/app/api/competition.py `
  backend/app/api/intelligence.py `
  backend/app/api/matches.py `
  backend/app/core/config.py `
  backend/app/core/production.py `
  backend/app/main.py `
  backend/app/models/competition.py `
  backend/app/schemas/engagement.py `
  backend/app/services/ai/context.py `
  backend/app/services/ai/moderation.py `
  backend/app/services/ai/views.py `
  backend/app/services/ai/worker.py `
  backend/app/services/chat.py `
  backend/app/services/competition.py `
  backend/app/services/matches.py `
  backend/app/services/overs.py `
  backend/tests/conftest.py `
  backend/tests/test_ai_matches.py `
  backend/tests/test_competition.py `
  backend/tests/test_matches.py `
  backend/tests/test_production.py `
  compose.yaml `
  docs/batch-7ef-final-acceptance.md `
  frontend/src/App.tsx `
  frontend/src/components/Cricket.tsx `
  frontend/src/components/OverPredictions.tsx `
  frontend/src/hooks/useCachedCricket.ts `
  frontend/src/pages/AdminChat.tsx `
  frontend/src/pages/AdminMatches.tsx `
  frontend/src/pages/MatchCentre.tsx `
  frontend/src/pages/MatchDetail.tsx `
  frontend/src/services/intelligence.ts `
  frontend/src/styles.css `
  frontend/src/test/intelligence.test.tsx `
  frontend/src/types/cricket.ts
git diff --cached --check
```

Recommended commit message

`Complete Batch 7E and 7F competition API, always-live demo and final acceptance`
