# Krikbuzz Live Batch 7A

## A. Existing architecture

- Local matches use PostgreSQL tables for teams, lineups, matches, innings and deliveries. The engine expects a toss, a limited number of overs, two innings and a sequenced event history. The simulator and administrator deliveries share the same transactional scoring code. Prediction settlement runs inside the transaction for the final delivery.
- Score WebSockets replay committed PostgreSQL events in sequence order and send a snapshot when the client catches up. AI commentary and summaries depend on recorded deliveries and event-specific scores. Favorites reference local match IDs, and analytics rebuild overs from local events.
- Match Centre reads paged fixtures from the existing match API. Match Detail combines the REST snapshot, score WebSocket, analytics, favorites and fan engagement. Feeding external Test matches, draws, rain outcomes or partial scorecards through those paths would require fields and events the vendor may never provide.
- FastAPI owns background workers and configuration. Caddy forwards same-origin API and WebSocket traffic. Compose starts PostgreSQL, runs the migration job, then starts the API and web services. The external cache uses an independent identity and read API so both kinds of fixtures can run in the same deployment.

## B. Provider comparison

Provider documentation reviewed on 22 December 2026. Plan entitlements, coverage and freshness still need a credentialed account check. Prices below are published rates.

| Provider | Plans, request limits and authentication | Coverage, data and freshness | Cache, redistribution and portfolio fit |
| --- | --- | --- | --- |
| **CricketData / CricAPI** | Ongoing free tier at 100 hits per day. Paid plans start at US$5.99 per month for 2,000 hits per day. Uses a query API key, with quota counters documented in responses. [Pricing](https://cricketdata.org/pricing/) · [API guide](https://cricketdata.org/how-to-use-cricket-data-api.aspx?apikey=) | Documents Current Matches with innings totals, a separate feed covering roughly seven days in each direction, and series, player, match and scorecard data. The public catalog shows international, domestic, franchise and women's examples. Scorecard and ball-by-ball availability varies per match. The provider describes near-live data, but its pages give different delay estimates. Historical series exist, with archive depth and free-account coverage unverified. [Live score guide](https://cricketdata.org/live-cricket-score-api/) · [Fixtures and results feed](https://cricketdata.org/cricket-score-cricscore-ecricscore-api/) · [Series and players](https://cricketdata.org/how-to-use-cricket-data-api.aspx?apikey=) · [Women's franchise example](https://cricketdata.org/cricket-data-formats/matches/sydney-sixers-women-vs-perth-scorchers-women-final-womens-big-bash-league-2026-aeb96562-21f0-41f9-9ee4-0f36efac53e5) | Best fit for a budgeted private prototype. Public terms describe personal use and paid commercial access. Written terms for persistent fixture caching, public portfolio display and redistribution were not established for the free tier. [Terms](https://cricketdata.org/terms-of-use/) |
| **Sportmonks Cricket API** | Cricket v2 documentation lists a free plan limited to T20 Internationals, CSA T20 Challenge and Big Bash League. Confirm current free signup entitlements and quota. The paid pricing page lists €29, €75 and enterprise from €129 per month, 2,000 calls per hour per endpoint, and a 14-day trial. Uses an API token. [Cricket v2 setup](https://docs.sportmonks.com/v2/cricket-api/our-api/introduction-to-our-api) · [Pricing](https://www.sportmonks.com/cricket-api/plans-pricing/) | Live scores, date-filtered fixtures and past results. Lookups can include teams, leagues, seasons, lineups, innings totals, scorecards and balls. Paid coverage includes international, domestic, franchise and women's cricket, with features varying by league. The vendor advertises minute-to-minute updates and history back to 2005/06. [Fixtures](https://docs.sportmonks.com/v2/cricket-api/our-api/fixtures/get-all-fixtures) · [Coverage](https://www.sportmonks.com/cricket-api/coverage/) · [Pricing](https://www.sportmonks.com/cricket-api/plans-pricing/) | Strong alternative for explicit date filters and clearer cache terms. Sportmonks allows storing and displaying data inside your own product. Raw-feed redistribution requires written approval. The free competitions limit portfolio coverage. [Data use and caching](https://www.sportmonks.com/integrity-support/) |
| **Roanuz Cricket API** | v5 documents sandbox credentials and short-lived access tokens. The ₹0 Standard platform plan adds usage charges. Essential is listed at ₹17,669 monthly with 400,000 requests and 100 matches per month. The scope of free sandbox live access is unverified. [Authentication](https://www.cricketapi.com/v5/docs/auth-rest-api) · [Platform plans](https://www.cricketapi.com/v5/plans) · [Packages](https://www.cricketapi.com/v5/package-pricing) | Featured matches, tournament schedules, results, scorecards, players, teams and tournament metadata. Its coverage groups vary by competition and broadcast availability. Some include real-time scores and ball-by-ball, while others have less detail. International and major franchises are documented. Confirm women's and domestic competition coverage for the account. Historic access varies by package. [Coverage](https://www.cricketapi.com/v5/coverage) · [Match API](https://www.cricketapi.com/v5/docs/match-rest-api) · [Packages](https://www.cricketapi.com/v5/package-pricing) | v5 documents per-response cache limits and platform plans list up to 24 hours with attribution on lower tiers. Long retention and public redistribution require account-specific confirmation. Sandbox can help with evaluation. Usage fees make the live service a weaker fit for this budget. [Caching](https://www.cricketapi.com/v5/docs/guides/caching) · [Platform plans](https://www.cricketapi.com/v5/plans) |
| **EntitySport Cricket** | Development token serves selected completed competitions and sample responses. Starter, Pro and Elite list US$150, US$250 and US$450 monthly, with 500,000, 1 million and 2 million monthly calls. Uses a token. [Plans and coverage](https://www.entitysport.com/blog/cricket-api-plans-and-coverage-explained/) · [API authentication](https://www.doc.entitysport.com/api-summary316) | Match lists expose upcoming, live and result states. Supports competitions, players, teams, scorecards and ball-level data. Text commentary is plan-specific. Paid plans cover women's internationals, with domestic franchise, first-class and List A coverage split across tiers. Update latency varies by competition. Exact archive depth was unavailable. [Match list](https://www.doc.entitysport.com/teams-list-api299) · [Features](https://www.entitysport.com/blog/explore-key-features-of-entity-sport-cricket-api/) · [FAQ](https://www.entitysport.com/frequently-asked-questions/) | Single-brand license, with separate arrangements for feed redistribution. Storage duration was unclear. The development token suits interface evaluation. Paid plans are beyond the prototype budget. [FAQ](https://www.entitysport.com/frequently-asked-questions/) |
| **API-Sports** | The official sports and documentation catalog has no cricket product listed. The general free quota and pricing apply to listed products. Cricket-specific authentication, quota and data terms are unavailable. [Product catalog](https://api-sports.io/) | Cricket coverage, freshness, fixtures and historical or scorecard access could not be verified. | Excluded from this provider selection. |
| **Cricsheet** | Public downloadable archives. | Historical ball-by-ball data across international, domestic, franchise and women's cricket. Useful for testing historical scorecard parsing. The published dataset is an archive of recorded matches. [Downloads](https://cricsheet.org/downloads/) · [Match coverage](https://cricsheet.org/matches/) | The archive uses the Open Data Commons Attribution License. Useful for a later, attributed historical feature. [Licensing](https://cricsheet.org/licensing/) |

## C. Recommendation

Start with CricketData on the authorized free tier. One paginated feed supplies core fixture and score fields, and the 100-hit allowance is enough to evaluate the integration with an hourly schedule. Verify competition coverage, real feed delay, and use rights before planning a public portfolio. Keep Sportmonks as the alternative for explicit date-filtered fixtures and documented cache rights. Verify what the free Cricket v2 token exposes before adding a second adapter. [CricketData pricing](https://cricketdata.org/pricing/) · [Sportmonks Cricket v2 setup](https://docs.sportmonks.com/v2/cricket-api/our-api/introduction-to-our-api) · [Sportmonks data use](https://www.sportmonks.com/integrity-support/)

## D. Implemented architecture and behavior

- A provider contract returns normalized fixtures, match detail, optional innings totals and capability information. CricketData uses the official Current Matches API for scheduled sync. Individual match detail and innings totals are available through the adapter. The deterministic mock runs offline and has a separate provider identity. [CricketData API guide](https://cricketdata.org/how-to-use-cricket-data-api.aspx?apikey=) · [Current Matches endpoint](https://cricketdata.org/live-cricket-score-api/)
- The cache API serves only PostgreSQL reads. Use `GET /api/external-cricket/status`, `GET /api/external-cricket/matches?window=all|live|upcoming|recent` and `GET /api/external-cricket/matches/{id}`. The list accepts `limit` and `offset`. Status includes the provider capabilities, last successful sync, next attempt, and whether data is stale. Fixture responses expose source, provider, cache timestamps and any supplied innings totals.
- UTC windows are inclusive. Live matches are independent of their start date. Upcoming is now through 48 hours ahead. Recent finishes are the previous 48 hours. If the feed omits the end time, the API can qualify a terminal event using a scheduled start or recorded live observation within that window. It leaves the actual completion timestamp null. A long match first seen only after finishing may be absent from recent results until a provider supplies its finish timestamp.
- Pagination is bounded and returns partial health when the feed exceeds the configured page cap or has unusable rows. A failed pull preserves the previous cache. A quota stop after successful pages can publish those pages while retaining previously cached matches. Each record ages independently when it stops appearing in the provider response.

## E. Database and migration safety

Revision `0006` follows `0005` and adds `external_cricket_fixtures` and `external_cricket_sync`. The cache has a stable local UUID and a unique pair of provider and external match ID. It uses timezone-aware columns and stores normalized team and series identifiers where supplied. The other table records the rolling quota, sync timestamps and safe health codes. Downgrade drops the two integration tables, including their cached rows and quota history. The isolation guard verified `krikbuzz_live_test` and the application role before testing migration reversal and re-upgrade in a rolled-back transaction. The primary database was outside the validation run.

## F. Automated validation

| Run | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Focused backend checks during implementation | 20 | 0 | 0 |
| Consolidated backend regression | 120 | 0 | 0 |
| Frontend regression | 28 | 0 | 0 |

The focused run deselected 20 tests. The consolidated backend run includes the full baseline suite, 21 new checks and the extended migration test. Frontend TypeScript validation and `git diff --check` passed. Pytest reported one Starlette deprecation warning for the existing TestClient and HTTPX combination.

All provider requests in validation used mocks. Account entitlements, real coverage, delay and score authenticity still require a credentialed acceptance run. Docker was unavailable in the workspace, so Compose runtime was not exercised.

## G. Compatibility

The original match, team, player, prediction, chat and favorite data paths continue to use their local records. An external UUID cannot start a local match, score a delivery, advance innings or launch the simulator. Tests verify those rejections, including a direct simulator advance, and verify that the cached fixture retains its score. The external API uses its own read endpoints. Match Centre and Match Detail integration are scheduled for Batch 7B.

## H. Security and request quota

- The integration is off by default. It starts its background worker only with explicit enablement, a recognized provider and a nonblank credential. The credential is backend-only, uses TLS and is wrapped as a secret in settings. The adapter prevents redirects, excludes upstream failure text from public errors and rejects credential echoes inside fixture data. No provider URLs or upstream response bodies are logged by the transport.
- A PostgreSQL advisory lock permits one sync per provider per database. Every outbound attempt, including retries, is budgeted before the request. The rolling 24-hour counter persists across backend restarts. The default hourly schedule and two-page limit allow up to 48 first attempts per day, with an 80-attempt ceiling. Leave headroom for other use of the same account and share the database across API instances.
- The worker retries transient transport faults at most once by default. It backs off on failures and observes vendor rate limits and `Retry-After`. Cached scores retain their last successful timestamps. The default stale threshold is two hours.

## I. Authorized account setup for Batch 7B

1. Create a CricketData account and obtain a free API key through its Member Area. Confirm the account's request allowance, competition coverage, caching duration, display rights and any attribution requirements. [Account setup](https://cricketdata.org/how-to-get-started-with-cricket-data/) · [Terms](https://cricketdata.org/terms-of-use/)
2. Prepare a migrated, isolated database and enter the key in an untracked backend environment file or deployment secret store. For an approved local smoke test, set `CRICKET_PROVIDER=cricketdata` and `CRICKET_SYNC_ENABLED=true`. Keep `CRICKET_BASE_URL` at the default unless the provider explicitly authorizes another HTTPS endpoint to receive that key.
3. Start the API against that isolated database. Check `GET /api/external-cricket/status` for the sync result. Check each window and compare its cached fixtures and scores with the authorized provider playground. Reads from these API routes use the shared cache. Disable sync after the pilot if the account is still being evaluated.

| Variable | Default | Purpose |
| --- | --- | --- |
| `CRICKET_PROVIDER` | `disabled` | `cricketdata` enables selection of the CricketData adapter. |
| `CRICKET_API_KEY` | Empty | Backend API key from the account. |
| `CRICKET_BASE_URL` | `https://api.cricapi.com/v1` | HTTPS API origin and version path. |
| `CRICKET_SYNC_ENABLED` | `false` | Starts the scheduler after provider and key checks. |
| `CRICKET_TIMEOUT_SECONDS` | `5` | Network socket timeout in seconds. |
| `CRICKET_DAILY_REQUEST_BUDGET` | `80` | Maximum attempted requests per rolling 24 hours for this database. |
| `CRICKET_SYNC_INTERVAL_SECONDS` | `3600` | Base interval between pulls. |
| `CRICKET_STALE_AFTER_SECONDS` | `7200` | Time after the last successful observation when a fixture becomes stale. |
| `CRICKET_MAX_PAGES` | `2` | Maximum feed pages per pull. |
| `CRICKET_MAX_RETRIES` | `1` | Additional attempts per page on a transient failure. |

## J. Batch 7B

1. Run the authorized smoke test with known fixtures and compare live, upcoming and recent coverage across competitions. Measure delay, pagination, rate limits and available fields, especially finish times, team IDs and competition names. Confirm required rights for the intended display and retention.
2. Connect the existing Match Centre and a read-only scorecard view to the cache API. Show provider attribution, source, freshness and partial-feed states. Add a quota-aware update strategy based on measured account behavior.
3. Validate scorecard and ball-by-ball entitlements before exposing those features. Design external favorites, prediction settlement, engagement, analytics and AI commentary around verified external identities and event guarantees in later batches.

## K. Changed files and dependencies

- Backend configuration and wiring in `backend/app/core/config.py` and `backend/app/main.py`. Provider contract, mock, adapter and scheduler in `backend/app/services/external_cricket/`.
- API and schema in `backend/app/api/external_cricket.py` and `backend/app/schemas/external_cricket.py`. Persistence in `backend/app/models/external_cricket.py`, `backend/alembic/env.py` and revision `0006`.
- Backend tests in `backend/tests/test_external_cricket.py` and the existing migration check in `backend/tests/test_matches.py`.
- Configuration in `.env.example`, `.env.production.example` and `compose.yaml`, with this report linked from `README.md`. Added dependencies total zero.

## L. Git checkpoint

Review the Batch 7A diff against baseline `99e1c44` on `feature/real-world-cricket-integration`. Include the isolated migration, provider code, tests and documentation in one local checkpoint such as `Complete Batch 7A external cricket data foundation`. Keep the live provider acceptance and any browser wiring in the next checkpoint.

