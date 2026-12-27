# Krikbuzz Live · 20-minute walkthrough

## Emergency revision sheet

Open /matches/demo, a second private fan window, browser Network → WS and the backend folder. Start a prediction early so it settles during the talk. Keep the local demo available if the host sleeps. Call out which environment the audience sees.

- The scorer owns the numbers. Six legal balls end a normal over. A wide locks the prediction but leaves the legal count alone.
- One PostgreSQL transaction records the event, snapshot, prediction settlement and analysis job. A submission UUID protects retries. A row lock serializes competing writes.
- A socket wake-up prompts a read. Replay after the last applied ball seq. Gaps can represent state changes. The demo adds a persisted offset when the fixture changes.
- Same room and same cursor share an in-flight read. Shielding lets one fan leave safely. Local 50-client p95 fell from 845 to 110 ms. Maximum was 146 ms in the later sample.
- The first attempt locks a pick. Buckets 0–5, 6–10 and 11+ pay 10/3/0 for exact/adjacent/distant. Five accepted chat messages per ten seconds per fan and room.
- JWT identifies the user. Load the current role from PostgreSQL. A fan receives 403 for simulation.
- The server formats recorded facts. Groq can select an option. Eighty attempts per rolling day by default, thirty for commentary. Every ball gets local coverage. Continuous remote coverage remains partial.
- One worker, free-tier sleep, finite database capacity. Public performance needs separate measurements. At scale, partition by match and replay durable events through multiple gateways.

## Rehearsal clock

| Time | Demonstrate and explain | Source to open |
| --- | --- | --- |
| 00–02 | Open Match Centre → live demo. Point out simulation, live score, delivery history and current fixture ID. Sign in as a fan and choose an untouched over. Keep a second spectator connected. | frontend/src/App.tsx, frontend/src/pages/MatchDetail.tsx |
| 02–04 | Follow signup from React to FastAPI. Explain the fan role and show the protected simulator boundary. Sketch users, teams, players, matches, innings and events. | backend/app/api/auth.py, api/dependencies.py, core/security.py, models/cricket.py |
| 04–06 | Trace a wide followed by a boundary. Distinguish the attempted delivery, legal-ball number and event sequence. Show the updated score and explain how retries work. | services/scoring.py, services/matches.py, backend/tests/test_competition.py |
| 06–08 | Explain the two-second target, lock and rollover. Find the demo cycle and latest event. Explain restart, readiness and why an older two-over fixture keeps its length. | services/competition.py, models/competition.py, main.py |
| 08–10 | Show increasing ball frames. Disconnect briefly, reconnect from a saved cursor and compare with REST. Explain shared reads, latency and how a slow client is handled. | api/competition.py, services/live.py |
| 10–12 | Inspect the pick, first-attempt lock and leaderboard. Show a second fan seeing chat and explain the limit and moderator permissions. | services/overs.py, services/chat.py, api/chat.py |
| 12–15 | Ask “Who has contributed the most with the bat?” Compare the answer with the scorecard. Try an unrelated football question. Show an innings report and explain leased work, quotas, source labels and fallback. | services/ai/assistant.py, context.py, worker.py, quota.py, providers.py |
| 15–17 | Show the root Dockerfile, Render Blueprint, TLS boundary and Alembic head. Explain the difference between health and readiness. State which hosting checks actually ran. | backend/app/render.py, backend/alembic/versions, render.yaml |
| 17–19 | Draw the 100,000-fan design below. Explain what breaks first and how to recover after missing a notification. | ARCHITECTURE.md, services/live.py, api/competition.py |
| 19–20 | Summarize the measurements, free-tier and provider limits, AI coding assistance and remaining work. Leave the evaluator on the live scorecard. | docs/batch-8-release-acceptance.md |

Short paths in the table are relative to backend/app unless a different directory is shown.

## Trace one play

1. The Vite-built React client uses relative HTTP and socket routes. FastAPI mounts the competition adapter alongside the detailed score, chat and insight APIs. The database schema lives in backend/app/models. Alembic owns the schema changes. The browser holds presentation state.
2. Public signup creates a fan. Argon2 verifies passwords. The HS256 JWT includes the user UUID, issuer, audience and validity timestamps. The dependency verifies the token, reloads the user and checks the database role. The administrator CLI uses private prompts. Anonymous simulation gets 401, a signed-in fan gets 403.
3. A match references two teams with ordered players. Each innings stores a JSONB score. Events use match ID and sequence, plus a unique submission identifier within the match. Read the score quickly from the snapshot. Replay the event inputs to investigate a discrepancy. Users own predictions and messages. Events or messages reference durable AI work. Revision 0009 stores attempt metadata separately.
4. Scoring locks the match, validates the phase, updates striker, bowler, wickets, extras and totals, appends the event and settles eligible picks. A wide adds extras and consumes a sequence. A no-ball also leaves the legal count unchanged. A four adds four bat runs and normally one legal delivery. The scoring transaction commits before notification. A chase can end during an over.
5. CompetitionDemo checks the PostgreSQL transaction advisory lock, latest cycle and database time. A restart reads committed progress. A completed match keeps its own UUID and ranking. A new five-over fixture advances the durable offset by the old final event sequence. No downtime deliveries are fabricated. Admin-started simulators require manual restart.
6. GET /api/matches/demo returns the current head. GET /api/matches/demo/balls?since=N and /ws?matchId=demo&since=N use an exclusive cursor. The feed subscribes before reading, clears its wake-up before querying and pages in order. Deduplicate by seq, skip heartbeat frames and refresh standings on leaderboard frames. A leaderboard update can reuse the preceding ball's seq. The detailed scorecard uses its own fixture sequence.
7. BallHub.page shares one pending database read for a room and cursor. asyncio.shield isolates cancellation. Notification detaches outstanding reads so a new reader sees the commit. Completion cleans its own entry. Two-second polling covers a lost wake-up and a send deadline bounds a slow client. The older local median/p95/max was 220/845/1,122 ms. The later local result was 48/110/146 ms with 300 ordered observations and ten successful reconnects. Different runs and machines in the public path can change the result.
8. Predictions take the same write lock as the delivery. A composite key allows one fan per match, innings and over. Identical retries are safe before lock. Changes conflict. A five-run over scores 10 for 0–5, 3 for 6–10 and 0 for 11+. Extras count. Only unsettled picks receive points. A terminal partial over settles and future unused overs earn zero.
9. Chat serializes room writes under its own advisory lock. Identity and timestamps come from the server. The sixth accepted-message attempt in ten seconds gets 429. Local rejection happens before persistence. Optional external classification is bounded and can fail back to local checks. Moderators can review evidence, remove content or mute. Pattern rules can miss abuse. Chat in the public demo uses a stable room across cycles.
10. Committed facts supply immediate commentary. The worker claims a job for 75 seconds, reads a consistent snapshot, releases the transaction and calls an optional provider. The attempt number fences stale completions. A recovered lease uses local output. The assistant recognizes bounded topics and computes statistics from the selected match. A provider can choose a topic or wording. The server constructs the answer, including ties. Unknown or sensitive questions can receive a refusal. Each user has six questions per minute and one active question.
11. A provider-specific transaction lock serializes quota checks. The database clock controls rolling windows. Commit a reservation before HTTP. Retries and failed calls spend attempts. A crash can overcount. Defaults reserve 30 commentary, 30 questions and 20 moderation attempts per 24 hours with a ten-per-minute ceiling for Groq. The last minute slot favors interaction. Coding assistance from OpenAI Codex covered implementation, testing, debugging and documentation. Runtime AI follows the configured adapters.

## Likely evaluator questions

**Why keep one worker?** The process owns wake-ups, socket counters, interactive limits and manual simulation tasks. PostgreSQL protects automatic demo writes. Adding workers alone fragments delivery and limits.

**What would you change for 100,000 fans?** The current production cap is 240 sockets. Put stateless HTTP behind a load balancer and partition WebSocket gateways by match. Publish committed IDs from a transactional outbox into Redis Streams or another durable event bus. Each gateway fetches a page once and fans it out with bounded queues. Redis Pub/Sub alone loses offline messages. Keep PostgreSQL as replay authority, fence scorer leases, coordinate distributed limits and cache read snapshots and rankings. At two-second cadence one hot room needs roughly 50,000 client deliveries per second before chat. Load-test fan-out, memory, lag and database saturation independently.

**Why can replay have a gap?** Starting an innings consumes an event sequence. Only deliveries appear in the competition stream. Compare to the REST ball list, rather than assuming the next integer is a delivery.

**What happens when the AI service fails?** The scoring commit stands. Deterministic commentary and supported answers remain available. The ledger records attempted requests, including failures. A local answer or a reservation alone cannot prove a Groq response.

**Why free hosting?** The owner set a zero-rupee limit. Render handles TLS and PostgreSQL keeps scores across process restarts. Idle sleep, compute limits, database growth and edge latency threaten availability. Explain the deployment status from the acceptance report.

**What would you inspect first if the score freezes?** Check /api/health, then /api/ready, then compare two demo cursors. Check migration heads, worker state, last committed delivery time and provider usage. Compare REST with socket replay to isolate a transport problem. Never display production secrets.
