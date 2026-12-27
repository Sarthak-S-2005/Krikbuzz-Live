# Krikbuzz Live architecture

## Request and scoring paths

```mermaid
flowchart LR
    Fan[React client or competition client] <-->|HTTPS and WSS| Proxy[Caddy]
    Proxy --> Static[Compiled React app]
    Proxy <-->|REST and WebSockets| API[FastAPI / Uvicorn]
    API --> Auth[Argon2id and JWT role checks]
    API --> Engine[Cricket scoring service]
    Demo[Automatic demo task] --> Engine
    Engine -->|Transaction| DB[(Persistent PostgreSQL)]
    API <-->|Reads and fan writes| DB
    Auth --> DB
    DB -->|Committed work| Worker[Commentary and review worker]
    Worker -->|Validated selection| DB
    Worker -.-> AI[Optional Gemini or Groq]
    API -.-> AI
    Engine -->|Wake after commit| Hub[Socket subscribers]
    Hub --> API
    Sync[Optional CricketData sync] --> Cache[(External fixture cache in PostgreSQL)]
    Cache --> API
```

Vite proxies the development routes. The deployment uses one API worker behind Caddy. Only the backend receives signing credentials and provider settings. The API checks the account in PostgreSQL for each protected action. A public signup creates a fan. Administrators use the interactive CLI. Synthetic scoring and external discovery have independent data sources and schedules.

## PostgreSQL model

```mermaid
erDiagram
    TEAMS ||--|{ PLAYERS : orders
    TEAMS ||--o{ MATCHES : participates
    MATCHES ||--o{ INNINGS : contains
    INNINGS ||--o{ MATCH_EVENTS : records
    MATCHES ||--o| DEMO_CYCLES : maps
    USERS ||--o{ OVER_PREDICTIONS : submits
    MATCHES ||--o{ OVER_PREDICTIONS : settles
    USERS ||--o{ PREDICTIONS : picks
    MATCHES ||--o{ PREDICTIONS : resolves
    USERS ||--o{ MATCH_FAVORITES : saves
    MATCHES ||--o{ MATCH_FAVORITES : references
    USERS ||--o{ CHAT_MESSAGES : sends
    MATCHES ||--o{ CHAT_MESSAGES : hosts
    MATCHES ||--o{ CHAT_MODERATION : audits
    MATCH_EVENTS ||--o| AI_WORK : narrates
    CHAT_MESSAGES ||--o| AI_WORK : reviews
    EXTERNAL_CRICKET_FIXTURES ||--o{ EXTERNAL_CRICKET_DETAILS : caches
```

`external_cricket_sync` holds provider synchronization state and request accounting. Cached CricketData fixtures have independent identities. The public demo never generates external player records or consumes sync credits.

Each physical fixture has a UUID. A scorer obtains its row lock and applies a delivery to the current innings. The transaction updates the score, records a unique submission and sequence, settles eligible predictions and queues analysis. Delivery facts include extras, legality, dismissals and resulting totals. A retry of a committed submission reuses the result. State transitions have their own sequences. The stored scorecard supports quick reads while the event log preserves history.

## Automatic demo

The API lifespan starts the scorer with `COMPETITION_DEMO_ENABLED=true`. Each tick tries a PostgreSQL transaction advisory lock. A competing scorer yields. A successful writer checks the database clock against the latest committed event under the match lock, which also prevents quick successive ticks from different processes. The normal target interval is two seconds. The scorer handles the innings change and the next delivery together. It can score without a subscriber, admin, AI key or external fixture.

Each new fixture permits five overs per side. The scorer resumes existing fixtures with their original limits. A successful chase or an all-out innings can end play sooner. After completion, the next scoring transaction creates the new match, records its offset, starts it and scores the first ball. The previous UUID, result and events persist. A restart reads the highest offset. A crash before commit rolls back the tick and releases the lock. A crash after commit leaves the last event available for replay. The active cycle is the only one shown in discovery. The browser refreshes the current UUID every two seconds while visible. It uses the established snapshot, timeline and insights protocols for that UUID. The chat alias points to the earliest demo room, so moderation, rate limits and history survive rotations.

Readiness verifies database access, migration head, AI worker and a delivery within ten seconds when the demo is enabled. Liveness reports HTTP process availability. Database failures back off between retries. Operators should alert on stale sequences even if the process still answers HTTP.

## WebSocket delivery and replay

PostgreSQL provides the order for `GET /api/matches/{id}/balls` and `WS /ws?matchId={id}`. A normal fixture uses the match event sequence. For `demo`, `seq = demo_cycles.sequence_offset + match_events.sequence`. The next offset includes all events in the previous fixture. An innings change can create a numerical gap between two deliveries. A wide and the following ball can share cricket notation while their cursors differ.

1. The subscriber supplies its last applied `seq`. If omitted, the server captures the current head. The REST default is zero and REST captures a fixed upper bound to guarantee a finite response.
2. A local subscription registers for post-commit wake-ups. Each reader clears its signal before looking up the next 100 deliveries from PostgreSQL. A commit before registration is visible to the first query. A commit during a read keeps the wake-up set.
3. The socket sends each page serially and advances its cursor after the send. The same loop drains missed history and then waits for new deliveries. Short polling also recovers missed wake-ups and writes committed by another process.
4. Readers close database sessions before network sends. A slow send has a five-second deadline. Heartbeats keep idle connections observable. Reconnecting clients request the last applied cursor and discard any already applied sequence.
5. The React scorecard uses the existing UUID stream, which additionally supplies state transitions and snapshots. Chat has its own durable room cursor and ordered removals. The insights socket replaces a 40-delivery window keyed by local sequence.

## Predictions

The match write lock serializes delivery and prediction requests. PostgreSQL enforces one row per match, innings, over and fan. The first attempted delivery closes the over to picks, including illegal attempts. The sixth legal ball or a terminal partial over settles the sum of bat runs and extras. The distances between the three ordered buckets map to 10, 3 and 0. A future over that never occurs earns zero. The update only touches pending rows, inside the scoring transaction. The leaderboard sums recorded points with a deterministic user-ID tie break. The public demo leaderboard resolves to the current physical match. Each previous fixture keeps its own predictions and standings. A changed score triggers a leaderboard frame and an event marker for the UI. The existing match-winner game settles independently.

The demo header supplies a monotonic `seq` and a physical `current_match_id`. The browser rejects older alias responses and remounts the fixture view when that UUID changes. A rollover message announces the reset. Scorecards, delivery history, commentary, Ask, prediction submissions and leaderboard reads use the displayed UUID. Cleanup aborts old reads and closes old subscriptions. The room chat and public replay cursor intentionally span fixtures.

## AI and moderation

A delivery insert creates durable work in the scoring transaction. The worker leases a job, takes a consistent database snapshot, releases the connection, then optionally asks a provider to select a prepared variant. Local templates render one line from the event while the job is pending. A lease allows recovery and an attempt number fences a stale writer. Summaries derive totals, batter and bowler observations and a recorded highlight or legal-ball count. Ask reads the requested match and formats the final statistics deterministically. A model can select a supported topic. Unsupported topics receive a limitation response.

Chat checks abuse, harassment, threats and hate before saving or broadcasting. External moderation requires explicit opt-in. The handler releases its database connection during provider classification. Only validated labels can trigger rejection. Local rules remain active during fallback. The room transaction enforces mutes, duplicate handling and the five-message rolling ten-second limit. A separate local worker checks disruption and spam in context for private admin review. Pattern coverage and redaction are limited.

### Persistent attempt accounting

Migration `0009` adds `ai_request_attempts` with an identity, provider, category and database timestamp. Its provider/time index supports the rolling windows. All adapters share the same admission path, including retries and failover. Each provider has its own PostgreSQL transaction advisory lock. After acquiring it, the allocator reads the database clock, prunes that provider's expired reservations, checks the rolling minute, total and category limits, then commits a permitted attempt. HTTP starts after commit. A timeout, failed response or retry consumes its reservation. A crash between reservation and transmission can conservatively overcount. If admission fails or the commit is uncertain, that call stays local.

The default rolling 24-hour budget is 80 per provider, split into commentary 30, Ask 30 and opt-in moderation 20. Commentary also respects the combined interactive allocation, the final per-minute slot and the last process concurrency slot. At the default pace, the earliest next remote commentary reservation is 48 minutes later. This pacing also governs narration retries. At one concurrent operation or one attempt per minute, commentary stays local. The rolling minute default is 10 with an additional ceiling of 10 for Groq. Restarting the API clears process-local cooldowns but leaves the shared counters intact.

Scoring never awaits an external request. A supported batting question uses the stored batting figures directly, including ties. The optional model selects only a recognized topic or commentary alternative. The backend computes cricket figures. A provider-assisted label denotes the selection that actually succeeded. Local fallback, including immediate pending commentary, keeps the local label. See the [stabilization report](docs/batch-7g-stabilization.md) for acceptance scope.

## What fails first at 100,000 fans

The supplied API caps total sockets at 240. A detail page can open three sockets, so admission fails well before 100,000 viewers. Caddy and the OS also need enough file descriptors and long-lived connection capacity. Raising limits alone would move pressure to per-client SQL replay, thread and connection pools, snapshot serialization, TLS egress and repeated standings queries. A simultaneous reconnect from cursor zero is especially expensive. The demo produces roughly 43,200 deliveries per day at its target rate, plus scoring states, AI work and about a thousand short scorecards. The fixture archive and delivery history grow continuously.

A larger deployment would need partitioned socket gateways, shared committed-event distribution, bounded queues per subscriber, cursor-based recovery from durable history, precomputed score and ranking snapshots, distributed request budgets and a storage retention plan that preserves replay. The automatic demo already fences writes in PostgreSQL. Manual simulator ownership, immediate wake-ups, Ask quotas and connection counts still require coordination across processes. No 100,000-fan sizing claim follows from the local 50-client sample.

## Render Free deployment

The root Dockerfile builds the Vite bundle in Node and copies dist into /app/public in the Python image. Its Docker context excludes private configuration and databases. This profile replaces the Compose proxy, database container and one-shot migration container with Render's HTTPS edge, a single ASGI process and an independent Neon PostgreSQL database. Compose retains its separate Caddy route and certificate handling.

```mermaid
flowchart LR
    Browser -->|HTTPS and WSS| Edge[Render TLS edge]
    Edge -->|PORT| Web[One Uvicorn process]
    Web -->|/assets and SPA deep links| Files[Built React files]
    Web -->|/api and /ws| API[FastAPI and local hubs]
    API -->|psycopg verified TLS| DB[(Neon)]
    Demo[Demo and AI worker] --> DB
    Demo -->|commit then notify| API
```

backend/app/render.py converts the direct URI to the SQLAlchemy psycopg dialect, requires encryption and pins hostname verification to the installed CA bundle. A single application login needs connect, schema usage and create for migrations. It owns the objects it creates. Separating DDL from the runtime account is a future hardening step. Startup validates production settings before Alembic upgrade head. A failed migration stops startup. One worker runs the lifespan tasks, API, sockets and SPA with no dependency on writable disk.

The HTTPS origin is derived from the assigned hostname. The adapter sets the secure request scheme behind the TLS edge, preserves Host validation, uses the canonical socket origin and serves the index only outside reserved API, asset and socket namespaces. The current adapter uses the immediate peer for limits. Clients behind the same proxy can share a budget. Verify address attribution at the edge before a public performance claim. The local 50-client baseline covers the shared competition query path. Render adds proxy, memory and network constraints. See [Batch 8](docs/batch-8-release-acceptance.md).
