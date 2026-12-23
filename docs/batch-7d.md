
# Krikbuzz Live Batch 7D

Batch 7D started at clean checkpoint `e649509` on `feature/real-world-cricket-integration`. It prioritizes international fixtures and replaces the basic external match page with a read-only match hub. The existing match theme, simulated features, discovery routes and 48-hour Match Centre windows are preserved.

## International priority

Within the same match-status group, the order is India men's international, India women's international, other established international, associate internationals, major franchises, Indian domestic, other domestic, youth or development, then other competitions. Recognized league labels and established country evidence come from Batch 7C classification. The Indian Softball Cricket League retains its league classification and receives the lower discovery rank. It still appears through filters, search and paging.

The ticker starts with provider-labelled live fixtures. It reserves up to five live, four upcoming and three recent slots before filling spare capacity. At most two items from the same normalized competition can appear. Time and stable identity break ties. The expandable directory, Match Centre, series and India prioritize discovery. Schedule and Results keep their chronological order. Match Centre pagination sorts all matching rows, including lower-ranked and unclassified fixtures.

## CricketData capability and entitlement

CricketData's basic guide documents Match Info and directs users to the Fantasy family for detailed scorecards, squads and ball-by-ball. The Fantasy guide identifies paid access with a free-plan usage penalty. The launch notice describes ten credits per Fantasy hit under the free plan. The current pricing page calls it Trial Mode and lists 100 daily hits. Treat the launch notice's credit rate as a historical published rule. Exact current trial credits and match entitlements for this account remain unverified. A successful basic `match_info` request from Batch 7B established basic access only. [Basic guide](https://cricketdata.org/how-to-use-cricket-data-api.aspx) · [Fantasy guide](https://cricketdata.org/how-to-use-fantasy-cricket-api.aspx) · [Pricing](https://cricketdata.org/pricing/) · [Published trial terms](https://cricketdata.org/v1-0-launch-1st-may-2022/)

| Capability | Documented source | Account and implementation status | Cost and cache policy | Live and completed behavior |
| --- | --- | --- | --- | --- |
| Discovery and team totals | `cricScore`, `match_info` | Basic calls verified in Batch 7B. Batch 7D read the existing real cache. | One operation each. Discovery hourly. Only one enrichment operation per cycle. | Provider statuses and scores when supplied. |
| Match metadata, innings and toss | `match_info` | Basic innings, venue and status verified previously. Toss fields documented. Officials, referee and player of the match render only if supplied. Those fields have no new authenticated verification. | One operation. Hourly eligibility during play, at least six hours on upcoming fixtures and once successfully finalized. | Original text and available innings. |
| Full scorecard, batting, bowling, extras, fall of wickets and partnerships | `match_scorecard` | Documented Fantasy endpoint. Optional parser and tables verified with mocked records. Exact fall, unused player and partnership field coverage is unverified. | One operation before any trial multiplier. Disabled by default. Final detail can be read for up to 30 days after observation. | Individual innings and figures only where provided. |
| Match squads and playing XI | `match_squad` | Documented Fantasy endpoint. Parser and UI are mock-validated. Confirmation, captain, wicketkeeper and substitutes appear only with explicit flags. | One operation before any credit multiplier. Optional, with a 12-hour reuse period for populated squad data and no routine final polling. | General squad is separate from confirmed XI. |
| Player profiles | `players_info` family documented in basic guide | Data exists in the provider catalogue. Account-specific profile coverage was not tested and the app does not fetch profiles. | Expected one operation per profile if authorized. Suggested daily reuse. | IDs and names can be cached with match data. Profile navigation awaits an authorized profile source. |
| Deliveries and overs | Fantasy ball-by-ball family | Family documented. A reliable authenticated delivery shape and exact endpoint for this account were not established. The generic typed timeline and read views use deterministic mocks. | Expected at least one call per match per snapshot when a route and shape are confirmed. No CricketData timeline request is enabled. | Provider over summaries render directly. Derived totals require explicitly complete, contiguous delivery evidence. |
| Commentary, live actors and match highlights | Authorized timeline fields, or a permitted editorial source | No separately verified commentary or editorial endpoint. Provider text, active players and match events render when present in normalized cache data. AI and editorial fetches stay outside this batch. | No additional request for information in the timeline. Video and news fetches are zero. | Verified event highlights and raw provider commentary are labelled separately. |
| Graphs and match statistics | Structured innings and over or delivery snapshots | Local calculations and accessible bar views are mock-validated. | Zero additional calls. Follow source freshness. | Rate and progression calculations require enough data. |
| Series | `series_info` | Documented, with competition identities already partly available in the basic cache. No new series fetch. | Expected one operation. A daily cache is a candidate after verification. | Series discovery remains cache-derived. |
| Video and news | No suitable authorized CricketData endpoint verified | Video unavailable state. News is absent from navigation. | Zero. | Requires a licensed source. |

The endpoint names and basic field expectations come from CricketData's official guides and examples. An absent fixture Fantasy flag grants no entitlement. Explicit future enablement of scorecard or squads still requires a per-match Fantasy availability flag from Match Info. [API guide and Player Info](https://cricketdata.org/how-to-use-cricket-data-api.aspx?apikey=) · [CricketData samples](https://cricketdata.org/python-code-samples/)

A future authorized probe can use one `match_scorecard` and one `match_squad` request for one known completed match with provider availability indicated. Disable retries for that two-request diagnostic. Its purpose is to confirm account entitlement and payload fields. At the historically published ten credits per operation, the two requests could use twenty credits. Verify the current account terms before asking for approval or running them. For deliveries, obtain the official endpoint and response contract first.

## Match hub and data architecture

`/real-matches/:matchId?tab=summary` supports Info, Summary or Live, Scorecard, Squads, Overs, Graphs, Highlights, Commentary and Statistics. The tab list scrolls on narrow screens. Arrow keys, Home, End and URL deep links work. The large header retains provider match title, teams, score, time, venue, series, result, status and attribution. Toss appears when the typed cache supplies it.

The existing fixture endpoint remains the base. `GET /api/external-cricket/matches/{matchId}/intelligence?section=…` returns the requested section with availability and observation time. Overs and commentary accept bounded paging. Scorecard, Overs and Graphs accept an innings selector. No detail GET schedules a network request.

One new table, `external_cricket_details`, holds a bounded JSON snapshot per fixture and feed. Its composite primary key deduplicates requests and isolates larger payloads from discovery. Each snapshot tracks last attempt, last successful observation and finalized status. Sparse or failed responses keep the last valid richer snapshot; a partial or stale state preserves its original observation timestamp. Available basic totals continue to render when advanced data is absent. Final scorecards, squads and timelines stay readable outside the recent window, with a 30-day publication bound from observation. The app retains the stored snapshot with its fixture. No automatic deletion was added.

The data layer preserves zero and missing values separately. Over notation converts `16.3` to 99 legal balls. Current and required run rates use legal balls and an explicitly supplied target and allocation. Live context never appears solely because scheduled time passed. Overs keep separate provider sequence and display notation, so a wide and the next legal ball can share that notation. Repeated events with the same identity are deduplicated; conflicting sequences are rejected. Graphs use provider over totals or complete, contiguous delivered data. The app does not interpolate from final scores.

## Synchronization and request budget

The existing scheduler and advisory lock make one compact discovery call and at most one enrichment call in a cycle. Enrichment prioritizes live, then recent, then upcoming matches, using international relevance within each state and reusing the last attempt per feed. A successful finalized feed is skipped and a just-finalized match can receive one final snapshot after its live data. Rate-limit and budget responses preserve the discovery rows and respect backoff. All attempts, including retries, are reserved in the existing PostgreSQL rolling ledger.

Defaults remain 3,600 seconds per cycle, 7,200 seconds stale threshold, 80 rolling attempts, two operations, and one retry. A healthy day takes about 24–48 attempts. Four attempts per cycle could demand 96 before the 80-attempt cap. A separate 15-minute discovery cadence would already take 96 calls per day without any enrichment. Two live matches refreshed every 15 minutes would take 192 detail operations alone. Keep the safe hourly defaults until real update frequency and budget behavior can be verified. The frontend reads the cache every 30 seconds while visible. This does not change the provider refresh interval.

`CRICKET_ADVANCED_FEEDS=[]` is the default, including in production. Only `scorecard` and `squads` have optional CricketData fetchers. The timeline remains a typed integration boundary. Confirm terms, account credits and retention before a future enablement. Basic discovery uses the existing private key and direct HTTPS provider origin. No new authenticated probe was made. Browser acceptance caused zero outbound calls and left the request ledger untouched.

## Database and acceptance

Migration `0007` adds only the detail table. Downgrade and re-upgrade were exercised in the isolated PostgreSQL test database before a forward-only primary upgrade. Alembic detected no schema drift. The primary inventory retained 3 users, 2 teams, 12 players, 2 legacy matches, 43 external fixtures and their sync state. The original events, predictions, favorites, chat, moderation and AI work counts were preserved. Synthetic matches and detail rows were confined to the test database and removed after acceptance.

| Consolidated suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Backend | 155 | 0 | 0 |
| Frontend | 39 | 0 | 0 |

The focused backend run passed 57 cases, with 20 deselected, and the focused frontend run passed seven cases. These overlap the consolidated totals. The first focused backend run exposed old adapter test assumptions and an order-dependent Starlette test-state override. The fixtures and assertions were corrected before the passing runs. TypeScript, production build, dependency integrity, offline Docker Compose configuration, credential and whitespace scans passed. Docker runtime was outside acceptance. The existing Starlette deprecation warning remains.

Chromium verified the real cached ticker, basic match page and unavailable Scorecard state. Deterministic isolated fixtures exercised live-first priority, India women's prominence, chronological Schedule, the live dashboard, all nine tabs, an archived completed scorecard reloaded outside the recent window, Graphs, Commentary and a legacy simulated score WebSocket. Chromium checked 1440 px desktop, 834 px tablet and 390 px mobile without horizontal page overflow. The final browser run produced zero page errors, zero third-party requests and zero provider attempts. An earlier harness run needed a narrower text selector. A subsequent Windows WebSocket teardown reset required isolated fixture cleanup before the passing run. The passing run shut down cleanly and removed its own fixtures.

One loopback run rendered the primary cache ticker in approximately one second. The production JavaScript bundle was 118.71 KB gzipped. The credential scan covered 30 changed files, the Git diff, six bundle assets and seven local HTTP responses. These local measurements do not establish public deployment performance.

## Private local launch

Run these in separate PowerShell terminals from the repository root. The primary database has already been upgraded to `0007`.

```powershell
.\venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --app-dir backend --ws wsproto --host 127.0.0.1 --port 8000
```

```powershell
npm.cmd --prefix frontend run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. The private environment settings required no change. Public display rights and real in-play behavior remain unverified. [CricketData terms](https://cricketdata.org/terms-of-use/)

## Git checkpoint and Batch 7E

The changes remain uncommitted on `feature/real-world-cricket-integration`. Changed files cover fixture ranking and selection, provider and detail cache code, the match UI, migration, tests, environment examples and documentation. No dependency was added.

```powershell
git add -- .env.example .env.production.example README.md docs/batch-7d.md compose.yaml backend/alembic/versions/0007_add_external_match_details.py backend/app/api/cricket_discovery.py backend/app/api/external_cricket.py backend/app/core/config.py backend/app/models/external_cricket.py backend/app/schemas/cricket_discovery.py backend/app/schemas/external_intelligence.py backend/app/services/external_cricket/classification.py backend/app/services/external_cricket/cricketdata.py backend/app/services/external_cricket/detail_normalization.py backend/app/services/external_cricket/discovery.py backend/app/services/external_cricket/intelligence.py backend/app/services/external_cricket/provider.py backend/app/services/external_cricket/sync.py backend/tests/test_cricket_discovery.py backend/tests/test_external_cricket.py backend/tests/test_external_intelligence.py backend/tests/test_matches.py frontend/src/components/GlobalCricket.tsx frontend/src/components/MatchIntelligencePanels.tsx frontend/src/cricket.css frontend/src/pages/ExternalMatchDetail.tsx frontend/src/services/externalCricket.ts frontend/src/services/externalIntelligence.ts frontend/src/test/externalIntelligence.test.tsx
git diff --cached --check
git commit -m "Complete Batch 7D international cricket prioritization and comprehensive match intelligence"
```

Batch 7E can verify the advanced account entitlement, obtain the authorized timeline contract, and measure a real in-play feed before revisiting sync cadence. External favorites, predictions, fan engagement and AI can follow after provider identities, result finality and display rights are verified.
