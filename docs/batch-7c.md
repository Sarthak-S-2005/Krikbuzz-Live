
# Krikbuzz Live Batch 7C

Batch 7C adds cricket discovery to the existing dark Krikbuzz Live interface. It started from clean checkpoint `893e97e` on `feature/real-world-cricket-integration`. The navigation and grouping follow the workflow described in the brief, using Krikbuzz Live's existing branding, typography and stadium imagery.

## Navigation and routes

| Route | Content |
| --- | --- |
| `/` | Existing Match Centre with live fixtures, next and previous 48-hour windows, and separate simulated and manual fixtures. |
| `/live` | Provider-labelled live fixtures, with category, match format, country, series and team filters. |
| `/schedule` | Chronological upcoming fixtures and a local date picker for available cached dates. |
| `/results` | Recent results, final scores where available, and local date filtering over retained results. |
| `/series`, `/series/:entityId` | Searchable season-aware series directory and detail with overview, live, schedule, results and teams. |
| `/teams`, `/teams/:entityId` | Searchable team directory and detail with overview, live, schedule, results and series. |
| `/india` | India-related live, upcoming and recent fixtures, series by activity and participating teams. |
| `/real-matches/:matchId` | Existing external read-only match detail with clearer status and cache timestamps. |

Series and Teams have dynamic grouped dropdowns. Desktop disclosures accept Tab and Arrow Down, return focus to the trigger on Escape, and close on outside click or navigation. The mobile menu exposes the same destinations. More links to predictions, leaderboard, saved matches for signed-in users and administrator match management for administrators. Existing simulated scorecards, WebSockets, predictions, chat, AI tools, analytics and scoring retain their existing routes and permissions.

On cricket and fan pages the global strip shows up to 12 fixtures. It prioritizes live matches and reserves room for India and other coverage when both are available. Each tile links to the external detail and shows provider attribution and an available score, status or result. The Matches control opens a paged, compact directory with All, Live Now, Today, Upcoming and Recent windows. Categories contain series headings and match links. The original match label supplies match numbers or stages only when recognizable as such. On smaller screens the ticker scrolls within its own region and the directory stacks.

## Classification and identity

- The compact feed supplies provider match IDs, team labels and sometimes abbreviations, series labels, match types, status text and team scores. Detail enrichment can supply additional identifiers, venue and innings totals. The cache retains known identifiers and labels through sparse same-schedule updates.
- Exact team labels only establish country or association when corroborated by a recognized representative context. Tours between recognized sides, ICC events and explicitly international formats provide evidence. Tournament glossaries classify known domestic and franchise events. Women's and development terms supply additional context. An unrecognized country-like label remains unclassified. ICC membership annotations cover a curated subset of exact labels. Every team found in the cache can still appear in the directory. [ICC membership](https://www.icc-cricket.com/about/members/about-our-members)
- Each fixture has one discovery category to avoid duplicate listings. It also carries its competition level, so a women's international and a women's franchise fixture remain distinguishable. Country and series filters use established evidence. India includes representative men's and women's teams, A and age groups, documented domestic competitions and known Indian leagues where fixtures are available. India-related tournaments may list foreign participants without assigning them an Indian country label. [BCCI domestic competition schedule](https://www.bcci.tv/news/article/bcci-domestic-home-season-2026-27-to-feature-1788-matches)
- Series route identities use provider and normalized title with its season, or the listed start year when the title includes no season. Team identities use provider, normalized exact label and competition scope. A known conflict between distinct supplied IDs splits records. A single new provider ID on an enriched row preserves the existing route. The API retains original names and available provider IDs. Label changes, unseasoned cross-year competitions and conflicts without enough metadata can still produce separate identities. The app does not merge ambiguous records.
- Series activity reflects cached fixture evidence. A series can appear in more than one filter because it has live, upcoming or recent fixtures. Directory counts are observed fixtures. They do not represent a full tournament schedule. Dates on entity detail pages are the first and last listed starts in the cache.

## Match status and freshness

CricScore's fixture, live and result classifications drive the coarse state. The original Adelaide Strikers toss observation is consistent with a toss having happened before play, while the supplied fixture state still indicated upcoming. That evidence cannot establish whether play had started or how delayed the provider was. The adapter preserves the provider state and the read model separately displays toss completed, delayed, innings break or interrupted when the text supports that phase. A scheduled start time passing never upgrades a fixture to live. Completed, abandoned, cancelled, postponed and unknown remain distinct.

Pages show timestamps for the latest cache observation and indicate stale or unavailable data. On the scorecard, a separately supplied provider update time can appear alongside the sync time. Batch 7C did not find a reliable scoring-update timestamp in the cached feed shape. Missing result finish times use the existing conservative bounds from the last known live observation or scheduled start. Date-specific results use that evidence, so a listed date can differ from the match's actual finish date. [Current Matches guide](https://cricketdata.org/live-cricket-score-api/) · [Fixtures and results guide](https://cricketdata.org/cricket-score-cricscore-ecricscore-api/)

## Backend, database and request budget

The new cache-only API lives under `/api/external-cricket/discovery`. Its endpoints are `navigation`, `fixtures`, `series`, `series/{entityId}`, `teams`, `teams/{entityId}`, `options` and `india`. List endpoints filter and page server-side. A shared process snapshot reuses up to 1,500 recently observed cache rows for 20 seconds. The response flags truncation and the browser fetches only the needed pages. Navigation returns a small grouped selection. Entity details cap related links at 48. The queries never enqueue work or fetch external data.

No migration was needed. Both PostgreSQL databases remain at revision `0006`. The new discovery views use the existing cache and JSON details. Legacy match tables and settings were preserved. The primary inventory included 3 users, 2 teams, 12 players and 2 matches. Browser fixtures were inserted and removed only in the dedicated test database.

The existing local settings remain enabled with an hourly schedule, a two-hour stale threshold, up to two provider operations and one retry per operation. The 80-attempt rolling quota still persists across restarts. Typical healthy operation is 24–48 first attempts per day. Retries can raise attempted demand to 96 before the cap. Batch 7C made **zero manual live probes** and browser acceptance generated **zero provider requests**. The scheduler was held idle in the browser harness to verify cached navigation without consuming quota. Production sync still defaults to disabled. [CricketData pricing](https://cricketdata.org/pricing/)

Additional endpoints might supply competition rosters, richer venues or series metadata. This batch used the existing feed to keep the operator budget and authorized private scope. The free-tier live coverage, real scoring delay, public display rights and image permissions remain unverified. The interface has no provider logos, official standings, player statistics or unsupported fixtures. [CricketData terms](https://cricketdata.org/terms-of-use/)

## Acceptance

| Consolidated automated suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Backend | 144 | 0 | 0 |
| Frontend | 35 | 0 | 0 |

Focused runs covered 23 new backend scenarios, 22 existing external-integration tests and 21 frontend tests overlapping the consolidated totals. The initial consolidated backend run exposed a test state restore issue in the shared Starlette client. The new test now restores that state explicitly. TypeScript, production build, dependency checks, Git whitespace and credential scans are part of acceptance. The existing Starlette TestClient deprecation warning persists. Docker Compose configuration was validated offline.

Chromium verified the real PostgreSQL cache ticker, Series directory and a real series detail. Isolated fixtures exercised both dropdowns, keyboard and outside dismissal, the match directory and ticker, the Series and Teams directories and detail views, India filters, Live Scores, Schedule and Results date navigation, external scorecard reload, stale and unavailable states, and the existing simulated scorecard with WebSockets. The browser checked 1440 px desktop, 834 px tablet and 390 px mobile widths without page overflow. Two earlier browser harness runs corrected an outside-click target covered by the menu and a select locator. The completed run passed, sent no provider requests and removed its synthetic rows.

One loopback run rendered the ticker in about 0.52 seconds. Warm discovery routes took 9?21 ms. Navigation returned 14.8 KB, the 36-fixture page 29.7 KB, Series 3.2 KB, Teams 6.5 KB and India 14.0 KB before HTTP compression. The production JavaScript was 115.45 KB gzipped. These are local observations, with no deployment performance claim.

Alembic reported no schema differences against revision `0006`. The credential scan covered 25 changed files, the Git diff, six build assets and eight loopback API responses. The primary database inventory and provider request ledger were the same before and after browser validation.

## Launch

From the repository root, run these in separate PowerShell terminals.

```powershell
.\venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --app-dir backend --ws wsproto --host 127.0.0.1 --port 8000
```

```powershell
npm.cmd --prefix frontend run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. The local credential and automatic sync setting were preserved. Public deployment and public data distribution require rights confirmation.

## Changed files and checkpoint

The update adds discovery API, schema, classification and snapshot aggregation, plus frontend navigation, ticker, expandable directory and discovery views. It extends external status and metadata handling and adds targeted tests. It changes no dependencies, deployment defaults or Alembic revision files.

```powershell
git add -- README.md docs/batch-7c.md backend/app/api/cricket_discovery.py backend/app/main.py backend/app/schemas/cricket_discovery.py backend/app/schemas/external_cricket.py backend/app/services/external_cricket/classification.py backend/app/services/external_cricket/cricketdata.py backend/app/services/external_cricket/discovery.py backend/app/services/external_cricket/sync.py backend/tests/test_cricket_discovery.py backend/tests/test_external_cricket.py frontend/src/App.tsx frontend/src/components/AppLayout.tsx frontend/src/components/DiscoveryFixtures.tsx frontend/src/components/ExternalCricket.tsx frontend/src/components/GlobalCricket.tsx frontend/src/discovery.css frontend/src/hooks/useCachedCricket.ts frontend/src/main.tsx frontend/src/pages/CricketDiscovery.tsx frontend/src/pages/ExternalMatchDetail.tsx frontend/src/services/cricketDiscovery.ts frontend/src/services/externalCricket.ts frontend/src/test/cricketDiscovery.test.tsx
git diff --cached --check
git commit -m "Complete Batch 7C cricket discovery navigation series and teams experience"
```

Batch 7D can evaluate external favorites and match engagement after verifying a real in-play feed, provider update semantics and identity coverage. Public display, deeper history and official scorecards depend on rights and account entitlements.
