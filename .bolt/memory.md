# Project memory

## Product intent & audience

- App includes a scheduled task system: users create/edit tasks with schedules (interval-based in days/weeks/hours/minutes, and cron-based), view upcoming runs, and see task cards listing next run times.
- User works diagnostically — frequently requests discussion-only turns with no code changes; respect "no implementation" scoping when stated.

## Brand personality & voice

- Diagnostic responses are detailed, technical, root-cause oriented, with symptom-to-cause mapping, proposed fixes, edge cases, and explicit "nothing changed" confirmation at end of discussion-only turns.
- Implementation summaries are plain-language, feature-oriented, with testing results and rollout notes; separate pre-existing issues are flagged as such rather than silently fixed.

## Visual design & UX direction

- UI has a "create/edit task" modal with a schedule preview showing upcoming run times; preview is server-computed.
- Dedicated scheduled tasks page shows task cards with next-run times.
- Preview correctness is the reference behavior; scheduler/card display must match it — now unified via shared logic.

## Decisions, constraints & rationale

- Architecture: APScheduler-based scheduler; preview logic (`get_next_run_times`) shared by modal preview, create/edit routes, and job registration. Two storage layers: `scheduled_tasks` table (source of truth, incl. cached `next_run_at`) and APScheduler's `jobs.db` (derived pickled jobs). `load_scheduled_tasks()` rebuilds jobs from the table on every startup.
- **DST drift fix (implemented):** interval trigger now reuses preview's re-localization (DST-aware) logic; task card, modal preview, and actual runs all share one calculation. Hardcoded `America/Los_Angeles` removed — scheduler reads configured `TZ` (prod still LA). Applied via custom trigger approach (not cron conversion, which isn't equivalent for N-day/N-week intervals).
- **Testing:** validated against both 2026 DST transitions (22/23 checks pass): same-clock-time stability for daily/3-day/2-week intervals; spring-forward skips hour (2:30→3:30); fall-back runs once; hourly/minute spacing exact; preview matches scheduler; invalid schedules show empty preview; persistence round-trips. Sandbox used newer SQLAlchemy (2.0.25 incompatible with sandbox Python) — app unaffected.
- **Known open bug (pre-existing, diagnosed, not fixed):** cron weekday field off-by-one vs. user expectation — form example "0 9 * * 1" (intended Monday) actually fires Tuesday; positional `1` = Tuesday in the library. Unrelated to DST fix. Fix options: remap weekday numbers or update example text — awaiting user choice.
- **Migration (settled):** no data migration needed — restart rebuilds jobs from table; `next_run_at` self-corrects via `sync_next_run_times()`. Accepted risk: stale pickled jobs may fire once during upgrade window (startup-order change or one-time `jobs.db` clear declined/deferred).
- Missed-run misfire grace window (7 days) left unchanged; tightening to minutes remains an optional future change.
- Release-note candidates: users who manually shifted start times by an hour to compensate must revert (`updated_at` may help spot candidates).

## Open questions & assumptions

- Cron weekday off-by-one: fix numbers or update form example text? (user choice pending)
- Confirm production `TZ` is actually LA — if not, deployed TZ fix shifts interval task times visibly.
- Confirm whether any users applied manual workaround times.