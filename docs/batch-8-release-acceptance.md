# Batch 8 release acceptance · 27 December 2026 IST

**Local status:** affected regressions and production-mode application smoke passed. **Hosted status:** Render build, Neon connection, public demo and evaluator access await independent verification. Use the actual service URL from Render. The service name alone cannot establish the live URL.

[Repository](https://github.com/Sarthak-S-2005/Krikbuzz-Live) · [Competition API and local setup](../README.md) · [20-minute rehearsal and emergency revision](competition-walkthrough.md)

## Submission text

Krikbuzz Live runs a simulated cricket match with a live scorecard, ball-by-ball replay and standings.
Fans predict over totals, chat and ask questions grounded in recorded deliveries.
React, FastAPI and PostgreSQL preserve progress across restarts. Commentary uses local facts with optional quota-limited Groq assistance.

## Evidence by requirement

The mapping follows the [contract audit](batch-7ef-final-acceptance.md) and the supplied release brief. The competition portal remains the authority for eligibility and scoring.

| Area | Status | Evidence and boundary |
| --- | --- | --- |
| M1 · Accounts and roles | Local pass | Signup, login, bearer validation, fan-only public registration, role checks and 401/403 simulation responses. |
| M2 · Cricket | Local pass | Legal deliveries, extras, wicket and chase logic, event replay, PostgreSQL constraints and retry handling. |
| M3 · Live demo | Local pass, public pending | Normal cadence, rotation, restart, ordered replay and earlier local 50-client evidence. Continuous public availability and strict public latency remain open. |
| M4 · Predictions | Local pass | First delivery including an illegal one locks the over. Exact, adjacent and distant picks earn 10/3/0. Idempotent settlement and leaderboard event covered. |
| M5 · Chat | Local pass, remote moderation partial | Fan identity, replay, message limit and local refusal. Mocked rejection and outage fallback. Live provider classification unconfirmed. |
| M6 · AI | Partial | Immediate local commentary, grounded Ask, reports and rolling quota accounting. Prior [Groq routing evidence](batch-7g-live-acceptance.md). Every-ball external commentary exceeds the free allowance. |
| M7 · UI and quality | Focused local pass | Earlier desktop and mobile browser flows, five focused UI tests, type checking and production build. Hosted browser and full accessibility review open. |
| G1 · Horizontal scale | Deferred | PostgreSQL locks and shared reads exist. Single-process sockets and limits. No multi-instance Redis proof. |
| G2 · Innings insights | Local pass for content | Three grounded observations per innings and match report regression. Remote generation remains quota-limited. |
| Bonus | Partial | Favorites, analytics, in-page alerts and discovery UI exist. Push, voice, installable PWA and full correction history deferred. CricketData sync stays off. |
| Delivery and eligibility | Pending | Public URLs, incognito acceptance, deadline submission and continued service through 31 January 2027 require owner verification. |

The 15 inherited commits have author and committer dates on Dec 21 (5), 22 (1), 23 (4), 24 (3) and 25 (2), 2026 in IST. Batch 1 is the root and Batch 6 is an ancestor of the feature branch. The recorded dates precede the supplied Dec 27, 23:59 IST deadline. Check the release and all prior timestamps with `git log main --format="%h %aI %cI %s"`. A first commit on Dec 21 supplies no evidence of earlier commits. The opening cutoff, any required public-push cadence and the portal's eligibility decision remain unverified. A late first publication cannot establish earlier public availability. History was preserved.

## Local acceptance

| Check | Evidence |
| --- | --- |
| Affected PostgreSQL regressions | **47 passed, 2 warnings, 0 skipped in 56.60 s**. Competition, AI matches, AI quota, AI providers, production and the migration reversal case from test_matches. The release harness also sampled readiness after database-backed tests. |
| Failure diagnosis | After the moderation mock restoration, the first reordered run had 22 passes and three AI timeouts. A stalled demo mock also delayed the session worker. A teardown signal released it. Two overlapping 37-case runs then passed 36 each with readiness failing. A two-case migration/readiness control passed. A 25-case diagnostic run located the stopped worker after the batting test. Its forbidden provider mock now applies to question routing alone. The final run includes all these regressions. |
| Isolation | Fresh loopback PostgreSQL 18 per run, guarded test role and database, private dotenv disabled, external socket connections restricted, synthetic HTTP adapters. Upgrade, transactional downgrade and re-upgrade, metadata check and final head 0009 passed. All 17 public application tables had zero rows after the passing suite. The primary database and private credentials stayed outside the harness. |
| Production entry point | Local FastAPI TestClient with production settings, generated JWT secret, built SPA and disposable database. The first socket probe used the test client's default socket host and failed host validation. Retrying with an explicit matching secure host passed. The final rehearsal used a non-owner login with schema usage/create, migrated twice, checked /api/health and /api/ready, static files, deep links, unknown API routes, Host rejection, signup/login, fan 403, picks, chat, grounded score reply, live ball, restart and REST/socket replay. Generated data was discarded with the cluster. Direct URI conversion, certificate path and channel binding option were checked locally against a synthetic URI. The database connections in the harness used a separate local URL. |
| Existing network evidence | Earlier 50-client loopback p95 845 ms. Latest supplied HTTPS/WSS result 300/300 ordered observations, 10/10 reconnects, median 48 ms, p95 110 ms, max 146 ms and longest delivery gap 2.268 s. The prior harness compared REST with six deliveries per fan, using 40 continuously connected clients for live latency. Shared reads target simultaneous identical cursors. No repeat load test or public extrapolation. |
| Existing frontend evidence | Five focused cases, TypeScript and production build previously passed. Those cases overlap historical coverage. Earlier suite counts and reruns are separate observations. See [stabilization](batch-7g-stabilization.md). |
| Security | Scanned reachable Git objects, staged content and built assets for credential signatures, private paths, database URLs and exact local secret matches. Reviewed matches were example settings, generated test values and template placeholders. No live credential was identified by these checks. The earlier [rotation report](batch-7g-security-acceptance.md) records pending provider revocation. Keep the previous cricket key retired. Git history retains the original author email address. The earlier security report records outstanding provider action. |

The adapter uses one direct database connection pool and one event loop. Render uses the peer address for application limits in this configuration, which may group multiple clients together. The production smoke exercised the ASGI application with local PostgreSQL. Docker was unavailable here. The container build, actual edge TLS, forwarded IP behavior, Neon TLS handshake, external providers, backup restore and public measurements remain unverified. OpenAI Codex assisted with the release audit, test isolation repairs, hosting adapter, validation, guide and documentation. Mocked calls and ledger entries cannot establish live provider success.

## Owner launch checklist

Use the existing free accounts and a zero-rupee budget. [Neon roles](https://neon.com/docs/manage/roles) | [Render configuration](https://render.com/docs/blueprint-spec) | [Neon TLS modes](https://neon.com/docs/connect/connect-securely)

1. **Prepare one empty database.** In Neon Free open the prepared Singapore project, production branch, neondb. Confirm the target and that `SELECT count(*) FROM pg_tables WHERE schemaname='public';` returns zero. In the Neon SQL Editor as the owner run the following once. This role can migrate its own application objects. Keep the owner login private.

   ```sql
   CREATE ROLE cricket_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
   GRANT CONNECT ON DATABASE neondb TO cricket_runtime;
   GRANT USAGE, CREATE ON SCHEMA public TO cricket_runtime;
   ```

   Set a fresh password for cricket_runtime using the Neon role password reset control or the owner's interactive psql session with `\password cricket_runtime`. In Connect select cricket_runtime and disable pooling. Use the direct PostgreSQL URI with sslmode=require and retain channel_binding=require if present. Copy only into the private Render DATABASE_URL field. Keep TEST_DATABASE_URL unset. Never upload a local database, .env, backup or signing secret.

2. **Deploy once.** [Open this release on Render](https://render.com/deploy?repo=https://github.com/Sarthak-S-2005/Krikbuzz-Live) or in [Render](https://dashboard.render.com/) choose New → Blueprint, connect the public repository on main and use root render.yaml. Confirm exactly one Free Docker web service in Singapore with no billable resources or payment method. Stop if a charge or card is requested. Supply DATABASE_URL above and a new JWT_SECRET. From PowerShell at the project root, copy a new value directly to the clipboard using the command below, paste into the secret field, then clear the clipboard. Apply the Blueprint. If using manual setup, choose New → Web Service, Docker, root directory blank, ./Dockerfile, Free, Singapore, main, automatic deploys off and health path /api/ready. Leave Docker command empty.

   ```powershell
   .\venv\Scripts\python.exe -c "import secrets;print(secrets.token_urlsafe(48))" | Set-Clipboard
   ```

   The image takes PORT and RENDER_EXTERNAL_HOSTNAME from Render. PUBLIC_ORIGIN defaults to the assigned HTTPS origin. Keep CORS_ORIGINS=[] for this single origin. Use a pathless canonical https origin for a custom hostname. Keep one process. The default uses local analysis. To enable the existing optional Groq adapter, set AI_PROVIDERS=groq, GROQ_MODEL to an enabled chat model ID and GROQ_API_KEY to a fresh private key in Render. Remove the local AI_PROVIDERS override in the Blueprint before any subsequent sync if using Groq. Leave AI_EXTERNAL_MODERATION=false, CRICKET_PROVIDER=disabled and CRICKET_SYNC_ENABLED=false. Review /api/ai/status and answer source. A working fallback alone cannot verify a remote call.

3. **Accept the assigned URL before submission.** Wait for Ready. In an incognito session open the actual HTTPS origin and /matches/demo. Check /api/health for ok and /api/ready for ready. Refresh /api/matches/demo after five seconds and confirm increasing seq. Run this once in DevTools on the live frontend.

   ```js
   {
     const snapshot = async () => (await fetch('/api/matches/demo')).json()
     const start = (await snapshot()).seq
     let cursor = start
     const ids = [], delays = []
     for (const target of [2, 6]) {
       if (ids.length) await new Promise(resolve => setTimeout(resolve, 5000))
       await new Promise((resolve, reject) => {
         const feed = new WebSocket('wss://' + location.host + '/ws?matchId=demo&since=' + cursor)
         const timer = setTimeout(() => feed.close(), 20000)
         feed.onmessage = ({data}) => {
           const ball = JSON.parse(data)
           if (ball.type !== 'ball') return
           if (ids.length >= target) return
           ids.push(ball.seq)
           cursor = ball.seq
           if (target === 2 || ids.length === 6) delays.push(Date.now() - Date.parse(ball.created_at))
           if (ids.length === target) feed.close()
         }
         feed.onclose = () => {
           clearTimeout(timer)
           if (ids.length === target) resolve()
           else reject(new Error('Incomplete feed'))
         }
       })
     }
     const history = await (await fetch('/api/matches/demo/balls?since=' + start)).json()
     const rest = history.balls.filter(b => b.seq <= cursor).map(b => b.seq)
     console.log({ids, rest, ordered: ids.every((n,i) => n > (ids[i-1] ?? start)) &&
       JSON.stringify(ids) === JSON.stringify(rest), approximateLiveMs: delays})
   }
   ```

   The snippet reads six deliveries across a five-second disconnect and compares replay with REST. Check ordered=true, the 101 upgrade and the exact browser Origin. Record the service URL, commit, time zone and wake duration. The few live delays are a smoke sample sensitive to clock skew. For a latency claim, measure a longer uninterrupted series from a second network and report count, median, p95 and maximum.
4. **Exercise fan flows.** Sign up with a new address and disposable password of at least 12 characters. Log out and back in. Pick an untouched over, wait for settlement, compare standings, send an ordinary chat message and verify delivery in the other window. Ask “What is the current score?” and compare the answer with the scorecard for that sequence. Verify rollover and reconnect after restart if time permits. Give judges self-signup or separate fan credentials through the private submission field. Keep admin access private.
5. **Submit** the public repository link, confirmed service URL, three lines above and the AI usage disclosure in the official portal before the deadline. Keep the receipt. Check the January availability obligation and usage daily. Confirm outstanding CricketData key revocation in the provider account.

## Capacity and cost

- [Render Free](https://render.com/docs/free) grants 750 shared running hours per workspace per calendar month. The [free instance and Hobby limits](https://render.com/pricing) include 512 MB RAM, 5 GB outbound bandwidth and [500 standard pipeline minutes](https://render.com/hosting/static-sites) per month. Inbound inactivity for 15 minutes can put the service to sleep. A wake can take about a minute. Disk is ephemeral and instances can restart. Verify remaining allowances in the dashboard. With no billing method, quota exhaustion can suspend service or builds.
- [Neon Free](https://neon.com/pricing) lists 100 CU-hours monthly per project, 1 GB storage and 5 GB egress. Confirm this project's actual allowances and remaining usage in its dashboard. At 0.25 CU, 100 CU-hours cover about 400 active hours. A 31-day month takes 744 hours or 186 CU-hours even at that size. Polling and scoring keep compute active while the service runs. Two-second cadence implies roughly 43,200 attempts/day and over 1.3 million deliveries in January at full uptime. Match history, analysis and indexes grow with play. Capacity exhaustion can interrupt writes or access.
- Keep the deployment on Free with no billing details, paid add-ons, synthetic keep-alives or upgrades. Continuous operation through January 31 is at risk. Render sleep suspends scoring until the next wake. Each wake resumes from the last committed event. Check legitimate demand, provider usage, database growth, worker backlog and restarts. A deployment needs a private backup and restore rehearsal before claiming recovery. These published allowances are planning inputs. Account-specific balances require authenticated access.
