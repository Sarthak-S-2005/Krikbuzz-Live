# Krikbuzz Live Batch 7B

Batch 7B connects Match Centre and a read-only scorecard to the PostgreSQL cricket cache. The local integration is enabled for private development. The tracked production configuration still defaults to disabled.

## Provider validation

On 23 December 2026, nine authenticated CricketData requests received nine HTTP 200 responses. The validation used the configured free account. It did not call a fantasy, paid scorecard, or ball-by-ball endpoint.

| Operation | Requests | Observed result |
| --- | ---: | --- |
| `currentMatches` | 2 | Provider success for offsets 0 and 25. There were 82 reported rows. The first 50 were completed matches, with 3 inside the recent window and no listed live or upcoming matches. |
| `cricScore` | 2 | Provider success. It returned 207 fixtures and results including 30 upcoming and 13 recent within 48 hours by listed start, and 0 live entries. One request confirmed the compact field shape. |
| `matches` | 1 | Provider success. The first 25 of 17,479 reported rows did not give a usable upcoming window. One normalized record carried a live status, which did not establish a current live match. |
| `match_info` | 2 | One completed match returned matching identity, venue and innings totals. An unknown ID returned HTTP 200, but its payload was rejected as `invalid_response`. |
| First PostgreSQL sync | 2 | `cricScore` and one `match_info` both succeeded. There were 43 unique cached fixture IDs. Sync health was `ok` at 07:50 UTC. |

The final cache held 30 upcoming fixtures, 13 recent results and 0 live fixtures. All 43 had series names, one had a venue, and all 13 results had provider team score strings. The broader compact response included series labelled as women's competitions, international tours and leagues or cups. Competition coverage and whether any given match receives a live feed depend on CricketData. No genuine live fixture appeared in the compact discovery sample. The live refresh and scorecard paths were exercised with isolated synthetic data. [Current Matches documentation](https://cricketdata.org/live-cricket-score-api/) · [Fixtures and results documentation](https://cricketdata.org/cricket-score-cricscore-ecricscore-api/) · [Endpoint guide](https://cricketdata.org/how-to-use-cricket-data-api.aspx?apikey=)

The responses lacked reliable finish and last-scoring-update timestamps. The recent window uses a known finish time when available, otherwise a prior live observation or the scheduled start as a lower bound. A multi-day result can be missed if first observed after the match. The UI reports when the cache observed a match. It cannot measure the delay between play and the provider's update.

CricketData publishes a 100-hit daily free quota and describes delayed scores. The observed account reported a quota of 100. The published terms describe personal use and paid commercial access. Public display, durable caching rights and image permissions for this free account were not established, so acceptance is limited to the authorized private local setup. [Pricing](https://cricketdata.org/pricing/) · [Terms](https://cricketdata.org/terms-of-use/)

## Database and synchronization

Both databases were checked using the configured loopback connections and `krikbuzz_app` role. The isolated database was at `0006`. Its downgrade, re-upgrade and Alembic consistency check passed in a rolled-back test transaction. The primary database started at `0005` and was upgraded forward to `0006` after isolated validation. Alembic detected no additional upgrade operations.

| Existing primary records | Before | After |
| --- | ---: | ---: |
| Users | 3 | 3 |
| Teams | 2 | 2 |
| Players | 12 | 12 |
| Matches | 2 | 2 |
| Innings, deliveries, predictions, favorites, chat, moderation and AI work | 0 each | 0 each |

The cache keeps one row per provider and external match ID with a stable local UUID. Separate tables and read endpoints protect the existing scoring and engagement paths. The first successful sync populated the cache, and an immediate repeat returned `not_due`. Isolated tests covered repeat writes, duplicate IDs, UTC and boundary handling, overlapping sync, backoff, quota persistence and protection of cached scores during failures.

The scheduler performs one compact feed request per healthy hourly cycle. It spends at most one more operation enriching a live fixture, the nearest upcoming fixture or the latest result. Rich venue data is retained for an unchanged schedule. The compact feed supplies scores and series names; a matching detail response can supply a venue and structured innings totals. A missing or rate-limited detail response leaves the compact rows available.

- At hourly intervals, 24 successful cycles use about 24 requests for discovery, or up to 48 if each cycle also requests details.
- With two operations and one possible retry each, the theoretical ceiling before budget enforcement is 96 attempts per 24 hours. The persisted rolling cap enforces 80, including retries, restarts and concurrent application instances on this database. The seven validation probes were accounted for before the first two cache-fill requests. Heavy failure usually reduces cycle count through backoff.
- The browser reads only the cached API. Visible pages refresh every 30 seconds. A restart, refresh or additional browser does not initiate a provider pull. The scheduler supports the existing single-worker deployment, with PostgreSQL advisory locks and persisted scheduling state.

## Web experience and acceptance

Match Centre shows live fixtures first, then upcoming fixtures and recent results, with separate simulated and manual sections. URL-backed controls filter by source, status, format, team, team code, series and venue where the fields exist. Real-world cards show provider attribution, localized time, available scores and results, and freshness. Detail pages show the same metadata and structured innings totals when cached. They use text-only provider rendering. Player scorecards, logos, ball-by-ball feeds and real-match engagement require additional provider data, rights or implementation.

A Chromium browser exercised the production build over loopback HTTP against both real PostgreSQL databases. The primary browser showed the actual cached upcoming and recent groups and reopened a real result after refresh. Its first pages displayed 12 upcoming and 12 recent cards, with an empty live section. The isolated browser exercised all three fixture sections, series, code, venue, source, status and format filters, stale and provider-unavailable messages, an automatically visible new match, and a simulated scorecard with its live WebSocket. It checked desktop at 1440 px and mobile at 390 px for layout overflow. The isolated browser rows were removed at shutdown. Browser HTTP checks sent zero provider requests.

One loopback Chromium discovery measurement was approximately 0.47 seconds. Sample warm responses ranged from 6 to 23 ms. Twelve cards required about 7.9 KB for upcoming and 8.6 KB for recent. These are local measurements. The production frontend JavaScript was approximately 109 KB compressed.

## Automated acceptance and security

| Consolidated suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Backend | 121 | 0 | 0 |
| Frontend | 31 | 0 | 0 |

TypeScript validation, production Vite build, Python and npm dependency checks, Alembic consistency, and offline Docker Compose configuration validation passed. The Docker runtime was not exercised. The backend emitted one existing TestClient deprecation warning.

Overlapping focused runs included the isolated migration, 22 external backend cases and 12 frontend cases. They are included in the totals above. An initial frontend command invoked Vitest from the repository root without the frontend configuration and failed setup. The frontend package command supplied the correct configuration for the focused and consolidated runs.

CricketData credentials stay in backend settings. The adapter checks the official HTTPS origin before sending the query key, prevents redirects and publishes only normalized fields and safe errors. The private `.env` stayed ignored and untracked. Its only edit changed `CRICKET_SYNC_ENABLED` from false to true. The credential and whitespace scans covered the changed files, Git diff, production assets and sampled local HTTP responses. Browser traffic contained no third-party provider, image or score requests. Runtime request logs contained only loopback connections or sanitized status and counts.

## Local launch

Run these in two terminals from the repository root. The primary development database is already at revision `0006` and local CricketData sync is enabled.

```powershell
.\venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --app-dir backend --ws wsproto --host 127.0.0.1 --port 8000
```

```powershell
npm.cmd --prefix frontend run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. The browser can display the existing cache before the next scheduled pull. Provider state is available at `/api/external-cricket/status`. There is no remaining setup for private local use on this workspace.

## Changed files and checkpoint

The change touches the CricketData adapter, cache schema and queries, match list filtering, frontend discovery and scorecard, focused tests, and documentation. Seven existing end-of-file whitespace findings were removed without rewriting the checkpoint. Dependencies and deployment defaults carry forward from Batch 7A.

```powershell
git add -- README.md docs/batch-7a.md docs/batch-7b.md backend/alembic/versions/0006_add_external_cricket_cache.py backend/app/api/external_cricket.py backend/app/api/matches.py backend/app/models/external_cricket.py backend/app/schemas/external_cricket.py backend/app/services/external_cricket/cricketdata.py backend/app/services/external_cricket/provider.py backend/app/services/external_cricket/sync.py backend/app/services/matches.py backend/tests/test_external_cricket.py frontend/src/App.tsx frontend/src/components/ExternalCricket.tsx frontend/src/components/ExternalMatchResults.tsx frontend/src/cricket.css frontend/src/hooks/useCachedCricket.ts frontend/src/pages/ExternalMatchDetail.tsx frontend/src/pages/MatchCentre.tsx frontend/src/services/cricket.ts frontend/src/services/externalCricket.ts frontend/src/test/cricket.test.tsx frontend/src/test/externalCricket.test.tsx
git diff --cached --check
git commit -m "Complete Batch 7B real-world cricket integration and live match experience"
```

For a later batch, confirm a live CricketData fixture during play, establish public display and retention rights, and measure provider delay and live coverage. Player details, ball-by-ball, team logos and external favorites or predictions can follow once the provider entitlements and identity guarantees are established.
