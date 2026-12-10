# Project memory

## Product intent & audience

- App includes a scheduled task system: users create/edit tasks with schedules (interval-based in days/weeks/hours/minutes, and cron-based), view upcoming runs, and see task cards listing next run times.
- User works diagnostically — frequently requests discussion-only turns with no code changes; respect "no implementation" scoping when stated.

## Brand personality & voice

- Diagnostic responses are detailed, technical, root-cause oriented, with symptom-to-cause mapping, proposed fixes, edge cases, and explicit "nothing changed" confirmation at end of discussion-only turns.

## Visual design & UX direction

- UI has a "create/edit task" modal that includes a schedule preview showing upcoming run times.
- A dedicated scheduled tasks page displays task cards with next-run times.
- User treats preview correctness as the reference behavior; scheduler/card display should match it.

## Decisions, constraints & rationale

- Architecture: APScheduler-based scheduler; preview logic (`get_next_run_times`) shared by modal preview and create/edit routes; jobs registered via `add_job_to_scheduler`. Two storage layers: `scheduled_tasks` table (source of truth, incl. cached `next_run_at`) and APScheduler's `jobs.db` (derived pickled jobs). `load_scheduled_tasks()` rebuilds jobs from the table on every startup.
- **Known bug (diagnosed, unfixed):** day/week interval tasks drift 1 hour after DST transitions. Preview re-localizes wall-clock time (DST-aware); job registration uses plain `IntervalTrigger` (absolute arithmetic). Editing/re-saving rebuilds the same drifting trigger.
- **Secondary issues:** interval job registration hardcodes `America/Los_Angeles` instead of reading `TZ`; scheduler has 7-day misfire grace window with catch-up (candidate for tightening to minutes).
- Cron tasks unaffected (both paths use `CronTrigger` with timezone).
- **Earlier fix idea corrected:** converting day/week intervals to `CronTrigger` (`day='*/N'`) is not equivalent — cron day-of-month resets at month boundaries and "every N weeks" isn't expressible in cron. Only 1-day/1-week intervals map cleanly. Better fix: small custom trigger reusing preview's re-localization logic; custom class must stay importable at same module path or unpickling breaks.
- **Migration analysis (discussion-only, settled):** no data migration needed — restart rebuilds all jobs from stored settings; cached `next_run_at` self-corrects via `sync_next_run_times()`. The restart is the migration.
- Identified deploy risks & mitigations: `start_scheduler()` runs before `load_scheduled_tasks()`, so stale pickled jobs can fire once at startup during upgrade window → mitigate by reordering startup (load tasks before `start()`) or one-time script clearing `task_*` rows from `jobs.db`. Timezone fix shifts interval tasks by TZ offset if production `TZ` ≠ LA — verify production `TZ` before deploying. Users who manually compensated for drift (shifting start time by an hour) must undo it (release-note candidate; `updated_at` may help spot candidates).

## Open questions & assumptions

- Fix direction (custom trigger approach) proposed but not approved/implemented — awaiting user go-ahead.
- Assumed deployment sets `TZ` env var; confirm actual production timezone (affects whether TZ fix causes a visible time shift).
- Confirm whether any users applied manual workaround times; whether a one-time `jobs.db` clear or startup-order change is preferred for the upgrade path.