# Batch 7G.6 — Competition Demo and AI Stabilization

The original sections record the 7G.6 checkpoint. [Current evidence and follow-up](#12-current-checkout-review) includes the subsequent migration, browser and security checks.

## 1. Checkpoint information

- Project: Krikbuzz Live
- Date: December 24, 2026
- Branch: feature/real-world-cricket-integration
- Starting commit: 61b753a
- Implementation: Codex-assisted development followed by manual inspection, correction and validation with ChatGPT.

## 2. Objectives

- Improve the always-live competition demo experience.
- Preserve correct scoring and historical match data.
- Maintain ordered WebSocket replay across match cycles.
- Improve grounded cricket question answering.
- Protect limited external AI provider quotas.
- Preserve reliable local operation during provider outages.

## 3. Competition demo stabilization

- New simulated fixtures use five overs per innings.
- Existing two-over fixtures retain their original configuration.
- The normal scoring interval remains two seconds.
- The public demo identifier remains unchanged.
- Global delivery sequences continue across match cycles.
- Historical scorecards remain accessible.
- Leaderboards are scoped to individual physical fixtures.
- The frontend identifies simulated fixtures and handles match rotation.

## 4. Grounded question answering

Expanded deterministic recognition of batting-related questions, including:
- Who has contributed the most with the bat?
- Who is the best-performing batter?
- Questions concerning leading run scorers.

Answers are derived from persisted match statistics rather than externally generated numerical claims.

Tests cover batting leaders, tied batting figures, recorded scores, previous-over statistics, chase requirements and unsupported questions.

## 5. Persistent AI quota protection

Migration 0009 introduces the `ai_request_attempts` table.

Default rolling 24-hour limits per provider:

| Category | Attempts |

| --- | ---: |

| Commentary | 30 |

| Question answering | 30 |

| Moderation | 20 |

| Total | 80 |

The quota implementation uses PostgreSQL advisory transaction locks and persistent attempt reservations.

Reservations occur before outbound provider requests. Retries consume additional reservations.

The implementation provides:
- Concurrent reservation safety.
- Rolling daily and per-minute limits.
- Persistence across application restarts.
- Commentary pacing.
- Interactive request capacity protection.
- Local fallback when quota admission fails.
- No external HTTP request while holding the quota reservation transaction.

At the default commentary allowance, external commentary requests are paced approximately 48 minutes apart.

The quota ledger stores only the provider, category, reservation ID and timestamp.

## 6. AI reliability

- Deterministic local commentary remains available for every recorded delivery.
- External providers can select from grounded commentary alternatives.
- Supported questions can be answered locally using persisted match context.
- External moderation remains separately configurable.
- Local moderation continues during provider outages.
- Provider attribution distinguishes local analysis from external assistance.
- AI processing does not hold the match scoring lock during remote requests.

## 7. Automated validation

### Backend

| Suite | Passed |

| --- | ---: |

| AI quota | 8/8 |

| AI providers | 10/10 |

| AI matches | 8/8 |

| Competition | 5/5 |

| Matches | 21/21 |

| Total | 52/52 |

The initial targeted backend run completed with 51 passed and one failed in 63.55 seconds.

The failing competition test compared all WebSocket sequence-bearing messages directly against REST delivery history. Leaderboard notifications can share the sequence number of the preceding delivery.

The test was corrected to distinguish ball messages from leaderboard notifications while retaining exact delivery ordering and replay-to-live assertions.

A temporary indentation error introduced during manual editing prevented one test collection attempt. The indentation was corrected, and Python syntax validation passed.

The targeted regression subsequently passed in 25.87 seconds with exit code zero.

No production WebSocket changes were required for this test correction.

### Frontend

- Seven test files passed.
- 40 of 40 tests passed.
- Test duration: 18.49 seconds.
- TypeScript validation passed.
- Production build passed.
- Python compilation passed.

### Combined result

92 distinct targeted backend and frontend tests passed across separate runs.

There were no unresolved failures or skipped tests within these targeted suites.

This result is not a single clean full-repository regression run.

## 8. Database validation

Migration 0009 was applied to the isolated test database.

The migration downgrade and upgrade regression passed inside a rolled-back transaction.

Final database inventory:

| Database | Revision | Application tables | Rows |

| --- | --- | ---: | ---: |

| Primary | 0008 | 16 | 643 |

| Isolated | 0009 | 17 | 0 |

The isolated database was empty after testing, including the new AI request ledger.

The primary database was not migrated during this validation. Its observed inventory included 3 users, 4 teams, 24 players, 13 matches, 11 demo cycles, 21 innings, 271 match events, 250 AI work records and 44 external cricket fixtures.

Exact primary record-level preservation was not independently established through a before-and-after snapshot comparison.

## 9. Security and external service precautions

- Automated validation used local AI configuration and mocked external provider responses.
- Real-world cricket synchronization was disabled during testing.
- No additional authenticated external provider requests were intentionally initiated during this validation.
- The private .env file remained ignored and untracked.
- Working tree whitespace validation passed.
- No private credentials are included in this document.

## 10. Open items at the original checkpoint

- Live Groq component verification succeeded before the persistent quota implementation.
- Runtime quota admission and live browser checks were pending at this checkpoint.
- The free provider allowance cannot support continuous external LLM commentary for every delivery.
- Local deterministic commentary must not be represented as externally generated commentary.
- Primary database migration 0009 remains pending.
- Application-level browser acceptance remains pending.
- Strict sub-one-second latency for every client under the official 50-client workload remains unverified.
- Full Git history credential auditing and credential rotation remain pending.
- Public real-world cricket display rights remain unverified.
- Public deployment and competition submission remain pending.
- Redis multi-instance fan-out remains deferred.
- Docker runtime acceptance remains unverified.

## 11. Original conclusion

Batch 7G.6 implementation and targeted automated stabilization have passed.

The application is ready for the next controlled acceptance phase after the stabilization checkpoint is recorded.

This checkpoint does not constitute final production or competition acceptance.

## 12. Current checkout review

The repository already contained the implementation at `661c31a`, followed by [live application acceptance](batch-7g-live-acceptance.md) and [security acceptance](batch-7g-security-acceptance.md). The continuation started from a clean `d836dfe` on `feature/real-world-cricket-integration`. It preserves those later checkpoints. Only acceptance tests and documentation needed further changes.

### Why the fixes work

- The old cycle creator set a two-over limit. New cycles use five overs per innings. An active match resumes with its saved limit. The physical UUID and durable sequence offset separate scorecards while the public `demo` cursor increases across restart and rollover. The scorer checks for another writer and waits for the two-second interval before advancing.
- The browser binds score, timeline, commentary, Ask, picks and standings to the displayed UUID. A higher alias cursor can replace that fixture. A late response with a lower cursor cannot restore the old one. The rollover test delivers an old standings response and old socket frames after rotation, then submits a pick against the new fixture. The shared chat room and replay history intentionally survive the change.
- The local intent rules missed the batting-contribution wording. A constrained pattern now routes it to recorded batting figures, with deterministic tie and zero handling. The recorded test fixture has 11/0 after six legal deliveries. The second batter leads with 6. In the chase the same test verifies 10 required from 5 legal deliveries. Sensitive requests and unrelated topics are checked before remote routing.
- The former rate counter lived in the API process. Commentary could consume requests intended for interactive use. Each attempt now reserves its own rolling allowance in PostgreSQL. The scheme counts failed calls, retries and each provider used during failover. A crash after commit can spend a slot even if the HTTP call never starts. PostgreSQL never stores prompt or chat bodies in this ledger.
- At the configured two-second cadence an uninterrupted day would produce about 43,200 deliveries. **The observed free Groq quota cannot support an external LLM call for every delivery.** Local narration remains available while an optional worker selects grounded alternatives. The per-delivery external LLM criterion is only partially met. A remote source indicates assistance with selection or routing. The application formats the score.

### Configuration

The [AI settings table](../README.md#providers-and-configuration) gives the environment names. The default per-provider rolling budget is 80, with 30 narration, 30 Ask and 20 moderation attempts. The observed 100-per-day allowance therefore leaves 20 attempts for operational headroom before other organization usage. Lower limits for tighter project quotas. Groq stays at or below ten per rolling minute even with a higher general setting. Keep the local default during acceptance. Optional chat classification also requires explicit opt-in. Commentary retains the last interactive minute and concurrency slots. If either limit is one, remote commentary is disabled. Missing accounting prevents new external attempts. See [persistent attempt accounting](../ARCHITECTURE.md#persistent-attempt-accounting).

### Additional evidence on December 27, 2026

The checks used an ephemeral PostgreSQL 18 cluster on a random loopback port and the existing guarded test database and application role conventions. The harness disabled private dotenv loading, set AI to local, disabled CricketData and limited Python socket connections to loopback. The two AI endpoints used HTTPX MockTransport. No live Gemini, Groq or authenticated CricketData calls were made.

| Focused check | Result |
| --- | --- |
| Normal cadence, existing two-over fixture | Gaps of 2.063, 2.241 and 2.220 seconds. Original UUID and over limit preserved. |
| Normal cadence, fresh demo | Gaps of 2.120, 2.262 and 2.210 seconds. Public ID `demo`, simulated flag, five overs per side and opening innings verified. |
| Provider failover and source | With nine Groq attempts already in the minute, commentary yielded. The mocked Groq 429 consumed the tenth slot. Gemini received its own reservation and selected the second option. A recreated Groq client used the first local option without another HTTP attempt. |
| Migration | The isolated migration test rolled back through 0008 and earlier revisions inside a transaction, reapplied head 0009 and checked Alembic metadata. No pending operations. |
| External cricket | Three isolated cases checked indexed fixture discovery, detail caching and read-only protection against scoring an external fixture. |
| Frontend | The five focused intelligence cases passed. They include rollover, stale response handling and fixture-bound submission. TypeScript and the production build also passed. |

The backend run passed **7/7** in 21.46 seconds with two warnings, zero failures and zero skips. The ephemeral database finished at `0009` with zero request attempts, demo cycles, over picks, matches, users and external fixture rows in the checked tables. The cluster was stopped and removed. The frontend run passed **5/5** in 11.07 seconds with zero failures and zero skips.

Two Windows harness issues prevented three attempts from reaching test collection. The PostgreSQL password-file option required a temporary file on this build, and the service launcher failed to start the disposable cluster. Direct process startup resolved both. No collected test failed during this follow-up. Section 7 records the initial suites and the targeted corrective rerun. The seven current backend cases include the revised two-over timing check and the isolated migration case from that earlier scope. The five UI cases also overlap the recorded forty. These runs are reported separately to avoid counting reruns as additional coverage.

### Reproduction

Use the repository's Python environment and an isolated PostgreSQL instance with the database and role required by `backend/tests/conftest.py`. Set `TEST_DATABASE_URL` only for that instance. The disposable local wrapper `.cache/stabilize_qa.py` was a temporary test aid. The equivalent test selections below use the repository test runner.

```powershell
$env:AI_PROVIDERS = 'local'
$env:CRICKET_PROVIDER = 'disabled'
$env:CRICKET_SYNC_ENABLED = 'false'
$env:CRICKET_ADVANCED_FEEDS = '[]'
.\venv\Scripts\python.exe -m pytest -c backend/pytest.ini -q --capture=tee-sys -p no:cacheprovider `
  backend/tests/test_ai_quota.py::test_provider_failover_preserves_interactive_slot_and_truthful_sources `
  backend/tests/test_competition.py::test_demo_cadence_and_fixture_limits `
  backend/tests/test_cricket_discovery.py::test_cache_discovery_routes_filters_and_pagination `
  backend/tests/test_external_cricket.py::test_only_registered_provider_cache_is_readable_and_cannot_be_scored `
  backend/tests/test_external_intelligence.py::test_shared_detail_budget_final_cache_and_read_only_tabs `
  backend/tests/test_matches.py::test_migration_downgrade_upgrade_in_rolled_back_transaction
npm.cmd --prefix frontend test -- src/test/intelligence.test.tsx
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
git diff --check
```

The original report gives per-suite counts. It does not retain the complete historical terminal transcript. The suite names and counts above are historical evidence, with the later checks explicitly separated.

### Checkpoint and files

The original implementation at `661c31a` changed the two environment templates, Compose settings, migration `0009`, demo scorer, competition API, over rankings, intelligence service and ledger, demo detail and prediction UI, and regression tests. Inspect its exact file manifest with `git diff --name-only 61b753a..661c31a`. The later security commits contain separate reviewed work.

The continuation at `d836dfe` expands `backend/tests/test_competition.py` and `backend/tests/test_ai_quota.py`, corrects `README.md` and `ARCHITECTURE.md`, and reformats this report. The runtime adapters, simulator, scoring engine, public routes and real-world cricket integration remain at the accepted implementation checkpoint.

### Migration and deployment handoff

The [7G.7 report](batch-7g-live-acceptance.md) records a backup and forward upgrade of the primary database to 0009 with all 643 existing rows matching immediately after the upgrade. The [7G.8 report](batch-7g-security-acceptance.md) records matching schema revisions and targeted local security checks. This follow-up made zero connections to the application database and performed no primary migrations or credential changes. Its preservation evidence is isolation. Section 8 records the earlier inventory.

The prior local browser walkthrough covered the five-over scorecard, rollover, grounded batting question and chat rejection. The user had already verified three live Groq components separately. Batch 7G.7 observed Groq-assisted question routing and persistent reservations. Its later `configuration_error` lacked a retained HTTP status. A ledger row alone cannot establish provider success. Successful application-level remote commentary and external moderation remain unconfirmed. This follow-up made no live probes.

Before submission, verify the public HTTPS/WSS deployment, persistent database, restart recovery, backups and restore, monitoring, resource limits and deadline coverage. Check a manual standings reset at rollover and measure public delivery latency. The earlier local 50-client result does not establish the strict latency requirement. Confirm provider availability only in a separately authorized acceptance window. Keep CricketData synchronization and advanced feeds disabled until provider rights and entitlement are established. Follow the later security report for outstanding provider-side revocation. No push, deployment or new commit was performed.
